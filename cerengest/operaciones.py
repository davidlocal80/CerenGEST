"""Contabilidad para no contables: operaciones guiadas y «bolsas».

Nadie escribe asientos. Se elige qué ha pasado (factura emitida, cobro, gasto,
traspaso...), se rellena un formulario corto y CerenGEST:
  1. desglosa base, IVA y retención,
  2. genera el asiento de partida doble (contabilidad.registrar_asiento),
  3. lo enseña como «entra / sale» en cada bolsa, con palabras llanas.

Una bolsa es una o varias cuentas del PGC con un nombre llano y sus palabras
(un banco: entra / sale; los clientes: nos deben / nos pagan; Hacienda: a pagar /
a nuestro favor...). Cada cuenta pertenece a la bolsa con el prefijo más largo.

Las operaciones no se modifican: «deshacer» registra el asiento inverso y después
se apunta bien. Nota: el IVA se devenga al cobrar un anticipo de honorarios, así
que cobrar una proforma exige emitir la factura (Factura emitida + Cobro); la
«provisión de fondos» de aquí es solo para tasas y suplidos, que no llevan IVA.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from .bd import ahora, nuevo_id, transaccion, usuario_actual
from .contabilidad import Linea, ejercicio_cerrado, a_centimos, anular_asiento, registrar_asiento
from .terceros import DatoInvalido

D = Decimal

# --- Bolsas -------------------------------------------------------------------------------------

# clase → (palabra al debe, palabra al haber, saldo deudor, saldo acreedor)
PALABRAS = {
    "banco": ("entra", "sale", "hay", "en descubierto"),
    "clientes": ("nos deben", "nos pagan", "nos deben", "les debemos"),
    "suplidos": ("adelantado por el cliente", "recibido o facturado", "el cliente nos debe", "tenemos del cliente"),
    "proveedores": ("les pagamos", "les debemos", "nos deben", "les debemos"),
    "socio": ("retira", "aporta", "nos debe", "le debemos"),
    "hacienda": ("a nuestro favor", "a pagar", "nos debe", "le debemos"),
    "gastos": ("gastado", "gasto anulado", "gastado", "—"),
    "ingresos": ("ingreso anulado", "ganado", "—", "ganado"),
    "otros": ("debe", "haber", "saldo deudor", "saldo acreedor"),
}
# Bolsas de la clase «otros»: palabras llanas en lugar de «saldo deudor / acreedor».
FRASES_OTRAS = {
    "fondo": ("pérdidas acumuladas", "patrimonio de los socios"),
    "equipos": ("valor de los equipos", "—"),
    "otras": ("pendiente de aclarar", "pendiente de aclarar"),
}
CLASES = {"banco": "Bancos y caja", "clientes": "Clientes", "suplidos": "Tasas de clientes",
          "proveedores": "Proveedores", "socio": "Socios", "hacienda": "Hacienda", "gastos": "Gastos",
          "ingresos": "Ingresos", "otros": "Otras"}

BOLSAS_INICIALES = [
    # codigo, nombre, clase, cuentas
    ("banco", "Banco", "banco", "572"),
    ("caja", "Caja (efectivo)", "banco", "570"),
    ("clientes", "Clientes", "clientes", "430|438"),
    ("suplidos", "Tasas y provisiones de clientes", "suplidos", "4400"),
    ("proveedores", "Proveedores y colaboradores", "proveedores", "400|410"),
    ("hacienda_iva", "Hacienda: IVA", "hacienda", "472|477|4750|4709|4700"),
    ("hacienda_ret", "Hacienda: retenciones", "hacienda", "473|4751"),
    ("gastos", "Gastos", "gastos", "6"),
    ("ingresos", "Ingresos", "ingresos", "7"),
    ("fondo", "Fondo de la comunidad y resultados", "otros", "1"),
    ("equipos", "Equipos y mobiliario", "otros", "2"),
    ("otras", "Otras cuentas", "otros", "4|5"),
]

CUENTAS_NUEVAS = [
    ("118", "Aportaciones de los socios", "patrimonio"),
    ("438", "Anticipos de clientes", "pasivo"),
    ("6291", "Gastos de representación", "gasto"),
    ("6292", "Gastos de manutención en desplazamientos", "gasto"),
    ("678", "Gastos excepcionales y donaciones", "gasto"),
    ("4400", "Deudores por suplidos y provisiones de clientes", "activo"),
    ("206", "Aplicaciones informáticas", "activo"),
    ("2806", "Amortización acumulada de aplicaciones informáticas", "activo"),
    ("214", "Utillaje", "activo"),
    ("2814", "Amortización acumulada de utillaje", "activo"),
    ("215", "Otras instalaciones", "activo"),
    ("2815", "Amortización acumulada de otras instalaciones", "activo"),
    ("4700", "HP deudora por IVA a devolver", "activo"),
    ("668", "Diferencias negativas de cambio", "gasto"),
    ("768", "Diferencias positivas de cambio", "ingreso"),
]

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


def sembrar(con) -> None:
    con.executemany("INSERT OR IGNORE INTO cuentas (codigo, nombre, tipo) VALUES (?, ?, ?)", CUENTAS_NUEVAS)
    con.executemany(
        "INSERT OR IGNORE INTO bolsas (codigo, nombre, clase, cuentas, orden) VALUES (?, ?, ?, ?, ?)",
        [(c, n, k, cu, (i + 1) * 10) for i, (c, n, k, cu) in enumerate(BOLSAS_INICIALES)])


def bolsas(con, clase: str | None = None, *, todas: bool = False):
    sql, params = "SELECT * FROM bolsas WHERE 1 = 1", []
    if not todas:
        sql += " AND activa = 1"
    if clase:
        sql += " AND clase = ?"
        params.append(clase)
    return con.execute(sql + " ORDER BY orden, nombre", params).fetchall()


def _bolsa(con, codigo: str):
    b = con.execute("SELECT * FROM bolsas WHERE codigo = ?", (codigo,)).fetchone()
    if b is None:
        raise DatoInvalido("Esa bolsa no existe.")
    return b


def _cuenta_de(bolsa) -> str:
    """Cuenta en la que se apunta una bolsa (su primer prefijo)."""
    return bolsa["cuentas"].split("|")[0]


def cuenta_resultado(socio) -> str:
    """Cuenta de retribución y resultado de un socio (557x): sueldos, pagos a cuenta y su parte del
    beneficio. La 551x es su cuenta corriente: lo que adelanta o cobra por CEREN, préstamos..."""
    partes = socio["cuentas"].split("|")
    return partes[1] if len(partes) > 1 else partes[0]


def _cuenta_resultado_nueva(con, nombre: str) -> str:
    return _nueva_subcuenta(con, "557", f"Retribución y resultado de {nombre}", "pasivo")


def _cuenta_aportaciones_nueva(con, nombre: str) -> str:
    return _nueva_subcuenta(con, "118", f"Aportaciones de {nombre}", "patrimonio")


def cuentas_aportaciones_socios(con) -> None:
    """Socios sin cuenta de aportaciones (lo que pagan de su bolsillo y CEREN no les devuelve): se les crea."""
    for s in bolsas(con, "socio", todas=True):
        if not s["cuenta_aportaciones"]:
            con.execute("UPDATE bolsas SET cuenta_aportaciones = ? WHERE codigo = ?",
                        (_cuenta_aportaciones_nueva(con, s["nombre"]), s["codigo"]))


def separar_cuentas_socios(con) -> None:
    """Socios dados de alta con una sola cuenta: se les añade la de retribución y resultado."""
    for s in bolsas(con, "socio", todas=True):
        if "|" not in s["cuentas"]:
            con.execute("UPDATE bolsas SET cuentas = ? WHERE codigo = ?",
                        (f"{s['cuentas']}|{_cuenta_resultado_nueva(con, s['nombre'])}", s["codigo"]))


def bolsa_de_cuenta(cuenta: str, lista) -> dict | None:
    mejor, largo = None, -1
    for b in lista:
        for p in b["cuentas"].split("|"):
            if cuenta.startswith(p) and len(p) > largo:
                mejor, largo = b, len(p)
    return mejor


def _nueva_subcuenta(con, raiz: str, nombre: str, tipo: str) -> str:
    usadas = {f[0] for f in con.execute("SELECT codigo FROM cuentas WHERE codigo LIKE ?", (raiz + "_",))}
    for n in range(1, 10):
        if f"{raiz}{n}" not in usadas:
            codigo = f"{raiz}{n}"
            con.execute("INSERT INTO cuentas (codigo, nombre, tipo) VALUES (?, ?, ?)", (codigo, nombre, tipo))
            return codigo
    raise DatoInvalido("No caben más cuentas de ese tipo (máximo 9).")


def _codigo_bolsa(nombre: str, prefijo: str) -> str:
    import unicodedata

    t = unicodedata.normalize("NFKD", nombre).encode("ascii", "ignore").decode().lower()
    return prefijo + re.sub(r"[^a-z0-9]+", "_", t).strip("_")


def nuevo_banco(con, nombre: str) -> str:
    """Añade un banco (o tarjeta, o caja) como bolsa con su propia subcuenta 572x."""
    nombre = (nombre or "").strip()
    if not nombre:
        raise DatoInvalido("Escribe el nombre del banco.")
    codigo = _codigo_bolsa(nombre, "banco_")
    if con.execute("SELECT 1 FROM bolsas WHERE codigo = ?", (codigo,)).fetchone():
        raise DatoInvalido(f"Ya existe el banco {nombre}.")
    with transaccion(con):
        cuenta = _nueva_subcuenta(con, "572", f"Banco {nombre}", "activo")
        con.execute("INSERT INTO bolsas (codigo, nombre, clase, cuentas, orden) VALUES (?, ?, 'banco', ?, 5)",
                    (codigo, nombre, cuenta))
    return codigo


def _participacion(texto) -> str | None:
    t = (str(texto) if texto is not None else "").strip().replace("%", "").replace(",", ".")
    if not t:
        return None
    try:
        v = D(t)
    except Exception as exc:
        raise DatoInvalido(f"Participación: «{texto}» no es un porcentaje.") from exc
    if not 0 < v <= 100:
        raise DatoInvalido("La participación debe estar entre 0 y 100 %.")
    return format(v.normalize(), "f")


def participaciones(con) -> dict:
    """Suma de las participaciones de los socios activos y aviso si no llega o pasa del 100 %."""
    socios = bolsas(con, "socio")
    suma = sum((D(s["participacion"]) for s in socios if s["participacion"]), D(0))
    faltan = [s["nombre"] for s in socios if not s["participacion"]]
    aviso = None
    if faltan:
        aviso = "Falta la participación de " + ", ".join(faltan) + "."
    elif socios and suma != 100:
        aviso = f"Las participaciones suman {_p(suma / 100)} %, no el 100 %."
    return {"suma": suma, "aviso": aviso}


def nuevo_socio(con, nombre: str, participacion=None) -> str:
    nombre = (nombre or "").strip()
    if not nombre:
        raise DatoInvalido("Escribe el nombre del socio.")
    participacion = _participacion(participacion)
    if participacion is None:
        raise DatoInvalido("Indica la participación del socio en la comunidad (por ejemplo, 50 %).")
    codigo = _codigo_bolsa(nombre, "socio_")
    if con.execute("SELECT 1 FROM bolsas WHERE codigo = ?", (codigo,)).fetchone():
        raise DatoInvalido(f"Ya existe el socio {nombre}.")
    with transaccion(con):
        cuenta = _nueva_subcuenta(con, "551", f"Cuenta corriente con {nombre}", "activo")
        cuenta = f"{cuenta}|{_cuenta_resultado_nueva(con, nombre)}"
        con.execute("INSERT INTO bolsas (codigo, nombre, clase, cuentas, orden, participacion, cuenta_aportaciones)"
                    " VALUES (?, ?, 'socio', ?, 50, ?, ?)",
                    (codigo, nombre, cuenta, participacion, _cuenta_aportaciones_nueva(con, nombre)))
    return codigo


def cambiar_bolsa(con, codigo: str, *, nombre: str | None = None, activa: bool | None = None,
                  participacion=None, nif: str | None = None, nombre_fiscal: str | None = None,
                  domicilio: str | None = None, cp: str | None = None) -> None:
    b = _bolsa(con, codigo)
    with transaccion(con):
        if b["clase"] == "socio" and domicilio is not None:
            con.execute("UPDATE bolsas SET domicilio = ? WHERE codigo = ?", (domicilio.strip() or None, codigo))
        if b["clase"] == "socio" and cp is not None:
            if cp.strip() and not re.fullmatch(r"\d{5}", cp.strip()):
                raise DatoInvalido(f"Código postal de {b['nombre']}: cinco cifras.")
            con.execute("UPDATE bolsas SET cp = ? WHERE codigo = ?", (cp.strip() or None, codigo))
        if b["clase"] == "socio" and nif is not None:
            from . import nif as nifmod

            valor = None
            if nif.strip():
                try:
                    valor = nifmod.validar(nif).valor
                except nifmod.NifInvalido as exc:
                    raise DatoInvalido(f"NIF de {b['nombre']}: {exc}") from exc
            con.execute("UPDATE bolsas SET nif = ? WHERE codigo = ?", (valor, codigo))
        if b["clase"] == "socio" and nombre_fiscal is not None:
            con.execute("UPDATE bolsas SET nombre_fiscal = ? WHERE codigo = ?", (nombre_fiscal.strip() or None, codigo))
        if participacion is not None and b["clase"] == "socio":
            con.execute("UPDATE bolsas SET participacion = ? WHERE codigo = ?", (_participacion(participacion), codigo))
        if nombre is not None:
            if not nombre.strip():
                raise DatoInvalido("El nombre no puede quedar vacío.")
            con.execute("UPDATE bolsas SET nombre = ? WHERE codigo = ?", (nombre.strip(), codigo))
        if activa is not None:
            con.execute("UPDATE bolsas SET activa = ? WHERE codigo = ?", (int(activa), codigo))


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


# --- Cálculo ----------------------------------------------------------------------------------------

def _r(x: Decimal) -> int:
    return int(x.quantize(D(1), rounding=ROUND_HALF_UP))


def _p(fraccion: Decimal) -> str:
    """0,21 → «21»; 0,105 → «10,5»."""
    return format((fraccion * 100).normalize(), "f").replace(".", ",")


def _eur(cent: int) -> str:
    """123456 → «1.234,56»."""
    signo, cent = ("-" if cent < 0 else ""), abs(cent)
    entero = f"{cent // 100:,}".replace(",", ".")
    return f"{signo}{entero},{cent % 100:02d}"


def _linea_iva(lado: str, base: int, pct: Decimal, cuota: int, deducible: bool = True,
               inversion: bool = False, regimen: str = "interior") -> dict:
    return {"lado": lado, "base_cent": base, "pct": _p(pct), "cuota_cent": cuota,
            "deducible": int(deducible), "inversion": int(inversion), "regimen": regimen}


def leer_lineas_iva(texto: str | None) -> list[tuple[int, Decimal]]:
    """«100,00:21;50:10» → [(10000, 0.21), (5000, 0.10)]. Las líneas sin base se ignoran."""
    lineas = []
    for trozo in (texto or "").split(";"):
        if ":" not in trozo:
            continue
        base, pct = trozo.split(":", 1)
        if not base.strip():
            continue
        lineas.append((_importe(base, "La base"), _pct(pct or "0", "El IVA")))
    return lineas


def _pct(texto: str | None, nombre: str) -> Decimal:
    t = (texto or "0").strip().replace("%", "").replace(",", ".") or "0"
    try:
        v = D(t)
    except Exception as exc:
        raise DatoInvalido(f"{nombre}: «{texto}» no es un porcentaje.") from exc
    if not 0 <= v <= 100:
        raise DatoInvalido(f"{nombre} debe estar entre 0 y 100.")
    return v / 100


def _importe(texto: str | None, nombre: str, opcional: bool = False) -> int:
    if not (texto or "").strip():
        if opcional:
            return 0
        raise DatoInvalido(f"Falta: {nombre}.")
    v = a_centimos(texto)
    if v < 0:
        raise DatoInvalido(f"{nombre} no puede ser negativo.")
    if v == 0 and not opcional:
        raise DatoInvalido(f"{nombre} debe ser mayor que cero.")
    return v


def desglose_desde_total(total: int, iva: Decimal, ret: Decimal) -> tuple[int, int, int]:
    """Base, IVA y retención de una factura conocido su total a pagar (base + IVA − retención)."""
    if total <= 0:
        return 0, 0, 0
    base = _r(D(total) / (1 + iva - ret))
    cuota_iva, cuota_ret = _r(base * iva), _r(base * ret)
    base = total - cuota_iva + cuota_ret   # cuadra al céntimo con el total
    return base, cuota_iva, cuota_ret


def pendiente_compensar(con, trimestre: str) -> int:
    """Casilla 110 del 303: lo que quedó a compensar (4709) de los 303 de trimestres anteriores.

    Cuenta por el trimestre declarado, no por la fecha: el 303 del 1T se presenta en abril y su
    «a compensar» queda con fecha del 2T. Se suman también los saldos de 4709 anteriores que no
    vienen de un 303 (saldos iniciales, migración).
    """
    desde, _ = trimestre_fechas(trimestre)
    de_303 = con.execute(
        """SELECT COALESCE(SUM(ap.debe_cent - ap.haber_cent), 0) FROM apuntes ap JOIN asientos a ON a.id = ap.asiento_id
           JOIN operaciones o ON o.asiento_id IN (a.id, a.anula_a)
           WHERE ap.cuenta = '4709' AND o.tipo = 'impuesto_303' AND o.referencia < ?""", (trimestre,)).fetchone()[0]
    otros = con.execute(
        """SELECT COALESCE(SUM(ap.debe_cent - ap.haber_cent), 0) FROM apuntes ap JOIN asientos a ON a.id = ap.asiento_id
           WHERE ap.cuenta = '4709' AND a.fecha < ? AND NOT EXISTS (SELECT 1 FROM operaciones o
             WHERE o.tipo = 'impuesto_303' AND o.asiento_id IN (a.id, a.anula_a))""", (desde,)).fetchone()[0]
    return max(de_303 + otros, 0)


def _dia_antes(fecha: str) -> str:
    from datetime import timedelta

    return (date.fromisoformat(fecha) - timedelta(days=1)).isoformat()


def trimestre_fechas(trimestre: str) -> tuple[str, str]:
    """«2026-3T» → ('2026-07-01', '2026-09-30')."""
    m = re.fullmatch(r"(\d{4})-([1-4])T", (trimestre or "").strip())
    if not m:
        raise DatoInvalido("El trimestre debe ser AAAA-nT (p. ej. 2026-3T).")
    anio, t = int(m.group(1)), int(m.group(2))
    fin = {1: "03-31", 2: "06-30", 3: "09-30", 4: "12-31"}[t]
    return f"{anio}-{3 * t - 2:02d}-01", f"{anio}-{fin}"


def trimestres_recientes(hoy: date | None = None, n: int = 6) -> list[str]:
    hoy = hoy or date.today()
    a, t = hoy.year, (hoy.month - 1) // 3 + 1
    lista = []
    for _ in range(n):
        lista.append(f"{a}-{t}T")
        a, t = (a, t - 1) if t > 1 else (a - 1, 4)
    return lista


def _movimiento(con, cuentas: list[str], desde: str, hasta: str, *, sin_liquidaciones: bool = False) -> int:
    """Debe − haber de unas cuentas (exactas) entre dos fechas.

    Con `sin_liquidaciones`, sin contar los pagos del 303 y del 111 (ni sus anulaciones): el pago del
    trimestre anterior cae dentro de este y no debe restar en lo que se liquida ahora.
    """
    huecos = ",".join("?" for _ in cuentas)
    filtro = ""
    if sin_liquidaciones:
        filtro = """ AND NOT EXISTS (SELECT 1 FROM operaciones o WHERE o.tipo IN ('impuesto_303', 'impuesto_111')
                                       AND o.asiento_id IN (a.id, a.anula_a))"""
    return con.execute(
        f"""SELECT COALESCE(SUM(ap.debe_cent - ap.haber_cent), 0) FROM apuntes ap JOIN asientos a ON a.id = ap.asiento_id
            WHERE ap.cuenta IN ({huecos}) AND a.fecha BETWEEN ? AND ?{filtro}""", (*cuentas, desde, hasta)).fetchone()[0]


def pendiente_de(con, op) -> int:
    """Lo que queda por cobrar (factura) o por pagar (gasto) de una operación."""
    hecho = con.execute("SELECT COALESCE(SUM(importe_cent), 0) FROM operaciones WHERE vinculo_id = ? AND estado = 'activa'",
                        (op["id"],)).fetchone()[0]
    return op["importe_cent"] - hecho


def pendientes(con, tipo: str):
    """Facturas emitidas por cobrar (tipo factura_emitida) o gastos por pagar (gasto_factura: también
    las compras internacionales)."""
    tipos = TIPOS_A_PAGAR if tipo == "gasto_factura" else (tipo,)
    filas = con.execute(
        f"""SELECT o.*, t.nombre AS tercero, e.codigo AS expediente FROM operaciones o
           LEFT JOIN terceros t ON t.id = o.tercero_id LEFT JOIN expedientes e ON e.id = o.expediente_id
           WHERE o.tipo IN ({', '.join('?' for _ in tipos)}) AND o.pendiente = 1 AND o.estado = 'activa'
           ORDER BY o.fecha""", tipos).fetchall()
    return [(f, p) for f in filas if (p := pendiente_de(con, f)) > 0]


@dataclass
class Plan:
    tipo: str
    fecha: str
    concepto: str
    importe_cent: int
    lineas: list[Linea]
    expediente_id: str | None = None
    tercero_id: str | None = None
    referencia: str | None = None
    vinculo_id: str | None = None
    pendiente: bool = False
    grupo: str | None = None
    detalle: list[tuple[str, int]] = field(default_factory=list)   # base, IVA, retención... para enseñar
    iva: list[dict] = field(default_factory=list)       # líneas de IVA por tipo (libros registro, 303, 390)
    bien: dict | None = None                            # bien de inversión que se da de alta
    datos_extra: dict = field(default_factory=dict)     # se guardan junto a lo escrito en el formulario
    avisos: list[str] = field(default_factory=list)     # se enseñan antes de apuntar (no impiden apuntar)


def _fecha(datos) -> str:
    f = (datos.get("fecha") or "").strip() or date.today().isoformat()
    try:
        date.fromisoformat(f)
    except ValueError as exc:
        raise DatoInvalido("La fecha debe ser AAAA-MM-DD.") from exc
    return f


def _banco(con, codigo: str | None, etiqueta: str, clases=("banco",)):
    if not codigo:
        raise DatoInvalido(f"Falta: {etiqueta}.")
    b = _bolsa(con, codigo)
    if b["clase"] not in clases:
        raise DatoInvalido(f"{etiqueta}: elige un banco{' o un socio' if 'socio' in clases else ''}.")
    return b


def _expediente(con, id_e: str | None, obligatorio: bool = False):
    if not id_e:
        if obligatorio:
            raise DatoInvalido("Elige el expediente.")
        return None
    e = con.execute("SELECT id, codigo, titulo, cliente_id FROM expedientes WHERE id = ?", (id_e,)).fetchone()
    if e is None:
        raise DatoInvalido("Ese expediente no existe.")
    return e


def _tercero(con, id_t: str | None, obligatorio: bool, etiqueta: str):
    if not id_t:
        if obligatorio:
            raise DatoInvalido(f"Elige el {etiqueta}.")
        return None
    if not con.execute("SELECT 1 FROM terceros WHERE id = ?", (id_t,)).fetchone():
        raise DatoInvalido(f"Ese {etiqueta} no existe.")
    return id_t


def preparar(con, tipo: str, datos: dict) -> Plan:
    """Calcula el asiento de una operación sin guardar nada (sirve para «Así queda»)."""
    if tipo not in TIPOS:
        raise DatoInvalido("Tipo de operación desconocido.")
    fecha = _fecha(datos)
    concepto = (datos.get("concepto") or "").strip()
    if tipo in TIPOS_INTERNACIONALES:
        from . import internacional

        return internacional.PREPARAR[tipo](con, fecha, concepto, datos)
    g = getattr(_Preparar, tipo)
    return g(con, fecha, concepto, datos)


def _coste_gastos(con, tipo_gasto: str, desde: str, hasta: str, socio: str | None = None) -> int:
    """Lo ya apuntado en un tipo de gasto entre dos fechas (lo que resta en el resultado), opcionalmente de un socio."""
    filas = con.execute(
        """SELECT o.datos, SUM(ap.debe_cent - ap.haber_cent) AS coste FROM operaciones o
           JOIN apuntes ap ON ap.asiento_id = o.asiento_id
           WHERE o.estado = 'activa' AND ap.cuenta = ? AND o.fecha BETWEEN ? AND ? GROUP BY o.id""",
        (tipo_gasto, desde, hasta)).fetchall()
    return sum(f["coste"] for f in filas
               if socio is None or (json.loads(f["datos"]).get("socio_imputado") or "") == (socio or ""))


def _exceso_manutencion(con, fecha, coste, socio, d, detalle) -> int:
    """Comida en viaje de trabajo: en efectivo no es deducible; con medio electrónico, hasta el límite diario."""
    if not d.get("pago_electronico"):
        detalle.append(("Comida pagada en efectivo: no deducible en el IRPF", coste))
        return coste
    limite = LIMITE_MANUTENCION[bool(d.get("pernocta"))]
    ya = _coste_gastos(con, MANUTENCION, fecha, fecha, socio)
    exceso = max(0, ya + coste - limite) if ya < limite else coste
    if exceso:
        detalle.append((f"Pasa del límite diario de {_eur(limite)} € por persona: no deducible", min(exceso, coste)))
    return min(exceso, coste)


def _exceso_representacion(con, fecha, coste, detalle) -> int:
    """Atenciones a clientes: deducibles hasta el 1 % de la cifra de negocios del año (estimada con lo facturado)."""
    anio = fecha[:4]
    ingresos = -_movimiento(con, ["705"], f"{anio}-01-01", f"{anio}-12-31")
    limite = _r(D(max(ingresos, 0)) * LIMITE_REPRESENTACION)
    ya = _coste_gastos(con, "6291", f"{anio}-01-01", f"{anio}-12-31")
    exceso = min(coste, max(0, ya + coste - limite))
    if exceso:
        detalle.append((f"Pasa del 1 % de la cifra de negocios ({_eur(limite)} € con lo facturado hasta hoy): "
                        "no deducible", exceso))
    return exceso


class _Preparar:
    @staticmethod
    def factura_emitida(con, fecha, concepto, d) -> Plan:
        numero = (d.get("numero") or "").strip()
        if not numero:
            raise DatoInvalido("Falta el número de factura.")
        dup = con.execute("SELECT 1 FROM operaciones WHERE tipo = 'factura_emitida' AND referencia = ? AND estado = 'activa'",
                          (numero,)).fetchone()
        if dup:
            raise DatoInvalido(f"La factura {numero} ya está apuntada.")
        pro = None
        if d.get("proforma"):
            pro = con.execute("SELECT * FROM proformas WHERE id = ?", (d["proforma"],)).fetchone()
            if pro is None or pro["estado"] != "emitida":
                raise DatoInvalido("Esa proforma ya está sustituida por una factura o anulada.")
            if d.get("expediente") and d["expediente"] != pro["expediente_id"]:
                raise DatoInvalido(f"La proforma {pro['numero']} es de otro expediente.")
        e = _expediente(con, d.get("expediente") or (pro["expediente_id"] if pro else None))
        cliente = _tercero(con, d.get("tercero") or (e["cliente_id"] if e else None), True, "cliente")
        base = _importe(d.get("base"), "La base imponible")
        iva, ret = _pct(d.get("iva_pct"), "El IVA"), _pct(d.get("ret_pct"), "La retención")
        suplidos = _importe(d.get("suplidos"), "Los suplidos", opcional=True)
        cuota_iva, cuota_ret = _r(base * iva), _r(base * ret)
        total = base + cuota_iva - cuota_ret + suplidos
        id_e = e["id"] if e else None
        lineas = [Linea("430", debe_cent=total, tercero_id=cliente, expediente_id=id_e)]
        if cuota_ret:
            lineas.append(Linea("473", debe_cent=cuota_ret, tercero_id=cliente, expediente_id=id_e))
        lineas.append(Linea("705", haber_cent=base, tercero_id=cliente, expediente_id=id_e))
        if cuota_iva:
            lineas.append(Linea("477", haber_cent=cuota_iva, tercero_id=cliente, expediente_id=id_e))
        if suplidos:
            lineas.append(Linea("4400", haber_cent=suplidos, tercero_id=cliente, expediente_id=id_e))
        concepto = concepto or (f"{e['codigo']} {e['titulo']}" if e else "Factura")
        detalle = [("Base imponible", base), (f"IVA {_p(iva)} %", cuota_iva)]
        if cuota_ret:
            detalle.append((f"Retención {_p(ret)} %", -cuota_ret))
        if suplidos:
            detalle.append(("Suplidos", suplidos))
        detalle.append(("Total a cobrar", total))
        if pro:
            anticipo = con.execute(
                "SELECT COALESCE(SUM(importe_cent), 0) FROM operaciones WHERE tipo = 'cobro_proforma'"
                " AND estado = 'activa' AND json_extract(datos, '$.proforma') = ?", (pro["id"],)).fetchone()[0]
            detalle.append((f"Sustituye a la proforma {pro['numero']}", total))
            if anticipo:
                detalle.append(("Ya cobrado de la proforma (se aplica a la factura)", -min(anticipo, total)))
        return Plan("factura_emitida", fecha, f"Factura {numero} · {concepto}", total, lineas, id_e, cliente, numero,
                    pendiente=True, detalle=detalle,
                    iva=[_linea_iva("repercutido", base, iva, cuota_iva)],
                    datos_extra={"proforma": pro["id"]} if pro else {})

    @staticmethod
    def cobro(con, fecha, concepto, d) -> Plan:
        f = con.execute("SELECT * FROM operaciones WHERE id = ? AND tipo = 'factura_emitida' AND estado = 'activa'",
                        (d.get("factura") or "",)).fetchone()
        if f is None:
            raise DatoInvalido("Elige la factura que se cobra.")
        pend = pendiente_de(con, f)
        importe = _importe(d.get("importe"), "El importe", opcional=True) or pend
        if pend <= 0:
            raise DatoInvalido(f"La factura {f['referencia']} ya está cobrada.")
        if importe > pend:
            raise DatoInvalido(f"Solo quedan {pend / 100:.2f} € por cobrar de la factura {f['referencia']}.")
        b = _banco(con, d.get("banco"), "Dónde entra", ("banco", "socio"))
        lineas = [Linea(_cuenta_de(b), debe_cent=importe, expediente_id=f["expediente_id"]),
                  Linea("430", haber_cent=importe, tercero_id=f["tercero_id"], expediente_id=f["expediente_id"])]
        return Plan("cobro", fecha, concepto or f"Cobro factura {f['referencia']}", importe, lineas,
                    f["expediente_id"], f["tercero_id"], f["referencia"], vinculo_id=f["id"],
                    detalle=[("Pendiente antes", pend), ("Cobrado", importe), ("Queda", pend - importe)])

    @staticmethod
    def cobro_proforma(con, fecha, concepto, d) -> Plan:
        from . import proformas

        p = con.execute("SELECT * FROM proformas WHERE id = ?", (d.get("proforma") or "",)).fetchone()
        if p is None:
            raise DatoInvalido("Elige la proforma que se cobra.")
        if p["estado"] != "emitida":
            raise DatoInvalido(f"La proforma {p['numero']} ya está facturada o anulada: apunta el cobro de su factura.")
        pend = p["total_cent"] - proformas.cobrado(con, p["id"])
        if pend <= 0:
            raise DatoInvalido(f"La proforma {p['numero']} ya está cobrada entera.")
        importe = _importe(d.get("importe"), "El importe", opcional=True) or pend
        e = con.execute("SELECT cliente_id FROM expedientes WHERE id = ?", (p["expediente_id"],)).fetchone()
        b = _banco(con, d.get("banco"), "Dónde entra", ("banco", "socio"))
        lineas = [Linea(_cuenta_de(b), debe_cent=importe, expediente_id=p["expediente_id"]),
                  Linea("438", haber_cent=importe, tercero_id=e["cliente_id"], expediente_id=p["expediente_id"])]
        detalle = [("Total de la proforma", p["total_cent"]), ("Cobrado ahora", importe),
                   ("Queda por cobrar", pend - importe),
                   ("Aviso: el IVA ya se ha devengado; emite la factura en la AEAT", importe)]
        return Plan("cobro_proforma", fecha, concepto or f"Cobro proforma {p['numero']}", importe, lineas,
                    p["expediente_id"], e["cliente_id"], p["numero"], detalle=detalle,
                    datos_extra={"proforma": p["id"]})

    @staticmethod
    def provision_tasas(con, fecha, concepto, d) -> Plan:
        e = _expediente(con, d.get("expediente"), obligatorio=True)
        cliente = _tercero(con, d.get("tercero") or e["cliente_id"], False, "cliente")
        importe = _importe(d.get("importe"), "El importe")
        b = _banco(con, d.get("banco"), "Dónde entra", ("banco", "socio"))
        lineas = [Linea(_cuenta_de(b), debe_cent=importe, expediente_id=e["id"]),
                  Linea("4400", haber_cent=importe, tercero_id=cliente, expediente_id=e["id"])]
        return Plan("provision_tasas", fecha, concepto or f"Dinero para tasas · {e['codigo']}", importe, lineas,
                    e["id"], cliente)

    @staticmethod
    def pago_tasa_cliente(con, fecha, concepto, d) -> Plan:
        e = _expediente(con, d.get("expediente"), obligatorio=True)
        cliente = _tercero(con, d.get("tercero") or e["cliente_id"], False, "cliente")
        importe = _importe(d.get("importe"), "El importe")
        b = _banco(con, d.get("banco"), "De dónde sale", ("banco", "socio"))
        lineas = [Linea("4400", debe_cent=importe, tercero_id=cliente, expediente_id=e["id"]),
                  Linea(_cuenta_de(b), haber_cent=importe, expediente_id=e["id"])]
        return Plan("pago_tasa_cliente", fecha, concepto or f"Tasa por cuenta del cliente · {e['codigo']}", importe,
                    lineas, e["id"], cliente)

    @staticmethod
    def _gasto(con, fecha, concepto, d, con_factura: bool) -> Plan:
        if not con_factura and not concepto:
            raise DatoInvalido("Escribe el concepto del gasto.")
        ret = _pct(d.get("ret_pct"), "La retención") if con_factura else D(0)
        varios = leer_lineas_iva(d.get("lineas")) if con_factura else []
        if varios:
            # varios tipos de IVA: una base por tipo; el total sale de sumar
            tramos = [(b, p, _r(D(b) * p)) for b, p in varios]
            base = sum(b for b, _, _ in tramos)
            cuota_iva = sum(c for _, _, c in tramos)
            cuota_ret = _r(base * ret)
            total = base + cuota_iva - cuota_ret
            escrito = _importe(d.get("total"), "El total", opcional=True)
            if escrito and abs(escrito - total) > len(tramos):
                raise DatoInvalido(f"El total de la factura ({_eur(escrito)} €) no coincide con el calculado "
                                   f"con las bases ({_eur(total)} €). Revisa las bases y los tipos.")
        else:
            total = _importe(d.get("total"), "El importe")
            iva = _pct(d.get("iva_pct"), "El IVA") if con_factura else D(0)
            base, cuota_iva, cuota_ret = desglose_desde_total(total, iva, ret)
            tramos = [(base, iva, cuota_iva)] if con_factura else []
        tipo_gasto = d.get("tipo_gasto") or ""
        if tipo_gasto not in TIPOS_GASTO:
            raise DatoInvalido("Elige el tipo de gasto.")
        grupo = d.get("grupo") or "comunes"
        if grupo not in GRUPOS_GASTO:
            raise DatoInvalido("Grupo de gasto desconocido.")
        e = _expediente(con, d.get("expediente"))
        id_e = e["id"] if e else None
        proveedor = _tercero(con, d.get("tercero"), False, "proveedor")
        imputado = d.get("socio_imputado") or None
        if imputado:
            _banco(con, imputado, "Gasto de un socio", ("socio",))
        no_deducible = bool(d.get("no_deducible")) or tipo_gasto in NO_DEDUCIBLES
        justificante = d.get("justificante") or ("factura" if con_factura else "recibo")
        if justificante not in JUSTIFICANTES:
            raise DatoInvalido("Tipo de justificante desconocido.")
        # El IVA solo se deduce con factura (o ticket con el NIF de CEREN) y nunca en atenciones a clientes
        # ni en la actividad exenta: si no, va al gasto.
        deducible = grupo != "exenta" and justificante != "ticket" and tipo_gasto not in IVA_NO_DEDUCIBLE
        inversion = tipo_gasto in CLASES_BIEN
        coste = base + (0 if deducible else cuota_iva)
        lineas = [Linea(tipo_gasto, debe_cent=coste, tercero_id=proveedor, expediente_id=id_e)]
        if cuota_iva and deducible:
            lineas.append(Linea("472", debe_cent=cuota_iva, tercero_id=proveedor))
        if cuota_ret:
            lineas.append(Linea("4751", haber_cent=cuota_ret, tercero_id=proveedor))
        pagador = d.get("banco") or ""
        if pagador == "pendiente":
            if not con_factura:
                raise DatoInvalido("Un gasto sin factura se apunta cuando se paga.")
            lineas.append(Linea("410", haber_cent=total, tercero_id=proveedor, expediente_id=id_e))
        else:
            b = _banco(con, pagador, "Pagado desde", ("banco", "socio"))
            if d.get("asume_socio") and b["clase"] != "socio":
                raise DatoInvalido("«Lo asume el socio» solo vale si lo ha pagado un socio de su bolsillo.")
            if b["clase"] == "socio" and d.get("asume_socio"):
                # Factura a nombre de CEREN que paga y asume el socio: CEREN no le debe nada;
                # lo pagado es una aportación suya a la comunidad.
                lineas.append(Linea(b["cuenta_aportaciones"] or "118", haber_cent=total,
                                    concepto=f"Gasto asumido por {b['nombre']}"))
            else:
                lineas.append(Linea(_cuenta_de(b), haber_cent=total, expediente_id=id_e))
        numero = (d.get("numero") or "").strip() or None
        nombre = concepto or TIPOS_GASTO[tipo_gasto]
        detalle = [("Base" + (" (suma de las bases)" if len(tramos) > 1 else ""), base)]
        if con_factura:
            nota = "" if deducible else " (no deducible: va al gasto)"
            if len(tramos) > 1:
                detalle += [(f"IVA {_p(p)} % de {_eur(b)} €" + nota, c) for b, p, c in tramos]
            else:
                detalle.append((f"IVA {_p(tramos[0][1])} %" + nota, cuota_iva))
        if cuota_ret:
            detalle.append((f"Retención {_p(ret)} % (la ingresamos con el 111)", -cuota_ret))
        detalle.append(("Total a pagar", total))
        if imputado:
            detalle.append((f"A nombre de {_bolsa(con, imputado)['nombre']} (lo paga CEREN)", coste))
        importe_no_deducible = coste if no_deducible else 0
        if tipo_gasto == MANUTENCION and not no_deducible:
            importe_no_deducible = _exceso_manutencion(con, fecha, coste, imputado, d, detalle)
        elif tipo_gasto == "6291" and not no_deducible:
            importe_no_deducible = _exceso_representacion(con, fecha, coste, detalle)
        if cuota_iva and not deducible and con_factura and grupo != "exenta":
            detalle.append(("IVA no deducible: " + ("ticket sin el NIF de CEREN" if justificante == "ticket"
                                                     else "atenciones a clientes"), cuota_iva))
        if no_deducible:
            detalle.append(("No deducible en el IRPF (cuenta en el resultado, no en los impuestos)", coste))
        bien = None
        if inversion:
            clase, pct, _ = CLASES_BIEN[tipo_gasto]
            escaso = coste <= ESCASO_VALOR_CENT
            bien = {"nombre": nombre, "cuenta": tipo_gasto, "fecha_alta": fecha, "valor_cent": coste,
                    "pct_anual": "100" if escaso else pct, "escaso_valor": int(escaso)}
            detalle.append((f"Bien de inversión ({clase.lower()}): " + (
                "de escaso valor, se amortiza entero este año" if escaso else f"se amortiza al {pct} % anual"), coste))
        return Plan("gasto_factura" if con_factura else "gasto_sin_factura", fecha,
                    nombre + (f" · factura {numero}" if numero else ""), total, lineas, id_e, proveedor, numero,
                    pendiente=pagador == "pendiente", grupo=grupo, detalle=detalle,
                    iva=[_linea_iva("soportado", b, p, c, deducible, inversion) for b, p, c in tramos], bien=bien,
                    datos_extra={"socio_imputado": imputado or "", "no_deducible": "1" if no_deducible else "",
                                 "importe_no_deducible": importe_no_deducible, "justificante": justificante})

    @staticmethod
    def gasto_factura(con, fecha, concepto, d) -> Plan:
        return _Preparar._gasto(con, fecha, concepto, d, True)

    @staticmethod
    def gasto_sin_factura(con, fecha, concepto, d) -> Plan:
        return _Preparar._gasto(con, fecha, concepto, d, False)

    @staticmethod
    def pago_proveedor(con, fecha, concepto, d) -> Plan:
        g = con.execute(f"SELECT * FROM operaciones WHERE id = ? AND tipo IN ({', '.join('?' for _ in TIPOS_A_PAGAR)})"
                        " AND pendiente = 1 AND estado = 'activa'", (d.get("gasto") or "", *TIPOS_A_PAGAR)).fetchone()
        if g is None:
            raise DatoInvalido("Elige el gasto pendiente que se paga.")
        pend = pendiente_de(con, g)
        importe = _importe(d.get("importe"), "El importe", opcional=True) or pend
        if pend <= 0:
            raise DatoInvalido("Ese gasto ya está pagado.")
        moneda = json.loads(g["datos"]).get("moneda") or "EUR"
        b = _banco(con, d.get("banco"), "De dónde sale", ("banco", "socio"))
        if d.get("liquida") and moneda != "EUR":
            # Factura en otra moneda: se salda entera; lo que el banco cargó de más o de menos
            # respecto a lo apuntado al cambio de la factura es diferencia de cambio (668 / 768).
            diferencia = importe - pend
            lineas = [Linea("410", debe_cent=pend, tercero_id=g["tercero_id"], expediente_id=g["expediente_id"]),
                      Linea(_cuenta_de(b), haber_cent=importe, expediente_id=g["expediente_id"])]
            if diferencia > 0:
                lineas.append(Linea("668", debe_cent=diferencia))
            elif diferencia < 0:
                lineas.append(Linea("768", haber_cent=-diferencia))
            detalle = [("Pendiente (al cambio de la factura)", pend), (f"Cargado por el banco (factura en {moneda})", importe),
                       ("Diferencia de cambio: " + ("pérdida" if diferencia > 0 else "ganancia"), abs(diferencia)),
                       ("Queda", 0)]
            return Plan("pago_proveedor", fecha, concepto or f"Pago: {g['concepto']}", pend, lineas,
                        g["expediente_id"], g["tercero_id"], g["referencia"], vinculo_id=g["id"], detalle=detalle,
                        datos_extra={"pagado_banco_cent": importe, "diferencia_cambio_cent": diferencia})
        if importe > pend:
            raise DatoInvalido(f"Solo quedan {pend / 100:.2f} € por pagar de ese gasto."
                               + (" Si la factura es en otra moneda, marca «Salda la factura»." if moneda != "EUR" else ""))
        lineas = [Linea("410", debe_cent=importe, tercero_id=g["tercero_id"], expediente_id=g["expediente_id"]),
                  Linea(_cuenta_de(b), haber_cent=importe, expediente_id=g["expediente_id"])]
        return Plan("pago_proveedor", fecha, concepto or f"Pago: {g['concepto']}", importe, lineas,
                    g["expediente_id"], g["tercero_id"], g["referencia"], vinculo_id=g["id"],
                    detalle=[("Pendiente antes", pend), ("Pagado", importe), ("Queda", pend - importe)])

    @staticmethod
    def traspaso(con, fecha, concepto, d) -> Plan:
        o, de = _banco(con, d.get("origen"), "Sale de"), _banco(con, d.get("destino"), "Entra en")
        if o["codigo"] == de["codigo"]:
            raise DatoInvalido("El origen y el destino son el mismo.")
        importe = _importe(d.get("importe"), "El importe")
        return Plan("traspaso", fecha, concepto or f"Traspaso {o['nombre']} → {de['nombre']}", importe,
                    [Linea(_cuenta_de(de), debe_cent=importe), Linea(_cuenta_de(o), haber_cent=importe)])

    @staticmethod
    def _socio(con, fecha, concepto, d, retira: bool) -> Plan:
        s = _banco(con, d.get("socio"), "Socio", ("socio",))
        b = _banco(con, d.get("banco"), "Banco")
        importe = _importe(d.get("importe"), "El importe")
        # Retirada a cuenta del beneficio → cuenta de resultado (557x); préstamos, devoluciones y
        # aportaciones → cuenta corriente (551x).
        cs = cuenta_resultado(s) if retira and not d.get("corriente") else _cuenta_de(s)
        cb = _cuenta_de(b)
        lineas = ([Linea(cs, debe_cent=importe), Linea(cb, haber_cent=importe)] if retira
                  else [Linea(cb, debe_cent=importe), Linea(cs, haber_cent=importe)])
        return Plan("socio_retira" if retira else "socio_aporta", fecha,
                    concepto or f"{'Retirada' if retira else 'Aportación'} de {s['nombre']}", importe, lineas)

    @staticmethod
    def socio_retira(con, fecha, concepto, d) -> Plan:
        return _Preparar._socio(con, fecha, concepto, d, True)

    @staticmethod
    def socio_aporta(con, fecha, concepto, d) -> Plan:
        return _Preparar._socio(con, fecha, concepto, d, False)

    @staticmethod
    def _impuesto(con, fecha, d, modelo: str) -> Plan:
        trimestre = (d.get("trimestre") or "").strip()
        desde, hasta = trimestre_fechas(trimestre)
        if d.get("rectificativa"):
            return _Preparar._impuesto_rectificativa(con, fecha, d, modelo, trimestre, desde, hasta)
        if con.execute("SELECT 1 FROM operaciones WHERE tipo = ? AND referencia = ? AND estado = 'activa'",
                       (f"impuesto_{modelo}", trimestre)).fetchone():
            raise DatoInvalido(f"El modelo {modelo} de {trimestre} ya está apuntado.")
        b = _banco(con, d.get("banco"), "De dónde sale", ("banco", "socio"))
        if modelo == "303":
            repercutido = -_movimiento(con, ["477"], desde, hasta, sin_liquidaciones=True)
            soportado = _movimiento(con, ["472"], desde, hasta, sin_liquidaciones=True)
            if not repercutido and not soportado:
                raise DatoInvalido(f"No hay IVA apuntado en {trimestre}.")
            resultado = repercutido - soportado
            # Casillas 110 y 78: lo que quedó a compensar de trimestres anteriores (4709) y lo que se aplica ahora
            pendiente = pendiente_compensar(con, trimestre)
            compensado = _importe(d.get("compensar"), "Lo que se compensa", opcional=True) or 0
            if compensado > pendiente:
                raise DatoInvalido(f"Solo quedan {_eur(pendiente)} € a compensar de trimestres anteriores.")
            if compensado > max(resultado, 0):
                raise DatoInvalido("No se puede compensar más de lo que sale a pagar este trimestre.")
            final = resultado - compensado
            devolver = d.get("negativo") == "devolver"
            if devolver and (final >= 0 or not trimestre.endswith("4T")):
                raise DatoInvalido("La devolución solo se pide en el 4T y cuando el resultado sale negativo.")
            lineas = []
            if repercutido:
                lineas.append(Linea("477", debe_cent=repercutido) if repercutido > 0 else Linea("477", haber_cent=-repercutido))
            if soportado:
                lineas.append(Linea("472", haber_cent=soportado) if soportado > 0 else Linea("472", debe_cent=-soportado))
            if compensado:
                lineas.append(Linea("4709", haber_cent=compensado))
            if final > 0:
                lineas.append(Linea(_cuenta_de(b), haber_cent=final))
            elif final < 0:
                lineas.append(Linea("4700" if devolver else "4709", debe_cent=-final))
            detalle = [("IVA cobrado a clientes", repercutido), ("IVA pagado a proveedores", -soportado)]
            if compensado:
                detalle.append(("Compensado de trimestres anteriores", -compensado))
            detalle.append(("A pagar" if final >= 0 else ("A devolver" if devolver else "A compensar"), final))
            return Plan("impuesto_303", fecha, f"IVA {trimestre} (modelo 303)", max(final, 0), lineas,
                        referencia=trimestre, detalle=detalle,
                        datos_extra={"compensado_cent": compensado, "pendiente_cent": pendiente})
        retenciones = -_movimiento(con, ["4751"], desde, hasta, sin_liquidaciones=True)
        if retenciones <= 0:
            raise DatoInvalido(f"No hay retenciones practicadas en {trimestre}.")
        return Plan("impuesto_111", fecha, f"Retenciones {trimestre} (modelo 111)", retenciones,
                    [Linea("4751", debe_cent=retenciones), Linea(_cuenta_de(b), haber_cent=retenciones)],
                    referencia=trimestre, detalle=[("Retenciones del trimestre", retenciones)])

    @staticmethod
    def _impuesto_rectificativa(con, fecha, d, modelo, trimestre, desde, hasta) -> Plan:
        """Pago de una rectificativa (303) o complementaria (111): lo que queda en las cuentas del trimestre
        después de lo ya liquidado en las declaraciones anteriores de ese trimestre."""
        cuentas = ("477", "472") if modelo == "303" else ("4751", None)
        tipo = f"impuesto_{modelo}"

        def liquidado(cuenta):
            return con.execute(
                """SELECT COALESCE(SUM(ap.debe_cent - ap.haber_cent), 0) FROM apuntes ap
                   JOIN operaciones o ON o.asiento_id = ap.asiento_id
                   WHERE o.tipo = ? AND o.estado = 'activa' AND ap.cuenta = ? AND (o.referencia = ? OR o.referencia LIKE ?)""",
                (tipo, cuenta, trimestre, f"{trimestre}-R%")).fetchone()[0]

        b = _banco(con, d.get("banco"), "De dónde sale", ("banco", "socio"))
        lineas, detalle = [], []
        if modelo == "303":
            rep = -_movimiento(con, ["477"], desde, hasta, sin_liquidaciones=True) - liquidado("477")
            sop = _movimiento(con, ["472"], desde, hasta, sin_liquidaciones=True) + liquidado("472")
            diferencia = rep - sop
            if rep:
                lineas.append(Linea("477", debe_cent=rep) if rep > 0 else Linea("477", haber_cent=-rep))
            if sop:
                lineas.append(Linea("472", haber_cent=sop) if sop > 0 else Linea("472", debe_cent=-sop))
            detalle = [("IVA cobrado que faltaba", rep), ("IVA deducible que faltaba", -sop)]
        else:
            diferencia = -_movimiento(con, ["4751"], desde, hasta, sin_liquidaciones=True) - liquidado("4751")
            if diferencia:
                lineas.append(Linea("4751", debe_cent=diferencia))
            detalle = [("Retenciones que faltaban", diferencia)]
        if diferencia <= 0:
            raise DatoInvalido("La rectificación no sale a ingresar: las que salen a devolver o a compensar aún no "
                               "están disponibles en CerenGEST (consúltalo con la asesoría).")
        lineas.append(Linea(_cuenta_de(b), haber_cent=diferencia))
        n = con.execute("SELECT count(*) FROM operaciones WHERE tipo = ? AND referencia LIKE ?",
                        (tipo, f"{trimestre}-R%")).fetchone()[0] + 1
        detalle.append(("A ingresar por la rectificación", diferencia))
        nombre = "IVA" if modelo == "303" else "Retenciones"
        return Plan(tipo, fecha, f"{nombre} {trimestre}: {'rectificativa' if modelo == '303' else 'complementaria'} "
                                 f"(modelo {modelo})", diferencia, lineas, referencia=f"{trimestre}-R{n}", detalle=detalle)

    @staticmethod
    def impuesto_303(con, fecha, concepto, d) -> Plan:
        return _Preparar._impuesto(con, fecha, d, "303")

    @staticmethod
    def impuesto_111(con, fecha, concepto, d) -> Plan:
        return _Preparar._impuesto(con, fecha, d, "111")

    @staticmethod
    def devolucion_hacienda(con, fecha, concepto, d) -> Plan:
        importe = _importe(d.get("importe"), "El importe")
        pendiente = _movimiento(con, ["4700"], "0000-01-01", fecha)
        if importe > pendiente:
            raise DatoInvalido(f"Solo hay {_eur(max(pendiente, 0))} € de IVA pedido a devolver.")
        b = _banco(con, d.get("banco"), "Dónde entra")
        return Plan("devolucion_hacienda", fecha, concepto or "Devolución de IVA de Hacienda", importe,
                    [Linea(_cuenta_de(b), debe_cent=importe), Linea("4700", haber_cent=importe)],
                    detalle=[("Pedido a devolver", pendiente), ("Devuelto", importe)])


# --- Guardar y deshacer ----------------------------------------------------------------------------

def apuntar(con, tipo: str, datos: dict, usuario_id: str | None = None) -> str:
    with transaccion(con):
        plan = preparar(con, tipo, datos)
        id_op = _guardar(con, plan, datos, usuario_id)
        if plan.datos_extra.get("proforma") and tipo == "factura_emitida":
            _sustituir_proforma(con, plan, id_op, usuario_id)
    return id_op


def _sustituir_proforma(con, factura: Plan, id_factura: str, usuario_id) -> None:
    """Enlaza la proforma (y su hito) con la factura y le aplica lo cobrado de la proforma."""
    from . import proformas

    id_p = factura.datos_extra["proforma"]
    proformas.vincular_factura(con, id_p, id_factura)
    anticipo = min(proformas.cobrado(con, id_p), factura.importe_cent)
    if anticipo > 0:
        lineas = [Linea("438", debe_cent=anticipo, tercero_id=factura.tercero_id, expediente_id=factura.expediente_id),
                  Linea("430", haber_cent=anticipo, tercero_id=factura.tercero_id, expediente_id=factura.expediente_id)]
        _guardar(con, Plan("aplicar_anticipo", factura.fecha, f"Anticipo aplicado a la factura {factura.referencia}",
                           anticipo, lineas, factura.expediente_id, factura.tercero_id, factura.referencia,
                           vinculo_id=id_factura, datos_extra={"proforma": id_p}), {}, usuario_id)


def siguiente_factura(con, anio: int | None = None) -> str:
    """Siguiente número de la serie de facturas del año (F26_001, F26_002...)."""
    anio = anio or date.today().year
    prefijo = f"F{anio % 100:02d}_"
    numeros = [int(r[0][len(prefijo):]) for r in con.execute(
        "SELECT referencia FROM operaciones WHERE tipo = 'factura_emitida' AND referencia LIKE ?", (prefijo + "%",))
        if r[0][len(prefijo):].isdigit()]
    return f"{prefijo}{max(numeros, default=0) + 1:03d}"


def _guardar(con, plan: Plan, datos: dict, usuario_id: str | None = None) -> str:
    tipo = plan.tipo
    usuario_id = usuario_id or usuario_actual.get()
    datos = {**{k: v for k, v in datos.items() if not k.startswith("_")}, **plan.datos_extra}
    id_op = nuevo_id()
    with transaccion(con):
        id_asiento = registrar_asiento(con, plan.fecha, plan.concepto, plan.lineas, origen=tipo, origen_id=id_op,
                                       usuario_id=usuario_id)
        con.execute(
            "INSERT INTO operaciones (id, tipo, fecha, concepto, importe_cent, datos, asiento_id, expediente_id,"
            " tercero_id, referencia, vinculo_id, pendiente, grupo, usuario_id, creado)"
            " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (id_op, tipo, plan.fecha, plan.concepto, plan.importe_cent,
             json.dumps(datos, ensure_ascii=False),
             id_asiento, plan.expediente_id, plan.tercero_id, plan.referencia, plan.vinculo_id, int(plan.pendiente),
             plan.grupo, usuario_id, ahora()))
        for l in plan.iva:
            con.execute("INSERT INTO iva_lineas (id, operacion_id, lado, fecha, base_cent, pct, cuota_cent, deducible,"
                        " inversion, regimen) VALUES (?,?,?,?,?,?,?,?,?,?)",
                        (nuevo_id(), id_op, l["lado"], plan.fecha, l["base_cent"], l["pct"], l["cuota_cent"],
                         l["deducible"], l["inversion"], l.get("regimen", "interior")))
        if plan.bien:
            b = plan.bien
            _insertar_bien(con, id_op, b["nombre"], b["cuenta"], b["fecha_alta"], b["valor_cent"],
                           b.get("pct_anual"), b.get("escaso_valor"))
    return id_op


def deshacer(con, id_op: str, motivo: str = "", usuario_id: str | None = None, *, _reapertura: bool = False) -> None:
    """Registra el asiento inverso (con la misma fecha) y marca la operación como deshecha."""
    op = con.execute("SELECT * FROM operaciones WHERE id = ?", (id_op,)).fetchone()
    if op is None:
        raise DatoInvalido("No existe esa operación.")
    if op["tipo"] in TIPOS_CIERRE and not _reapertura:
        raise DatoInvalido("Es un asiento del cierre del ejercicio: para deshacerlo, reabre el ejercicio.")
    if op["estado"] != "activa":
        raise DatoInvalido("Esa operación ya está deshecha.")
    if op["tipo"] == "aplicar_anticipo":
        raise DatoInvalido("Se deshace junto con su factura.")
    if op["tipo"] == "importacion" and con.execute(
            "SELECT 1 FROM operaciones WHERE tipo = 'despacho_aduana' AND estado = 'activa'"
            " AND json_extract(datos, '$.importacion') = ?", (id_op,)).fetchone():
        raise DatoInvalido("Tiene el despacho de aduana apuntado: deshaz antes el despacho.")
    if op["tipo"] == "cobro_proforma":
        p = con.execute("SELECT numero, estado FROM proformas WHERE id = ?",
                        (json.loads(op["datos"]).get("proforma"),)).fetchone()
        if p and p["estado"] == "facturada":
            raise DatoInvalido(f"La proforma {p['numero']} ya está facturada: deshaz antes su factura.")
    with transaccion(con):
        # El anticipo aplicado a una factura se deshace con ella.
        for (id_ap,) in con.execute("SELECT id FROM operaciones WHERE vinculo_id = ? AND tipo = 'aplicar_anticipo'"
                                    " AND estado = 'activa'", (id_op,)).fetchall():
            ap = con.execute("SELECT * FROM operaciones WHERE id = ?", (id_ap,)).fetchone()
            anular_asiento(con, ap["asiento_id"], ap["fecha"], motivo or "deshecha con su factura", usuario_id)
            con.execute("UPDATE operaciones SET estado = 'deshecha' WHERE id = ?", (id_ap,))
        if con.execute("SELECT 1 FROM operaciones WHERE vinculo_id = ? AND estado = 'activa'", (id_op,)).fetchone():
            raise DatoInvalido("Tiene cobros o pagos apuntados: deshaz antes esos.")
        bienes_op = [b["id"] for b in con.execute("SELECT id FROM bienes WHERE operacion_id = ? AND estado <> 'anulado'",
                                                  (id_op,))]
        if any(amortizado(con, b) for b in bienes_op):
            raise DatoInvalido("El bien comprado con este gasto ya tiene amortizaciones apuntadas: deshaz antes esas.")
        anular_asiento(con, op["asiento_id"], op["fecha"], motivo or "deshecha", usuario_id)
        con.execute("UPDATE operaciones SET estado = 'deshecha' WHERE id = ?", (id_op,))
        con.execute("UPDATE bienes SET estado = 'anulado' WHERE operacion_id = ?", (id_op,))
        if op["tipo"] == "factura_emitida":
            from . import proformas

            proformas.desvincular_factura(con, id_op)
        if op["tipo"] in ("gasto_factura", "gasto_sin_factura", *TIPOS_INTERNACIONALES):
            from . import recibidos

            recibidos.al_deshacer(con, id_op)
        from . import bancos

        bancos.al_deshacer(con, id_op)       # sus movimientos del banco vuelven a estar por apuntar


# --- Presentación: entra / sale ---------------------------------------------------------------------

def _nombres_cuentas(con) -> dict[str, str]:
    return dict(con.execute("SELECT codigo, nombre FROM cuentas").fetchall())


def asi_queda(con, lineas: list[Linea]) -> list[dict]:
    """Cada línea del asiento contada con las palabras de su bolsa."""
    lista, nombres = bolsas(con, todas=True), _nombres_cuentas(con)
    filas = []
    for ln in lineas:
        b = bolsa_de_cuenta(ln.cuenta, lista)
        clase = b["clase"] if b else "otros"
        al_debe = ln.debe_cent > 0
        palabras = PALABRAS[clase]
        detalle = ""
        if clase in ("gastos", "ingresos", "hacienda", "otros"):
            detalle = TIPOS_GASTO.get(ln.cuenta) or nombres.get(ln.cuenta, ln.cuenta)
        filas.append({"bolsa": b["nombre"] if b else ln.cuenta, "detalle": detalle, "clase": clase,
                      "palabra": palabras[0] if al_debe else palabras[1],
                      "importe": ln.debe_cent or ln.haber_cent, "entra": al_debe})
    return filas


def saldos(con, anio: int | None = None) -> list[dict]:
    """Saldo de cada bolsa. Gastos e ingresos: los del año; el resto: acumulado hasta el 31/12 de ese año."""
    anio = anio or date.today().year
    lista = bolsas(con, todas=True)
    por_cuenta = con.execute(
        """SELECT ap.cuenta, SUM(ap.debe_cent - ap.haber_cent) AS total,
                  SUM(CASE WHEN substr(a.fecha, 1, 4) = ? AND """ + SIN_REGULARIZACION + """
                           THEN ap.debe_cent - ap.haber_cent ELSE 0 END) AS del_anio
           FROM apuntes ap JOIN asientos a ON a.id = ap.asiento_id WHERE a.fecha <= ?
           GROUP BY ap.cuenta""", (str(anio), f"{anio}-12-31")).fetchall()
    acumulado: dict[str, int] = {}
    resultado_socio: dict[str, int] = {}    # socios: su cuenta de retribución y resultado, aparte
    for f in por_cuenta:
        if f["cuenta"].startswith("118"):
            continue        # aportaciones de los socios: quedan en la contabilidad, no en el resumen (decidido)
        b = bolsa_de_cuenta(f["cuenta"], lista)
        if b is None:
            continue
        valor = f["del_anio"] if b["clase"] in ("gastos", "ingresos") else f["total"]
        if b["clase"] == "socio" and "|" in b["cuentas"] and f["cuenta"].startswith(cuenta_resultado(b)):
            resultado_socio[b["codigo"]] = resultado_socio.get(b["codigo"], 0) + valor
            continue
        acumulado[b["codigo"]] = acumulado.get(b["codigo"], 0) + valor
    salida = []
    for b in lista:
        s = acumulado.get(b["codigo"], 0)
        r = resultado_socio.get(b["codigo"], 0)
        if not b["activa"] and not s and not r:
            continue
        if b["clase"] == "otros" and not s:
            continue
        p = PALABRAS[b["clase"]]
        if b["clase"] == "socio":
            salida.append({"codigo": b["codigo"], "nombre": f"{b['nombre']} · cuenta corriente", "clase": "socio",
                           "saldo": s, "frase": ("nos debe" if s > 0 else "le debemos") if s else "en paz",
                           "importe": abs(s)})
            salida.append({"codigo": b["codigo"], "nombre": f"{b['nombre']} · retribución y resultado",
                           "clase": "socio", "saldo": r, "importe": abs(r),
                           "cobrado": cobrado_socio(con, b["codigo"], anio),
                           "frase": ("repartido a cuenta del beneficio" if r > 0 else "beneficio pendiente de cobrar")
                           if r else "en paz"})
            continue
        frase = p[2] if s >= 0 else p[3]
        if b["codigo"] in FRASES_OTRAS:
            frase = FRASES_OTRAS[b["codigo"]][0 if s >= 0 else 1]
        salida.append({"codigo": b["codigo"], "nombre": b["nombre"], "clase": b["clase"], "saldo": s,
                       "frase": frase, "importe": abs(s)})
    return salida


def cobrado_socio(con, socio: str, anio: int) -> int:
    """Lo que se ha llevado un socio en el año a cuenta del beneficio: sueldos, repartos y pagos del IRPF."""
    return con.execute(
        """SELECT COALESCE(SUM(importe_cent), 0) FROM operaciones
           WHERE tipo = 'socio_retira' AND estado = 'activa' AND substr(fecha, 1, 4) = ?
             AND json_extract(datos, '$.socio') = ? AND COALESCE(json_extract(datos, '$.corriente'), '') = ''""",
        (str(anio), socio)).fetchone()[0]


def iva_trimestre(con, trimestre: str) -> dict:
    desde, hasta = trimestre_fechas(trimestre)
    rep = -_movimiento(con, ["477"], desde, hasta, sin_liquidaciones=True)
    sop = _movimiento(con, ["472"], desde, hasta, sin_liquidaciones=True)
    pagado = con.execute("SELECT 1 FROM operaciones WHERE tipo = 'impuesto_303' AND referencia = ? AND estado = 'activa'",
                         (trimestre,)).fetchone() is not None
    return {"trimestre": trimestre, "repercutido": rep, "soportado": sop, "resultado": rep - sop, "pagado": pagado}


def movimientos(con, *, bolsa: str | None = None, expediente_id: str | None = None, desde: str | None = None,
                hasta: str | None = None, limite: int = 300) -> list[dict]:
    """Movimientos en lenguaje llano. Con bolsa: lo que entra y sale de ella, con el saldo tras cada uno."""
    cond, params = ["1 = 1"], []
    if desde:
        cond.append("a.fecha >= ?")
        params.append(desde)
    if hasta:
        cond.append("a.fecha <= ?")
        params.append(hasta)
    if expediente_id:
        cond.append("EXISTS (SELECT 1 FROM apuntes x WHERE x.asiento_id = a.id AND x.expediente_id = ?)")
        params.append(expediente_id)
    asientos = con.execute(
        f"""SELECT a.id, a.fecha, a.concepto, a.anula_a, a.creado, o.id AS op_id, o.tipo, o.estado, o.importe_cent,
                   (SELECT 1 FROM asientos z WHERE z.anula_a = a.id) AS anulado
            FROM asientos a LEFT JOIN operaciones o ON o.asiento_id = a.id
            WHERE {' AND '.join(cond)} ORDER BY a.fecha, a.creado""", params).fetchall()
    filas = []
    if bolsa:
        b = _bolsa(con, bolsa)
        lista = bolsas(con, todas=True)
        palabras = PALABRAS[b["clase"]]
        saldo = 0
        for a in asientos:
            neto = sum(ap["debe_cent"] - ap["haber_cent"] for ap in con.execute(
                "SELECT cuenta, debe_cent, haber_cent FROM apuntes WHERE asiento_id = ?", (a["id"],))
                if (bb := bolsa_de_cuenta(ap["cuenta"], lista)) and bb["codigo"] == bolsa)
            if not neto:
                continue
            saldo += neto
            filas.append({**_fila(a), "palabra": palabras[0] if neto > 0 else palabras[1], "importe": abs(neto),
                          "entra": neto > 0, "saldo": saldo,
                          "frase_saldo": palabras[2] if saldo >= 0 else palabras[3]})
    else:
        for a in asientos:
            total = con.execute("SELECT SUM(debe_cent) FROM apuntes WHERE asiento_id = ?", (a["id"],)).fetchone()[0]
            filas.append({**_fila(a), "importe": a["importe_cent"] if a["importe_cent"] is not None else total})
    filas.reverse()
    return filas[:limite]


def _fila(a) -> dict:
    tipo = a["tipo"]
    if a["anula_a"]:
        que = "Deshecha (asiento inverso)"
    elif tipo:
        que = TIPOS[tipo]["nombre"] if tipo in TIPOS else OTROS_TIPOS.get(tipo, tipo)
    else:
        que = "Asiento manual"
    return {"asiento_id": a["id"], "fecha": a["fecha"], "concepto": a["concepto"], "que": que, "op_id": a["op_id"],
            "deshecha": bool(a["anulado"]) or a["estado"] == "deshecha", "es_anulacion": bool(a["anula_a"]),
            "cierre": tipo in TIPOS_CIERRE}


# --- IVA por tipos: 303, 390 y libros registro ---------------------------------------------------

# Casillas del modelo 303 (régimen general) que salen de las líneas de IVA
CASILLAS_303 = {
    "01": "Base al 4 %", "03": "Cuota al 4 %", "04": "Base al 10 %", "06": "Cuota al 10 %",
    "07": "Base al 21 %", "09": "Cuota al 21 %",
    "10": "Adquisiciones intracomunitarias de bienes y servicios: base", "11": "… cuota",
    "12": "Otras operaciones con inversión del sujeto pasivo: base", "13": "… cuota",
    "27": "Total cuota devengada",
    "28": "Operaciones interiores corrientes: base", "29": "… cuota",
    "30": "Operaciones interiores con bienes de inversión: base", "31": "… cuota",
    "32": "Importaciones de bienes corrientes: base", "33": "… cuota",
    "34": "Importaciones de bienes de inversión: base", "35": "… cuota",
    "36": "Adquisiciones intracomunitarias de bienes y servicios corrientes: base", "37": "… cuota",
    "38": "Adquisiciones intracomunitarias de bienes de inversión: base", "39": "… cuota",
    "45": "Total a deducir", "46": "Resultado del régimen general",
}
_CASILLAS_DEVENGADO = {"4": ("01", "03"), "10": ("04", "06"), "21": ("07", "09")}
_CASILLAS_DEDUCIBLE = {("interior", False): ("28", "29"), ("interior", True): ("30", "31"),
                       ("importacion", False): ("32", "33"), ("importacion", True): ("34", "35"),
                       ("ue", False): ("36", "37"), ("ue", True): ("38", "39")}


def _orden_pct(p: str):
    return -D(p.replace(",", "."))


def iva_por_tipos(con, desde: str, hasta: str) -> dict:
    """IVA de las operaciones activas entre dos fechas, como lo piden el 303 y el 390.

    Repercutido (devengado): por tipo. Soportado deducible: de gastos corrientes y de bienes
    de inversión (el 390 los separa así); aparte, el no deducible (actividad exenta).
    """
    filas = con.execute(
        """SELECT l.lado, l.pct, l.deducible, l.inversion, l.regimen, SUM(l.base_cent) AS base,
                  SUM(l.cuota_cent) AS cuota, count(*) AS n
           FROM iva_lineas l JOIN operaciones o ON o.id = l.operacion_id
           WHERE o.estado = 'activa' AND l.fecha BETWEEN ? AND ?
           GROUP BY l.lado, l.pct, l.deducible, l.inversion, l.regimen""", (desde, hasta)).fetchall()
    repercutido: dict[str, dict] = {}
    soportado_tipo: dict[str, dict] = {}
    soportado = {k: {"base": 0, "cuota": 0} for k in ("corrientes", "inversion", "no_deducible")}
    casillas = {c: 0 for c in CASILLAS_303}
    otros_tipos = 0
    for f in filas:
        regimen = f["regimen"] or "interior"
        if f["lado"] == "repercutido":
            if regimen == "interior":
                destino = repercutido.setdefault(f["pct"], {"base": 0, "cuota": 0, "n": 0})
                par = _CASILLAS_DEVENGADO.get(f["pct"])
                if par:
                    casillas[par[0]] += f["base"]
                    casillas[par[1]] += f["cuota"]
                else:
                    otros_tipos += f["cuota"]
            else:
                b, c = ("10", "11") if regimen in ("ue_bienes", "ue_servicios") else ("12", "13")
                casillas[b] += f["base"]
                casillas[c] += f["cuota"]
                destino = None
        else:
            k = "no_deducible" if not f["deducible"] else ("inversion" if f["inversion"] else "corrientes")
            soportado[k]["base"] += f["base"]
            soportado[k]["cuota"] += f["cuota"]
            destino = soportado_tipo.setdefault(f["pct"], {"base": 0, "cuota": 0, "n": 0})
            if f["deducible"]:
                grupo = {"importacion": "importacion", "ue_bienes": "ue", "ue_servicios": "ue"}.get(regimen, "interior")
                b, c = _CASILLAS_DEDUCIBLE[(grupo, bool(f["inversion"]))]
                casillas[b] += f["base"]
                casillas[c] += f["cuota"]
        if destino is not None:
            destino["base"] += f["base"]
            destino["cuota"] += f["cuota"]
            destino["n"] += f["n"]
    total_rep = sum(r["cuota"] for r in repercutido.values()) + casillas["11"] + casillas["13"]
    deducible = soportado["corrientes"]["cuota"] + soportado["inversion"]["cuota"]
    casillas["27"] = total_rep
    casillas["45"] = sum(casillas[c] for c in ("29", "31", "33", "35", "37", "39"))
    casillas["46"] = casillas["27"] - casillas["45"]
    # Las cuentas 477 y 472 (sin contar la liquidación del 303) incluyen los ajustes manuales del asesor:
    # si no coinciden con las facturas, se avisa.
    sin_liq = """SELECT COALESCE(SUM(ap.debe_cent - ap.haber_cent), 0) FROM apuntes ap
                 JOIN asientos a ON a.id = ap.asiento_id LEFT JOIN operaciones o ON o.asiento_id = a.id
                 LEFT JOIN asientos x ON x.id = a.anula_a LEFT JOIN operaciones ox ON ox.asiento_id = x.id
                 WHERE ap.cuenta = ? AND a.fecha BETWEEN ? AND ?
                   AND COALESCE(o.tipo, '') <> 'impuesto_303' AND COALESCE(ox.tipo, '') <> 'impuesto_303'"""
    cuentas_rep = -con.execute(sin_liq, ("477", desde, hasta)).fetchone()[0]
    cuentas_sop = con.execute(sin_liq, ("472", desde, hasta)).fetchone()[0]
    return {
        "repercutido": sorted(repercutido.items(), key=lambda kv: _orden_pct(kv[0])),
        "casillas": casillas, "otros_tipos": otros_tipos,
        "soportado": soportado,
        "soportado_por_tipo": sorted(soportado_tipo.items(), key=lambda kv: _orden_pct(kv[0])),
        "total_repercutido": total_rep, "total_deducible": deducible, "resultado": total_rep - deducible,
        "cuentas_repercutido": cuentas_rep, "cuentas_soportado": cuentas_sop,
        "descuadre": cuentas_rep != total_rep or cuentas_sop != deducible,
    }


def resumen_anual_iva(con, anio: int) -> dict:
    """Lo que hace falta para el 390: el año entero y cada trimestre."""
    return {"anio": anio, "total": iva_por_tipos(con, f"{anio}-01-01", f"{anio}-12-31"),
            "trimestres": [(t, iva_por_tipos(con, *trimestre_fechas(t))) for t in (f"{anio}-{n}T" for n in range(1, 5))]}


def libro_registro(con, lado: str, desde: str, hasta: str):
    """Libro registro de facturas emitidas (repercutido) o recibidas (soportado): una fila por tipo de IVA.

    Las compras con inversión del sujeto pasivo van solo en el de recibidas, con la cuota devengada
    (la que nos aplicamos) junto a la deducible. Las importaciones, con el DUA como documento.
    """
    return con.execute(
        """SELECT o.id AS op_id, o.tipo, o.fecha, o.referencia, o.concepto, t.nombre AS tercero, t.nif, t.pais,
                  l.base_cent, l.pct, l.cuota_cent, l.deducible, l.inversion, l.regimen, o.importe_cent,
                  (SELECT SUM(r.cuota_cent) FROM iva_lineas r WHERE r.operacion_id = l.operacion_id
                     AND r.lado = 'repercutido' AND r.pct = l.pct AND r.regimen = l.regimen
                     AND l.lado = 'soportado') AS cuota_devengada
           FROM iva_lineas l JOIN operaciones o ON o.id = l.operacion_id LEFT JOIN terceros t ON t.id = o.tercero_id
           WHERE o.estado = 'activa' AND l.lado = ? AND l.fecha BETWEEN ? AND ?
             AND (l.lado = 'soportado' OR l.regimen = 'interior')
           ORDER BY o.fecha, o.referencia""", (lado, desde, hasta)).fetchall()


def _insertar_bien(con, id_op, nombre, cuenta, fecha, coste, pct: str | None = None,
                   escaso: bool | None = None) -> None:
    """Da de alta el bien. Sin pct/escaso, se deciden por el coste (los aranceles de un bien heredan los suyos)."""
    escaso = coste <= ESCASO_VALOR_CENT if escaso is None else bool(escaso)
    con.execute("INSERT INTO bienes (id, operacion_id, nombre, cuenta, fecha_alta, valor_cent, pct_anual,"
                " escaso_valor, creado) VALUES (?,?,?,?,?,?,?,?,?)",
                (nuevo_id(), id_op, nombre, cuenta, fecha, coste,
                 pct or ("100" if escaso else CLASES_BIEN[cuenta][1]), int(escaso), ahora()))


def rellenar_iva_lineas(con) -> int:
    """Crea las líneas de IVA (y los bienes de inversión) de operaciones apuntadas antes de existir esas tablas."""
    n = 0
    ops = con.execute(
        """SELECT o.* FROM operaciones o WHERE o.tipo IN ('factura_emitida', 'gasto_factura') AND o.estado = 'activa'
           AND NOT EXISTS (SELECT 1 FROM iva_lineas l WHERE l.operacion_id = o.id)""").fetchall()
    for o in ops:
        d = json.loads(o["datos"] or "{}")
        apuntes = con.execute("SELECT cuenta, debe_cent, haber_cent FROM apuntes WHERE asiento_id = ?",
                              (o["asiento_id"],)).fetchall()

        def suma(cuenta, lado):
            return sum(a[lado] for a in apuntes if a["cuenta"] == cuenta)

        try:
            pct = _pct(d.get("iva_pct"), "IVA")
        except DatoInvalido:
            pct = D(0)
        if o["tipo"] == "factura_emitida":
            linea = _linea_iva("repercutido", suma("705", "haber_cent"), pct, suma("477", "haber_cent"))
        else:
            tipo_gasto = d.get("tipo_gasto") or ""
            coste, cuota = suma(tipo_gasto, "debe_cent"), suma("472", "debe_cent")
            deducible = o["grupo"] != "exenta"
            base = coste if deducible else _r(D(coste) / (1 + pct))
            if not deducible:
                cuota = coste - base
            inversion = tipo_gasto in CLASES_BIEN
            linea = _linea_iva("soportado", base, pct, cuota, deducible, inversion)
            if inversion and not con.execute("SELECT 1 FROM bienes WHERE operacion_id = ?", (o["id"],)).fetchone():
                _insertar_bien(con, o["id"], o["concepto"], tipo_gasto, o["fecha"], coste)
        con.execute("INSERT INTO iva_lineas (id, operacion_id, lado, fecha, base_cent, pct, cuota_cent, deducible,"
                    " inversion) VALUES (?,?,?,?,?,?,?,?,?)",
                    (nuevo_id(), o["id"], linea["lado"], o["fecha"], linea["base_cent"], linea["pct"],
                     linea["cuota_cent"], linea["deducible"], linea["inversion"]))
        n += 1
    return n


# --- Bienes de inversión y amortizaciones -----------------------------------------------------------

def _amortizaciones(con):
    for o in con.execute("SELECT datos FROM operaciones WHERE tipo = 'amortizacion' AND estado = 'activa'"):
        yield json.loads(o["datos"])


def amortizado(con, id_bien: str, hasta_anio: int | None = None) -> int:
    """Lo ya amortizado de un bien (en amortizaciones activas), opcionalmente hasta un año incluido."""
    total = 0
    for d in _amortizaciones(con):
        if hasta_anio is None or int(d["anio"]) <= hasta_anio:
            total += int(d.get("bienes", {}).get(id_bien, 0))
    return total


def bienes(con, *, todos: bool = False) -> list[dict]:
    sql = "SELECT * FROM bienes" + ("" if todos else " WHERE estado <> 'anulado'") + " ORDER BY fecha_alta, nombre"
    lista = []
    for b in con.execute(sql).fetchall():
        hecho = amortizado(con, b["id"])
        lista.append({**dict(b), "clase": CLASES_BIEN.get(b["cuenta"], (b["cuenta"],))[0],
                      "maximo": CLASES_BIEN.get(b["cuenta"], ("", "100"))[1],
                      "amortizado": hecho, "queda": b["valor_cent"] - hecho})
    return lista


def cuota_amortizacion(bien, anio: int, ya: int) -> int:
    """Amortización de un año, por los días que se ha tenido el bien; nunca más de lo que queda."""
    if bien["estado"] == "anulado":
        return 0
    alta = date.fromisoformat(bien["fecha_alta"])
    inicio, fin = max(alta, date(anio, 1, 1)), date(anio, 12, 31)
    if bien["fecha_baja"]:
        fin = min(fin, date.fromisoformat(bien["fecha_baja"]))
    if fin < inicio:
        return 0
    queda = bien["valor_cent"] - ya
    if bien["escaso_valor"]:
        return queda if alta.year == anio else 0
    dias_anio = (date(anio, 12, 31) - date(anio, 1, 1)).days + 1
    dias = (fin - inicio).days + 1
    cuota = _r(D(bien["valor_cent"]) * D(bien["pct_anual"].replace(",", ".")) / 100 * dias / dias_anio)
    return max(0, min(cuota, queda))


def plan_amortizacion(con, anio: int) -> dict:
    """Lo que se amortizaría en un año: bien a bien, el asiento y los avisos."""
    hecha = con.execute("SELECT id FROM operaciones WHERE tipo = 'amortizacion' AND referencia = ? AND estado = 'activa'",
                        (str(anio),)).fetchone()
    filas, por_cuenta, avisos = [], {}, []
    escaso_anio = 0
    for b in con.execute("SELECT * FROM bienes WHERE estado <> 'anulado' ORDER BY fecha_alta").fetchall():
        ya = amortizado(con, b["id"], anio - 1)
        cuota = cuota_amortizacion(b, anio, ya)
        if b["escaso_valor"] and b["fecha_alta"][:4] == str(anio):
            escaso_anio += b["valor_cent"]
        if cuota:
            filas.append({"bien": b, "antes": ya, "cuota": cuota, "queda": b["valor_cent"] - ya - cuota})
            acumulada = CLASES_BIEN.get(b["cuenta"], ("", "", "281"))[2]
            por_cuenta[acumulada] = por_cuenta.get(acumulada, 0) + cuota
    if escaso_anio > LIMITE_ESCASO_VALOR_CENT:
        avisos.append(f"Los bienes de escaso valor de {anio} suman {_eur(escaso_anio)} €, más del límite de "
                      "25.000 €: pasa alguno a amortización normal.")
    total = sum(por_cuenta.values())
    lineas = ([Linea("681", debe_cent=total)] + [Linea(c, haber_cent=v) for c, v in sorted(por_cuenta.items())]
              if total else [])
    return {"anio": anio, "filas": filas, "total": total, "lineas": lineas, "avisos": avisos,
            "apuntada": hecha["id"] if hecha else None}


def apuntar_amortizaciones(con, anio: int, usuario_id: str | None = None) -> str:
    p = plan_amortizacion(con, anio)
    if p["apuntada"]:
        raise DatoInvalido(f"Las amortizaciones de {anio} ya están apuntadas.")
    if not p["total"]:
        raise DatoInvalido(f"No hay nada que amortizar en {anio}.")
    plan = Plan("amortizacion", f"{anio}-12-31", f"Amortizaciones {anio}", p["total"], p["lineas"],
                referencia=str(anio),
                datos_extra={"anio": anio, "bienes": {f["bien"]["id"]: f["cuota"] for f in p["filas"]}})
    return _guardar(con, plan, {}, usuario_id)


def cambiar_bien(con, id_bien: str, *, nombre: str | None = None, fecha_alta: str | None = None,
                 pct_anual=None, escaso_valor: bool | None = None) -> None:
    """Cambia el nombre o cómo se amortiza un bien (esto último, solo si aún no tiene amortizaciones)."""
    b = con.execute("SELECT * FROM bienes WHERE id = ?", (id_bien,)).fetchone()
    if b is None:
        raise DatoInvalido("Ese bien no existe.")
    cambios: dict = {}
    if nombre is not None:
        if not nombre.strip():
            raise DatoInvalido("El nombre no puede quedar vacío.")
        cambios["nombre"] = nombre.strip()
    if fecha_alta is not None:
        cambios["fecha_alta"] = _fecha({"fecha": fecha_alta})
    clase = CLASES_BIEN.get(b["cuenta"], ("", "100", ""))
    escaso = b["escaso_valor"] if escaso_valor is None else int(escaso_valor)
    if escaso and b["valor_cent"] > ESCASO_VALOR_CENT:
        raise DatoInvalido("Solo los bienes de hasta 300 € (sin IVA) son de escaso valor.")
    cambios["escaso_valor"] = escaso
    if escaso:
        cambios["pct_anual"] = "100"
    else:
        pct = _participacion(pct_anual) if pct_anual not in (None, "") else (
            clase[1] if b["escaso_valor"] else b["pct_anual"])
        if D(pct) > D(clase[1]):
            raise DatoInvalido(f"En estimación directa simplificada el máximo para este bien es el {clase[1]} % anual.")
        cambios["pct_anual"] = pct
    amortizacion_cambia = any(str(cambios[k]) != str(b[k]) for k in ("fecha_alta", "escaso_valor", "pct_anual")
                              if k in cambios)
    if amortizacion_cambia and amortizado(con, id_bien):
        raise DatoInvalido("Ya tiene amortizaciones apuntadas: para cambiar cómo se amortiza, deshazlas antes.")
    with transaccion(con):
        con.execute(f"UPDATE bienes SET {', '.join(k + ' = ?' for k in cambios)} WHERE id = ?",
                    (*cambios.values(), id_bien))


def baja_bien(con, id_bien: str, fecha: str) -> None:
    """El bien se vende, se tira o se pierde: deja de amortizarse desde esa fecha."""
    b = con.execute("SELECT * FROM bienes WHERE id = ?", (id_bien,)).fetchone()
    if b is None or b["estado"] != "activo":
        raise DatoInvalido("Ese bien no está activo.")
    fecha = _fecha({"fecha": fecha})
    if fecha < b["fecha_alta"]:
        raise DatoInvalido("La baja no puede ser anterior al alta.")
    if ejercicio_cerrado(con, fecha):
        raise DatoInvalido(f"El ejercicio {fecha[:4]} está cerrado: reábrelo para dar de baja el bien en esa fecha.")
    with transaccion(con):
        con.execute("UPDATE bienes SET estado = 'baja', fecha_baja = ? WHERE id = ?", (fecha, id_bien))
