"""Repaso de noviembre (F2): leer y redondear números en un solo sitio."""

from decimal import Decimal as D

import pytest

from cerengest import numeros
from cerengest.terceros import DatoInvalido


def test_leer_y_redondear():
    assert numeros.leer("245.000") == D(245000) and numeros.leer("245.000,50") == D("245000.50")
    assert numeros.leer("186.4") == D("186.4") and numeros.leer("1.234 €") == D(1234)
    assert numeros.centimos(D("10.5")) == 11 and numeros.centimos(D("-10.5")) == -11
    assert numeros.decimal(None) == 0 and numeros.decimal(1.5) == D("1.5")


def test_porcentajes():
    assert numeros.leer_pct("35,5 %") == D("35.5") and numeros.leer_pct("", obligatorio=False) is None
    with pytest.raises(DatoInvalido, match="El avance va de 0 a 100") as ex:
        numeros.leer_pct("101", que="El avance", campo="pct")
    assert ex.value.campo == "pct"
    for malo in ("mucho", "", "NaN"):
        with pytest.raises(DatoInvalido, match="de 0 a 100"):
            numeros.leer_pct(malo)


def test_fechas_meses_y_trimestres():
    """Repaso de noviembre (F3): fechas, meses y trimestres en un solo sitio."""
    from datetime import date

    from cerengest import fechas

    assert fechas.leer(" 2026-02-28 ") == "2026-02-28" and fechas.leer("") is None
    assert fechas.leer("", hoy_si_falta=True) == date.today().isoformat()
    with pytest.raises(DatoInvalido, match="Falta la fecha") as ex:
        fechas.leer("", "vence", obligatoria=True)
    assert ex.value.campo == "vence"
    with pytest.raises(DatoInvalido, match="Fecha no válida"):
        fechas.leer("2026-02-30")
    assert fechas.leer_mes("2026-3") == "2026-03" and fechas.fin_de_mes("2028-02") == "2028-02-29"
    assert fechas.mes_anterior("2026-01") == "2025-12" and fechas.meses("2025-11", "2026-02") == [
        "2025-11", "2025-12", "2026-01", "2026-02"]
    assert fechas.trimestre_fechas("2026-1T") == ("2026-01-01", "2026-03-31")
    assert fechas.trimestre_fechas("2026-4T") == ("2026-10-01", "2026-12-31")
    assert fechas.trimestre_de("2026-08-15") == (2026, "3T")
