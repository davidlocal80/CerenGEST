"""Sincronización entre equipos mediante diarios de cambios cifrados en Dropbox.

Funcionamiento
--------------
1. Captura: disparadores en la base anotan en `sync_cambios` cada alta, cambio
   o baja hecha en este equipo. No hace falta tocar las funciones de negocio.
2. Envío: `sincronizar()` convierte esos cambios en eventos, les pone un sello
   de reloj (HLC), los cifra con la clave de su compartimento (`sync_mapa`), los
   firma y los AÑADE al final del diario de este equipo (formato en `sync_diario`):
       <carpeta>/<entidad>/g<generación>/<usuario>/<dispositivo>.cglog
   Cada equipo solo escribe en su propio archivo, así Dropbox nunca genera
   «copias en conflicto». Nunca se modifica una línea ya escrita.
3. Recepción (`sync_recepcion`): se comprueban los diarios de los demás (orden,
   cadena, firma, compartimento, reloj) y se aplican sus líneas nuevas en
   orden de reloj. Gana el cambio más reciente, campo a campo: si en un PC se
   cambia el teléfono de un cliente y en otro su email, se conservan los dos.

Reloj HLC (hybrid logical clock): combina la hora del equipo con un contador
y avanza siempre por encima de cualquier sello recibido, de modo que el orden
es el mismo en todos los equipos aunque sus relojes no estén en hora.
"""

from __future__ import annotations

import json
import os
import re
import time
from dataclasses import dataclass, field
from pathlib import Path

from . import sync_diario as diario
from . import sync_mapa as mapa
from .bd import ahora, nuevo_id, transaccion
from .version import PROGRAMA

EXTENSION_DIARIO = ".cglog"
TABLAS_SOLO_ANADIR = {"asientos", "apuntes", "obra_diario", "obra_adjuntos"}
# P23: lo expedido. Como las de solo añadir, pero un cambio o un borrado que llegue de otro equipo no detiene su
# diario: se ignora y queda aviso (lo demás de ese equipo se sigue aplicando).
TABLAS_INALTERABLES = {"facturas_expedidas", "registros_facturacion", "facturas_documentos", "facturas_entregas"}
# Datos de `metadatos` que son de la entidad (se sincronizan). El resto es
# configuración local de cada equipo (carpeta, dispositivo, versión...).
METADATOS_SINCRONIZADOS = ("id", "nombre", "tipo", "creada", "ejercicio_cerrado_hasta",
                           # Datos del estudio para documentos (fase 2)
                           "nif", "direccion", "cp", "municipio", "provincia", "telefono", "email", "web", "iban",
                           # Datos para los modelos de la AEAT (fase 8)
                           "iae", "contacto_fiscal", "representante_nif", "representante_nombre",
                           "url_verifactu", "clausula_rgpd",
                           # P18: «las ausencias necesitan el visto bueno de un socio» (vale para todo el estudio)
                           "ausencias_visto_bueno",
                           # P26: precio del kilómetro del estudio en las nóminas (si el convenio no lo fija)
                           "km_estudio_cent",
                           # P24: la entidad es de prueba (se elimina sin exportación) o real
                           "de_prueba",
                           # P25: lo que hace de NIF de una pareja o familia en la clave de sus vínculos
                           "identificador_grupo")
_NOMBRE_VALIDO = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")


class ErrorSincronizacion(Exception):
    pass


# --- Estructura de tablas ------------------------------------------------------

def tablas_sincronizadas(con) -> list[str]:
    filas = con.execute(
        "SELECT name FROM sqlite_master WHERE type = 'table'"
        " AND name NOT LIKE 'sqlite_%' AND name NOT LIKE 'sync_%' ORDER BY name"
    ).fetchall()
    return [f[0] for f in filas]


def _columnas(con, tabla: str) -> list[str]:
    return [f[1] for f in con.execute(f"PRAGMA table_info({tabla})").fetchall()]


def _clave_primaria(con, tabla: str) -> list[str]:
    filas = con.execute(f"PRAGMA table_info({tabla})").fetchall()
    pk = sorted((f[5], f[1]) for f in filas if f[5] > 0)
    if not pk:
        raise ErrorSincronizacion(f"La tabla {tabla} no tiene clave primaria.")
    return [c for _, c in pk]


def _json_fila(con, tabla: str, alias: str, *, sin: tuple[str, ...] = ()) -> str:
    pares = ", ".join(f"'{c}', {alias}.{c}" for c in _columnas(con, tabla) if c not in sin)
    return f"json_object({pares})"


# Campos que nunca se copian al historial de cambios (se sincronizan, pero no se guardan sus valores pasados).
# («secreto»: el del vínculo entre dos entidades, P15.)
CAMPOS_FUERA_DEL_HISTORIAL = ("contrasena", "secreto")
_MOMENTO_SQL = "strftime('%Y-%m-%dT%H:%M:%S+00:00', 'now')"


def _json_pk(con, tabla: str, alias: str) -> str:
    """Clave de la fila como texto JSON con las columnas en orden alfabético (como `_pk_texto`)."""
    pares = ", ".join(f"'{c}', {alias}.{c}" for c in sorted(_clave_primaria(con, tabla)))
    return f"json_object({pares})"


