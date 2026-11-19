"""P20, parte 1 (tarea 3): fotos y notas de voz de una visita, desde el móvil al diario de obra.

Lo que se deje en `<recibidos>/Entrada/Visitas/` (fotos y audios, con la aplicación de Dropbox) se recoge en el PC
como **una entrada de clase «visita»** del diario de obra del expediente que se elija, con esos archivos como
adjuntos. El audio se guarda tal cual: no se transcribe (pendiente de la decisión de P4).

Nada entra solo: la persona elige los archivos, el expediente, la fecha y el texto, y lo confirma. Los adjuntos los
guarda `obra.anotar` con el nombre que pone el programa; los originales pasan a `Entrada/Visitas/Importados`
(tampoco con su nombre de origen) para que no se recojan dos veces. No se borra nada.
"""

from __future__ import annotations

import shutil
from datetime import date, datetime
from pathlib import Path

from . import fotos, obra, rutas
from .terceros import DatoInvalido

CARPETA = "Visitas"                 # dentro de <recibidos>/Entrada
IMPORTADOS = "Importados"
# Solo fotos y audio (los PDF del diario se suben desde su pantalla).
EXTENSIONES = frozenset(ext for ext, clase in obra.EXTENSIONES.items() if clase in ("foto", "audio"))
MAX_ARCHIVOS = 40


def entrada(carpeta_recibidos: Path | str | None) -> Path | None:
    return Path(carpeta_recibidos) / "Entrada" / CARPETA if carpeta_recibidos else None


def pendientes(carpeta_recibidos) -> list[dict]:
    """Fotos y audios que esperan en la entrada, con su fecha. Solo lee."""
    carpeta = entrada(carpeta_recibidos)
    if carpeta is None or not carpeta.is_dir():
        return []
    resultado = []
    for f in sorted(carpeta.iterdir()):
        if f.is_file() and f.suffix.lower() in EXTENSIONES:
            fecha, origen = fotos.fecha_de(f)
            resultado.append({"nombre": f.name, "clase": obra.EXTENSIONES[f.suffix.lower()], "fecha": fecha,
                              "origen": origen, "bytes": f.stat().st_size})
    return resultado


def fecha_propuesta(lista: list[dict], hoy: date | None = None) -> str:
    """El día de la visita: el de los archivos si todos son del mismo; si no, hoy (se puede cambiar)."""
    dias = {f["fecha"] for f in lista}
    return dias.pop() if len(dias) == 1 else (hoy or date.today()).isoformat()


def recoger(con, id_expediente: str, carpeta_expedientes, carpeta_recibidos, nombres: list[str], *,
            texto: str = "", fecha: str | None = None, asistentes: str | None = None,
            proxima_visita: str | None = None) -> dict:
    """Crea la entrada «visita» del diario con los archivos elegidos y aparta los originales."""
    origen = entrada(carpeta_recibidos)
    if origen is None:
        raise DatoInvalido("No hay carpeta de recibidos configurada en este equipo.")
    if not carpeta_expedientes:
        raise DatoInvalido("No hay carpeta de expedientes configurada en este equipo.")
    if not id_expediente:
        raise DatoInvalido("Elige el expediente de la visita.", campo="expediente")
    nombres = list(dict.fromkeys(nombres))
    if not nombres:
        raise DatoInvalido("No has elegido ningún archivo.")
    if len(nombres) > MAX_ARCHIVOS:
        raise DatoInvalido(f"Son demasiados archivos para una visita (máximo {MAX_ARCHIVOS}): recógelos en dos veces.")
    archivos = []
    for nombre in nombres:
        ruta = rutas.dentro_de(origen, rutas.nombre_simple(nombre, EXTENSIONES))
        if not ruta.is_file():
            raise DatoInvalido(f"«{nombre}» ya no está en la carpeta de entrada.")
        if ruta.stat().st_size > obra.MAX_BYTES:
            raise DatoInvalido(f"«{nombre}» pasa de 40 MB.")
        archivos.append(ruta)
    fotos_n = sum(1 for a in archivos if obra.EXTENSIONES[a.suffix.lower()] == "foto")
    audios_n = len(archivos) - fotos_n
    texto = (texto or "").strip() or ("Visita de obra. Recogido del móvil: "
                                      + " y ".join(x for x in (f"{fotos_n} foto(s)" if fotos_n else "",
                                                               f"{audios_n} nota(s) de voz" if audios_n else "") if x)
                                      + ".")
    id_entrada = obra.anotar(con, id_expediente, clase="visita", texto=texto, fecha=fecha, asistentes=asistentes,
                             proxima_visita=proxima_visita, adjuntos=[(a.name, a.read_bytes()) for a in archivos],
                             carpeta_expedientes=carpeta_expedientes)
    # La entrada ya está en el diario: los originales se apartan. Si alguno no se puede mover, se dice cuál.
    destino = origen / IMPORTADOS
    sello = datetime.now().strftime("%Y%m%d-%H%M%S")
    sin_mover = []
    for n, ruta in enumerate(archivos, start=1):
        try:
            destino.mkdir(parents=True, exist_ok=True)
            libre = destino / f"{sello}_{n:02d}{ruta.suffix.lower()}"
            k = 1
            while libre.exists():
                libre = destino / f"{sello}_{n:02d}_{k}{ruta.suffix.lower()}"
                k += 1
            shutil.move(str(ruta), str(libre))
        except OSError:
            sin_mover.append(ruta.name)
    return {"entrada": id_entrada, "fotos": fotos_n, "audios": audios_n, "sin_mover": sin_mover}
