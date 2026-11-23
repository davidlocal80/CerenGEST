"""Recepción de los diarios de los demás equipos (P6, formato versión 2).

Para cada diario de otro equipo, antes de aplicar nada, se comprueba:

- que sigue empezando por lo ya leído (si no, lo han recortado o sustituido);
- que las líneas nuevas van numeradas sin huecos y encadenadas por su hash;
- que todas van firmadas por un equipo dado de alta (el alta de un equipo llega en su propio diario, cifrada con la
  clave `admin`, que solo tienen los socios);
- que se descifran con la clave del compartimento que dicen, que el evento es de ese equipo y de su usuario, y que la
  tabla es del módulo de ese compartimento;
- que su reloj no va más de 24 horas por delante del de este equipo.

Cualquier fallo detiene **ese** archivo (no se aplica nada de él ni se da por leído) y deja un aviso en
`sync_avisos`; los demás archivos se aplican. Las líneas se aplican todas juntas por orden de reloj.
"""

from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from pathlib import Path

from . import sync_diario as diario
from . import sync_mapa as mapa
from .bd import ahora, transaccion
from .sincronizacion import (EXTENSION_DIARIO, _NOMBRE_VALIDO, Config, _aplicar, _clave_primaria, _columnas,
                             _observar_hlc, _partir_hlc, tablas_sincronizadas)

MARGEN_RELOJ_MS = 24 * 3600 * 1000


@dataclass
class _Archivo:
    rel: str
    ruta: Path
    usuario: str
    dispositivo: str
    lineas: list[diario.Linea] = field(default_factory=list)
    posicion: int = 0
    seq: int = 0
    hash: str = diario.HASH_CERO
    eventos: list[tuple[dict, str]] = field(default_factory=list)     # (evento, compartimento)
    descifradas: set[int] = field(default_factory=set)
    error: str | None = None
    clase_error: str = "archivo"
    canal: str = ""            # «a:<usuario>»: reenvío de un socio a la carpeta de intercambio de un colaborador
    reenvio: bool = False      # lo lee un equipo limitado: trae cambios de otros equipos, reenviados por un socio
    limitado: bool = False     # diario de un equipo con acceso limitado (lo lee un socio y lo valida, B4)


class _Rechazo(Exception):
    def __init__(self, archivo: _Archivo, texto: str):
        super().__init__(texto)
        self.archivo, self.texto = archivo, texto


# --- Avisos (locales de este equipo) ---------------------------------------------------------------

def avisar(con, clase: str, texto: str, **campos) -> None:
    """Anota un aviso salvo que ya haya uno igual sin revisar."""
    if con.execute("SELECT 1 FROM sync_avisos WHERE revisado IS NULL AND clase = ? AND texto = ?"
                   " AND archivo IS ?", (clase, texto, campos.get("archivo"))).fetchone():
        return
    columnas = ["momento", "clase", "texto", *campos]
    with transaccion(con):
        con.execute(f"INSERT INTO sync_avisos ({', '.join(columnas)}) VALUES ({', '.join('?' for _ in columnas)})",
                    [ahora(), clase, texto, *campos.values()])


def avisos(con, *, pendientes: bool = True, clase: str | None = None) -> list:
    sql = "SELECT * FROM sync_avisos WHERE 1 = 1"
    args: list = []
    if pendientes:
        sql += " AND revisado IS NULL"
    if clase:
        sql += " AND clase = ?"
        args.append(clase)
    return con.execute(sql + " ORDER BY id DESC", args).fetchall()


# --- Lectura y comprobación de cada archivo ---------------------------------------------------------

