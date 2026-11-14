import pytest

from cerengest import contabilidad as cont
from cerengest import expedientes as exp
from cerengest import operaciones as op
from cerengest import terceros as ter
from cerengest.terceros import DatoInvalido


@pytest.fixture
def base(con):
    arquia = op.nuevo_banco(con, "Arquia")
    bbva = op.nuevo_banco(con, "BBVA CEREN")
    david = op.nuevo_socio(con, "David", 50)
    cliente = ter.crear_tercero(con, nombre="Promociones Tormes S.L.", es_cliente=1)
    id_e = exp.crear_expediente(con, "E26_010", "Vivienda en Cabrerizos", categoria="EDIFICACION", cliente_id=cliente)
    return con, {"arquia": arquia, "bbva": bbva, "david": david, "cliente": cliente, "exp": id_e}


def _saldo(con, codigo):
    return next(s for s in op.saldos(con, 2026) if s["codigo"] == codigo)


def test_bancos_y_socios_tienen_subcuenta(base):
    con, b = base
    assert b["arquia"] == "banco_arquia" and b["bbva"] == "banco_bbva_ceren"
    cuentas = {f["codigo"]: f["cuentas"] for f in op.bolsas(con)}
    assert cuentas["banco_arquia"] == "5721" and cuentas["banco_bbva_ceren"] == "5722"
    assert cuentas["socio_david"] == "5511|5571"
    with pytest.raises(DatoInvalido):
        op.nuevo_banco(con, "arquia")


def test_factura_con_iva_y_retencion(base):
    con, b = base
    plan = op.preparar(con, "factura_emitida", {"fecha": "2026-11-14", "numero": "F26_070", "expediente": b["exp"],
                                                "base": "1.000,00", "iva_pct": "21", "ret_pct": "15"})
    assert plan.importe_cent == 106000                      # 1.000 + 210 − 150
    queda = {(f["bolsa"], f["palabra"]): f["importe"] for f in op.asi_queda(con, plan.lineas)}
    assert queda == {("Clientes", "nos deben"): 106000, ("Hacienda: retenciones", "a nuestro favor"): 15000,
                     ("Ingresos", "ganado"): 100000, ("Hacienda: IVA", "a pagar"): 21000}
    id_f = op.apuntar(con, "factura_emitida", {"fecha": "2026-11-14", "numero": "F26_070", "expediente": b["exp"],
                                               "base": "1.000,00", "iva_pct": "21", "ret_pct": "15"})
    assert con.execute("SELECT tercero_id FROM operaciones WHERE id = ?", (id_f,)).fetchone()[0] == b["cliente"]
    with pytest.raises(DatoInvalido, match="ya está apuntada"):
        op.preparar(con, "factura_emitida", {"numero": "F26_070", "tercero": b["cliente"], "base": "1"})
    # cobro parcial y luego el resto
    op.apuntar(con, "cobro", {"fecha": "2026-11-20", "factura": id_f, "importe": "600", "banco": b["bbva"]})
    assert [p for _, p in op.pendientes(con, "factura_emitida")] == [46000]
    with pytest.raises(DatoInvalido, match="Solo quedan"):
        op.preparar(con, "cobro", {"factura": id_f, "importe": "500", "banco": b["bbva"]})
    op.apuntar(con, "cobro", {"fecha": "2026-11-25", "factura": id_f, "banco": b["arquia"]})
    assert op.pendientes(con, "factura_emitida") == []
    assert _saldo(con, "clientes")["importe"] == 0
    assert _saldo(con, "banco_bbva_ceren")["importe"] == 60000 and _saldo(con, "banco_arquia")["frase"] == "hay"
    assert cont.saldo(con, "705") == -100000


def test_gasto_con_factura_desde_el_total(base):
    con, b = base
    plan = op.preparar(con, "gasto_factura", {"fecha": "2026-11-03", "concepto": "Plotter", "total": "121",
                                              "iva_pct": "21", "tipo_gasto": "600", "grupo": "comunes",
                                              "banco": b["bbva"]})
    assert [(t, v) for t, v in plan.detalle] == [("Base", 10000), ("IVA 21 %", 2100), ("Total a pagar", 12100)]
    # colaborador con retención: total 106 = 100 + 21 − 15
    assert op.desglose_desde_total(10600, op.D("0.21"), op.D("0.15")) == (10000, 2100, 1500)
    # docencia: el IVA no se deduce, va al gasto
    plan = op.preparar(con, "gasto_factura", {"total": "121", "iva_pct": "21", "tipo_gasto": "629", "grupo": "exenta",
                                              "banco": b["bbva"]})
    assert {ln.cuenta: ln.debe_cent for ln in plan.lineas if ln.debe_cent} == {"629": 12100}


