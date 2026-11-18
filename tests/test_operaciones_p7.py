"""P7, tarea 6: tipos de operación que faltaban."""

import json

import pytest

from cerengest import contabilidad as cont
from cerengest import ejercicios
from cerengest import expedientes as exp
from cerengest import informes_contables as inf
from cerengest import modelos as md
from cerengest import operaciones as op
from cerengest import terceros as ter
from cerengest.terceros import DatoInvalido


@pytest.fixture
def base(con):
    op.nuevo_banco(con, "Arquia")
    op.nuevo_socio(con, "Socia A", 50)
    op.nuevo_socio(con, "Socio B", 50)
    cliente = ter.crear_tercero(con, nombre="Comunidad Calle Mayor 5", nif="H37000007", es_cliente=1)
    proveedor = ter.crear_tercero(con, nombre="Aparejador", nif="12345678Z", es_proveedor=1)
    id_e = exp.crear_expediente(con, "E26_001", "ITE", categoria="EDIFICACION", cliente_id=cliente)
    return con, {"cliente": cliente, "proveedor": proveedor, "exp": id_e, "banco": "banco_arquia"}


def _factura(con, b, fecha="2026-04-10", numero="F26_001", base="4000", ret="0"):
    return op.apuntar(con, "factura_emitida", {"fecha": fecha, "numero": numero, "expediente": b["exp"],
                                               "base": base, "iva_pct": "21", "ret_pct": ret})


def _cuadra(con, plan):
    assert sum(l.debe_cent for l in plan.lineas) == sum(l.haber_cent for l in plan.lineas)


def _saldos(con, id_op):
    a = con.execute("SELECT asiento_id FROM operaciones WHERE id = ?", (id_op,)).fetchone()[0]
    return {f["cuenta"]: f["s"] for f in con.execute(
        "SELECT cuenta, SUM(debe_cent - haber_cent) AS s FROM apuntes WHERE asiento_id = ? GROUP BY cuenta", (a,))}


# --- Rectificativas ---------------------------------------------------------------------------------------------------

def test_rectificativa_emitida_parcial_en_303_390_y_347(base):
    con, b = base
    id_f = _factura(con, b)                                              # 4.000 + 840 = 4.840
    datos = {"fecha": "2026-05-15", "factura": id_f, "numero": "R26_001", "base": "1000", "concepto": "Descuento"}
    plan = op.preparar(con, "rectificativa_emitida", datos)
    _cuadra(con, plan)
    assert {(l.cuenta, l.debe_cent, l.haber_cent) for l in plan.lineas} == {
        ("705", 100000, 0), ("477", 21000, 0), ("430", 0, 121000)}
    queda = {(f["bolsa"], f["palabra"]): f["importe"] for f in op.asi_queda(con, plan.lineas)}
    assert queda[("Clientes", "nos pagan")] == 121000
    id_r = op.apuntar(con, "rectificativa_emitida", datos)
    assert [p for _, p in op.pendientes(con, "factura_emitida")] == [484000 - 121000]
    t = op.iva_por_tipos(con, "2026-04-01", "2026-06-30")["casillas"]
    assert (t["14"], t["15"]) == (-100000, -21000) and (t["07"], t["09"]) == (400000, 84000)
    assert t["27"] == 84000 - 21000
    b303 = md.borrador(con, "303", 2026, "2T")
    assert (b303.casillas["14"], b303.casillas["15"]) == (-100000, -21000)
    b390 = md.borrador(con, "390", 2026, "0A")
    assert (b390.casillas["29"], b390.casillas["30"]) == (-100000, -21000)
    assert b390.casillas["34"] == 84000 - 21000
    (fila,) = [x for x in md.operaciones_347(con, 2026) if x["clave"] == "B"]
    assert fila["total"] == 484000 - 121000 and fila["trimestres"][1] == 484000 - 121000
    # no se puede abonar más de lo que queda, ni repetir número, y la factura no se deshace antes que su abono
    with pytest.raises(DatoInvalido, match="como mucho 3.000,00"):
        op.preparar(con, "rectificativa_emitida", {**datos, "numero": "R26_002", "base": "3000,01"})
    with pytest.raises(DatoInvalido, match="ya está apuntada"):
        op.preparar(con, "rectificativa_emitida", datos)
    with pytest.raises(DatoInvalido, match="deshaz antes"):
        op.deshacer(con, id_f)
    op.deshacer(con, id_r)
    assert [p for _, p in op.pendientes(con, "factura_emitida")] == [484000]
    assert op.siguiente_factura(con, 2026, serie="R") == "R26_002"


