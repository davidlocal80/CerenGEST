"""Base de datos cifrada (SQLCipher) de una entidad.

Una entidad = un archivo `<id>.cgdb` autocontenido y portable, cifrado con su
propia clave. La clave se toma del almacén de credenciales de Windows; si no
está (otro PC, reinstalación), se puede restaurar con la clave de recuperación.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

import sqlcipher3

from . import claves, esquema
from .bd import ahora, transaccion

EXTENSION = ".cgdb"
TIPOS_ENTIDAD = ("comunidad_bienes", "persona_fisica")
_ID_VALIDO = re.compile(r"^[a-z0-9][a-z0-9_-]{1,39}$")


class ErrorEntidad(Exception):
    pass


class ClaveIncorrecta(ErrorEntidad):
    """La clave no abre la base (o el archivo no es una base de CerenGEST)."""


class ClaveNoDisponible(ErrorEntidad):
    """No hay clave en el almacén de Windows para esta entidad."""


@dataclass(frozen=True)
class InfoEntidad:
    id: str
    nombre: str
    tipo: str
    creada: str
    version_esquema: int


def ruta_entidad(carpeta: Path | str, id_entidad: str) -> Path:
    return Path(carpeta) / f"{id_entidad}{EXTENSION}"


def _conectar(ruta: Path, clave: bytes) -> sqlcipher3.Connection:
    con = sqlcipher3.connect(str(ruta), isolation_level=None)
    # Clave en bruto (32 bytes): sin derivación PBKDF2, porque ya es aleatoria.
    con.execute(f"PRAGMA key = \"x'{clave.hex()}'\"")
    try:
        con.execute("SELECT count(*) FROM sqlite_master").fetchone()
    except sqlcipher3.DatabaseError as exc:
        con.close()
        raise ClaveIncorrecta(f"No se puede abrir {ruta.name}: clave incorrecta o archivo dañado.") from exc
    con.execute("PRAGMA foreign_keys = ON")
    # WAL: escrituras rápidas y seguras ante cortes de luz. Crea dos archivos
    # auxiliares (-wal, -shm) junto a la base, cifrados igualmente.
    con.execute("PRAGMA journal_mode = WAL")
    con.execute("PRAGMA synchronous = NORMAL")
    con.row_factory = sqlcipher3.Row
    return con


def crear_entidad(
    carpeta: Path | str, id_entidad: str, nombre: str, tipo: str
) -> tuple[sqlcipher3.Connection, str]:
    """Crea una entidad nueva. Devuelve la conexión y la clave de recuperación.

    La clave de recuperación solo se muestra aquí: hay que imprimirla y guardarla.
    """
    if not _ID_VALIDO.match(id_entidad):
        raise ErrorEntidad("El identificador debe ir en minúsculas, sin espacios (p. ej. «ceren», «david»).")
    if tipo not in TIPOS_ENTIDAD:
        raise ErrorEntidad(f"Tipo de entidad desconocido: {tipo}. Válidos: {', '.join(TIPOS_ENTIDAD)}.")
    ruta = ruta_entidad(carpeta, id_entidad)
    if ruta.exists():
        raise ErrorEntidad(f"Ya existe la entidad {ruta}.")
    claves.comprobar_libre(id_entidad)  # otra base con el mismo id en este equipo: no se pisa su clave
    ruta.parent.mkdir(parents=True, exist_ok=True)

    clave = claves.generar_clave()
    con = _conectar(ruta, clave)
    try:
        with transaccion(con):
            con.execute("CREATE TABLE metadatos (clave TEXT PRIMARY KEY, valor TEXT NOT NULL)")
            con.executemany(
                "INSERT INTO metadatos (clave, valor) VALUES (?, ?)",
                [
                    ("id", id_entidad),
                    ("nombre", nombre),
                    ("tipo", tipo),
                    ("creada", ahora()),
                    ("version_esquema", "0"),
                ],
            )
        esquema.migrar(con)
    except Exception:
        con.close()
        ruta.unlink(missing_ok=True)
        raise
    claves.guardar_en_almacen(id_entidad, clave)
    return con, claves.a_recuperacion(clave)


def _id_desde_ruta(ruta: Path) -> str:
    return ruta.stem


def abrir_entidad(ruta: Path | str, clave: bytes | None = None) -> sqlcipher3.Connection:
    """Abre una entidad existente con la clave del almacén de Windows (o la indicada)."""
    ruta = Path(ruta)
    if not ruta.exists():
        raise ErrorEntidad(f"No existe {ruta}.")
    if clave is None:
        clave = claves.leer_de_almacen(_id_desde_ruta(ruta))
        if clave is None:
            raise ClaveNoDisponible(
                f"Este equipo no tiene la clave de «{_id_desde_ruta(ruta)}». "
                "Introdúcela con la clave de recuperación."
            )
    con = _conectar(ruta, clave)
    esquema.migrar(con)
    return con


def restaurar_con_recuperacion(ruta: Path | str, texto_recuperacion: str,
                               sustituir: bool = False) -> sqlcipher3.Connection:
    """Abre la entidad con la clave de recuperación y la guarda en el almacén de este equipo.

    Si el almacén ya guarda otra clave con ese id, no se pisa salvo `sustituir` (la persona lo confirma)."""
    ruta = Path(ruta)
    clave = claves.desde_recuperacion(texto_recuperacion)
    if not sustituir:
        claves.comprobar_libre(_id_desde_ruta(ruta), clave)
    con = abrir_entidad(ruta, clave)
    try:
        claves.guardar_en_almacen(_id_desde_ruta(ruta), clave, sustituir=sustituir)
    except Exception:
        con.close()
        raise
    return con


def unirse_a_entidad(
    carpeta_local: Path | str,
    carpeta_sync: Path | str,
    id_entidad: str,
    texto_recuperacion: str,
    usuario: str,
    nombre_dispositivo: str = "",
) -> sqlcipher3.Connection:
    """Crea en este equipo la copia local de una entidad que ya existe en la carpeta
    de sincronización, reconstruyéndola entera a partir de los diarios."""
    from . import sincronizacion

    if not (Path(carpeta_sync) / id_entidad).is_dir():
        raise ErrorEntidad(f"No hay ninguna entidad «{id_entidad}» en {carpeta_sync}.")
    ruta = ruta_entidad(carpeta_local, id_entidad)
    if ruta.exists():
        raise ErrorEntidad(f"Ya existe {ruta} en este equipo.")
    clave = claves.desde_recuperacion(texto_recuperacion)
    claves.comprobar_libre(id_entidad, clave)
    ruta.parent.mkdir(parents=True, exist_ok=True)
    con = _conectar(ruta, clave)
    try:
        with transaccion(con):
            con.execute("CREATE TABLE metadatos (clave TEXT PRIMARY KEY, valor TEXT NOT NULL)")
            con.executemany(
                "INSERT INTO metadatos (clave, valor) VALUES (?, ?)",
                [("id", id_entidad), ("version_esquema", "0")],
            )
        esquema.migrar(con)
        sincronizacion.vincular(con, carpeta_sync, usuario, nombre_dispositivo=nombre_dispositivo, primera_vez=False)
        sincronizacion.sincronizar(con, clave)
        if "nombre" not in dict(con.execute("SELECT clave, valor FROM metadatos").fetchall()):
            raise ErrorEntidad("Los diarios no contienen los datos de la entidad: ¿la clave es la correcta?")
    except Exception:
        con.close()
        ruta.unlink(missing_ok=True)
        raise
    claves.guardar_en_almacen(id_entidad, clave)
    return con


def cambiar_clave(con: sqlcipher3.Connection, id_entidad: str) -> str:
    """Vuelve a cifrar la entidad con una clave nueva (p. ej. al retirar un acceso).

    Devuelve la nueva clave de recuperación; la anterior deja de servir.
    """
    nueva = claves.generar_clave()
    con.execute(f"PRAGMA rekey = \"x'{nueva.hex()}'\"")
    claves.guardar_en_almacen(id_entidad, nueva, sustituir=True)
    return claves.a_recuperacion(nueva)


def info(con: sqlcipher3.Connection) -> InfoEntidad:
    datos = dict(con.execute("SELECT clave, valor FROM metadatos").fetchall())
    return InfoEntidad(
        id=datos["id"],
        nombre=datos["nombre"],
        tipo=datos["tipo"],
        creada=datos["creada"],
        version_esquema=int(datos["version_esquema"]),
    )
