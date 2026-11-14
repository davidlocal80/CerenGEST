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

from .bd import ahora, nuevo_id, transaccion
from .contabilidad import Linea, a_centimos, anular_asiento, registrar_asiento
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
CLASES = {"banco": "Bancos y caja", "clientes": "Clientes", "suplidos": "Tasas de clientes",
          "proveedores": "Proveedores", "socio": "Socios", "hacienda": "Hacienda", "gastos": "Gastos",
          "ingresos": "Ingresos", "otros": "Otras"}

BOLSAS_INICIALES = [
    # codigo, nombre, clase, cuentas
    ("banco", "Banco", "banco", "572"),
    ("caja", "Caja (efectivo)", "banco", "570"),
    ("clientes", "Clientes", "clientes", "430"),
    ("suplidos", "Tasas y provisiones de clientes", "suplidos", "4400"),
    ("proveedores", "Proveedores y colaboradores", "proveedores", "400|410"),
    ("hacienda_iva", "Hacienda: IVA", "hacienda", "472|477|4750|4709"),
    ("hacienda_ret", "Hacienda: retenciones", "hacienda", "473|4751"),
    ("gastos", "Gastos", "gastos", "6"),
    ("ingresos", "Ingresos", "ingresos", "7"),
    ("fondo", "Fondo de la comunidad y resultados", "otros", "1"),
    ("equipos", "Equipos y mobiliario", "otros", "2"),
    ("otras", "Otras cuentas", "otros", "4|5"),
]

CUENTAS_NUEVAS = [("4400", "Deudores por suplidos y provisiones de clientes", "activo")]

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
    "600": "Material y compras",
    "640": "Sueldos",
    "642": "Seguridad Social de la empresa",
    "217": "Equipo informático (inversión)",
    "216": "Mobiliario (inversión)",
}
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


def nuevo_socio(con, nombre: str) -> str:
    nombre = (nombre or "").strip()
    if not nombre:
        raise DatoInvalido("Escribe el nombre del socio.")
    codigo = _codigo_bolsa(nombre, "socio_")
    if con.execute("SELECT 1 FROM bolsas WHERE codigo = ?", (codigo,)).fetchone():
        raise DatoInvalido(f"Ya existe el socio {nombre}.")
    with transaccion(con):
        cuenta = _nueva_subcuenta(con, "551", f"Cuenta corriente con {nombre}", "activo")
        con.execute("INSERT INTO bolsas (codigo, nombre, clase, cuentas, orden) VALUES (?, ?, 'socio', ?, 50)",
                    (codigo, nombre, cuenta))
    return codigo


def cambiar_bolsa(con, codigo: str, *, nombre: str | None = None, activa: bool | None = None) -> None:
    _bolsa(con, codigo)
    with transaccion(con):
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


FECHA = Campo("fecha", "Fecha", "fecha")
CONCEPTO = Campo("concepto", "Concepto", "texto", True)