def _insertar_historial(con, tabla: str, op: str) -> str:
    """Sentencia del disparador que anota el cambio en `sync_historial` (local; no se puede tocar después)."""
    nuevo = _json_fila(con, tabla, "NEW", sin=CAMPOS_FUERA_DEL_HISTORIAL)
    viejo = _json_fila(con, tabla, "OLD", sin=CAMPOS_FUERA_DEL_HISTORIAL)
    pk = _json_pk(con, tabla, "OLD" if op == "baja" else "NEW")
    antes = viejo if op != "alta" else "NULL"
    despues = nuevo if op != "baja" else "NULL"
    condicion = f" WHERE {viejo} IS NOT {nuevo}" if op == "cambio" else ""
    return (f"INSERT INTO sync_historial (momento, usuario, dispositivo, tabla, pk, op, antes, despues)"
            f" SELECT {_MOMENTO_SQL}, (SELECT usuario FROM sync_control WHERE id = 1),"
            f" (SELECT valor FROM metadatos WHERE clave = 'sync_dispositivo'), '{tabla}', {pk}, '{op}',"
            f" {antes}, {despues}{condicion};")


def regenerar_disparadores(con) -> None:
    """(Re)crea los disparadores que capturan los cambios de cada tabla."""
    with transaccion(con):
        for (nombre,) in con.execute(
            "SELECT name FROM sqlite_master WHERE type = 'trigger' AND name LIKE 'sync\\_%' ESCAPE '\\'"
        ).fetchall():
            con.execute(f"DROP TRIGGER {nombre}")
        claves_meta = ", ".join(f"'{c}'" for c in METADATOS_SINCRONIZADOS)
        # (una base anterior a M31 no tiene historial)
        con_historial = con.execute("SELECT 1 FROM sqlite_master WHERE name = 'sync_historial'").fetchone()
        historial = (lambda tabla, op: _insertar_historial(con, tabla, op)) if con_historial else (lambda *_: "")
        for tabla in tablas_sincronizadas(con):
            activo = "(SELECT aplicando FROM sync_control WHERE id = 1) = 0"
            filtro_new = filtro_old = ""
            if tabla == "metadatos":
                filtro_new = f" AND NEW.clave IN ({claves_meta})"
                filtro_old = f" AND OLD.clave IN ({claves_meta})"
            nuevo, viejo = _json_fila(con, tabla, "NEW"), _json_fila(con, tabla, "OLD")
            con.execute(
                f"""CREATE TRIGGER sync_{tabla}_alta AFTER INSERT ON {tabla}
                    WHEN {activo}{filtro_new}
                    BEGIN INSERT INTO sync_cambios (tabla, op, despues) VALUES ('{tabla}', 'alta', {nuevo});
                          {historial(tabla, "alta")} END"""
            )
            con.execute(
                f"""CREATE TRIGGER sync_{tabla}_cambio AFTER UPDATE ON {tabla}
                    WHEN {activo}{filtro_new}
                    BEGIN INSERT INTO sync_cambios (tabla, op, antes, despues)
                          VALUES ('{tabla}', 'cambio', {viejo}, {nuevo});
                          {historial(tabla, "cambio")} END"""
            )
            con.execute(
                f"""CREATE TRIGGER sync_{tabla}_baja AFTER DELETE ON {tabla}
                    WHEN {activo}{filtro_old}
                    BEGIN INSERT INTO sync_cambios (tabla, op, antes) VALUES ('{tabla}', 'baja', {viejo});
                          {historial(tabla, "baja")} END"""
            )


# --- Configuración local --------------------------------------------------------

def _meta(con, clave: str) -> str | None:
    fila = con.execute("SELECT valor FROM metadatos WHERE clave = ?", (clave,)).fetchone()
    return fila[0] if fila else None


def _fijar_meta(con, clave: str, valor: str) -> None:
    con.execute(
        "INSERT INTO metadatos (clave, valor) VALUES (?, ?)"
        " ON CONFLICT(clave) DO UPDATE SET valor = excluded.valor",
        (clave, valor),
    )


@dataclass(frozen=True)
class Config:
    entidad: str
    carpeta: Path
    usuario: str
    dispositivo: str
    generacion: int = 1

    @property
    def carpeta_entidad(self) -> Path:
        return self.carpeta / self.entidad

    @property
    def carpeta_generacion(self) -> Path:
        return self.carpeta_entidad / f"g{self.generacion}"

    @property
    def diario_propio(self) -> Path:
        return self.carpeta_generacion / self.usuario / f"{self.dispositivo}{EXTENSION_DIARIO}"


def configuracion(con) -> Config | None:
    carpeta = _meta(con, "sync_carpeta")
    if not carpeta:
        return None
    return Config(_meta(con, "id"), Path(carpeta), _meta(con, "sync_usuario"), _meta(con, "sync_dispositivo"),
                  int(_meta(con, "sync_generacion") or 1))


# --- Reloj HLC ------------------------------------------------------------------

def _partir_hlc(hlc: str) -> tuple[int, int]:
    ms, contador, _ = hlc.split("-", 2)
    return int(ms), int(contador)


def _siguiente_hlc(con, dispositivo: str) -> str:
    ultimo = _meta(con, "sync_hlc")
    ms_ahora = int(time.time() * 1000)
    if ultimo:
        ms, contador = _partir_hlc(ultimo)
        if ms_ahora > ms:
            ms, contador = ms_ahora, 0
        else:
            contador += 1
    else:
        ms, contador = ms_ahora, 0
    hlc = f"{ms:015d}-{contador:06d}-{dispositivo}"
    _fijar_meta(con, "sync_hlc", hlc)
    return hlc


def _observar_hlc(con, hlc_remoto: str) -> None:
    ultimo = _meta(con, "sync_hlc")
    if not ultimo or _partir_hlc(hlc_remoto) > _partir_hlc(ultimo):
        ms, contador = _partir_hlc(hlc_remoto)
        _fijar_meta(con, "sync_hlc", f"{ms:015d}-{contador:06d}-observado")


# --- Versiones (gana el más reciente) ---------------------------------------------