def test_rectificativa_emitida_entera_de_factura_cobrada_y_con_retencion(base):
    con, b = base
    id_f = _factura(con, b, base="1000", ret="15")                       # 1.000 + 210 − 150 = 1.060
    op.apuntar(con, "cobro", {"fecha": "2026-04-20", "factura": id_f, "banco": b["banco"]})
    id_r = op.apuntar(con, "rectificativa_emitida", {"fecha": "2026-05-02", "factura": id_f, "numero": "R26_001"})
    assert _saldos(con, id_r) == {"705": 100000, "477": 21000, "430": -106000, "473": -15000}
    bal = inf.balance(con, "2026-12-31")
    assert bal["diferencia"] == 0
    assert {e["nombre"]: e["importe"] for e in bal["masas"][inf.PC]["epigrafes"]}[
        "Clientes con saldo a su favor"] == 106000
    # el 347 no lo cuenta (con retención: va en el 190 del cliente)
    assert md.operaciones_347(con, 2026) == []


def test_rectificativa_emitida_devuelta_por_el_banco(base):
    con, b = base
    id_f = _factura(con, b, base="1000")
    op.apuntar(con, "cobro", {"fecha": "2026-04-20", "factura": id_f, "banco": b["banco"]})
    id_r = op.apuntar(con, "rectificativa_emitida", {"fecha": "2026-05-02", "factura": id_f, "numero": "R26_001",
                                                     "base": "100", "banco": b["banco"]})
    assert _saldos(con, id_r) == {"705": 10000, "477": 2100, "5721": -12100}
    assert op.pendientes(con, "factura_emitida") == []


def test_rectificativa_recibida(base):
    con, b = base
    id_g = op.apuntar(con, "gasto_factura", {"fecha": "2026-04-03", "tercero": b["proveedor"], "numero": "A-7",
                                             "total": "1060", "iva_pct": "21", "ret_pct": "15", "tipo_gasto": "623",
                                             "grupo": "arquitectura", "banco": "pendiente"})
    datos = {"fecha": "2026-05-10", "gasto": id_g, "numero": "A-7R", "total": "530"}
    plan = op.preparar(con, "rectificativa_recibida", datos)
    _cuadra(con, plan)
    assert {(l.cuenta, l.debe_cent, l.haber_cent) for l in plan.lineas} == {
        ("623", 0, 50000), ("472", 0, 10500), ("4751", 7500, 0), ("410", 53000, 0)}
    id_r = op.apuntar(con, "rectificativa_recibida", datos)
    assert [p for _, p in op.pendientes(con, "gasto_factura")] == [53000]
    t = op.iva_por_tipos(con, "2026-04-01", "2026-06-30")["casillas"]
    assert (t["40"], t["41"]) == (-50000, -10500) and t["29"] == 21000 and t["45"] == 21000 - 10500
    assert md.borrador(con, "390", 2026, "0A").casillas["62"] == -10500
    b111 = md.borrador(con, "111", 2026, "2T")
    assert (b111.casillas["08"], b111.casillas["09"]) == (100000 - 50000, 15000 - 7500)
    op.deshacer(con, id_r)
    assert [p for _, p in op.pendientes(con, "gasto_factura")] == [106000]


