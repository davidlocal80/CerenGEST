"""P11, tarea 3: pagos a proveedores por archivo de transferencias (pain.001) y remesas en el extracto."""

import re
from datetime import date
from xml.etree import ElementTree as ET

import pytest

from cerengest import bancos
from cerengest import operaciones as op
from cerengest import remesas as rem
from cerengest import terceros as ter
from cerengest.terceros import DatoInvalido

NS = {"p": "urn:iso:std:iso:20022:tech:xsd:pain.001.001.03"}
IBAN_CEREN = "ES9121000418450200051332"
IBAN_PROV = "ES7921000813610123456789"
HOY = date(2026, 11, 18)


@pytest.fixture
def base(con):
    op.nuevo_banco(con, "Arquia")
    bancos.fijar_iban(con, "banco_arquia", IBAN_CEREN)
    con.execute("INSERT OR REPLACE INTO metadatos (clave, valor) VALUES ('nif', 'E37000000'),"
                " ('nombre', 'CEREN Arquitectura C.B.')")
    aparejador = ter.crear_tercero(con, nombre="Aparejadora Ñúñez", es_proveedor=1, dias_pago="15")
    sin_iban = ter.crear_tercero(con, nombre="Papelería", es_proveedor=1)
    rem.cambiar_iban(con, aparejador, IBAN_PROV)
    g1 = op.apuntar(con, "gasto_factura", {"fecha": "2026-11-01", "tercero": aparejador, "numero": "A-12",
                                           "total": "1060", "iva_pct": "21", "ret_pct": "15", "tipo_gasto": "623",
                                           "banco": "pendiente", "concepto": "Mediciones"})
    g2 = op.apuntar(con, "gasto_factura", {"fecha": "2026-11-05", "tercero": aparejador, "numero": "A-13",
                                           "total": "212", "iva_pct": "21", "ret_pct": "15", "tipo_gasto": "623",
                                           "banco": "pendiente"})
    g3 = op.apuntar(con, "gasto_factura", {"fecha": "2026-11-05", "tercero": sin_iban, "total": "30",
                                           "iva_pct": "21", "tipo_gasto": "600", "banco": "pendiente"})
    return con, {"g1": g1, "g2": g2, "g3": g3, "prov": aparejador}


def _movimiento(con, importe, fecha="2026-11-20"):
    con.execute("INSERT INTO movimientos_banco (id, banco, clave, fecha, importe_cent, concepto, creado, modificado)"
                " VALUES ('m1', 'banco_arquia', 'k', ?, ?, 'REMESA TRANSFERENCIAS', 'x', 'x')", (fecha, importe))
    return "m1"


def test_pagables_con_vencimiento_y_motivo(base):
    con, b = base
    p = {x["gasto"]["id"]: x for x in rem.pagables(con)}
    assert p[b["g1"]]["vencimiento"] == "2026-11-16" and p[b["g1"]]["motivo"] == ""
    assert p[b["g3"]]["motivo"] == "el proveedor no tiene IBAN"
    with pytest.raises(DatoInvalido, match="IBAN no es correcto"):
        rem.cambiar_iban(con, b["prov"], "ES7921000813610123456780")


def test_archivo_de_transferencias_valido(base, tmp_path):
    con, b = base
    with pytest.raises(DatoInvalido, match="no se puede pagar"):
        rem.crear_remesa_pagos(con, [b["g3"]], "2026-11-20", "banco_arquia", tmp_path, HOY)
    id_r, archivo = rem.crear_remesa_pagos(con, [b["g1"], b["g2"]], "2026-11-20", "banco_arquia", tmp_path, HOY)
    xml = archivo.read_bytes()
    rem.validar_xsd(xml, "pain.001.001.03")                        # contra el esquema oficial de ISO 20022
    raiz = ET.fromstring(xml)
    assert raiz.findtext("p:CstmrCdtTrfInitn/p:GrpHdr/p:CtrlSum", namespaces=NS) == "1272.00"
    pmt = raiz.find("p:CstmrCdtTrfInitn/p:PmtInf", NS)
    assert pmt.findtext("p:ReqdExctnDt", namespaces=NS) == "2026-11-20"
    assert pmt.findtext("p:DbtrAcct/p:Id/p:IBAN", namespaces=NS) == IBAN_CEREN
    txs = pmt.findall("p:CdtTrfTxInf", NS)
    assert [t.findtext("p:Amt/p:InstdAmt", namespaces=NS) for t in txs] == ["1060.00", "212.00"]
    assert txs[0].findtext("p:Cdtr/p:Nm", namespaces=NS) == "Aparejadora Nunez"
    assert txs[0].findtext("p:CdtrAcct/p:Id/p:IBAN", namespaces=NS) == IBAN_PROV
    # los gastos siguen pendientes (se pagan con el extracto) pero ya no se ofrecen
    assert [x["gasto"]["id"] for x in rem.pagables(con)] == [b["g3"]]
    assert len(rem.lineas_para_imprimir(con, id_r)) == 2
    with pytest.raises(DatoInvalido, match="anterior a hoy"):
        rem.crear_remesa_pagos(con, [b["g3"]], "2026-11-01", "banco_arquia", tmp_path, HOY)