TIPOS = {
    "factura_emitida": dict(
        nombre="Factura emitida", grupo="Ingresos",
        ayuda="Una factura que hemos hecho a un cliente (hasta que se importen solas de la AEAT).",
        campos=[FECHA, Campo("numero", "Número de factura", "texto", defecto=""),
                Campo("expediente", "Expediente", "expediente", True),
                Campo("tercero", "Cliente", "tercero", True, ayuda="vacío = el cliente del expediente"),
                CONCEPTO, Campo("base", "Base imponible (honorarios sin IVA)", "importe"),
                Campo("iva_pct", "IVA %", "pct", defecto="21", ayuda="0 en docencia u otras exentas"),
                Campo("ret_pct", "Retención IRPF %", "pct", defecto="0",
                      ayuda="15 si el cliente es una empresa o un profesional; 0 a particulares"),
                Campo("suplidos", "Suplidos: tasas repercutidas sin IVA", "importe", True)]),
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
        campos=[FECHA, Campo("expediente", "Expediente", "expediente"), Campo("tercero", "Cliente", "tercero", True),
                CONCEPTO, Campo("importe", "Importe", "importe"), Campo("banco", "Dónde entra", "cobrador")]),
    "pago_tasa_cliente": dict(
        nombre="Tasa pagada por cuenta del cliente", grupo="Gastos",
        ayuda="Pagamos una tasa, visado o registro que es del cliente (se le repercute como suplido).",
        campos=[FECHA, Campo("expediente", "Expediente", "expediente"), Campo("tercero", "Cliente", "tercero", True),
                CONCEPTO, Campo("importe", "Importe", "importe"), Campo("banco", "De dónde sale", "pagador")]),
    "gasto_factura": dict(
        nombre="Gasto con factura", grupo="Gastos",
        ayuda="Una factura de un proveedor o colaborador.",
        campos=[FECHA, Campo("tercero", "Proveedor", "tercero", True), Campo("numero", "Nº de su factura", "texto", True),
                CONCEPTO, Campo("total", "Total a pagar (el total de la factura)", "importe"),
                Campo("iva_pct", "IVA %", "pct", defecto="21"),
                Campo("ret_pct", "Retención IRPF %", "pct", defecto="0",
                      ayuda="15 si es un profesional que nos factura (la ingresamos con el 111)"),
                Campo("tipo_gasto", "Tipo de gasto", "tipo_gasto"), Campo("grupo", "Grupo", "grupo"),
                Campo("expediente", "Expediente (si es de uno)", "expediente", True),
                Campo("banco", "Pagado desde", "pagador", ayuda="«Pendiente» si aún no se ha pagado")]),
    "gasto_sin_factura": dict(
        nombre="Gasto sin factura", grupo="Gastos",
        ayuda="Comisiones del banco, recibos de seguros, cuotas... sin IVA que deducir.",
        campos=[FECHA, Campo("concepto", "Concepto", "texto"), Campo("total", "Importe", "importe"),
                Campo("tipo_gasto", "Tipo de gasto", "tipo_gasto"), Campo("grupo", "Grupo", "grupo"),
                Campo("expediente", "Expediente (si es de uno)", "expediente", True),
                Campo("banco", "Pagado desde", "pagador")]),
    "pago_proveedor": dict(
        nombre="Pago de un gasto pendiente", grupo="Gastos",
        ayuda="Pagamos una factura de proveedor que se apuntó como pendiente.",
        campos=[FECHA, Campo("gasto", "Gasto pendiente", "gasto_pendiente"),
                Campo("importe", "Importe pagado", "importe", True, ayuda="vacío = todo lo pendiente"),
                Campo("banco", "De dónde sale", "pagador")]),
    "traspaso": dict(
        nombre="Traspaso entre bancos", grupo="Bancos y socios",
        ayuda="Dinero que pasa de una cuenta a otra (o a la caja).",
        campos=[FECHA, Campo("origen", "Sale de", "banco"), Campo("destino", "Entra en", "banco"),
                Campo("importe", "Importe", "importe"), CONCEPTO]),
    "socio_retira": dict(
        nombre="Reparto o retirada de un socio", grupo="Bancos y socios",
        ayuda="Un socio se lleva dinero (reparto de beneficios, anticipo...).",
        campos=[FECHA, Campo("socio", "Socio", "socio"), Campo("importe", "Importe", "importe"),
                Campo("banco", "De dónde sale", "banco"), CONCEPTO]),
    "socio_aporta": dict(
        nombre="Aportación de un socio", grupo="Bancos y socios",
        ayuda="Un socio mete dinero en la comunidad.",
        campos=[FECHA, Campo("socio", "Socio", "socio"), Campo("importe", "Importe", "importe"),
                Campo("banco", "Dónde entra", "banco"), CONCEPTO]),
    "impuesto_303": dict(
        nombre="Pago del IVA (modelo 303)", grupo="Impuestos",
        ayuda="Liquida el IVA de un trimestre: CerenGEST calcula el importe con lo apuntado.",
        campos=[FECHA, Campo("trimestre", "Trimestre", "trimestre"), Campo("banco", "De dónde sale", "pagador")]),
    "impuesto_111": dict(
        nombre="Pago de retenciones (modelo 111)", grupo="Impuestos",
        ayuda="Ingresa las retenciones practicadas a profesionales en un trimestre.",
        campos=[FECHA, Campo("trimestre", "Trimestre", "trimestre"), Campo("banco", "De dónde sale", "pagador")]),
}


