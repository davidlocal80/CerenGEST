"""Lectura automática de facturas y tickets recibidos (propuesta para validar).

De lo más fiable a lo menos:
  1. XML de factura electrónica (Facturae o UBL): datos exactos, con el IVA por tipos.
  2. QR de VERI*FACTU (en el PDF o en la foto): NIF del emisor, número, fecha y total.
  3. Texto del PDF: NIF del proveedor, número, fecha, base, IVA y total, por reglas.
Las fotos solo se leen por su QR (leer el texto de una foto necesita reconocimiento de
caracteres: quedará para Claude).

Lo leído es solo una propuesta: un socio lo revisa siempre antes de apuntar el gasto.
Devuelve un dict con las claves que entiende el formulario («fecha» AAAA-MM-DD, «total» y
bases con coma decimal...) más «fuente» y «avisos»; o None si no se ha podido leer nada.
"""

from __future__ import annotations

import re
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path
from urllib.parse import parse_qs, urlparse
from xml.etree.ElementTree import ParseError

import defusedxml.ElementTree as ET
from defusedxml import DefusedXmlException

from . import nif as nifmod
from .terceros import DatoInvalido

D = Decimal


def leer(ruta: Path | str, nif_propio: str | None = None) -> dict | None:
    ruta = Path(ruta)
    ext = ruta.suffix.lower()
    propio = nifmod.normalizar(nif_propio) if nif_propio else None
    if ext == ".xml":
        return leer_xml(ruta.read_bytes())
    resultado: dict = {}
    if ext == ".pdf":
        resultado = leer_texto_pdf(ruta, propio) or {}
    qr = leer_qr(ruta)
    if qr:
        # El QR manda en lo que trae (NIF, número, fecha y total); el texto completa el resto.
        avisos = resultado.get("avisos", [])
        for k in ("total", "fecha", "nif", "numero"):
            if resultado.get(k) and qr.get(k) and resultado[k] != qr[k]:
                avisos.append(f"El QR y el texto no coinciden en «{k}»: se usa el del QR.")
        resultado = {**resultado, **{k: v for k, v in qr.items() if v}, "avisos": avisos,
                     "fuente": "QR de VERI*FACTU" + (" y texto del PDF" if resultado.get("fuente") else "")}
    return resultado or None


# --- Utilidades --------------------------------------------------------------------------------------

def _importe(texto: str | None) -> D | None:
    """«1.234,56», «1234.56», «1234,5» → Decimal."""
    if texto is None:
        return None
    t = str(texto).strip().replace("€", "").replace(" ", "")
    if not t:
        return None
    if "," in t and "." in t:
        t = t.replace(".", "").replace(",", ".") if t.rfind(",") > t.rfind(".") else t.replace(",", "")
    elif "," in t:
        t = t.replace(",", ".")
    try:
        return D(t)
    except InvalidOperation:
        return None


def _coma(x: D) -> str:
    return format(x.quantize(D("0.01")), "f").replace(".", ",")


def _pct(x) -> str:
    v = D(str(x)).normalize()
    return format(v, "f").replace(".", ",") if v != v.to_integral_value() else str(int(v))


def _fecha(texto: str | None) -> str | None:
    if not texto:
        return None
    texto = texto.strip()
    m = re.match(r"^(\d{4})-(\d{2})-(\d{2})", texto)
    if m:
        y, mo, d = map(int, m.groups())
    else:
        m = re.match(r"^(\d{1,2})[/.\-](\d{1,2})[/.\-](\d{2,4})$", texto)
        if not m:
            return None
        d, mo, y = map(int, m.groups())
        y += 2000 if y < 100 else 0
    try:
        return date(y, mo, d).isoformat()
    except ValueError:
        return None


def _lineas(tramos: list[tuple[D, D]]) -> str:
    return ";".join(f"{_coma(b)}:{_pct(p)}" for b, p in tramos)


# --- 1. XML: Facturae y UBL ---------------------------------------------------------------------------

