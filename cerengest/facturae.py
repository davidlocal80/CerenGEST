"""Facturae para administraciones (P14), y desde P23 también de las facturas que expide CerenGEST.

Una factura expedida por CerenGEST (P23) se pasa a Facturae sin más: este archivo es la factura electrónica original,
con los datos de lo expedido, y no hace falta ningún PDF ni QR (`generar_original`). Lo que sigue es para las
anteriores, expedidas en la aplicación de la AEAT. Cuando una administración exige factura electrónica, aquí se pasa a formato
Facturae una factura que **ya está expedida** en la aplicación VERI*FACTU de la AEAT y apuntada como «Factura
emitida». No es una factura nueva: mismo emisor, destinatario, serie, número, fecha, bases, tipos, cuotas,
retención y total. No se crea registro de facturación, numeración, huella ni QR, y no se envía nada a nadie: el
archivo se deja en una carpeta y la persona lo firma (fuera, con AutoFirma) y lo sube a FACe. El PDF de la AEAT
sigue siendo el original y se guarda al lado.
"""

from __future__ import annotations

import json
import re
from decimal import ROUND_HALF_UP, Decimal
from functools import lru_cache
from pathlib import Path

from .bd import ahora, transaccion
from .terceros import DatoInvalido

# Centros administrativos que pide FACe (Orden HAP/1074/2014, anexo I): código del rol dentro del Facturae, casilla
# de la ficha del cliente, nombre y si es obligatorio. El código de cada uno es el de la unidad en el directorio DIR3.
CENTROS = (
    ("01", "dir3_contable", "Oficina contable", True),
    ("02", "dir3_gestor", "Órgano gestor", True),
    ("03", "dir3_tramitadora", "Unidad tramitadora", True),
    ("04", "dir3_proponente", "Órgano proponente", False),
)
_DIR3 = re.compile(r"[A-Z][A-Z0-9]{8}")


def _dir3(valor: str | None, nombre: str, campo: str, obligatorio: bool) -> str | None:
    codigo = re.sub(r"\s+", "", valor or "").upper()
    if not codigo:
        if obligatorio:
            raise DatoInvalido(f"Falta el código DIR3 de: {nombre.lower()}.", campo=campo)
        return None
    if not _DIR3.fullmatch(codigo):
        raise DatoInvalido(f"{nombre}: un código DIR3 son 9 letras y cifras y empieza por letra (L01234567).",
                           campo=campo)
    return codigo


def cambiar_administracion(con, id_tercero: str, es_administracion: bool, codigos: dict) -> None:
    """Marca al cliente como administración pública y guarda sus códigos DIR3. Sin la marca, los quita."""
    valores = {campo: None for _, campo, _, _ in CENTROS}
    if es_administracion:
        for _, campo, nombre, obligatorio in CENTROS:
            valores[campo] = _dir3(codigos.get(campo), nombre, campo, obligatorio)
    with transaccion(con):
        cur = con.execute(
            "UPDATE terceros SET es_administracion = ?, dir3_contable = ?, dir3_gestor = ?, dir3_tramitadora = ?,"
            " dir3_proponente = ?, modificado = ? WHERE id = ?",
            (1 if es_administracion else 0, valores["dir3_contable"], valores["dir3_gestor"],
             valores["dir3_tramitadora"], valores["dir3_proponente"], ahora(), id_tercero))
        if cur.rowcount == 0:
            raise DatoInvalido("No existe ese cliente.")


# --- La factura apuntada: qué se pasa a Facturae y qué lo impide -------------------------------------------------

NS = "http://www.facturae.gob.es/formato/Versiones/Facturaev3_2_2.xml"
VERSION = "3.2.2"                      # la que admite FACe (3.2, 3.2.1 y 3.2.2) y la última publicada
ESQUEMAS = Path(__file__).parent / "referencias" / "facturae"
LEYENDA = ("Factura expedida con la aplicación VERI*FACTU de la Agencia Tributaria, cuyo PDF es el original. "
           "Este archivo reproduce sus datos en formato Facturae: no es otra factura.")
LEYENDA_ORIGINAL = "Factura expedida por el emisor con su propio programa. Huella de su registro de facturación: {}."


def partir_referencia(referencia: str) -> tuple[str, str]:
    """«F26_001» → («F26_», «001»): el número son las cifras del final y la serie, lo de delante."""
    referencia = (referencia or "").strip()
    numero = re.search(r"\d*$", referencia).group()
    return referencia[:len(referencia) - len(numero)], numero


