"""IVA desglosado por tipo, gasto con varios tipos de IVA, bienes de inversión, amortizaciones y socios."""

import json

import pytest

from cerengest import esquema
from cerengest import expedientes as exp
from cerengest import operaciones as op
from cerengest import terceros as ter
from cerengest.terceros import DatoInvalido


@pytest.fixture
def base(con):
    banco = op.nuevo_banco(con, "Arquia")
    cliente = ter.crear_tercero(con, nombre="Promociones Tormes S.L.", es_cliente=1)
    proveedor = ter.crear_tercero(con, nombre="Ferretería Salamanca", es_proveedor=1)
    id_e = exp.crear_expediente(con, "E26_010", "Vivienda", categoria="EDIFICACION", cliente_id=cliente)
    return con, {"banco": banco, "cliente": cliente, "proveedor": proveedor, "exp": id_e}


def _gasto(b, **extra):
    d = {"fecha": "2026-05-10", "tercero": b["proveedor"], "concepto": "Material", "total": "", "iva_pct": "21",
         "ret_pct": "0", "tipo_gasto": "600", "grupo": "comunes", "banco": b["banco"]}
    d.update(extra)
    return d


def test_socio_necesita_participacion_y_avisa_si_no_suman_100(con):
    with pytest.raises(DatoInvalido, match="participación"):
        op.nuevo_socio(con, "David")
    op.nuevo_socio(con, "David", "50")
    assert op.participaciones(con)["aviso"] == "Las participaciones suman 50 %, no el 100 %."
    op.nuevo_socio(con, "Miguel", "50,0")
    assert op.participaciones(con)["aviso"] is None
    assert {b["nombre"]: b["participacion"] for b in op.bolsas(con, "socio")} == {"David": "50", "Miguel": "50"}
    op.cambiar_bolsa(con, "socio_miguel", participacion="40")
    assert "90 %" in op.participaciones(con)["aviso"]


def test_gasto_con_varios_tipos_de_iva(base):
    con, b = base
    d = _gasto(b, lineas="100,00:21;50,00:10;20:0", total="196,00")
    plan = op.preparar(con, "gasto_factura", d)
    assert plan.importe_cent == 19600                     # 170 + 21 + 5
    assert [(l["pct"], l["base_cent"], l["cuota_cent"]) for l in plan.iva] == [
        ("21", 10000, 2100), ("10", 5000, 500), ("0", 2000, 0)]
    debe = {l.cuenta: l.debe_cent for l in plan.lineas if l.debe_cent}
    assert debe == {"600": 17000, "472": 2600}
    with pytest.raises(DatoInvalido, match="no coincide"):
        op.preparar(con, "gasto_factura", _gasto(b, lineas="100:21;50:10", total="200"))
    op.apuntar(con, "gasto_factura", d)
    r = op.iva_por_tipos(con, "2026-04-01", "2026-06-30")
    assert dict(r["soportado_por_tipo"])["10"]["cuota"] == 500
    assert r["soportado"]["corrientes"] == {"base": 17000, "cuota": 2600}
    assert not r["descuadre"]


def test_resumen_390_separa_tipos_e_inversion(base):
    con, b = base
    for numero, pct in (("F26_001", "21"), ("F26_002", "10")):
        op.apuntar(con, "factura_emitida", {"fecha": "2026-02-01", "numero": numero, "expediente": b["exp"],
                                            "base": "1.000", "iva_pct": pct, "ret_pct": "15"})
    op.apuntar(con, "gasto_factura", _gasto(b, total="1.210,00", tipo_gasto="217", concepto="Ordenador"))
    r = op.resumen_anual_iva(con, 2026)
    t = r["total"]
    assert dict(t["repercutido"]) == {"21": {"base": 100000, "cuota": 21000, "n": 1},
                                      "10": {"base": 100000, "cuota": 10000, "n": 1}}
    assert t["soportado"]["inversion"] == {"base": 100000, "cuota": 21000}
    assert t["resultado"] == 10000
    assert dict(r["trimestres"])["2026-1T"]["total_repercutido"] == 31000
    libro = op.libro_registro(con, "repercutido", "2026-01-01", "2026-12-31")
    assert [f["referencia"] for f in libro] == ["F26_001", "F26_002"]


def test_gasto_exento_no_deduce_iva(base):
    con, b = base
    op.apuntar(con, "gasto_factura", _gasto(b, total="121", grupo="exenta"))
    r = op.iva_por_tipos(con, "2026-01-01", "2026-12-31")
    assert r["soportado"]["no_deducible"] == {"base": 10000, "cuota": 2100}
    assert r["total_deducible"] == 0 and not r["descuadre"]


