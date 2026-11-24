"""P14: Facturae para administraciones, como cambio de formato de una factura ya emitida en la AEAT."""

import re

import pytest

from cerengest import facturae as fe
from cerengest import terceros as ter
from cerengest.terceros import DatoInvalido

# Códigos DIR3 inventados (9 letras y cifras).
DIR3 = {"dir3_contable": "L01999901", "dir3_gestor": "L01999902", "dir3_tramitadora": "L01999903"}


def _token(html: str) -> str:
    return re.search(r'name="_token" value="([^"]+)"', html).group(1)


# --- Ficha del cliente: administración pública y códigos DIR3 -----------------------------------------------------

def test_administracion_guarda_los_codigos_dir3_y_sin_la_marca_los_quita(con):
    id_t = ter.crear_tercero(con, nombre="Ayuntamiento de Villaprueba", nif="P4799000G", es_cliente=1)
    fe.cambiar_administracion(con, id_t, True, {**DIR3, "dir3_gestor": " l01 999902 ", "dir3_proponente": ""})
    t = con.execute("SELECT * FROM terceros WHERE id = ?", (id_t,)).fetchone()
    assert (t["es_administracion"], t["dir3_contable"], t["dir3_gestor"], t["dir3_tramitadora"],
            t["dir3_proponente"]) == (1, "L01999901", "L01999902", "L01999903", None)
    fe.cambiar_administracion(con, id_t, True, {**DIR3, "dir3_proponente": "GE0009999"})
    assert con.execute("SELECT dir3_proponente FROM terceros WHERE id = ?", (id_t,)).fetchone()[0] == "GE0009999"
    fe.cambiar_administracion(con, id_t, False, DIR3)
    t = con.execute("SELECT * FROM terceros WHERE id = ?", (id_t,)).fetchone()
    assert (t["es_administracion"], t["dir3_contable"], t["dir3_gestor"], t["dir3_tramitadora"]) == (0, None, None, None)


def test_administracion_exige_los_tres_codigos_y_su_formato(con):
    id_t = ter.crear_tercero(con, nombre="Ayuntamiento de Villaprueba", es_cliente=1)
    with pytest.raises(DatoInvalido, match="unidad tramitadora") as error:
        fe.cambiar_administracion(con, id_t, True, {**DIR3, "dir3_tramitadora": ""})
    assert error.value.campo == "dir3_tramitadora"
    for malo in ("L0199990", "L019999011", "101999901", "L01-99901"):
        with pytest.raises(DatoInvalido, match="9 letras y cifras") as error:
            fe.cambiar_administracion(con, id_t, True, {**DIR3, "dir3_contable": malo})
        assert error.value.campo == "dir3_contable"
    assert con.execute("SELECT es_administracion FROM terceros WHERE id = ?", (id_t,)).fetchone()[0] == 0
    with pytest.raises(DatoInvalido, match="No existe"):
        fe.cambiar_administracion(con, "no-existe", True, DIR3)


def test_migracion_m65_y_compartimento(tmp_path, monkeypatch):
    from cerengest import entidad, esquema
    from cerengest import sincronizacion as sync
    from cerengest import sync_mapa as mapa

    monkeypatch.setattr(esquema, "VERSION_ACTUAL", 64)
    con, _ = entidad.crear_entidad(tmp_path, "m65", "M65", "comunidad_bienes")
    id_t = ter.crear_tercero(con, codigo="C_001", nombre="Ayuntamiento de Villaprueba", es_cliente=1)
    assert not con.execute("SELECT 1 FROM sqlite_master WHERE name = 'facturae'").fetchone()
    monkeypatch.setattr(esquema, "VERSION_ACTUAL", len(esquema.MIGRACIONES))
    assert esquema.migrar(con) >= 65
    t = con.execute("SELECT nombre, es_administracion, dir3_contable FROM terceros WHERE id = ?", (id_t,)).fetchone()
    assert tuple(t) == ("Ayuntamiento de Villaprueba", 0, None)                     # lo que había sigue, sin marca
    assert con.execute("SELECT count(*) FROM facturae").fetchone()[0] == 0
    assert "facturae" in sync.tablas_sincronizadas(con)
    assert mapa.sitio("facturae").modulo == "contabilidad"
    con.close()