def casar_numero(apuntada: str, de_la_aeat: str) -> tuple[str, str]:
    """Serie y número tal como los escribe la AEAT, si son los de la factura apuntada.

    La AEAT da la serie y el número seguidos («F26_00000001») y aquí la factura se apunta como «F26_001»: es la
    misma si la serie coincide (sin contar guiones ni mayúsculas) y el número es el mismo, con ceros delante o sin
    ellos. Si no, no es esa factura y no se genera nada.
    """
    de_la_aeat = (de_la_aeat or "").strip()
    serie, numero = partir_referencia(apuntada)
    letras = re.sub(r"[^0-9A-Za-z]", "", serie).upper()
    i = vistas = 0
    while i < len(de_la_aeat) and vistas < len(letras):
        if de_la_aeat[i].isalnum():
            if de_la_aeat[i].upper() != letras[vistas]:
                break
            vistas += 1
        i += 1
    while i < len(de_la_aeat) and not de_la_aeat[i].isalnum():
        i += 1
    resto = de_la_aeat[i:]
    if vistas < len(letras) or not numero or not resto.isdigit() or int(resto) != int(numero):
        raise DatoInvalido(f"El PDF es de la factura «{de_la_aeat}» y la apuntada es la «{apuntada}»: no es la misma.")
    return de_la_aeat[:i], resto


def _emisor(meta: dict) -> dict:
    return {"nombre": (meta.get("nombre") or "").strip(), "nif": (meta.get("nif") or "").strip(),
            "tipo": meta.get("tipo") or "", "direccion": (meta.get("direccion") or "").strip(),
            "cp": (meta.get("cp") or "").strip(), "municipio": (meta.get("municipio") or "").strip(),
            "provincia": (meta.get("provincia") or "").strip(),
            "iban": re.sub(r"\s+", "", meta.get("iban") or "").upper()}