def test_el_cargo_de_la_remesa_apunta_los_pagos(base, tmp_path):
    con, b = base
    id_r, _ = rem.crear_remesa_pagos(con, [b["g1"], b["g2"]], "2026-11-20", "banco_arquia", tmp_path, HOY)
    id_m = _movimiento(con, -127200)
    props = bancos.propuestas(con, id_m)
    assert props[0]["accion"] == "remesa" and "2 pagos" in props[0]["texto"]
    ids = bancos.aplicar(con, id_m, 0)
    assert len(ids) == 2
    assert [g for g, _ in op.pendientes(con, "gasto_factura")] and \
        {g["id"] for g, _ in op.pendientes(con, "gasto_factura")} == {b["g3"]}
    (r,) = rem.lista(con, "pago")
    assert r["hechas"] == 2
    with pytest.raises(DatoInvalido, match="apuntados"):
        rem.anular_remesa(con, id_r)
    assert bancos.obtener(con, id_m)["estado"] == "apuntado"


def test_el_abono_de_una_remesa_de_cobros_apunta_los_cobros(base, tmp_path):
    con, b = base
    cliente = ter.crear_tercero(con, nombre="Comunidad", es_cliente=1)
    rem.cambiar_domiciliacion(con, cliente, IBAN_PROV, "M-1", "2026-01-01")
    f = op.apuntar(con, "factura_emitida", {"fecha": "2026-11-01", "numero": "F26_001", "tercero": cliente,
                                            "base": "100", "iva_pct": "21"})
    rem.crear_remesa(con, [f], "2026-11-25", "banco_arquia", tmp_path, HOY)
    id_m = _movimiento(con, 12100, "2026-11-25")
    props = bancos.propuestas(con, id_m)
    assert props[0]["accion"] == "remesa"
    bancos.aplicar(con, id_m, 0)
    assert op.pendientes(con, "factura_emitida") == []
    assert rem.lista(con, "cobro")[0]["hechas"] == 1


def test_esquemas_oficiales(base, tmp_path):
    with pytest.raises(RuntimeError, match="no cumple"):
        rem.validar_xsd(b'<Document xmlns="urn:iso:std:iso:20022:tech:xsd:pain.001.001.03"><Mal/></Document>',
                        "pain.001.001.03")


def test_pantallas(base, entrar, tmp_path):
    from cerengest.web import crear_app

    con, b = base
    c = entrar(crear_app(con, carpeta_exportaciones=tmp_path / "exportaciones"))
    html = c.get("/contabilidad/pagos").get_data(as_text=True)
    assert "Mediciones" in html and "el proveedor no tiene IBAN" in html
    token = re.search(r'name="_token" value="([^"]+)"', html).group(1)
    c.post("/contabilidad/pagos", data={"_token": token, "gasto": [b["g1"]], "fecha_pago": date.today().isoformat(),
                                        "banco": "banco_arquia"})
    (r,) = rem.lista(con, "pago")
    assert "1.060,00" in c.get(f"/contabilidad/pagos/{r['id']}/lista").get_data(as_text=True)
    html = c.get(f"/terceros/{b['prov']}").get_data(as_text=True)
    assert "IBAN para pagarle" in html and IBAN_PROV in html