# --- Cálculo ----------------------------------------------------------------------------------------

def _r(x: Decimal) -> int:
    return int(x.quantize(D(1), rounding=ROUND_HALF_UP))


def _p(fraccion: Decimal) -> str:
    """0,21 → «21»; 0,105 → «10,5»."""
    return format((fraccion * 100).normalize(), "f").replace(".", ",")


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


def _movimiento(con, cuentas: list[str], desde: str, hasta: str) -> int:
    """Debe − haber de unas cuentas (exactas) entre dos fechas."""
    huecos = ",".join("?" for _ in cuentas)
    return con.execute(
        f"""SELECT COALESCE(SUM(ap.debe_cent - ap.haber_cent), 0) FROM apuntes ap JOIN asientos a ON a.id = ap.asiento_id
            WHERE ap.cuenta IN ({huecos}) AND a.fecha BETWEEN ? AND ?""", (*cuentas, desde, hasta)).fetchone()[0]


def pendiente_de(con, op) -> int:
    """Lo que queda por cobrar (factura) o por pagar (gasto) de una operación."""
    hecho = con.execute("SELECT COALESCE(SUM(importe_cent), 0) FROM operaciones WHERE vinculo_id = ? AND estado = 'activa'",
                        (op["id"],)).fetchone()[0]
    return op["importe_cent"] - hecho


