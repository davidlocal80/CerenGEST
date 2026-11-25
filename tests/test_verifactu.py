"""Prototipo de VERI*FACTU (P21): registros, huella, QR y envío preparado. No toca la base ni la red."""

from __future__ import annotations

import re
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

import pytest
from lxml import etree

from cerengest.registros_aeat import registro as rg
from cerengest.verifactu import ejemplo

RAIZ = Path(__file__).resolve().parents[1]
HUSO = timezone(timedelta(hours=1))
MOMENTO = datetime(2026, 11, 23, 19, 20, 30, tzinfo=HUSO)
HUELLA_FALSA = "A" * 64


def _sf(elemento, ruta: str) -> str:
    return elemento.findtext(ruta, namespaces={"sf": rg.NS_SF})


# --- El prototipo vive aparte ----------------------------------------------------------------------------------

def test_nada_del_programa_usa_el_prototipo():
    """El QR y el envío a la AEAT siguen fuera: ningún módulo fuera de `cerengest/verifactu` lo importa (P23)."""
    usos = [str(p.relative_to(RAIZ)) for p in (RAIZ / "cerengest").rglob("*.py")
            if "verifactu" not in p.relative_to(RAIZ / "cerengest").parts
            and re.search(r"(from\s+\S*verifactu\s+import|import\s+\S*verifactu|from\s+\.+\s+import\s+verifactu)",
                          p.read_text(encoding="utf-8"))]
    assert usos == []


def test_el_instalador_deja_fuera_el_prototipo():
    texto = (RAIZ / "empaquetado" / "construir.py").read_text(encoding="utf-8")
    assert '"cerengest.verifactu"' in texto
    assert 'rmtree(carpeta / "_internal" / "cerengest" / "verifactu"' in texto


# --- Registro de alta (tarea 2) --------------------------------------------------------------------------------

def test_registro_de_alta_cumple_el_esquema_oficial():
    f = ejemplo.factura(dia=MOMENTO.date())
    alta = rg.alta(f, ejemplo.SISTEMA, None, MOMENTO, HUELLA_FALSA)
    xml = rg.mensaje("Estudio de pruebas C.B.", ejemplo.NIF_EMISOR, [alta])       # valida contra el esquema
    doc = etree.fromstring(xml)
    a = doc.find(".//sf:RegistroAlta", namespaces={"sf": rg.NS_SF})
    assert _sf(a, "sf:IDFactura/sf:NumSerieFactura") == "PRU27A-1"
    assert _sf(a, "sf:IDFactura/sf:FechaExpedicionFactura") == "23-11-2026"
    assert _sf(a, "sf:Desglose/sf:DetalleDesglose/sf:TipoImpositivo") == "21.00"
    assert _sf(a, "sf:Desglose/sf:DetalleDesglose/sf:BaseImponibleOimporteNoSujeto") == "1000.00"
    assert _sf(a, "sf:CuotaTotal") == "210.00"
    assert _sf(a, "sf:ImporteTotal") == "1210.00"                 # base + IVA: la retención no cuenta
    assert _sf(a, "sf:Encadenamiento/sf:PrimerRegistro") == "S"
    assert _sf(a, "sf:FechaHoraHusoGenRegistro") == "2026-11-23T19:20:30+01:00"
    assert _sf(a, "sf:SistemaInformatico/sf:NumeroInstalacion") == "PRUEBAS-1"


def test_importes_en_centimos_salen_con_punto_y_dos_decimales():
    assert rg.importe(0) == "0.00"
    assert rg.importe(5) == "0.05"
    assert rg.importe(123456789) == "1234567.89"
    assert rg.importe(-12100) == "-121.00"
    assert rg.tipo(Decimal("21")) == "21.00"
    assert rg.tipo(Decimal("10.5")) == "10.50"


def test_varias_lineas_de_iva_suman_al_centimo():
    f = ejemplo.factura(dia=MOMENTO.date())
    f = rg.Factura(**{**f.__dict__, "lineas": (rg.LineaIva(100001, Decimal("21"), 21000),
                                                rg.LineaIva(33333, Decimal("10"), 3333))})
    assert f.cuota_total_cent == 24333
    assert f.importe_total_cent == 100001 + 21000 + 33333 + 3333
    rg.mensaje("X", ejemplo.NIF_EMISOR, [rg.alta(f, ejemplo.SISTEMA, None, MOMENTO, HUELLA_FALSA)])