def test_pantalla_del_cliente_guarda_los_codigos(con, entrar):
    from cerengest.web import crear_app

    id_t = ter.crear_tercero(con, nombre="Ayuntamiento de Villaprueba", es_cliente=1)
    c = entrar(crear_app(con))
    html = c.get(f"/terceros/{id_t}").get_data(as_text=True)
    assert "Administración pública (factura electrónica)" in html and "Oficina contable" in html
    assert "Órgano proponente (opcional)" in html
    r = c.post(f"/terceros/{id_t}/administracion", data={"_token": _token(html), "es_administracion": "on", **DIR3})
    assert r.status_code == 302
    html = c.get(f"/terceros/{id_t}").get_data(as_text=True)
    assert "Datos de administración pública guardados." in html and "oficina contable L01999901" in html
    # Un código mal escrito no se guarda y se dice cuál es.
    c.post(f"/terceros/{id_t}/administracion", data={"_token": _token(html), "es_administracion": "on", **DIR3,
                                                    "dir3_gestor": "MAL"})
    html = c.get(f"/terceros/{id_t}").get_data(as_text=True)
    assert "Órgano gestor: un código DIR3" in html
    assert con.execute("SELECT dir3_gestor FROM terceros WHERE id = ?", (id_t,)).fetchone()[0] == "L01999902"


# --- El archivo Facturae desde una factura emitida ya apuntada -------------------------------------------------------

NS_FE = {"fe": fe.NS}
IBAN_ESTUDIO = "ES9121000418450200051332"


def _estudio(con, **cambios):
    from cerengest import documentos as docs

    docs.guardar_datos_estudio(con, **{"nombre": "Estudio de Prueba C.B.", "nif": "E47990007",
                                       "direccion": "Calle del Ensayo 1", "cp": "47001", "municipio": "Valladolid",
                                       "provincia": "Valladolid", "iban": IBAN_ESTUDIO, **cambios})


def _ayuntamiento(con, **cambios):
    id_t = ter.crear_tercero(con, **{"nombre": "Ayuntamiento de Villaprueba", "nif": "P4799000G", "es_cliente": 1,
                                     "direccion": "Plaza Mayor 1", "cp": "47999", "municipio": "Villaprueba",
                                     "provincia": "Valladolid", **cambios})
    fe.cambiar_administracion(con, id_t, True, DIR3)
    return id_t


def _factura(con, id_t, numero="F26_007", **datos):
    from cerengest import operaciones as op

    return op.apuntar(con, "factura_emitida", {"fecha": "2026-11-20", "numero": numero, "tercero": id_t,
                                               "concepto": "Proyecto de punto limpio (50 %)", "base": "2600",
                                               "iva_pct": "21", "ret_pct": "15", **datos})


@pytest.fixture
def base(con):
    _estudio(con)
    id_t = _ayuntamiento(con)
    return con, id_t, _factura(con, id_t)


def _leer(xml: bytes):
    from lxml import etree

    raiz = etree.fromstring(xml)
    return lambda ruta: [e.text for e in raiz.xpath(ruta, namespaces=NS_FE)]