def test_bien_de_inversion_y_amortizacion(base):
    con, b = base
    # ordenador de 1.000 € el 1 de julio de 2026: 26 % anual, medio año
    id_op = op.apuntar(con, "gasto_factura", _gasto(b, fecha="2026-07-01", total="1.210", tipo_gasto="217",
                                                    concepto="Ordenador"))
    # una silla de 200 €: escaso valor, entera en 2026
    op.apuntar(con, "gasto_factura", _gasto(b, fecha="2026-03-01", total="242", tipo_gasto="216", concepto="Silla"))
    lista = {x["nombre"]: x for x in op.bienes(con)}
    assert lista["Ordenador"]["pct_anual"] == "26" and not lista["Ordenador"]["escaso_valor"]
    assert lista["Silla"]["escaso_valor"] == 1
    p = op.plan_amortizacion(con, 2026)
    cuotas = {f["bien"]["nombre"]: f["cuota"] for f in p["filas"]}
    assert cuotas["Silla"] == 20000
    assert cuotas["Ordenador"] == round(100000 * 0.26 * 184 / 365)
    assert {(l.cuenta, l.debe_cent, l.haber_cent) for l in p["lineas"]} == {
        ("681", p["total"], 0), ("2816", 0, 20000), ("2817", 0, cuotas["Ordenador"])}
    op.apuntar_amortizaciones(con, 2026)
    with pytest.raises(DatoInvalido, match="ya están apuntadas"):
        op.apuntar_amortizaciones(con, 2026)
    # no se puede deshacer la compra ni cambiar el coeficiente mientras haya amortizaciones
    with pytest.raises(DatoInvalido, match="amortizaciones"):
        op.deshacer(con, id_op)
    id_ord = lista["Ordenador"]["id"]
    with pytest.raises(DatoInvalido, match="deshazlas"):
        op.cambiar_bien(con, id_ord, pct_anual="20")
    op.cambiar_bien(con, id_ord, nombre="Ordenador de David")
    # siguientes años: año entero hasta agotarlo
    total = cuotas["Ordenador"]
    for anio in range(2027, 2032):
        p = op.plan_amortizacion(con, anio)
        if p["total"]:
            op.apuntar_amortizaciones(con, anio)
            total += p["total"]
    assert total == 100000
    assert op.bienes(con)[-1]["queda"] == 0 or all(x["queda"] == 0 for x in op.bienes(con))


def test_cambiar_bien_respeta_el_maximo(base):
    con, b = base
    op.apuntar(con, "gasto_factura", _gasto(b, total="2.420", tipo_gasto="216", concepto="Mesa"))
    id_b = op.bienes(con)[0]["id"]
    with pytest.raises(DatoInvalido, match="10 %"):
        op.cambiar_bien(con, id_b, pct_anual="15")
    with pytest.raises(DatoInvalido, match="300"):
        op.cambiar_bien(con, id_b, escaso_valor=True)
    op.cambiar_bien(con, id_b, pct_anual="5")
    assert op.bienes(con)[0]["pct_anual"] == "5"
    op.baja_bien(con, id_b, "2027-06-30")
    assert op.plan_amortizacion(con, 2028)["total"] == 0


def test_rellena_lineas_de_operaciones_antiguas(base):
    con, b = base
    op.apuntar(con, "factura_emitida", {"fecha": "2026-02-01", "numero": "F26_009", "expediente": b["exp"],
                                        "base": "500", "iva_pct": "21", "ret_pct": "0"})
    op.apuntar(con, "gasto_factura", _gasto(b, total="605", tipo_gasto="217", concepto="Portátil"))
    con.execute("DELETE FROM iva_lineas")
    con.execute("DELETE FROM bienes")
    assert op.rellenar_iva_lineas(con) == 2
    r = op.iva_por_tipos(con, "2026-01-01", "2026-12-31")
    assert r["total_repercutido"] == 10500 and r["soportado"]["inversion"]["cuota"] == 10500
    assert [x["nombre"] for x in op.bienes(con)] == ["Portátil"]
    assert esquema.VERSION_ACTUAL >= 10
    assert json.loads  # noqa: B018


def test_gasto_asumido_por_un_socio(base):
    con, b = base
    op.nuevo_socio(con, "David", "50")
    d = _gasto(b, total="121,00", banco="socio_david", asume_socio="1")
    plan = op.preparar(con, "gasto_factura", d)
    cuentas = {l.cuenta: (l.debe_cent, l.haber_cent) for l in plan.lineas}
    assert cuentas == {"600": (10000, 0), "472": (2100, 0), "1181": (0, 12100)}   # CEREN no le debe nada
    op.apuntar(con, "gasto_factura", d)
    assert con.execute("SELECT COALESCE(SUM(debe_cent - haber_cent), 0) FROM apuntes WHERE cuenta = '5511'").fetchone()[0] == 0
    with pytest.raises(DatoInvalido, match="socio"):
        op.preparar(con, "gasto_factura", _gasto(b, total="121,00", asume_socio="1"))
