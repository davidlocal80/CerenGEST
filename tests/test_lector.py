"""Lectura automática de facturas recibidas: XML (Facturae y UBL), QR de VERI*FACTU y texto del PDF."""

import zxingcpp
from PIL import Image

from cerengest import lector

FACTURAE = """<?xml version="1.0" encoding="UTF-8"?>
<fe:Facturae xmlns:fe="http://www.facturae.gob.es/formato/Versiones/Facturaev3_2_2.xml">
 <Parties><SellerParty><TaxIdentification><TaxIdentificationNumber>A12345674</TaxIdentificationNumber></TaxIdentification>
  <LegalEntity><CorporateName>Telefonía de Prueba S.A.</CorporateName></LegalEntity></SellerParty>
  <BuyerParty><TaxIdentification><TaxIdentificationNumber>E11111119</TaxIdentificationNumber></TaxIdentification></BuyerParty></Parties>
 <Invoices><Invoice><InvoiceHeader><InvoiceNumber>000123</InvoiceNumber><InvoiceSeriesCode>T26-</InvoiceSeriesCode></InvoiceHeader>
  <InvoiceIssueData><IssueDate>2026-11-02</IssueDate></InvoiceIssueData>
  <TaxesOutputs><Tax><TaxTypeCode>01</TaxTypeCode><TaxRate>21.00</TaxRate><TaxableBase><TotalAmount>100.00</TotalAmount></TaxableBase>
   <TaxAmount><TotalAmount>21.00</TotalAmount></TaxAmount></Tax>
   <Tax><TaxTypeCode>01</TaxTypeCode><TaxRate>10.00</TaxRate><TaxableBase><TotalAmount>50.00</TotalAmount></TaxableBase>
   <TaxAmount><TotalAmount>5.00</TotalAmount></TaxAmount></Tax></TaxesOutputs>
  <InvoiceTotals><InvoiceTotal>176.00</InvoiceTotal></InvoiceTotals>
  <Items><InvoiceLine><ItemDescription>Fibra y móvil noviembre</ItemDescription></InvoiceLine></Items>
 </Invoice></Invoices></fe:Facturae>"""

UBL = """<?xml version="1.0" encoding="UTF-8"?>
<Invoice xmlns="urn:oasis:names:specification:ubl:schema:xsd:Invoice-2"
 xmlns:cac="urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2"
 xmlns:cbc="urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2">
 <cbc:ID>INV-2026-77</cbc:ID><cbc:IssueDate>2026-10-05</cbc:IssueDate>
 <cac:AccountingSupplierParty><cac:Party><cac:PartyTaxScheme><cbc:CompanyID>ESA12345674</cbc:CompanyID></cac:PartyTaxScheme>
  <cac:PartyLegalEntity><cbc:RegistrationName>Hosting de Prueba S.L.</cbc:RegistrationName></cac:PartyLegalEntity></cac:Party></cac:AccountingSupplierParty>
 <cac:TaxTotal><cac:TaxSubtotal><cbc:TaxableAmount>10.00</cbc:TaxableAmount><cbc:TaxAmount>2.10</cbc:TaxAmount>
  <cac:TaxCategory><cbc:Percent>21</cbc:Percent></cac:TaxCategory></cac:TaxSubtotal></cac:TaxTotal>
 <cac:LegalMonetaryTotal><cbc:PayableAmount>12.10</cbc:PayableAmount></cac:LegalMonetaryTotal>
</Invoice>"""

QR = "https://prewww2.aeat.es/wlpl/TIKE-CONT/ValidarQR?nif=89890001K&numserie=12345678%26G33&fecha=01-09-2024&importe=241.4"