def test_el_facturae_valida_y_sus_totales_coinciden_al_centimo_con_lo_apuntado(base):
    con, id_t, id_f = base
    antes = con.total_changes
    xml = fe.construir(con, id_f, "F26_", "00000007")
    assert con.total_changes == antes                                   # construir no escribe nada
    fe.validar(xml)                                                      # contra el esquema oficial 3.2.2
    assert xml == fe.construir(con, id_f, "F26_", "00000007")            # siempre el mismo archivo
    ver = _leer(xml)
    apuntado = con.execute("SELECT importe_cent, fecha FROM operaciones WHERE id = ?", (id_f,)).fetchone()
    assert apuntado["importe_cent"] == 275600                            # 2.600 + 546 de IVA − 390 de retención
    assert ver("/fe:Facturae/FileHeader/SchemaVersion") == ["3.2.2"]
    # mismo número, serie y fecha
    assert ver("//InvoiceHeader/InvoiceNumber") == ["00000007"] and ver("//InvoiceHeader/InvoiceSeriesCode") == ["F26_"]
    assert ver("//InvoiceHeader/InvoiceDocumentType") == ["FC"] and ver("//InvoiceHeader/InvoiceClass") == ["OO"]
    assert ver("//InvoiceIssueData/IssueDate") == [apuntado["fecha"]] == ["2026-11-20"]
    # mismo emisor y destinatario
    assert ver("//SellerParty/TaxIdentification/TaxIdentificationNumber") == ["E47990007"]
    assert ver("//SellerParty/TaxIdentification/PersonTypeCode") == ["J"]
    assert ver("//SellerParty/LegalEntity/CorporateName") == ["Estudio de Prueba C.B."]
    assert ver("//BuyerParty/TaxIdentification/TaxIdentificationNumber") == ["P4799000G"]
    assert ver("//BuyerParty/LegalEntity/CorporateName") == ["Ayuntamiento de Villaprueba"]
    assert ver("//BuyerParty/LegalEntity/AddressInSpain/PostCode") == ["47999"]
    # oficina contable (01), órgano gestor (02) y unidad tramitadora (03), con sus códigos DIR3
    assert list(zip(ver("//AdministrativeCentre/RoleTypeCode"), ver("//AdministrativeCentre/CentreCode"))) == [
        ("01", "L01999901"), ("02", "L01999902"), ("03", "L01999903")]
    # mismas bases, tipos, cuotas, retención y total
    assert ver("//Invoice/TaxesOutputs/Tax/TaxTypeCode") == ["01"] and ver("//Invoice/TaxesOutputs/Tax/TaxRate") == ["21.00"]
    assert ver("//Invoice/TaxesOutputs/Tax/TaxableBase/TotalAmount") == ["2600.00"]
    assert ver("//Invoice/TaxesOutputs/Tax/TaxAmount/TotalAmount") == ["546.00"]
    assert ver("//Invoice/TaxesWithheld/Tax/TaxTypeCode") == ["04"] and ver("//Invoice/TaxesWithheld/Tax/TaxRate") == ["15.00"]
    assert ver("//Invoice/TaxesWithheld/Tax/TaxAmount/TotalAmount") == ["390.00"]
    assert ver("//InvoiceTotals/TotalGrossAmount") == ver("//InvoiceTotals/TotalGrossAmountBeforeTaxes") == ["2600.00"]
    assert ver("//InvoiceTotals/TotalTaxOutputs") == ["546.00"] and ver("//InvoiceTotals/TotalTaxesWithheld") == ["390.00"]
    total = [format(apuntado["importe_cent"] / 100, ".2f")]
    assert total == ["2756.00"]
    for ruta in ("//InvoiceTotals/InvoiceTotal", "//InvoiceTotals/TotalOutstandingAmount",
                 "//InvoiceTotals/TotalExecutableAmount", "//Batch/TotalInvoicesAmount/TotalAmount",
                 "//Installment/InstallmentAmount"):
        assert ver(ruta) == total, ruta
    # una línea con el concepto apuntado; pago por transferencia a la cuenta del estudio, al vencimiento apuntado
    assert ver("//InvoiceLine/ItemDescription") == ["Proyecto de punto limpio (50 %)"]
    assert ver("//InvoiceLine/GrossAmount") == ["2600.00"]
    assert ver("//Installment/PaymentMeans") == ["04"] and ver("//Installment/AccountToBeCredited/IBAN") == [IBAN_ESTUDIO]
    assert ver("//Installment/InstallmentDueDate") == ["2026-12-20"]
    # dice que el original es el PDF de la AEAT; sin firma, sin huella y sin QR: CerenGEST no firma ni registra
    assert "cuyo PDF es el original" in ver("//AdditionalData/InvoiceAdditionalInformation")[0]
    assert b"Signature" not in xml and b"Huella" not in xml and b"ValidarQR" not in xml


def test_sin_retencion_y_con_organo_proponente(con):
    _estudio(con)
    id_t = _ayuntamiento(con)
    fe.cambiar_administracion(con, id_t, True, {**DIR3, "dir3_proponente": "GE0009999"})
    id_f = _factura(con, id_t, "F26_012", base="1234,56", ret_pct="0")
    ver = _leer(fe.construir(con, id_f, "F26", "12"))                    # la AEAT, sin guion y sin ceros
    assert ver("//InvoiceHeader/InvoiceSeriesCode") == ["F26"] and ver("//InvoiceHeader/InvoiceNumber") == ["12"]
    assert ver("//Invoice/TaxesWithheld") == [] and ver("//InvoiceLine/TaxesWithheld") == []
    assert ver("//InvoiceTotals/TotalTaxesWithheld") == ["0.00"]
    assert ver("//Invoice/TaxesOutputs/Tax/TaxAmount/TotalAmount") == ["259.26"]      # 1.234,56 × 21 %
    assert ver("//InvoiceTotals/InvoiceTotal") == ["1493.82"]
    assert ver("//AdministrativeCentre/RoleTypeCode") == ["01", "02", "03", "04"]
    assert ver("//AdministrativeCentre/CentreCode")[-1] == "GE0009999"


