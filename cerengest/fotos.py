"""Fotos de obra al expediente (P8, tarea 3).

Las fotos se dejan en `<recibidos>/Entrada/Fotos` (desde el móvil, con Dropbox) o se suben desde la pantalla. Al
recogerlas se elige el expediente (David, 19/11/2026: sin asignación por posición) y van a la carpeta de fotos de su
categoría (`05_OBRA/02_FOTOS` en Edificación), en una subcarpeta por día: `AAAA-MM-DD/AAAAMMDD_<código>_NN.jpg`.

La fecha es la de la foto (metadatos EXIF); si no la trae, la del nombre del archivo del móvil
(`IMG-20261119-WA0001`, `PXL_20261119_…`); si tampoco, la del archivo. Si todas son del mismo día que la visita
anotada de un expediente (fecha de visita o nota de visita), se propone ese.
"""

from __future__ import annotations

import re
import shutil
from datetime import date, datetime
from pathlib import Path

from . import archivo, rutas
from .terceros import DatoInvalido

EXTENSIONES = frozenset({".jpg", ".jpeg", ".png", ".heic", ".heif", ".webp", ".tif", ".tiff"})
CARPETA_ENTRADA = "Fotos"          # dentro de <recibidos>/Entrada

_NOMBRE_FECHA = re.compile(r"(?<!\d)(20\d{2})[-_]?(0[1-9]|1[0-2])[-_]?(0[1-9]|[12]\d|3[01])(?!\d)")


def fecha_de(ruta: Path) -> tuple[str, str]:
    """(fecha ISO, de dónde sale: «foto», «nombre» o «archivo»)."""
    try:
        from PIL import Image

        with Image.open(ruta) as img:
            exif = img.getexif()
            valor = exif.get_ifd(0x8769).get(36867) or exif.get(306)   # DateTimeOriginal o DateTime
        if valor:
            return datetime.strptime(str(valor).strip()[:19], "%Y:%m:%d %H:%M:%S").date().isoformat(), "foto"
    except Exception:
        pass
    m = _NOMBRE_FECHA.search(ruta.name)
    if m:
        try:
            return date(int(m.group(1)), int(m.group(2)), int(m.group(3))).isoformat(), "nombre"
        except ValueError:
            pass
    return date.fromtimestamp(ruta.stat().st_mtime).isoformat(), "archivo"


def entrada(carpeta_recibidos: Path | str | None) -> Path | None:
    return Path(carpeta_recibidos) / "Entrada" / CARPETA_ENTRADA if carpeta_recibidos else None


def pendientes(carpeta_recibidos) -> list[dict]:
    """Fotos que esperan en la entrada, con su fecha."""
    carpeta = entrada(carpeta_recibidos)
    if carpeta is None or not carpeta.is_dir():
        return []
    resultado = []
    for f in sorted(carpeta.iterdir()):
        if f.is_file() and f.suffix.lower() in EXTENSIONES:
            fecha, origen = fecha_de(f)
            resultado.append({"nombre": f.name, "fecha": fecha, "origen": origen})
    return resultado


def propuesta(con, fechas: list[str], visibles: set[str] | None = None) -> str | None:
    """El expediente cuya visita anotada coincide con el día de todas las fotos (si es uno solo)."""
    dias = set(fechas)
    if len(dias) != 1:
        return None
    (dia,) = dias
    candidatos = {f[0] for f in con.execute(
        """SELECT id FROM expedientes WHERE fecha_visita = ?
           UNION SELECT expediente_id FROM notas_expediente WHERE fecha = ? AND clase = 'visita' AND anulada = 0""",
        (dia, dia))}
    if visibles is not None:
        candidatos &= visibles
    return candidatos.pop() if len(candidatos) == 1 else None


def _destino(con, id_expediente: str, carpeta_expedientes, fecha: str) -> tuple[Path, str]:
    codigo = con.execute("SELECT codigo FROM expedientes WHERE id = ?", (id_expediente,)).fetchone()
    if codigo is None:
        raise DatoInvalido("Elige el expediente.", campo="expediente")
    carpeta = rutas.dentro_de(archivo.carpeta_de(con, id_expediente, carpeta_expedientes),
                              f"{archivo.carpeta_fotos(con, id_expediente)}/{fecha}")
    return carpeta, archivo.nombre_seguro(codigo[0])


def _nombre_libre(carpeta: Path, fecha: str, codigo: str, ext: str) -> Path:
    prefijo = f"{fecha.replace('-', '')}_{codigo}_"
    usados = [int(m.group(1)) for p in (carpeta.iterdir() if carpeta.is_dir() else [])
              if (m := re.fullmatch(re.escape(prefijo) + r"(\d+)\.\w+", p.name))]
    return carpeta / f"{prefijo}{max(usados, default=0) + 1:02d}{ext}"


def _ext(nombre: str) -> str:
    ext = Path(nombre).suffix.lower()
    return ".jpg" if ext == ".jpeg" else ".tif" if ext == ".tiff" else ext


def guardar(con, id_expediente: str, carpeta_expedientes, nombre: str, contenido: bytes,
            fecha: str | None = None) -> Path:
    """Guarda una foto (subida o de un chat) en la carpeta de fotos del expediente con su nombre normalizado."""
    if not carpeta_expedientes:
        raise DatoInvalido("No hay carpeta de expedientes configurada en este equipo.")
    if Path(nombre).suffix.lower() not in EXTENSIONES:
        raise DatoInvalido(f"«{nombre}» no es una foto (JPG, PNG, HEIC, WEBP o TIFF).")
    if not contenido:
        raise DatoInvalido(f"«{nombre}» está vacía.")
    if fecha is None:
        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            temporal = Path(tmp) / Path(nombre).name
            temporal.write_bytes(contenido)
            fecha, _ = fecha_de(temporal)
    carpeta, codigo = _destino(con, id_expediente, carpeta_expedientes, fecha)
    carpeta.mkdir(parents=True, exist_ok=True)
    ruta = _nombre_libre(carpeta, fecha, codigo, _ext(nombre))
    with open(ruta, "xb") as f:          # «x»: nunca pisa otra foto
        f.write(contenido)
    return ruta


def recoger(con, id_expediente: str, carpeta_expedientes, carpeta_recibidos, nombres: list[str]) -> dict:
    """Mueve las fotos elegidas de la entrada al expediente. Cada foto va por su cuenta: si una falla, las demás
    siguen y se dice cuál."""
    if not carpeta_expedientes:
        raise DatoInvalido("No hay carpeta de expedientes configurada en este equipo.")
    if not nombres:
        raise DatoInvalido("No has elegido ninguna foto.")
    origen = entrada(carpeta_recibidos)
    if origen is None:
        raise DatoInvalido("No hay carpeta de recibidos configurada en este equipo.")
    resultado = {"movidas": [], "fallos": []}
    for nombre in nombres:
        try:
            ruta = rutas.dentro_de(origen, rutas.nombre_simple(nombre, EXTENSIONES))
            if not ruta.is_file():
                raise DatoInvalido("ya no está en la entrada")
            fecha, _ = fecha_de(ruta)
            carpeta, codigo = _destino(con, id_expediente, carpeta_expedientes, fecha)
            carpeta.mkdir(parents=True, exist_ok=True)
            destino = _nombre_libre(carpeta, fecha, codigo, _ext(nombre))
            shutil.move(str(ruta), str(destino))
            resultado["movidas"].append(destino.name)
        except (DatoInvalido, OSError) as ex:
            resultado["fallos"].append(f"{nombre}: {ex}")
    return resultado