def test_gasto_pendiente_y_pago(base):
    con, b = base
    id_g = op.apuntar(con, "gasto_factura", {"fecha": "2026-10-05", "total": "106", "iva_pct": "21", "ret_pct": "15",
                                             "tipo_gasto": "623", "grupo": "arquitectura", "banco": "pendiente",
                                             "concepto": "Cálculo de estructura"})
    assert _saldo(con, "proveedores")["frase"] == "les debemos"
    ((g, pend),) = op.pendientes(con, "gasto_factura")
    assert g["id"] == id_g and pend == 10600
    op.apuntar(con, "pago_proveedor", {"fecha": "2026-10-20", "gasto": id_g, "banco": b["bbva"]})
    assert op.pendientes(con, "gasto_factura") == [] and _saldo(con, "proveedores")["importe"] == 0
    # 111 del 4.º trimestre: los 15 € retenidos al colaborador
    plan = op.preparar(con, "impuesto_111", {"fecha": "2027-01-20", "trimestre": "2026-4T", "banco": b["bbva"]})
    assert plan.importe_cent == 1500


def test_iva_del_trimestre(base):
    con, b = base
    op.apuntar(con, "factura_emitida", {"fecha": "2026-07-10", "numero": "F26_050", "tercero": b["cliente"],
                                        "base": "1000", "iva_pct": "21"})
    op.apuntar(con, "gasto_factura", {"fecha": "2026-08-01", "total": "121", "iva_pct": "21", "tipo_gasto": "628",
                                      "grupo": "comunes", "banco": b["bbva"]})
    assert op.iva_trimestre(con, "2026-3T")["resultado"] == 21000 - 2100
    id_303 = op.apuntar(con, "impuesto_303", {"fecha": "2026-10-20", "trimestre": "2026-3T", "banco": b["bbva"]})
    assert con.execute("SELECT importe_cent FROM operaciones WHERE id = ?", (id_303,)).fetchone()[0] == 18900
    assert _saldo(con, "hacienda_iva")["importe"] == 0          # liquidado
    with pytest.raises(DatoInvalido, match="ya está apuntado"):
        op.preparar(con, "impuesto_303", {"trimestre": "2026-3T", "banco": b["bbva"]})
    with pytest.raises(DatoInvalido, match="No hay IVA"):
        op.preparar(con, "impuesto_303", {"trimestre": "2025-1T", "banco": b["bbva"]})
    # El pago del 3T cae dentro del 4T: no debe contar en el 303 del 4T.
    op.apuntar(con, "factura_emitida", {"fecha": "2026-11-10", "numero": "F26_060", "tercero": b["cliente"],
                                        "base": "100", "iva_pct": "21"})
    assert op.iva_trimestre(con, "2026-4T")["resultado"] == 2100
    assert op.preparar(con, "impuesto_303", {"trimestre": "2026-4T", "banco": b["bbva"]}).importe_cent == 2100


def test_111_no_cuenta_el_pago_del_trimestre_anterior(base):
    con, b = base
    gasto = {"total": "106", "iva_pct": "21", "ret_pct": "15", "tipo_gasto": "623", "grupo": "comunes",
             "banco": b["bbva"]}
    op.apuntar(con, "gasto_factura", {**gasto, "fecha": "2026-03-10"})
    op.apuntar(con, "impuesto_111", {"fecha": "2026-04-15", "trimestre": "2026-1T", "banco": b["bbva"]})
    op.apuntar(con, "gasto_factura", {**gasto, "fecha": "2026-05-10"})
    assert op.preparar(con, "impuesto_111", {"trimestre": "2026-2T", "banco": b["bbva"]}).importe_cent == 1500


def test_tasas_del_cliente_y_suplidos(base):
    con, b = base
    op.apuntar(con, "provision_tasas", {"fecha": "2026-05-01", "expediente": b["exp"], "importe": "300",
                                        "banco": b["bbva"]})
    assert _saldo(con, "suplidos")["frase"] == "tenemos del cliente"
    op.apuntar(con, "pago_tasa_cliente", {"fecha": "2026-05-03", "expediente": b["exp"], "importe": "300",
                                          "banco": b["bbva"], "concepto": "Visado COAL"})
    assert _saldo(con, "suplidos")["importe"] == 0


