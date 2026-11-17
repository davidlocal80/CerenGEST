"""Rutas guardadas en la base (que pueden venir de otro equipo por la sincronización): nunca salen de su carpeta."""

from __future__ import annotations

from pathlib import Path, PurePath

from .terceros import DatoInvalido


def dentro_de(carpeta: Path | str, relativa: Path | str) -> Path:
    """Ruta absoluta de `relativa` dentro de `carpeta`. Lanza DatoInvalido si es absoluta o se sale («..»)."""
    rel = PurePath(relativa)
    if not str(relativa).strip() or rel.is_absolute() or rel.drive or rel.root:
        raise DatoInvalido("Ruta de archivo no válida: tiene que ser relativa a su carpeta.")
    raiz = Path(carpeta).resolve()
    ruta = (raiz / rel).resolve()
    if raiz not in ruta.parents:
        raise DatoInvalido("Ruta de archivo no válida: sale de su carpeta.")
    return ruta


def nombre_simple(nombre: str, extensiones: set[str] | frozenset[str]) -> str:
    """Comprueba que sea solo un nombre de archivo (sin carpetas) con una extensión de la lista."""
    nombre = nombre or ""
    if not nombre or PurePath(nombre).name != nombre or nombre in (".", ".."):
        raise DatoInvalido("Nombre de archivo no válido.")
    if PurePath(nombre).suffix.lower() not in extensiones:
        raise DatoInvalido(f"No se abren archivos «{PurePath(nombre).suffix or 'sin extensión'}» desde CerenGEST.")
    return nombre