def test_registro_de_anulacion_cumple_el_esquema_oficial():
    anterior = rg.Anterior(ejemplo.NIF_EMISOR, "PRU27A-1", "23-11-2026", HUELLA_FALSA)
    anul = rg.anulacion(ejemplo.NIF_EMISOR, "PRU27A-1", date(2026, 11, 23), ejemplo.SISTEMA, anterior, MOMENTO,
                        "B" * 64)
    xml = rg.mensaje("Estudio de pruebas C.B.", ejemplo.NIF_EMISOR, [anul], incidencia=True)
    doc = etree.fromstring(xml)
    assert _sf(doc, ".//sf:RemisionVoluntaria/sf:Incidencia") == "S"
    assert _sf(doc, ".//sf:RegistroAnulacion/sf:Encadenamiento/sf:RegistroAnterior/sf:Huella") == HUELLA_FALSA


@pytest.mark.parametrize("cambio, error", [
    ({"numero": "A1"}, "solo cifras"),
    ({"destinatario_nif": "1234"}, "9 caracteres"),
    ({"lineas": (rg.LineaIva(100000, Decimal("21"), 20999),)}, "no es el 21.00 %"),
    ({"lineas": ()}, "entre 1 y 12"),
    ({"tipo": "Z9"}, "Tipo de factura"),
])
def test_lo_que_no_cuadra_no_se_registra(cambio, error):
    f = ejemplo.factura(dia=MOMENTO.date())
    with pytest.raises(ValueError, match=error):
        rg.alta(rg.Factura(**{**f.__dict__, **cambio}), ejemplo.SISTEMA, None, MOMENTO, HUELLA_FALSA)


def test_la_fecha_de_expedicion_es_la_del_dia_salvo_incidencia():
    f = ejemplo.factura(dia=date(2026, 11, 20))
    with pytest.raises(ValueError, match="del día en que se genera"):
        rg.alta(f, ejemplo.SISTEMA, None, MOMENTO, HUELLA_FALSA)
    rg.alta(f, ejemplo.SISTEMA, None, MOMENTO, HUELLA_FALSA, incidencia=True)
    with pytest.raises(ValueError, match="huso horario"):
        rg.alta(ejemplo.factura(dia=MOMENTO.date()), ejemplo.SISTEMA, None, MOMENTO.replace(tzinfo=None),
                HUELLA_FALSA)


# --- Huella y encadenamiento (tarea 3) -------------------------------------------------------------------------

# Los tres ejemplos de la AEAT («Detalle de las especificaciones técnicas para generación de la huella», v0.1.2).
H1 = "3C464DAF61ACB827C65FDA19F352A4E3BDC2C640E9E9FC4CC058073F38F12F60"
H2 = "F7B94CFD8924EDFF273501B01EE5153E4CE8F259766F88CF6ACB8935802A2B97"
H3 = "177547C0D57AC74748561D054A9CEC14B4C4EA23D1BEFD6F2E69E3A388F90C68"


def test_huella_de_los_ejemplos_oficiales():
    from cerengest.registros_aeat import huella as hu

    c1 = hu.cadena([("IDEmisorFactura", "89890001K"), ("NumSerieFactura", "12345678/G33"),
                    ("FechaExpedicionFactura", "01-01-2024"), ("TipoFactura", "F1"), ("CuotaTotal", "12.35"),
                    ("ImporteTotal", "123.45"), ("Huella", None),
                    ("FechaHoraHusoGenRegistro", "2024-01-01T19:20:30+01:00")])
    assert c1 == ("IDEmisorFactura=89890001K&NumSerieFactura=12345678/G33&FechaExpedicionFactura=01-01-2024"
                  "&TipoFactura=F1&CuotaTotal=12.35&ImporteTotal=123.45&Huella="
                  "&FechaHoraHusoGenRegistro=2024-01-01T19:20:30+01:00")
    assert hu.calcular(c1) == H1
    c2 = hu.cadena([("IDEmisorFactura", "89890001K"), ("NumSerieFactura", "12345679/G34"),
                    ("FechaExpedicionFactura", "01-01-2024"), ("TipoFactura", "F1"), ("CuotaTotal", "12.35"),
                    ("ImporteTotal", "123.45"), ("Huella", H1),
                    ("FechaHoraHusoGenRegistro", "2024-01-01T19:20:35+01:00")])
    assert hu.calcular(c2) == H2
    c3 = hu.cadena([("IDEmisorFacturaAnulada", "89890001K"), ("NumSerieFacturaAnulada", "12345679/G34"),
                    ("FechaExpedicionFacturaAnulada", "01-01-2024"), ("Huella", H2),
                    ("FechaHoraHusoGenRegistro", "2024-01-01T19:20:40+01:00")])
    assert hu.calcular(c3) == H3


