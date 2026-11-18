"""P7, tarea 10: remesas de cobro por domiciliación (adeudos SEPA, pain.008.001.02)."""

import re
from datetime import date
from xml.etree import ElementTree as ET

import pytest

from cerengest import bancos
from cerengest import entidad
from cerengest import operaciones as op
from cerengest import remesas as rem
from cerengest import terceros as ter
from cerengest.terceros import DatoInvalido

NS = {"p": "urn:iso:std:iso:20022:tech:xsd:pain.008.001.02"}
IBAN_CEREN = "ES9121000418450200051332"
IBAN_CLIENTE = "ES7921000813610123456789"
HOY = date(2026, 11, 18)


@pytest.fixture
def base(con):
    op.nuevo_banco(con, "Arquia")
    bancos.fijar_iban(con, "banco_arquia", IBAN_CEREN)
    con.execute("INSERT OR REPLACE INTO metadatos (clave, valor) VALUES ('nif', 'E37000000'), ('nombre', 'CEREN Arquitectura C.B.')")
    comunidad = ter.crear_tercero(con, nombre="Comunidad de Propietarios Calle Ñandú 3", es_cliente=1)
    otro = ter.crear_tercero(con, nombre="Cliente sin mandato", es_cliente=1)
    f1 = op.apuntar(con, "factura_emitida", {"fecha": "2026-10-01", "numero": "F26_010", "tercero": comunidad,
                                             "base": "1000", "iva_pct": "21", "concepto": "ITE"})
    f2 = op.apuntar(con, "factura_emitida", {"fecha": "2026-10-02", "numero": "F26_011", "tercero": otro,
                                             "base": "100", "iva_pct": "21"})
    return con, {"comunidad": comunidad, "otro": otro, "f1": f1, "f2": f2}


def test_iban_y_acreedor():
    assert rem.validar_iban("es91 2100 0418 4502 0005 1332") == IBAN_CEREN
    with pytest.raises(DatoInvalido, match="no es correcto"):
        rem.validar_iban("ES9121000418450200051333")
    with pytest.raises(DatoInvalido, match="formato"):
        rem.validar_iban("ES91")
    assert rem.identificador_acreedor("09999999999", "DE", "ZZZ") == "DE98ZZZ09999999999"   # ejemplo del EPC
    assert re.fullmatch(r"ES\d\d000E37000000", rem.identificador_acreedor("E37000000"))


def test_domiciliacion_del_cliente(base):
    con, b = base
    rem.cambiar_domiciliacion(con, b["comunidad"], IBAN_CLIENTE, "CEREN-0001", "2026-09-15")
    t = con.execute("SELECT iban, mandato_ref, mandato_fecha FROM terceros WHERE id = ?", (b["comunidad"],)).fetchone()
    assert tuple(t) == (IBAN_CLIENTE, "CEREN-0001", "2026-09-15")
    with pytest.raises(DatoInvalido, match="mandato"):
        rem.cambiar_domiciliacion(con, b["otro"], IBAN_CLIENTE, "", "2026-09-15")
    with pytest.raises(DatoInvalido, match="firmó"):
        rem.cambiar_domiciliacion(con, b["otro"], IBAN_CLIENTE, "M-2", "")
    rem.cambiar_domiciliacion(con, b["comunidad"], "", "", "")
    assert con.execute("SELECT iban FROM terceros WHERE id = ?", (b["comunidad"],)).fetchone()[0] is None


