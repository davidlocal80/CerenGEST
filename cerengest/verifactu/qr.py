"""Código QR y leyenda de la factura (prototipo P21).

Según la Orden HAC/1177/2024 (arts. 20 y 21) y el documento de la AEAT «Características del QR y especificaciones
del servicio de cotejo» (v0.5.0, 10/12/2025):

- El QR lleva la dirección del servicio de cotejo con cuatro datos: `nif`, `numserie` (serie y número), `fecha`
  (DD-MM-AAAA) e `importe` (importe total: base + IVA, con punto y dos decimales). Los valores van codificados para
  una dirección web («URL encoding», UTF-8) y solo admiten caracteres ASCII imprimibles (del 32 al 126).
- ISO/IEC 18004, nivel de corrección M, entre 30×30 y 40×40 mm.
- Encima, el texto «QR tributario:»; debajo, «Factura verificable en la sede electrónica de la AEAT» o
  «VERI*FACTU», con letra igual o mayor que la del resto de la factura.

El QR se dibuja con zxing-cpp, que CerenGEST ya tiene para leer facturas: no hace falta ninguna librería nueva.
"""

from __future__ import annotations

from urllib.parse import quote_plus

from ..registros_aeat.registro import Factura, fecha, importe

URL_PRUEBAS = "https://prewww2.aeat.es/wlpl/TIKE-CONT/ValidarQR"
URL_PRODUCCION = "https://www2.agenciatributaria.gob.es/wlpl/TIKE-CONT/ValidarQR"   # solo para el informe

TEXTO_ENCIMA = "QR tributario:"
LEYENDA = "VERI*FACTU"
LEYENDA_LARGA = "Factura verificable en la sede electrónica de la AEAT"
TAMANO_MM = (30, 40)                    # lado mínimo y máximo
TAMANO_PREFERIDO_MM = 35


def _valor(texto: str) -> str:
    if any(not 32 <= ord(c) <= 126 for c in texto):
        raise ValueError(f"«{texto}» lleva caracteres que el QR no admite (solo ASCII imprimible).")
    # Como el URLEncoder de Java del ejemplo de la AEAT: espacio → «+», y se dejan sin tocar letras, cifras y . - * _
    return quote_plus(texto, safe="*")


def url(nif: str, num_serie: str, fecha_texto: str, importe_texto: str, base: str = URL_PRUEBAS) -> str:
    """La dirección del QR con sus cuatro datos ya escritos como van (fecha DD-MM-AAAA, importe con punto)."""
    if len(nif) != 9 or not 1 <= len(num_serie) <= 60:
        raise ValueError("El NIF son 9 caracteres y la serie con el número, de 1 a 60.")
    return (f"{base}?nif={_valor(nif)}&numserie={_valor(num_serie)}&fecha={_valor(fecha_texto)}"
            f"&importe={_valor(importe_texto)}")


def url_de(f: Factura, base: str = URL_PRUEBAS) -> str:
    """La dirección del QR de una factura del prototipo (entorno de pruebas salvo que se diga otra cosa)."""
    return url(f.emisor_nif, f.num_serie, fecha(f.fecha), importe(f.importe_total_cent), base)


def codigo(direccion: str):
    """El QR (objeto de zxing-cpp) con nivel de corrección M."""
    import zxingcpp

    qr = zxingcpp.create_barcode(direccion, zxingcpp.BarcodeFormat.QRCode, ec_level="M")
    if qr.ec_level != "M":
        raise RuntimeError("No se ha podido hacer el QR con el nivel de corrección M.")
    return qr


def svg(direccion: str, lado_mm: int = TAMANO_PREFERIDO_MM) -> str:
    """El QR en SVG, con su lado fijado en milímetros (margen blanco incluido)."""
    import re

    import zxingcpp

    if not TAMANO_MM[0] <= lado_mm <= TAMANO_MM[1]:
        raise ValueError("El QR tiene que medir entre 30 y 40 mm de lado.")
    dibujo = zxingcpp.write_barcode_to_svg(codigo(direccion), scale=1, add_quiet_zones=True)
    # zxing-cpp da el ancho y el alto en módulos: pasan a ser la cuadrícula (viewBox) y el tamaño va en milímetros.
    m = re.search(r'<svg width="(\d+)" height="(\d+)"', dibujo)
    if m is None:
        raise RuntimeError("zxing-cpp ha cambiado el formato del SVG del QR.")
    ancho, alto = m.groups()
    return dibujo.replace(m.group(0), f'<svg width="{lado_mm}mm" height="{lado_mm}mm" viewBox="0 0 {ancho} {alto}"',
                          1)


def imagen(direccion: str, escala: int = 8):
    """El QR como imagen de Pillow (para un PDF o para comprobar que se lee)."""
    import zxingcpp
    from PIL import Image

    im = zxingcpp.write_barcode_to_image(codigo(direccion), scale=escala, add_quiet_zones=True)
    alto, ancho = im.shape
    return Image.frombuffer("L", (ancho, alto), bytes(memoryview(im)), "raw", "L", 0, 1)


def leer(imagen_pil) -> str | None:
    """Lee un QR de una imagen: sirve para comprobar que lo dibujado dice lo que tiene que decir."""
    import zxingcpp

    leido = zxingcpp.read_barcode(imagen_pil, formats=zxingcpp.BarcodeFormat.QRCode)
    return leido.text if leido else None