def test_las_lineas_son_las_de_la_proforma_y_suman_lo_apuntado(tmp_path, copia_demo):
    from cerengest import proformas as pf

    con, _ = copia_demo(tmp_path / "datos")
    _estudio(con)
    e = con.execute("SELECT id, cliente_id FROM expedientes WHERE codigo = 'E26_002'").fetchone()
    ter.modificar_tercero(con, e["cliente_id"], nif="P4799000G", direccion="Plaza Mayor 1", cp="47999",
                          municipio="Villaprueba", provincia="Valladolid")
    fe.cambiar_administracion(con, e["cliente_id"], True, DIR3)
    id_p = pf.crear(con, e["id"], concepto="Honorarios", base_cent=0, iva_pct=21, ret_pct=15, fecha="2026-11-10",
                    lineas=[("Proyecto básico", 33333), ("Proyecto de ejecución", 33334), ("Estudio de seguridad", 33334)])
    id_f = _factura(con, None, "F26_090", expediente=e["id"], proforma=id_p, base="1000,01", concepto="Honorarios")
    f = fe.revisar(con, id_f)
    assert f["problemas"] == [] and [l["base_cent"] for l in f["lineas"]] == [33333, 33334, 33334]
    ver = _leer(fe.construir(con, id_f, "F26_", "090"))
    assert ver("//InvoiceLine/ItemDescription") == ["Proyecto básico", "Proyecto de ejecución", "Estudio de seguridad"]
    en_centimos = lambda ruta: [round(float(x) * 100) for x in ver(ruta)]                     # noqa: E731
    assert en_centimos("//InvoiceLine/GrossAmount") == [33333, 33334, 33334]
    # la suma de las líneas es, al céntimo, lo de la factura: base, IVA y retención
    assert sum(en_centimos("//InvoiceLine/TaxesOutputs/Tax/TaxAmount/TotalAmount")) == f["iva_cent"] == 21000
    assert sum(en_centimos("//InvoiceLine/TaxesWithheld/Tax/TaxAmount/TotalAmount")) == f["ret_cent"] == 15000
    assert en_centimos("//InvoiceTotals/InvoiceTotal") == [f["total_cent"]] == [106001]
    # si las líneas de la proforma no suman la base de la factura, una sola línea con el concepto
    con.execute("UPDATE proformas SET lineas = ? WHERE id = ?",
                ('[{"descripcion": "Otra cosa", "base_cent": 5}]', id_p))
    assert fe.revisar(con, id_f)["lineas"] == [{"descripcion": "Honorarios", "base_cent": 100001}]
    con.close()


def test_solo_desde_una_factura_emitida_apuntada(tmp_path, copia_demo):
    from cerengest import operaciones as op
    from cerengest import proformas as pf

    con, _ = copia_demo(tmp_path / "datos")
    _estudio(con)
    id_e = con.execute("SELECT id FROM expedientes WHERE codigo = 'E26_002'").fetchone()[0]
    id_p = pf.crear(con, id_e, concepto="Honorarios", base_cent=100000, fecha="2026-11-10")
    with pytest.raises(DatoInvalido, match="Solo se pasa a Facturae una factura emitida"):
        fe.revisar(con, id_p)                                            # una proforma no es una factura
    id_t = _ayuntamiento(con)
    banco = con.execute("SELECT codigo FROM bolsas WHERE clase = 'banco' ORDER BY codigo LIMIT 1").fetchone()[0]
    id_c = op.apuntar(con, "cobro", {"fecha": "2026-11-21", "factura": _factura(con, id_t), "banco": banco})
    with pytest.raises(DatoInvalido, match="Solo se pasa a Facturae una factura emitida"):
        fe.construir(con, id_c, "F26_", "007")                           # ni un cobro ni ninguna otra operación
    id_f = _factura(con, id_t, "F26_008")
    op.deshacer(con, id_f)
    with pytest.raises(DatoInvalido, match="Solo se pasa a Facturae una factura emitida"):
        fe.construir(con, id_f, "F26_", "008")                           # ni una factura deshecha
    with pytest.raises(DatoInvalido, match="Solo se pasa a Facturae una factura emitida"):
        fe.construir(con, "no-existe", "F26_", "008")
    con.close()


def test_el_numero_tiene_que_ser_el_de_la_factura_apuntada(base):
    con, _, id_f = base
    assert fe.partir_referencia("F26_007") == ("F26_", "007") and fe.partir_referencia("2025-01") == ("2025-", "01")
    assert fe.casar_numero("F26_007", "F26_00000007") == ("F26_", "00000007")       # con los ceros de la AEAT
    assert fe.casar_numero("F26_007", "F2600000007") == ("F26", "00000007")         # serie sin guion bajo
    assert fe.casar_numero("F26_007", "f26-7") == ("f26-", "7")
    for otra in ("F26_00000008", "F27_00000007", "R26_00000007", "F26_007A", "00000007", ""):
        with pytest.raises(DatoInvalido, match="no es la misma"):
            fe.casar_numero("F26_007", otra)
    with pytest.raises(DatoInvalido, match="no es la misma"):
        fe.construir(con, id_f, "F26_", "00000008")
    with pytest.raises(DatoInvalido, match="no es la misma"):
        fe.construir(con, id_f, "F27_", "00000007")


