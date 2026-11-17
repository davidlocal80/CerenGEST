"""Categorías de encargo (Edificación, CEE, ITE-IEE, Licencias...).

La categoría es la clasificación general del expediente y se elige de un desplegable.
El «tipo de encargo» de la calculadora (CEE_PISO, PROYECTO_DO, IEE_ITE...) es más
fino: cada tipo pertenece a una categoría, que se deduce de su código.

La lista es configurable: se pueden añadir, renombrar u ocultar categorías.
Las ocultas siguen valiendo para los expedientes que ya la tienen.
"""

from __future__ import annotations

import re
import unicodedata

from .bd import transaccion
from .terceros import DatoInvalido

CATEGORIAS_INICIALES = [
    ("EDIFICACION", "Edificación"),
    ("CEE", "CEE"),
    ("ITE_IEE", "ITE-IEE"),
    ("LICENCIAS", "Licencias"),
    ("URBANISMO", "Urbanismo"),
    ("INFORMES", "Informes"),
    ("DOCENCIA", "Docencia"),
    ("CONCURSOS", "Concursos"),
    ("BREEAM", "BREEAM"),
    ("OTROS", "Otros"),
]

# Prefijo del código de tipo de encargo → categoría (se mira en este orden).
_REGLAS = [
    (("CEE",), "CEE"),
    (("IEE", "ITE"), "ITE_IEE"),
    (("BREEAM",), "BREEAM"),
    (("CONCURSO",), "CONCURSOS"),
    (("DOCENCIA", "CURSO", "CLASE", "FORMACION"), "DOCENCIA"),
    (("LIC", "DR", "DECLARACION", "ACTIVIDAD", "APERTURA"), "LICENCIAS"),
    (("URB", "PLAN", "ESTUDIO_DETALLE", "SEGREG", "PARCEL"), "URBANISMO"),
    (("INFORME", "TASAC", "VALOR", "PERIT", "LEVANT", "DICTAMEN", "PATOLOG"), "INFORMES"),
    (("PROY", "EDIF", "PBE", "PB", "PE", "VIV", "REHAB", "REFORMA", "AMPLIA", "OBRA", "DO", "DEMOL"), "EDIFICACION"),
]


def _normal(texto: str) -> str:
    t = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode().upper()
    return re.sub(r"[^A-Z0-9]+", "_", t).strip("_")


def de_tipo(tipo_encargo: str | None) -> str | None:
    """Categoría que corresponde a un tipo de encargo (None si no hay tipo)."""
    if not tipo_encargo or not tipo_encargo.strip():
        return None
    t = _normal(tipo_encargo)
    if t in dict(CATEGORIAS_INICIALES):
        return t
    primera = t.split("_")[0]
    for prefijos, categoria in _REGLAS:
        if any(t.startswith(p) and (len(p) > 2 or primera == p) for p in prefijos):
            return categoria
    return "OTROS"


def sembrar(con) -> None:
    con.executemany(
        "INSERT OR IGNORE INTO categorias_encargo (codigo, nombre, orden) VALUES (?, ?, ?)",
        [(c, n, (i + 1) * 10) for i, (c, n) in enumerate(CATEGORIAS_INICIALES)],
    )


def lista(con, *, todas: bool = False):
    sql = "SELECT * FROM categorias_encargo"
    if not todas:
        sql += " WHERE activa = 1"
    return con.execute(sql + " ORDER BY orden, nombre").fetchall()


def nombres(con) -> dict[str, str]:
    return {f["codigo"]: f["nombre"] for f in lista(con, todas=True)}


def existe(con, codigo: str) -> bool:
    return con.execute("SELECT 1 FROM categorias_encargo WHERE codigo = ?", (codigo,)).fetchone() is not None


def crear(con, nombre: str) -> str:
    nombre = (nombre or "").strip()
    codigo = _normal(nombre)
    if not codigo:
        raise DatoInvalido("Escribe el nombre de la categoría.")
    if existe(con, codigo):
        raise DatoInvalido(f"Ya existe la categoría {nombre}.")
    orden = con.execute("SELECT COALESCE(MAX(orden), 0) + 10 FROM categorias_encargo").fetchone()[0]
    with transaccion(con):
        con.execute("INSERT INTO categorias_encargo (codigo, nombre, orden) VALUES (?, ?, ?)", (codigo, nombre, orden))
    return codigo


def cambiar(con, codigo: str, *, nombre: str | None = None, activa: bool | None = None,
            orden: int | None = None, casillas: dict[str, bool] | None = None) -> None:
    """`casillas`: qué enseña el expediente (P3B): {"promotor": …, "obra": …, "urbanismo": …}."""
    if not existe(con, codigo):
        raise DatoInvalido("Categoría desconocida.")
    if nombre is not None and not nombre.strip():
        raise DatoInvalido("El nombre no puede quedar vacío.")
    with transaccion(con):
        if nombre is not None:
            con.execute("UPDATE categorias_encargo SET nombre = ? WHERE codigo = ?", (nombre.strip(), codigo))
        if activa is not None:
            con.execute("UPDATE categorias_encargo SET activa = ? WHERE codigo = ?", (int(activa), codigo))
        if orden is not None:
            con.execute("UPDATE categorias_encargo SET orden = ? WHERE codigo = ?", (orden, codigo))
        if casillas is not None:
            con.execute("UPDATE categorias_encargo SET con_promotor = ?, con_obra = ?, con_urbanismo = ?"
                        " WHERE codigo = ?", (int(bool(casillas.get("promotor"))), int(bool(casillas.get("obra"))),
                                              int(bool(casillas.get("urbanismo"))), codigo))
