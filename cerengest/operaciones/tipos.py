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

# Bienes de inversión: cuenta → (nombre, % anual máximo de la tabla de estimación directa
# simplificada, cuenta de amortización acumulada).
CLASES_BIEN = {
    "217": ("Equipos para procesos de información", "26", "2817"),
    "206": ("Programas informáticos", "26", "2806"),
    "216": ("Mobiliario", "10", "2816"),
    "215": ("Instalaciones", "10", "2815"),
    "214": ("Útiles y herramientas", "30", "2814"),
}
NO_DEDUCIBLES = {"678"}            # tipos de gasto que nunca restan en el IRPF
IVA_NO_DEDUCIBLE = {"6291"}        # atenciones a clientes: su IVA no se deduce nunca (art. 96 LIVA)
MANUTENCION = "6292"
LIMITE_MANUTENCION = {False: 2667, True: 5334}   # €/día en España: sin pernoctar / pernoctando fuera
LIMITE_REPRESENTACION = Decimal("0.01")          # 1 % de la cifra de negocios del año
JUSTIFICANTES = {"factura", "ticket_nif", "ticket", "recibo"}
ESCASO_VALOR_CENT = 30000          # bienes de hasta 300 € (sin IVA): se pueden amortizar enteros el primer año
LIMITE_ESCASO_VALOR_CENT = 2500000  # con un límite de 25.000 € al año
GRUPOS_GASTO = {"comunes": "Gastos comunes", "arquitectura": "Gastos de arquitectura",
                "exenta": "Actividad exenta (docencia): el IVA no se deduce"}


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


FECHA = Campo("fecha", "Fecha", "fecha")
CONCEPTO = Campo("concepto", "Concepto", "texto", True)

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
                      ayuda="la proforma y su hito quedan facturados; lo cobrado de ella se aplica a la factura")]),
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
        campos=[FECHA, Campo("tercero", "Proveedor", "tercero", True, tercero_tipo="proveedores"), Campo("numero", "Nº de su factura", "texto", True),
                CONCEPTO, Campo("total", "Total a pagar (el total de la factura)", "importe",
                                ayuda="con varios tipos de IVA puedes dejarlo vacío: se calcula con las bases"),
                Campo("iva_pct", "IVA %", "pct", defecto="21"),
                Campo("lineas", "La factura tiene varios tipos de IVA", "lineas_iva", True),
                Campo("ret_pct", "Retención IRPF %", "pct", defecto="0",
                      ayuda="15 si es un profesional que nos factura (la ingresamos con el 111)"),
                Campo("tipo_gasto", "Tipo de gasto", "tipo_gasto"), Campo("grupo", "Grupo", "grupo"),
                Campo("expediente", "Expediente (si es de uno)", "expediente", True),
                Campo("banco", "Pagado desde", "pagador", ayuda="«Pendiente» si aún no se ha pagado"),
                Campo("asume_socio", "Si lo paga un socio, lo asume él (CEREN no se lo devuelve)", "casilla", True),
                Campo("socio_imputado", "A nombre de un socio (lo paga CEREN; solo para saberlo)",
                      "socio_opcional", True),
                Campo("no_deducible", "No deducible en el IRPF (sin justificante, donación…)", "casilla", True),
                Campo("justificante", "Justificante", "justificante", True,
                      ayuda="un ticket sin el NIF de CEREN no permite deducir el IVA"),
                Campo("pago_electronico", "Comida en viaje: pagada con tarjeta, Bizum o transferencia", "casilla", True,
                      ayuda="en efectivo no es deducible"),
                Campo("pernocta", "Comida en viaje: se durmió fuera (límite 53,34 €/día en lugar de 26,67 €)",
                      "casilla", True)]),
    "gasto_sin_factura": dict(
        nombre="Gasto sin factura", grupo="Gastos",
        ayuda="Comisiones del banco, recibos de seguros, cuotas... sin IVA que deducir.",
        campos=[FECHA, Campo("concepto", "Concepto", "texto"), Campo("total", "Importe", "importe"),
                Campo("tipo_gasto", "Tipo de gasto", "tipo_gasto"), Campo("grupo", "Grupo", "grupo"),
                Campo("expediente", "Expediente (si es de uno)", "expediente", True),
                Campo("banco", "Pagado desde", "pagador"),
                Campo("socio_imputado", "A nombre de un socio (lo paga CEREN; solo para saberlo)",
                      "socio_opcional", True),
                Campo("no_deducible", "No deducible en el IRPF (sin justificante, donación…)", "casilla", True)]),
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