def test_crear_remesa_y_archivo(base, tmp_path):
    con, b = base
    rem.cambiar_domiciliacion(con, b["comunidad"], IBAN_CLIENTE, "CEREN-0001", "2026-09-15")
    motivos = {c["factura"]["referencia"]: c["motivo"] for c in rem.cobrables(con)}
    assert motivos == {"F26_010": "", "F26_011": "el cliente no tiene IBAN"}
    with pytest.raises(DatoInvalido, match="no se puede domiciliar"):
        rem.crear_remesa(con, [b["f2"]], "2026-11-25", "banco_arquia", tmp_path, HOY)
    with pytest.raises(DatoInvalido, match="posterior a hoy"):
        rem.crear_remesa(con, [b["f1"]], "2026-11-18", "banco_arquia", tmp_path, HOY)
    id_r, archivo = rem.crear_remesa(con, [b["f1"]], "2026-11-25", "banco_arquia", tmp_path, HOY)
    raiz = ET.parse(archivo).getroot()
    assert raiz.tag == "{urn:iso:std:iso:20022:tech:xsd:pain.008.001.02}Document"
    assert raiz.findtext("p:CstmrDrctDbtInitn/p:GrpHdr/p:NbOfTxs", namespaces=NS) == "1"
    assert raiz.findtext("p:CstmrDrctDbtInitn/p:GrpHdr/p:CtrlSum", namespaces=NS) == "1210.00"
    pmt = raiz.find("p:CstmrDrctDbtInitn/p:PmtInf", NS)
    assert pmt.findtext("p:PmtTpInf/p:LclInstrm/p:Cd", namespaces=NS) == "CORE"
    assert pmt.findtext("p:PmtTpInf/p:SeqTp", namespaces=NS) == "OOFF"
    assert pmt.findtext("p:ReqdColltnDt", namespaces=NS) == "2026-11-25"
    assert pmt.findtext("p:CdtrAcct/p:Id/p:IBAN", namespaces=NS) == IBAN_CEREN
    tx = pmt.find("p:DrctDbtTxInf", NS)
    assert tx.find("p:InstdAmt", NS).attrib == {"Ccy": "EUR"} and tx.findtext("p:InstdAmt", namespaces=NS) == "1210.00"
    assert tx.findtext("p:DrctDbtTx/p:MndtRltdInf/p:MndtId", namespaces=NS) == "CEREN-0001"
    assert tx.findtext("p:Dbtr/p:Nm", namespaces=NS) == "Comunidad de Propietarios Calle Nandu 3"   # sin eñes ni tildes
    assert tx.findtext("p:DbtrAcct/p:Id/p:IBAN", namespaces=NS) == IBAN_CLIENTE
    assert tx.findtext("p:PmtId/p:EndToEndId", namespaces=NS) == "F26-010"          # «_» no es del juego SEPA
    # la factura sigue pendiente (se cobra con el extracto) pero ya no se ofrece para otra remesa
    assert [p for f, p in op.pendientes(con, "factura_emitida") if f["id"] == b["f1"]] == [121000]
    assert b["f1"] not in [c["factura"]["id"] for c in rem.cobrables(con)]
    with pytest.raises(DatoInvalido, match="ya está en otra remesa"):
        rem.crear_remesa(con, [b["f1"]], "2026-11-26", "banco_arquia", tmp_path, HOY)
    rem.anular_remesa(con, id_r)
    assert b["f1"] in [c["factura"]["id"] for c in rem.cobrables(con)]
    assert rem.lista(con)[0]["estado"] == "anulada"


def test_migracion_m47(tmp_path, monkeypatch):
    from cerengest import esquema

    monkeypatch.setattr(esquema, "VERSION_ACTUAL", 46)
    con, _ = entidad.crear_entidad(tmp_path, "m47", "M47", "comunidad_bienes")
    id_t = ter.crear_tercero(con, nombre="Antes de M47", es_cliente=1)
    monkeypatch.setattr(esquema, "VERSION_ACTUAL", len(esquema.MIGRACIONES))
    esquema.migrar(con)
    assert con.execute("SELECT iban FROM terceros WHERE id = ?", (id_t,)).fetchone()[0] is None
    assert con.execute("SELECT count(*) FROM remesas").fetchone()[0] == 0
    con.close()


def test_pantallas(base, entrar, tmp_path):
    from cerengest.web import crear_app

    con, b = base
    c = entrar(crear_app(con, carpeta_exportaciones=tmp_path / "exportaciones"))
    html = c.get(f"/terceros/{b['comunidad']}").get_data(as_text=True)
    assert "Cobro por domiciliación" in html
    token = re.search(r'name="_token" value="([^"]+)"', html).group(1)
    c.post(f"/terceros/{b['comunidad']}/domiciliacion", data={"_token": token, "iban": IBAN_CLIENTE,
                                                              "mandato_ref": "CEREN-0001", "mandato_fecha": "2026-09-15"})
    html = c.get("/contabilidad/remesas").get_data(as_text=True)
    assert "F26_010" in html and "el cliente no tiene IBAN" in html
    manana = date.fromordinal(date.today().toordinal() + 1).isoformat()
    c.post("/contabilidad/remesas", data={"_token": token, "factura": b["f1"], "fecha_cargo": manana,
                                          "banco": "banco_arquia"})
    assert [p.suffix for p in (tmp_path / "exportaciones").iterdir()] == [".xml"]
    assert "preparada" in c.get("/contabilidad/remesas").get_data(as_text=True)
