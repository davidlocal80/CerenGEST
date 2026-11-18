"""P11: previsión de tesorería e impuestos, presupuesto anual y avisos."""

import re
from datetime import date

import pytest

from cerengest import entidad
from cerengest import operaciones as op
from cerengest import presupuesto_anual as pa
from cerengest import tesoreria as tes
from cerengest import terceros as ter
from cerengest.contabilidad import Linea, registrar_asiento
from cerengest.terceros import DatoInvalido

HOY = date(2026, 11, 18)          # miércoles: la primera semana va del lunes 16 al domingo 22


@pytest.fixture
def ejemplo(con):
    """Dos cobros con vencimiento, tres pagos, una factura periódica y un 303 (el del 4T)."""
    op.nuevo_banco(con, "Arquia")
    banco = op._cuenta_de(op._bolsa(con, "banco_arquia"))
    registrar_asiento(con, "2026-01-02", "Saldo inicial", [Linea(banco, debe_cent=1000000), Linea("100", haber_cent=1000000)])
    cliente = ter.crear_tercero(con, nombre="Cliente", es_cliente=1)
    rapido = ter.crear_tercero(con, nombre="Proveedor a 15 días", es_proveedor=1, dias_pago="15")
    normal = ter.crear_tercero(con, nombre="Proveedor a 30 días", es_proveedor=1)
    telefonia = ter.crear_tercero(con, nombre="Telefonía", es_proveedor=1)
    op.apuntar(con, "factura_emitida", {"fecha": "2026-11-01", "numero": "F26_001", "tercero": cliente,
                                        "base": "1000", "iva_pct": "21", "vencimiento": "2026-11-25"})
    op.apuntar(con, "factura_emitida", {"fecha": "2026-10-01", "numero": "F26_002", "tercero": cliente,
                                        "base": "500", "iva_pct": "21"})                       # venció el 31/10
    gasto = {"iva_pct": "21", "tipo_gasto": "629", "banco": "pendiente"}
    op.apuntar(con, "gasto_factura", {**gasto, "fecha": "2026-11-10", "tercero": rapido, "total": "121"})   # 25/11
    op.apuntar(con, "gasto_factura", {**gasto, "fecha": "2026-11-01", "tercero": normal, "total": "242"})   # 01/12
    op.apuntar(con, "gasto_factura", {**gasto, "fecha": "2026-10-01", "tercero": normal, "total": "363"})   # vencido
    for mes in ("08", "09", "10", "11"):          # telefonía: 50 € el día 5 de cada mes, ya pagados
        op.apuntar(con, "gasto_sin_factura", {"fecha": f"2026-{mes}-05", "tercero": telefonia, "total": "50",
                                              "tipo_gasto": "628", "banco": "banco_arquia", "concepto": "Teléfono"})
    return con


def test_prevision_semana_a_semana(ejemplo):
    p = tes.prevision(ejemplo, HOY)
    assert p["saldo"] == 1000000 - 4 * 5000                                     # 9.800 €
    semanas = [(f["desde"].isoformat(), f["entradas"], f["salidas"], f["saldo"]) for f in p["semanas"]]
    assert semanas == [
        ("2026-11-16", 60500, 36300, 1004200),        # F26_002 vencida (dudosa) y el gasto vencido
        ("2026-11-23", 121000, 12100, 1113100),       # F26_001 y el proveedor a 15 días
        ("2026-11-30", 0, 24200 + 5000, 1083900),     # proveedor a 30 días y el teléfono del 5/12
        ("2026-12-07", 0, 0, 1083900), ("2026-12-14", 0, 0, 1083900), ("2026-12-21", 0, 0, 1083900),
        ("2026-12-28", 0, 0, 1083900),
        ("2027-01-04", 0, 5000, 1078900),             # teléfono de enero
        ("2027-01-11", 0, 0, 1078900), ("2027-01-18", 0, 0, 1078900),
        ("2027-01-25", 0, 18900, 1060000),            # 303 del 4T: 315 − 126 de IVA, hasta el 30/01
        ("2027-02-01", 0, 5000, 1055000),             # teléfono de febrero
    ]
    dudosas = {l["concepto"] for l in p["semanas"][0]["lineas"] if l["dudosa"]}
    assert any("F26_002" in d for d in dudosas)
    meses = [(f["desde"].isoformat(), f["saldo"]) for f in p["meses"]]
    assert meses == [("2026-11-01", 1113100), ("2026-12-01", 1083900), ("2027-01-01", 1060000),
                     ("2027-02-01", 1055000), ("2027-03-01", 1050000), ("2027-04-01", 1045000)]
    assert (p["minimo"], p["fecha_minimo"].isoformat()) == (1004200, "2026-11-22")          # la primera semana
    assert not p["bajo_colchon"] and p["colchon"] == 300000


def test_colchon_y_retiradas_editables(ejemplo):
    tes.guardar_ajustes(ejemplo, "11.000", "1.000")
    p = tes.prevision(ejemplo, HOY)
    assert p["colchon"] == 1100000 and p["bajo_colchon"]
    assert p["retiradas_mes"] == 100000 and p["retiradas_escritas"]
    assert p["semanas"][2]["salidas"] == 24200 + 5000 + 100000          # la retirada de noviembre, el día 30
    assert any("por debajo del colchón" in a for a in tes.avisos(ejemplo, HOY))
    tes.guardar_ajustes(ejemplo, "", "")
    assert tes.colchon(ejemplo) == 300000 and tes.retiradas_mes(ejemplo, HOY) == 0
    with pytest.raises(DatoInvalido):
        tes.guardar_ajustes(ejemplo, "mucho", "")