@pytest.mark.parametrize("preparar, motivo", [
    (lambda con, t: fe.cambiar_administracion(con, t, False, {}), "no está marcado como administración"),
    (lambda con, t: ter.modificar_tercero(con, t, cp=""), "Al cliente le falta: código postal"),
    (lambda con, t: ter.modificar_tercero(con, t, cp="4799"), "código postal del cliente no tiene 5 cifras"),
    (lambda con, t: _estudio(con, iban=""), "les falta: IBAN para cobrar"),
    (lambda con, t: _estudio(con, direccion="", provincia=""), "les falta: dirección, provincia"),
    (lambda con, t: con.execute("UPDATE metadatos SET valor = 'persona_fisica' WHERE clave = 'tipo'"),
     "es una persona física"),
])
def test_no_se_genera_si_falta_algo_del_cliente_o_del_estudio(base, preparar, motivo):
    con, id_t, id_f = base
    preparar(con, id_t)
    assert any(motivo in p for p in fe.revisar(con, id_f)["problemas"])
    with pytest.raises(DatoInvalido, match=motivo):
        fe.construir(con, id_f, "F26_", "007")


def test_casos_que_de_momento_no_se_pasan_a_facturae(con):
    from cerengest import operaciones as op

    _estudio(con)
    id_t = _ayuntamiento(con)

    def motivos(id_f):
        return " ".join(fe.revisar(con, id_f)["problemas"])

    assert "Lleva suplidos" in motivos(_factura(con, id_t, "F26_001", suplidos="29,10"))
    assert "sin IVA" in motivos(_factura(con, id_t, "F26_002", iva_pct="0"))
    rectificada = _factura(con, id_t, "F26_003")
    assert motivos(rectificada) == ""
    op.apuntar(con, "rectificativa_emitida", {"fecha": "2026-11-22", "factura": rectificada, "numero": "R26_001",
                                              "base": "200"})
    assert "Tiene una factura rectificativa" in motivos(rectificada)
    # una rectificativa no es una «Factura emitida»: tampoco se pasa
    id_r = con.execute("SELECT id FROM operaciones WHERE tipo = 'rectificativa_emitida'").fetchone()[0]
    with pytest.raises(DatoInvalido, match="Solo se pasa a Facturae una factura emitida"):
        fe.revisar(con, id_r)
    # importes que no cuadran con lo apuntado (un apunte tocado a mano): no se genera
    descuadrada = _factura(con, id_t, "F26_004")
    con.execute("UPDATE operaciones SET importe_cent = importe_cent + 1 WHERE id = ?", (descuadrada,))
    assert "no cuadran" in motivos(descuadrada)
    with pytest.raises(DatoInvalido, match="no cuadran"):
        fe.construir(con, descuadrada, "F26_", "004")


def test_no_se_pasa_una_factura_con_anticipo_de_su_proforma(tmp_path, copia_demo):
    from cerengest import operaciones as op
    from cerengest import proformas as pf

    con, _ = copia_demo(tmp_path / "datos")
    _estudio(con)
    e = con.execute("SELECT id FROM expedientes WHERE codigo = 'E26_002'").fetchone()
    id_p = pf.crear(con, e["id"], concepto="Honorarios", base_cent=100000, fecha="2026-11-10")
    banco = con.execute("SELECT codigo FROM bolsas WHERE clase = 'banco' ORDER BY codigo LIMIT 1").fetchone()[0]
    op.apuntar(con, "cobro_proforma", {"fecha": "2026-11-12", "proforma": id_p, "importe": "500", "banco": banco})
    id_f = _factura(con, None, "F26_091", expediente=e["id"], proforma=id_p, base="1000", ret_pct="0")
    assert any("anticipo de la proforma" in p for p in fe.revisar(con, id_f)["problemas"])
    con.close()


# --- Generar: el PDF de la AEAT manda y se guarda al lado ------------------------------------------------------------

def _pdf_aeat(nif="E47990007", numserie="F26_00000007", fecha="20-11-2026", importe="3146.00") -> bytes:
    """Un PDF con un QR como el de VERI*FACTU (NIF del emisor, serie y número, fecha e importe total)."""
    import io

    import zxingcpp
    from PIL import Image

    url = (f"https://www2.agenciatributaria.gob.es/wlpl/TIKE-CONT/ValidarQR?nif={nif}&numserie={numserie}"
           f"&fecha={fecha}&importe={importe}")
    qr = zxingcpp.create_barcode(url, zxingcpp.BarcodeFormat.QRCode).to_image(scale=6, add_quiet_zones=True)
    salida = io.BytesIO()
    Image.fromarray(qr).convert("RGB").save(salida, format="PDF")
    return salida.getvalue()