def test_rectificativa_recibida_de_un_bien_de_inversion_no(base):
    con, b = base
    id_g = op.apuntar(con, "gasto_factura", {"fecha": "2026-04-03", "total": "1210", "iva_pct": "21",
                                             "tipo_gasto": "217", "banco": b["banco"]})
    with pytest.raises(DatoInvalido, match="bien de inversión"):
        op.preparar(con, "rectificativa_recibida", {"fecha": "2026-05-10", "gasto": id_g})


# --- Préstamos, intereses, multas y fianzas ----------------------------------------------------------------------------

def test_prestamo_y_cuotas(base):
    con, b = base
    id_p = op.apuntar(con, "prestamo", {"fecha": "2026-02-01", "nombre": "ICO 2026", "importe": "20000",
                                        "banco": b["banco"], "plazo": "largo"})
    assert _saldos(con, id_p) == {"5721": 2000000, "170": -2000000}
    (p,) = op.prestamos_vivos(con)
    assert p["pendiente_cent"] == 2000000 and p["cuenta"] == "170"
    cuota = {"fecha": "2026-03-01", "prestamo": p["id"], "capital": "400", "intereses": "55,20", "banco": b["banco"]}
    plan = op.preparar(con, "prestamo_cuota", cuota)
    assert {(l.cuenta, l.debe_cent, l.haber_cent) for l in plan.lineas} == {
        ("170", 40000, 0), ("662", 5520, 0), ("5721", 0, 45520)}
    id_c = op.apuntar(con, "prestamo_cuota", cuota)
    assert op.prestamos_vivos(con)[0]["pendiente_cent"] == 2000000 - 40000
    assert ejercicios.resultado(con, 2026) == -5520
    with pytest.raises(DatoInvalido, match="Solo quedan"):
        op.preparar(con, "prestamo_cuota", {**cuota, "capital": "19600,01"})
    with pytest.raises(DatoInvalido, match="cuotas apuntadas"):
        op.deshacer(con, id_p)
    op.deshacer(con, id_c)
    op.deshacer(con, id_p)
    assert op.prestamos_vivos(con) == []


def test_intereses_a_favor_y_multa(base):
    con, b = base
    id_i = op.apuntar(con, "intereses_a_favor", {"fecha": "2026-06-30", "importe": "10", "ret_pct": "19",
                                                 "banco": b["banco"]})
    assert _saldos(con, id_i) == {"5721": 810, "473": 190, "769": -1000}
    id_m = op.apuntar(con, "multa", {"fecha": "2026-07-01", "concepto": "Recargo del 303", "importe": "25",
                                     "banco": b["banco"]})
    assert _saldos(con, id_m) == {"678": 2500, "5721": -2500}
    r = md.rendimiento_fiscal(con, "2026-01-01", "2026-12-31")
    assert r["gastos"] == 0 and r["otros_ingresos"] == 1000 and r["ingresos"] == 0
    assert op.iva_por_tipos(con, "2026-01-01", "2026-12-31")["casillas"]["29"] == 0


def test_fianzas(base):
    con, b = base
    alta = {"fecha": "2026-01-15", "movimiento": "alta", "importe": "900", "plazo": "largo", "banco": b["banco"]}
    assert _saldos(con, op.apuntar(con, "fianza_entregada", alta)) == {"260": 90000, "5721": -90000}
    assert _saldos(con, op.apuntar(con, "fianza_entregada", {**alta, "movimiento": "devolucion"})) == {
        "260": -90000, "5721": 90000}
    assert _saldos(con, op.apuntar(con, "fianza_recibida", {**alta, "plazo": "corto"})) == {
        "5721": 90000, "560": -90000}
    assert _saldos(con, op.apuntar(con, "fianza_recibida", {**alta, "plazo": "corto", "movimiento": "devolucion"})) == {
        "560": 90000, "5721": -90000}
    assert ejercicios.resultado(con, 2026) == 0


# --- Venta o baja de un equipo -----------------------------------------------------------------------------------------