def test_huella_leida_del_xml_coincide_con_los_ejemplos_oficiales():
    """La huella se calcula leyendo el registro escrito: se reescriben en él los datos del ejemplo 1 y el 3."""
    from cerengest.registros_aeat import huella as hu

    ns = {"sf": rg.NS_SF}
    alta = rg.alta(ejemplo.factura(dia=MOMENTO.date()), ejemplo.SISTEMA, None, MOMENTO, HUELLA_FALSA)
    for ruta, valor in (("sf:IDFactura/sf:NumSerieFactura", "  12345678/G33 "),   # los espacios no cuentan
                        ("sf:IDFactura/sf:FechaExpedicionFactura", "01-01-2024"), ("sf:CuotaTotal", "12.35"),
                        ("sf:ImporteTotal", "123.45"), ("sf:FechaHoraHusoGenRegistro", "2024-01-01T19:20:30+01:00")):
        alta.find(ruta, namespaces=ns).text = valor
    assert hu.de_registro(alta) == H1
    anterior = rg.Anterior("89890001K", "12345679/G34", "01-01-2024", H2)
    anul = rg.anulacion("89890001K", "12345679/G34", date(2024, 1, 1), ejemplo.SISTEMA, anterior,
                        datetime(2024, 1, 1, 19, 20, 40, tzinfo=HUSO), HUELLA_FALSA)
    assert hu.poner(anul) == H3
    assert _sf(anul, "sf:Huella") == H3


def test_cadena_de_dos_altas_y_una_anulacion():
    from cerengest.verifactu import cadena as ca

    c = ca.Cadena(ejemplo.SISTEMA)
    r1 = c.alta(ejemplo.factura("1", MOMENTO.date()), MOMENTO)
    r2 = c.alta(ejemplo.factura("2", MOMENTO.date(), base_cent=50000), MOMENTO + timedelta(seconds=5))
    r3 = c.anulacion(ejemplo.NIF_EMISOR, "PRU27A-2", MOMENTO.date(), MOMENTO + timedelta(seconds=10))
    assert ca.comprobar([r1, r2, r3]) == []
    assert _sf(r1, "sf:Encadenamiento/sf:PrimerRegistro") == "S"
    assert _sf(r2, "sf:Encadenamiento/sf:RegistroAnterior/sf:NumSerieFactura") == "PRU27A-1"
    assert _sf(r2, "sf:Encadenamiento/sf:RegistroAnterior/sf:Huella") == _sf(r1, "sf:Huella")
    assert _sf(r3, "sf:Encadenamiento/sf:RegistroAnterior/sf:Huella") == _sf(r2, "sf:Huella")
    assert len({_sf(r, "sf:Huella") for r in (r1, r2, r3)}) == 3
    assert all(re.fullmatch(r"[0-9A-F]{64}", _sf(r, "sf:Huella")) for r in (r1, r2, r3))
    rg.mensaje("Estudio de pruebas C.B.", ejemplo.NIF_EMISOR, [r1, r2, r3])     # los tres, contra el esquema
    # Tocar un importe después de cerrar el registro rompe su huella; quitar uno rompe el enlace.
    r2.find("sf:CuotaTotal", namespaces={"sf": rg.NS_SF}).text = "105.01"
    assert ca.comprobar([r1, r2, r3]) == ["Registro 2: la huella no corresponde a sus datos."]
    assert ca.comprobar([r1, r3]) == ["Registro 2: no enlaza con el registro 1."]


def test_cadena_no_acepta_un_reloj_que_va_hacia_atras():
    from cerengest.verifactu import cadena as ca

    c = ca.Cadena(ejemplo.SISTEMA)
    c.alta(ejemplo.factura("1", MOMENTO.date()), MOMENTO)
    c.alta(ejemplo.factura("2", MOMENTO.date()), MOMENTO - timedelta(seconds=50))      # menos de un minuto: vale
    with pytest.raises(ValueError, match="reloj"):
        c.alta(ejemplo.factura("3", MOMENTO.date()), MOMENTO - timedelta(minutes=2))