def _local(e) -> str:
    return e.tag.rsplit("}", 1)[-1]


def _hijos(e, nombre):
    return [h for h in e.iter() if _local(h) == nombre]


def _texto(e, *ruta) -> str | None:
    """Primer texto siguiendo nombres locales (sin espacios de nombres)."""
    actuales = [e]
    for nombre in ruta:
        siguientes = []
        for a in actuales:
            siguientes += [h for h in a.iter() if _local(h) == nombre and h is not a]
        if not siguientes:
            return None
        actuales = siguientes
    t = actuales[0].text
    return t.strip() if t else None


def leer_xml(contenido: bytes) -> dict | None:
    """Factura electrónica en XML (Facturae o UBL). Lectura segura: sin entidades ni referencias externas."""
    try:
        raiz = ET.fromstring(contenido)
    except DefusedXmlException as exc:
        raise DatoInvalido("El XML trae definiciones internas que no se admiten por seguridad: "
                           "pide la factura en PDF o rellénala a mano.") from exc
    except ParseError:
        return None
    if _local(raiz) == "Facturae":
        return _facturae(raiz)
    if _local(raiz) == "Invoice" or _hijos(raiz, "LegalMonetaryTotal"):
        return _ubl(raiz)
    return None


def _facturae(raiz) -> dict:
    vendedor = next(iter(_hijos(raiz, "SellerParty")), raiz)
    nombre = _texto(vendedor, "CorporateName") or " ".join(
        x for x in (_texto(vendedor, "Name"), _texto(vendedor, "FirstSurname"), _texto(vendedor, "SecondSurname")) if x)
    factura = next(iter(_hijos(raiz, "Invoice")), raiz)
    tramos = []
    for tax in _hijos(next(iter(_hijos(factura, "TaxesOutputs")), factura), "Tax"):
        base = _importe(_texto(tax, "TaxableBase", "TotalAmount"))
        pct = _importe(_texto(tax, "TaxRate"))
        if base is not None and pct is not None:
            tramos.append((base, pct))
    retencion = None
    retenidos = _hijos(factura, "TaxesWithheld")
    if retenidos:
        retencion = _importe(_texto(retenidos[0], "TaxRate"))
    serie = _texto(factura, "InvoiceSeriesCode") or ""
    total = _importe(_texto(factura, "InvoiceTotal") or _texto(factura, "TotalExecutableAmount"))
    return _resultado("XML Facturae", nif=_texto(vendedor, "TaxIdentificationNumber"), nombre=nombre,
                      numero=f"{serie}{_texto(factura, 'InvoiceNumber') or ''}",
                      fecha=_fecha(_texto(factura, "IssueDate")), total=total, tramos=tramos, retencion=retencion,
                      concepto=_texto(factura, "ItemDescription"))


def _ubl(raiz) -> dict:
    proveedor = next(iter(_hijos(raiz, "AccountingSupplierParty")), raiz)
    nif = _texto(proveedor, "PartyTaxScheme", "CompanyID") or _texto(proveedor, "PartyLegalEntity", "CompanyID")
    nombre = _texto(proveedor, "RegistrationName") or _texto(proveedor, "PartyName", "Name")
    tramos = []
    for sub in _hijos(raiz, "TaxSubtotal"):
        base, pct = _importe(_texto(sub, "TaxableAmount")), _importe(_texto(sub, "Percent"))
        if base is not None and pct is not None:
            tramos.append((base, pct))
    numero = next((h.text.strip() for h in raiz if _local(h) == "ID" and h.text), None)
    fecha = next((h.text.strip() for h in raiz if _local(h) == "IssueDate" and h.text), None)
    return _resultado("XML UBL", nif=nif, nombre=nombre, numero=numero, fecha=_fecha(fecha),
                      total=_importe(_texto(raiz, "LegalMonetaryTotal", "PayableAmount")), tramos=tramos,
                      concepto=_texto(raiz, "InvoiceLine", "Item", "Name"))


