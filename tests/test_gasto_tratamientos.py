"""P7, tarea 2: gasto con factura simplificado, tipo «Vehículo» y tabla única de tratamientos."""

import json

import pytest

from cerengest import entidad
from cerengest import modelos as md
from cerengest import operaciones as op
from cerengest import terceros as ter


@pytest.fixture
def base(con):
    banco = op.nuevo_banco(con, "Arquia")
    proveedor = ter.crear_tercero(con, nombre="Estación de servicio", es_proveedor=1)
    return con, banco, proveedor


def _gasto(**extra):
    datos = {"fecha": "2026-10-10", "total": "121", "iva_pct": "21", "tipo_gasto": "6295", "banco": "banco_arquia"}
    datos.update(extra)
    return datos


def test_todos_los_tipos_de_gasto_tienen_tratamiento():
    assert set(op.TIPOS_GASTO) | set(op.TIPOS_GASTO_PERSONA) == set(op.TRATAMIENTOS)   # P15: los de una persona
    for codigo, t in op.TRATAMIENTOS.items():
        assert 0 <= t.iva_deducible <= 100
        assert t.apartado_184 is None or t.apartado_184 in op.APARTADOS_184
        assert t.inversion == (codigo in op.CLASES_BIEN)
        assert t.casillas_303 == op._CASILLAS_DEDUCIBLE[("interior", t.inversion)]


def test_apartados_del_184_como_antes():
    assert op.apartado_184("640") == op.apartado_184("6420") == "Gastos de personal"
    assert op.apartado_184("626") == op.apartado_184("668") == "Gastos financieros"
    assert op.apartado_184("681") == "Amortizaciones"
    assert op.apartado_184("629") == op.apartado_184("6291") == op.apartado_184("6295") == op.OTROS_184


def test_vehiculo_deduce_la_mitad_del_iva_y_no_resta_en_el_irpf(base):
    con, _, proveedor = base
    plan = op.preparar(con, "gasto_factura", _gasto(tercero=proveedor))
    cuentas = {ln.cuenta: ln.debe_cent for ln in plan.lineas if ln.debe_cent}
    assert cuentas == {"6295": 10000 + 1050, "472": 1050}
    assert plan.datos_extra["importe_no_deducible"] == 11050
    assert [(x["base_cent"], x["cuota_cent"], x["deducible"]) for x in plan.iva] == [(5000, 1050, 1), (5000, 1050, 0)]
    assert any("se deduce el 50 %" in t for t, _ in plan.detalle)
    op.apuntar(con, "gasto_factura", _gasto(tercero=proveedor))
    b = md.borrador(con, "303", 2026, "4T")
    assert (b.casillas["28"], b.casillas["29"]) == (5000, 1050)
    r = md.rendimiento_fiscal(con, "2026-01-01", "2026-12-31")
    assert r["gastos"] == 0


def test_vehiculo_de_uso_exclusivo_deduce_todo(base):
    con, _, proveedor = base
    plan = op.preparar(con, "gasto_factura", _gasto(tercero=proveedor, afectacion_exclusiva="1"))
    assert {ln.cuenta: ln.debe_cent for ln in plan.lineas if ln.debe_cent} == {"6295": 10000, "472": 2100}
    assert plan.datos_extra["importe_no_deducible"] == 0
    assert [(x["base_cent"], x["deducible"]) for x in plan.iva] == [(10000, 1)]


def test_vehiculo_sin_factura_tampoco_resta_salvo_uso_exclusivo(base):
    con, _, _ = base
    datos = {"fecha": "2026-10-10", "concepto": "Peaje", "total": "8", "tipo_gasto": "6295", "banco": "banco_arquia"}
    assert op.preparar(con, "gasto_sin_factura", datos).datos_extra["importe_no_deducible"] == 800
    datos["afectacion_exclusiva"] = "1"
    assert op.preparar(con, "gasto_sin_factura", datos).datos_extra["importe_no_deducible"] == 0


