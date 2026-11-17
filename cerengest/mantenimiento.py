"""Tareas de mantenimiento: python -m cerengest.mantenimiento <tarea>

copia-codigo [--destino CARPETA]
    Guarda todo el historial del código (todas las ramas) en un único archivo
    `<copias>/codigo/cerengest_AAAA-MM-DD.bundle` y conserva los 8 últimos. Nada sale de este equipo.
    Para recuperar el código desde una copia: `git clone cerengest_AAAA-MM-DD.bundle CerenGEST`.
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path

RAIZ_CODIGO = Path(__file__).resolve().parent.parent
CONSERVAR = 8
DIAS_ENTRE_COPIAS = 7
_PREFIJO = "cerengest_"


class ErrorMantenimiento(Exception):
    pass


@dataclass(frozen=True)
class CopiaCodigo:
    ruta: Path
    aviso: str | None  # p. ej. si la copia queda en el mismo disco que el código


def _carpeta(destino: Path | str) -> Path:
    return Path(destino) / "codigo"


def listar_copias_codigo(destino: Path | str) -> list[Path]:
    """Copias del código, de la más reciente a la más antigua."""
    carpeta = _carpeta(destino)
    if not carpeta.is_dir():
        return []
    return sorted(carpeta.glob(f"{_PREFIJO}????-??-??.bundle"), reverse=True)


def _mismo_disco(a: Path, b: Path) -> bool:
    return a.resolve().drive.upper() == b.resolve().drive.upper()


def copia_codigo(destino: Path | str, hoy: date | None = None, raiz: Path = RAIZ_CODIGO) -> CopiaCodigo:
    """Escribe el paquete de hoy (lo sustituye si ya existe) y deja solo los 8 últimos."""
    hoy = hoy or date.today()
    git = shutil.which("git")
    if git is None:
        raise ErrorMantenimiento("No se encuentra git en este equipo: no se puede copiar el código.")
    if not (raiz / ".git").exists():
        raise ErrorMantenimiento(f"{raiz} no es una carpeta de código con historial (falta .git).")
    carpeta = _carpeta(destino)
    carpeta.mkdir(parents=True, exist_ok=True)
    final = carpeta / f"{_PREFIJO}{hoy.isoformat()}.bundle"
    temporal = final.with_suffix(".bundle.parcial")
    resultado = subprocess.run([git, "-C", str(raiz), "bundle", "create", str(temporal), "--all"],
                               capture_output=True, text=True)
    if resultado.returncode != 0:
        temporal.unlink(missing_ok=True)
        raise ErrorMantenimiento(f"git no ha podido crear la copia del código: {resultado.stderr.strip()}")
    temporal.replace(final)
    for vieja in listar_copias_codigo(destino)[CONSERVAR:]:
        vieja.unlink()
    aviso = None
    if _mismo_disco(final, raiz):
        aviso = (f"La copia del código está en el mismo disco que el código ({raiz.resolve().drive}): "
                 "si ese disco falla se pierden los dos. Pon la carpeta de copias en otro disco.")
    return CopiaCodigo(final, aviso)


def copia_codigo_si_toca(destino: Path | str, hoy: date | None = None,
                         raiz: Path = RAIZ_CODIGO) -> CopiaCodigo | None:
    """Hace la copia del código si la última tiene 7 días o más. Sin git o sin historial, no hace nada."""
    hoy = hoy or date.today()
    if shutil.which("git") is None or not (raiz / ".git").exists():
        return None
    existentes = listar_copias_codigo(destino)
    if existentes:
        ultima = date.fromisoformat(existentes[0].stem.removeprefix(_PREFIJO))
        if hoy - ultima < timedelta(days=DIAS_ENTRE_COPIAS):
            return None
    return copia_codigo(destino, hoy, raiz)


def main(argumentos: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="python -m cerengest.mantenimiento", description="Mantenimiento de CerenGEST")
    tareas = p.add_subparsers(dest="tarea", required=True)
    t = tareas.add_parser("copia-codigo", help="copia de todo el historial del código en la carpeta de copias")
    t.add_argument("--destino", help="carpeta de copias (por defecto, la de «Este equipo»)")
    s = tareas.add_parser("comprobar", help="comprobación de salud de una entidad (solo informa, no arregla)")
    s.add_argument("--entidad", required=True, help="identificador de la entidad")
    args = p.parse_args(argumentos)

    if args.tarea == "comprobar":
        from . import entidad, equipo, salud

        rutas = equipo.leer()
        try:
            con = entidad.abrir_entidad(entidad.ruta_entidad(rutas["datos"], args.entidad))
        except entidad.ErrorEntidad as exc:
            print(exc)
            return 2
        try:
            problemas = salud.comprobar_y_anotar(con, rutas["expedientes"], rutas["recibidos"])
        finally:
            con.close()
        for problema in problemas:
            print(f"- {problema}")
        print("Todo en orden." if not problemas else f"{len(problemas)} aviso(s). No se ha cambiado nada.")
        return 1 if problemas else 0

    if args.tarea == "copia-codigo":
        from . import equipo

        destino = Path(args.destino) if args.destino else equipo.leer()["copias"]
        try:
            copia = copia_codigo(destino)
        except ErrorMantenimiento as exc:
            print(exc)
            return 1
        print(f"Copia del código: {copia.ruta}")
        if copia.aviso:
            print(f"Aviso: {copia.aviso}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