# --- QR y leyenda (tarea 4) ------------------------------------------------------------------------------------

def test_url_del_qr_como_el_ejemplo_oficial():
    """Ejemplo del documento del QR de la AEAT (v0.5.0, apartado 4): el «&» de la serie va codificado."""
    from cerengest.verifactu import qr

    assert qr.url("89890001K", "12345678&G33", "01-01-2024", "241.4") == (
        "https://prewww2.aeat.es/wlpl/TIKE-CONT/ValidarQR?nif=89890001K&numserie=12345678%26G33&fecha=01-01-2024"
        "&importe=241.4")
    assert qr.url("89890001K", "A 1/2", "01-01-2024", "1.00").count("numserie=A+1%2F2&") == 1
    with pytest.raises(ValueError, match="ASCII"):
        qr.url("89890001K", "Nº1", "01-01-2024", "1.00")


def test_url_de_una_factura_lleva_el_total_sin_retencion():
    from cerengest.verifactu import qr

    f = ejemplo.factura("7", date(2026, 11, 23))
    assert qr.url_de(f) == ("https://prewww2.aeat.es/wlpl/TIKE-CONT/ValidarQR?nif=89890001K&numserie=PRU27A-7"
                            "&fecha=23-11-2026&importe=1210.00")


def test_el_qr_se_lee_y_dice_lo_mismo():
    from cerengest.verifactu import qr

    direccion = qr.url_de(ejemplo.factura("12", date(2026, 11, 23)))
    assert qr.codigo(direccion).ec_level == "M"
    assert qr.leer(qr.imagen(direccion)) == direccion
    dibujo = qr.svg(direccion)
    assert 'width="35mm" height="35mm" viewBox="0 0 ' in dibujo
    with pytest.raises(ValueError, match="entre 30 y 40"):
        qr.svg(direccion, lado_mm=25)


def test_textos_obligatorios_alrededor_del_qr():
    from cerengest.verifactu import qr

    assert qr.TEXTO_ENCIMA == "QR tributario:"
    assert qr.LEYENDA in ("VERI*FACTU", "Factura verificable en la sede electrónica de la AEAT")
    assert qr.URL_PRUEBAS.startswith("https://prewww2.aeat.es/")


# --- Envío preparado para el entorno de pruebas (tarea 5) ------------------------------------------------------

def test_preparar_el_envio_solo_escribe_archivos_y_solo_a_pruebas(tmp_path):
    from cerengest.verifactu import envio

    carpeta = envio.preparar("89890001K", "Titular de pruebas", tmp_path / "v", ahora=MOMENTO)
    sobre = etree.fromstring((carpeta / "envio.xml").read_bytes())
    cuerpo = sobre.find(f"{{{envio.NS_SOAP}}}Body")[0]
    rg.validar(etree.tostring(cuerpo))                               # el mensaje de dentro cumple el esquema
    ns = {"sf": rg.NS_SF}
    altas = cuerpo.findall(".//sf:RegistroAlta", ns)
    anulaciones = cuerpo.findall(".//sf:RegistroAnulacion", ns)
    assert len(altas) == 2 and len(anulaciones) == 1
    assert all(_sf(a, "sf:IDFactura/sf:NumSerieFactura").startswith("PRUEBA-CG-20261123192030") for a in altas)
    from cerengest.verifactu import cadena as ca
    assert ca.comprobar([*altas, *anulaciones]) == []
    orden = (carpeta / "enviar.ps1").read_text(encoding="utf-8-sig")
    hosts = set(re.findall(r"https://([a-z0-9.]+)/", orden))
    assert hosts == {"prewww1.aeat.es", "prewww10.aeat.es"}            # la dirección y la comprobación
    assert "Cert:\\CurrentUser\\My" in orden and "Password" not in orden and "pfx" not in orden.lower()
    with pytest.raises(ValueError, match="entorno de pruebas"):
        envio.preparar("89890001K", "X", tmp_path / "w", direccion="https://www1.agenciatributaria.gob.es/wlpl/"
                       "TIKE-CONT/ws/SistemaFacturacion/VerifactuSOAP")
    with pytest.raises(ValueError, match="9 caracteres"):
        envio.preparar("123", "X", tmp_path / "w")