def _resultado(fuente, *, nif=None, nombre=None, numero=None, fecha=None, total=None, tramos=(), retencion=None,
               concepto=None) -> dict:
    r: dict = {"fuente": fuente, "avisos": []}
    if nif:
        n = nifmod.normalizar(nif)
        n = n[2:] if len(n) > 9 and n[:2].isalpha() and n[:2] == "ES" else n
        r["nif"] = n
    if nombre:
        r["nombre"] = nombre.strip()
    if numero:
        r["numero"] = numero.strip()
    if fecha:
        r["fecha"] = fecha
    if total is not None:
        r["total"] = _coma(total)
    tramos = [(b, p) for b, p in tramos if b]
    if len(tramos) > 1:
        r["lineas"] = _lineas(tramos)
    if tramos:
        r["iva_pct"] = _pct(tramos[0][1])
    if retencion:
        r["ret_pct"] = _pct(retencion)
    if concepto:
        r["concepto"] = concepto.strip()[:120]
    return r


# --- 2. QR de VERI*FACTU --------------------------------------------------------------------------------

def _imagenes(ruta: Path):
    from PIL import Image

    if ruta.suffix.lower() == ".pdf":
        import pypdfium2 as pdfium

        pdf = pdfium.PdfDocument(str(ruta))
        try:
            for i in range(min(len(pdf), 3)):           # el QR va en la primera página; por si acaso, 3
                yield pdf[i].render(scale=3).to_pil()
        finally:
            pdf.close()
    else:
        yield Image.open(ruta)


def leer_qr(ruta: Path) -> dict | None:
    try:
        import zxingcpp
    except ImportError:
        return None
    try:
        for img in _imagenes(Path(ruta)):
            for codigo in zxingcpp.read_barcodes(img.convert("RGB")):
                datos = interpretar_qr(codigo.text)
                if datos:
                    return datos
    except Exception:
        return None
    return None


def interpretar_qr(texto: str) -> dict | None:
    """URL del QR de VERI*FACTU: …/ValidarQR?nif=…&numserie=…&fecha=dd-mm-aaaa&importe=…"""
    if "ValidarQR" not in (texto or "") or not ("agenciatributaria" in texto or "aeat.es" in texto):
        return None
    q = {k.lower(): v[0] for k, v in parse_qs(urlparse(texto).query).items()}
    total = _importe(q.get("importe"))
    r = _resultado("QR de VERI*FACTU", nif=q.get("nif"), numero=q.get("numserie"), fecha=_fecha(q.get("fecha")),
                   total=total)
    r["verifactu"] = texto
    return r


# --- 3. Texto del PDF -------------------------------------------------------------------------------------

_NIF = re.compile(r"\b(?:ES)?([A-HJ-NP-SUVW][-\s.]?\d{7}[-\s.]?[0-9A-J]|\d{8}[-\s.]?[A-Z]|[XYZ][-\s.]?\d{7}[-\s.]?[A-Z])\b")
_FECHA = re.compile(r"\b(\d{1,2}[/.\-]\d{1,2}[/.\-](?:\d{4}|\d{2}))\b")
_IMPORTE = r"(\d{1,3}(?:\.\d{3})*,\d{2}|\d+[.,]\d{2})"
_NUMERO = re.compile(r"(?:n[ºo°.]?\s*(?:de\s+)?factura|factura\s*(?:no\.|n[^\w\s]{0,3}|número|num\.?)?|fra\.?\s*n?[ºo°.]?|invoice\s*(?:no\.?|number)?)"
                     r"\s*[:#]?\s*([A-Z0-9][A-Z0-9/_\-.]{1,24})", re.I)


def leer_texto_pdf(ruta: Path, nif_propio: str | None = None) -> dict | None:
    try:
        from pypdf import PdfReader

        texto = "\n".join((p.extract_text() or "") for p in PdfReader(str(ruta)).pages[:3])
    except Exception:
        return None
    if len(texto.strip()) < 20:
        return None       # PDF escaneado (solo imagen): sin texto que leer
    return interpretar_texto(texto, nif_propio)


