r"""Envío al entorno de **pruebas** de la AEAT, preparado para que lo haga una persona (prototipo P21).

CerenGEST no maneja certificados, contraseñas ni claves. Aquí solo se prepara:

1. `envio.xml`: el mensaje SOAP con tres registros encadenados de facturas inventadas (dos altas y la anulación de
   la segunda), con el emisor que diga la persona (el titular del certificado con que va a enviar).
2. `enviar.ps1`: una orden de PowerShell que la persona ejecuta en su terminal. Usa el certificado del almacén de
   Windows por su huella digital, sin exportarlo ni pedir nada a CerenGEST, y solo envía a la dirección de pruebas.
3. Después, `leer_respuesta` convierte la respuesta en un resumen (aceptado, aceptado con errores o rechazado, y
   por qué), que se copia en `docs/verifactu/prueba_envio.md`.

Uso (en la carpeta del proyecto):

    .venv\Scripts\python.exe -m cerengest.verifactu.envio preparar --nif <NIF> --nombre "<nombre>"
    powershell -ExecutionPolicy Bypass -File .claude\pruebas\verifactu\enviar.ps1 -Huella <huella del certificado>
    .venv\Scripts\python.exe -m cerengest.verifactu.envio leer

Los archivos quedan en `.claude/pruebas/verifactu/`, que no se guarda en git (llevan el NIF de quien envía).
"""

from __future__ import annotations

import argparse
import sys
from datetime import datetime, timedelta
from pathlib import Path

from . import cadena, ejemplo
from ..registros_aeat.registro import Factura, mensaje, validar

DIRECCION_PRUEBAS = "https://prewww1.aeat.es/wlpl/TIKE-CONT/ws/SistemaFacturacion/VerifactuSOAP"
NS_SOAP = "http://schemas.xmlsoap.org/soap/envelope/"
NS_RESPUESTA = ("https://www2.agenciatributaria.gob.es/static_files/common/internet/dep/aplicaciones/es/aeat/tike/"
                "cont/ws/RespuestaSuministro.xsd")
CARPETA = Path(__file__).resolve().parents[2] / ".claude" / "pruebas" / "verifactu"
SERIE_PRUEBAS = "PRUEBA-CG-"          # serie propia de las pruebas: nunca la de una factura real


def es_de_pruebas(direccion: str) -> bool:
    return direccion.startswith("https://prewww1.aeat.es/") or direccion.startswith("https://prewww10.aeat.es/")


def sobre(cuerpo: bytes) -> bytes:
    """El mensaje dentro de un sobre SOAP 1.1 (estilo «document», sin codificación), como pide el servicio."""
    from lxml import etree

    raiz = etree.Element(f"{{{NS_SOAP}}}Envelope", nsmap={"soapenv": NS_SOAP})
    etree.SubElement(raiz, f"{{{NS_SOAP}}}Header")
    etree.SubElement(raiz, f"{{{NS_SOAP}}}Body").append(
        etree.fromstring(cuerpo, parser=etree.XMLParser(resolve_entities=False, no_network=True)))
    return etree.tostring(raiz, xml_declaration=True, encoding="UTF-8", pretty_print=True)


def registros_de_prueba(nif: str, nombre: str, ahora: datetime, cliente: tuple[str, str] | None = None) -> list:
    """Dos altas y la anulación de la segunda, encadenadas, con la serie de pruebas y un número por segundo.

    El entorno de pruebas comprueba el NIF del cliente contra el censo (error 1239 con uno inventado, primer envío
    del 23/11/2026): `cliente` (NIF, nombre) permite poner uno que exista sin que sea un cliente de verdad, por
    ejemplo el de la propia persona que hace la prueba.
    """
    numero = ahora.strftime("%Y%m%d%H%M%S")          # no se repite entre pruebas (la AEAT rechaza duplicados)
    sistema = ejemplo.SISTEMA.__class__(**{**ejemplo.SISTEMA.__dict__, "productor_nombre": nombre,
                                           "productor_nif": nif})
    c = cadena.Cadena(sistema)

    def factura(sufijo: str, base_cent: int) -> Factura:
        f = ejemplo.factura(numero + sufijo, ahora.date(), base_cent=base_cent, serie=SERIE_PRUEBAS)
        cambios = {"emisor_nif": nif, "emisor_nombre": nombre}
        if cliente:
            cambios.update(destinatario_nif=cliente[0], destinatario_nombre=cliente[1])
        return Factura(**{**f.__dict__, **cambios})

    c.alta(factura("1", 100000), ahora)
    segunda = factura("2", 50000)
    c.alta(segunda, ahora + timedelta(seconds=1))
    c.anulacion(nif, segunda.num_serie, segunda.fecha, ahora + timedelta(seconds=2))
    return c.registros


