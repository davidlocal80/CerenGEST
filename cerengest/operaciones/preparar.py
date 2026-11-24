"""Calcular el asiento de una operación sin guardar nada."""

from __future__ import annotations

from ..terceros import DatoInvalido
from .comun import Plan, _fecha
from .preparar_gastos import _PrepararGastos
from .preparar_ingresos import _PrepararIngresos
from .preparar_otras import _PrepararOtras
from .preparar_persona import _PrepararPersona
from .preparar_personal import _PrepararPersonal
from .preparar_socios_impuestos import _PrepararSociosImpuestos
from .tipos import TIPOS, TIPOS_INTERNACIONALES


def preparar(con, tipo: str, datos: dict) -> Plan:
    """Calcula el asiento de una operación sin guardar nada (sirve para «Así queda»)."""
    if tipo not in TIPOS:
        raise DatoInvalido("Tipo de operación desconocido.")
    fecha = _fecha(datos)
    concepto = (datos.get("concepto") or "").strip()
    if tipo in TIPOS_INTERNACIONALES:
        from .. import internacional

        return internacional.PREPARAR[tipo](con, fecha, concepto, datos)
    g = getattr(_Preparar, tipo)
    return g(con, fecha, concepto, datos)



class _Preparar(_PrepararIngresos, _PrepararGastos, _PrepararSociosImpuestos, _PrepararOtras, _PrepararPersonal,
                _PrepararPersona):
    """Un método por tipo de operación de TIPOS (los internacionales están en internacional.py)."""
