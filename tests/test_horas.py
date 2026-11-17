from datetime import date, timedelta
from decimal import Decimal as D

import pytest

from cerengest import calculadora as calc
from cerengest import expedientes as exp
from cerengest import horas
from cerengest import presupuestos as pres
from cerengest.terceros import DatoInvalido

AYER = (date.today() - timedelta(days=1)).isoformat()


@pytest.fixture
def datos(con):
    david = horas.crear_persona(con, "David", "Arquitecto", 35, "30")
    colab = horas.crear_persona(con, "Colaboradora", "Delineación", 20, "25,50")
    id_e = exp.crear_expediente(con, "E26_060", "IEE")
    id_p = pres.crear(con, id_e, calc.Entrada(tipo="IEE_ITE", modo="horas", horas_totales=D("59.3"), km_ida=D(120)))
    pres.aceptar(con, id_p)
    return con, david, colab, id_e


def test_registrar_y_comparar_con_presupuesto(datos):
    con, david, colab, id_e = datos
    horas.registrar(con, AYER, david, "6", expediente_id=id_e, tipo="TECNICO")
    horas.registrar(con, AYER, colab, "4,5", expediente_id=id_e, tipo="TECNICO")
    horas.registrar(con, AYER, david, 2, expediente_id=id_e, tipo="IMPREVISTO")
    horas.registrar(con, AYER, david, 1, actividad="GESTION", nota="facturas")
    r = horas.de_expediente(con, id_e)
    assert r["reales"] == {"TECNICO": 10.5, "IMPREVISTO": 2.0, "VIAJE": 0.0}
    assert r["presupuestadas"]["TECNICO"] == pytest.approx(59.3)
    assert r["total_presupuestado"] == pytest.approx(71.3)
    assert r["consumido"] == pytest.approx(12.5 / 71.3)
    assert r["coste_cent"] == 6 * 3000 + round(4.5 * 2550) + 2 * 3000


def test_validaciones(datos):
    con, david, _, id_e = datos
    with pytest.raises(DatoInvalido, match="no ambos"):
        horas.registrar(con, AYER, david, 1, expediente_id=id_e, actividad="GESTION")
    with pytest.raises(DatoInvalido, match="futuros"):
        horas.registrar(con, (date.today() + timedelta(days=1)).isoformat(), david, 1, actividad="GESTION")
    with pytest.raises(DatoInvalido, match="entre 0 y 24"):
        horas.registrar(con, AYER, david, 0, actividad="GESTION")
    horas.registrar(con, AYER, david, 20, actividad="GESTION")
    with pytest.raises(DatoInvalido, match="ya tiene 20"):
        horas.registrar(con, AYER, david, 5, expediente_id=id_e)
    with pytest.raises(DatoInvalido, match="técnico, imprevisto o viaje"):
        horas.registrar(con, AYER, david, 1, expediente_id=id_e, tipo="GESTION")


def test_actividad_siempre_es_gestion(datos):
    con, david, _, _ = datos
    id_parte = horas.registrar(con, AYER, david, 1, actividad="FORMACION", tipo="TECNICO")
    assert con.execute("SELECT tipo FROM partes_horas WHERE id = ?", (id_parte,)).fetchone()[0] == "GESTION"


def test_calibracion(datos):
    con, david, _, id_e = datos
    horas.registrar(con, AYER, david, 20, expediente_id=id_e)
    for i in range(2, 6):
        horas.registrar(con, (date.today() - timedelta(days=i)).isoformat(), david, 15, expediente_id=id_e)
    from decimal import Decimal

    from cerengest import calibracion as cal

    assert cal.por_expediente(con) == []  # aún en curso
    exp.cambiar_estado(con, id_e, "terminado")
    (f,) = cal.por_expediente(con)
    assert f["reales"] == 80 and f["presupuestadas"] == Decimal("71.3")
    assert f["desviacion"] == (Decimal(80) - Decimal("71.3")) / Decimal("71.3")
    assert f["eur_h_real"] == (Decimal(f["base_cent"]) / 100 / 80).quantize(Decimal("0.01"))
    assert f["rentables"] is not None
    (c,) = cal.agregado(cal.por_expediente(con), "tipo")
    assert c["clave"] == "IEE_ITE" and c["reales"] == 80
    assert c["factor"] == Decimal(80) / Decimal("71.3")
    assert c["consejo"] == "Se tarda un 12 % más de lo presupuestado: sube las horas de la plantilla."
    (k,) = cal.agregado(cal.por_expediente(con), "categoria")
    assert k["expedientes"] == 1


def test_resumen_mensual(datos):
    con, david, colab, id_e = datos
    hoy = date.today()
    dia = hoy.replace(day=1).isoformat() if hoy.day > 1 else AYER
    horas.registrar(con, dia, david, 6, expediente_id=id_e)
    horas.registrar(con, dia, david, 2, actividad="GESTION")
    (r_david,) = [r for r in horas.resumen_mensual(con, int(dia[:4])) if r["persona"] == "David"]
    mes = int(dia[5:7]) - 1
    assert (r_david["encargos"][mes], r_david["gestion"][mes]) == (6, 2)
    assert r_david["pct_produccion"] == pytest.approx(0.75)


def test_borrar_parte(datos):
    con, david, _, id_e = datos
    id_parte = horas.registrar(con, AYER, david, 3, expediente_id=id_e)
    horas.borrar(con, id_parte)
    assert horas.de_expediente(con, id_e)["total_real"] == 0


def test_horas_rentables_del_expediente(datos):
    con, david, _, id_e = datos
    horas.registrar(con, AYER, david, 10, expediente_id=id_e)
    r = horas.de_expediente(con, id_e)
    # base 4.180 € − 288 € de kilometraje − RC, entre el coste hora del despacho
    cfg = calc.cargar_config(con, date.today().year)
    disponible = 4180 - 288 - float(3565 * cfg.pct_rc)
    assert r["horas_equilibrio"] == pytest.approx(disponible / float(cfg.coste_hora), abs=0.05)
    assert r["horas_con_beneficio"] < r["horas_equilibrio"]


def test_pantalla_de_calibracion(tmp_path, copia_demo, entrar):
    from cerengest.web import crear_app

    con, rec = copia_demo(tmp_path)
    id_e, codigo = con.execute("SELECT e.id, e.codigo FROM expedientes e JOIN presupuestos p ON p.expediente_id = e.id"
                               " AND p.estado = 'aceptado' LIMIT 1").fetchone()
    exp.cambiar_estado(con, id_e, "terminado")
    c = entrar(crear_app(con, rec))
    html = c.get("/calibracion", headers={"Host": "127.0.0.1"}).get_data(as_text=True)
    assert codigo in html and "Por categoría" in html