def _diarios(cfg: Config, limitado: bool = False) -> list[_Archivo]:
    """Diarios de los demás equipos en la generación actual. Ignora copias en conflicto y archivos ajenos.

    En un equipo limitado, `cfg.carpeta` es su carpeta de intercambio: lee lo que le reenvían los socios (cada
    uno en su carpeta de usuario), no lo de su propio usuario."""
    if not cfg.carpeta_generacion.exists():
        return []
    encontrados = []
    for carpeta_usuario in sorted(cfg.carpeta_generacion.iterdir()):
        if not carpeta_usuario.is_dir() or not _NOMBRE_VALIDO.match(carpeta_usuario.name):
            continue
        if limitado and carpeta_usuario.name == cfg.usuario:
            continue
        for ruta in sorted(carpeta_usuario.glob(f"*{EXTENSION_DIARIO}")):
            if not _NOMBRE_VALIDO.match(ruta.stem):
                continue
            if carpeta_usuario.name == cfg.usuario and ruta.stem == cfg.dispositivo:
                continue                                     # el propio: ya está aplicado
            encontrados.append(_Archivo(f"{carpeta_usuario.name}/{ruta.name}", ruta, carpeta_usuario.name,
                                        ruta.stem, canal=f"a:{cfg.usuario}" if limitado else "",
                                        reenvio=limitado))
    return encontrados


def _diarios_intercambio(con, cfg: Config) -> list[_Archivo]:
    """Diarios que los equipos limitados escriben en su carpeta de intercambio (los lee un equipo de socio)."""
    from .sync_accesos import intercambios

    encontrados = []
    for usuario, carpeta in intercambios(con, cfg.carpeta):
        dentro = carpeta / cfg.entidad / f"g{cfg.generacion}" / usuario
        if not dentro.is_dir():
            continue
        for ruta in sorted(dentro.glob(f"*{EXTENSION_DIARIO}")):
            if _NOMBRE_VALIDO.match(ruta.stem):
                encontrados.append(_Archivo(f"x:{usuario}/{ruta.name}", ruta, usuario, ruta.stem, limitado=True))
    return encontrados


def _leer(con, a: _Archivo) -> None:
    """Las líneas nuevas y completas de un archivo, comprobando que sigue la cadena de lo ya leído."""
    fila = con.execute("SELECT posicion, seq, hash FROM sync_lecturas WHERE archivo = ?", (a.rel,)).fetchone()
    posicion, seq, anterior = (fila[0], fila[1], fila[2]) if fila else (0, 0, diario.HASH_CERO)
    with open(a.ruta, "rb") as f:
        datos = f.read()
    if len(datos) < posicion:
        raise diario.ErrorDiario("es más corto que la última vez: lo han recortado o sustituido")
    if posicion:
        previo = datos[:posicion].rstrip(b"\n").rsplit(b"\n", 1)[-1].decode("utf-8", "replace").strip()
        if diario.hash_linea(previo) != anterior:
            raise diario.ErrorDiario("ya no contiene lo que se leyó la última vez: lo han cambiado o sustituido")
    nuevos = datos[posicion:]
    corte = nuevos.rfind(b"\n") + 1      # solo líneas completas: Dropbox puede estar a mitad de bajarlo
    for texto in nuevos[:corte].decode("utf-8").split("\n"):
        texto = texto.strip()
        if not texto:
            continue
        linea = diario.partir(texto)
        if linea.seq != seq + 1:
            raise diario.ErrorDiario(f"falta o sobra una línea (se esperaba la {seq + 1} y viene la {linea.seq})")
        if linea.hash_anterior != anterior:
            raise diario.ErrorDiario(f"la línea {linea.seq} no sigue a la anterior (líneas quitadas, cambiadas de "
                                     "orden o copiadas de otro archivo)")
        a.lineas.append(linea)
        seq, anterior = linea.seq, diario.hash_linea(texto)
    a.posicion, a.seq, a.hash = posicion + corte, seq, anterior


def _descifrar_todo(archivos: list[_Archivo], llavero: diario.Llavero, cfg: Config) -> None:
    """Descifra lo que se pueda. Varias pasadas: un compartimento de expediente se anuncia en `admin` (en
    `compartimento_epocas`) antes de usarse, quizá en otro archivo."""
    progreso = True
    while progreso:
        progreso = False
        for a in archivos:
            if a.error:
                continue
            for linea in a.lineas:
                if linea.seq in a.descifradas:
                    continue
                hallado = llavero.buscar(linea.etiqueta)
                if not hallado:
                    continue
                comp, clave = hallado
                try:
                    ev = diario.descifrar(linea, clave, entidad=cfg.entidad, generacion=cfg.generacion,
                                          dispositivo=a.dispositivo, canal=a.canal)
                except diario.ErrorDiario as exc:
                    a.error = str(exc)
                    break
                a.descifradas.add(linea.seq)
                a.eventos.append((ev, comp))
                if comp == mapa.ADMIN and ev.get("tabla") == "compartimento_epocas" and ev.get("op") == "upsert":
                    llavero.anadir(ev["pk"]["compartimento"], int(ev["pk"]["epoca"]))
                    progreso = True


