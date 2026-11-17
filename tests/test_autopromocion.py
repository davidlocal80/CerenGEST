"""Cuadro de costes de autopromoción (P4, tarea 6)."""

import json
import re
from decimal import Decimal as D

import pytest

from cerengest import autopromocion as ap
from cerengest import expedientes as exp
from cerengest.terceros import DatoInvalido

H = {"Host": "127.0.0.1"}


def test_cuadro_como_el_excel_de_villacastin():
    """E25_075: PEM 401.950; (182,30 + 92,04 × 80 %) × 1.000 = 255.932 de PEM virtual, como en el Excel."""
    datos = {**ap.PARTIDA, "pem": "401950", "sup_distribuida": "182.30", "sup_no_distribuida": "92.04",
             "no_distribuida_pct": "80",
             "proyecto_pct": "5.92", "do_pct": "2.54", "de_pct": "2.54", "css_pct": "1", "notaria": "0",
             "registro": "800"}
    r = ap.calcular(datos)
    b = {x["nombre"]: x for x in r["bloques"]}
    assert r["pem_virtual"] == D("255932.00")
    assert b["Ejecución"]["subtotal"] == D("442145.00")                                   # PEM + 10 %
    hon = [l["importe"] for l in b["Honorarios"]["lineas"]]
    assert hon[:5] == [D("15151.17"), D("6500.67"), D("6500.67"), D("2559.32"), D("1000.00")]   # = Excel
    assert hon[5] == D("6659.49")                                # IVA sin el OCT, = Excel (6.659,4864)
    assert b["Tasas y licencias"]["subtotal"] == D("12237.28")                         # = Excel (4 % + 500 + 1.500)
    gest = b["Gestiones"]
    assert gest["subtotal"] == 800 and [l["entra"] for l in gest["lineas"]] == [True, False, False]
    assert r["total"] == sum(x["subtotal"] for x in r["bloques"])
    # para vender: se suman el decenal (0,5 % del PEM) y el AJD de obra nueva (1,5 %)
    r2 = ap.calcular({**datos, "para_vender": True})
    assert r2["total"] - r["total"] == D("2009.75") + D("6029.25")


def test_parcela_con_itp_o_con_iva_y_ajd():
    base = {**ap.PARTIDA, "parcela_precio": "120000", "notaria": "2200"}
    parcela = {x["nombre"]: x for x in ap.calcular(base)["bloques"]}["Parcela"]
    assert parcela["subtotal"] == 120000 + 9600 + 2200
    parcela = {x["nombre"]: x for x in ap.calcular({**base, "vendedor_empresa": True})["bloques"]}["Parcela"]
    assert parcela["subtotal"] == 120000 + 25200 + 1800 + 2200
    with pytest.raises(DatoInvalido):
        ap.calcular({**base, "itp_pct": "mucho"})


def test_propuesta_desde_el_expediente_y_versiones(con):
    from cerengest import calculadora as calc
    from cerengest import superficies as sup

    calc.cargar_configuracion_inicial(con)
    e = exp.crear_expediente(con, "E26_075", "Vivienda", categoria="EDIFICACION")
    sup.guardar_filas(con, e, [sup.Fila("VIV_UNI_AISLADA", "distribuida", "obra_nueva", D(150)),
                               sup.Fila("VIV_UNI_AISLADA", "porches", "obra_nueva", D(40)),
                               sup.Fila("VIV_UNI_AISLADA", "garaje", "obra_nueva", D(30))])
    datos = ap.propuesta(con, e)
    assert (D(datos["sup_distribuida"]), D(datos["sup_no_distribuida"])) == (150, 50)     # porches al 50 %
    assert D(datos["pem"]) > 0
    v1 = ap.guardar(con, e, {**datos, "parcela_precio": "90.000"})
    v2 = ap.guardar(con, e, {**datos, "parcela_precio": "95.000"})
    assert [v["version"] for v in ap.versiones(con, e)] == [2, 1]
    assert json.loads(ap.obtener(con, v1)["datos"])["parcela_precio"] == "90.000"
    assert ap.propuesta(con, e)["parcela_precio"] == "95.000"                             # parte del último
    assert ap.datos_plantilla(ap.obtener(con, v2))["total"].endswith("€")


def test_pantalla_y_documento(tmp_path, copia_demo, entrar):
    from cerengest.plantillas_ejemplo import crear_si_faltan
    from cerengest.web import crear_app

    con, rec = copia_demo(tmp_path / "datos")
    crear_si_faltan(tmp_path / "plantillas")
    c = entrar(crear_app(con, rec, carpeta_plantillas=tmp_path / "plantillas", carpeta_documentos=tmp_path / "docs"))
    e = con.execute("SELECT id FROM expedientes WHERE codigo = 'E26_004'").fetchone()[0]
    datos_e = ap.propuesta(con, e)                                # E26_004: presupuesto aceptado de proyecto y DO
    assert datos_e["proyecto_con_do"] and datos_e["do_pct"] == "0" and D(datos_e["proyecto_importe"]) > 0
    assert "Cuadro de costes de autopromoción" in c.get(f"/expedientes/{e}?bloque=presupuestos", headers=H).get_data(as_text=True)
    html = c.get(f"/expedientes/{e}/autopromocion", headers=H).get_data(as_text=True)
    assert "Análisis de costes de autopromoción" in html and "PEM «virtual»" in html
    assert "autopromocion.docx" not in c.get(f"/expedientes/{e}", headers=H).get_data(as_text=True)  # no sale en «Documentos»
    token = re.search(r'name="_token" value="([^"]+)"', html)[1]
    datos = {k: ("1" if v is True else "" if v is False else v) for k, v in ap.propuesta(con, e).items()}
    r = c.post(f"/expedientes/{e}/autopromocion", headers=H, data={"_token": token, "accion": "calcular", **datos})
    assert r.status_code == 200 and "Sin guardar" in r.get_data(as_text=True)
    r = c.post(f"/expedientes/{e}/autopromocion", headers=H, data={"_token": token, **datos})
    assert r.status_code == 302
    cuadro = ap.ultima(con, e)
    r = c.post(f"/autopromocion/{cuadro['id']}/documento", headers=H, data={"_token": token})
    assert r.status_code == 302
    assert list((tmp_path / "docs" / "E26_004").glob("E26_004_autopromocion_v1_*.docx"))