def revisar(con, id_operacion: str) -> dict:
    """Lo que llevaría el Facturae de una factura emitida ya apuntada y, en `problemas`, lo que impide generarlo.

    Todo sale de lo apuntado (la operación, su asiento y su línea de IVA), de la ficha del cliente y de los datos del
    estudio: aquí no se escribe ningún dato de la factura. Si algo no cuadra con lo apuntado, no se genera.
    """
    from . import proformas
    from .operaciones.calculo import _pct, _r

    op = con.execute(
        """SELECT o.*, e.codigo AS expediente FROM operaciones o LEFT JOIN expedientes e ON e.id = o.expediente_id
           WHERE o.id = ? AND o.tipo = 'factura_emitida' AND o.estado = 'activa'""", (id_operacion,)).fetchone()
    if op is None:
        raise DatoInvalido("Solo se pasa a Facturae una factura emitida que esté apuntada.")
    datos = json.loads(op["datos"] or "{}")
    problemas: list[str] = []

    # Importes: los del asiento y los de la línea de IVA, que son los que van a los libros y a los modelos.
    iva = con.execute("SELECT base_cent, pct, cuota_cent FROM iva_lineas WHERE operacion_id = ? AND lado = 'repercutido'",
                      (op["id"],)).fetchall()

    def del_asiento(cuenta: str, lado: str) -> int:
        return con.execute(f"SELECT COALESCE(SUM({lado}_cent), 0) FROM apuntes WHERE asiento_id = ? AND cuenta LIKE ?",
                           (op["asiento_id"], cuenta + "%")).fetchone()[0]

    base = iva[0]["base_cent"] if iva else 0
    tipo_iva = Decimal(iva[0]["pct"].replace(",", ".")) if iva else Decimal(0)
    cuota = iva[0]["cuota_cent"] if iva else 0
    retencion = del_asiento("473", "debe")
    tipo_ret = _pct(datos.get("ret_pct"), "La retención") * 100
    if len(iva) != 1:
        problemas.append("La factura no tiene una única línea de IVA apuntada.")
    elif not tipo_iva or not cuota:
        problemas.append("Es una factura sin IVA (exenta o al 0 %): de momento no se pasa a Facturae.")
    if del_asiento("4400", "haber"):
        problemas.append("Lleva suplidos: de momento no se pasa a Facturae una factura con suplidos.")
    elif iva and (cuota != _r(base * tipo_iva / 100) or retencion != _r(base * tipo_ret / 100)
                  or op["importe_cent"] != base + cuota - retencion):
        problemas.append("Los importes apuntados no cuadran entre sí (base, IVA, retención y total): revisa el apunte.")
    if con.execute("SELECT 1 FROM operaciones WHERE tipo = 'rectificativa_emitida' AND estado = 'activa'"
                   " AND json_extract(datos, '$.original') = ?", (op["id"],)).fetchone():
        problemas.append("Tiene una factura rectificativa: de momento no se pasa a Facturae.")
    if con.execute("SELECT 1 FROM operaciones WHERE tipo = 'aplicar_anticipo' AND estado = 'activa' AND vinculo_id = ?",
                   (op["id"],)).fetchone():
        problemas.append("Se cobró en parte antes de emitirla (anticipo de la proforma): de momento no se pasa a "
                         "Facturae.")
    serie, numero = partir_referencia(op["referencia"])
    # P23: la expidió CerenGEST (no hace falta el PDF de la AEAT: este archivo es el original)
    expedida = con.execute("""SELECT f.id, r.huella FROM facturas_expedidas f JOIN registros_facturacion r
                              ON r.factura_id = f.id AND r.tipo = 'alta' WHERE f.operacion_id = ?""",
                           (op["id"],)).fetchone()
    if not numero:
        problemas.append(f"El número apuntado («{op['referencia'] or ''}») no acaba en cifras.")

    # Destinatario: una administración española, con sus códigos DIR3 y su dirección.
    t = con.execute("SELECT * FROM terceros WHERE id = ?", (op["tercero_id"],)).fetchone() if op["tercero_id"] else None
    cliente = {"id": t["id"] if t else None, "nombre": t["nombre"] if t else "", "nif": (t["nif"] or "") if t else "",
               "direccion": (t["direccion"] or "").strip() if t else "", "cp": (t["cp"] or "").strip() if t else "",
               "municipio": (t["municipio"] or "").strip() if t else "",
               "provincia": (t["provincia"] or "").strip() if t else "",
               "persona": "F" if t and t["tipo_persona"] == "fisica" else "J"}
    centros = [(rol, t[campo], nombre) for rol, campo, nombre, _ in CENTROS if t and t[campo]]
    if t is None:
        problemas.append("La factura no tiene cliente.")
    else:
        if not t["es_administracion"] or len([c for c in centros if c[0] in ("01", "02", "03")]) < 3:
            problemas.append("El cliente no está marcado como administración pública con sus códigos DIR3 (en su "
                             "ficha).")
        if (t["pais"] or "ES") != "ES":
            problemas.append("El cliente no es español: de momento solo se hace para administraciones españolas.")
        falta = [n for n, v in (("NIF", cliente["nif"]), ("dirección", cliente["direccion"]),
                                ("código postal", cliente["cp"]), ("población", cliente["municipio"]),
                                ("provincia", cliente["provincia"])) if not v]
        if falta:
            problemas.append(f"Al cliente le falta: {', '.join(falta)}.")
        elif not re.fullmatch(r"\d{5}", cliente["cp"]):
            problemas.append("El código postal del cliente no tiene 5 cifras.")

    # Emisor: los datos del estudio, que son los de «Mis datos» en la AEAT.
    emisor = _emisor(dict(con.execute("SELECT clave, valor FROM metadatos").fetchall()))
    if emisor["tipo"] == "persona_fisica":
        problemas.append("Esta entidad es una persona física: de momento solo se hace para la comunidad de bienes.")
    falta = [n for n, k in (("nombre", "nombre"), ("NIF", "nif"), ("dirección", "direccion"), ("código postal", "cp"),
                            ("población", "municipio"), ("provincia", "provincia"),
                            ("IBAN para cobrar", "iban")) if not emisor[k]]
    if falta:
        problemas.append(f"A los datos del estudio les falta: {', '.join(falta)} (Configuración → Datos del estudio).")
    elif not re.fullmatch(r"\d{5}", emisor["cp"]):
        problemas.append("El código postal del estudio no tiene 5 cifras.")

    # Líneas: las de la proforma a la que sustituyó la factura, si suman su base; si no, una con el concepto.
    concepto = (datos.get("concepto") or "").strip() or op["concepto"].split(" · ", 1)[-1]
    lineas = [{"descripcion": concepto, "base_cent": base}]
    pro = con.execute("SELECT * FROM proformas WHERE factura_op_id = ?", (op["id"],)).fetchone()
    if pro is not None:
        de_proforma = [{"descripcion": l["descripcion"], "base_cent": l["base_cent"]} for l in proformas.lineas_de(pro)]
        if sum(l["base_cent"] for l in de_proforma) == base and all(l["base_cent"] > 0 for l in de_proforma):
            lineas = de_proforma
    return {"id": op["id"], "referencia": op["referencia"] or "", "serie": serie, "numero": numero,
            "fecha": op["fecha"], "vencimiento": datos.get("vencimiento") or op["fecha"], "concepto": concepto,
            "expediente_id": op["expediente_id"], "expediente": op["expediente"],
            "base_cent": base, "iva_pct": tipo_iva, "iva_cent": cuota, "ret_pct": tipo_ret, "ret_cent": retencion,
            "total_cent": op["importe_cent"], "lineas": lineas, "cliente": cliente, "centros": centros,
            "emisor": emisor, "problemas": problemas,
            "expedida": expedida["id"] if expedida else None, "huella": expedida["huella"] if expedida else None}


