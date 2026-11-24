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
