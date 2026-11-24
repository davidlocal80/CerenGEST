"""Tipos de gasto y tipos de operación (formularios de TIPOS)."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal


# Tipos de gasto en palabras llanas → cuenta
TIPOS_GASTO = {
    "628": "Suministros: luz, teléfono, internet",
    "629": "Software, cuotas y otros servicios",
    "623": "Colaboradores y profesionales",
    "625": "Seguros",
    "621": "Alquiler",
    "622": "Reparaciones y mantenimiento",
    "624": "Desplazamientos y mensajería",
    "626": "Comisiones bancarias",
    "627": "Publicidad y web",
    "631": "Tasas e impuestos propios",
    "6291": "Comida con clientes o proveedores (representación)",
    "6292": "Comida en viaje de trabajo (manutención)",
    "6295": "Vehículo: combustible, reparaciones, seguro, peajes",
    "678": "Donaciones (no deducibles)",
    "600": "Material y compras",
    "640": "Sueldos",
    "642": "Seguridad Social de la empresa",
    "217": "Equipo informático (inversión)",
    "206": "Programas informáticos (inversión)",
    "216": "Mobiliario (inversión)",
    "215": "Instalaciones (inversión)",
    "214": "Herramientas y útiles (inversión)",
}

# Bienes de inversión: cuenta → (nombre, cuenta de amortización acumulada). El porcentaje anual máximo de cada
# clase (tabla de estimación directa simplificada) está en el archivo de límites del año (`limites.py`, P16).
CLASES_BIEN = {
    "217": ("Equipos para procesos de información", "2817"),
    "206": ("Programas informáticos", "2806"),
    "216": ("Mobiliario", "2816"),
    "215": ("Instalaciones", "2815"),
    "214": ("Útiles y herramientas", "2814"),
}
MANUTENCION = "6292"
REPRESENTACION = "6291"
VEHICULO = "6295"
# Los límites que cambian con los años (manutención diaria, atenciones a clientes, bienes de escaso valor) no
# están aquí: se leen del archivo de límites del año de cada operación (`limites.de_fecha`, P16).
# P15: gastos que solo tiene una persona física en su propia actividad (la renta los pide aparte). En la comunidad
# no se ofrecen: allí lo que se paga de un socio es una retirada suya.
TIPOS_GASTO_PERSONA = {
    "6421": "Mutualidad o cuota de autónomos (la mía)",
    "6294": "Colegio profesional",
    "6251": "Seguro de responsabilidad civil",
}
JUSTIFICANTES = {"factura", "ticket_nif", "ticket", "recibo"}
GRUPOS_GASTO = {"comunes": "Gastos comunes", "arquitectura": "Gastos de arquitectura",
                "exenta": "Actividad exenta (docencia): el IVA no se deduce"}


# --- Tratamiento fiscal de cada tipo de gasto (P7, tarea 2) -------------------------------------------------------

# Apartados del detalle de gastos del 184 (registro de la entidad), en su orden.
APARTADOS_184 = ["Gastos de personal", "Consumos de explotación", "Tributos fiscalmente deducibles",
                 "Arrendamientos y cánones", "Reparaciones y conservación", "Servicios profesionales independientes",
                 "Suministros", "Gastos financieros", "Amortizaciones", "Provisiones",
                 "Otros gastos fiscalmente deducibles"]
OTROS_184 = "Otros gastos fiscalmente deducibles"
# Cuentas de gasto que no son un tipo de gasto del formulario y su apartado del 184
CUENTAS_184 = {"668": "Gastos financieros", "681": "Amortizaciones"}


@dataclass(frozen=True)
class Tratamiento:
    """Cómo cuenta un tipo de gasto en el IVA, en el IRPF y en el 184. Los valores son los de por defecto: el
    apunte puede cambiarlos (no deducible, afectación exclusiva del vehículo...)."""
    iva_deducible: int = 100          # % del IVA que se deduce (0: va entero al gasto)
    irpf_deducible: bool = True       # resta en el IRPF
    limite_irpf: str = ""             # «manutencion» (por día) o «representacion» (parte de la cifra de negocios)
    apartado_184: str | None = OTROS_184   # None: bien de inversión (cuenta en el 184 con su amortización)
    inversion: bool = False           # bien de inversión: se da de alta y se amortiza
    con_retencion: bool = False       # suele llevar retención (profesionales): el formulario la enseña

    @property
    def casillas_303(self) -> tuple[str, str]:
        """Base y cuota del IVA deducible en operaciones interiores (corrientes o bienes de inversión)."""
        return ("30", "31") if self.inversion else ("28", "29")

    @property
    def casillas_390(self) -> tuple[str, str]:
        return ("50", "51") if self.inversion else ("48", "49")

    @property
    def con_opciones(self) -> bool:
        """El formulario abre «Más opciones» al elegirlo: tiene algo que conviene mirar."""
        return (self.inversion or self.con_retencion or bool(self.limite_irpf) or self.iva_deducible < 100
                or not self.irpf_deducible)


_INVERSION = Tratamiento(apartado_184=None, inversion=True)
TRATAMIENTOS = {
    "628": Tratamiento(apartado_184="Suministros"),
    "629": Tratamiento(),
    "623": Tratamiento(apartado_184="Servicios profesionales independientes", con_retencion=True),
    "625": Tratamiento(),
    "621": Tratamiento(apartado_184="Arrendamientos y cánones"),
    "622": Tratamiento(apartado_184="Reparaciones y conservación"),
    "624": Tratamiento(),
    "626": Tratamiento(apartado_184="Gastos financieros"),
    "627": Tratamiento(),
    "631": Tratamiento(apartado_184="Tributos fiscalmente deducibles"),
    # atenciones a clientes: su IVA no se deduce nunca (art. 96 LIVA); en el IRPF, hasta el límite del año
    REPRESENTACION: Tratamiento(iva_deducible=0, limite_irpf="representacion"),
    MANUTENCION: Tratamiento(limite_irpf="manutencion"),
    # vehículo de un socio usado en la actividad (a confirmar con la asesoría): IVA al 50 % y no deducible en el
    # IRPF, salvo afectación exclusiva
    VEHICULO: Tratamiento(iva_deducible=50, irpf_deducible=False),
    "678": Tratamiento(irpf_deducible=False),
    "600": Tratamiento(apartado_184="Consumos de explotación"),
    "640": Tratamiento(apartado_184="Gastos de personal"),
    "642": Tratamiento(apartado_184="Gastos de personal"),
    "217": _INVERSION, "206": _INVERSION, "216": _INVERSION, "215": _INVERSION, "214": _INVERSION,
    # P15: los de una persona física
    "6421": Tratamiento(apartado_184="Gastos de personal"), "6294": Tratamiento(), "6251": Tratamiento(),
}


def tipos_gasto(con) -> dict:
    """Los tipos de gasto que se ofrecen en esta entidad: una persona física tiene además los suyos."""
    from .bolsas import es_persona

    return {**TIPOS_GASTO, **TIPOS_GASTO_PERSONA} if es_persona(con) else TIPOS_GASTO


def tratamiento(tipo_gasto: str) -> Tratamiento:
    return TRATAMIENTOS[tipo_gasto]


TIPOS_CON_OPCIONES = tuple(k for k, t in TRATAMIENTOS.items() if t.con_opciones)


def apartado_184(cuenta: str) -> str:
    """Apartado de gastos del 184 de una cuenta de gasto (por su prefijo más largo)."""
    for largo in range(len(cuenta), 2, -1):
        c = cuenta[:largo]
        if c in TRATAMIENTOS and TRATAMIENTOS[c].apartado_184:
            return TRATAMIENTOS[c].apartado_184
        if c in CUENTAS_184:
            return CUENTAS_184[c]
    return OTROS_184


# --- Tipos de operación ---------------------------------------------------------------------------

@dataclass
class Campo:
    nombre: str
    etiqueta: str
    clase: str                     # fecha, texto, importe, pct, banco, pagador, socio, expediente, tercero,
    opcional: bool = False         # tipo_gasto, grupo, factura, gasto_pendiente, trimestre
    defecto: str = ""
    ayuda: str = ""
    opciones: dict | None = None   # clase «lista»: valor → texto
    tercero_tipo: str = ""         # clase «tercero»: «clientes» o «proveedores» (qué sale en el desplegable, P3B)
    mas: bool = False              # va plegado en «Más opciones» (P7)


FECHA = Campo("fecha", "Fecha", "fecha")
_AFECTACION = Campo("afectacion_exclusiva", "Vehículo de uso exclusivo en la actividad (deduce todo el IVA y el IRPF)",
                    "casilla", True, mas=True)
CONCEPTO = Campo("concepto", "Concepto", "texto", True)
# P15, solo en la entidad de una persona: un gasto suyo que sirve a la renta que le atribuye la comunidad
_TEXTO_LIGADO = "Ligado a la comunidad (colegio, responsabilidad civil…): resta de lo que me atribuye"
_LIGADO = Campo("ligado_comunidad", _TEXTO_LIGADO, "casilla", True, mas=True)
_LIGADO_A_LA_VISTA = Campo("ligado_comunidad", _TEXTO_LIGADO, "casilla", True)

TIPOS = {
    "factura_emitida": dict(
        nombre="Factura emitida", grupo="Ingresos",
        ayuda="Una factura que hemos hecho a un cliente (hasta que se importen solas de la AEAT).",
        campos=[FECHA, Campo("numero", "Número de factura", "texto", defecto=""),
                Campo("expediente", "Expediente", "expediente", True),
                Campo("tercero", "Cliente", "tercero", True, tercero_tipo="clientes", ayuda="vacío = el cliente del expediente"),
                CONCEPTO, Campo("base", "Base imponible (honorarios sin IVA)", "importe"),
                Campo("iva_pct", "IVA %", "pct", defecto="21", ayuda="0 en docencia u otras exentas"),
                Campo("ret_pct", "Retención IRPF %", "pct", defecto="0",
                      ayuda="15 si el cliente es una empresa o un profesional; 0 a particulares"),
                Campo("suplidos", "Suplidos: tasas repercutidas sin IVA", "importe", True),
                Campo("proforma", "Proforma a la que sustituye", "proforma", True,
                      ayuda="la proforma y su hito quedan facturados; lo cobrado de ella se aplica a la factura"),
                Campo("vencimiento", "Vence el", "fecha", True,
                      ayuda="vacío: la fecha más los días de pago del cliente (30 si no tiene)")]),
    "cobro_proforma": dict(
        nombre="Cobro de una proforma (antes de facturar)", grupo="Ingresos",
        ayuda="El cliente paga una proforma. Queda como anticipo hasta que se emite la factura en la AEAT: "
              "el IVA se devenga al cobrar, así que hay que facturar cuanto antes.",
        campos=[FECHA, Campo("proforma", "Proforma", "proforma"),
                Campo("importe", "Importe cobrado", "importe", True, ayuda="vacío = todo lo pendiente"),
                Campo("banco", "Dónde entra", "cobrador")]),
    "cobro": dict(
        nombre="Cobro de una factura", grupo="Ingresos",
        ayuda="Nos pagan una factura (o parte).",
        campos=[FECHA, Campo("factura", "Factura", "factura"),
                Campo("importe", "Importe cobrado", "importe", True, ayuda="vacío = todo lo pendiente"),
                Campo("banco", "Dónde entra", "cobrador")]),
    "provision_tasas": dict(
        nombre="Dinero del cliente para tasas", grupo="Ingresos",
        ayuda="El cliente nos adelanta el dinero de tasas o visados (sin IVA). Si adelanta honorarios, "
              "hay que emitir la factura: el IVA se devenga al cobrar.",
        campos=[FECHA, Campo("expediente", "Expediente", "expediente"), Campo("tercero", "Cliente", "tercero", True, tercero_tipo="clientes"),
                CONCEPTO, Campo("importe", "Importe", "importe"), Campo("banco", "Dónde entra", "cobrador")]),
    "pago_tasa_cliente": dict(
        nombre="Tasa pagada por cuenta del cliente", grupo="Gastos",
        ayuda="Pagamos una tasa, visado o registro que es del cliente (se le repercute como suplido).",
        campos=[FECHA, Campo("expediente", "Expediente", "expediente"), Campo("tercero", "Cliente", "tercero", True, tercero_tipo="clientes"),
                CONCEPTO, Campo("importe", "Importe", "importe"), Campo("banco", "De dónde sale", "pagador")]),
    "gasto_factura": dict(
        nombre="Gasto con factura", grupo="Gastos",
        ayuda="Una factura de un proveedor o colaborador.",
        campos=[Campo("tercero", "Proveedor", "tercero", True, tercero_tipo="proveedores"),
                Campo("numero", "Nº de su factura", "texto", True), FECHA,
                Campo("total", "Total a pagar (el total de la factura)", "importe",
                      ayuda="con varios tipos de IVA puedes dejarlo vacío: se calcula con las bases"),
                Campo("iva_pct", "IVA %", "pct", defecto="21"),
                Campo("tipo_gasto", "Tipo de gasto", "tipo_gasto"),
                Campo("banco", "Pagado desde", "pagador", ayuda="«Pendiente» si aún no se ha pagado"),
                # Más opciones (plegado; se abre solo si el tipo de gasto o el proveedor lo piden)
                Campo("concepto", "Concepto", "texto", True, ayuda="si no, el tipo de gasto", mas=True),
                Campo("ret_pct", "Retención IRPF %", "pct", defecto="0", mas=True,
                      ayuda="15 si es un profesional que nos factura (la ingresamos con el 111)"),
                Campo("lineas", "La factura tiene varios tipos de IVA", "lineas_iva", True, mas=True),
                Campo("grupo", "Grupo", "grupo", mas=True),
                Campo("expediente", "Expediente (si es de uno)", "expediente", True, mas=True),
                Campo("justificante", "Justificante", "justificante", True, mas=True,
                      ayuda="un ticket sin el NIF de CEREN no permite deducir el IVA"),
                Campo("asume_socio", "Si lo paga un socio, lo asume él (CEREN no se lo devuelve)", "casilla", True,
                      mas=True),
                Campo("socio_imputado", "A nombre de un socio (lo paga CEREN; su IVA no se deduce)",
                      "socio_opcional", True, mas=True),
                Campo("no_deducible", "No deducible en el IRPF (sin justificante, donación…)", "casilla", True,
                      mas=True),
                _LIGADO,
                _AFECTACION,
                Campo("pago_electronico", "Comida en viaje: pagada con tarjeta, Bizum o transferencia", "casilla", True,
                      ayuda="en efectivo no es deducible", mas=True),
                Campo("pernocta", "Comida en viaje: se durmió fuera (el límite diario deducible es mayor)",
                      "casilla", True, mas=True)]),
    "gasto_sin_factura": dict(
        nombre="Gasto sin factura", grupo="Gastos",
        ayuda="Comisiones del banco, recibos de seguros, cuotas... sin IVA que deducir.",
        campos=[FECHA, Campo("concepto", "Concepto", "texto"), Campo("total", "Importe", "importe"),
                Campo("tipo_gasto", "Tipo de gasto", "tipo_gasto"), Campo("grupo", "Grupo", "grupo"),
                Campo("expediente", "Expediente (si es de uno)", "expediente", True),
                Campo("banco", "Pagado desde", "pagador"),
                Campo("socio_imputado", "A nombre de un socio (lo paga CEREN; su IVA no se deduce)",
                      "socio_opcional", True),
                Campo("no_deducible", "No deducible en el IRPF (sin justificante, donación…)", "casilla", True),
                _LIGADO_A_LA_VISTA,
                _AFECTACION]),
    "pago_proveedor": dict(
        nombre="Pago de un gasto pendiente", grupo="Gastos",
        ayuda="Pagamos una factura de proveedor que se apuntó como pendiente.",
        campos=[FECHA, Campo("gasto", "Gasto pendiente", "gasto_pendiente"),
                Campo("importe", "Importe pagado", "importe", True, ayuda="vacío = todo lo pendiente"),
                Campo("banco", "De dónde sale", "pagador"),
                Campo("liquida", "Salda la factura (en otra moneda: la diferencia es de cambio)", "casilla", True,
                      ayuda="solo para facturas en libras, yenes, dólares...")]),
    "traspaso": dict(
        nombre="Traspaso entre bancos", grupo="Bancos y socios",
        ayuda="Dinero que pasa de una cuenta a otra (o a la caja).",
        campos=[FECHA, Campo("origen", "Sale de", "banco"), Campo("destino", "Entra en", "banco"),
                Campo("importe", "Importe", "importe"), CONCEPTO]),
    "socio_retira": dict(
        nombre="Reparto o retirada de un socio", grupo="Bancos y socios",
        ayuda="Un socio se lleva dinero: su sueldo o un reparto, a cuenta de su parte del beneficio.",
        campos=[FECHA, Campo("socio", "Socio", "socio"), Campo("importe", "Importe", "importe"),
                Campo("banco", "De dónde sale", "banco"), CONCEPTO,
                Campo("corriente", "Es un préstamo o la devolución de algo que adelantó (no a cuenta del beneficio)",
                      "casilla", True)]),
    "socio_aporta": dict(
        nombre="Aportación de un socio", grupo="Bancos y socios",
        ayuda="Un socio mete dinero en la comunidad.",
        campos=[FECHA, Campo("socio", "Socio", "socio"), Campo("importe", "Importe", "importe"),
                Campo("banco", "Dónde entra", "banco"), CONCEPTO]),
    "impuesto_303": dict(
        nombre="Pago del IVA (modelo 303)", grupo="Impuestos",
        ayuda="Liquida el IVA de un trimestre: CerenGEST calcula el importe con lo apuntado.",
        campos=[FECHA, Campo("trimestre", "Trimestre", "trimestre"), Campo("banco", "De dónde sale", "pagador"),
                Campo("compensar", "Compensar de trimestres anteriores (casilla 78)", "importe", True,
                      ayuda="lo que quedó a compensar en trimestres anteriores y se aplica ahora"),
                Campo("negativo", "Si sale negativo", "lista", True, defecto="compensar",
                      opciones={"compensar": "A compensar en los siguientes trimestres",
                                "devolver": "Pedir la devolución (solo en el 4T)"})]),
    "devolucion_hacienda": dict(
        nombre="Devolución de Hacienda", grupo="Impuestos",
        ayuda="Hacienda nos ingresa una devolución de IVA pedida en el 4T.",
        campos=[FECHA, Campo("importe", "Importe", "importe"), Campo("banco", "Dónde entra", "banco")]),
    "impuesto_111": dict(
        nombre="Pago de retenciones (modelo 111)", grupo="Impuestos",
        ayuda="Ingresa las retenciones practicadas a profesionales en un trimestre.",
        campos=[FECHA, Campo("trimestre", "Trimestre", "trimestre"), Campo("banco", "De dónde sale", "pagador")]),
}

# P7: tipos de operación que faltan (el cálculo está en preparar_otras.py)
_PLAZO = {"largo": "A más de un año", "corto": "A un año o menos"}
TIPOS.update({
    "rectificativa_emitida": dict(
        nombre="Factura rectificativa emitida (abono)", grupo="Ingresos",
        ayuda="Abono a un cliente de toda o parte de una factura (serie R). Se emite en la aplicación de la AEAT; "
              "aquí se apunta.",
        campos=[FECHA, Campo("factura", "Factura que se rectifica", "factura_original"),
                Campo("numero", "Nº de la rectificativa", "texto", ayuda="serie R: R26_001"),
                Campo("base", "Base que se abona (sin IVA)", "importe", True, ayuda="vacía: toda la factura"),
                Campo("banco", "Cómo se devuelve", "devolucion", True), Campo("concepto", "Motivo", "texto", True)]),
    "rectificativa_recibida": dict(
        nombre="Factura rectificativa recibida", grupo="Gastos",
        ayuda="Un proveedor nos abona toda o parte de una factura suya.",
        campos=[FECHA, Campo("gasto", "Factura que rectifica", "gasto_original"),
                Campo("numero", "Nº de su rectificativa", "texto", True),
                Campo("total", "Total abonado (IVA incluido)", "importe", True, ayuda="vacío: toda la factura"),
                Campo("banco", "Cómo nos lo devuelven", "devolucion", True), Campo("concepto", "Motivo", "texto", True)]),
    "intereses_a_favor": dict(
        nombre="Intereses y comisiones a favor", grupo="Ingresos",
        ayuda="El banco nos paga intereses o nos devuelve algo a nuestro favor. No es ingreso de la actividad.",
        campos=[FECHA, Campo("importe", "Importe bruto", "importe"),
                Campo("ret_pct", "Retención %", "pct", defecto="19", ayuda="la de los intereses; 0 si no la hay"),
                Campo("banco", "Dónde entra", "banco"), Campo("concepto", "Concepto", "texto", True)]),
    "multa": dict(
        nombre="Multa, sanción o recargo", grupo="Gastos",
        ayuda="Multas de tráfico, sanciones y recargos de Hacienda o la Seguridad Social. Nunca se deducen.",
        campos=[FECHA, Campo("concepto", "Concepto", "texto"), Campo("importe", "Importe", "importe"),
                Campo("banco", "Pagado desde", "pagador")]),
    "prestamo": dict(
        nombre="Préstamo recibido", grupo="Préstamos, fianzas y equipos",
        ayuda="El banco nos presta dinero: entra en la cuenta y queda la deuda.",
        campos=[FECHA, Campo("nombre", "Nombre del préstamo", "texto", ayuda="Préstamo ICO 2026…"),
                Campo("importe", "Capital recibido", "importe"), Campo("banco", "Dónde entra", "banco"),
                Campo("plazo", "Se devuelve", "lista", defecto="largo", opciones=_PLAZO)]),
    "prestamo_cuota": dict(
        nombre="Cuota de un préstamo", grupo="Préstamos, fianzas y equipos",
        ayuda="Cada cuota: la parte que devuelve capital y los intereses (vienen en el recibo del banco).",
        campos=[FECHA, Campo("prestamo", "Préstamo", "prestamo"), Campo("capital", "Capital devuelto", "importe"),
                Campo("intereses", "Intereses", "importe", defecto="0"), Campo("banco", "De dónde sale", "banco")]),
    "fianza_entregada": dict(
        nombre="Fianza que damos", grupo="Préstamos, fianzas y equipos",
        ayuda="Fianza de un alquiler, un suministro… que entregamos, o su devolución. No es gasto.",
        campos=[FECHA, Campo("movimiento", "Qué pasa", "lista", defecto="alta",
                             opciones={"alta": "La entregamos", "devolucion": "Nos la devuelven"}),
                Campo("importe", "Importe", "importe"),
                Campo("plazo", "Para cuánto tiempo", "lista", defecto="largo", opciones=_PLAZO),
                Campo("banco", "Banco", "banco"), Campo("concepto", "Concepto", "texto", True)]),
    "fianza_recibida": dict(
        nombre="Fianza que nos dan", grupo="Préstamos, fianzas y equipos",
        ayuda="Fianza que nos entrega alguien, o su devolución. No es ingreso.",
        campos=[FECHA, Campo("movimiento", "Qué pasa", "lista", defecto="alta",
                             opciones={"alta": "Nos la entregan", "devolucion": "La devolvemos"}),
                Campo("importe", "Importe", "importe"),
                Campo("plazo", "Para cuánto tiempo", "lista", defecto="largo", opciones=_PLAZO),
                Campo("banco", "Banco", "banco"), Campo("concepto", "Concepto", "texto", True)]),
    "venta_bien": dict(
        nombre="Venta o baja de un equipo", grupo="Préstamos, fianzas y equipos",
        ayuda="Se vende, se tira o se pierde un bien de inversión: sale de los bienes con lo que lleva amortizado y "
              "la diferencia es beneficio o pérdida. Apunta antes las amortizaciones del año.",
        campos=[FECHA, Campo("bien", "Bien", "bien"),
                Campo("precio", "Precio de venta sin IVA", "importe", True, ayuda="vacío o 0: se tira o se pierde"),
                Campo("iva_pct", "IVA %", "pct", defecto="21"), Campo("banco", "Dónde se cobra", "banco", True)]),
})
# P10: saldo a favor de un cliente (una factura con más abonado o cobrado que su importe)
TIPOS.update({
    "aplicar_saldo_favor": dict(
        nombre="Aplicar un saldo a favor del cliente", grupo="Ingresos",
        ayuda="Lo que el cliente tiene a su favor en una factura (por un abono) paga otra factura suya pendiente.",
        campos=[FECHA, Campo("origen", "Factura con saldo a favor", "factura_a_favor"),
                Campo("factura", "Factura que se paga", "factura"),
                Campo("importe", "Importe", "importe", True, ayuda="vacío: todo lo posible")]),
    "devolver_saldo_favor": dict(
        nombre="Devolver un saldo a favor del cliente", grupo="Ingresos",
        ayuda="Se le devuelve al cliente por el banco lo que tiene a su favor en una factura.",
        campos=[FECHA, Campo("origen", "Factura con saldo a favor", "factura_a_favor"),
                Campo("importe", "Importe", "importe", True, ayuda="vacío: todo"),
                Campo("banco", "De dónde sale", "banco")]),
})
# P13: personal (el cálculo está en preparar_personal.py; las nóminas se escriben, P13B las calculará)
TIPOS.update({
    "nomina": dict(
        nombre="Nómina del mes", grupo="Personal",
        ayuda="La nómina de una persona del estudio: sus importes, tal como vienen en el recibo de salarios.",
        campos=[FECHA, Campo("empleado", "Persona", "empleado"), Campo("mes", "Mes (AAAA-MM)", "texto"),
                Campo("bruto", "Total devengado (bruto)", "importe"),
                Campo("ss_trabajador", "Seguridad Social del trabajador", "importe", True),
                Campo("irpf", "Retención de IRPF", "importe", True),
                Campo("ss_empresa", "Seguridad Social a cargo de la empresa", "importe", True)]),
    "pago_nomina": dict(
        nombre="Pago de una nómina", grupo="Personal",
        ayuda="Se paga a la persona el líquido de su nómina.",
        campos=[FECHA, Campo("nomina", "Nómina", "nomina_pendiente"),
                Campo("importe", "Importe", "importe", True, ayuda="vacío: todo lo pendiente"),
                Campo("banco", "De dónde sale", "banco")]),
    "pago_seguridad_social": dict(
        nombre="Pago de la Seguridad Social", grupo="Personal",
        ayuda="El cargo de los seguros sociales (lo del trabajador y lo de la empresa).",
        campos=[FECHA, Campo("mes", "Mes (AAAA-MM)", "texto", True),
                Campo("importe", "Importe", "importe", True, ayuda="vacío: todo lo pendiente"),
                Campo("banco", "De dónde sale", "banco")]),
})
TIPOS_PERSONAL = ("nomina", "pago_nomina", "pago_seguridad_social")
TIPOS_OTROS = ("aplicar_saldo_favor", "devolver_saldo_favor", "rectificativa_emitida", "rectificativa_recibida",
               "intereses_a_favor", "multa", "prestamo", "prestamo_cuota", "fianza_entregada", "fianza_recibida",
               "venta_bien")

# Operaciones internacionales (pantalla propia; el cálculo está en internacional.py)
_MONEDAS = {"EUR": "Euros", "GBP": "Libras (GBP)", "JPY": "Yenes (JPY)", "USD": "Dólares (USD)",
            "CHF": "Francos suizos (CHF)", "CNY": "Yuanes (CNY)", "SEK": "Coronas suecas (SEK)",
            "DKK": "Coronas danesas (DKK)", "PLN": "Eslotis (PLN)", "CZK": "Coronas checas (CZK)"}
_MONEDA = [Campo("moneda", "Moneda de la factura", "lista", defecto="EUR", opciones=_MONEDAS),
           Campo("importe_divisa", "Importe en esa moneda", "importe", True, ayuda="si no es en euros"),
           Campo("tipo_cambio", "Tipo de cambio (1 € = …)", "texto", True,
                 ayuda="el del BCE del día; o deja vacío y escribe abajo lo cargado en euros")]
_CLASIFICAR = [Campo("tipo_gasto", "Tipo de gasto", "tipo_gasto"), Campo("grupo", "Grupo", "grupo"),
               Campo("expediente", "Expediente (si es de uno)", "expediente", True)]
TIPOS.update({
    "compra_ue": dict(
        nombre="Compra a la UE", grupo="Internacional", pantalla="internacional",
        ayuda="Factura sin IVA de un proveedor de otro país de la UE con NIF-IVA (software, suscripciones, "
              "material...). CerenGEST se aplica el IVA español y lo deduce a la vez (inversión del sujeto "
              "pasivo): casillas 10-11 y 36-39 del 303, y modelo 349.",
        campos=[FECHA, Campo("tercero", "Proveedor", "tercero", tercero_tipo="proveedores"), Campo("numero", "Nº de su factura", "texto", True),
                CONCEPTO, Campo("clase", "Qué se compra", "lista", defecto="servicios",
                                opciones={"servicios": "Servicios (software, suscripciones, publicidad...)",
                                          "bienes": "Bienes (material, equipos...)"}),
                *_MONEDA, Campo("base", "Base en euros", "importe", True, ayuda="vacío = se calcula con el cambio"),
                Campo("iva_pct", "IVA español que corresponde %", "pct", defecto="21"),
                *_CLASIFICAR, Campo("banco", "Pagado desde", "pagador", ayuda="«Pendiente» si aún no se ha pagado")]),
    "servicio_extranjero": dict(
        nombre="Servicio de fuera de la UE", grupo="Internacional", pantalla="internacional",
        ayuda="Un servicio de un proveedor de fuera de la UE (Reino Unido, Japón, EE. UU....): software, "
              "suscripciones, licencias. Inversión del sujeto pasivo: casillas 12-13 y 28-31 del 303; no va al 349.",
        campos=[FECHA, Campo("tercero", "Proveedor", "tercero", tercero_tipo="proveedores"), Campo("numero", "Nº de su factura", "texto", True),
                CONCEPTO, *_MONEDA, Campo("base", "Base en euros", "importe", True,
                                          ayuda="vacío = se calcula con el cambio"),
                Campo("iva_pct", "IVA español que corresponde %", "pct", defecto="21"),
                *_CLASIFICAR, Campo("banco", "Pagado desde", "pagador", ayuda="«Pendiente» si aún no se ha pagado")]),
    "importacion": dict(
        nombre="Importación: factura del vendedor", grupo="Internacional", pantalla="internacional",
        ayuda="Bienes comprados fuera de la UE (Reino Unido, Japón...). Primer paso: la factura del vendedor, "
              "sin IVA. El IVA se paga en la aduana: apúntalo después en «Despacho de aduana» con el DUA.",
        campos=[FECHA, Campo("tercero", "Proveedor (vendedor)", "tercero", tercero_tipo="proveedores"),
                Campo("numero", "Nº de su factura", "texto", True), CONCEPTO, *_MONEDA,
                Campo("base", "Precio en euros", "importe", True,
                      ayuda="vacío = se calcula con el cambio; si el banco cargó otra cosa, escribe lo cargado"),
                *_CLASIFICAR, Campo("banco", "Pagado desde", "pagador", ayuda="«Pendiente» si aún no se ha pagado")]),
    "despacho_aduana": dict(
        nombre="Importación: despacho de aduana (DUA)", grupo="Internacional", pantalla="internacional",
        ayuda="Segundo paso de una importación: el DUA (IVA de importación, casillas 32-35 del 303) y la "
              "factura del transportista o agente de aduanas (aranceles y su comisión). El IVA del DUA solo se "
              "deduce con el DUA a nombre de CEREN: pídeselo al transportista.",
        campos=[Campo("fecha", "Fecha del DUA", "fecha"),
                Campo("importacion", "Importación", "importacion"),
                Campo("dua", "Número del DUA", "texto"),
                Campo("base_iva", "Base del IVA en el DUA", "importe",
                      ayuda="valor en aduana + aranceles + transporte hasta destino (viene en el DUA)"),
                Campo("iva_pct", "IVA %", "pct", defecto="21"),
                Campo("cuota_iva", "IVA del DUA", "importe", True, ayuda="vacío = base × IVA %"),
                Campo("aranceles", "Aranceles", "importe", True),
                Campo("tercero", "Proveedor (transportista o agente de aduanas)", "tercero", True,
                      tercero_tipo="proveedores"),
                Campo("numero", "Nº de la factura del transportista", "texto", True),
                Campo("comision", "Comisión del transportista sin IVA", "importe", True),
                Campo("comision_iva_pct", "IVA de la comisión %", "pct", defecto="21"),
                CONCEPTO,
                Campo("banco", "Pagado desde", "pagador", ayuda="«Pendiente» si aún no se ha pagado")]),
})
TIPOS_INTERNACIONALES = ("compra_ue", "servicio_extranjero", "importacion", "despacho_aduana")
# Gastos que pueden quedar pendientes de pagar (y se pagan con «Pago de un gasto pendiente»)
TIPOS_A_PAGAR = ("gasto_factura", *TIPOS_INTERNACIONALES)


# Operaciones que no salen de un formulario de TIPOS
OTROS_TIPOS = {"amortizacion": "Amortizaciones del año",
               "regularizacion": "Cierre: resultado del año",
               "reparto_resultado": "Cierre: resultado a los socios",
               "apertura": "Saldos iniciales",
               "aplicar_anticipo": "Anticipo aplicado a la factura",
               "migracion": "Importado del Excel (revisar)"}
TIPOS_CIERRE = ("regularizacion", "reparto_resultado")   # solo se deshacen reabriendo el ejercicio

# Asientos que no cuentan como gasto o ingreso del año: la regularización del cierre (que deja las
# cuentas 6 y 7 a cero) y su anulación al reabrir. Condición SQL sobre el asiento «a».
SIN_REGULARIZACION = ("COALESCE(a.origen, '') <> 'regularizacion' AND NOT EXISTS (SELECT 1 FROM asientos r"
                      " WHERE r.id = a.anula_a AND r.origen = 'regularizacion')")