def _equipo(con, b, fecha="2025-01-10", total="2420"):
    op.apuntar(con, "gasto_factura", {"fecha": fecha, "total": total, "iva_pct": "21", "tipo_gasto": "217",
                                      "banco": b["banco"], "concepto": "Ordenador"})
    return op.bienes(con)[0]


def test_venta_de_un_equipo_con_beneficio(base):
    con, b = base
    bien = _equipo(con, b)                                       # 2.000 sin IVA, 26 % anual
    op.apuntar_amortizaciones(con, 2025)
    acumulada = op.amortizado(con, bien["id"])
    plan = op.preparar(con, "venta_bien", {"fecha": "2026-01-05", "bien": bien["id"], "precio": "1700",
                                           "iva_pct": "21", "banco": b["banco"]})
    _cuadra(con, plan)
    assert any("amortizaciones de 2026" in a for a in plan.avisos)     # la de 2026 hasta la venta, sin apuntar
    beneficio = 170000 - (200000 - acumulada)
    lineas = {(l.cuenta, l.debe_cent, l.haber_cent) for l in plan.lineas}
    assert ("2817", acumulada, 0) in lineas and ("217", 0, 200000) in lineas and ("477", 0, 35700) in lineas
    assert ("771", 0, beneficio) in lineas
    id_v = op.apuntar(con, "venta_bien", {"fecha": "2026-01-05", "bien": bien["id"], "precio": "1700",
                                          "iva_pct": "21", "banco": b["banco"]})
    assert con.execute("SELECT estado, fecha_baja FROM bienes WHERE id = ?", (bien["id"],)).fetchone()[0] == "baja"
    assert op.iva_por_tipos(con, "2026-01-01", "2026-03-31")["casillas"]["09"] == 35700
    op.deshacer(con, id_v)
    assert con.execute("SELECT estado FROM bienes WHERE id = ?", (bien["id"],)).fetchone()[0] == "activo"


def test_baja_de_un_equipo_sin_venta_es_perdida_y_avisa_de_amortizaciones(base):
    con, b = base
    bien = _equipo(con, b, fecha="2024-03-01")
    op.apuntar_amortizaciones(con, 2024)
    plan = op.preparar(con, "venta_bien", {"fecha": "2026-06-30", "bien": bien["id"]})
    assert any("amortizaciones de 2026" in a for a in plan.avisos)
    acumulada = op.amortizado(con, bien["id"])
    assert {(l.cuenta, l.debe_cent, l.haber_cent) for l in plan.lineas} == {
        ("2817", acumulada, 0), ("671", 200000 - acumulada, 0), ("217", 0, 200000)}


# --- Bloqueos y balance ------------------------------------------------------------------------------------------------

def test_presentado_y_cerrado_bloquean(base):
    con, b = base
    id_f = _factura(con, b, fecha="2026-04-10")
    con.execute("INSERT INTO presentaciones (id, modelo, ejercicio, periodo, desde, hasta, cuentas, estado, datos, huella,"
                " autorizado_en) VALUES ('x', '303', 2026, '2T', '2026-04-01', '2026-06-30', '472|477', 'presentado',"
                " '{}', 'h', 'x')")
    with pytest.raises(DatoInvalido, match="presentado"):
        op.apuntar(con, "rectificativa_emitida", {"fecha": "2026-05-01", "factura": id_f, "numero": "R26_001"})
    con.execute("INSERT INTO ejercicios (anio, estado, modificado) VALUES (2025, 'cerrado', 'x')")
    with pytest.raises(DatoInvalido, match="cerrado"):
        op.apuntar(con, "fianza_entregada", {"fecha": "2025-12-01", "importe": "10", "banco": b["banco"]})