def test_retiradas_de_los_socios_media_de_seis_meses(con):
    op.nuevo_banco(con, "Arquia")
    op.nuevo_socio(con, "Socia A", 50)
    for mes, euros in (("05", "600"), ("08", "600"), ("10", "600"), ("11", "999")):   # noviembre aún no cuenta
        op.apuntar(con, "socio_retira", {"fecha": f"2026-{mes}-10", "socio": "socio_socia_a", "importe": euros,
                                         "banco": "banco_arquia"})
    assert tes.retiradas_media(con, HOY) == 180000 // 6


def test_impuestos_y_provision_de_los_socios(ejemplo):
    imp = {(i["modelo"], i["periodo"]): i for i in tes.impuestos(ejemplo, HOY)}
    assert imp[("303", "4T")]["importe"] == 18900 and imp[("303", "4T")]["en_curso"]
    assert imp[("303", "3T")]["vencido"] and imp[("303", "3T")]["importe"] == 0
    assert [i["modelo"] for i in tes.impuestos(ejemplo, date(2027, 1, 10)) if i["informativo"]] == [
        "390", "184", "190", "347"]
    op.nuevo_socio(ejemplo, "Socia A", 50)
    op.nuevo_socio(ejemplo, "Socio B", 50)
    (a, b) = tes.provision_socios(ejemplo, HOY)
    assert a["rendimiento"] == b["rendimiento"] and a["provision"] == round(a["rendimiento"] * 0.2)
    assert a["falta"] == a["provision"]


def test_avisos_de_impuesto_cercano_y_pagos_vencidos(ejemplo):
    avisos = tes.avisos(ejemplo, date(2027, 1, 20))
    assert any("Modelo 303 4T 2026" in a and "30/01/2027" in a for a in avisos)
    assert any("pagos a proveedores vencidos" in a for a in avisos)


def test_presupuesto_anual(con):
    op.nuevo_banco(con, "Arquia")
    cliente = ter.crear_tercero(con, nombre="Cliente", es_cliente=1)
    for fecha, base in (("2025-03-01", "20000"), ("2025-09-01", "10000"), ("2026-02-01", "12000")):
        op.apuntar(con, "factura_emitida", {"fecha": fecha, "numero": f"F{fecha[2:4]}_{fecha[5:7]}",
                                            "tercero": cliente, "base": base, "iva_pct": "21"})
    for fecha in ("2025-05-01", "2026-03-01"):
        op.apuntar(con, "gasto_sin_factura", {"fecha": fecha, "total": "1200", "tipo_gasto": "625",
                                              "banco": "banco_arquia", "concepto": "Seguro"})
    assert pa.proponer(con, 2026) == 2
    assert pa.presupuesto(con, 2026) == {"705": 3000000, "625": 120000}
    pa.guardar(con, 2026, {"628": "600", "625": ""})
    assert pa.presupuesto(con, 2026) == {"705": 3000000, "628": 60000}
    r = pa.informe(con, 2026, date(2026, 3, 31))                       # tres meses con datos
    ing = {f["tipo"]: f for f in r["ingresos"]}
    assert (ing["705"]["real"], ing["705"]["proyeccion"]) == (1200000, 4800000)
    assert ing["705"]["desviacion"] == 1800000
    gas = {f["tipo"]: f for f in r["gastos"]}
    assert gas["625"]["presupuesto"] == 0 and gas["625"]["proyeccion"] == 480000
    assert gas["628"]["real"] == 0 and gas["628"]["desviacion"] == -60000
    assert r["resultado"]["presupuesto"] == 3000000 - 60000
    with pytest.raises(DatoInvalido):
        pa.guardar(con, 2026, {"xyz": "1"})


def test_migracion_m49(tmp_path, monkeypatch):
    from cerengest import esquema

    monkeypatch.setattr(esquema, "VERSION_ACTUAL", 48)
    con, _ = entidad.crear_entidad(tmp_path, "m49", "M49", "comunidad_bienes")
    monkeypatch.setattr(esquema, "VERSION_ACTUAL", len(esquema.MIGRACIONES))
    esquema.migrar(con)
    assert con.execute("SELECT count(*) FROM presupuesto_anual").fetchone()[0] == 0
    assert con.execute("SELECT count(*) FROM tesoreria_ajustes").fetchone()[0] == 0
    con.close()


def test_pantallas(ejemplo, entrar):
    from cerengest.web import crear_app

    c = entrar(crear_app(ejemplo))
    html = c.get("/contabilidad/prevision").get_data(as_text=True)
    assert "Próximas 12 semanas" in html and "Es una estimación" in html and "Provisión de los socios" in html
    token = re.search(r'name="_token" value="([^"]+)"', html).group(1)
    c.post("/contabilidad/prevision", data={"_token": token, "colchon": "5000", "retiradas": ""})
    assert tes.colchon(ejemplo) == 500000
    html = c.get("/contabilidad/presupuesto?anio=2026").get_data(as_text=True)
    assert "Proponer desde 2025" in html
    c.post("/contabilidad/presupuesto", data={"_token": token, "anio": "2026", "importe:628": "700"})
    assert pa.presupuesto(ejemplo, 2026) == {"628": 70000}