def test_generar_deja_el_facturae_y_el_pdf_de_la_aeat_juntos(base, tmp_path):
    con, id_t, id_f = base
    pdf = _pdf_aeat()                                                    # 2.600 + 546 de IVA: el total de VERI*FACTU
    r = fe.generar(con, id_f, pdf, None, tmp_path / "exportaciones")
    assert r["carpeta"] == tmp_path / "exportaciones" / "Facturae"       # la factura no tiene expediente
    assert (r["archivo"], r["pdf"]) == ("Facturae_F26_00000007.xml", "Factura_F26_00000007_AEAT.pdf")
    assert (r["carpeta"] / r["pdf"]).read_bytes() == pdf                 # el original, tal cual
    xml = (r["carpeta"] / r["archivo"]).read_bytes()
    fe.validar(xml)
    ver = _leer(xml)
    assert ver("//InvoiceHeader/InvoiceSeriesCode") == ["F26_"] and ver("//InvoiceHeader/InvoiceNumber") == ["00000007"]
    fila = fe.registro(con, id_f)
    assert (fila["serie"], fila["numero"], fila["total_cent"], fila["estado"]) == ("F26_", "00000007", 275600, "generada")
    assert len(fila["pdf_sha256"]) == 64 and fila["registro"] is None
    # no se crea ninguna operación, asiento ni número: solo la anotación del archivo
    assert con.execute("SELECT count(*) FROM operaciones").fetchone()[0] == 1
    assert con.execute("SELECT count(*) FROM facturae").fetchone()[0] == 1
    # repetir da el mismo archivo y sigue habiendo una sola anotación
    fe.generar(con, id_f, pdf, None, tmp_path / "exportaciones")
    assert (r["carpeta"] / r["archivo"]).read_bytes() == xml
    assert con.execute("SELECT count(*) FROM facturae").fetchone()[0] == 1
    # también vale el total a cobrar (con la retención restada)
    fe.generar(con, id_f, _pdf_aeat(importe="2756.00"), None, tmp_path / "exportaciones")


def test_generar_en_la_carpeta_del_expediente(tmp_path, copia_demo):
    con, _ = copia_demo(tmp_path / "datos")
    _estudio(con)
    e = con.execute("SELECT id, codigo, cliente_id FROM expedientes WHERE codigo = 'E26_002'").fetchone()
    ter.modificar_tercero(con, e["cliente_id"], nif="P4799000G", direccion="Plaza Mayor 1", cp="47999",
                          municipio="Villaprueba", provincia="Valladolid")
    fe.cambiar_administracion(con, e["cliente_id"], True, DIR3)
    id_f = _factura(con, None, "F26_090", expediente=e["id"], ret_pct="0")
    r = fe.generar(con, id_f, _pdf_aeat(numserie="F26_90"), tmp_path / "expedientes", tmp_path / "exportaciones")
    assert r["carpeta"].parent.parent == (tmp_path / "expedientes").resolve() and r["carpeta"].name == "Facturas"
    assert sorted(p.name for p in r["carpeta"].iterdir()) == ["Factura_F26_90_AEAT.pdf", "Facturae_F26_90.xml"]
    assert not (tmp_path / "exportaciones").exists()
    con.close()


@pytest.mark.parametrize("pdf, motivo", [
    (lambda: _pdf_aeat(numserie="F26_00000008"), "no es la misma"),                  # otra factura
    (lambda: _pdf_aeat(numserie="R26_00000007"), "no es la misma"),                  # otra serie
    (lambda: _pdf_aeat(nif="B47990004"), "otro emisor"),
    (lambda: _pdf_aeat(fecha="21-11-2026"), "se expidió el 21/11/2026 y está apuntada con fecha 20/11/2026"),
    (lambda: _pdf_aeat(importe="3146.01"), "importe del PDF"),
    (lambda: b"%PDF-1.4 sin nada dentro", "No se ha podido leer el código QR"),
    (lambda: b"esto no es un PDF", "Elige el PDF"),
    (lambda: b"", "Elige el PDF"),
])
def test_no_se_genera_si_el_pdf_no_es_el_de_la_factura_apuntada(base, tmp_path, pdf, motivo):
    con, _, id_f = base
    with pytest.raises(DatoInvalido, match=motivo):
        fe.generar(con, id_f, pdf(), None, tmp_path / "exportaciones")
    assert fe.registro(con, id_f) is None and not (tmp_path / "exportaciones").exists()      # nada escrito


def test_generar_no_admite_lo_que_revisar_rechaza(con, tmp_path):
    _estudio(con)
    id_t = ter.crear_tercero(con, nombre="Cliente particular", nif="12345678Z", es_cliente=1)
    id_f = _factura(con, id_t)
    with pytest.raises(DatoInvalido, match="no está marcado como administración"):
        fe.generar(con, id_f, _pdf_aeat(), None, tmp_path / "exportaciones")
    assert not (tmp_path / "exportaciones").exists()


