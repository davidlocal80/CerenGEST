"""Cálculo de importes: redondeos, porcentajes, euros y desglose del IVA."""

from __future__ import annotations

from decimal import Decimal, ROUND_HALF_UP
from ..contabilidad import a_centimos
from ..terceros import DatoInvalido

D = Decimal


# --- Cálculo ----------------------------------------------------------------------------------------

def _r(x: Decimal) -> int:
    return int(x.quantize(D(1), rounding=ROUND_HALF_UP))


def _p(fraccion: Decimal) -> str:
    """0,21 → «21»; 0,105 → «10,5»."""
    return format((fraccion * 100).normalize(), "f").replace(".", ",")


def _eur(cent: int) -> str:
    """123456 → «1.234,56»."""
    signo, cent = ("-" if cent < 0 else ""), abs(cent)
    entero = f"{cent // 100:,}".replace(",", ".")
    return f"{signo}{entero},{cent % 100:02d}"


def _linea_iva(lado: str, base: int, pct: Decimal, cuota: int, deducible: bool = True,
               inversion: bool = False, regimen: str = "interior") -> dict:
    return {"lado": lado, "base_cent": base, "pct": _p(pct), "cuota_cent": cuota,
            "deducible": int(deducible), "inversion": int(inversion), "regimen": regimen}


def leer_lineas_iva(texto: str | None) -> list[tuple[int, Decimal]]:
    """«100,00:21;50:10» → [(10000, 0.21), (5000, 0.10)]. Las líneas sin base se ignoran."""
    lineas = []
    for trozo in (texto or "").split(";"):
        if ":" not in trozo:
            continue
        base, pct = trozo.split(":", 1)
        if not base.strip():
            continue
        lineas.append((_importe(base, "La base"), _pct(pct or "0", "El IVA")))
    return lineas


def _pct(texto: str | None, nombre: str) -> Decimal:
    t = (texto or "0").strip().replace("%", "").replace(",", ".") or "0"
    try:
        v = D(t)
    except Exception as exc:
        raise DatoInvalido(f"{nombre}: «{texto}» no es un porcentaje.") from exc
    if not 0 <= v <= 100:
        raise DatoInvalido(f"{nombre} debe estar entre 0 y 100.")
    return v / 100


def _importe(texto: str | None, nombre: str, opcional: bool = False) -> int:
    if not (texto or "").strip():
        if opcional:
            return 0
        raise DatoInvalido(f"Falta: {nombre}.")
    v = a_centimos(texto)
    if v < 0:
        raise DatoInvalido(f"{nombre} no puede ser negativo.")
    if v == 0 and not opcional:
        raise DatoInvalido(f"{nombre} debe ser mayor que cero.")
    return v


def desglose_desde_total(total: int, iva: Decimal, ret: Decimal) -> tuple[int, int, int]:
    """Base, IVA y retención de una factura conocido su total a pagar (base + IVA − retención)."""
    if total <= 0:
        return 0, 0, 0
    base = _r(D(total) / (1 + iva - ret))
    cuota_iva, cuota_ret = _r(base * iva), _r(base * ret)
    base = total - cuota_iva + cuota_ret   # cuadra al céntimo con el total
    return base, cuota_iva, cuota_ret
