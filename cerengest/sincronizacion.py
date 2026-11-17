"""Sincronización entre equipos mediante diarios de cambios cifrados en Dropbox.

Funcionamiento
--------------
1. Captura: disparadores en la base anotan en `sync_cambios` cada alta, cambio
   o baja hecha en este equipo. No hace falta tocar las funciones de negocio.
2. Envío: `sincronizar()` convierte esos cambios en eventos, les pone un sello
   de reloj (HLC), los cifra y los AÑADE al final del diario de este equipo:
       <carpeta>/<entidad>/<usuario>/<dispositivo>.cglog
   Cada equipo solo escribe en su propio archivo, así Dropbox nunca genera
   «copias en conflicto». Nunca se modifica una línea ya escrita.
3. Recepción: se leen las líneas nuevas de todos los diarios y se aplican en
   orden de reloj. Gana el cambio más reciente, campo a campo: si en un PC se
   cambia el teléfono de un cliente y en otro su email, se conservan los dos.

Reloj HLC (hybrid logical clock): combina la hora del equipo con un contador
y avanza siempre por encima de cualquier sello recibido, de modo que el orden
es el mismo en todos los equipos aunque sus relojes no estén en hora.
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import time
from dataclasses import dataclass, field
from pathlib import Path

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from .bd import ahora, nuevo_id, transaccion

EXTENSION_DIARIO = ".cglog"
VERSION_DIARIO = "1"
TABLAS_SOLO_ANADIR = {"asientos", "apuntes"}
# Datos de `metadatos` que son de la entidad (se sincronizan). El resto es
# configuración local de cada equipo (carpeta, dispositivo, versión...).
METADATOS_SINCRONIZADOS = ("id", "nombre", "tipo", "creada", "ejercicio_cerrado_hasta",
                           # Datos del estudio para documentos (fase 2)
                           "nif", "direccion", "cp", "municipio", "provincia", "telefono", "email", "web", "iban",
                           # Datos para los modelos de la AEAT (fase 8)
                           "iae", "contacto_fiscal", "representante_nif", "representante_nombre",
                           "url_verifactu")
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
CAMPOS_FUERA_DEL_HISTORIAL = ("contrasena",)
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

    @property
    def carpeta_entidad(self) -> Path:
        return self.carpeta / self.entidad

    @property
    def diario_propio(self) -> Path:
        return self.carpeta_entidad / self.usuario / f"{self.dispositivo}{EXTENSION_DIARIO}"


def configuracion(con) -> Config | None:
    carpeta = _meta(con, "sync_carpeta")
    if not carpeta:
        return None
    return Config(_meta(con, "id"), Path(carpeta), _meta(con, "sync_usuario"), _meta(con, "sync_dispositivo"))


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


# --- Cifrado del diario ---------------------------------------------------------

class Cifrador:
    """AES-256-GCM con una clave derivada de la clave de la entidad."""

    def __init__(self, clave_entidad: bytes, id_entidad: str):
        clave = HKDF(
            algorithm=hashes.SHA256(), length=32, salt=None, info=b"CerenGEST diario v1"
        ).derive(clave_entidad)
        self._aes = AESGCM(clave)
        self._aad = f"CerenGEST:{id_entidad}".encode()
        self.id_clave = hashlib.sha256(clave).hexdigest()[:8]

    def cifrar(self, evento: dict) -> str:
        nonce = os.urandom(12)
        datos = json.dumps(evento, ensure_ascii=False, separators=(",", ":")).encode()
        cifrado = self._aes.encrypt(nonce, datos, self._aad)
        return f"{VERSION_DIARIO}:{self.id_clave}:{base64.b64encode(nonce + cifrado).decode()}"

    def descifrar(self, linea: str, archivo: str) -> dict:
        try:
            version, id_clave, cuerpo = linea.split(":", 2)
        except ValueError as exc:
            raise ErrorSincronizacion(f"Línea con formato incorrecto en {archivo}.") from exc
        if version != VERSION_DIARIO:
            raise ErrorSincronizacion(f"{archivo} usa un formato más nuevo: actualiza CerenGEST.")
        if id_clave != self.id_clave:
            raise ErrorSincronizacion(
                f"{archivo} está cifrado con otra clave de la entidad (¿se cambió la clave?)."
            )
        try:
            crudo = base64.b64decode(cuerpo.strip(), validate=True)
            datos = self._aes.decrypt(crudo[:12], crudo[12:], self._aad)
        except Exception as exc:
            raise ErrorSincronizacion(f"Una línea de {archivo} está dañada o manipulada.") from exc
        return json.loads(datos)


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

def _eventos_de_cambio(con, fila, pks: dict[str, list[str]]) -> list[dict]:
    tabla, op = fila["tabla"], fila["op"]
    antes = json.loads(fila["antes"]) if fila["antes"] else None
    despues = json.loads(fila["despues"]) if fila["despues"] else None
    pk_cols = pks.setdefault(tabla, _clave_primaria(con, tabla))
    pk_de = lambda fila_: {c: fila_[c] for c in pk_cols}  # noqa: E731

    if op == "alta":
        return [{"tabla": tabla, "op": "upsert", "pk": pk_de(despues), "valores": despues}]
    if op == "baja":
        return [{"tabla": tabla, "op": "borrar", "pk": pk_de(antes)}]
    # cambio
    if pk_de(antes) != pk_de(despues):
        return [
            {"tabla": tabla, "op": "borrar", "pk": pk_de(antes)},
            {"tabla": tabla, "op": "upsert", "pk": pk_de(despues), "valores": despues},
        ]
    cambiados = {c: v for c, v in despues.items() if antes.get(c) != v and c not in pk_cols}
    if not cambiados:
        return []
    return [{"tabla": tabla, "op": "upsert", "pk": pk_de(despues), "valores": cambiados}]


def _enviar(con, cfg: Config, cifrador: Cifrador) -> int:
    pendientes = con.execute("SELECT * FROM sync_cambios ORDER BY seq").fetchall()
    if not pendientes:
        return 0
    pks: dict[str, list[str]] = {}
    lineas: list[str] = []
    with transaccion(con):
        for fila in pendientes:
            for ev in _eventos_de_cambio(con, fila, pks):
                hlc = _siguiente_hlc(con, cfg.dispositivo)
                ev.update(id=nuevo_id(), hlc=hlc, disp=cfg.dispositivo, usr=cfg.usuario)
                pk_txt = _pk_texto(ev["pk"])
                if ev["op"] == "upsert":
                    _guardar_version(con, ev["tabla"], pk_txt, ev["valores"].keys(), hlc)
                else:
                    _guardar_version(con, ev["tabla"], pk_txt, ["*"], hlc)
                lineas.append(cifrador.cifrar(ev))
        con.execute("DELETE FROM sync_cambios WHERE seq <= ?", (pendientes[-1]["seq"],))
        # Primero se escribe y se fuerza a disco; si falla, la transacción se
        # deshace y los cambios se volverán a enviar en el próximo intento.
        if lineas:
            cfg.diario_propio.parent.mkdir(parents=True, exist_ok=True)
            with open(cfg.diario_propio, "a", encoding="utf-8", newline="\n") as f:
                f.write("".join(l + "\n" for l in lineas))
                f.flush()
                os.fsync(f.fileno())
    return len(lineas)


# --- Recepción -----------------------------------------------------------------------

def _diarios(cfg: Config) -> list[tuple[str, Path]]:
    """Diarios válidos de la entidad. Ignora copias en conflicto y archivos ajenos."""
    if not cfg.carpeta_entidad.exists():
        return []
    encontrados = []
    for carpeta_usuario in sorted(cfg.carpeta_entidad.iterdir()):
        if not carpeta_usuario.is_dir() or not _NOMBRE_VALIDO.match(carpeta_usuario.name):
            continue
        for archivo in sorted(carpeta_usuario.glob(f"*{EXTENSION_DIARIO}")):
            if _NOMBRE_VALIDO.match(archivo.stem):
                encontrados.append((f"{carpeta_usuario.name}/{archivo.name}", archivo))
    return encontrados


def _leer_nuevas(con, rel: str, ruta: Path) -> tuple[list[str], int]:
    fila = con.execute("SELECT posicion FROM sync_lecturas WHERE archivo = ?", (rel,)).fetchone()
    posicion = fila[0] if fila else 0
    tamano = ruta.stat().st_size
    if tamano < posicion:
        raise ErrorSincronizacion(
            f"El diario {rel} es más corto que la última vez: alguien lo ha modificado o "
            "restaurado. Revisa la carpeta de Dropbox antes de continuar."
        )
    with open(ruta, "rb") as f:
        f.seek(posicion)
        datos = f.read()
    # Solo líneas completas: Dropbox puede estar a mitad de descargar el archivo.
    corte = datos.rfind(b"\n") + 1
    lineas = [l.strip() for l in datos[:corte].decode("utf-8").split("\n") if l.strip()]
    return lineas, posicion + corte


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


def _aplicar(con, ev: dict, columnas_por_tabla: dict, pks: dict) -> bool:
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
    if not ganan:
        return False

    antes = _fila_json(con, tabla, columnas_por_tabla[tabla], pk_cols, pk)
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


def _recibir(con, cfg: Config, cifrador: Cifrador) -> int:
    eventos: list[dict] = []
    posiciones: dict[str, int] = {}
    for rel, ruta in _diarios(cfg):
        lineas, nueva_pos = _leer_nuevas(con, rel, ruta)
        eventos.extend(cifrador.descifrar(l, rel) for l in lineas)
        posiciones[rel] = nueva_pos
    if not eventos and not posiciones:
        return 0
    eventos.sort(key=lambda e: e["hlc"])

    columnas_por_tabla = {t: _columnas(con, t) for t in tablas_sincronizadas(con)}
    pks = {t: _clave_primaria(con, t) for t in columnas_por_tabla}
    aplicados = 0
    # Las claves ajenas se desactivan mientras se aplica el lote: el orden entre
    # registros relacionados de distintos equipos ya lo garantiza el reloj.
    con.execute("PRAGMA foreign_keys = OFF")
    try:
        with transaccion(con):
            con.execute("UPDATE sync_control SET aplicando = 1 WHERE id = 1")
            for ev in eventos:
                _observar_hlc(con, ev["hlc"])
                aplicados += _aplicar(con, ev, columnas_por_tabla, pks)
            con.executemany(
                "INSERT INTO sync_lecturas (archivo, posicion) VALUES (?, ?)"
                " ON CONFLICT(archivo) DO UPDATE SET posicion = excluded.posicion",
                list(posiciones.items()),
            )
            con.execute("UPDATE sync_control SET aplicando = 0 WHERE id = 1")
    finally:
        con.execute("PRAGMA foreign_keys = ON")
    return aplicados


# --- API pública -------------------------------------------------------------------

@dataclass
class Informe:
    enviados: int = 0
    recibidos: int = 0
    duplicados: list[tuple[str, str, int]] = field(default_factory=list)


def codigos_duplicados(con) -> list[tuple[str, str, int]]:
    """Códigos repetidos (p. ej. dos equipos sin conexión crearon el mismo expediente)."""
    filas = con.execute(
        """SELECT 'expedientes', codigo, count(*) FROM expedientes GROUP BY codigo HAVING count(*) > 1
           UNION ALL
           SELECT 'terceros', codigo, count(*) FROM terceros
           WHERE codigo IS NOT NULL GROUP BY codigo HAVING count(*) > 1"""
    ).fetchall()
    return [tuple(f) for f in filas]


def vincular(con, carpeta: Path | str, usuario: str, *, nombre_dispositivo: str = "", primera_vez: bool = True) -> Config:
    """Conecta esta copia de la entidad con la carpeta de sincronización.

    primera_vez=True: este equipo sube todo lo que ya tiene (la entidad nace aquí).
    primera_vez=False: este equipo se une a una entidad que ya existe en la carpeta.
    """
    if not _NOMBRE_VALIDO.match(usuario):
        raise ErrorSincronizacion("El usuario debe ir en minúsculas y sin espacios (p. ej. «david»).")
    if configuracion(con):
        raise ErrorSincronizacion("Esta entidad ya está vinculada a una carpeta de sincronización.")
    carpeta = Path(carpeta)
    id_entidad = _meta(con, "id")
    carpeta_entidad = carpeta / id_entidad
    if primera_vez and carpeta_entidad.exists() and any(carpeta_entidad.rglob(f"*{EXTENSION_DIARIO}")):
        raise ErrorSincronizacion(
            f"Ya hay diarios de «{id_entidad}» en {carpeta}. Para usar la entidad en este equipo, únete a ella."
        )
    dispositivo = nuevo_id()
    with transaccion(con):
        _fijar_meta(con, "sync_carpeta", str(carpeta))
        _fijar_meta(con, "sync_usuario", usuario)
        _fijar_meta(con, "sync_dispositivo", dispositivo)
        if primera_vez:
            # Todo lo existente pasa al diario como altas.
            con.execute("DELETE FROM sync_cambios")
            for tabla in tablas_sincronizadas(con):
                filtro = ""
                if tabla == "metadatos":
                    filtro = " WHERE clave IN (" + ", ".join(f"'{c}'" for c in METADATOS_SINCRONIZADOS) + ")"
                con.execute(
                    f"INSERT INTO sync_cambios (tabla, op, despues)"
                    f" SELECT '{tabla}', 'alta', {_json_fila(con, tabla, tabla)} FROM {tabla}{filtro}"
                )
        if not con.execute("SELECT 1 FROM usuarios WHERE id = ?", (usuario,)).fetchone():
            con.execute("INSERT INTO usuarios (id, nombre, creado) VALUES (?, ?, ?)", (usuario, usuario, ahora()))
        con.execute(
            "INSERT INTO dispositivos (id, usuario_id, nombre, creado) VALUES (?, ?, ?, ?)",
            (dispositivo, usuario, nombre_dispositivo or os.environ.get("COMPUTERNAME", "equipo"), ahora()),
        )
    return configuracion(con)


def sincronizar(con, clave_entidad: bytes) -> Informe:
    """Envía los cambios de este equipo y aplica los de los demás."""
    cfg = configuracion(con)
    if cfg is None:
        raise ErrorSincronizacion("Esta entidad no está vinculada a ninguna carpeta de sincronización.")
    if not cfg.carpeta.exists():
        raise ErrorSincronizacion(f"No se encuentra la carpeta de sincronización {cfg.carpeta}.")
    cifrador = Cifrador(clave_entidad, cfg.entidad)
    informe = Informe()
    # Primero enviar: así lo local tiene sello antes de comparar con lo recibido.
    informe.enviados = _enviar(con, cfg, cifrador)
    informe.recibidos = _recibir(con, cfg, cifrador)
    informe.duplicados = codigos_duplicados(con)
    return informe
