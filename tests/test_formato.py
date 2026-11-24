"""Repaso de noviembre (F1): un solo sitio para escribir importes, números y fechas a la española."""

from decimal import Decimal as D

from cerengest import formato, limites
from cerengest import documentos as docs
from cerengest.operaciones.calculo import _eur
from cerengest.web import euros as filtro_euros


def test_euros_en_todas_sus_formas():
    assert formato.euros(123456) == "1.234,56 €" and formato.euros(-5) == "-0,05 €"
    assert formato.euros(None) == "" and formato.euros(30000, sin_ceros=True) == "300 €"
    assert formato.importe(123456789) == "1.234.567,89" and formato.casilla(123456) == "1234,56"
    assert formato.euros_de(D("1234.565")) == "1.234,57 €"           # medio céntimo, hacia arriba
    assert formato.numero("1234.50") == "1.234,5" and formato.numero(12) == "12" and formato.numero("x") == "x"
    assert formato.numero("2", decimales=2) == "2,00" and formato.fecha("2026-11-24T10:00") == "24/11/2026"


def test_las_copias_de_antes_dan_lo_mismo():
    """Lo que escribía cada copia, comprobado antes de unirlas."""
    assert filtro_euros(123456) == "1.234,56 €" and docs.euros(D("1234.56")) == "1.234,56 €"
    assert limites.euros(300506) == "3.005,06" and limites.euros(2500000) == "25.000"
    assert _eur(-123456) == "-1.234,56" and docs.numero("0.5") == "0,5"


def test_hojas_de_excel_con_lo_comun():
    """Repaso de noviembre (F7): toda exportación crea sus hojas igual (títulos en negrita, fijos, ancho legible)."""
    from cerengest import excel

    libro = excel.libro_nuevo()
    h = excel.hoja(libro, "Una hoja con un nombre demasiado largo para Excel", ["Cliente", "=FORMULA", "Importe (€)"])
    assert libro.sheetnames == ["Una hoja con un nombre demasiad"] and h.freeze_panes == "A2"
    assert h["A1"].font.bold and h["B1"].data_type == "s"                 # un título con «=» no es una fórmula
    assert h.column_dimensions["C"].width == 15 and excel.euros(123456) == D("1234.56") and excel.euros(None) is None