def _pk_texto(pk: dict) -> str:
    return json.dumps(pk, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def _versiones(con, tabla: str, pk_txt: str) -> dict[str, str]:
    return dict(
        con.execute(
            "SELECT columna, hlc FROM sync_versiones WHERE tabla = ? AND pk = ?", (tabla, pk_txt)
        ).fetchall()
    )


def _guardar_version(con, tabla: str, pk_txt: str, columnas, hlc: str) -> None:
    con.executemany(
        "INSERT INTO sync_versiones (tabla, pk, columna, hlc) VALUES (?, ?, ?, ?)"
        " ON CONFLICT (tabla, pk, columna) DO UPDATE SET hlc = max(hlc, excluded.hlc)",
        [(tabla, pk_txt, c, hlc) for c in columnas],
    )


# --- Envío ---------------------------------------------------------------------------

def _eventos_de_cambio(con, fila, pks: dict[str, list[str]], borrados: dict) -> list[tuple[dict, str]]:
    """Eventos (con su compartimento) de un cambio capturado. Si la fila cambia de compartimento (de expediente),
    baja en el antiguo y alta completa en el nuevo."""
    tabla, op = fila["tabla"], fila["op"]
    antes = json.loads(fila["antes"]) if fila["antes"] else None
    despues = json.loads(fila["despues"]) if fila["despues"] else None
    pk_cols = pks.setdefault(tabla, _clave_primaria(con, tabla))
    pk_de = lambda fila_: {c: fila_[c] for c in pk_cols}  # noqa: E731

    def comp(f: dict) -> str:
        # Sin registro padre (caso raro): al compartimento del módulo, que leen todos los socios.
        return mapa.compartimento_de(con, tabla, f, borrados) or mapa.nombre(mapa.sitio(tabla).modulo)

    if op == "alta":
        return [({"tabla": tabla, "op": "upsert", "pk": pk_de(despues), "valores": despues}, comp(despues))]
    if op == "baja":
        return [({"tabla": tabla, "op": "borrar", "pk": pk_de(antes)}, comp(antes))]
    # cambio
    de, a = comp(antes), comp(despues)
    if pk_de(antes) != pk_de(despues) or de != a:
        return [
            ({"tabla": tabla, "op": "borrar", "pk": pk_de(antes)}, de),
            ({"tabla": tabla, "op": "upsert", "pk": pk_de(despues), "valores": despues}, a),
        ]
    cambiados = {c for c, v in despues.items() if antes.get(c) != v and c not in pk_cols}
    if not cambiados:
        return []
    columnas = mapa.ampliar_con_grupos(tabla, cambiados) - set(pk_cols)
    return [({"tabla": tabla, "op": "upsert", "pk": pk_de(despues), "valores": {c: despues[c] for c in columnas}},
             a)]


def ultima_linea(ruta: Path) -> str | None:
    """La última línea completa de un archivo (None si está vacío o no existe)."""
    if not ruta.exists():
        return None
    with open(ruta, "rb") as f:
        f.seek(0, os.SEEK_END)
        fin = f.tell()
        tramo = 1 << 16
        while True:
            inicio = max(0, fin - tramo)
            f.seek(inicio)
            datos = f.read(fin - inicio)
            corte = datos.rfind(b"\n")
            cuerpo = datos[:corte] if corte >= 0 else b""
            if b"\n" in cuerpo or inicio == 0:
                linea = cuerpo.rsplit(b"\n", 1)[-1].decode("utf-8").strip()
                return linea or None
            tramo *= 4


def _comprobar_diario_propio(cfg: Config, seq: int, ultimo_hash: str) -> None:
    """El diario de este equipo debe seguir terminando en la última línea que escribió."""
    ultima = ultima_linea(cfg.diario_propio)
    if seq == 0 and ultima is None:
        return
    if ultima is None or diario.hash_linea(ultima) != ultimo_hash:
        raise ErrorSincronizacion(
            "El diario de este equipo en la carpeta de sincronización no es el que este equipo dejó (falta, lo han "
            "cambiado o se ha restaurado una copia de la base). No se envía nada: avisa a quien lleve CerenGEST.")


def _anunciar(con, comp: str, anunciados: set[str]) -> dict | None:
    """Primer uso de un compartimento de expediente: se anota en `compartimento_epocas` (el evento va en admin)
    para que los demás socios sepan que existe y deriven su clave."""
    if not comp.startswith("exp:") or comp in anunciados:
        return None
    anunciados.add(comp)
    valores = {"compartimento": comp, "epoca": 1, "desde_hlc": _meta(con, "sync_hlc") or ""}
    con.execute("UPDATE sync_control SET aplicando = 1 WHERE id = 1")
    con.execute("INSERT OR IGNORE INTO compartimento_epocas (compartimento, epoca, desde_hlc) VALUES (?, ?, ?)",
                (comp, 1, valores["desde_hlc"]))
    con.execute("UPDATE sync_control SET aplicando = 0 WHERE id = 1")
    return {"tabla": "compartimento_epocas", "op": "upsert", "pk": {"compartimento": comp, "epoca": 1},
            "valores": valores}


def _enviar(con, cfg: Config, llavero: diario.Llavero, firma: bytes) -> int:
    pendientes = con.execute("SELECT * FROM sync_cambios ORDER BY seq").fetchall()
    if not pendientes:
        return 0
    seq = int(_meta(con, "sync_seq") or 0)
    anterior = _meta(con, "sync_hash") or diario.HASH_CERO
    _comprobar_diario_propio(cfg, seq, anterior)
    pks: dict[str, list[str]] = {}
    # padres borrados en este mismo lote (para saber el expediente de sus hijos)
    borrados = {}
    for f in pendientes:
        if f["op"] == "baja":
            antes = json.loads(f["antes"])
            if "id" in antes:
                borrados[(f["tabla"], antes["id"])] = antes
    anunciados = {c for c, in con.execute("SELECT compartimento FROM compartimento_epocas")}
    lineas: list[str] = []

    def escribir(ev: dict, comp: str) -> None:
        nonlocal seq, anterior
        hlc = _siguiente_hlc(con, cfg.dispositivo)
        ev.update(id=nuevo_id(), hlc=hlc, disp=cfg.dispositivo, usr=cfg.usuario, prog=PROGRAMA)
        pk_txt = _pk_texto(ev["pk"])
        if ev["op"] == "upsert":
            # Qué versión de cada campo pisaba este cambio: quien lo reciba sabe si se había enterado de la suya.
            previas = _versiones(con, ev["tabla"], pk_txt)
            ev["previas"] = {c: previas[c] for c in ev["valores"] if c in previas}
        _guardar_version(con, ev["tabla"], pk_txt, ev["valores"].keys() if ev["op"] == "upsert" else ["*"], hlc)
        clave, etiqueta = llavero.para_escribir(comp)
        seq += 1
        linea = diario.componer(ev, clave=clave, etiqueta=etiqueta, entidad=cfg.entidad, generacion=cfg.generacion,
                                dispositivo=cfg.dispositivo, seq=seq, hash_anterior=anterior, firma=firma)
        anterior = diario.hash_linea(linea)
        lineas.append(linea)

    with transaccion(con):
        for fila in pendientes:
            for ev, comp in _eventos_de_cambio(con, fila, pks, borrados):
                if not llavero.completo:
                    # Equipo limitado: solo escribe en sus compartimentos (lo demás no lo aceptaría nadie) y no
                    # anuncia compartimentos (lo hacen los socios al darle acceso).
                    if llavero.conoce(comp):
                        escribir(ev, comp)
                    continue
                anuncio = _anunciar(con, comp, anunciados)
                if anuncio:
                    escribir(anuncio, mapa.ADMIN)
                    llavero.anadir(comp, 1)
                escribir(ev, comp)
        con.execute("DELETE FROM sync_cambios WHERE seq <= ?", (pendientes[-1]["seq"],))
        _fijar_meta(con, "sync_seq", str(seq))
        _fijar_meta(con, "sync_hash", anterior)
        # Primero se escribe y se fuerza a disco; si falla, la transacción se
        # deshace y los cambios se volverán a enviar en el próximo intento.
        if lineas:
            cfg.diario_propio.parent.mkdir(parents=True, exist_ok=True)
            with open(cfg.diario_propio, "a", encoding="utf-8", newline="\n") as f:
                f.write("".join(l + "\n" for l in lineas))
                f.flush()
                os.fsync(f.fileno())
    return len(lineas)


# --- Aplicar un evento recibido (leer y comprobar los diarios está en sync_recepcion.py) --------------------

def _fila_json(con, tabla: str, columnas: list[str], pk_cols: list[str], pk: dict) -> str | None:
    """La fila como JSON (sin los campos que no van al historial), o None si no existe."""
    pares = ", ".join(f"'{c}', {c}" for c in columnas if c not in CAMPOS_FUERA_DEL_HISTORIAL)
    where = " AND ".join(f"{c} = ?" for c in pk_cols)
    fila = con.execute(f"SELECT json_object({pares}) FROM {tabla} WHERE {where}", [pk[c] for c in pk_cols]).fetchone()
    return fila[0] if fila else None


def _anotar_recibido(con, ev: dict, tabla: str, pk: dict, antes: str | None, despues: str | None) -> None:
    """El historial de un cambio que viene de otro equipo: con su usuario, su equipo y su hora."""
    if antes == despues:
        return
    from datetime import datetime, timezone

    ms, _ = _partir_hlc(ev["hlc"])
    momento = datetime.fromtimestamp(ms / 1000, timezone.utc).isoformat(timespec="seconds")
    op = "alta" if antes is None else ("baja" if despues is None else "cambio")
    con.execute("INSERT INTO sync_historial (momento, usuario, dispositivo, tabla, pk, op, antes, despues)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (momento, ev.get("usr"), ev.get("disp"), tabla, _pk_texto(pk), op, antes, despues))


_COLUMNAS_PARA_NOMBRAR = ("codigo", "numero", "nombre", "titulo", "concepto", "campo", "clave")


def describir_fila(con, tabla: str, pk: dict) -> str:
    """Algo reconocible de una fila para los avisos: su código, nombre o título (o su clave)."""
    columnas = _columnas(con, tabla)
    utiles = [c for c in _COLUMNAS_PARA_NOMBRAR if c in columnas]
    if utiles:
        where = " AND ".join(f"{c} = ?" for c in pk)
        fila = con.execute(f"SELECT {', '.join(utiles)} FROM {tabla} WHERE {where}", list(pk.values())).fetchone()
        if fila:
            partes = [str(v) for v in fila if v not in (None, "")]
            if partes:
                return " · ".join(partes[:2])
    return ", ".join(str(v) for v in pk.values())


def _avisar_cruzados(con, ev: dict, tabla: str, pk: dict, actual: dict, versiones: dict, ganan: dict,
                     propio: str) -> None:
    """Dos personas cambiaron el mismo campo sin enterarse una de la otra: gana la más reciente, pero queda aviso
    en este equipo si el valor que se pierde era el suyo (lo puso este equipo y el otro no lo había visto)."""
    from .sync_recepcion import avisar

    previas = ev.get("previas") or {}
    for campo, nuevo in ganan.items():
        mia = versiones.get(campo, "")
        if (not mia.endswith(f"-{propio}") or previas.get(campo) == mia or campo in CAMPOS_FUERA_DEL_HISTORIAL
                or actual.get(campo) == nuevo):
            continue
        aqui = actual.get(campo)
        texto = (f"{ev.get('usr')} cambió «{campo}» de {tabla} ({describir_fila(con, tabla, pk)}) a «{nuevo}» sin "
                 f"haber visto el cambio de este equipo («{aqui}»). Se queda el suyo, que es el más reciente.")
        avisar(con, "cruzado", texto, tabla=tabla, pk=_pk_texto(pk), campo=campo,
               valor_aqui=json.dumps(aqui, ensure_ascii=False), valor_ganador=json.dumps(nuevo, ensure_ascii=False),
               usuario=ev.get("usr"), dispositivo=ev.get("disp"), hlc=ev["hlc"])


def _aplicar(con, ev: dict, columnas_por_tabla: dict, pks: dict, propio: str | None = None) -> bool:
    """Aplica un evento recibido si gana. `propio`: id de este equipo (para avisar de los cambios cruzados)."""
    tabla = ev["tabla"]
    if tabla not in columnas_por_tabla:
        raise ErrorSincronizacion(f"Tabla desconocida «{tabla}» en el diario: actualiza CerenGEST.")
    pk_cols = pks[tabla]
    pk = ev["pk"]
    if tabla == "metadatos" and pk.get("clave") not in METADATOS_SINCRONIZADOS:
        return False
    pk_txt = _pk_texto(pk)
    versiones = _versiones(con, tabla, pk_txt)
    lapida = versiones.get("*", "")
    hlc = ev["hlc"]

    if tabla in TABLAS_INALTERABLES:
        return _aplicar_inalterable(con, ev, tabla, pk_cols, columnas_por_tabla[tabla])

    if ev["op"] == "borrar":
        if hlc <= max(versiones.values(), default=""):
            return False
        where = " AND ".join(f"{c} = ?" for c in pk_cols)
        if tabla in TABLAS_SOLO_ANADIR:
            raise ErrorSincronizacion(f"El diario intenta borrar en {tabla}, que es de solo añadir.")
        antes = _fila_json(con, tabla, columnas_por_tabla[tabla], pk_cols, pk)
        con.execute(f"DELETE FROM {tabla} WHERE {where}", [pk[c] for c in pk_cols])
        _guardar_version(con, tabla, pk_txt, ["*"], hlc)
        if antes is not None:
            _anotar_recibido(con, ev, tabla, pk, antes, None)
        return True

    valores = ev["valores"]
    desconocidas = set(valores) - set(columnas_por_tabla[tabla])
    if desconocidas:
        raise ErrorSincronizacion(
            f"El diario trae columnas nuevas en {tabla} ({', '.join(sorted(desconocidas))}): actualiza CerenGEST."
        )
    if hlc <= lapida:
        return False
    ganan = {c: v for c, v in valores.items() if hlc > versiones.get(c, "")}
    # Las columnas que viajan juntas ganan o pierden a la vez (nada de base de un equipo y cuota de otro).
    for grupo in mapa.GRUPOS.get(tabla, ()):
        tocadas = grupo & valores.keys()
        if tocadas and any(c not in ganan for c in tocadas):
            for c in tocadas:
                ganan.pop(c, None)
    if not ganan:
        return False

    antes = _fila_json(con, tabla, columnas_por_tabla[tabla], pk_cols, pk)
    if propio and antes is not None:
        _avisar_cruzados(con, ev, tabla, pk, json.loads(antes), versiones, ganan, propio)
    if tabla in TABLAS_SOLO_ANADIR:
        cols = list(valores)
        con.execute(
            f"INSERT OR IGNORE INTO {tabla} ({', '.join(cols)}) VALUES ({', '.join('?' for _ in cols)})",
            [valores[c] for c in cols],
        )
    else:
        where = " AND ".join(f"{c} = ?" for c in pk_cols)
        pk_valores = [pk[c] for c in pk_cols]
        actualizar = [c for c in ganan if c not in pk_cols]
        try:
            if con.execute(f"SELECT 1 FROM {tabla} WHERE {where}", pk_valores).fetchone():
                if actualizar:
                    con.execute(
                        f"UPDATE {tabla} SET {', '.join(f'{c} = ?' for c in actualizar)} WHERE {where}",
                        [ganan[c] for c in actualizar] + pk_valores,
                    )
            else:
                datos = {**pk, **ganan}
                cols = list(datos)
                con.execute(
                    f"INSERT INTO {tabla} ({', '.join(cols)}) VALUES ({', '.join('?' for _ in cols)})",
                    [datos[c] for c in cols],
                )
        except Exception as exc:
            raise ErrorSincronizacion(
                f"No se pudo aplicar un cambio de {tabla} ({pk_txt}) de {ev.get('usr')}: {exc}"
            ) from exc
    _guardar_version(con, tabla, pk_txt, ganan.keys(), hlc)
    _anotar_recibido(con, ev, tabla, pk, antes, _fila_json(con, tabla, columnas_por_tabla[tabla], pk_cols, pk))
    return True


def _aplicar_inalterable(con, ev: dict, tabla: str, pk_cols: list[str], columnas: list[str]) -> bool:
    """Lo expedido (P23): se da de alta si no está; un cambio o un borrado se ignora con aviso."""
    from .sync_recepcion import avisar

    pk = ev["pk"]
    where = " AND ".join(f"{c} = ?" for c in pk_cols)
    actual = con.execute(f"SELECT * FROM {tabla} WHERE {where}", [pk[c] for c in pk_cols]).fetchone()
    quien = f"{ev.get('usr')} (equipo {ev.get('disp')})"
    if ev["op"] == "borrar":
        if actual is not None:
            avisar(con, "inalterable", f"{quien} ha intentado borrar algo de lo expedido ({tabla}, "
                   f"{describir_fila(con, tabla, pk)}). No se ha borrado.", tabla=tabla, pk=_pk_texto(pk),
                   usuario=ev.get("usr"), dispositivo=ev.get("disp"), hlc=ev["hlc"])
        return False
    valores = ev["valores"]
    desconocidas = set(valores) - set(columnas)
    if desconocidas:
        raise ErrorSincronizacion(
            f"El diario trae columnas nuevas en {tabla} ({', '.join(sorted(desconocidas))}): actualiza CerenGEST.")
    if actual is not None:
        if any(actual[c] != v for c, v in valores.items()):
            avisar(con, "inalterable", f"{quien} ha intentado cambiar algo de lo expedido ({tabla}, "
                   f"{describir_fila(con, tabla, pk)}). No se ha cambiado.", tabla=tabla, pk=_pk_texto(pk),
                   usuario=ev.get("usr"), dispositivo=ev.get("disp"), hlc=ev["hlc"])
        return False
    datos = {**pk, **valores}
    cols = list(datos)
    try:
        con.execute(f"INSERT INTO {tabla} ({', '.join(cols)}) VALUES ({', '.join('?' for _ in cols)})",
                    [datos[c] for c in cols])
    except Exception as exc:
        raise ErrorSincronizacion(f"No se pudo aplicar un alta de {tabla} de {ev.get('usr')}: {exc}") from exc
    _guardar_version(con, tabla, _pk_texto(pk), valores.keys(), ev["hlc"])
    _anotar_recibido(con, ev, tabla, pk, None, _fila_json(con, tabla, columnas, pk_cols, pk))
    return True


# --- API pública -------------------------------------------------------------------

@dataclass
class Informe:
    enviados: int = 0
    recibidos: int = 0
    duplicados: list[tuple[str, str, int]] = field(default_factory=list)
    avisos: list[str] = field(default_factory=list)       # lo que ha impedido aplicar algo (ver sync_avisos)
    paquetes: int = 0                                      # paquetes de acceso escritos (B2)
    reenviados: int = 0                                    # cambios reenviados a carpetas de intercambio (B3)
    maestra: bytes | None = None                           # la maestra en uso al terminar (cambia tras rotar, B5)
    generacion_nueva: int | None = None                    # este equipo ha pasado a otra generación (B5)


def asegurar_recepcion(con, cfg: Config) -> None:
    """Clave de recepción de este equipo (para los paquetes de acceso, B5): se crea la primera vez y su pública
    va en `dispositivos` (llega a los demás en `admin`)."""
    from . import claves
    from . import sync_paquetes

    fila = con.execute("SELECT clave_recepcion FROM dispositivos WHERE id = ?", (cfg.dispositivo,)).fetchone()
    privada = claves.leer_recepcion(cfg.entidad, cfg.dispositivo)
    if fila is None or (privada is not None and fila[0] == sync_paquetes.publica_recepcion(privada)):
        return
    if privada is None:
        privada = sync_paquetes.nueva_clave_recepcion()
        claves.guardar_recepcion(cfg.entidad, cfg.dispositivo, privada)
    with transaccion(con):
        con.execute("UPDATE dispositivos SET clave_recepcion = ? WHERE id = ?",
                    (sync_paquetes.publica_recepcion(privada), cfg.dispositivo))


def codigos_duplicados(con) -> list[tuple[str, str, int]]:
    """Códigos repetidos (p. ej. dos equipos sin conexión crearon el mismo expediente o la misma proforma)."""
    filas = con.execute(
        """SELECT 'expedientes', codigo, count(*) FROM expedientes GROUP BY codigo HAVING count(*) > 1
           UNION ALL
           SELECT 'terceros', codigo, count(*) FROM terceros
           WHERE codigo IS NOT NULL GROUP BY codigo HAVING count(*) > 1
           UNION ALL
           SELECT 'proformas', numero, count(*) FROM proformas GROUP BY numero HAVING count(*) > 1"""
    ).fetchall()
    return [tuple(f) for f in filas]


def todo_como_altas(con) -> None:
    """Todo lo existente pasa a los cambios pendientes como altas (primera vez, o generación nueva tras rotar la
    maestra)."""
    con.execute("DELETE FROM sync_cambios")
    for tabla in tablas_sincronizadas(con):
        filtro = ""
        if tabla == "metadatos":
            filtro = " WHERE clave IN (" + ", ".join(f"'{c}'" for c in METADATOS_SINCRONIZADOS) + ")"
        con.execute(
            f"INSERT INTO sync_cambios (tabla, op, despues)"
            f" SELECT '{tabla}', 'alta', {_json_fila(con, tabla, tabla)} FROM {tabla}{filtro}"
        )


def vincular(con, carpeta: Path | str, usuario: str, *, nombre_dispositivo: str = "", primera_vez: bool = True,
             generacion: int = 1, dispositivo: str | None = None) -> Config:
    """Conecta esta copia de la entidad con la carpeta de sincronización.

    primera_vez=True: este equipo sube todo lo que ya tiene (la entidad nace aquí).
    primera_vez=False: este equipo se une a una entidad que ya existe en la carpeta (su base sale de una foto).
    dispositivo (P24, invitación): el identificador con el que este equipo pidió unirse; su clave de firma ya está en
    el almacén y el administrador ya lo dio de alta (si su fila aún no está en la foto, se añade).
    """
    if not _NOMBRE_VALIDO.match(usuario):
        raise ErrorSincronizacion("El usuario debe ir en minúsculas y sin espacios (p. ej. «david»).")
    if configuracion(con):
        raise ErrorSincronizacion("Esta entidad ya está vinculada a una carpeta de sincronización.")
    carpeta = Path(carpeta)
    if not carpeta.is_dir():
        if not carpeta.parent.is_dir():
            raise ErrorSincronizacion(f"No se encuentra la carpeta {carpeta.parent}: ¿está bien escrita y está "
                                      "Dropbox en marcha?")
        carpeta.mkdir()
    id_entidad = _meta(con, "id")
    carpeta_entidad = carpeta / id_entidad
    if primera_vez and carpeta_entidad.exists() and any(carpeta_entidad.rglob(f"*{EXTENSION_DIARIO}")):
        raise ErrorSincronizacion(
            f"Ya hay diarios de «{id_entidad}» en {carpeta}. Para usar la entidad en este equipo, únete a ella."
        )
    # Clave de firma de este equipo: la privada al almacén de Windows; la pública viaja en `dispositivos`.
    from . import claves

    if dispositivo:
        firma = claves.leer_firma(id_entidad, dispositivo)
        if firma is None:
            raise ErrorSincronizacion("Falta en este equipo la clave de firma con la que pidió unirse.")
    else:
        dispositivo = nuevo_id()
        firma = diario.nueva_clave_firma()
        claves.guardar_firma(id_entidad, dispositivo, firma)
    with transaccion(con):
        _fijar_meta(con, "sync_carpeta", str(carpeta))
        _fijar_meta(con, "sync_usuario", usuario)
        _fijar_meta(con, "sync_dispositivo", dispositivo)
        _fijar_meta(con, "sync_generacion", str(generacion))
        _fijar_meta(con, "sync_seq", "0")
        _fijar_meta(con, "sync_hash", diario.HASH_CERO)
        if primera_vez:
            todo_como_altas(con)
        if not con.execute("SELECT 1 FROM usuarios WHERE id = ?", (usuario,)).fetchone():
            con.execute("INSERT INTO usuarios (id, nombre, creado) VALUES (?, ?, ?)", (usuario, usuario, ahora()))
        con.execute(
            "INSERT INTO dispositivos (id, usuario_id, nombre, creado, clave_firma) VALUES (?, ?, ?, ?, ?)"
            " ON CONFLICT(id) DO NOTHING",
            (dispositivo, usuario, nombre_dispositivo or os.environ.get("COMPUTERNAME", "equipo"), ahora(),
             diario.publica_de(firma)),
        )
    return configuracion(con)


def comprobar_si_eliminada(con, cfg: Config) -> None:
    """P24: si un socio eliminó la entidad para todos, aquí no se escribe nada más: se anota (Inicio lo dice) y se
    para con el motivo."""
    from . import quitar_entidad

    marca = quitar_entidad.leer_marca(con, cfg.carpeta_entidad)
    if marca is None:
        return
    with transaccion(con):
        _fijar_meta(con, "eliminada_para_todos", json.dumps(marca, ensure_ascii=False))
    raise ErrorSincronizacion(quitar_entidad.texto_marca(marca))


def sincronizar(con, clave_entidad: bytes) -> Informe:
    """Envía los cambios de este equipo y aplica los de los demás.

    `clave_entidad` es la maestra (equipo de socio). Un diario que no supera las comprobaciones no se aplica:
    queda en `sync_avisos` y en `Informe.avisos`; el resto sí se aplica.
    """
    from . import claves, entidad
    from . import sync_accesos, sync_fotos, sync_paquetes, sync_recepcion, sync_reenvio

    if entidad.es_limitada(con):
        from . import sync_limitado

        return sync_limitado.sincronizar(con)
    cfg = configuracion(con)
    if cfg is None:
        raise ErrorSincronizacion("Esta entidad no está vinculada a ninguna carpeta de sincronización.")
    if not cfg.carpeta.exists():
        raise ErrorSincronizacion(f"No se encuentra la carpeta de sincronización {cfg.carpeta}.")
    comprobar_si_eliminada(con, cfg)
    if clave_entidad is None:
        raise ErrorSincronizacion("Este equipo no tiene la clave de la entidad.")
    firma = claves.leer_firma(cfg.entidad, cfg.dispositivo)
    propia = con.execute("SELECT clave_firma FROM dispositivos WHERE id = ?", (cfg.dispositivo,)).fetchone()
    if firma is None or not propia or propia[0] != diario.publica_de(firma):
        raise ErrorSincronizacion("Falta en este equipo su clave de firma de la sincronización (o no es la suya): "
                                  "vuelve a unir este equipo a la entidad.")
    informe = Informe()
    from . import sync_rotacion

    # B5: si otro socio ha cambiado la maestra, este equipo pasa a la generación nueva (y a la maestra nueva).
    clave_entidad, cfg = sync_rotacion.revisar(con, cfg, clave_entidad, firma, informe)
    informe.maestra = clave_entidad
    asegurar_recepcion(con, cfg)
    sync_accesos.actualizar_contactos(con)
    llavero = diario.llavero_de_socio(con, clave_entidad)
    # Primero enviar: así lo local tiene sello antes de comparar con lo recibido.
    informe.enviados = _enviar(con, cfg, llavero, firma)
    informe.recibidos, avisos = sync_recepcion.recibir(con, cfg, llavero)
    informe.avisos += avisos
    # Equipos con acceso limitado (B2, B3): paquetes al día y reenvío de lo suyo a su carpeta de intercambio.
    informe.paquetes = sync_paquetes.escribir_paquetes(con, cfg, clave_entidad, firma)
    llavero = diario.llavero_de_socio(con, clave_entidad)
    informe.reenviados, avisos = sync_reenvio.reenviar(con, cfg, llavero, firma)
    informe.avisos += avisos
    informe.enviados += _enviar(con, cfg, llavero, firma)       # lo que acaban de anotar los paquetes
    informe.duplicados = codigos_duplicados(con)

    if llavero.completo and sync_fotos.toca(cfg):
        try:
            sync_fotos.hacer(con, cfg, clave_entidad)
        except Exception as exc:          # sin foto se sigue sincronizando; se intenta otra vez la próxima
            informe.avisos.append(f"No se ha podido hacer la foto del mes de la entidad: {exc}")
    return informe


# --- Estado (para la pantalla y la cabecera; en `metadatos`, propio de este equipo) ----------------------------

def anotar_estado(con, *, informe: Informe | None = None, error: str | None = None) -> None:
    momento = ahora()
    with transaccion(con):
        _fijar_meta(con, "sync_ultimo_intento", momento)
        if error is not None:
            _fijar_meta(con, "sync_ultimo_error", error)
        else:
            con.execute("DELETE FROM metadatos WHERE clave = 'sync_ultimo_error'")
            _fijar_meta(con, "sync_ultimo_ok", momento)
            if informe and informe.enviados:
                _fijar_meta(con, "sync_ultimo_envio", momento)
            if informe and informe.recibidos:
                _fijar_meta(con, "sync_ultima_recepcion", momento)


def estado(con) -> dict | None:
    """Cómo va la sincronización de este equipo (None si la entidad no está vinculada).

    `color`: «bien» (última vuelta sin error y sin avisos), «aviso» (hay avisos sin revisar) o «mal» (la última
    vuelta falló o nunca ha ido bien).
    """
    cfg = configuracion(con)
    if cfg is None:
        return None
    datos = {c: _meta(con, f"sync_{c}") for c in ("ultimo_intento", "ultimo_ok", "ultimo_error", "ultimo_envio",
                                                    "ultima_recepcion")}
    avisos = con.execute("SELECT count(*) FROM sync_avisos WHERE revisado IS NULL").fetchone()[0]
    pendientes = con.execute("SELECT count(*) FROM sync_cambios").fetchone()[0]
    color = "mal" if datos["ultimo_error"] or not datos["ultimo_ok"] else ("aviso" if avisos else "bien")
    return {**datos, "config": cfg, "avisos": avisos, "pendientes": pendientes, "color": color}


def equipos(con) -> list[dict]:
    """Equipos dados de alta, con su usuario, su último cambio conocido aquí y la versión del programa con la que
    lo mandó (P16). `estado`: «igual», «anterior», «posterior» o None si aún no se sabe."""
    from . import version

    ultimos = dict(con.execute("SELECT dispositivo, max(momento) FROM sync_historial"
                               " WHERE dispositivo IS NOT NULL GROUP BY dispositivo").fetchall())
    propio = _meta(con, "sync_dispositivo")
    versiones = version.de_los_equipos(con)
    lista = []
    for f in con.execute("SELECT * FROM dispositivos ORDER BY creado").fetchall():
        este = f["id"] == propio
        conocida = versiones.get(f["id"])
        lista.append({"id": f["id"], "usuario": f["usuario_id"], "nombre": f["nombre"], "creado": f["creado"],
                      "ultimo": ultimos.get(f["id"]), "este": este, "activo": bool(f["activo"]),
                      "version": PROGRAMA if este else (conocida["version"] if conocida else None),
                      "estado": "igual" if este else (conocida["estado"] if conocida else None)})
    return lista


def equipos_sin_actualizar(con) -> dict[str, list[str]]:
    """Nombres de los equipos activos con una versión del programa anterior a la de este («anteriores») y con una
    posterior («posteriores»: es este el que hay que actualizar)."""
    lista = [e for e in equipos(con) if e["activo"] and not e["este"]]
    return {"anteriores": [e["nombre"] for e in lista if e["estado"] == "anterior"],
            "posteriores": [e["nombre"] for e in lista if e["estado"] == "posterior"]}


def estrenar_equipo(con) -> None:
    """Tras restaurar una copia de una base sincronizada: este equipo sigue con otro nombre en la sincronización.

    Su diario anterior ya tiene líneas que la copia no conoce, así que no se puede seguir escribiendo en él: pasa a
    leerse como el de otro equipo (desde el principio; lo que la copia ya tiene no cambia nada) y este equipo
    estrena identificador, clave de firma y diario. Lo que la copia tenía pendiente de enviar se descarta: si se
    envió, vuelve con el diario anterior.
    """
    from . import claves

    cfg = configuracion(con)
    if cfg is None:
        return
    dispositivo = nuevo_id()
    firma = diario.nueva_clave_firma()
    claves.guardar_firma(cfg.entidad, dispositivo, firma)
    nombre = con.execute("SELECT nombre FROM dispositivos WHERE id = ?", (cfg.dispositivo,)).fetchone()
    with transaccion(con):
        con.execute("DELETE FROM sync_cambios")
        _fijar_meta(con, "sync_dispositivo", dispositivo)
        _fijar_meta(con, "sync_seq", "0")
        _fijar_meta(con, "sync_hash", diario.HASH_CERO)
        con.execute(
            "INSERT INTO dispositivos (id, usuario_id, nombre, creado, clave_firma) VALUES (?, ?, ?, ?, ?)",
            (dispositivo, cfg.usuario, f"{nombre[0] if nombre else 'equipo'} (restaurado)", ahora(),
             diario.publica_de(firma)),
        )
