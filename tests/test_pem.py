from datetime import date
from decimal import Decimal as D

import pytest

from cerengest import pem
from cerengest.pem import EntradaPEM, Partida


def test_modulos_catastro_2026():
    m = pem.municipios()
    assert len(m) == 7610
    assert m["40263"]["municipio"] == "VILLACASTIN" and m["40263"]["mbc"] == 600
    assert m["37900"]["mbc"] == 810  # Salamanca capital


@pytest.mark.parametrize("nombre, provincia, codigo", [
    ("Villacastín", "Segovia", "40263"), ("Villares de la Reina", None, "37365"), ("salamanca", "Salamanca", "37900"),
    ("León", None, "24900"),
])
def test_buscar_municipio(nombre, provincia, codigo):
    assert pem.buscar_municipio(nombre, provincia)["codigo_ine"] == codigo


def test_colegio_por_provincia():
    assert pem.colegio_de(pem.municipios()["40263"]) == "COACYLE"
    assert pem.colegio_de(pem.municipios()["37157"]) == "COAL"  # Guijuelo


def test_pbe_villacastin_y_comparacion_coacyle():
    # E25_075: 182,30 m² distribuidos a 1.700 y 92,04 m² sin distribuir a 1.000 → PEM 401.950 €
    e = EntradaPEM([Partida("distribuida", D("182.3"), D(1700)), Partida("no_distribuida", D("92.04"), D(1000))],
                   tipologia="unifamiliar_aislada", codigo_ine="40263")
    r = pem.calcular(e)
    assert r.pem == D("401950.00")
    (ref,) = r.comparaciones
    assert ref["colegio"] == "COACYLE"
    assert ref["total"] == D("172620.60")       # 600·1,25·182,3 + 600·0,65·92,04
    assert round(ref["desviacion"], 2) == D("1.33")  # el PEM del estudio es un 133 % mayor
    assert r.pem != ref["total"]                 # la referencia no altera la estimación


def test_valoracion_rehabilitacion_e25_103():
    e = EntradaPEM([Partida("demolicion", D(96)), Partida("no_distribuida", D(47), D(1000)),
                    Partida("distribuida", D(31), D(1600)), Partida("rehabilitacion", D(190), D(1100))])
    assert pem.calcular(e, colegios=[]).pem == D("315200.00")


def test_coal_vivienda_aislada():
    e = EntradaPEM([Partida("distribuida", D(200)), Partida("no_distribuida", D(40))],
                   tipologia="unifamiliar_aislada", plantas=2, codigo_ine="37157")
    r = pem.calcular(e, fecha=date(2026, 11, 13))
    (ref,) = r.comparaciones
    assert ref["colegio"] == "COAL"
    assert ref["lineas"][0]["pr"] == D("902.00")       # 820 × 1,10 (aislada)
    assert ref["lineas"][1]["pr"] == D("451.00")       # 50 % sin distribuir
    assert ref["total"] == D("198440.00")
    assert ref["dentro_tolerancia"] is False


def test_coal_una_planta_aislada_y_reforma():
    e = EntradaPEM([Partida("distribuida", D(100)), Partida("rehabilitacion", D(100))],
                   tipologia="unifamiliar_aislada", plantas=1)
    ref = pem.calcular(e, fecha=date(2026, 3, 1), colegios=["COAL"]).comparaciones[0]
    assert ref["lineas"][0]["pr"] == D("902.00")       # a·b = 1,10 (no 1,21)
    assert ref["lineas"][1]["pr"] == D("541.20")       # × 0,6 reforma
    assert pem.pb_coal(date(2025, 6, 1)) == 800


def test_validaciones():
    with pytest.raises(ValueError):
        pem.calcular(EntradaPEM([]))
    with pytest.raises(ValueError):
        pem.calcular(EntradaPEM([Partida("distribuida", D(0))]))
    with pytest.raises(ValueError):
        pem.calcular(EntradaPEM([Partida("distribuida", D(10))], tipologia="castillo"))


def test_factor_de_actualizacion_en_los_modulos_propios():
    """Los módulos propios del estudio (euros de 2025) se multiplican por el factor del año."""
    from decimal import Decimal

    e = EntradaPEM([Partida("demolicion", Decimal(100))], tipologia="unifamiliar_aislada")
    base = pem.calcular(e, modulos={"demolicion": Decimal(100)}).pem
    assert pem.calcular(e, modulos={"demolicion": Decimal(100)}, factor=Decimal("1.1")).pem == base * Decimal("1.1")