def test_preparar_con_un_cliente_que_este_en_el_censo(tmp_path):
    """El entorno de pruebas rechaza un cliente con NIF inventado (error 1239): se puede poner otro."""
    from cerengest.verifactu import envio

    carpeta = envio.preparar("89890001K", "Titular", tmp_path, ahora=MOMENTO, cliente=(" 89890003t ", "Persona X"))
    cuerpo = etree.fromstring((carpeta / "envio.xml").read_bytes())
    ns = {"sf": rg.NS_SF}
    assert {d.text for d in cuerpo.iterfind(".//sf:IDDestinatario/sf:NIF", ns)} == {"89890003T"}
    assert {d.text for d in cuerpo.iterfind(".//sf:IDDestinatario/sf:NombreRazon", ns)} == {"Persona X"}
    with pytest.raises(ValueError, match="cliente"):
        envio.preparar("89890001K", "Titular", tmp_path, cliente=("123", "Persona X"))


RESPUESTA = """<?xml version="1.0" encoding="UTF-8"?>
<env:Envelope xmlns:env="http://schemas.xmlsoap.org/soap/envelope/"><env:Header/><env:Body>
<tikR:RespuestaRegFactuSistemaFacturacion xmlns:tikR="{r}" xmlns:tik="{sf}">
 <tikR:CSV>A-PRUEBA123</tikR:CSV>
 <tikR:DatosPresentacion><tik:NIFPresentador>89890001K</tik:NIFPresentador>
  <tik:TimestampPresentacion>2026-11-23T19:20:33+01:00</tik:TimestampPresentacion></tikR:DatosPresentacion>
 <tikR:Cabecera><tik:ObligadoEmision><tik:NombreRazon>Titular</tik:NombreRazon><tik:NIF>89890001K</tik:NIF>
  </tik:ObligadoEmision></tikR:Cabecera>
 <tikR:TiempoEsperaEnvio>60</tikR:TiempoEsperaEnvio>
 <tikR:EstadoEnvio>ParcialmenteCorrecto</tikR:EstadoEnvio>
 <tikR:RespuestaLinea><tikR:IDFactura><tik:IDEmisorFactura>89890001K</tik:IDEmisorFactura>
  <tik:NumSerieFactura>PRUEBA-CG-1</tik:NumSerieFactura><tik:FechaExpedicionFactura>23-11-2026</tik:FechaExpedicionFactura>
  </tikR:IDFactura><tikR:Operacion><tik:TipoOperacion>Alta</tik:TipoOperacion></tikR:Operacion>
  <tikR:EstadoRegistro>AceptadoConErrores</tikR:EstadoRegistro><tikR:CodigoErrorRegistro>9999</tikR:CodigoErrorRegistro>
  <tikR:DescripcionErrorRegistro>Error inventado para la prueba</tikR:DescripcionErrorRegistro></tikR:RespuestaLinea>
</tikR:RespuestaRegFactuSistemaFacturacion></env:Body></env:Envelope>"""


def test_leer_la_respuesta_de_la_aeat():
    """Respuesta inventada con la forma del esquema oficial (RespuestaSuministro.xsd)."""
    from cerengest.verifactu import envio

    r = envio.leer_respuesta(RESPUESTA.format(r=envio.NS_RESPUESTA, sf=rg.NS_SF).encode())
    assert r["estado"] == "ParcialmenteCorrecto" and r["csv"] == "A-PRUEBA123" and r["espera_segundos"] == "60"
    assert r["registros"] == [{"factura": "PRUEBA-CG-1", "operacion": "Alta", "estado": "AceptadoConErrores",
                               "codigo_error": "9999", "error": "Error inventado para la prueba"}]
    fallo = envio.leer_respuesta(
        b'<env:Envelope xmlns:env="http://schemas.xmlsoap.org/soap/envelope/"><env:Body><env:Fault>'
        b'<faultcode>env:Client</faultcode><faultstring>Codigo[4102].Formato incorrecto</faultstring>'
        b'</env:Fault></env:Body></env:Envelope>')
    assert fallo == {"fallo": {"codigo": "env:Client", "texto": "Codigo[4102].Formato incorrecto"}}


def test_el_esquema_rechaza_lo_que_no_cumple():
    alta = rg.alta(ejemplo.factura(dia=MOMENTO.date()), ejemplo.SISTEMA, None, MOMENTO, "C" * 65)
    with pytest.raises(ValueError, match="esquema oficial"):
        rg.mensaje("X", ejemplo.NIF_EMISOR, [alta])
    with pytest.raises(ValueError, match="1.000"):
        rg.mensaje("X", ejemplo.NIF_EMISOR, [])
