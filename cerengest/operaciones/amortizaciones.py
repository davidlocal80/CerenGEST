"""Apuntar las amortizaciones del año."""

from __future__ import annotations

from ..terceros import DatoInvalido
from .bienes import plan_amortizacion
from .comun import Plan
from .guardar import _guardar


def apuntar_amortizaciones(con, anio: int, usuario_id: str | None = None) -> str:
    p = plan_amortizacion(con, anio)
    if p["apuntada"]:
        raise DatoInvalido(f"Las amortizaciones de {anio} ya están apuntadas.")
    if not p["total"]:
        raise DatoInvalido(f"No hay nada que amortizar en {anio}.")
    plan = Plan("amortizacion", f"{anio}-12-31", f"Amortizaciones {anio}", p["total"], p["lineas"],
                referencia=str(anio),
                datos_extra={"anio": anio, "bienes": {f["bien"]["id"]: f["cuota"] for f in p["filas"]}})
    return _guardar(con, plan, {}, usuario_id)