ORDEN_POWERSHELL = r"""# Envío de prueba de VERI*FACTU (P21). Solo al entorno de PRUEBAS de la AEAT.
# Lo ejecuta la persona titular del certificado; CerenGEST no ve ni guarda nada del certificado.
# Para ver la huella digital de tus certificados:  Get-ChildItem Cert:\CurrentUser\My | Format-List Subject, NotAfter, Thumbprint
param([Parameter(Mandatory = $true)][string] $Huella)
$ErrorActionPreference = 'Stop'
$direccion = '{direccion}'
if (-not ($direccion.StartsWith('https://prewww1.aeat.es/') -or $direccion.StartsWith('https://prewww10.aeat.es/'))) {{
    throw 'Esta orden solo envía al entorno de pruebas de la AEAT.'
}}
$aqui = Split-Path -Parent $MyInvocation.MyCommand.Path
$certificado = Get-Item ("Cert:\CurrentUser\My\" + $Huella.Replace(' ', ''))
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
$cuerpo = [IO.File]::ReadAllBytes((Join-Path $aqui 'envio.xml'))
try {{
    $r = Invoke-WebRequest -Uri $direccion -Method Post -Certificate $certificado -UseBasicParsing `
        -ContentType 'text/xml; charset=utf-8' -Headers @{{ SOAPAction = '""' }} -Body $cuerpo
    $texto = $r.Content
}} catch [System.Net.WebException] {{
    if ($_.Exception.Response -eq $null) {{ throw }}
    $lector = New-Object IO.StreamReader($_.Exception.Response.GetResponseStream(), [Text.Encoding]::UTF8)
    $texto = $lector.ReadToEnd()
}}
[IO.File]::WriteAllText((Join-Path $aqui 'respuesta.xml'), $texto, (New-Object Text.UTF8Encoding($false)))
Write-Host 'Respuesta guardada en respuesta.xml'
"""


def preparar(nif: str, nombre: str, carpeta: Path = CARPETA, ahora: datetime | None = None,
             direccion: str = DIRECCION_PRUEBAS, cliente: tuple[str, str] | None = None) -> Path:
    """Escribe `envio.xml` y `enviar.ps1` en la carpeta de pruebas. No envía nada."""
    if not es_de_pruebas(direccion):
        raise ValueError("El prototipo solo prepara envíos al entorno de pruebas de la AEAT.")
    nif = nif.strip().upper()
    if len(nif) != 9 or not nombre.strip():
        raise ValueError("Hace falta el NIF (9 caracteres) y el nombre del titular del certificado.")
    if cliente:
        cliente = (cliente[0].strip().upper(), cliente[1].strip())
        if len(cliente[0]) != 9 or not cliente[1]:
            raise ValueError("El cliente necesita NIF (9 caracteres) y nombre.")
    ahora = ahora or datetime.now().astimezone()
    xml = mensaje(nombre.strip(), nif, registros_de_prueba(nif, nombre.strip(), ahora, cliente))
    carpeta.mkdir(parents=True, exist_ok=True)
    (carpeta / "envio.xml").write_bytes(sobre(xml))
    (carpeta / "enviar.ps1").write_text(ORDEN_POWERSHELL.format(direccion=direccion), encoding="utf-8-sig")
    (carpeta / "respuesta.xml").unlink(missing_ok=True)
    return carpeta