def test_representacion_y_donaciones_siguen_igual(base):
    con, _, _ = base
    plan = op.preparar(con, "gasto_factura", _gasto(tipo_gasto="6291"))
    assert {ln.cuenta: ln.debe_cent for ln in plan.lineas if ln.debe_cent} == {"6291": 12100}
    plan = op.preparar(con, "gasto_factura", _gasto(tipo_gasto="678", iva_pct="0", total="50"))
    assert plan.datos_extra["importe_no_deducible"] == 5000


def test_gasto_con_factura_con_los_campos_a_la_vista(base):
    con, _, proveedor = base
    visibles = [c.nombre for c in op.TIPOS["gasto_factura"]["campos"] if not c.mas]
    assert visibles == ["tercero", "numero", "fecha", "total", "iva_pct", "tipo_gasto", "banco"]
    id_op = op.apuntar(con, "gasto_factura", {"tercero": proveedor, "numero": "T-1", "fecha": "2026-10-11",
                                               "total": "60,50", "iva_pct": "21", "tipo_gasto": "628",
                                               "banco": "banco_arquia"})
    o = con.execute("SELECT grupo, importe_cent FROM operaciones WHERE id = ?", (id_op,)).fetchone()
    assert (o["grupo"], o["importe_cent"]) == ("comunes", 6050)


def test_mas_opciones_se_abre_cuando_hace_falta(base):
    con, _, proveedor = base
    abrir = op.abrir_mas_opciones
    assert not abrir(con, "gasto_factura", {"tipo_gasto": "628", "ret_pct": "0", "iva_pct": "21"})
    for tipo in ("623", "217", "6292", "6291", "6295"):
        assert abrir(con, "gasto_factura", {"tipo_gasto": tipo}), tipo
    assert abrir(con, "gasto_factura", {"tipo_gasto": "628", "ret_pct": "15"})
    assert abrir(con, "gasto_factura", {"tipo_gasto": "628", "justificante": "ticket"})
    # un proveedor que ya nos facturó con retención
    op.apuntar(con, "gasto_factura", _gasto(tercero=proveedor, tipo_gasto="623", ret_pct="15", total="106"))
    assert abrir(con, "gasto_factura", {"tercero": proveedor, "tipo_gasto": "628"})


def test_migracion_m43_crea_la_cuenta_del_vehiculo(tmp_path, monkeypatch):
    from cerengest import esquema

    monkeypatch.setattr(esquema, "VERSION_ACTUAL", 42)
    con, _ = entidad.crear_entidad(tmp_path, "m43", "M43", "comunidad_bienes")
    con.execute("DELETE FROM cuentas WHERE codigo = '6295'")
    monkeypatch.setattr(esquema, "VERSION_ACTUAL", len(esquema.MIGRACIONES))
    esquema.migrar(con)
    assert con.execute("SELECT tipo FROM cuentas WHERE codigo = '6295'").fetchone()[0] == "gasto"
    con.close()


def test_web_gasto_con_factura_y_mas_opciones(con, entrar):
    from cerengest.web import crear_app

    op.nuevo_banco(con, "Arquia")
    app = crear_app(con)
    c = entrar(app)
    html = c.get("/contabilidad/operacion/gasto_factura").get_data(as_text=True)
    assert 'class="mas-opciones"' in html and "operacion.js" in html
    assert 'class="mas-opciones" data-tipos-con-opciones="' in html and "6295" in html
    abierto = c.get("/contabilidad/operacion/gasto_factura?tipo_gasto=6295").get_data(as_text=True)
    assert 'data-tipos-con-opciones="' in abierto and "\" open>" in abierto.split('class="mas-opciones"')[1][:400]
    token = c.get("/contabilidad").get_data(as_text=True).split('name="_token" value="')[1].split('"')[0]
    r = c.post("/contabilidad/operacion/gasto_factura", data={
        "_token": token, "accion": "apuntar", "fecha": "2026-10-11", "total": "121", "iva_pct": "21",
        "tipo_gasto": "6295", "banco": "banco_arquia"})
    assert r.status_code == 302
    d = json.loads(con.execute("SELECT datos FROM operaciones WHERE tipo = 'gasto_factura'").fetchone()[0])
    assert d["importe_no_deducible"] == 11050