def _clave_publica(con, a: _Archivo) -> str | None:
    """Clave pública de firma del equipo del archivo: la de `dispositivos` o, si aún no está dado de alta aquí, la
    de su alta en su propio diario (cifrada con la clave `admin`)."""
    fila = con.execute("SELECT usuario_id, clave_firma FROM dispositivos WHERE id = ?", (a.dispositivo,)).fetchone()
    if a.limitado or a.reenvio:
        # Un equipo limitado lo da de alta un socio; lo reenviado solo vale si lo firma un equipo de socio.
        if not fila or not fila[1] or fila[0] != a.usuario:
            return None
        if a.reenvio:
            from . import usuarios

            return fila[1] if usuarios.es_socio(con, a.usuario) else None
        return fila[1]
    if fila and fila[1]:
        activo = con.execute("SELECT activo FROM dispositivos WHERE id = ?", (a.dispositivo,)).fetchone()[0]
        return fila[1] if fila[0] == a.usuario and activo else None
    for ev, comp in a.eventos:
        if (comp == mapa.ADMIN and ev.get("tabla") == "dispositivos" and ev.get("op") == "upsert"
                and ev["pk"].get("id") == a.dispositivo and ev["valores"].get("clave_firma")
                and ev["valores"].get("usuario_id", a.usuario) == a.usuario):
            return ev["valores"]["clave_firma"]
    return None


def _comprobar(con, a: _Archivo, llavero: diario.Llavero) -> None:
    if llavero.completo and len(a.descifradas) != len(a.lineas):
        raise diario.ErrorDiario("tiene líneas que este equipo no sabe descifrar (¿otra clave de la entidad?)")
    publica = _clave_publica(con, a)
    if publica is None:
        raise diario.ErrorDiario("lo firma un equipo que no está dado de alta en la entidad")
    for linea in a.lineas:
        if not diario.firma_valida(linea, publica):
            raise diario.ErrorDiario(f"la firma de la línea {linea.seq} no es válida")
    limite = int(time.time() * 1000) + MARGEN_RELOJ_MS
    for ev, comp in a.eventos:
        if not a.reenvio and (ev.get("disp") != a.dispositivo or ev.get("usr") != a.usuario):
            raise diario.ErrorDiario("trae cambios a nombre de otro equipo o de otro usuario")
        tabla = ev.get("tabla")
        try:
            sitio = mapa.sitio(tabla)
        except mapa.SinCompartimento:
            raise diario.ErrorDiario(f"trae la tabla «{tabla}», que este programa no conoce: actualiza CerenGEST")
        if mapa.partes(comp)[0] != sitio.modulo and not a.limitado:     # (limitado: se rechaza ese cambio, B4)
            raise diario.ErrorDiario(f"trae un cambio de {tabla} cifrado con la clave de otro compartimento")
        if _partir_hlc(ev["hlc"])[0] > limite:
            a.clase_error = "reloj"
            raise diario.ErrorDiario("trae cambios con fecha de más de 24 horas en el futuro: revisa la fecha y la "
                                     "hora de ese equipo")


def _comprobar_fila(con, a: _Archivo, ev: dict, comp: str, columnas: dict, pks: dict) -> None:
    """Que la fila sea del compartimento con cuya clave llegó. Entre socios (que tienen todas las claves) un
    desajuste es una carrera normal (otro equipo la cambió de expediente a la vez) y se aplica igual; para un
    equipo con acceso limitado se rechaza (parte B)."""
    from . import usuarios

    tabla = ev["tabla"]
    pk_cols = pks[tabla]
    where = " AND ".join(f"{c} = ?" for c in pk_cols)
    actual = con.execute(f"SELECT * FROM {tabla} WHERE {where}", [ev["pk"][c] for c in pk_cols]).fetchone()
    fila = dict(actual) if actual else {}
    if ev["op"] == "upsert":
        fila.update(ev["pk"])
        fila.update(ev["valores"])
    elif not actual:
        return
    debido = mapa.compartimento_de(con, tabla, fila)
    if debido is None or debido == comp or usuarios.es_socio(con, a.usuario):
        return
    raise _Rechazo(a, f"trae un cambio de {tabla} que no es del compartimento de su clave")


