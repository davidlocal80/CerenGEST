"""Provincias y municipios para los desplegables de la ficha (P4).

Salen de la misma lista del Catastro que usa la comparación con el COACYLE (`pem.municipios()`), así el nombre que
se guarda en la ficha siempre se encuentra después. Las provincias forales (Álava, Bizkaia, Gipuzkoa y Navarra) tienen
catastro propio y no vienen en la lista: se ofrecen igualmente, con el municipio escrito a mano.
"""

from __future__ import annotations

from functools import lru_cache

from . import pem

# Nombre del Catastro → nombre que se enseña y se guarda
NOMBRES_PROVINCIA = {"OVIEDO": "Asturias", "S.C. TENERIFE": "Santa Cruz de Tenerife", "ILLES BALEARS": "Illes Balears",
                     "A CORUÑA": "A Coruña", "LAS PALMAS": "Las Palmas", "LA RIOJA": "La Rioja"}
FORALES = ("Araba/Álava", "Bizkaia", "Gipuzkoa", "Navarra")
_MENORES = {"de", "del", "la", "las", "los", "el", "y", "e", "d'", "l'"}


def bonito(texto: str) -> str:
    """«REAL SITIO DE SAN ILDEFONSO» → «Real Sitio de San Ildefonso»."""
    palabras = (texto or "").lower().split()
    return " ".join(p if i and p in _MENORES else p[:1].upper() + p[1:] for i, p in enumerate(palabras))


def _nombre_provincia(catastro: str) -> str:
    return NOMBRES_PROVINCIA.get(catastro, bonito(catastro))


@lru_cache(maxsize=1)
def _por_provincia() -> dict[str, list[str]]:
    resultado: dict[str, list[str]] = {}
    for m in pem.municipios().values():
        resultado.setdefault(_nombre_provincia(m["provincia"]), []).append(bonito(m["municipio"]))
    return {p: sorted(set(ms), key=pem.normalizar) for p, ms in resultado.items()}


def provincias() -> list[str]:
    return sorted([*_por_provincia(), *FORALES], key=pem.normalizar)


def municipios(provincia: str | None) -> list[str]:
    """Municipios de la provincia (vacío si es foral o desconocida: entonces se escribe a mano)."""
    objetivo = pem.normalizar(provincia or "")
    for nombre, lista in _por_provincia().items():
        if pem.normalizar(nombre) == objetivo:
            return lista
    return []


def esta_en_la_lista(provincia: str | None, municipio: str | None) -> bool:
    objetivo = pem.normalizar(municipio or "")
    return any(pem.normalizar(m) == objetivo for m in municipios(provincia))


def mismo(a: str | None, b: str | None) -> bool:
    """El mismo nombre sin contar mayúsculas ni tildes (la lista del Catastro va sin tildes)."""
    return bool(a) and bool(b) and pem.normalizar(a) == pem.normalizar(b)


def provincia_conocida(nombre: str | None) -> bool:
    return any(mismo(nombre, p) for p in provincias())