# --- El archivo ---------------------------------------------------------------------------------------------------

def _imp(cent: int) -> str:
    return format(Decimal(cent) / 100, ".2f")


def _tipo(pct: Decimal) -> str:
    return format(pct.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP), "f")


def _repartir(total: int, partes: list[int]) -> list[int]:
    """Reparte `total` en proporción a `partes`; la última se lleva el redondeo, para que la suma sea exacta."""
    suma = sum(partes)
    salida = [int((Decimal(total) * p / suma).quantize(Decimal(1), rounding=ROUND_HALF_UP)) for p in partes[:-1]]
    return salida + [total - sum(salida)]


def construir(con, id_operacion: str, serie: str, numero: str) -> bytes:
    """El XML Facturae de la factura apuntada, con la serie y el número tal como los escribe la AEAT.

    Sin firmar: CerenGEST no firma. Se comprueba contra el esquema oficial antes de devolverlo.
    """
    from lxml import etree

    f = revisar(con, id_operacion)
    if f["problemas"]:
        raise DatoInvalido(f["problemas"][0])
    if (serie, numero) != casar_numero(f["referencia"], serie + numero):
        raise DatoInvalido("La serie y el número no son los de la factura apuntada.")

    def nodo(padre, nombre: str, texto: str | None = None):
        hijo = etree.SubElement(padre, nombre)
        if texto is not None:
            hijo.text = texto
        return hijo

    def direccion(padre, d: dict) -> None:
        a = nodo(padre, "AddressInSpain")
        nodo(a, "Address", d["direccion"][:80])
        nodo(a, "PostCode", d["cp"])
        nodo(a, "Town", d["municipio"][:50])
        nodo(a, "Province", d["provincia"][:20])
        nodo(a, "CountryCode", "ESP")

    def impuesto(padre, codigo: str, pct: Decimal, base: int, cuota: int) -> None:
        tax = nodo(padre, "Tax")
        nodo(tax, "TaxTypeCode", codigo)
        nodo(tax, "TaxRate", _tipo(pct))
        nodo(nodo(tax, "TaxableBase"), "TotalAmount", _imp(base))
        nodo(nodo(tax, "TaxAmount"), "TotalAmount", _imp(cuota))

    total = _imp(f["total_cent"])
    raiz = etree.Element(f"{{{NS}}}Facturae", nsmap={"fe": NS})
    cabecera = nodo(raiz, "FileHeader")
    nodo(cabecera, "SchemaVersion", VERSION)
    nodo(cabecera, "Modality", "I")                         # una sola factura
    nodo(cabecera, "InvoiceIssuerType", "EM")               # la presenta su emisor
    lote = nodo(cabecera, "Batch")
    nodo(lote, "BatchIdentifier", (f["emisor"]["nif"] + numero + serie)[:70])
    nodo(lote, "InvoicesCount", "1")
    for nombre in ("TotalInvoicesAmount", "TotalOutstandingAmount", "TotalExecutableAmount"):
        nodo(nodo(lote, nombre), "TotalAmount", total)
    nodo(lote, "InvoiceCurrencyCode", "EUR")

    partes = nodo(raiz, "Parties")
    vendedor = nodo(partes, "SellerParty")
    fiscal = nodo(vendedor, "TaxIdentification")
    nodo(fiscal, "PersonTypeCode", "J")
    nodo(fiscal, "ResidenceTypeCode", "R")
    nodo(fiscal, "TaxIdentificationNumber", f["emisor"]["nif"])
    entidad = nodo(vendedor, "LegalEntity")
    nodo(entidad, "CorporateName", f["emisor"]["nombre"][:80])
    direccion(entidad, f["emisor"])

    comprador = nodo(partes, "BuyerParty")
    fiscal = nodo(comprador, "TaxIdentification")
    nodo(fiscal, "PersonTypeCode", f["cliente"]["persona"])
    nodo(fiscal, "ResidenceTypeCode", "R")
    nodo(fiscal, "TaxIdentificationNumber", f["cliente"]["nif"])
    centros = nodo(comprador, "AdministrativeCentres")
    for rol, codigo, nombre in f["centros"]:
        centro = nodo(centros, "AdministrativeCentre")
        nodo(centro, "CentreCode", codigo)
        nodo(centro, "RoleTypeCode", rol)
        nodo(centro, "Name", nombre)
        direccion(centro, f["cliente"])
    if f["cliente"]["persona"] == "J":
        entidad = nodo(comprador, "LegalEntity")
        nodo(entidad, "CorporateName", f["cliente"]["nombre"][:80])
    else:                                                   # no debería darse en una administración
        entidad = nodo(comprador, "Individual")
        nombre, _, apellidos = f["cliente"]["nombre"].partition(" ")
        nodo(entidad, "Name", nombre[:40])
        nodo(entidad, "FirstSurname", (apellidos or nombre)[:40])
    direccion(entidad, f["cliente"])

    factura = nodo(nodo(raiz, "Invoices"), "Invoice")
    cab = nodo(factura, "InvoiceHeader")
    nodo(cab, "InvoiceNumber", numero)
    if serie:
        nodo(cab, "InvoiceSeriesCode", serie)
    nodo(cab, "InvoiceDocumentType", "FC")                  # factura completa
    nodo(cab, "InvoiceClass", "OO")                         # original
    emision = nodo(factura, "InvoiceIssueData")
    nodo(emision, "IssueDate", f["fecha"])
    nodo(emision, "InvoiceCurrencyCode", "EUR")
    nodo(emision, "TaxCurrencyCode", "EUR")
    nodo(emision, "LanguageName", "es")
    nodo(emision, "InvoiceDescription", f["concepto"][:2500])
    impuesto(nodo(factura, "TaxesOutputs"), "01", f["iva_pct"], f["base_cent"], f["iva_cent"])
    if f["ret_cent"]:
        impuesto(nodo(factura, "TaxesWithheld"), "04", f["ret_pct"], f["base_cent"], f["ret_cent"])
    totales = nodo(factura, "InvoiceTotals")
    nodo(totales, "TotalGrossAmount", _imp(f["base_cent"]))
    nodo(totales, "TotalGrossAmountBeforeTaxes", _imp(f["base_cent"]))
    nodo(totales, "TotalTaxOutputs", _imp(f["iva_cent"]))
    nodo(totales, "TotalTaxesWithheld", _imp(f["ret_cent"]))
    nodo(totales, "InvoiceTotal", total)
    nodo(totales, "TotalOutstandingAmount", total)
    nodo(totales, "TotalExecutableAmount", total)

    bases = [l["base_cent"] for l in f["lineas"]]
    cuotas, retenciones = _repartir(f["iva_cent"], bases), _repartir(f["ret_cent"], bases)
    conceptos = nodo(factura, "Items")
    for linea, cuota, retencion in zip(f["lineas"], cuotas, retenciones):
        item = nodo(conceptos, "InvoiceLine")
        nodo(item, "ItemDescription", linea["descripcion"][:2500])
        nodo(item, "Quantity", "1.0")
        nodo(item, "UnitOfMeasure", "01")                   # unidades
        nodo(item, "UnitPriceWithoutTax", _imp(linea["base_cent"]))
        nodo(item, "TotalCost", _imp(linea["base_cent"]))
        nodo(item, "GrossAmount", _imp(linea["base_cent"]))
        if f["ret_cent"]:
            impuesto(nodo(item, "TaxesWithheld"), "04", f["ret_pct"], linea["base_cent"], retencion)
        impuesto(nodo(item, "TaxesOutputs"), "01", f["iva_pct"], linea["base_cent"], cuota)

    plazo = nodo(nodo(factura, "PaymentDetails"), "Installment")
    nodo(plazo, "InstallmentDueDate", f["vencimiento"])
    nodo(plazo, "InstallmentAmount", total)
    nodo(plazo, "PaymentMeans", "04")                       # transferencia
    nodo(nodo(plazo, "AccountToBeCredited"), "IBAN", f["emisor"]["iban"])
    leyenda = LEYENDA_ORIGINAL.format(f["huella"]) if f["expedida"] else LEYENDA
    nodo(nodo(factura, "AdditionalData"), "InvoiceAdditionalInformation", leyenda)

    xml = etree.tostring(raiz, xml_declaration=True, encoding="UTF-8", pretty_print=True)
    validar(xml)
    return xml


