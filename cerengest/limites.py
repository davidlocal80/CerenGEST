"""Límites fiscales del año (P16): importes y porcentajes que cambian con los años, fuera del código.

Están en `referencias/limites_<año>.json`, cada uno con lo que es y su fuente. El programa no lleva ninguno
escrito: los lee de aquí con el año de la fecha de la operación (o del ejercicio del modelo). Si no hay archivo
de un año se usa el del año anterior más cercano (y, para años anteriores al primero, el primero): «Tareas del
año» lo avisa, y cada enero se comprueba que siguen vigentes.

Lo que no va aquí porque ya tiene su sitio: las tablas de nóminas (`nominas_tablas.json` y sus tablas), el
calendario de impuestos (agenda), los tipos de IVA (son casillas de los modelos), el tratamiento de cada tipo de
gasto (`operaciones/tipos.py`) y los precios del lector con Claude (`lector_claude.py`).
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from functools import lru_cache
from pathlib import Path
from types import MappingProxyType

CARPETA = Path(__file__).parent / "referencias"
_NOMBRE = re.compile(r"^limites_(\d{4})\.json$")

IMPORTES = ("manutencion_dia_cent", "manutencion_dia_pernoctando_cent", "escaso_valor_cent",
            "escaso_valor_total_anual_cent", "umbral_347_cent", "umbral_347_metalico_cent",
            "dificil_justificacion_maximo_cent",
            # P15: pago fraccionado del IRPF (modelo 130) de una persona física
            "pago_fraccionado_vivienda_maximo_cent",
            # P26: lo exento de las dietas y el kilometraje en la nómina
            "manutencion_dia_extranjero_cent", "manutencion_dia_pernoctando_extranjero_cent",
            "kilometraje_exento_km_cent")
PORCENTAJES = ("representacion_pct", "dificil_justificacion_pct", "suministros_vivienda_pct",
               "pago_fraccionado_pct", "pago_fraccionado_vivienda_pct", "pago_fraccionado_sin_obligacion_pct")
TABLAS = ("amortizacion_pct_maximo",)
TRAMOS = ("pago_fraccionado_minoracion",)      # [[hasta (céntimos), importe (céntimos)], …], de menor a mayor
CLAVES = IMPORTES + PORCENTAJES + TABLAS + TRAMOS


class ErrorLimites(RuntimeError):
    pass


@dataclass(frozen=True)
class Limites:
    anio: int                      # el año que se pidió
    anio_archivo: int              # el del archivo del que salen (puede ser anterior si falta el del año)
    manutencion_dia_cent: int
    manutencion_dia_pernoctando_cent: int
    representacion_pct: Decimal
    escaso_valor_cent: int
    escaso_valor_total_anual_cent: int
    amortizacion_pct_maximo: MappingProxyType     # cuenta del bien → % anual máximo (texto, como en `bienes`)
    umbral_347_cent: int
    umbral_347_metalico_cent: int
    dificil_justificacion_pct: Decimal
    dificil_justificacion_maximo_cent: int
    suministros_vivienda_pct: Decimal
    pago_fraccionado_pct: Decimal                 # modelo 130: porcentaje sobre el rendimiento acumulado
    pago_fraccionado_minoracion: tuple            # ((rendimiento del año anterior hasta, minoración), …)
    pago_fraccionado_vivienda_pct: Decimal        # modelo 130, casilla 16
    pago_fraccionado_vivienda_maximo_cent: int
    pago_fraccionado_sin_obligacion_pct: Decimal  # ingresos con retención del año anterior que eximen del 130
    manutencion_dia_extranjero_cent: int          # P26: dietas exentas en el extranjero, sin y con pernocta
    manutencion_dia_pernoctando_extranjero_cent: int
    kilometraje_exento_km_cent: int               # P26: kilometraje exento por km
    detalle: MappingProxyType                     # clave → {"que", "fuente"}

    def manutencion(self, pernoctando: bool, extranjero: bool = False) -> int:
        if extranjero:
            return (self.manutencion_dia_pernoctando_extranjero_cent if pernoctando
                    else self.manutencion_dia_extranjero_cent)
        return self.manutencion_dia_pernoctando_cent if pernoctando else self.manutencion_dia_cent

    def amortizacion(self, cuenta: str, si_falta: str = "100") -> str:
        return self.amortizacion_pct_maximo.get(cuenta, si_falta)


def anios_con_archivo(carpeta: Path | None = None) -> list[int]:
    carpeta = carpeta or CARPETA
    return sorted(int(m.group(1)) for m in (_NOMBRE.match(p.name) for p in carpeta.glob("limites_*.json")) if m)


def _anio_de_archivo(anio: int, carpeta: Path) -> int:
    disponibles = anios_con_archivo(carpeta)
    if not disponibles:
        raise ErrorLimites(f"Falta el archivo de límites fiscales (limites_<año>.json) en {carpeta}.")
    anteriores = [a for a in disponibles if a <= anio]
    return anteriores[-1] if anteriores else disponibles[0]


def _leer(anio: int, carpeta: Path) -> Limites:
    del_archivo = _anio_de_archivo(anio, carpeta)
    ruta = carpeta / f"limites_{del_archivo}.json"
    try:
        datos = json.loads(ruta.read_text(encoding="utf-8"))["limites"]
    except (OSError, ValueError, KeyError) as exc:
        raise ErrorLimites(f"El archivo de límites {ruta.name} no se puede leer: {exc}") from exc
    faltan = [c for c in CLAVES if c not in datos or "valor" not in datos[c]]
    if faltan:
        raise ErrorLimites(f"Al archivo de límites {ruta.name} le falta: {', '.join(faltan)}.")
    try:
        valores: dict = {c: int(datos[c]["valor"]) for c in IMPORTES}
        valores.update({c: Decimal(str(datos[c]["valor"])) for c in PORCENTAJES})
        tabla = {str(k): str(Decimal(str(v))) for k, v in datos["amortizacion_pct_maximo"]["valor"].items()}
        tramos = {c: tuple((int(hasta), int(importe)) for hasta, importe in datos[c]["valor"]) for c in TRAMOS}
    except (ArithmeticError, TypeError, ValueError, AttributeError) as exc:
        raise ErrorLimites(f"El archivo de límites {ruta.name} tiene un valor que no es un número.") from exc
    if any(v < 0 for v in valores.values()) or any(not 0 < Decimal(v) <= 100 for v in tabla.values()):
        raise ErrorLimites(f"El archivo de límites {ruta.name} tiene un valor fuera de rango.")
    for filas in tramos.values():
        if not filas or any(h < 0 or i < 0 for h, i in filas) or list(filas) != sorted(filas):
            raise ErrorLimites(f"El archivo de límites {ruta.name} tiene un valor fuera de rango.")
    valores.update(tramos)
    detalle = {c: {"que": datos[c].get("que", ""), "fuente": datos[c].get("fuente", "")} for c in CLAVES}
    return Limites(anio=anio, anio_archivo=del_archivo, amortizacion_pct_maximo=MappingProxyType(tabla),
                   detalle=MappingProxyType(detalle), **valores)


@lru_cache(maxsize=64)
def _del_anio(anio: int, carpeta: Path) -> Limites:
    return _leer(anio, carpeta)


def del_anio(anio: int | str, carpeta: Path | None = None) -> Limites:
    """Los límites que valen en `anio` (los de su archivo o, si falta, los del anterior más cercano)."""
    return _del_anio(int(anio), carpeta or CARPETA)


def de_fecha(fecha: str | date) -> Limites:
    """Los límites del año de una fecha (texto ISO o fecha)."""
    return del_anio(fecha.year if isinstance(fecha, date) else str(fecha)[:4])


def vigentes(hoy: date | None = None) -> Limites:
    return del_anio((hoy or date.today()).year)


def estado(anio: int, carpeta: Path | None = None) -> dict:
    """Para «Tareas del año»: si `anio` tiene su archivo y de cuál salen los valores que se usan."""
    lim = del_anio(anio, carpeta)
    return {"anio": int(anio), "propio": lim.anio_archivo == int(anio), "anio_archivo": lim.anio_archivo,
            "archivo": f"limites_{lim.anio_archivo}.json", "filas": tabla(lim)}


def euros(cent: int) -> str:
    """«3.005,06» o «300» (sin decimales si son ceros): para los textos que citan un límite."""
    from .formato import euros as _euros

    return _euros(cent, simbolo=False, sin_ceros=True)


def pct(valor: Decimal | str) -> str:
    """«5» o «7,5»: un porcentaje como se escribe."""
    texto = format(Decimal(str(valor)).normalize(), "f")
    return texto.replace(".", ",")


def tabla(lim: Limites) -> list[dict]:
    """Cada límite con su valor en llano, lo que es y su fuente."""
    filas = []
    for clave in CLAVES:
        if clave in IMPORTES:
            valor = f"{euros(getattr(lim, clave))} €"
        elif clave in PORCENTAJES:
            valor = f"{pct(getattr(lim, clave))} %"
        elif clave in TRAMOS:
            valor = "; ".join(f"hasta {euros(hasta)} €: {euros(importe)} €" for hasta, importe in getattr(lim, clave))
        else:
            valor = ", ".join(f"{cuenta}: {pct(p)} %" for cuenta, p in sorted(lim.amortizacion_pct_maximo.items()))
        filas.append({"clave": clave, "valor": valor, **lim.detalle[clave]})
    return filas