def pendientes(con, tipo: str):
    """Facturas emitidas por cobrar (tipo factura_emitida) o gastos por pagar (gasto_factura)."""
    filas = con.execute(
        """SELECT o.*, t.nombre AS tercero, e.codigo AS expediente FROM operaciones o
           LEFT JOIN terceros t ON t.id = o.tercero_id LEFT JOIN expedientes e ON e.id = o.expediente_id
           WHERE o.tipo = ? AND o.pendiente = 1 AND o.estado = 'activa' ORDER BY o.fecha""", (tipo,)).fetchall()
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
    g = getattr(_Preparar, tipo)
    return g(con, fecha, concepto, datos)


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
        e = _expediente(con, d.get("expediente"))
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
        return Plan("factura_emitida", fecha, f"Factura {numero} · {concepto}", total, lineas, id_e, cliente, numero,
                    pendiente=True, detalle=detalle)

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
        total = _importe(d.get("total"), "El importe")
        iva = _pct(d.get("iva_pct"), "El IVA") if con_factura else D(0)
        ret = _pct(d.get("ret_pct"), "La retención") if con_factura else D(0)
        tipo_gasto = d.get("tipo_gasto") or ""
        if tipo_gasto not in TIPOS_GASTO:
            raise DatoInvalido("Elige el tipo de gasto.")
        grupo = d.get("grupo") or "comunes"
        if grupo not in GRUPOS_GASTO:
            raise DatoInvalido("Grupo de gasto desconocido.")
        e = _expediente(con, d.get("expediente"))
        id_e = e["id"] if e else None
        proveedor = _tercero(con, d.get("tercero"), False, "proveedor")
        base, cuota_iva, cuota_ret = desglose_desde_total(total, iva, ret)
        deducible = grupo != "exenta"
        lineas = [Linea(tipo_gasto, debe_cent=base + (0 if deducible else cuota_iva), tercero_id=proveedor,
                        expediente_id=id_e)]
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
            lineas.append(Linea(_cuenta_de(b), haber_cent=total, expediente_id=id_e))
        numero = (d.get("numero") or "").strip() or None
        nombre = concepto or TIPOS_GASTO[tipo_gasto]
        detalle = [("Base", base)]
        if con_factura:
            detalle.append((f"IVA {_p(iva)} %" + ("" if deducible else " (no deducible: va al gasto)"), cuota_iva))
        if cuota_ret:
            detalle.append((f"Retención {_p(ret)} % (la ingresamos con el 111)", -cuota_ret))
        detalle.append(("Total a pagar", total))
        return Plan("gasto_factura" if con_factura else "gasto_sin_factura", fecha,
                    nombre + (f" · factura {numero}" if numero else ""), total, lineas, id_e, proveedor, numero,
                    pendiente=pagador == "pendiente", grupo=grupo, detalle=detalle)

    @staticmethod
    def gasto_factura(con, fecha, concepto, d) -> Plan:
        return _Preparar._gasto(con, fecha, concepto, d, True)

    @staticmethod
    def gasto_sin_factura(con, fecha, concepto, d) -> Plan:
        return _Preparar._gasto(con, fecha, concepto, d, False)

    @staticmethod
    def pago_proveedor(con, fecha, concepto, d) -> Plan:
        g = con.execute("SELECT * FROM operaciones WHERE id = ? AND tipo = 'gasto_factura' AND pendiente = 1"
                        " AND estado = 'activa'", (d.get("gasto") or "",)).fetchone()
        if g is None:
            raise DatoInvalido("Elige el gasto pendiente que se paga.")
        pend = pendiente_de(con, g)
        importe = _importe(d.get("importe"), "El importe", opcional=True) or pend
        if pend <= 0:
            raise DatoInvalido("Ese gasto ya está pagado.")
        if importe > pend:
            raise DatoInvalido(f"Solo quedan {pend / 100:.2f} € por pagar de ese gasto.")
        b = _banco(con, d.get("banco"), "De dónde sale", ("banco", "socio"))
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
        cs, cb = _cuenta_de(s), _cuenta_de(b)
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
        if con.execute("SELECT 1 FROM operaciones WHERE tipo = ? AND referencia = ? AND estado = 'activa'",
                       (f"impuesto_{modelo}", trimestre)).fetchone():
            raise DatoInvalido(f"El modelo {modelo} de {trimestre} ya está apuntado.")
        b = _banco(con, d.get("banco"), "De dónde sale", ("banco", "socio"))
        if modelo == "303":
            repercutido = -_movimiento(con, ["477"], desde, hasta)
            soportado = _movimiento(con, ["472"], desde, hasta)
            if not repercutido and not soportado:
                raise DatoInvalido(f"No hay IVA apuntado en {trimestre}.")
            resultado = repercutido - soportado
            lineas = []
            if repercutido:
                lineas.append(Linea("477", debe_cent=repercutido) if repercutido > 0 else Linea("477", haber_cent=-repercutido))
            if soportado:
                lineas.append(Linea("472", haber_cent=soportado) if soportado > 0 else Linea("472", debe_cent=-soportado))
            if resultado > 0:
                lineas.append(Linea(_cuenta_de(b), haber_cent=resultado))
            elif resultado < 0:
                lineas.append(Linea("4709", debe_cent=-resultado))   # a compensar o devolver
            detalle = [("IVA cobrado a clientes", repercutido), ("IVA pagado a proveedores", -soportado),
                       ("A pagar" if resultado >= 0 else "A compensar o devolver", resultado)]
            return Plan("impuesto_303", fecha, f"IVA {trimestre} (modelo 303)", max(resultado, 0), lineas,
                        referencia=trimestre, detalle=detalle)
        retenciones = -_movimiento(con, ["4751"], desde, hasta)
        if retenciones <= 0:
            raise DatoInvalido(f"No hay retenciones practicadas en {trimestre}.")
        return Plan("impuesto_111", fecha, f"Retenciones {trimestre} (modelo 111)", retenciones,
                    [Linea("4751", debe_cent=retenciones), Linea(_cuenta_de(b), haber_cent=retenciones)],
                    referencia=trimestre, detalle=[("Retenciones del trimestre", retenciones)])

    @staticmethod
    def impuesto_303(con, fecha, concepto, d) -> Plan:
        return _Preparar._impuesto(con, fecha, d, "303")

    @staticmethod
    def impuesto_111(con, fecha, concepto, d) -> Plan:
        return _Preparar._impuesto(con, fecha, d, "111")