@lru_cache(maxsize=1)
def _esquema():
    """El esquema oficial de Facturae 3.2.2, sin salir a la red: el de la firma que importa se lee del disco."""
    from lxml import etree

    class _Local(etree.Resolver):
        def resolve(self, url, id_publico, contexto):
            if url.endswith("xmldsig-core-schema.xsd"):
                return self.resolve_filename(str(ESQUEMAS / "xmldsig-core-schema.xsd"), contexto)
            return None                                     # lo demás, como siempre (y sin red: no_network)

    analizador = etree.XMLParser(no_network=True, load_dtd=False)
    analizador.resolvers.add(_Local())
    return etree.XMLSchema(etree.parse(str(ESQUEMAS / "Facturaev3_2_2.xsd"), analizador))


def validar(xml: bytes) -> None:
    """Comprueba el archivo contra el esquema oficial (referencias/facturae/Facturaev3_2_2.xsd)."""
    from lxml import etree

    esquema = _esquema()
    doc = etree.fromstring(xml, parser=etree.XMLParser(resolve_entities=False, no_network=True))
    if not esquema.validate(doc):
        raise RuntimeError(f"El archivo Facturae no cumple el esquema oficial: {esquema.error_log.last_error}")


# --- Generar: comprobar con el PDF de la AEAT y dejar los dos archivos juntos ---------------------------------------