# --- Pantalla: Contabilidad → Facturas emitidas → Facturae ------------------------------------------------------------

def test_pantalla_del_facturae(base, entrar, tmp_path):
    import io

    from cerengest.web import crear_app

    con, id_t, id_f = base
    otro = ter.crear_tercero(con, nombre="Cliente particular", nif="12345678Z", es_cliente=1)
    id_otra = _factura(con, otro, "F26_008")
    c = entrar(crear_app(con, carpeta_exportaciones=tmp_path / "exportaciones"))
    lista = c.get("/contabilidad/facturas?anio=2026").get_data(as_text=True)
    assert f"/contabilidad/facturas/{id_f}/facturae" in lista            # solo en la factura de la administración
    assert f"/contabilidad/facturas/{id_otra}/facturae" not in lista
    antes = con.total_changes
    html = c.get(f"/contabilidad/facturas/{id_f}/facturae").get_data(as_text=True)
    assert con.total_changes == antes                                    # ver la pantalla no escribe nada
    assert "Lo que llevará el archivo" in html and "Ayuntamiento de Villaprueba" in html
    assert "Oficina contable: L01999901" in html and "2.756,00" in html and "Generar el Facturae" in html
    assert "Todavía no se puede generar" not in html and "Qué hacer ahora" not in html
    # la factura de un particular se puede abrir, pero dice por qué no se genera y no ofrece generar
    html_otra = c.get(f"/contabilidad/facturas/{id_otra}/facturae").get_data(as_text=True)
    assert "Todavía no se puede generar" in html_otra and "no está marcado como administración" in html_otra
    assert 'name="pdf"' not in html_otra
    # un PDF que no es el de esta factura: se dice y no se genera
    r = c.post(f"/contabilidad/facturas/{id_f}/facturae", content_type="multipart/form-data",
               data={"_token": _token(html), "pdf": (io.BytesIO(_pdf_aeat(numserie="F26_00000099")), "otra.pdf")})
    assert r.status_code == 302
    assert "no es la misma" in c.get(f"/contabilidad/facturas/{id_f}/facturae").get_data(as_text=True)
    assert fe.registro(con, id_f) is None
    # con el PDF bueno se genera y la pantalla da los archivos y los pasos. El PDF se hace una sola vez: lleva la hora
    # de creación al segundo, y hacerlo otra vez para compararlo fallaba si entre las dos cambiaba el segundo.
    pdf = _pdf_aeat()
    c.post(f"/contabilidad/facturas/{id_f}/facturae", content_type="multipart/form-data",
           data={"_token": _token(html), "pdf": (io.BytesIO(pdf), "F26_7.pdf")})
    html = c.get(f"/contabilidad/facturas/{id_f}/facturae").get_data(as_text=True)
    assert "Facturae generado y guardado junto al PDF de la AEAT" in html and "Qué hacer ahora" in html
    assert "Facturae_F26_00000007.xml" in html and "sin firmar" in html and "AutoFirma" in html
    assert "serie «F26_», número «00000007»" in html
    assert "(generada, sin subir)" in c.get("/contabilidad/facturas?anio=2026").get_data(as_text=True)
    r = c.get(f"/contabilidad/facturas/{id_f}/facturae/archivo")
    assert r.status_code == 200 and "attachment" in r.headers["Content-Disposition"]
    assert "Facturae_F26_00000007.xml" in r.headers["Content-Disposition"]
    assert r.headers["Content-Security-Policy"] == "sandbox"
    fe.validar(r.get_data())
    r = c.get(f"/contabilidad/facturas/{id_f}/facturae/archivo?cual=pdf")
    assert r.status_code == 200 and r.mimetype == "application/pdf" and r.get_data() == pdf
    # lo que no es una factura emitida apuntada no tiene pantalla ni archivo
    assert c.get("/contabilidad/facturas/no-existe/facturae").status_code == 404
    assert c.get(f"/contabilidad/facturas/{id_otra}/facturae/archivo").status_code == 404


def test_generar_sin_elegir_el_pdf_no_hace_nada(base, entrar, tmp_path):
    from cerengest.web import crear_app

    con, _, id_f = base
    c = entrar(crear_app(con, carpeta_exportaciones=tmp_path / "exportaciones"))
    html = c.get(f"/contabilidad/facturas/{id_f}/facturae").get_data(as_text=True)
    c.post(f"/contabilidad/facturas/{id_f}/facturae", data={"_token": _token(html)})
    assert "Elige el PDF" in c.get(f"/contabilidad/facturas/{id_f}/facturae").get_data(as_text=True)
    assert fe.registro(con, id_f) is None and not (tmp_path / "exportaciones" / "Facturae").exists()


