"""Registro de presupuestos (P3, C7a)."""

import re
from datetime import date
from decimal import Decimal

from cerengest import calculadora as calc
from cerengest import expedientes as exp
from cerengest import horas
from cerengest import presupuestos as pres
from cerengest import registro_presupuestos as reg


def _preparar(con):
    calc.cargar_configuracion_inicial(con)
    ana = horas.crear_persona(con, "Ana")
    e1 = exp.crear_expediente(con, "E26_001", "Uno", tipo_encargo="CEE_PISO", procedencia="Web")
    e2 = exp.crear_expediente(con, "E27_001", "Dos", tipo_encargo="CEE_PISO")
    entrada = calc.Entrada(tipo="CEE_PISO", modo="horas", horas_totales=Decimal(10))
    p1 = pres.crear(con, e1, entrada, fecha="2026-03-01", responsable_id=ana)
    pres.enviar(con, p1, "2026-03-02")
    p2 = pres.crear(con, e2, entrada, fecha="2027-01-10")
    pres.enviar(con, p2, "2027-01-11")
    pres.aceptar(con, p2, "2027-01-20")
    return ana, p1, p2


def test_filtros_columnas_y_totales(con):
    ana, p1, p2 = _preparar(con)
    todas = reg.filas(con, {}, hoy=date(2026, 3, 12))
    assert [f["id"] for f in todas] == [p2, p1]
    uno = next(f for f in todas if f["id"] == p1)
    assert uno["dias_sin_respuesta"] == 10 and uno["responsable"] == "Ana" and uno["procedencia"] == "Web"
    assert uno["eur_h"] == Decimal(uno["base_cent"]) / 100 / 10
    assert next(f for f in todas if f["id"] == p2)["dias_sin_respuesta"] is None
    assert [f["id"] for f in reg.filas(con, {"anio": "2027"})] == [p2]
    assert [f["id"] for f in reg.filas(con, {"estado": "enviado"})] == [p1]
    assert [f["id"] for f in reg.filas(con, {"responsable": ana})] == [p1]
    assert [f["id"] for f in reg.filas(con, {"procedencia": "-"})] == [p2]
    t = reg.totales(todas)
    assert t["presupuestos"] == 2 and t["aceptados"] == 1 and t["horas"] == 20
    assert t["base_cent"] == sum(f["base_cent"] for f in todas)


def test_exportar_a_excel(con, tmp_path):
    from openpyxl import load_workbook

    _preparar(con)
    destino = reg.exportar_excel(reg.filas(con, {}), tmp_path / "r.xlsx", {"enviado": "Enviado", "aceptado": "Aceptado"})
    hoja = load_workbook(destino).active
    assert hoja.cell(1, 1).value == "Expediente" and hoja.max_row == 4
    assert hoja.cell(4, 1).value == "Total"


def test_pantalla_y_exportacion(tmp_path, copia_demo, entrar):
    from cerengest.web import crear_app

    con, rec = copia_demo(tmp_path / "d")
    c = entrar(crear_app(con, rec, carpeta_exportaciones=tmp_path / "exp"))
    h = {"Host": "127.0.0.1"}
    html = c.get("/presupuestos?anio=2026&estado=&categoria=&responsable=&procedencia=", headers=h).get_data(as_text=True)
    assert "Días sin respuesta" in html and "Exportar a Excel" in html and "Aceptación por procedencia" in html
    token = re.search(r'name="_token" value="([^"]+)"', html).group(1)
    r = c.post("/presupuestos/exportar", data={"_token": token, "anio": "2026"}, headers=h)
    assert r.status_code == 302
    assert len(list((tmp_path / "exp").glob("registro_presupuestos_*.xlsx"))) == 1