SUBCARPETA_EXPEDIENTE = "Facturas"        # dentro de la carpeta del expediente
SUBCARPETA_EXPORTACIONES = "Facturae"     # dentro de la de exportaciones, si la factura no tiene expediente
TAMANO_MAXIMO_PDF = 20 * 1024 * 1024
# Estados del seguimiento, que se anota a mano: «generada» y «subida» son de aquí; los demás, los del portal de FACe.
ESTADOS = {
    "generada": "Generada, sin subir", "subida": "Subida a FACe", "registrada": "Registrada",
    "registrada_rcf": "Registrada en el registro contable", "en_tramite": "En trámite", "pagada": "Pagada",
    "rechazada": "Rechazada", "anulacion_solicitada": "Anulación solicitada", "anulada": "Anulada",
}


def registro(con, id_operacion: str):
    """Lo anotado del Facturae de esa factura (archivos y seguimiento en FACe), o None si no se ha generado."""
    return con.execute("SELECT * FROM facturae WHERE operacion_id = ?", (id_operacion,)).fetchone()


def carpeta_de(con, factura: dict, carpeta_expedientes, carpeta_exportaciones) -> Path:
    """Dónde se dejan el Facturae y el PDF de la AEAT: en la carpeta del expediente o, si no tiene, en exportaciones."""
    from . import archivo

    if factura["expediente_id"] and carpeta_expedientes:
        return archivo.carpeta_de(con, factura["expediente_id"], carpeta_expedientes) / SUBCARPETA_EXPEDIENTE
    if not carpeta_exportaciones:
        raise DatoInvalido("Este equipo no tiene carpeta de exportaciones (Configuración → Este equipo).")
    return Path(carpeta_exportaciones) / SUBCARPETA_EXPORTACIONES


def comprobar_pdf(factura: dict, ruta_pdf: Path) -> tuple[str, str]:
    """Compara el QR del PDF de la AEAT con lo apuntado. Devuelve la serie y el número como los escribe la AEAT.

    El QR de VERI*FACTU lleva el NIF del emisor, la serie y el número seguidos, la fecha de expedición y el importe
    total. Si algo no es lo apuntado, no es esta factura (o el apunte está mal) y no se genera nada.
    """
    from . import lector, nif as nifmod
    from .contabilidad import a_centimos

    qr = lector.leer_qr(ruta_pdf)
    if not qr:
        raise DatoInvalido("No se ha podido leer el código QR del PDF. Tiene que ser el PDF de la factura tal como lo "
                           "da la aplicación de la AEAT.", campo="pdf")
    if nifmod.normalizar(qr.get("nif") or "") != nifmod.normalizar(factura["emisor"]["nif"]):
        raise DatoInvalido(f"El PDF es de una factura de otro emisor (NIF {qr.get('nif') or 'sin leer'}).", campo="pdf")
    serie, numero = casar_numero(factura["referencia"], qr.get("numero") or "")
    if qr.get("fecha") != factura["fecha"]:
        raise DatoInvalido(f"El PDF dice que la factura se expidió el {_dia(qr.get('fecha'))} y está apuntada con fecha "
                           f"{_dia(factura['fecha'])}. La fecha buena es la de la AEAT: corrige el apunte.", campo="pdf")
    # El importe total de VERI*FACTU es base más IVA: la retención no lo baja. Se admite también el total a cobrar.
    total = a_centimos(qr["total"]) if qr.get("total") else None
    if total not in (factura["base_cent"] + factura["iva_cent"], factura["total_cent"]):
        raise DatoInvalido(f"El importe del PDF ({qr.get('total') or 'sin leer'} €) no es el de la factura apuntada "
                           f"({_imp(factura['base_cent'] + factura['iva_cent']).replace('.', ',')} € con IVA).",
                           campo="pdf")
    return serie, numero


