"""Accesos de los equipos limitados (P6, parte B): qué compartimentos corresponden a cada usuario, desde cuándo,
épocas de las claves, carpetas de intercambio y contactos de los expedientes.

- **Compartimentos de un usuario** que no es socio: para cada expediente que ve (los asignados, o todos si su
  alcance es «todos»), `exp:<id>:<módulo>` de cada módulo con nivel ≥ 1 que tenga tablas por expediente; y
  `mod:<módulo>` si ese módulo admite filas sin expediente (hoy, `mod:horas`). Nunca `admin` ni módulos que no
  cuelgan de un expediente (contabilidad, clientes, configuración…).
- **Periodos de acceso** (`accesos_periodos`): una foto de los permisos de cada usuario con su «desde» y «hasta».
  Lo que escribe un equipo limitado se valida con los permisos del momento del evento.
- **Épocas**: al perder un usuario un compartimento, su época sube (`compartimento_epocas`). Lo nuevo se cifra
  con la clave de la época nueva, que solo reciben quienes conservan el acceso.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

from . import sync_mapa as mapa
from .bd import id_fijo, nuevo_id, transaccion
from .terceros import DatoInvalido


def momento() -> str:
    """Hora actual con milésimas (los periodos de acceso se comparan con el sello de los eventos)."""
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def momento_de_hlc(hlc: str) -> str:
    ms = int(hlc.split("-", 1)[0])
    return datetime.fromtimestamp(ms / 1000, timezone.utc).isoformat(timespec="milliseconds")


# --- Compartimentos de un usuario -------------------------------------------------------------------

def _modulos_por_expediente() -> set[str]:
    return {s.modulo for s in mapa.MAPA.values() if s.expediente is not None}


# Módulos cuya parte sin expediente (`mod:<módulo>`) no recibe un usuario limitado aunque tenga el módulo.
# P17: de la agenda solo recibe lo ligado a sus expedientes; las anotaciones generales del estudio, las notas del día y
# los filtros de los demás van en `mod:agenda` y no le llegan (decisión del diseño de la agenda, 16/11/2026).
# P18: igual con las tareas (módulo `obra`): las que no son de ningún expediente no llegan a un colaborador.
# P27: igual con los correos y los chats archivados solo en un cliente o un proveedor (módulo `documentos`).
SOLO_POR_EXPEDIENTE = {"agenda", "obra", "documentos"}


def _modulos_sin_expediente_opcional() -> set[str]:
    return {s.modulo for s in mapa.MAPA.values() if s.opcional and s.modulo not in SOLO_POR_EXPEDIENTE}


def compartimentos_de(con, usuario: str) -> set[str]:
    """Compartimentos que puede leer un usuario que no es socio (vacío si está desactivado)."""
    from . import usuarios

    niveles = usuarios.permisos(con, usuario, efectivos=False)     # P24: sin esconder módulos
    visibles = usuarios.expedientes_visibles(con, usuario)
    if visibles is None:
        visibles = {f[0] for f in con.execute("SELECT id FROM expedientes")}
    con_expediente = _modulos_por_expediente()
    sueltos = _modulos_sin_expediente_opcional()
    resultado: set[str] = set()
    for modulo, nivel in niveles.items():
        if nivel < 1 or modulo in usuarios.MODULOS_SIN_EXPEDIENTE:
            continue
        if modulo in con_expediente:
            resultado |= {mapa.nombre(modulo, e) for e in visibles}
        if modulo in sueltos:
            resultado.add(mapa.nombre(modulo))
    return resultado


# --- Periodos de acceso ----------------------------------------------------------------------------

def _estado(con, usuario: str) -> dict | None:
    from . import usuarios

    fila = usuarios.obtener(con, usuario)
    if fila is None:
        return None
    niveles = dict(con.execute("SELECT modulo, nivel FROM usuario_permisos WHERE usuario_id = ?", (usuario,)))
    if fila["perfil"] == "socio":
        niveles = {m: 2 for m in usuarios.MODULOS}
    expedientes = None
    if fila["alcance"] != "todos":
        expedientes = sorted(f[0] for f in con.execute(
            "SELECT expediente_id FROM usuario_expedientes WHERE usuario_id = ?", (usuario,)))
    return {"activo": int(fila["activo"]), "perfil": fila["perfil"],
            "niveles": json.dumps({m: int(n) for m, n in sorted(niveles.items()) if int(n)}, sort_keys=True),
            "expedientes": None if expedientes is None else json.dumps(expedientes)}


def anotar_periodo(con, usuario: str, *, desde: str | None = None) -> None:
    """Cierra el periodo vigente del usuario y abre otro si sus permisos han cambiado."""
    estado = _estado(con, usuario)
    if estado is None:
        return
    vigente = con.execute("SELECT * FROM accesos_periodos WHERE usuario_id = ? AND hasta IS NULL"
                          " ORDER BY desde DESC LIMIT 1", (usuario,)).fetchone()
    if vigente and all(vigente[c] == v for c, v in estado.items()):
        return
    ahora = desde or momento()
    with transaccion(con):
        con.execute("UPDATE accesos_periodos SET hasta = ? WHERE usuario_id = ? AND hasta IS NULL", (ahora, usuario))
        con.execute("INSERT INTO accesos_periodos (id, usuario_id, desde, hasta, activo, perfil, niveles, expedientes)"
                    " VALUES (?, ?, ?, NULL, ?, ?, ?, ?)",
                    (nuevo_id(), usuario, ahora, estado["activo"], estado["perfil"], estado["niveles"],
                     estado["expedientes"]))


def periodo_en(con, usuario: str, cuando: str):
    return con.execute("SELECT * FROM accesos_periodos WHERE usuario_id = ? AND desde <= ?"
                       " AND (hasta IS NULL OR hasta > ?) ORDER BY desde DESC LIMIT 1",
                       (usuario, cuando, cuando)).fetchone()


def podia_editar(con, usuario: str, compartimento: str, cuando: str) -> str | None:
    """None si el usuario podía escribir en ese compartimento en ese momento; si no, el motivo en llano."""
    modulo, expediente = mapa.partes(compartimento)
    if modulo == mapa.ADMIN:
        return "un equipo con acceso limitado no puede tocar usuarios, permisos ni equipos"
    from . import usuarios

    if modulo in usuarios.MODULOS_SIN_EXPEDIENTE:
        return f"un equipo con acceso limitado no puede tocar «{usuarios.MODULOS.get(modulo, modulo)}»"
    periodo = periodo_en(con, usuario, cuando)
    if periodo is None or not periodo["activo"]:
        return "el usuario no estaba activo en esa fecha"
    if int(json.loads(periodo["niveles"]).get(modulo, 0)) < 2:
        return f"el usuario no tenía permiso de edición en «{usuarios.MODULOS.get(modulo, modulo)}» en esa fecha"
    if expediente and periodo["expedientes"] is not None and expediente not in json.loads(periodo["expedientes"]):
        return "el usuario no tenía ese expediente asignado en esa fecha"
    return None


# --- Épocas ----------------------------------------------------------------------------------------

def epocas(con, compartimento: str) -> list[int]:
    return [f[0] for f in con.execute("SELECT epoca FROM compartimento_epocas WHERE compartimento = ?"
                                      " ORDER BY epoca", (compartimento,))] or [1]


def anunciar(con, compartimentos) -> None:
    """Que los compartimentos de expediente existan en `compartimento_epocas` (época 1): así los demás socios
    derivan su clave y pueden leer lo que escriba un equipo limitado."""
    with transaccion(con):
        for comp in sorted(compartimentos):
            if comp.startswith("exp:"):
                con.execute("INSERT OR IGNORE INTO compartimento_epocas (compartimento, epoca, desde_hlc)"
                            " VALUES (?, 1, '')", (comp,))


def subir_epocas(con, compartimentos) -> None:
    """Época nueva para cada compartimento: lo que se escriba desde ahora ya no lo lee quien perdió el acceso."""
    if not compartimentos:
        return
    hlc = (con.execute("SELECT valor FROM metadatos WHERE clave = 'sync_hlc'").fetchone() or [""])[0]
    with transaccion(con):
        for comp in sorted(compartimentos):
            if comp == mapa.ADMIN:
                continue
            nueva = max(epocas(con, comp)) + 1
            if nueva == 2:
                con.execute("INSERT OR IGNORE INTO compartimento_epocas (compartimento, epoca, desde_hlc)"
                            " VALUES (?, 1, '')", (comp,))
            con.execute("INSERT INTO compartimento_epocas (compartimento, epoca, desde_hlc) VALUES (?, ?, ?)",
                        (comp, nueva, hlc))


def tras_cambio(con, usuario: str, antes: set[str]) -> None:
    """Tras cambiar los permisos, las asignaciones o el estado de un usuario: periodo nuevo y, si ha perdido
    compartimentos, época nueva en ellos."""
    from . import usuarios

    anotar_periodo(con, usuario)
    if usuarios.es_socio(con, usuario):
        return
    subir_epocas(con, antes - compartimentos_de(con, usuario))


# --- Equipos ---------------------------------------------------------------------------------------

def dar_de_baja_equipo(con, dispositivo: str, *, quien: str | None = None) -> None:
    """El equipo deja de recibir paquetes y lo que escriba se rechaza. Las claves de su usuario cambian de época
    (los demás equipos de ese usuario las reciben en su paquete)."""
    from . import usuarios

    usuarios._exigir_socio(con, quien)
    fila = con.execute("SELECT * FROM dispositivos WHERE id = ?", (dispositivo,)).fetchone()
    if fila is None:
        raise DatoInvalido("Ese equipo no existe.")
    propio = con.execute("SELECT valor FROM metadatos WHERE clave = 'sync_dispositivo'").fetchone()
    if propio and propio[0] == dispositivo:
        raise DatoInvalido("No se puede dar de baja el equipo en el que estás.")
    with transaccion(con):
        con.execute("UPDATE dispositivos SET activo = 0 WHERE id = ?", (dispositivo,))
        if not usuarios.es_socio(con, fila["usuario_id"]):
            subir_epocas(con, compartimentos_de(con, fila["usuario_id"]))


def equipo_activo(con, dispositivo: str) -> bool:
    fila = con.execute("SELECT activo FROM dispositivos WHERE id = ?", (dispositivo,)).fetchone()
    return bool(fila and fila[0])


# --- Carpetas de intercambio -----------------------------------------------------------------------

def fijar_intercambio(con, usuario: str, carpeta: str, *, quien: str | None = None) -> None:
    from . import usuarios

    usuarios._exigir_socio(con, quien)
    fila = usuarios.obtener(con, usuario)
    if fila is None:
        raise DatoInvalido("Ese usuario no existe.")
    if fila["perfil"] == "socio":
        raise DatoInvalido("Los socios usan la carpeta de sincronización; la de intercambio es para quien tiene "
                           "acceso limitado.")
    nombre = (carpeta or "").strip().strip("\\/")
    if not nombre or any(c in nombre for c in "\\/:*?\"<>|") or nombre in (".", ".."):
        raise DatoInvalido("Escribe solo el nombre de la carpeta de intercambio (sin barras), la que está al lado "
                           "de la carpeta de sincronización en Dropbox.", campo="carpeta")
    with transaccion(con):
        con.execute("INSERT INTO intercambios (usuario_id, carpeta) VALUES (?, ?)"
                    " ON CONFLICT(usuario_id) DO UPDATE SET carpeta = excluded.carpeta", (usuario, nombre))


def intercambios(con, carpeta_sync: Path) -> list[tuple[str, Path]]:
    """(usuario, ruta) de cada carpeta de intercambio, resuelta al lado de la carpeta de sincronización."""
    return [(u, Path(carpeta_sync).parent / c)
            for u, c in con.execute("SELECT usuario_id, carpeta FROM intercambios ORDER BY usuario_id")]


# --- Contactos de los expedientes (B3) -------------------------------------------------------------

_PAPELES_TECNICO = {"proyectista": "Proyectista", "director_obra": "Dirección de obra",
                    "director_ejecucion": "Dirección de ejecución", "coordinador_seguridad": "Coordinación de seguridad",
                    "otro": "Técnico"}


def _expedientes_con_limitados(con) -> set[str] | None:
    """Expedientes que ve algún usuario activo que no es socio (None = todos)."""
    hay_todos = con.execute("SELECT 1 FROM usuarios WHERE activo = 1 AND perfil <> 'socio' AND alcance = 'todos'"
                            ).fetchone()
    if hay_todos:
        return None
    return {f[0] for f in con.execute(
        "SELECT ue.expediente_id FROM usuario_expedientes ue JOIN usuarios u ON u.id = ue.usuario_id"
        " WHERE u.activo = 1 AND u.perfil <> 'socio'")}


def contactos_deseados(con, expediente: str) -> list[tuple]:
    filas = []
    for i, f in enumerate(con.execute(
            "SELECT ep.papel, ep.tercero_id, t.nombre, t.telefono, t.email FROM expediente_personas ep"
            " JOIN terceros t ON t.id = ep.tercero_id WHERE ep.expediente_id = ? ORDER BY ep.orden, t.nombre",
            (expediente,))):
        filas.append((id_fijo("contacto", expediente, "persona", f[0], f[1]), expediente,
                      (f[0] or "contacto").replace("_", " ").capitalize(), f[2], f[3], f[4], i))
    base = len(filas)
    for i, f in enumerate(con.execute(
            "SELECT et.papel, et.tecnico_id, tc.nombre, t.telefono, t.email FROM expediente_tecnicos et"
            " JOIN tecnicos tc ON tc.id = et.tecnico_id LEFT JOIN terceros t ON t.id = tc.tercero_id"
            " WHERE et.expediente_id = ? ORDER BY tc.nombre", (expediente,))):
        filas.append((id_fijo("contacto", expediente, "tecnico", f[0], f[1]), expediente,
                      _PAPELES_TECNICO.get(f[0], (f[0] or "técnico").replace("_", " ").capitalize()), f[2], f[3],
                      f[4], base + i))
    return filas


def actualizar_contactos(con) -> int:
    """Pone al día `expediente_contactos` de los expedientes que ve algún usuario limitado (lo hacen los equipos
    de socio, que tienen los clientes). Todos llegan al mismo resultado con los mismos ids. Devuelve los cambios."""
    expedientes = _expedientes_con_limitados(con)
    if expedientes is None:
        expedientes = {f[0] for f in con.execute("SELECT id FROM expedientes")}
    cambios = 0
    columnas = ("id", "expediente_id", "papel", "nombre", "telefono", "email", "orden")
    with transaccion(con):
        for expediente in sorted(expedientes):
            deseados = {f[0]: f for f in contactos_deseados(con, expediente)}
            actuales = {f[0]: tuple(f) for f in con.execute(
                f"SELECT {', '.join(columnas)} FROM expediente_contactos WHERE expediente_id = ?", (expediente,))}
            for id_ in actuales.keys() - deseados.keys():
                con.execute("DELETE FROM expediente_contactos WHERE id = ?", (id_,))
                cambios += 1
            for id_, fila in deseados.items():
                if actuales.get(id_) != fila:
                    con.execute(f"INSERT OR REPLACE INTO expediente_contactos ({', '.join(columnas)})"
                                f" VALUES ({', '.join('?' for _ in columnas)})", fila)
                    cambios += 1
    return cambios