def interpretar_texto(texto: str, nif_propio: str | None = None) -> dict | None:
    avisos = []
    # NIF del proveedor: el primero válido que no sea el nuestro.
    nifs = []
    for m in _NIF.finditer(texto.upper()):
        n = nifmod.normalizar(m.group(1))
        if nifmod.es_valido(n) and n != nif_propio and n not in nifs:
            nifs.append(n)
    # Fecha: la que va junto a «fecha» o, si no, la primera.
    fecha = None
    for linea in texto.splitlines():
        if re.search(r"fecha", linea, re.I) and _FECHA.search(linea):
            fecha = _fecha(_FECHA.search(linea).group(1))
            if fecha:
                break
    if not fecha and _FECHA.search(texto):
        fecha = _fecha(_FECHA.search(texto).group(1))
    numero = None
    for m in _NUMERO.finditer(texto):
        candidato = m.group(1).strip(".-")
        if re.search(r"\d", candidato) and not _FECHA.fullmatch(candidato):
            numero = candidato
            break
    # Importes: el que va justo detrás de cada palabra clave (vale para tablas y para todo en una línea).
    def detras(patron: str) -> list[D]:
        return [v for v in (_importe(m.group(1)) for m in
                            re.finditer(patron + r"[^\d\n]{0,40}?" + _IMPORTE, texto, re.I)) if v is not None]

    total = max(detras(r"(?<!sub)(?<!sub )total(?!\s*(?:base|iva))"), default=None)
    bases = detras(r"base(?:\s+imponible)?")
    tipos = [D(m.group(1)) for m in re.finditer(r"i\.?v\.?a\.?[^\d\n]{0,12}?\b(21|10|4|0)(?:[.,]0+)?\s*%", texto, re.I)]
    iva_pct = tipos[0] if tipos else None
    m = re.search(r"(?:retenci[oó]n|i\.?r\.?p\.?f\.?)[^\d\n]{0,15}?(\d{1,2})(?:[.,]0+)?\s*%", texto, re.I)
    ret = D(m.group(1)) if m else None
    if total and bases and iva_pct is not None:
        base = max(b for b in bases if b)
        esperado = (base * (1 + iva_pct / 100 - (ret or D(0)) / 100)).quantize(D("0.01"))
        if abs(esperado - total) > D("0.05"):
            avisos.append(f"La base ({_coma(base)}) con el IVA no da el total ({_coma(total)}): revisa los importes.")
    if not (nifs or total or numero):
        return None
    if len(nifs) > 1:
        avisos.append("Hay varios NIF en el documento: comprueba el del proveedor.")
    r = _resultado("texto del PDF", nif=nifs[0] if nifs else None, numero=numero, fecha=fecha, total=total,
                   tramos=[(max(b for b in bases if b), iva_pct)] if bases and iva_pct is not None else [],
                   retencion=ret)
    r["avisos"] = avisos
    if iva_pct is not None:
        r["iva_pct"] = _pct(iva_pct)
    ibanes = ibanes_del_texto(texto)
    if ibanes:
        r["ibanes"] = ibanes
    return r


def ibanes_del_texto(texto: str) -> list[str]:
    """IBAN válidos que aparecen en el texto (P8: para avisar si la cuenta de una factura no es la del proveedor)."""
    from .remesas import validar_iban
    from .terceros import DatoInvalido

    encontrados = []
    for m in re.finditer(r"\b([A-Z]{2}\d{2}(?:[ \-]?[A-Z0-9]{4}){4,7}(?:[ \-]?[A-Z0-9]{1,4})?)\b", texto.upper()):
        try:
            iban = validar_iban(m.group(1).replace("-", ""))
        except DatoInvalido:
            continue
        if iban not in encontrados:
            encontrados.append(iban)
    return encontrados