def _dia(iso: str | None) -> str:
    return f"{iso[8:10]}/{iso[5:7]}/{iso[:4]}" if iso and len(iso) == 10 else "(sin leer)"


def generar(con, id_operacion: str, pdf: bytes, carpeta_expedientes, carpeta_exportaciones,
            usuario_id: str | None = None) -> dict:
    """Genera el Facturae de una factura emitida ya apuntada y lo deja, con el PDF de la AEAT, en su carpeta.

    Hace falta el PDF de la AEAT: es el original, y su QR dice qué factura es. Se puede repetir mientras no se haya
    anotado la subida a FACe (sale el mismo archivo). No firma ni envía nada.
    """
    import hashlib
    import tempfile

    from .bd import id_fijo, usuario_actual

    factura = revisar(con, id_operacion)
    if factura["problemas"]:
        raise DatoInvalido(factura["problemas"][0])
    if factura["expedida"]:
        raise DatoInvalido("Esta factura la expidió CerenGEST: su Facturae se genera sin el PDF de la AEAT.")
    anterior = registro(con, id_operacion)
    if anterior is not None and anterior["estado"] != "generada":
        raise DatoInvalido("Esta factura ya está anotada como subida a FACe: no se vuelve a generar.")
    if not pdf or not pdf.lstrip()[:5].startswith(b"%PDF"):
        raise DatoInvalido("Elige el PDF de la factura que da la aplicación de la AEAT.", campo="pdf")
    if len(pdf) > TAMANO_MAXIMO_PDF:
        raise DatoInvalido("Ese PDF es demasiado grande para ser una factura de la AEAT.", campo="pdf")
    with tempfile.TemporaryDirectory() as temporal:
        ruta = Path(temporal) / "factura.pdf"
        ruta.write_bytes(pdf)
        serie, numero = comprobar_pdf(factura, ruta)
    xml = construir(con, id_operacion, serie, numero)

    destino = carpeta_de(con, factura, carpeta_expedientes, carpeta_exportaciones)
    nombre = re.sub(r"[^0-9A-Za-z_-]", "_", serie + numero)
    archivo_xml, archivo_pdf = f"Facturae_{nombre}.xml", f"Factura_{nombre}_AEAT.pdf"
    destino.mkdir(parents=True, exist_ok=True)
    (destino / archivo_pdf).write_bytes(pdf)
    (destino / archivo_xml).write_bytes(xml)
    momento = ahora()
    with transaccion(con):
        con.execute(
            """INSERT INTO facturae (id, operacion_id, serie, numero, total_cent, archivo, pdf, pdf_sha256, estado,
                                     usuario_id, generado, modificado)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'generada', ?, ?, ?)
               ON CONFLICT(id) DO UPDATE SET serie = excluded.serie, numero = excluded.numero,
                   total_cent = excluded.total_cent, archivo = excluded.archivo, pdf = excluded.pdf,
                   pdf_sha256 = excluded.pdf_sha256, usuario_id = excluded.usuario_id, generado = excluded.generado,
                   modificado = excluded.modificado""",
            (id_fijo("facturae", id_operacion), id_operacion, serie, numero, factura["total_cent"], archivo_xml,
             archivo_pdf, hashlib.sha256(pdf).hexdigest(), usuario_id or usuario_actual.get(), momento, momento))
    return {"carpeta": destino, "archivo": archivo_xml, "pdf": archivo_pdf, "serie": serie, "numero": numero}


