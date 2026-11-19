"""Entregas con versiones (P8, tarea 4). Convención de David (19/11/2026): `Entregas/vNN_AAAA-MM-DD/`, sin renombrar
los planos.

«Nueva entrega» copia los archivos elegidos de la carpeta del expediente a la carpeta de la versión siguiente y lo
anota. Las entregas anteriores no se tocan nunca; los originales se quedan donde estaban.
"""

from __future__ import annotations

import shutil
from datetime import date
from pathlib import Path

from . import archivo, rutas
from .bd import ahora, nuevo_id, transaccion, usuario_actual
from .terceros import DatoInvalido

# Lo que suele entregarse. Lo demás no se ofrece (correos, notas, temporales de AutoCAD…).
EXTENSIONES = frozenset({".pdf", ".dwg", ".dxf", ".dwf", ".dwfx", ".ifc", ".rvt", ".skp", ".doc", ".docx", ".odt",
                         ".xls", ".xlsx", ".ods", ".bc3", ".pzh", ".ctehexml", ".zip", ".jpg", ".jpeg", ".png",
                         ".tif", ".tiff", ".kmz", ".gml"})
NO_SE_MIRAN = {archivo.CORREOS, archivo.NOTAS, archivo.ENTREGAS}
MAX_LISTA = 800


def archivos_entregables(con, id_expediente: str, carpeta_expedientes) -> list[dict]:
    """Archivos de la carpeta del expediente que se pueden entregar, del más reciente al más antiguo."""
    raiz = archivo.carpeta_de(con, id_expediente, carpeta_expedientes)
    if not raiz.is_dir():
        return []
    encontrados = []
    for ruta in raiz.rglob("*"):
        rel = ruta.relative_to(raiz)
        if rel.parts[0] in NO_SE_MIRAN or not ruta.is_file() or ruta.name.startswith(("~$", ".")):
            continue
        if ruta.suffix.lower() in EXTENSIONES:
            st = ruta.stat()
            encontrados.append({"ruta": rel.as_posix(), "tamano": st.st_size, "modificado": st.st_mtime})
    encontrados.sort(key=lambda a: a["modificado"], reverse=True)
    return encontrados[:MAX_LISTA]


def nueva(con, id_expediente: str, carpeta_expedientes, archivos: list[str], descripcion: str,
          fecha: str | None = None) -> str:
    """Copia los archivos a `Entregas/vNN_AAAA-MM-DD/`. Si una copia falla, no queda nada a medias."""
    if not carpeta_expedientes:
        raise DatoInvalido("No hay carpeta de expedientes configurada en este equipo.")
    if not archivos:
        raise DatoInvalido("Marca los archivos que entregas.", campo="archivos")
    descripcion = (descripcion or "").strip()
    if not descripcion:
        raise DatoInvalido("Di qué se entrega y a quién (por ejemplo, «Básico al Ayuntamiento»).", campo="descripcion")
    fecha = fecha or date.today().isoformat()
    try:
        date.fromisoformat(fecha)
    except ValueError as ex:
        raise DatoInvalido("Fecha no válida.", campo="fecha") from ex
    raiz = archivo.carpeta_de(con, id_expediente, carpeta_expedientes)
    origenes = []
    for rel in archivos:
        ruta = rutas.dentro_de(raiz, rel)
        if _primera_carpeta(rel) in NO_SE_MIRAN or ruta.suffix.lower() not in EXTENSIONES or not ruta.is_file():
            raise DatoInvalido(f"«{rel}» no se puede entregar (no está o no es un tipo de archivo de entrega).")
        origenes.append(ruta)
    version = con.execute("SELECT COALESCE(MAX(version), 0) + 1 FROM entregas WHERE expediente_id = ?",
                          (id_expediente,)).fetchone()[0]
    relativa = f"{archivo.ENTREGAS}/v{version:02d}_{fecha}"
    destino = rutas.dentro_de(raiz, relativa)
    if destino.exists():
        raise DatoInvalido(f"Ya existe la carpeta {relativa}: no se toca. Revisa la carpeta Entregas.")
    destino.mkdir(parents=True)
    copiados: list[str] = []
    try:
        for origen in origenes:
            nombre, n = origen.name, 1
            while (destino / nombre).exists():          # dos archivos con el mismo nombre en carpetas distintas
                n += 1
                nombre = f"{origen.stem}_{n}{origen.suffix}"
            shutil.copy2(origen, destino / nombre)
            copiados.append(nombre)
        id_e = nuevo_id()
        with transaccion(con):
            con.execute(
                "INSERT INTO entregas (id, expediente_id, fecha, version, descripcion, carpeta, archivos, usuario_id,"
                " creado) VALUES (?,?,?,?,?,?,?,?,?)",
                (id_e, id_expediente, fecha, version, descripcion, relativa, "\n".join(copiados), usuario_actual.get(),
                 ahora()))
    except Exception:
        shutil.rmtree(destino, ignore_errors=True)       # es la carpeta recién creada: nada más que esta entrega
        raise
    return id_e


def _primera_carpeta(rel: str) -> str:
    return Path(rel.replace("\\", "/")).parts[0] if rel else ""


def de_expediente(con, id_expediente: str):
    return con.execute("SELECT * FROM entregas WHERE expediente_id = ? ORDER BY version DESC",
                       (id_expediente,)).fetchall()