def test_el_balance_cuadra_tras_un_tipo_nuevo_de_cada(base):
    con, b = base
    id_f = _factura(con, b, ret="15")
    op.apuntar(con, "rectificativa_emitida", {"fecha": "2026-05-15", "factura": id_f, "numero": "R26_001",
                                              "base": "500"})
    id_g = op.apuntar(con, "gasto_factura", {"fecha": "2026-04-03", "tercero": b["proveedor"], "total": "1060",
                                             "iva_pct": "21", "ret_pct": "15", "tipo_gasto": "623",
                                             "banco": b["banco"]})
    op.apuntar(con, "rectificativa_recibida", {"fecha": "2026-05-10", "gasto": id_g, "total": "106"})
    op.apuntar(con, "prestamo", {"fecha": "2026-02-01", "nombre": "ICO", "importe": "5000", "banco": b["banco"],
                                 "plazo": "corto"})
    op.apuntar(con, "prestamo_cuota", {"fecha": "2026-03-01", "prestamo": op.prestamos_vivos(con)[0]["id"],
                                       "capital": "400", "intereses": "20", "banco": b["banco"]})
    op.apuntar(con, "intereses_a_favor", {"fecha": "2026-06-30", "importe": "10", "banco": b["banco"]})
    op.apuntar(con, "multa", {"fecha": "2026-07-01", "concepto": "Multa", "importe": "60", "banco": b["banco"]})
    op.apuntar(con, "fianza_entregada", {"fecha": "2026-01-15", "importe": "900", "banco": b["banco"]})
    op.apuntar(con, "fianza_recibida", {"fecha": "2026-01-15", "importe": "300", "plazo": "corto",
                                        "banco": b["banco"]})
    bien = _equipo(con, b, fecha="2026-01-10")
    op.apuntar(con, "venta_bien", {"fecha": "2026-09-01", "bien": bien["id"], "precio": "500", "banco": b["banco"]})
    bal = inf.balance(con, "2026-12-31")
    assert bal["diferencia"] == 0 and bal["sin_epigrafe"] == []
    assert inf.resultado_mensual(con, 2026)["resultado"] == ejercicios.resultado(con, 2026)
    tipos = {o for (o,) in con.execute("SELECT DISTINCT tipo FROM operaciones")}
    assert {t for t in op.TIPOS_OTROS if not t.endswith("saldo_favor")} <= tipos    # los de P10, en test_cobros
    assert json.loads(con.execute("SELECT datos FROM operaciones WHERE tipo = 'multa'").fetchone()[0])[
        "importe_no_deducible"] == 6000
    assert cont.saldo(con, "6") > 0


def test_formularios_de_los_tipos_nuevos(base, entrar):
    from cerengest.web import crear_app

    con, b = base
    _factura(con, b)
    c = entrar(crear_app(con))
    for tipo in op.TIPOS_OTROS:
        r = c.get(f"/contabilidad/operacion/{tipo}")
        assert r.status_code == 200, tipo
    html = c.get("/contabilidad/operacion/rectificativa_emitida").get_data(as_text=True)
    assert 'value="R26_001"' in html and "F26_001" in html and "Ya devuelto por el banco" in html
    assert "Préstamos, fianzas y equipos" in c.get("/contabilidad").get_data(as_text=True)


def test_migracion_m46(tmp_path, monkeypatch):
    from cerengest import entidad, esquema

    monkeypatch.setattr(esquema, "VERSION_ACTUAL", 45)
    con, _ = entidad.crear_entidad(tmp_path, "m46", "M46", "comunidad_bienes")
    con.execute("DELETE FROM cuentas WHERE codigo IN ('170', '771')")
    monkeypatch.setattr(esquema, "VERSION_ACTUAL", len(esquema.MIGRACIONES))
    esquema.migrar(con)
    columnas = {f[1]: f[4] for f in con.execute("PRAGMA table_info(iva_lineas)")}
    assert columnas["rectificacion"] == "0"
    assert con.execute("SELECT count(*) FROM prestamos").fetchone()[0] == 0
    assert {c for (c,) in con.execute("SELECT codigo FROM cuentas WHERE codigo IN ('170', '771')")} == {"170", "771"}
    con.close()
