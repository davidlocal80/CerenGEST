"""Registros de facturación de alta y de anulación, y el mensaje que los lleva a la AEAT.

Hecho en el prototipo de P21 y pasado al programa en P23: CerenGEST guarda con cada factura que expide su registro en
este formato oficial (sin enviarlo; el mensaje de envío solo lo usa el prototipo, `cerengest/verifactu`).

Sigue el diseño de registro de la Orden HAC/1177/2024 tal como lo concretan los esquemas oficiales de la AEAT
(versión 1.0, en `esquemas/`, con su origen en `esquemas/LEEME.md`). Todo se comprueba contra esos esquemas antes
de devolverlo. Los importes entran en céntimos enteros, como en todo CerenGEST, y salen con punto y dos decimales.

Aquí no se calcula la huella (eso es `huella.py`) ni se decide el encadenamiento (`cadena.py`): estas funciones
reciben el registro anterior y la huella ya hechos y solo escriben el XML.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal
from functools import lru_cache
from pathlib import Path

NS_SF = ("https://www2.agenciatributaria.gob.es/static_files/common/internet/dep/aplicaciones/es/aeat/tike/cont/ws/"
         "SuministroInformacion.xsd")
NS_LR = ("https://www2.agenciatributaria.gob.es/static_files/common/internet/dep/aplicaciones/es/aeat/tike/cont/ws/"
         "SuministroLR.xsd")
ESQUEMAS = Path(__file__).parent / "esquemas"
FIRMA_XML = Path(__file__).parents[1] / "referencias" / "facturae" / "xmldsig-core-schema.xsd"

VERSION_REGISTRO = "1.0"           # IDVersion: la única que admiten los esquemas
TIPO_HUELLA = "01"                 # SHA-256 (lista L12 del anexo de la orden)
TIPOS_FACTURA = ("F1", "F2", "F3", "R1", "R2", "R3", "R4", "R5")


@dataclass(frozen=True)
class Sistema:
    """El sistema informático que expide: lo que va en el bloque `SistemaInformatico` de cada registro.

    Con dos equipos que facturan sin conexión, cada uno es un sistema distinto: mismo código y productor, pero su
    propio número de instalación, que no se repite nunca (aclaraciones de la AEAT a desarrolladores, n.º 4).
    """
    productor_nombre: str
    productor_nif: str
    version: str
    instalacion: str
    nombre: str = "CerenGEST"
    codigo: str = "CG"                 # IdSistemaInformatico: dos caracteres, únicos por productor
    solo_verifactu: bool = True        # el prototipo no sabe funcionar en la modalidad sin envío
    varios_obligados: bool = False     # una base por entidad: cada entidad sería su propio sistema


@dataclass(frozen=True)
class LineaIva:
    """Una línea del desglose: base, tipo de IVA (en %) y cuota, en céntimos. Sujeta y no exenta (S1) o, con
    `exenta` (E1: art. 20 de la Ley del IVA…), exenta: sin tipo ni cuota."""
    base_cent: int
    tipo: Decimal
    cuota_cent: int
    exenta: str | None = None


@dataclass(frozen=True)
class Factura:
    """Lo que el registro de alta necesita de una factura completa (tipo F1 por defecto)."""
    emisor_nif: str
    emisor_nombre: str
    serie: str
    numero: str
    fecha: date
    descripcion: str
    destinatario_nombre: str
    destinatario_nif: str
    lineas: tuple[LineaIva, ...] = field(default_factory=tuple)
    tipo: str = "F1"
    # Rectificativas (P23): «I» por diferencias o «S» por sustitución; las facturas que rectifica, como
    # (NIF del emisor, serie y número, fecha); y, por sustitución, la base y la cuota de la factura rectificada.
    tipo_rectificativa: str | None = None
    rectificadas: tuple[tuple[str, str, date], ...] = ()
    importe_rectificacion: tuple[int, int] | None = None
    fecha_operacion: date | None = None        # si no es la de expedición (p. ej., el día del cobro anticipado)

    @property
    def num_serie(self) -> str:
        """Serie y número juntos, que es como los identifica la AEAT («NumSerieFactura»)."""
        return f"{self.serie}{self.numero}"

    @property
    def cuota_total_cent(self) -> int:
        return sum(l.cuota_cent for l in self.lineas)

    @property
    def importe_total_cent(self) -> int:
        """Base más IVA. La retención de IRPF no entra (aclaraciones a desarrolladores, n.º 20)."""
        return sum(l.base_cent + l.cuota_cent for l in self.lineas)


@dataclass(frozen=True)
class Anterior:
    """El registro anterior de la cadena: identificación de su factura y su huella."""
    emisor_nif: str
    num_serie: str
    fecha: str                         # tal como va en el XML: DD-MM-AAAA
    huella: str


# --- Formatos -----------------------------------------------------------------------------------------------------

def importe(cent: int) -> str:
    """Céntimos → «1210.00» (punto decimal, dos decimales, signo si es negativo)."""
    signo = "-" if cent < 0 else ""
    return f"{signo}{abs(cent) // 100}.{abs(cent) % 100:02d}"


def tipo(pct: Decimal) -> str:
    return format(Decimal(pct).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP), "f")


def fecha(d: date) -> str:
    return d.strftime("%d-%m-%Y")


def fecha_hora(momento: datetime) -> str:
    """Fecha, hora y huso de generación del registro: «2026-11-23T19:20:30+01:00»."""
    if momento.tzinfo is None:
        raise ValueError("La hora de generación del registro tiene que llevar su huso horario.")
    return momento.replace(microsecond=0).isoformat()


def comprobar(f: Factura) -> None:
    """Lo que el esquema no mira y la AEAT sí: importes que cuadran, número solo de cifras, NIF de 9 caracteres."""
    if f.tipo not in TIPOS_FACTURA:
        raise ValueError(f"Tipo de factura desconocido: {f.tipo}.")
    if not f.lineas or len(f.lineas) > 12:
        raise ValueError("La factura tiene que llevar entre 1 y 12 líneas de IVA.")
    rectificativa = f.tipo.startswith("R")
    if rectificativa != bool(f.tipo_rectificativa) or (f.tipo_rectificativa or "I") not in ("I", "S"):
        raise ValueError("Una rectificativa lleva su forma (I o S); una factura ordinaria, no.")
    if rectificativa and not f.rectificadas:
        raise ValueError("La rectificativa tiene que decir qué factura rectifica.")
    if (f.tipo_rectificativa == "S") != (f.importe_rectificacion is not None):
        raise ValueError("Por sustitución, la rectificativa lleva la base y la cuota de la factura rectificada.")
    if not f.numero.isdigit():
        raise ValueError("El número de factura son solo cifras; lo demás va en la serie.")
    if len(f.num_serie) > 60:
        raise ValueError("Serie y número no pueden pasar de 60 caracteres.")
    for nif in (f.emisor_nif, f.destinatario_nif):
        if len(nif) != 9:
            raise ValueError(f"El NIF «{nif}» no tiene 9 caracteres.")
    for l in f.lineas:
        if l.exenta:
            if l.cuota_cent:
                raise ValueError("Una línea exenta no lleva cuota.")
            continue
        esperada = int((Decimal(l.base_cent) * Decimal(l.tipo) / 100).quantize(Decimal(1), rounding=ROUND_HALF_UP))
        # Un céntimo de margen: la cuota abonada en una rectificativa se reparte en proporción a la de la factura.
        if abs(l.cuota_cent - esperada) > (1 if f.tipo_rectificativa else 0):
            raise ValueError(f"La cuota de {importe(l.cuota_cent)} no es el {tipo(l.tipo)} % de "
                             f"{importe(l.base_cent)}.")


# --- El XML -------------------------------------------------------------------------------------------------------

def _nodo(padre, nombre: str, texto: str | None = None):
    from lxml import etree

    hijo = etree.SubElement(padre, f"{{{NS_SF}}}{nombre}")
    if texto is not None:
        hijo.text = texto
    return hijo


def _encadenamiento(padre, anterior: Anterior | None) -> None:
    enc = _nodo(padre, "Encadenamiento")
    if anterior is None:
        _nodo(enc, "PrimerRegistro", "S")
        return
    ant = _nodo(enc, "RegistroAnterior")
    _nodo(ant, "IDEmisorFactura", anterior.emisor_nif)
    _nodo(ant, "NumSerieFactura", anterior.num_serie)
    _nodo(ant, "FechaExpedicionFactura", anterior.fecha)
    _nodo(ant, "Huella", anterior.huella)


def _sistema(padre, s: Sistema) -> None:
    si = _nodo(padre, "SistemaInformatico")
    _nodo(si, "NombreRazon", s.productor_nombre)
    _nodo(si, "NIF", s.productor_nif)
    _nodo(si, "NombreSistemaInformatico", s.nombre)
    _nodo(si, "IdSistemaInformatico", s.codigo)
    _nodo(si, "Version", s.version)
    _nodo(si, "NumeroInstalacion", s.instalacion)
    _nodo(si, "TipoUsoPosibleSoloVerifactu", "S" if s.solo_verifactu else "N")
    _nodo(si, "TipoUsoPosibleMultiOT", "S" if s.varios_obligados else "N")
    _nodo(si, "IndicadorMultiplesOT", "S" if s.varios_obligados else "N")


def alta(f: Factura, sistema: Sistema, anterior: Anterior | None, momento: datetime, huella: str,
         incidencia: bool = False):
    """Registro de facturación de alta (`sf:RegistroAlta`) de una factura completa.

    La fecha de expedición tiene que ser la del día en que se genera el registro, salvo que haya una incidencia
    (preguntas frecuentes de la AEAT): un sistema que expide no puede fechar la factura otro día.
    """
    from lxml import etree

    comprobar(f)
    if f.fecha != momento.date() and not incidencia:
        raise ValueError("La fecha de expedición tiene que ser la del día en que se genera el registro.")
    raiz = etree.Element(f"{{{NS_SF}}}RegistroAlta", nsmap={"sf": NS_SF})
    _nodo(raiz, "IDVersion", VERSION_REGISTRO)
    idf = _nodo(raiz, "IDFactura")
    _nodo(idf, "IDEmisorFactura", f.emisor_nif)
    _nodo(idf, "NumSerieFactura", f.num_serie)
    _nodo(idf, "FechaExpedicionFactura", fecha(f.fecha))
    _nodo(raiz, "NombreRazonEmisor", f.emisor_nombre[:120])
    _nodo(raiz, "TipoFactura", f.tipo)
    if f.tipo_rectificativa:
        _nodo(raiz, "TipoRectificativa", f.tipo_rectificativa)
        rect = _nodo(raiz, "FacturasRectificadas")
        for nif, num_serie, dia in f.rectificadas:
            r = _nodo(rect, "IDFacturaRectificada")
            _nodo(r, "IDEmisorFactura", nif)
            _nodo(r, "NumSerieFactura", num_serie)
            _nodo(r, "FechaExpedicionFactura", fecha(dia))
        if f.importe_rectificacion is not None:
            imp = _nodo(raiz, "ImporteRectificacion")
            _nodo(imp, "BaseRectificada", importe(f.importe_rectificacion[0]))
            _nodo(imp, "CuotaRectificada", importe(f.importe_rectificacion[1]))
    if f.fecha_operacion and f.fecha_operacion != f.fecha:
        _nodo(raiz, "FechaOperacion", fecha(f.fecha_operacion))
    _nodo(raiz, "DescripcionOperacion", f.descripcion[:500])
    dest = _nodo(_nodo(raiz, "Destinatarios"), "IDDestinatario")
    _nodo(dest, "NombreRazon", f.destinatario_nombre[:120])
    _nodo(dest, "NIF", f.destinatario_nif)
    desglose = _nodo(raiz, "Desglose")
    for l in f.lineas:
        d = _nodo(desglose, "DetalleDesglose")
        _nodo(d, "Impuesto", "01")                          # IVA
        _nodo(d, "ClaveRegimen", "01")                      # régimen general
        if l.exenta:
            _nodo(d, "OperacionExenta", l.exenta)
            _nodo(d, "BaseImponibleOimporteNoSujeto", importe(l.base_cent))
            continue
        _nodo(d, "CalificacionOperacion", "S1")             # sujeta y no exenta, sin inversión del sujeto pasivo
        _nodo(d, "TipoImpositivo", tipo(l.tipo))
        _nodo(d, "BaseImponibleOimporteNoSujeto", importe(l.base_cent))
        _nodo(d, "CuotaRepercutida", importe(l.cuota_cent))
    _nodo(raiz, "CuotaTotal", importe(f.cuota_total_cent))
    _nodo(raiz, "ImporteTotal", importe(f.importe_total_cent))
    _encadenamiento(raiz, anterior)
    _sistema(raiz, sistema)
    _nodo(raiz, "FechaHoraHusoGenRegistro", fecha_hora(momento))
    _nodo(raiz, "TipoHuella", TIPO_HUELLA)
    _nodo(raiz, "Huella", huella)
    return raiz


def anulacion(emisor_nif: str, num_serie: str, fecha_expedicion: date, sistema: Sistema, anterior: Anterior | None,
              momento: datetime, huella: str):
    """Registro de facturación de anulación (`sf:RegistroAnulacion`) de una factura expedida por error."""
    from lxml import etree

    raiz = etree.Element(f"{{{NS_SF}}}RegistroAnulacion", nsmap={"sf": NS_SF})
    _nodo(raiz, "IDVersion", VERSION_REGISTRO)
    idf = _nodo(raiz, "IDFactura")
    _nodo(idf, "IDEmisorFacturaAnulada", emisor_nif)
    _nodo(idf, "NumSerieFacturaAnulada", num_serie)
    _nodo(idf, "FechaExpedicionFacturaAnulada", fecha(fecha_expedicion))
    _encadenamiento(raiz, anterior)
    _sistema(raiz, sistema)
    _nodo(raiz, "FechaHoraHusoGenRegistro", fecha_hora(momento))
    _nodo(raiz, "TipoHuella", TIPO_HUELLA)
    _nodo(raiz, "Huella", huella)
    return raiz


def mensaje(obligado_nombre: str, obligado_nif: str, registros: list, incidencia: bool = False) -> bytes:
    """El mensaje que se envía (`RegFactuSistemaFacturacion`): cabecera con el obligado y de 1 a 1.000 registros.

    `incidencia` marca los registros generados durante un corte (se envían después, en orden). Se comprueba contra
    el esquema oficial antes de devolverlo.
    """
    from copy import deepcopy

    from lxml import etree

    if not 1 <= len(registros) <= 1000:
        raise ValueError("Un envío lleva de 1 a 1.000 registros.")
    raiz = etree.Element(f"{{{NS_LR}}}RegFactuSistemaFacturacion", nsmap={"sfLR": NS_LR, "sf": NS_SF})
    cab = etree.SubElement(raiz, f"{{{NS_LR}}}Cabecera")     # del mensaje; lo de dentro es de SuministroInformacion
    obl = _nodo(cab, "ObligadoEmision")
    _nodo(obl, "NombreRazon", obligado_nombre[:120])
    _nodo(obl, "NIF", obligado_nif)
    if incidencia:
        _nodo(_nodo(cab, "RemisionVoluntaria"), "Incidencia", "S")
    for registro in registros:
        etree.SubElement(raiz, f"{{{NS_LR}}}RegistroFactura").append(deepcopy(registro))
    xml = etree.tostring(raiz, xml_declaration=True, encoding="UTF-8", pretty_print=True)
    validar(xml)
    return xml


# --- Comprobación contra el esquema oficial -----------------------------------------------------------------------

@lru_cache(maxsize=4)
def esquema(nombre: str = "SuministroLR.xsd"):
    """Un esquema oficial de `esquemas/`, sin salir a la red: la firma XML del W3C se lee de `referencias/`."""
    from lxml import etree

    class _Local(etree.Resolver):
        def resolve(self, url, id_publico, contexto):
            if url.endswith("xmldsig-core-schema.xsd"):
                return self.resolve_filename(str(FIRMA_XML), contexto)
            return None

    analizador = etree.XMLParser(no_network=True, load_dtd=False)
    analizador.resolvers.add(_Local())
    return etree.XMLSchema(etree.parse(str(ESQUEMAS / nombre), analizador))


def validar(xml: bytes, nombre: str = "SuministroLR.xsd") -> None:
    from lxml import etree

    e = esquema(nombre)
    doc = etree.fromstring(xml, parser=etree.XMLParser(resolve_entities=False, no_network=True))
    if not e.validate(doc):
        raise ValueError(f"El XML no cumple el esquema oficial ({nombre}): {e.error_log.last_error}")


def validar_registro(registro) -> None:
    """Un registro de alta o de anulación suelto, contra el esquema oficial (`SuministroInformacion.xsd`)."""
    from lxml import etree

    validar(etree.tostring(registro), "SuministroInformacion.xsd")
