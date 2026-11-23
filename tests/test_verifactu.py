"""Prototipo de VERI*FACTU (P21): registros, huella, QR y envío preparado. No toca la base ni la red."""

from __future__ import annotations

import re
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

import pytest
from lxml import etree

from cerengest.verifactu import ejemplo, registro as rg

RAIZ = Path(__file__).resolve().parents[1]
HUSO = timezone(timedelta(hours=1))
MOMENTO = datetime(2026, 11, 23, 19, 20, 30, tzinfo=HUSO)
HUELLA_FALSA = "A" * 64


def _sf(elemento, ruta: str) -> str:
    return elemento.findtext(ruta, namespaces={"sf": rg.NS_SF})


# --- El prototipo vive aparte ----------------------------------------------------------------------------------

def test_nada_del_programa_usa_el_prototipo():
    """CerenGEST no emite facturas: ningún módulo fuera de `cerengest/verifactu` lo importa."""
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


def test_el_esquema_rechaza_lo_que_no_cumple():
    alta = rg.alta(ejemplo.factura(dia=MOMENTO.date()), ejemplo.SISTEMA, None, MOMENTO, "C" * 65)
    with pytest.raises(ValueError, match="esquema oficial"):
        rg.mensaje("X", ejemplo.NIF_EMISOR, [alta])
    with pytest.raises(ValueError, match="1.000"):
        rg.mensaje("X", ejemplo.NIF_EMISOR, [])