def _motivo_rechazo(con, a: _Archivo, ev: dict, comp: str, pks: dict) -> str | None:
    """B4: un cambio de un equipo limitado solo se aplica si el equipo está activo, su usuario tenía nivel 2 en
    ese módulo y ese expediente asignado en la fecha del evento, y la fila es del compartimento de la clave."""
    from . import sync_accesos, usuarios

    if not sync_accesos.equipo_activo(con, a.dispositivo):
        return "ese equipo está dado de baja"
    if usuarios.es_socio(con, a.usuario):
        return None
    motivo = sync_accesos.podia_editar(con, a.usuario, comp, sync_accesos.momento_de_hlc(ev["hlc"]))
    if motivo:
        return motivo
    tabla = ev["tabla"]
    pk_cols = pks[tabla]
    where = " AND ".join(f"{c} = ?" for c in pk_cols)
    actual = con.execute(f"SELECT * FROM {tabla} WHERE {where}", [ev["pk"].get(c) for c in pk_cols]).fetchone()
    filas = [dict(actual)] if actual else []
    if ev["op"] == "upsert":
        nueva = dict(actual) if actual else {}
        nueva.update(ev["pk"])
        nueva.update(ev["valores"])
        filas.append(nueva)
    for fila in filas:          # la fila tal como está y tal como quedaría: las dos, de su compartimento
        if mapa.compartimento_de(con, tabla, fila) != comp:
            return "la fila no es del expediente de su clave"
    return None


# --- Referencias rotas tras aplicar un lote (A5.3) ---------------------------------------------------

def _referencias_rotas(con) -> set[tuple]:
    return {tuple(f) for f in con.execute("PRAGMA foreign_key_check").fetchall()}


def _avisar_referencias(con, antes: set[tuple]) -> None:
    """Las referencias que ha roto este lote (no las que ya estaban): aviso, sin deshacer nada."""
    from .sincronizacion import describir_fila

    for tabla, rowid, padre, _ in sorted(_referencias_rotas(con) - antes, key=str)[:20]:
        pk_cols = _clave_primaria(con, tabla)
        fila = con.execute(f"SELECT {', '.join(pk_cols)} FROM {tabla} WHERE rowid = ?", (rowid,)).fetchone()
        quien = describir_fila(con, tabla, dict(zip(pk_cols, fila))) if fila else f"fila {rowid}"
        avisar(con, "referencias", f"Un registro de «{tabla}» ({quien}) apunta a uno de «{padre}» que ya no existe "
               "(otro equipo lo ha borrado). No se ha deshecho nada: revísalo.", tabla=tabla)


# --- Recibir ---------------------------------------------------------------------------------------

def _anotar_versiones(con, archivos: list[_Archivo]) -> None:
    """Con qué versión del programa mandó cada equipo su último cambio (P16). Lo reenviado por un socio no
    cuenta: trae cambios de otros equipos."""
    from datetime import datetime, timezone

    from . import version

    for a in archivos:
        propios = [ev for ev, _ in a.eventos if ev.get("disp") == a.dispositivo] if not a.reenvio else []
        if not propios:
            continue
        ultimo = max(propios, key=lambda ev: ev["hlc"])
        ms, _ = _partir_hlc(ultimo["hlc"])
        momento = datetime.fromtimestamp(ms / 1000, timezone.utc).isoformat(timespec="seconds")
        version.anotar_recibida(con, a.dispositivo, ultimo.get("prog"), momento)