# --- Guardar y deshacer ----------------------------------------------------------------------------

def apuntar(con, tipo: str, datos: dict, usuario_id: str | None = None) -> str:
    plan = preparar(con, tipo, datos)
    id_op = nuevo_id()
    with transaccion(con):
        id_asiento = registrar_asiento(con, plan.fecha, plan.concepto, plan.lineas, origen=tipo, origen_id=id_op,
                                       usuario_id=usuario_id)
        con.execute(
            "INSERT INTO operaciones (id, tipo, fecha, concepto, importe_cent, datos, asiento_id, expediente_id,"
            " tercero_id, referencia, vinculo_id, pendiente, grupo, usuario_id, creado)"
            " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (id_op, tipo, plan.fecha, plan.concepto, plan.importe_cent,
             json.dumps({k: v for k, v in datos.items() if not k.startswith("_")}, ensure_ascii=False),
             id_asiento, plan.expediente_id, plan.tercero_id, plan.referencia, plan.vinculo_id, int(plan.pendiente),
             plan.grupo, usuario_id, ahora()))
    return id_op


def deshacer(con, id_op: str, motivo: str = "", usuario_id: str | None = None) -> None:
    """Registra el asiento inverso (con la misma fecha) y marca la operación como deshecha."""
    op = con.execute("SELECT * FROM operaciones WHERE id = ?", (id_op,)).fetchone()
    if op is None:
        raise DatoInvalido("No existe esa operación.")
    if op["estado"] != "activa":
        raise DatoInvalido("Esa operación ya está deshecha.")
    if con.execute("SELECT 1 FROM operaciones WHERE vinculo_id = ? AND estado = 'activa'", (id_op,)).fetchone():
        raise DatoInvalido("Tiene cobros o pagos apuntados: deshaz antes esos.")
    with transaccion(con):
        anular_asiento(con, op["asiento_id"], op["fecha"], motivo or "deshecha", usuario_id)
        con.execute("UPDATE operaciones SET estado = 'deshecha' WHERE id = ?", (id_op,))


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
    """Saldo de cada bolsa. Gastos e ingresos: los del año; el resto: acumulado."""
    anio = anio or date.today().year
    lista = bolsas(con, todas=True)
    por_cuenta = con.execute(
        """SELECT ap.cuenta, SUM(ap.debe_cent - ap.haber_cent) AS total,
                  SUM(CASE WHEN substr(a.fecha, 1, 4) = ? THEN ap.debe_cent - ap.haber_cent ELSE 0 END) AS del_anio
           FROM apuntes ap JOIN asientos a ON a.id = ap.asiento_id GROUP BY ap.cuenta""", (str(anio),)).fetchall()
    acumulado: dict[str, int] = {}
    for f in por_cuenta:
        b = bolsa_de_cuenta(f["cuenta"], lista)
        if b is None:
            continue
        valor = f["del_anio"] if b["clase"] in ("gastos", "ingresos") else f["total"]
        acumulado[b["codigo"]] = acumulado.get(b["codigo"], 0) + valor
    salida = []
    for b in lista:
        s = acumulado.get(b["codigo"], 0)
        if not b["activa"] and not s:
            continue
        if b["clase"] == "otros" and not s:
            continue
        p = PALABRAS[b["clase"]]
        salida.append({"codigo": b["codigo"], "nombre": b["nombre"], "clase": b["clase"], "saldo": s,
                       "frase": p[2] if s >= 0 else p[3], "importe": abs(s)})
    return salida


def iva_trimestre(con, trimestre: str) -> dict:
    desde, hasta = trimestre_fechas(trimestre)
    rep, sop = -_movimiento(con, ["477"], desde, hasta), _movimiento(con, ["472"], desde, hasta)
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
        que = TIPOS[tipo]["nombre"]
    else:
        que = "Asiento manual"
    return {"asiento_id": a["id"], "fecha": a["fecha"], "concepto": a["concepto"], "que": que, "op_id": a["op_id"],
            "deshecha": bool(a["anulado"]) or a["estado"] == "deshecha", "es_anulacion": bool(a["anula_a"])}