def _pdf_con_texto(ruta, texto):
    contenido = f"BT /F1 10 Tf 40 760 Td ({texto}) Tj ET".encode()
    objs = [b"<< /Type /Catalog /Pages 2 0 R >>", b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
            b"<< /Length %d >>\nstream\n" % len(contenido) + contenido + b"\nendstream",
            b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    out, offs = b"%PDF-1.4\n", []
    for i, o in enumerate(objs, 1):
        offs.append(len(out))
        out += b"%d 0 obj\n" % i + o + b"\nendobj\n"
    x = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1) + b"".join(b"%010d 00000 n \n" % o for o in offs)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objs) + 1, x)
    ruta.write_bytes(out)
    return ruta


def test_facturae():
    r = lector.leer_xml(FACTURAE.encode())
    assert r["fuente"] == "XML Facturae" and r["nif"] == "A12345674" and r["numero"] == "T26-000123"
    assert r["fecha"] == "2026-11-02" and r["total"] == "176,00" and r["lineas"] == "100,00:21;50,00:10"
    assert r["nombre"] == "Telefonía de Prueba S.A." and r["concepto"] == "Fibra y móvil noviembre"


def test_ubl():
    r = lector.leer_xml(UBL.encode())
    assert r["nif"] == "A12345674" and r["numero"] == "INV-2026-77" and r["total"] == "12,10" and r["iva_pct"] == "21"


def test_xml_con_entidades_se_rechaza():
    import pytest

    from cerengest.terceros import DatoInvalido

    bomba = (b'<?xml version="1.0"?><!DOCTYPE Facturae [<!ENTITY a "aaaaaaaaaa">'
             b'<!ENTITY b "&a;&a;&a;&a;&a;&a;&a;&a;&a;&a;"><!ENTITY c "&b;&b;&b;&b;&b;&b;&b;&b;&b;&b;">]>'
             b"<Facturae><x>&c;</x></Facturae>")
    with pytest.raises(DatoInvalido, match="no se admiten"):
        lector.leer_xml(bomba)
    externa = b'<?xml version="1.0"?><!DOCTYPE x [<!ENTITY e SYSTEM "file:///C:/Windows/win.ini">]><Invoice>&e;</Invoice>'
    with pytest.raises(DatoInvalido):
        lector.leer_xml(externa)
    # Un XML roto no es un ataque: simplemente no se lee.
    assert lector.leer_xml(b"<Facturae><sin cerrar>") is None


def test_qr_verifactu_en_una_foto(tmp_path):
    img = zxingcpp.create_barcode(QR, zxingcpp.BarcodeFormat.QRCode).to_image(scale=6, add_quiet_zones=True)
    mv = memoryview(img)
    foto = tmp_path / "ticket.png"
    Image.frombuffer("L", (mv.shape[1], mv.shape[0]), mv.tobytes(), "raw", "L", 0, 1).save(foto)
    r = lector.leer(foto)
    assert r["fuente"] == "QR de VERI*FACTU" and r["nif"] == "89890001K" and r["numero"] == "12345678&G33"
    assert r["fecha"] == "2024-09-01" and r["total"] == "241,40" and r["verifactu"] == QR


def test_texto_del_pdf(tmp_path):
    pdf = _pdf_con_texto(tmp_path / "f.pdf", "FACTURA Nº F-1234   Fecha: 10/11/2026   Emisor NIF A-12345674   "
                                             "Cliente NIF E11111119   Base imponible 100,00   IVA 21% 21,00   TOTAL 121,00")
    r = lector.leer(pdf, nif_propio="E11111119")
    assert r["fuente"] == "texto del PDF" and r["nif"] == "A12345674" and r["numero"] == "F-1234"
    assert r["fecha"] == "2026-11-10" and r["total"] == "121,00" and r["iva_pct"] == "21" and not r["avisos"]


def test_texto_que_no_cuadra_avisa():
    r = lector.interpretar_texto("Factura 77\nFecha 01/02/2026\nBase imponible 100,00\nIVA 21%\nTotal 150,00")
    assert r["total"] == "150,00" and any("no da el total" in a for a in r["avisos"])