def leer_respuesta(xml: bytes) -> dict:
    """Resumen de la respuesta: estado del envío, CSV y, por registro, su estado y el error si lo hay.

    Si la AEAT devuelve un error SOAP («Fault»), el resumen lo dice con su código y su texto.
    """
    from lxml import etree

    doc = etree.fromstring(xml, parser=etree.XMLParser(resolve_entities=False, no_network=True))
    fallo = doc.find(f".//{{{NS_SOAP}}}Fault")
    if fallo is not None:
        return {"fallo": {"codigo": (fallo.findtext("faultcode") or "").strip(),
                          "texto": (fallo.findtext("faultstring") or "").strip()}}
    resp = doc.find(f".//{{{NS_RESPUESTA}}}RespuestaRegFactuSistemaFacturacion")
    if resp is None:
        raise ValueError("La respuesta no es la del servicio de registros de facturación.")
    validar(etree.tostring(resp), "RespuestaSuministro.xsd")

    def texto(nodo, nombre: str) -> str | None:
        hallado = nodo.xpath(f"./*[local-name()='{nombre}']")
        return hallado[0].text if hallado else None

    def profundo(nodo, nombre: str) -> str | None:
        hallado = nodo.xpath(f".//*[local-name()='{nombre}']")
        return hallado[0].text if hallado else None

    lineas = [{"factura": profundo(l, "NumSerieFactura"), "operacion": profundo(l, "TipoOperacion"),
               "estado": texto(l, "EstadoRegistro"), "codigo_error": texto(l, "CodigoErrorRegistro"),
               "error": texto(l, "DescripcionErrorRegistro")}
              for l in resp.xpath("./*[local-name()='RespuestaLinea']")]
    return {"estado": texto(resp, "EstadoEnvio"), "csv": texto(resp, "CSV"),
            "espera_segundos": texto(resp, "TiempoEsperaEnvio"), "registros": lineas}


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="cerengest.verifactu.envio",
                                description="Prepara un envío al entorno de PRUEBAS de VERI*FACTU (no envía nada).")
    sub = p.add_subparsers(dest="orden", required=True)
    pr = sub.add_parser("preparar", help="escribe envio.xml y enviar.ps1")
    pr.add_argument("--nif", required=True, help="NIF del titular del certificado con que se va a enviar")
    pr.add_argument("--nombre", required=True, help="su nombre o razón social, como en el certificado")
    pr.add_argument("--nif-cliente", help="NIF del cliente de la factura de prueba (tiene que estar en el censo)")
    pr.add_argument("--nombre-cliente", help="nombre del cliente de la factura de prueba")
    sub.add_parser("leer", help="resume respuesta.xml")
    a = p.parse_args(argv)
    if a.orden == "preparar":
        if bool(a.nif_cliente) != bool(a.nombre_cliente):
            p.error("--nif-cliente y --nombre-cliente van juntos")
        carpeta = preparar(a.nif, a.nombre, cliente=(a.nif_cliente, a.nombre_cliente) if a.nif_cliente else None)
        print(f"Preparado en {carpeta}. Ahora, en tu terminal:\n"
              f"  powershell -ExecutionPolicy Bypass -File \"{carpeta / 'enviar.ps1'}\" -Huella <huella del certificado>")
        return 0
    ruta = CARPETA / "respuesta.xml"
    if not ruta.exists():
        print("Todavía no hay respuesta.xml: ejecuta antes enviar.ps1.")
        return 1
    r = leer_respuesta(ruta.read_bytes())
    if "fallo" in r:
        print(f"Error SOAP {r['fallo']['codigo']}: {r['fallo']['texto']}")
        return 0
    print(f"Envío: {r['estado']}  ·  CSV: {r['csv'] or '—'}  ·  espera: {r['espera_segundos']} s")
    for l in r["registros"]:
        detalle = f"  ({l['codigo_error']}: {l['error']})" if l["codigo_error"] else ""
        print(f"- {l['operacion']} {l['factura']}: {l['estado']}{detalle}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