# --- Seguimiento en FACe, anotado a mano -----------------------------------------------------------------------------

def test_seguimiento_se_anota_a_mano_con_los_estados_de_face(base, tmp_path):
    con, _, id_f = base
    with pytest.raises(DatoInvalido, match="Antes hay que generar"):
        fe.anotar_seguimiento(con, id_f, "subida", "2026-11-24")
    fe.generar(con, id_f, _pdf_aeat(), None, tmp_path / "exportaciones")
    hoy = fe.registro(con, id_f)["generado"][:10]
    with pytest.raises(DatoInvalido, match="Elige el estado") as error:
        fe.anotar_seguimiento(con, id_f, "enviada", hoy)
    assert error.value.campo == "estado"
    with pytest.raises(DatoInvalido, match="fecha en que se subió") as error:
        fe.anotar_seguimiento(con, id_f, "subida", "")
    assert error.value.campo == "fecha_subida"
    with pytest.raises(DatoInvalido, match="no puede ser anterior"):
        fe.anotar_seguimiento(con, id_f, "subida", "2026-01-01")
    fe.anotar_seguimiento(con, id_f, "registrada", hoy, " REGAGE26e00012345678 ", "ABCD-1234", "Justificante en la carpeta")
    fila = fe.registro(con, id_f)
    assert (fila["estado"], fila["fecha_subida"], fila["registro"], fila["csv"], fila["nota"]) == (
        "registrada", hoy, "REGAGE26e00012345678", "ABCD-1234", "Justificante en la carpeta")
    # una vez anotada la subida, no se vuelve a generar el archivo
    with pytest.raises(DatoInvalido, match="ya está anotada como subida a FACe"):
        fe.generar(con, id_f, _pdf_aeat(), None, tmp_path / "exportaciones")
    for estado in ("registrada_rcf", "en_tramite", "pagada", "rechazada", "anulacion_solicitada", "anulada"):
        fe.anotar_seguimiento(con, id_f, estado, hoy, fila["registro"])
        assert fe.registro(con, id_f)["estado"] == estado
    assert set(fe.ESTADOS) == {"generada", "subida", "registrada", "registrada_rcf", "en_tramite", "pagada",
                               "rechazada", "anulacion_solicitada", "anulada"}
    # tras un rechazo se vuelve a «generada»: se quitan la fecha y el registro y se puede generar otra vez
    fe.anotar_seguimiento(con, id_f, "generada", hoy, "X", "Y", "Rechazada por el código de la unidad tramitadora")
    fila = fe.registro(con, id_f)
    assert (fila["estado"], fila["fecha_subida"], fila["registro"], fila["csv"]) == ("generada", None, None, None)
    assert fila["nota"].startswith("Rechazada por")
    fe.generar(con, id_f, _pdf_aeat(), None, tmp_path / "exportaciones")
    # el seguimiento no toca la contabilidad: sigue habiendo una sola operación y la factura sigue pendiente de cobro
    assert con.execute("SELECT count(*), sum(pendiente) FROM operaciones").fetchone()[:] == (1, 1)


def test_pantalla_del_seguimiento(base, entrar, tmp_path):
    from cerengest.web import crear_app

    con, _, id_f = base
    fe.generar(con, id_f, _pdf_aeat(), None, tmp_path / "exportaciones")
    hoy = fe.registro(con, id_f)["generado"][:10]
    c = entrar(crear_app(con, carpeta_exportaciones=tmp_path / "exportaciones"))
    url = f"/contabilidad/facturas/{id_f}/facturae"
    html = c.get(url).get_data(as_text=True)
    assert "Seguimiento en FACe" in html and "Registrada en el registro contable" in html and "Volver a generar" in html
    r = c.post(url, data={"_token": _token(html), "accion": "seguimiento", "estado": "registrada",
                          "fecha_subida": hoy, "registro": "REGAGE26e00012345678", "csv": "", "nota": ""})
    assert r.status_code == 302
    html = c.get(url).get_data(as_text=True)
    assert "Seguimiento en FACe anotado." in html and 'value="REGAGE26e00012345678"' in html
    assert "Volver a generar" not in html and 'name="pdf"' not in html           # ya subida: no se regenera
    assert "(registrada)" in c.get("/contabilidad/facturas?anio=2026").get_data(as_text=True)
    # sin fecha de subida no se anota
    c.post(url, data={"_token": _token(html), "accion": "seguimiento", "estado": "pagada", "fecha_subida": ""})
    assert "fecha en que se subió" in c.get(url).get_data(as_text=True)
    assert fe.registro(con, id_f)["estado"] == "registrada"