def recibir(con, cfg: Config, llavero: diario.Llavero, *, limitado: bool = False) -> tuple[int, list[str]]:
    """Aplica lo nuevo de los diarios de los demás. Devuelve (cambios aplicados, avisos de esta vez).

    En un equipo de socio, también los diarios de los equipos limitados (en sus carpetas de intercambio): un
    cambio que no cumple B4 se descarta con aviso y el resto del archivo se aplica. En un equipo limitado
    (`limitado`), lo que le reenvían los socios."""
    archivos = _diarios(cfg, limitado) + ([] if limitado else _diarios_intercambio(con, cfg))
    for a in archivos:
        try:
            _leer(con, a)
        except (diario.ErrorDiario, UnicodeDecodeError) as exc:
            a.error = str(exc)
    _descifrar_todo(archivos, llavero, cfg)
    for a in archivos:
        if a.error:
            continue
        try:
            _comprobar(con, a, llavero)
        except diario.ErrorDiario as exc:
            a.error = str(exc)

    columnas = {t: _columnas(con, t) for t in tablas_sincronizadas(con)}
    pks = {t: _clave_primaria(con, t) for t in columnas}
    validos = [a for a in archivos if not a.error]
    rotas_antes = _referencias_rotas(con) if not limitado and any(a.eventos for a in validos) else set()
    aplicados = 0
    rechazos: list[tuple[_Archivo, dict, str]] = []
    while True:
        eventos = sorted(((ev, comp, a) for a in validos for ev, comp in a.eventos), key=lambda x: x[0]["hlc"])
        # Las claves ajenas se desactivan mientras se aplica el lote: el orden entre registros relacionados de
        # distintos equipos ya lo garantiza el reloj (lo que quede roto se avisa después).
        con.execute("PRAGMA foreign_keys = OFF")
        try:
            with transaccion(con):
                con.execute("UPDATE sync_control SET aplicando = 1 WHERE id = 1")
                aplicados = 0
                rechazos = []
                for ev, comp, a in eventos:
                    if a.limitado:
                        motivo = _motivo_rechazo(con, a, ev, comp, pks)
                        if motivo:
                            rechazos.append((a, ev, motivo))
                            continue
                    else:
                        _comprobar_fila(con, a, ev, comp, columnas, pks)
                    _observar_hlc(con, ev["hlc"])
                    try:
                        aplicados += _aplicar(con, ev, columnas, pks, cfg.dispositivo)
                    except Exception as exc:
                        raise _Rechazo(a, str(exc)) from exc
                con.executemany(
                    "INSERT INTO sync_lecturas (archivo, posicion, seq, hash) VALUES (?, ?, ?, ?)"
                    " ON CONFLICT(archivo) DO UPDATE SET posicion = excluded.posicion, seq = excluded.seq,"
                    " hash = excluded.hash",
                    [(a.rel, a.posicion, a.seq, a.hash) for a in validos])
                _anotar_versiones(con, validos)
                con.execute("UPDATE sync_control SET aplicando = 0 WHERE id = 1")
            break
        except _Rechazo as r:
            r.archivo.error = r.texto
            validos.remove(r.archivo)
        finally:
            con.execute("PRAGMA foreign_keys = ON")

    textos = []
    if aplicados and not limitado:
        _avisar_referencias(con, rotas_antes)
    for a, ev, motivo in rechazos:
        nombre = con.execute("SELECT nombre FROM dispositivos WHERE id = ?", (a.dispositivo,)).fetchone()
        texto = (f"Rechazado un cambio de «{ev['tabla']}» del equipo «{nombre[0] if nombre else a.dispositivo}» de "
                 f"{a.usuario}: {motivo}. No se ha aplicado.")
        textos.append(texto)
        avisar(con, "acceso", texto, archivo=a.rel, usuario=a.usuario, dispositivo=a.dispositivo,
               tabla=ev["tabla"], pk=json.dumps(ev["pk"], sort_keys=True, ensure_ascii=False), hlc=ev["hlc"])
    for a in archivos:
        if a.error:
            texto = f"No se ha aplicado el diario {a.rel}: {a.error}."
            textos.append(texto)
            avisar(con, a.clase_error, texto, archivo=a.rel, usuario=a.usuario, dispositivo=a.dispositivo)
    return aplicados, textos