def generar_original(con, id_operacion: str, carpeta_expedientes, carpeta_exportaciones,
                     usuario_id: str | None = None) -> dict:
    """P23: el Facturae de una factura expedida por CerenGEST, que es su factura electrónica original. Con la serie y
    el número de lo expedido (F26_005: serie «F26_», número «005») y, en su texto adicional, la huella de su registro.
    Queda junto a su documento original (PDF), que se adjunta en FACe. No firma ni envía nada."""
    from .bd import id_fijo, usuario_actual

    factura = revisar(con, id_operacion)
    if factura["problemas"]:
        raise DatoInvalido(factura["problemas"][0])
    if not factura["expedida"]:
        raise DatoInvalido("Esta factura no la expidió CerenGEST: hace falta el PDF de la AEAT.")
    anterior = registro(con, id_operacion)
    if anterior is not None and anterior["estado"] != "generada":
        raise DatoInvalido("Esta factura ya está anotada como subida a FACe: no se vuelve a generar.")
    serie, numero = factura["serie"], factura["numero"]
    xml = construir(con, id_operacion, serie, numero)
    destino = carpeta_de(con, factura, carpeta_expedientes, carpeta_exportaciones)
    archivo_xml = "Facturae_" + re.sub(r"[^0-9A-Za-z_-]", "_", factura["referencia"]) + ".xml"
    destino.mkdir(parents=True, exist_ok=True)
    (destino / archivo_xml).write_bytes(xml)
    original = con.execute("SELECT archivo, sha256 FROM facturas_documentos WHERE factura_id = ? AND clase = 'original'",
                           (factura["expedida"],)).fetchone()
    momento = ahora()
    with transaccion(con):
        con.execute(
            """INSERT INTO facturae (id, operacion_id, serie, numero, total_cent, archivo, pdf, pdf_sha256, estado,
                                     usuario_id, generado, modificado)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'generada', ?, ?, ?)
               ON CONFLICT(id) DO UPDATE SET serie = excluded.serie, numero = excluded.numero,
                   total_cent = excluded.total_cent, archivo = excluded.archivo, pdf = excluded.pdf,
                   pdf_sha256 = excluded.pdf_sha256, usuario_id = excluded.usuario_id, generado = excluded.generado,
                   modificado = excluded.modificado""",
            (id_fijo("facturae", id_operacion), id_operacion, serie, numero, factura["total_cent"], archivo_xml,
             original["archivo"] if original else "", original["sha256"] if original else "",
             usuario_id or usuario_actual.get(), momento, momento))
    return {"carpeta": destino, "archivo": archivo_xml, "pdf": original["archivo"] if original else "",
            "serie": serie, "numero": numero}


# --- Seguimiento en FACe, anotado a mano ----------------------------------------------------------------------------

def anotar_seguimiento(con, id_operacion: str, estado: str, fecha_subida: str | None = None,
                       numero_registro: str | None = None, csv: str | None = None, nota: str | None = None) -> None:
    """Anota cómo va la factura en FACe: lo escribe la persona con lo que ve en el portal. Aquí no se consulta nada.

    Volver a «generada» (por ejemplo, tras un rechazo por un código DIR3 equivocado) quita la fecha y el registro y
    deja generar otra vez el archivo.
    """
    from datetime import date

    anotado = registro(con, id_operacion)
    if anotado is None:
        raise DatoInvalido("Antes hay que generar el Facturae de esa factura.")
    if estado not in ESTADOS:
        raise DatoInvalido("Elige el estado de la factura en FACe.", campo="estado")
    numero_registro, csv, nota = ((v or "").strip() or None for v in (numero_registro, csv, nota))
    if estado == "generada":
        fecha_subida = numero_registro = csv = None
    else:
        try:
            fecha_subida = date.fromisoformat((fecha_subida or "").strip()).isoformat()
        except ValueError as exc:
            raise DatoInvalido("Escribe la fecha en que se subió a FACe.", campo="fecha_subida") from exc
        if fecha_subida < anotado["generado"][:10]:
            raise DatoInvalido("La subida a FACe no puede ser anterior al día en que se generó el archivo.",
                               campo="fecha_subida")
        for valor, nombre, campo in ((numero_registro, "El número de registro", "registro"), (csv, "El CSV", "csv")):
            if valor and len(valor) > 80:
                raise DatoInvalido(f"{nombre} es demasiado largo.", campo=campo)
    if nota and len(nota) > 500:
        raise DatoInvalido("La nota es demasiado larga (500 letras como mucho).", campo="nota")
    with transaccion(con):
        con.execute("UPDATE facturae SET estado = ?, fecha_subida = ?, registro = ?, csv = ?, nota = ?, modificado = ?"
                    " WHERE operacion_id = ?",
                    (estado, fecha_subida, numero_registro, csv, nota, ahora(), id_operacion))
