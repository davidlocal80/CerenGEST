"""Versión del programa (P16).

El número vive en un solo sitio, `cerengest/__init__.py`, y va por fecha: `AAAA.MM.N` (año, mes y número de
entrega dentro del mes), para ver de un vistazo lo antiguo que es lo instalado en un equipo. Se enseña en «Este
equipo» junto a la versión del esquema, viaja en cada cambio que un equipo manda por la sincronización y, con
eso, cada equipo sabe qué versión tienen los demás (`sync_equipos`, propio de cada equipo).
"""

from __future__ import annotations

import re

from . import __version__

PROGRAMA = __version__
_VALIDA = re.compile(r"^\d{1,4}(\.\d{1,4}){0,3}$")


def valida(texto) -> bool:
    return isinstance(texto, str) and bool(_VALIDA.match(texto))


def orden(texto: str | None) -> tuple[int, ...]:
    """Para comparar versiones. Una versión desconocida o mal escrita va antes que cualquier otra."""
    if not valida(texto):
        return ()
    return tuple(int(parte) for parte in texto.split("."))


def descripcion() -> dict:
    """Lo que enseña «Este equipo»: versión del programa, del esquema y de dónde se ejecuta."""
    from . import equipo, esquema

    return {"programa": PROGRAMA, "esquema": esquema.VERSION_ACTUAL, "instalado": not equipo.en_desarrollo(),
            "carpeta": equipo.RAIZ}


def anotar_recibida(con, dispositivo: str, version: str | None, momento: str) -> None:
    """Deja dicho con qué versión del programa mandó `dispositivo` su último cambio (None: una anterior a que la
    versión viajara). Solo avanza: un cambio más antiguo que lo ya anotado no cambia nada."""
    con.execute(
        "INSERT INTO sync_equipos (dispositivo, version_programa, momento) VALUES (?, ?, ?)"
        " ON CONFLICT(dispositivo) DO UPDATE SET version_programa = excluded.version_programa,"
        " momento = excluded.momento WHERE excluded.momento >= sync_equipos.momento",
        (dispositivo, version if valida(version) else None, momento))


def de_los_equipos(con) -> dict[str, dict]:
    """{dispositivo: {"version", "momento", "estado"}} de los equipos de los que se ha recibido algo.
    `estado`: «igual», «anterior» (le falta actualizar) o «posterior» (es este equipo el que va por detrás)."""
    mia = orden(PROGRAMA)
    datos = {}
    for f in con.execute("SELECT dispositivo, version_programa, momento FROM sync_equipos"):
        suya = orden(f[1])
        datos[f[0]] = {"version": f[1], "momento": f[2],
                       "estado": "igual" if suya == mia else ("anterior" if suya < mia else "posterior")}
    return datos