def test_socios_traspasos_y_deshacer(base):
    con, b = base
    op.apuntar(con, "socio_aporta", {"fecha": "2026-01-02", "socio": b["david"], "importe": "1000", "banco": b["bbva"]})
    id_t = op.apuntar(con, "traspaso", {"fecha": "2026-01-03", "origen": b["bbva"], "destino": b["arquia"],
                                        "importe": "400"})
    op.apuntar(con, "socio_retira", {"fecha": "2026-06-30", "socio": b["david"], "importe": "250", "banco": b["arquia"]})
    op.apuntar(con, "socio_retira", {"fecha": "2026-07-01", "socio": b["david"], "importe": "100", "banco": b["arquia"],
                                     "corriente": "1"})
    # El resumen enseña por separado su cuenta corriente y su retribución
    corriente, resultado = [x for x in op.saldos(con, 2026) if x["codigo"] == "socio_david"]
    assert (corriente["frase"], corriente["importe"]) == ("le debemos", 90000)
    assert (resultado["frase"], resultado["importe"]) == ("repartido a cuenta del beneficio", 25000)
    with pytest.raises(DatoInvalido):
        op.preparar(con, "traspaso", {"origen": b["bbva"], "destino": b["bbva"], "importe": "1"})
    # deshacer el traspaso: asiento inverso con la misma fecha
    op.deshacer(con, id_t, "era de otra cuenta")
    assert _saldo(con, "banco_bbva_ceren")["importe"] == 100000
    with pytest.raises(DatoInvalido):
        op.deshacer(con, id_t)
    movs = op.movimientos(con, bolsa="banco_bbva_ceren")
    assert movs[0]["saldo"] == 100000 and {m["que"] for m in movs} >= {"Aportación de un socio", "Traspaso entre bancos"}


def test_no_se_deshace_una_factura_con_cobros(base):
    con, b = base
    id_f = op.apuntar(con, "factura_emitida", {"fecha": "2026-11-14", "numero": "F26_071", "tercero": b["cliente"],
                                               "base": "100", "iva_pct": "21"})
    id_c = op.apuntar(con, "cobro", {"fecha": "2026-11-15", "factura": id_f, "banco": b["bbva"]})
    with pytest.raises(DatoInvalido, match="deshaz antes"):
        op.deshacer(con, id_f)
    op.deshacer(con, id_c)
    op.deshacer(con, id_f)
    assert all(s["importe"] == 0 for s in op.saldos(con, 2026))


def test_validaciones(base):
    con, b = base
    with pytest.raises(DatoInvalido):
        op.preparar(con, "gasto_sin_factura", {"total": "10", "tipo_gasto": "626", "banco": "pendiente",
                                               "concepto": "Comisión"})
    with pytest.raises(DatoInvalido):
        op.preparar(con, "gasto_factura", {"total": "10", "tipo_gasto": "999", "banco": b["bbva"]})
    with pytest.raises(DatoInvalido):
        op.preparar(con, "factura_emitida", {"numero": "X", "tercero": b["cliente"], "base": "100", "iva_pct": "150"})
    with pytest.raises(DatoInvalido):
        op.trimestre_fechas("2026-5T")
    assert op.trimestre_fechas("2026-1T") == ("2026-01-01", "2026-03-31")


def test_cobrado_por_cada_socio_en_el_anio(base):
    con, b = base
    op.apuntar(con, "socio_retira", {"fecha": "2025-12-31", "socio": b["david"], "importe": "100", "banco": b["bbva"]})
    op.apuntar(con, "socio_retira", {"fecha": "2026-01-31", "socio": b["david"], "importe": "1800", "banco": b["bbva"]})
    op.apuntar(con, "socio_retira", {"fecha": "2026-02-01", "socio": b["david"], "importe": "50", "banco": b["bbva"],
                                     "corriente": "1"})                       # préstamo: no es cobrar
    resultado = [x for x in op.saldos(con, 2026) if x["codigo"] == "socio_david"][1]
    assert resultado["cobrado"] == 180000 and resultado["importe"] == 190000
    assert [x for x in op.saldos(con, 2025) if x["codigo"] == "socio_david"][1]["importe"] == 10000
