"""Estimación baja: valores de referencia (13/11/2026), a los que se aplica el coeficiente del estudio."""

from decimal import Decimal as D

import pytest

from cerengest.estimacion_baja import COEFICIENTE, FASES_DEFECTO, EntradaBaja, Uso, calcular, horas_m2_base

TOL = D("0.03")  # redondeos a dos decimales


def C(valor) -> D:
    """Valor de referencia con el coeficiente del estudio."""
    return D(valor) * COEFICIENTE


def _h(sup, uso="Residencial", tip="Unifamiliar", interv="Nueva planta", **kw):
    return calcular(EntradaBaja([Uso(D(str(sup)), uso, tip, interv)], **kw))


@pytest.mark.parametrize("sup, total, doc, direc", [
    (1, "2.76", None, None), (10, "24.03", None, None), (25, "56.36", "39.45", "16.91"),
    (100, "203.56", "142.49", "61.07"), (186.4, "362.27", "253.59", "108.68"), (500, "891.26", None, None),
    (999, "1677.32", None, None), (1001, "1680.68", None, None), (1010, "1684.18", None, None),
    (5000, "7072.5", None, None), (20000, "23920", None, None),
])
def test_curva_unifamiliar(sup, total, doc, direc):
    r = _h(sup)
    assert abs(r.horas_total - C(total)) <= TOL
    if doc:
        assert abs(r.horas_documentacion - C(doc)) <= TOL and abs(r.horas_direccion - C(direc)) <= TOL


def test_curva_base_redondeada():
    assert [horas_m2_base(s) for s in (1, 100, 186.4, 500, 1000, 1010)] == \
        [D("2.40"), D("1.77"), D("1.69"), D("1.55"), D("1.46"), D("1.45")]


@pytest.mark.parametrize("uso, tip, total", [
    ("Residencial", "Plurifamiliar", "583.2"),  # a 300 m²
])
def test_plurifamiliar(uso, tip, total):
    assert abs(_h(300, uso, tip).horas_total - C(total)) <= TOL


@pytest.mark.parametrize("uso, tip, total", [
    ("Comercial", "Local en estructura", "310"), ("Comercial", "Local terminado", "852.5"),
    ("Aparcamiento", "Bajo rasante", "503.76"), ("Oficina", "Edificio de la Administración", "1472.5"),
    ("Hostelería", "Hotel 5*", "2286.26"), ("Pública concurrencia", "Teatro", "2015"),
    ("Docente", "Bibliotecas", "1433.76"), ("Deportivo", "Pista al aire libre", "62"),
    ("Sanitario", "Hospital", "2092.5"), ("Religioso", "Lugares de culto", "1123.76"),
    ("Transporte", "Aeropuerto", "1976.26"), ("Urbanización", "Ajardinamiento", "116.26"),
])
def test_tipologias_a_500(uso, tip, total):
    assert abs(_h(500, uso, tip).horas_total - C(total)) <= TOL


@pytest.mark.parametrize("interv, total", [
    ("Reforma menor", "90.57"), ("Reforma parcial", "181.13"), ("Reforma general", "271.7"),
    ("Rehabilitación parcial", "507.18"), ("Rehabilitación general", "652.08"),
])
def test_intervenciones(interv, total):
    assert abs(_h(186.4, interv=interv).horas_total - C(total)) <= TOL


def test_factores_se_suman_en_el_grupo_y_se_multiplican_entre_grupos():
    assert abs(_h(186.4, factores={"Formal": "Alto"}).horas_total - C("380.38")) <= TOL
    assert abs(_h(186.4, factores={"Formal": "Alto", "Funcional": "Alto"}).horas_total - C("398.5")) <= TOL
    f = {"Formal": "Alto", "Funcional": "Alto", "Posicionamiento": "Alto"}
    assert abs(_h(186.4, factores=f).horas_total - C("410.46")) <= TOL
    f["Distancia"] = "Bajo"
    assert abs(_h(186.4, factores=f).horas_total - C("402.48")) <= TOL


def test_fases():
    sin_do = {**FASES_DEFECTO, "Dirección de obra": D(0)}
    r = _h(186.4, fases=sin_do)
    assert abs(r.horas_total - C("271.7")) <= TOL and abs(r.horas_direccion - C("18.11")) <= TOL
    solo_doc = {**sin_do, "Liquidación de obra": D(0), "Estudio previo": D(0)}
    assert abs(_h(186.4, fases=solo_doc).horas_total - C("235.48")) <= TOL


def test_la_curva_usa_la_superficie_total():
    dos = calcular(EntradaBaja([Uso(D(100), "Residencial", "Unifamiliar"), Uso(D(100), "Residencial", "Unifamiliar")]))
    assert abs(dos.horas_total - C("386.4")) <= TOL  # igual que una fila de 200 m²


def test_datos_no_validos():
    with pytest.raises(ValueError):
        _h(100, "Residencial", "Castillo")
    with pytest.raises(ValueError):
        _h(100, factores={"Formal": "Extremo"})
