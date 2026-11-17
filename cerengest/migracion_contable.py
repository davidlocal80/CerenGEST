"""Migración de la contabilidad desde la hoja CONTABILIDAD de CUENTAS_CEREN_<año>.xlsx.

Cada fila del Excel (FACTURA, COBRO, GASTO, REPARTO, TRASVASE, LIQUIDACIONES) se
convierte en la operación de CerenGEST que le corresponde (factura emitida, cobro,
gasto con o sin factura, traspaso, retirada de socio, 303, 111...), con su IVA por
tipos, su retención, su banco o socio y su expediente.

Lo que no encaja del todo se importa con la propuesta más razonable y se anota
como «duda» (con su motivo), para hablarlo. Lo que no tiene ningún tratamiento
claro va a la cuenta 555 «Partidas pendientes de aplicación»: así los saldos de
bancos, socios y clientes siguen cuadrando con el Excel mientras se decide.

Al final se comparan con el Excel: saldos a 31/12 de bancos, socios, clientes y
tasas, IVA de cada trimestre e ingresos del año. Cada fila se comprueba también
por separado: lo que mueve en bancos, socios y clientes debe ser lo mismo que en
el Excel.

Solo lee el Excel. Uso:
    python -m cerengest.migracion_contable datos_prueba/CUENTAS_CEREN_2025.xlsx --entidad ceren_prueba
"""

from __future__ import annotations

import re
import warnings
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

from . import operaciones as op
from .bd import transaccion
from .contabilidad import Linea
from .terceros import DatoInvalido

D = Decimal

# Columnas de la hoja CONTABILIDAD (0 = A), según las filas de cabecera 2 y 3.
C = {n: i for i, n in enumerate(
    "A B C D E F G H I J K L M N O P Q R S T U V W X Y Z AA AB AC AD AE AF AG AH AI AJ AK AL AM AN AO AP AQ AR AS AT "
    "AU AV AW AX AY AZ BA BB BC BD BE BF BG BH BI BJ BK BL BM BN BO BP".split())}

# Dónde está el dinero: columna de «entra» y de «sale» de cada banco o socio.
#   En los socios, «entra» = el socio cobra o recibe dinero de CEREN (nos debe más);
#   «sale» = el socio paga algo por CEREN (le debemos más).
MEDIOS = {  # código de bolsa: (entra, sale, nombre en el Excel)
    "banco_arquia": ("G", "H", "ARQUIA"),
    "banco_bbva_tasas": ("I", "J", "BBVA-tasas"),
    "banco_bbva_ceren": ("K", "L", "BBVA - CEREN"),
    "socio_david": ("O", "P", "DAVID"),
    "socio_miguel": ("Q", "R", "MIGUEL"),
}
BANCOS = [("Arquia", "banco_arquia"), ("BBVA tasas", "banco_bbva_tasas"), ("BBVA CEREN", "banco_bbva_ceren")]
SOCIOS = [("David", "socio_david", "50"), ("Miguel", "socio_miguel", "50")]

# Gastos con factura: columna del Excel → (tipo de gasto en CerenGEST, grupo)
COLUMNAS_GASTO = {"AK": ("621", "comunes"), "AL": ("628", "comunes"), "AM": ("627", "comunes"),
                  "AN": ("600", "comunes"), "AO": ("624", "arquitectura"), "AP": ("629", "arquitectura"),
                  "AQ": ("623", "arquitectura")}

# Gastos sin factura: palabras del concepto → tipo de gasto
# A nombre de qué socio están los contratos cuando el concepto no lo dice (decidido 14/11/2026).
# (palabras, socio, seguro): «seguro» = False si David lo dijo como «seguramente».
TITULAR_POR_DEFECTO = [
    (("visado",), "socio_david", False),
    (("ionos", "asemas", "coava", "peritos", "finetwork", "licencia", "windows", "office"), "socio_david", True),
    (("coal",), "socio_miguel", False),
]

# Gastos sin factura (decidido 14/11/2026): palabras del concepto → (tipo de gasto, gasto de un socio,
# no deducible en el IRPF, grupo para el informe).
REGLAS_SIN_FACTURA = [
    (("descuadre",), "629", False, False, "Redondeo de otra factura"),
    (("cee fo",), "631", False, False, "Tasa de un CEE de final de obra que asume CEREN"),
    (("robo", "liquidacion cuenta", "liquidación cuenta"), "626", False, False, "Banco (justifica el extracto)"),
    (("asemas", "seguro"), "625", True, False, "Seguros a nombre de los socios, pagados por CEREN"),
    (("coal", "coacyle", "cocyle", "coava", "peritos", "visado"), "629", True, False,
     "Colegio y visados a nombre de los socios, pagados por CEREN"),
    (("finetwork",), "628", True, False, "Contratos a nombre de los socios, pagados por CEREN"),
    (("ionos", "dropbox", "licencia", "windows", "office"), "629", True, False,
     "Contratos a nombre de los socios, pagados por CEREN"),
    (("render", "informática", "informatica"), "678", False, True, "Donaciones"),
    (("comida", "chupito", "libanes"), "6291", False, True, "Representación sin factura"),
    (("parking",), "624", False, True, "Sin documento"),
    (("cartucho", "pincho", "tranquicomiz"), "600", False, True, "Sin documento"),
]

CATEGORIAS = {
    "ingreso_sin_factura": "Ingresos sin factura",
    "cobro": "Cobros: qué factura se cobra",
    "socio_compensado": "Gastos de un socio compensados en el Excel (g david / g miguel)",
    "inversion": "¿Gasto del año o inversión que se amortiza?",
    "impuesto": "Impuestos: lo pagado no coincide con lo calculado",
    "irpf_socios": "IRPF de los socios pagado desde CEREN",
    "socios": "Movimientos entre socios",
    "imputar": "Gastos de un socio: ¿de cuál?",
    "fecha": "Fechas que no son del año",
    "factura": "Facturas",
    "tasas": "Tasas y suplidos",
    "apertura": "Saldos iniciales",
    "pendiente": "Sin tratamiento claro (cuenta 555)",
    "descuadre": "La fila no mueve lo mismo que en el Excel",
    "decidida": "Ya decididas (para comprobar)",
}


@dataclass
class Duda:
    fila: int
    fecha: str
    concepto: str
    importe: int
    categoria: str
    motivo: str
    hecho: str


@dataclass
class Resultado:
    contadores: dict[str, int] = field(default_factory=lambda: defaultdict(int))
    dudas: list[Duda] = field(default_factory=list)
    notas: list[str] = field(default_factory=list)          # criterios generales aplicados
    comparacion: list[tuple[str, int, int]] = field(default_factory=list)   # (qué, Excel, CerenGEST)


# --- Lectura ------------------------------------------------------------------------------------

def _cent(v) -> int:
    if v is None or isinstance(v, str) and not v.strip():
        return 0
    try:
        return int((D(str(v)) * 100).quantize(D(1), ROUND_HALF_UP))
    except Exception:
        return 0


def _txt(v) -> str:
    return "" if v is None else str(v).strip()


def _fecha(v) -> str | None:
    if isinstance(v, datetime):
        return v.date().isoformat()
    if isinstance(v, date):
        return v.isoformat()
    return None


def _eur(c: int) -> str:
    return op._eur(c)


@dataclass
class Fila:
    n: int
    valores: tuple

    def v(self, col):
        i = C[col]
        return self.valores[i] if i < len(self.valores) else None

    def c(self, col) -> int:
        return _cent(self.v(col))

    @property
    def fecha(self):
        return _fecha(self.v("B"))

    @property
    def concepto(self) -> str:
        return _txt(self.v("C"))

    @property
    def tipo(self) -> str:
        return _txt(self.v("E")).upper()

    @property
    def subtipo(self) -> str:
        return _txt(self.v("F")).upper()

    def entradas(self) -> dict[str, int]:
        return {m: self.c(e) for m, (e, _, _) in MEDIOS.items() if self.c(e)}

    def salidas(self) -> dict[str, int]:
        return {m: self.c(s) for m, (_, s, _) in MEDIOS.items() if self.c(s)}


def _refs_factura(texto: str) -> list[str]:
    """Números de factura citados en un concepto: «f25_007», «F25029», «f25_08»..."""
    return [f"F{a}_{int(b):03d}" for a, b in re.findall(r"[fF]\s?(\d{2})_?(\d{2,3})(?!\d)", texto or "")]


def _leer_facturas(hoja) -> dict[str, dict]:
    facturas = {}
    for fila in hoja.iter_rows(min_row=4, values_only=True):
        numero = _txt(fila[0]).upper()
        if not numero or fila[2] is None:
            continue
        facturas[numero] = {
            "numero": numero, "expediente": _txt(fila[1]).upper(), "fecha": _fecha(fila[2]),
            "concepto": _txt(fila[3]), "base": _cent(fila[5]), "iva_pct": D(str(fila[6] or 0)) * 100,
            "ret_pct": D(str(fila[8] or 0)) * 100, "suplidos": _cent(fila[10]), "total": _cent(fila[11]),
            "cliente": _txt(fila[12]), "tipo": _txt(fila[22]),
        }
    return facturas


# --- Importación --------------------------------------------------------------------------------

class _Importador:
    def __init__(self, con, anio: int, facturas: dict[str, dict]):
        self.con, self.anio, self.facturas = con, anio, facturas
        self.r = Resultado()
        self.ops_factura: dict[str, str] = {}       # número → id de la operación
        self.movido: dict[int, dict[str, int]] = defaultdict(lambda: defaultdict(int))  # fila → cuenta → neto
        self.cuentas = {}
        self.decisiones: dict[int, str] = {}

    # utilidades
    def duda(self, f: Fila | None, categoria, motivo, hecho, importe=0, fecha=None, concepto=None):
        self.r.dudas.append(Duda(f.n if f else 0, fecha or (f.fecha if f else ""), concepto or (f.concepto if f else ""),
                                 importe, categoria, motivo, hecho))

    def cuenta(self, bolsa: str) -> str:
        if bolsa not in self.cuentas:
            self.cuentas[bolsa] = op._cuenta_de(op._bolsa(self.con, bolsa))
        return self.cuentas[bolsa]

    def guardar(self, f: Fila | None, plan: op.Plan, datos: dict | None = None) -> str:
        plan.datos_extra = {**plan.datos_extra, "excel_fila": f.n if f else None}
        id_op = op._guardar(self.con, plan, datos or {}, None)
        if f:
            for ln in plan.lineas:
                self.movido[f.n][ln.cuenta] += ln.debe_cent - ln.haber_cent
        self.r.contadores[f"operaciones: {op.TIPOS.get(plan.tipo, {}).get('nombre') or op.OTROS_TIPOS.get(plan.tipo, plan.tipo)}"] += 1
        return id_op

    def apuntar(self, f: Fila | None, tipo: str, datos: dict) -> str:
        return self.guardar(f, op.preparar(self.con, tipo, datos), datos)

    def plan(self, f: Fila, concepto: str, lineas: list[Linea], tipo="migracion", **kw) -> op.Plan:
        return op.Plan(tipo, kw.pop("fecha", None) or self.fecha(f), concepto, kw.pop("importe", None) or
                       sum(l.debe_cent for l in lineas), lineas, **kw)

    def pendiente_555(self, f: Fila, motivo: str, categoria="pendiente"):
        """Mueve los bancos y socios como en el Excel; la contrapartida, a la 555."""
        lineas = [Linea(self.cuenta(m), debe_cent=v) for m, v in f.entradas().items()]
        lineas += [Linea(self.cuenta(m), haber_cent=v) for m, v in f.salidas().items()]
        neto = sum(l.debe_cent - l.haber_cent for l in lineas)
        if neto > 0:
            lineas.append(Linea("555", haber_cent=neto))
        elif neto < 0:
            lineas.append(Linea("555", debe_cent=-neto))
        if len(lineas) >= 2 and any(l.debe_cent or l.haber_cent for l in lineas):
            self.guardar(f, self.plan(f, f"{f.concepto} (pendiente de aplicar)", lineas))
        self.duda(f, categoria, motivo, "Importado contra la cuenta 555 «Partidas pendientes de aplicación».",
                  abs(neto) or sum(f.entradas().values()) + sum(f.salidas().values()))

    def fecha(self, f: Fila) -> str:
        fecha = f.fecha
        if fecha and fecha[:4] == str(self.anio):
            return fecha
        # Fecha de otro año en la hoja de este año: se toma la del mismo día y mes en este año.
        if fecha and fecha[:4] not in ("1900",):
            nueva = f"{self.anio}{fecha[4:]}"
        else:
            nueva = self._fecha_vecina(f)
        self.duda(f, "fecha", f"La fecha del Excel es {fecha or 'vacía'}.", f"Importado con fecha {nueva}.",
                  fecha=nueva)
        f.valores = tuple(datetime.fromisoformat(nueva) if i == C["B"] else v for i, v in enumerate(f.valores))
        return nueva

    def _fecha_vecina(self, f: Fila) -> str:
        for g in reversed(self.filas[: self.filas.index(f)]):
            if g.fecha and g.fecha[:4] == str(self.anio):
                return g.fecha
        return f"{self.anio}-01-01"

    def expediente_de(self, texto: str) -> str | None:
        m = re.search(r"(?<![A-Za-z0-9])[eE](\d{2})[_ ]?(\d{3})", texto or "")    # también «…_e25_015»
        if not m:
            return None
        fila = self.con.execute("SELECT id FROM expedientes WHERE codigo = ?", (f"E{m[1]}_{m[2]}",)).fetchone()
        return fila[0] if fila else None

    def tercero_de(self, codigo: str) -> str | None:
        fila = self.con.execute("SELECT id FROM terceros WHERE codigo = ?", (codigo,)).fetchone()
        return fila[0] if fila else None

    # --- Filas ya decididas ---
    def decidido(self, f: Fila, tratamiento: str):
        entradas, salidas = f.entradas(), f.salidas()
        lineas = [Linea(self.cuenta(m), debe_cent=v) for m, v in entradas.items()]
        lineas += [Linea(self.cuenta(m), haber_cent=v) for m, v in salidas.items()]
        neto = sum(entradas.values()) - sum(salidas.values())
        if tratamiento == "donacion":
            if len(salidas) != 1 or entradas:
                raise ValueError(f"Fila {f.n}: una donación sale de un solo banco o socio.")
            (pagador, total), = salidas.items()
            self.apuntar(f, "gasto_sin_factura", {"fecha": self.fecha(f), "concepto": f.concepto, "total": _eur(total),
                                                  "tipo_gasto": "678", "grupo": "comunes", "banco": pagador,
                                                  "no_deducible": "1"})
            self.r.contadores["decididas: donacion"] += 1
            return
        if tratamiento == "personal_de_socios":
            if any(m.startswith("banco_") for m in {**entradas, **salidas}):
                raise ValueError(f"Fila {f.n}: mueve dinero de un banco de CEREN, no puede ser personal.")
            self.r.contadores["filas personales de los socios (no se importan)"] += 1
            self.duda(f, "decidida", TRATAMIENTOS[tratamiento], "No importado.", sum(entradas.values()) +
                      sum(salidas.values()))
            return
        if tratamiento == "pagado_por_socio_a_cuenta":
            if entradas or any(not m.startswith("socio_") for m in salidas):
                raise ValueError(f"Fila {f.n}: solo vale para pagos de los socios.")
            contra = [Linea(op.cuenta_resultado(op._bolsa(self.con, m)), debe_cent=v) for m, v in salidas.items()]
        elif tratamiento in ("cobro_de_mas", "devolucion_a_cliente"):
            contra = [Linea("430", haber_cent=neto) if neto > 0 else Linea("430", debe_cent=-neto)]
        elif tratamiento == "subvencion":
            contra = [Linea("740", haber_cent=neto)]
        elif tratamiento == "devolucion_tasas_anteriores":
            contra = [Linea("778", haber_cent=neto)]
        elif tratamiento == "anticipo_pendiente_de_factura":
            contra = [Linea("438", haber_cent=neto, expediente_id=self.expediente_de(f.concepto))]
        elif tratamiento == "cobro_por_cuenta_de_socios":
            socios = [s for s in op.bolsas(self.con, "socio") if s["participacion"]]
            contra, repartido = [], 0
            for i, s in enumerate(socios):
                parte = neto - repartido if i == len(socios) - 1 else                     int((D(neto) * D(s["participacion"]) / 100).quantize(D(1), ROUND_HALF_UP))
                repartido += parte
                contra.append(Linea(op.cuenta_resultado(s), haber_cent=parte))
        self.guardar(f, self.plan(f, f.concepto, lineas + contra, importe=abs(neto)))
        self.r.contadores[f"decididas: {tratamiento}"] += 1
        self.duda(f, "decidida", TRATAMIENTOS[tratamiento], "Importado así.", abs(neto))

    # --- Saldos iniciales ---
    def apertura(self, f: Fila):
        fecha = f"{self.anio}-01-01"
        lineas = [Linea(self.cuenta(m), debe_cent=f.c(e)) for m, (e, _, _) in MEDIOS.items() if f.c(e) > 0]
        lineas += [Linea(self.cuenta(m), haber_cent=f.c(s)) for m, (_, s, _) in MEDIOS.items() if f.c(s) > 0]
        if f.c("M"):
            lineas.append(Linea("430", debe_cent=f.c("M"), concepto="Facturas de años anteriores sin cobrar"))
        if f.c("BL"):
            lineas.append(Linea("4750", haber_cent=-f.c("BL"), concepto="IVA del 4T del año anterior"))
        if f.c("BP"):
            lineas.append(Linea("100", haber_cent=f.c("BP"), concepto="Fondos propios"))
        if f.c("BG"):
            # Lo que CEREN debía a los socios a 31/12 por el acuerdo del IRPF (decidido): a sus cuentas, a medias.
            debido = -f.c("BG")
            mitad = debido // 2
            for (nombre, socio, _), parte in zip(SOCIOS, (debido - mitad, mitad)):
                lineas.append(Linea(op.cuenta_resultado(op._bolsa(self.con, socio)), haber_cent=parte,
                                    concepto=f"Pendiente de pagar a {nombre} por el IRPF (acuerdo)"))
            self.r.contadores["saldo inicial: IRPF debido a los socios, a sus cuentas"] += 1
        neto = sum(l.debe_cent - l.haber_cent for l in lineas)
        if neto:
            lineas.append(Linea("555", haber_cent=neto) if neto > 0 else Linea("555", debe_cent=-neto))
            self.duda(f, "apertura", "Los saldos iniciales no cuadran.", "La diferencia va a la 555.", abs(neto),
                      fecha=fecha)
        self.guardar(None, op.Plan("apertura", fecha, f"Saldos iniciales a 1/1/{self.anio} (del Excel)",
                                   sum(l.debe_cent for l in lineas), lineas))
        self.duda(f, "apertura", "Las facturas de años anteriores sin cobrar entran como un único saldo de clientes "
                  f"({_eur(f.c('M'))} €), sin saber de qué factura es cada euro.",
                  "Los cobros de facturas de años anteriores rebajan ese saldo.", f.c("M"), fecha=fecha)

    # --- FACTURA ---
    def factura(self, f: Fila):
        numero = _txt(f.v("D")).upper()
        fac = self.facturas.get(numero)
        if not fac:
            return self.pendiente_555(f, f"La factura {numero or '(sin número)'} no está en la hoja FACTURAS.",
                                      "factura")
        fecha_contab = self.fecha(f)
        fecha = fac["fecha"] if fac["fecha"] and fac["fecha"][:4] == str(self.anio) else fecha_contab
        id_e = self.con.execute("SELECT id FROM expedientes WHERE codigo = ?", (fac["expediente"],)).fetchone()
        id_e = id_e[0] if id_e else None
        cliente = self.tercero_de(fac["cliente"])
        if fecha != fecha_contab:
            self.duda(f, "fecha", f"Fecha en CONTABILIDAD {fecha_contab} y en FACTURAS {fac['fecha']}.",
                      f"La factura va con la fecha de FACTURAS ({fecha}); su tasa y su cobro, con la de "
                      "CONTABILIDAD.", fac["total"])
        concepto = f"{fac['expediente']} {fac['concepto']}".strip()
        if fac["base"] < 0:
            base, cuota = -fac["base"], -_cent(D(fac["base"]) / 100 * fac["iva_pct"] / 100)
            total = base + cuota
            lineas = [Linea("705", debe_cent=base, tercero_id=cliente, expediente_id=id_e),
                      Linea("477", debe_cent=cuota, tercero_id=cliente, expediente_id=id_e),
                      Linea("430", haber_cent=total, tercero_id=cliente, expediente_id=id_e)]
            plan = op.Plan("factura_emitida", fecha, f"Factura rectificativa {numero} · {concepto}", -total, lineas,
                           id_e, cliente, numero,
                           iva=[op._linea_iva("repercutido", -base, fac["iva_pct"] / 100, -cuota)])
            self.ops_factura[numero] = self.guardar(f, plan)
            self.duda(f, "factura", f"Factura rectificativa ({fac['concepto']}). La factura anulada es de un año "
                      "anterior, así que rebaja el saldo inicial de clientes.",
                      "Importada en negativo (resta ingresos e IVA).", total)
            return
        datos = {"fecha": fecha, "numero": numero, "expediente": id_e or "", "tercero": cliente or "",
                 "concepto": concepto, "base": _eur(fac["base"]), "iva_pct": format(fac["iva_pct"].normalize(), "f"),
                 "ret_pct": format(fac["ret_pct"].normalize(), "f"), "suplidos": _eur(fac["suplidos"]) if fac["suplidos"] else ""}
        try:
            id_f = self.apuntar(f, "factura_emitida", datos)
        except DatoInvalido as exc:
            return self.pendiente_555(f, f"No se pudo importar la factura {numero}: {exc}", "factura")
        self.ops_factura[numero] = id_f
        total = self.con.execute("SELECT importe_cent FROM operaciones WHERE id = ?", (id_f,)).fetchone()[0]
        if f.c("M") and abs(total - f.c("M")) > 1:
            self.duda(f, "factura", f"Total en CONTABILIDAD {_eur(f.c('M'))} € y calculado {_eur(total)} €.",
                      "Se usa el calculado con la hoja FACTURAS.", total)
        salidas, entradas = f.salidas(), f.entradas()
        # Tasa del cliente pagada en el momento (el suplido de la factura)
        tasa = f.c("U") or fac["suplidos"]
        pagador = next((m for m, v in salidas.items() if v == tasa), None) if tasa else None
        if pagador and id_e:
            self.apuntar(f, "pago_tasa_cliente", {"fecha": fecha_contab, "expediente": id_e, "tercero": cliente or "",
                                                  "concepto": f"Tasa {numero}", "importe": _eur(tasa),
                                                  "banco": pagador})
            salidas.pop(pagador)
        # Cobro en la misma fila
        if f.c("N"):
            cobrado = sum(entradas.values())
            medio = max(entradas, key=entradas.get) if entradas else None
            if medio:
                self.cobrar(f, numero, id_f, f.c("N"), medio, cliente, id_e)
                entradas.pop(medio)
            if f.c("N") > total:
                self.duda(f, "cobro", f"Se cobran {_eur(f.c('N'))} € de una factura de {_eur(total)} €.",
                          "Apuntado lo cobrado: el cliente queda con saldo a su favor.", f.c("N") - total)
            if cobrado != f.c("N") or not medio:
                self.duda(f, "cobro", f"Cobro de {_eur(f.c('N'))} € y entrada en bancos o socios de {_eur(cobrado)} €.",
                          "Se apunta el cobro por lo que entra.", f.c("N"))
        restos = {**entradas, **{m: -v for m, v in salidas.items()}}
        if restos:
            self.duda(f, "descuadre", "Movimientos de la fila que no se explican: " +
                      ", ".join(f"{MEDIOS[m][2]} {_eur(v)} €" for m, v in restos.items()),
                      "No se han importado: revisar.", sum(abs(v) for v in restos.values()))

    def cobrar(self, f: Fila, numero, id_f, importe, medio, cliente, id_e):
        fecha = self.fecha(f)
        lineas = [Linea(self.cuenta(medio), debe_cent=importe, expediente_id=id_e),
                  Linea("430", haber_cent=importe, tercero_id=cliente, expediente_id=id_e)]
        self.guardar(f, op.Plan("cobro", fecha, f"Cobro factura {numero}", importe, lineas, id_e, cliente, numero,
                                vinculo_id=id_f))

    # --- COBRO ---
    def cobro(self, f: Fila):
        fecha = self.fecha(f)
        entradas = f.entradas()
        ventas = f.c("Y") + f.c("Z") + f.c("AA")
        if f.c("N"):
            if len(entradas) != 1 or sum(entradas.values()) != f.c("N"):
                return self.pendiente_555(f, "Cobro que no entra entero en un banco o socio.", "cobro")
            medio = next(iter(entradas))
            return self.repartir_cobro(f, f.c("N"), medio)
        if ventas and entradas:
            return self.ingreso_sin_factura(f, entradas, ventas)
        if entradas and not f.salidas():
            return self.pendiente_555(f, "Entra dinero sin factura, cobro ni ingreso asociado (¿devolución?).",
                                      "pendiente")
        return self.pendiente_555(f, "Cobro sin cobro de factura ni ingreso.", "pendiente")

    def repartir_cobro(self, f: Fila, importe: int, medio: str):
        fecha = self.fecha(f)
        refs = _refs_factura(f.concepto)
        queda = importe
        hechas = []
        for numero in refs:
            id_f = self.ops_factura.get(numero)
            if not id_f or queda <= 0:
                continue
            fop = self.con.execute("SELECT * FROM operaciones WHERE id = ?", (id_f,)).fetchone()
            pend = op.pendiente_de(self.con, fop)
            if pend <= 0:
                continue
            parte = min(pend, queda)
            self.cobrar(f, numero, id_f, parte, medio, fop["tercero_id"], fop["expediente_id"])
            queda -= parte
            hechas.append(numero)
        anteriores = [r for r in refs if int(r[1:3]) < self.anio % 100]
        if queda and len(anteriores) < len(refs) or queda and not refs:
            # Sin número de factura (o con uno que ya está cobrado) pero con expediente: su factura pendiente.
            id_e = self.expediente_de(f.concepto)
            for fop, pend in (op.pendientes(self.con, "factura_emitida") if id_e else []):
                if fop["expediente_id"] == id_e and queda:
                    parte = min(pend, queda)
                    self.cobrar(f, fop["referencia"], fop["id"], parte, medio, fop["tercero_id"], id_e)
                    hechas.append(fop["referencia"])
                    queda -= parte
            if hechas and not refs:
                self.duda(f, "cobro", "El concepto no dice el número de factura, pero sí el expediente.",
                          f"Asignado a {', '.join(hechas)}, la factura pendiente de ese expediente.", importe - queda)
        if queda and not refs:
            # Sin referencia: la factura pendiente más antigua por ese mismo importe.
            for fop, pend in op.pendientes(self.con, "factura_emitida"):
                if pend == queda:
                    self.cobrar(f, fop["referencia"], fop["id"], queda, medio, fop["tercero_id"], fop["expediente_id"])
                    self.duda(f, "cobro", "El concepto no dice qué factura se cobra.",
                              f"Asignado a {fop['referencia']} (la pendiente más antigua por {_eur(queda)} €).", queda)
                    hechas.append(fop["referencia"])
                    queda = 0
                    break
        if queda:
            lineas = [Linea(self.cuenta(medio), debe_cent=queda), Linea("430", haber_cent=queda)]
            self.guardar(f, op.Plan("migracion", fecha, f.concepto or "Cobro", queda, lineas))
            if anteriores:
                self.r.contadores["cobros de facturas de años anteriores (rebajan el saldo inicial)"] += 1
            else:
                self.duda(f, "cobro", ("No se encuentra pendiente la factura " + ", ".join(refs)) if refs
                          else "El concepto no dice qué factura se cobra y no hay ninguna pendiente por ese importe.",
                          f"Apuntado como cobro de clientes sin factura ({_eur(queda)} €)"
                          + (f"; el resto, a {', '.join(hechas)}." if hechas else "."), queda)

    def ingreso_sin_factura(self, f: Fila, entradas: dict, ventas: int):
        lineas = [Linea(self.cuenta(m), debe_cent=v) for m, v in entradas.items()]
        lineas.append(Linea("705", haber_cent=ventas, expediente_id=self.expediente_de(f.concepto)))
        neto = sum(entradas.values()) - ventas
        for m, v in f.salidas().items():
            lineas.append(Linea(self.cuenta(m), haber_cent=v))
            neto -= v
        if neto:
            lineas.append(Linea("555", haber_cent=neto) if neto > 0 else Linea("555", debe_cent=-neto))
        self.guardar(f, self.plan(f, f"Ingreso sin factura: {f.concepto}", lineas, importe=ventas))
        quien = ", ".join(MEDIOS[m][2] for m in entradas)
        pista = ""
        sin_iva = D(ventas) / D("1.21")
        if (sin_iva / 100) == (sin_iva / 100).to_integral_value():
            pista = f" Parece honorarios con el IVA incluido ({_eur(int(sin_iva))} € + 21 %)."
        self.duda(f, "ingreso_sin_factura", f"Cobro de {_eur(ventas)} € sin factura (lo recibe {quien}).{pista} "
                  "Falta la factura: hay que emitirla o regularizarlo con la asesoría.",
                  "Importado como ingreso (cuenta 705), sin IVA hasta que se regularice. Nunca fuera del libro.",
                  ventas)

    # --- GASTO ---
    def gasto(self, f: Fila):
        fecha = self.fecha(f)
        salidas, entradas = f.salidas(), f.entradas()
        texto = f.concepto.lower()
        if "ajuste" in texto or "iva socios" in texto:
            return self.pendiente_555(f, "Parece un ajuste (con un cliente o entre CEREN y los socios), no un gasto.")
        compensado = None
        for m in ("socio_david", "socio_miguel"):
            if m in salidas and entradas.get(m) == salidas[m]:
                compensado = m
                entradas.pop(m)
        pagadores = list(salidas)
        if len(pagadores) > 1 or entradas:
            return self.pendiente_555(f, "Gasto pagado desde varios sitios o con entradas de dinero.", "pendiente")
        pagador = pagadores[0] if pagadores else None
        total = salidas.get(pagador, 0)
        expediente = self.expediente_de(f.concepto) or ""
        if f.subtipo == "GASOLINA":
            return self.gasolina(f, pagador, total)
        tasa_iva = D(str(f.v("AC") or 0))
        columna = next((c for c in COLUMNAS_GASTO if f.c(c)), None)
        if f.subtipo == "CON_FACTURA" and tasa_iva and columna:
            tipo_gasto, grupo = COLUMNAS_GASTO[columna]
            base_excel = f.c(columna)
            ret = f.c("BJ")
            ret_pct = (D(ret) / base_excel * 100).quantize(D(1)) if ret and base_excel else D(0)
            if f.c("AW"):
                # Compra a plazos (CYPE). Se declaró como gasto entero del año y así se queda (decidido):
                # no se da de alta como bien de inversión.
                if not pagador:
                    pagador, total = "pendiente", f.c("AW")
                self.r.contadores["compras a plazos llevadas al gasto del año (como se declaró)"] += 1
            if not pagador:
                return self.pendiente_555(f, "Gasto con factura sin indicar quién lo paga.", "pendiente")
            datos = {"fecha": fecha, "concepto": f.concepto, "total": _eur(total), "iva_pct": str(tasa_iva * 100),
                     "ret_pct": str(ret_pct), "tipo_gasto": tipo_gasto, "grupo": grupo, "banco": pagador,
                     "expediente": expediente, "tercero": "", "numero": "", "asume_socio": "1" if compensado else ""}
            try:
                plan = op.preparar(self.con, "gasto_factura", datos)
            except DatoInvalido as exc:
                return self.pendiente_555(f, f"No se pudo importar el gasto: {exc}", "pendiente")
            base = plan.iva[0]["base_cent"] if plan.iva else 0
            if abs(base - base_excel) > 2:
                self.duda(f, "descuadre", f"Base en el Excel {_eur(base_excel)} € y calculada {_eur(base)} €.",
                          "Se usa la calculada con el total pagado.", total)
            self.guardar(f, plan, datos)
        elif f.subtipo in ("SIN_FACTURA", "CON_FACTURA"):
            if f.subtipo == "CON_FACTURA" and "descuadre" not in texto:
                self.duda(f, "pendiente", "Marcado CON_FACTURA pero sin IVA ni tipo de gasto.",
                          "Importado como gasto sin factura.", total)
            if not pagador:
                return self.pendiente_555(f, "Gasto sin indicar quién lo paga.", "pendiente")
            regla = next((r for r in REGLAS_SIN_FACTURA if any(p in texto for p in r[0])), None)
            tipo_gasto, de_socio, no_deducible, grupo_inf = regla[1:] if regla else ("629", False, False, None)
            imputado = ""
            if de_socio:
                imputado = ("socio_david" if "david" in texto else "socio_miguel" if "miguel" in texto else "")
                if not imputado:
                    defecto = next((t for t in TITULAR_POR_DEFECTO if any(p in texto for p in t[0])), None)
                    if defecto:
                        imputado = defecto[1]
                        if not defecto[2]:
                            self.duda(f, "imputar", f"{grupo_inf}: el concepto no dice de qué socio es; "
                                      f"seguramente de {MEDIOS[imputado][2].capitalize()}.",
                                      f"Imputado a {MEDIOS[imputado][2].capitalize()} (a confirmar).", total)
                    else:
                        self.duda(f, "imputar", f"{grupo_inf}, pero no se sabe a nombre de qué socio está.",
                                  "Importado como gasto de CEREN (se reparte entre los dos).", total)
            if not regla:
                self.duda(f, "pendiente", "Gasto sin factura que no encaja en ningún grupo.",
                          "Importado como gasto deducible (otros servicios, 629).", total)
            datos = {"fecha": fecha, "concepto": f.concepto, "total": _eur(total), "tipo_gasto": tipo_gasto,
                     "grupo": "comunes", "banco": pagador, "expediente": expediente,
                     "asume_socio": "1" if compensado else "", "socio_imputado": imputado,
                     "no_deducible": "1" if no_deducible else ""}
            self.apuntar(f, "gasto_sin_factura", datos)
            self.r.contadores[f"gastos sin factura: {grupo_inf or 'sin grupo'}"] += 1
        else:
            return self.pendiente_555(f, f"Gasto de tipo «{f.subtipo}» desconocido.", "pendiente")
        if compensado:
            # Columna «g david» / «g miguel»: factura de CEREN que paga y asume el socio (decidido).
            self.r.contadores["gastos asumidos por un socio (g david / g miguel)"] += 1

    def gasolina(self, f: Fila, pagador: str | None, total: int):
        if not pagador:
            return self.pendiente_555(f, "Gasolina sin indicar quién la paga.", "pendiente")
        base = _cent(D(total) / 100 / D("1.21"))
        cuota = total - base
        deducible = cuota // 2
        lineas = [Linea("624", debe_cent=total - deducible), Linea("472", debe_cent=deducible),
                  Linea(self.cuenta(pagador), haber_cent=total)]
        mitad = base // 2
        iva = [op._linea_iva("soportado", mitad, D("0.21"), deducible),
               op._linea_iva("soportado", base - mitad, D("0.21"), cuota - deducible, deducible=False)]
        self.guardar(f, op.Plan("gasto_factura", self.fecha(f), f"Gasolina: {f.concepto}", total, lineas,
                                grupo="arquitectura", iva=iva))
        self.r.contadores["gasolina: 50 % del IVA deducible"] += 1

    # --- REPARTO ---
    def reparto(self, f: Fila):
        fecha = self.fecha(f)
        salidas, entradas = f.salidas(), f.entradas()
        if f.subtipo in ("SUELDOS", "BENEFICIOS") and len(salidas) == 1 and not entradas:
            banco, total = next(iter(salidas.items()))
            self.repartir_entre_socios(f, total, banco, f.concepto)
            return
        if set(entradas) | set(salidas) <= {"socio_david", "socio_miguel"} and sum(entradas.values()) == sum(salidas.values()):
            lineas = [Linea(self.cuenta(m), debe_cent=v) for m, v in entradas.items()]
            lineas += [Linea(self.cuenta(m), haber_cent=v) for m, v in salidas.items()]
            self.guardar(f, self.plan(f, f.concepto, lineas))
            self.duda(f, "socios", "Ajuste entre las cuentas de los dos socios.",
                      "Importado tal cual: uno pasa a deber a CEREN lo que el otro deja de deber.", sum(entradas.values()))
            return
        self.pendiente_555(f, "Reparto que no encaja.", "socios")

    def repartir_entre_socios(self, f: Fila, total: int, banco: str, concepto: str):
        mitad = total // 2
        for (nombre, socio, _), parte in zip(SOCIOS, (total - mitad, mitad)):
            datos = {"fecha": self.fecha(f), "socio": socio, "importe": _eur(parte), "banco": banco,
                     "concepto": f"{concepto} ({nombre})"}
            plan = op.preparar(self.con, "socio_retira", datos)
            plan.datos_extra["a_cuenta"] = True
            self.guardar(f, plan, datos)

    # --- TRASVASE ---
    def trasvase(self, f: Fila):
        entradas, salidas = f.entradas(), f.salidas()
        ventas = f.c("Y") + f.c("Z") + f.c("AA")
        if ventas:
            return self.ingreso_sin_factura(f, entradas, ventas)
        if len(entradas) == 1 and len(salidas) == 1 and sum(entradas.values()) == sum(salidas.values()):
            (destino, importe), (origen, _) = next(iter(entradas.items())), next(iter(salidas.items()))
            es_socio = lambda m: m.startswith("socio_")
            fecha = self.fecha(f)
            if not es_socio(destino) and not es_socio(origen):
                return self.apuntar(f, "traspaso", {"fecha": fecha, "origen": origen, "destino": destino,
                                                    "importe": _eur(importe), "concepto": f.concepto})
            if es_socio(destino) and not es_socio(origen):
                # En el Excel va a la cuenta del socio: préstamo o devolución, no a cuenta del beneficio.
                return self.apuntar(f, "socio_retira", {"fecha": fecha, "socio": destino, "banco": origen,
                                                        "importe": _eur(importe), "concepto": f.concepto,
                                                        "corriente": "1"})
            if es_socio(origen) and not es_socio(destino):
                return self.apuntar(f, "socio_aporta", {"fecha": fecha, "socio": origen, "banco": destino,
                                                        "importe": _eur(importe), "concepto": f.concepto})
        self.pendiente_555(f, "Trasvase que no encaja.", "pendiente")

    # --- LIQUIDACIONES ---
    def liquidacion(self, f: Fila):
        fecha = self.fecha(f)
        salidas = f.salidas()
        if len(salidas) != 1 or f.entradas():
            return self.pendiente_555(f, "Liquidación pagada desde varios sitios.", "pendiente")
        banco, pagado = next(iter(salidas.items()))
        if f.c("BL"):
            return self.impuesto(f, "303", banco, pagado)
        if f.c("BK") or f.c("BI"):
            return self.impuesto(f, "111", banco, pagado)
        if f.c("BG"):
            # Acuerdo entre los socios (decidido): CEREN les paga lo que le habría tocado de impuestos si
            # fuera una sociedad (el 20 % del beneficio), a medias y a menudo con retraso. Es un reparto
            # a cuenta del beneficio, no un impuesto de CEREN.
            self.repartir_entre_socios(f, pagado, banco, f"Pago a los socios por el IRPF (acuerdo): {f.concepto}")
            self.r.contadores["pagos a los socios por el IRPF (retiradas a cuenta, a medias)"] += 1
            return
        if f.c("AV"):
            return self.plazo_inversion(f, banco, pagado)
        if f.c("U"):
            return self.tasa_pagada(f, banco, pagado)
        self.pendiente_555(f, "Liquidación de tipo desconocido.", "pendiente")

    def impuesto(self, f: Fila, modelo: str, banco: str, pagado: int):
        m = re.search(r"([1-4])\s*[tT]", f.concepto)
        anio = int(a[0]) if (a := re.findall(r"20\d\d", f.concepto)) else self.anio
        if not m:
            return self.pendiente_555(f, f"Pago del {modelo} sin trimestre en el concepto.", "impuesto")
        trimestre = f"{anio}-{m[1]}T"
        fecha = self.fecha(f)
        if anio < self.anio:
            lineas = [Linea("4750" if modelo == "303" else "4751", debe_cent=pagado), Linea(self.cuenta(banco), haber_cent=pagado)]
            self.guardar(f, self.plan(f, f"Modelo {modelo} {trimestre} (del año anterior)", lineas))
            return
        if modelo == "303":
            self.compensar_anteriores(int(m[1]))
        try:
            plan = op.preparar(self.con, f"impuesto_{modelo}", {"fecha": fecha, "trimestre": trimestre, "banco": banco})
        except DatoInvalido as exc:
            return self.pendiente_555(f, f"Modelo {modelo} de {trimestre}: {exc}", "impuesto")
        calculado = plan.importe_cent
        compensa = 0
        if modelo == "303" and calculado > pagado:
            a_compensar = self.con.execute("""SELECT COALESCE(SUM(ap.debe_cent - ap.haber_cent), 0) FROM apuntes ap
                                              WHERE ap.cuenta = '4709'""").fetchone()[0]
            compensa = min(a_compensar, calculado - pagado)
            if compensa:
                plan.lineas.append(Linea("4709", haber_cent=compensa))
                calculado -= compensa
                self.r.contadores["303 con IVA a compensar de trimestres anteriores"] += 1
        if compensa or calculado != pagado:
            # Del banco sale lo pagado de verdad.
            cuenta_banco = self.cuenta(banco)
            plan.lineas = [l for l in plan.lineas if l.cuenta != cuenta_banco]
            plan.lineas.append(Linea(cuenta_banco, haber_cent=pagado))
            plan.importe_cent = pagado
        if calculado != pagado:
            dif = pagado - calculado
            plan.lineas.append(Linea("555", debe_cent=dif) if dif > 0 else Linea("555", haber_cent=-dif))
            self.duda(f, "impuesto", f"Modelo {modelo} de {trimestre}: pagado {_eur(pagado)} € y calculado por "
                      f"CerenGEST con lo importado {_eur(calculado)} €.",
                      f"Apuntado lo pagado; la diferencia ({_eur(dif)} €) va a la 555.", abs(dif))
        self.guardar(f, plan, {"trimestre": trimestre, "banco": banco})

    def compensar_anteriores(self, hasta: int):
        """Trimestres del año con el 303 a compensar (resultado negativo) que no tienen fila en el Excel."""
        for n in range(1, hasta):
            trimestre = f"{self.anio}-{n}T"
            if self.con.execute("SELECT 1 FROM operaciones WHERE tipo = 'impuesto_303' AND referencia = ?"
                                " AND estado = 'activa'", (trimestre,)).fetchone():
                continue
            if op.iva_trimestre(self.con, trimestre)["resultado"] < 0:
                mes = n * 3 + 1
                fecha = f"{self.anio}-{mes:02d}-20"
                plan = op.preparar(self.con, "impuesto_303", {"fecha": fecha, "trimestre": trimestre,
                                                               "banco": "banco_bbva_ceren"})
                self.guardar(None, plan, {"trimestre": trimestre})
                self.duda(None, "impuesto", f"El 303 de {trimestre} sale a compensar y no tiene fila en el Excel.",
                          f"Apuntado a compensar el {fecha}; se descuenta en el siguiente pago.",
                          plan.lineas[-1].debe_cent,
                          fecha=fecha, concepto=f"IVA {trimestre} (modelo 303) a compensar")

    def plazo_inversion(self, f: Fila, banco: str, pagado: int):
        for g, pend in op.pendientes(self.con, "gasto_factura"):
            if pend >= pagado and pend % pagado == 0:
                return self.apuntar(f, "pago_proveedor", {"fecha": self.fecha(f), "gasto": g["id"],
                                                          "importe": _eur(pagado), "banco": banco,
                                                          "concepto": f.concepto})
        self.pendiente_555(f, "Plazo de una compra a plazos que no se encuentra.", "inversion")

    def tasa_pagada(self, f: Fila, banco: str, pagado: int):
        for numero, fac in self.facturas.items():
            if fac["suplidos"] == pagado and numero in self.ops_factura:
                fop = self.con.execute("SELECT * FROM operaciones WHERE id = ?", (self.ops_factura[numero],)).fetchone()
                pagada = self.con.execute("SELECT 1 FROM operaciones WHERE tipo = 'pago_tasa_cliente' AND expediente_id = ?"
                                          " AND importe_cent = ?", (fop["expediente_id"], pagado)).fetchone()
                if fop["expediente_id"] and not pagada:
                    return self.apuntar(f, "pago_tasa_cliente", {"fecha": self.fecha(f), "expediente": fop["expediente_id"],
                                                                 "tercero": fop["tercero_id"] or "", "importe": _eur(pagado),
                                                                 "banco": banco, "concepto": f.concepto})
        self.pendiente_555(f, "Tasa pagada sin factura con ese suplido.", "tasas")

    # --- Comprobaciones ---
    def comprobar_filas(self, filas: list[Fila]):
        cuenta_medio = {self.cuenta(m): m for m in MEDIOS}
        for f in filas:
            if f.n not in self.movido:
                continue
            for cuenta, m in cuenta_medio.items():
                e, s, nombre = MEDIOS[m]
                excel = f.c(e) - f.c(s)
                nuestro = self.movido[f.n].get(cuenta, 0)
                explicada = any(d.fila == f.n and d.categoria in ("descuadre", "cobro", "irpf_socios")
                                for d in self.r.dudas) or (f.tipo == "REPARTO" and f.subtipo in ("SUELDOS", "BENEFICIOS"))                     or (f.tipo == "LIQUIDACIONES" and f.c("BG"))
                # Gasto asumido por el socio: en el Excel entra y sale de su columna; aquí no la toca.
                explicada = explicada or (f.tipo == "GASTO" and f.c(e) and f.c(e) == f.c(s))
                if excel != nuestro and not explicada:
                    self.duda(f, "descuadre", f"{nombre}: el Excel mueve {_eur(excel)} € y CerenGEST {_eur(nuestro)} €.",
                              "Revisar.", abs(excel - nuestro))


def _saldo(con, cuenta: str, hasta: str) -> int:
    return con.execute("""SELECT COALESCE(SUM(ap.debe_cent - ap.haber_cent), 0) FROM apuntes ap
                          JOIN asientos a ON a.id = ap.asiento_id WHERE ap.cuenta LIKE ? AND a.fecha <= ?""",
                       (f"{cuenta}%", hasta)).fetchone()[0]


def _comparar(imp: _Importador, filas_resumen: dict[str, Fila]):
    con, anio, r = imp.con, imp.anio, imp.r
    fin = f"{anio}-12-31"
    if "SALDO" not in filas_resumen or "ANUAL" not in filas_resumen:
        return
    saldo = filas_resumen["SALDO"]
    for m, (e, s, nombre) in MEDIOS.items():
        # En el Excel el saldo del socio es lo que CEREN le debe; aquí, lo que el socio nos debe.
        excel = -saldo.c(e) if m.startswith("socio_") else saldo.c(e)
        if m.startswith("socio_"):
            r.comparacion.append((f"Saldo a 31/12 · {nombre}: cuenta corriente (positivo: nos debe)", excel,
                                  _saldo(con, imp.cuenta(m), fin)))
            resultado = op.cuenta_resultado(op._bolsa(con, m))
            r.comparacion.append((f"Saldo a 31/12 · {nombre}: retribución y resultado, antes del cierre "
                                  "(positivo: repartido a cuenta del beneficio)", None,
                                  _saldo(con, resultado, fin)))
            continue
        r.comparacion.append((f"Saldo a 31/12 · {nombre}" + (" (positivo: nos debe)" if m.startswith("socio_") else ""),
                              excel, _saldo(con, imp.cuenta(m), fin)))
    r.comparacion.append(("Saldo a 31/12 · Clientes (facturas sin cobrar)", saldo.c("M"), _saldo(con, "430", fin)))
    r.comparacion.append(("Saldo a 31/12 · Tasas de clientes (positivo: pagadas por nosotros)", saldo.c("U"),
                          _saldo(con, "4400", fin)))
    r.comparacion.append(("Pendiente de aplicar (cuenta 555)", 0, _saldo(con, "555", fin)))
    anual = filas_resumen["ANUAL"]
    ingresos = -con.execute(f"""SELECT COALESCE(SUM(ap.debe_cent - ap.haber_cent), 0) FROM apuntes ap
                                JOIN asientos a ON a.id = ap.asiento_id
                                WHERE ap.cuenta LIKE '7%' AND substr(a.fecha, 1, 4) = ?""", (str(anio),)).fetchone()[0]
    r.comparacion.append((f"Ingresos de {anio} (sin IVA)", anual.c("Y") + anual.c("Z") + anual.c("AA"), ingresos))
    gastos = con.execute(f"""SELECT COALESCE(SUM(ap.debe_cent - ap.haber_cent), 0) FROM apuntes ap
                             JOIN asientos a ON a.id = ap.asiento_id
                             WHERE ap.cuenta LIKE '6%' AND substr(a.fecha, 1, 4) = ?""", (str(anio),)).fetchone()[0]
    r.comparacion.append((f"Gastos de {anio} (sin IVA deducible; sin amortizaciones)", None, gastos))
    for n in range(1, 5):
        t = filas_resumen.get(f"{n}T")
        if not t:
            continue
        iva = op.iva_por_tipos(con, *op.trimestre_fechas(f"{anio}-{n}T"))
        r.comparacion.append((f"IVA {n}T · repercutido", t.c("AH"), iva["total_repercutido"]))
        r.comparacion.append((f"IVA {n}T · soportado deducible", t.c("AE"), iva["total_deducible"]))
        r.comparacion.append((f"IVA {n}T · resultado del 303", t.c("AH") - t.c("AE"), iva["resultado"]))


# Tratamientos que se pueden decidir para una fila concreta (archivo «<excel>.decisiones.json»,
# junto al Excel: {"31": "cobro_de_mas", ...}). Sirven para las filas dudosas ya habladas.
TRATAMIENTOS = {
    "cobro_de_mas": "El cliente pagó de más: queda como saldo a su favor (no es ingreso).",
    "devolucion_a_cliente": "Devolución al cliente de lo que pagó de más.",
    "subvencion": "Subvención (cuenta 740): ingreso sin factura y sin IVA.",
    "cobro_por_cuenta_de_socios": "Dinero de los socios cobrado en una cuenta de CEREN (lo facturaron ellos): "
                                  "CEREN se lo debe, a partes según su participación. El ingreso va a la entidad "
                                  "de cada socio.",
    "personal_de_socios": "Movimiento personal de los socios, sin dinero de CEREN: no se importa.",
    "devolucion_tasas_anteriores": "Devolución de tasas pagadas por error en años anteriores: ingreso "
                                   "extraordinario (778), porque el gasto ya se contó aquel año.",
    "anticipo_pendiente_de_factura": "Cobro de honorarios pendiente de facturar: anticipo del cliente (438) hasta "
                                     "que se emita la factura. El IVA se devenga al cobrar: hay que facturarlo ya.",
    "donacion": "Donación (678): gasto no deducible.",
    "pagado_por_socio_a_cuenta": "Lo paga el socio de su bolsillo a cuenta de lo que CEREN le debe en su cuenta "
                                 "de retribución: pasa de una cuenta del socio a la otra.",
}


def leer_decisiones(ruta_excel: Path | str) -> dict[int, str]:
    import json

    ruta = Path(ruta_excel).with_suffix(".decisiones.json")
    if not ruta.exists():
        return {}
    datos = json.loads(ruta.read_text(encoding="utf-8"))
    desconocidos = {v for v in datos.values() if v not in TRATAMIENTOS}
    if desconocidos:
        raise ValueError(f"Tratamientos desconocidos en {ruta.name}: {', '.join(sorted(desconocidos))}.")
    return {int(k): v for k, v in datos.items()}


def importar_contabilidad(con, ruta_excel: Path | str, anio: int | None = None,
                          decisiones: dict[int, str] | None = None) -> Resultado:
    """Importa la hoja CONTABILIDAD (tras haber importado clientes y expedientes)."""
    import openpyxl

    ruta_excel = Path(ruta_excel)
    anio = anio or int(re.search(r"(20\d\d)", ruta_excel.name)[1])
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", UserWarning)
        libro = openpyxl.load_workbook(ruta_excel, read_only=True, data_only=True)
        try:
            facturas = _leer_facturas(libro["FACTURAS"])
            todas = [Fila(i + 1, fila) for i, fila in enumerate(libro["CONTABILIDAD"].iter_rows(values_only=True))]
        finally:
            libro.close()

    resumen: dict[str, Fila] = {}
    for f in todas[:12]:
        etiqueta, que = _txt(f.v("B")).upper(), _txt(f.v("C")).upper()
        if etiqueta == "ANUAL":
            resumen["ANUAL"] = f
        elif que == "SALDO" and "ANUAL" in resumen and "SALDO" not in resumen:
            resumen["SALDO"] = f
    for f in todas:
        b = _txt(f.v("B")).upper()
        if b[:1] in "1234" and "TR" in b and _txt(f.v("C")).upper() == "SUMAS":
            resumen[f"{b[0]}T"] = f
    apertura = next((f for f in todas if f.concepto.lower().startswith("situación")), None)
    filas = [f for f in todas if f.tipo and f is not apertura and isinstance(f.v("B"), (datetime, date))]

    imp = _Importador(con, anio, facturas)
    imp.filas = filas
    imp.decisiones = decisiones if decisiones is not None else leer_decisiones(ruta_excel)
    resumen["inicio"] = apertura
    orden = {"FACTURA": 0, "GASTO": 1, "COBRO": 2, "REPARTO": 2, "TRASVASE": 2, "LIQUIDACIONES": 3}
    with transaccion(con):
        con.execute("INSERT OR IGNORE INTO cuentas (codigo, nombre, tipo) VALUES "
                    "('555', 'Partidas pendientes de aplicación', 'activo'),"
                    " ('740', 'Subvenciones a la explotación', 'ingreso'),"
                    " ('778', 'Ingresos excepcionales', 'ingreso'),"
                    " ('438', 'Anticipos de clientes', 'pasivo')")
        # Los anticipos cuentan en la bolsa de clientes (rebajan lo que nos deben).
        con.execute("UPDATE bolsas SET cuentas = '430|438' WHERE codigo = 'clientes' AND cuentas = '430'")
        existentes = {b["codigo"] for b in op.bolsas(con, todas=True)}
        for nombre, codigo in BANCOS:
            if codigo not in existentes:
                op.nuevo_banco(con, nombre)
        for nombre, codigo, part in SOCIOS:
            if codigo not in existentes:
                op.nuevo_socio(con, nombre, part)
        if apertura:
            imp.apertura(apertura)
        def clave(f):
            o = orden.get(f.tipo, 9)
            if f.tipo == "COBRO" and not _refs_factura(f.concepto):
                o += 0.5       # los cobros que dicen la factura van primero
            return (o, f.fecha or "", f.n)

        for f in sorted(filas, key=clave):
            metodo = {"FACTURA": imp.factura, "COBRO": imp.cobro, "GASTO": imp.gasto, "REPARTO": imp.reparto,
                      "TRASVASE": imp.trasvase, "LIQUIDACIONES": imp.liquidacion}.get(f.tipo)
            imp.r.contadores["filas del Excel"] += 1
            if f.n in imp.decisiones:
                imp.decidido(f, imp.decisiones[f.n])
                continue
            if metodo is None:
                imp.pendiente_555(f, f"Tipo de fila «{f.tipo}» desconocido.")
                continue
            metodo(f)
        imp.comprobar_filas(filas)
        sin_usar = sorted(set(facturas) - set(imp.ops_factura))
        for numero in sin_usar:
            fac = facturas[numero]
            if fac["base"]:
                imp.duda(None, "factura", f"La factura {numero} está en FACTURAS pero no en CONTABILIDAD.",
                         "No se ha importado.", fac["total"], fecha=fac["fecha"], concepto=fac["concepto"])
    _comparar(imp, resumen)
    imp.r.notas = [
        "Gastos sin factura (decidido): colegio, seguros, visados y contratos a nombre de los socios los paga CEREN y "
        "son deducibles, imputados al socio (en el reparto se le cargan enteros); las del banco y la tasa del CEE, "
        "deducibles; donaciones, representación sin factura y compras sin documento, no deducibles.",
        "Gasolina: CerenGEST deduce el 50 % del IVA (lo decidido) y el resto va al gasto. En el Excel las filas de "
        "gasolina no llevan el tipo de IVA, así que de hecho no se dedujo nada; y no restan en el IRPF.",
        "Nóminas y sueldos de los socios: en una comunidad de bienes no son un gasto, sino retiradas a cuenta del "
        "beneficio. Se reparten a medias entre David y Miguel.",
        "Pagos a los socios por el IRPF: por acuerdo, CEREN les paga lo que le habría tocado de impuestos si fuera "
        "una sociedad (el 20 % del beneficio), a medias y a menudo con retraso. Son retiradas a cuenta del "
        "beneficio; cada socio presenta su propio 130.",
        "Comisiones de Tecnocasa (columna COMIS.): el Excel las calcula al facturar; CerenGEST solo las apunta cuando "
        "llega la factura de Tecnocasa y se paga.",
        "Columna NETO del Excel (ventas menos el 20 % para el IRPF): es una previsión propia; no se importa.",
    ]
    return imp.r


def guardar_informe(r: Resultado, destino: Path | str) -> Path:
    from openpyxl import Workbook
    from openpyxl.styles import Font

    from .excel import anadir_fila

    destino = Path(destino)
    libro = Workbook()
    h = libro.active
    h.title = "Comparación"
    anadir_fila(h, ["Qué", "Excel (€)", "CerenGEST (€)", "Diferencia (€)"])
    for que, excel, nuestro in r.comparacion:
        anadir_fila(h, [que, None if excel is None else excel / 100, nuestro / 100,
                        None if excel is None else (nuestro - excel) / 100])
    h.column_dimensions["A"].width = 70
    d = libro.create_sheet("Dudas")
    anadir_fila(d, ["Categoría", "Fila Excel", "Fecha", "Concepto", "Importe (€)", "Por qué", "Qué he hecho", "Decisión"])
    for x in sorted(r.dudas, key=lambda x: (list(CATEGORIAS).index(x.categoria), x.fecha or "", x.fila)):
        anadir_fila(d, [CATEGORIAS[x.categoria], x.fila or "", x.fecha, x.concepto, x.importe / 100, x.motivo, x.hecho, ""])
    for col, ancho in zip("ABCDEFGH", (40, 10, 11, 45, 12, 70, 60, 30)):
        d.column_dimensions[col].width = ancho
    n = libro.create_sheet("Criterios")
    anadir_fila(n, ["Criterio aplicado"])
    for nota in r.notas:
        anadir_fila(n, [nota])
    n.column_dimensions["A"].width = 140
    s = libro.create_sheet("Resumen")
    anadir_fila(s, ["Concepto", "Cantidad"])
    for k, v in r.contadores.items():
        anadir_fila(s, [k, v])
    s.column_dimensions["A"].width = 60
    for hoja in libro.worksheets:
        for celda in hoja[1]:
            celda.font = Font(bold=True)
        hoja.freeze_panes = "A2"
    destino.parent.mkdir(parents=True, exist_ok=True)
    libro.save(destino)
    return destino


def main() -> None:
    import argparse

    from . import entidad
    from .migracion import importar_cuentas

    raiz = Path(__file__).resolve().parents[1]
    p = argparse.ArgumentParser(description="Importa clientes, expedientes y contabilidad de CUENTAS_CEREN_<año>.xlsx")
    p.add_argument("excel", type=Path)
    p.add_argument("--entidad", default="ceren_prueba")
    p.add_argument("--nombre", default="CEREN Arquitectura C.B. (prueba de migración)")
    args = p.parse_args()
    carpeta = raiz / "datos"
    ruta = entidad.ruta_entidad(carpeta, args.entidad)
    if ruta.exists():
        con = entidad.abrir_entidad(ruta)
    else:
        con, recuperacion = entidad.crear_entidad(carpeta, args.entidad, args.nombre, "comunidad_bienes")
        print(f"Entidad «{args.entidad}» creada. Clave de recuperación: {recuperacion}")
    from .bd import fijar_usuario
    from .usuarios import USUARIO_SISTEMA

    fijar_usuario(con, USUARIO_SISTEMA)     # lo que apunte la migración queda como «sistema»
    print(importar_cuentas(con, args.excel).resumen())
    r = importar_contabilidad(con, args.excel)
    destino = guardar_informe(r, raiz / "exportaciones" /
                              f"informe_contabilidad_{args.entidad}_{datetime.now():%Y-%m-%d_%H%M%S}.xlsx")
    con.close()
    for k, v in r.contadores.items():
        print(f"  {k}: {v}")
    print(f"  dudas: {len(r.dudas)}")
    for que, excel, nuestro in r.comparacion:
        print(f"  {que}: Excel {'—' if excel is None else _eur(excel)} · CerenGEST {_eur(nuestro)}")
    print(f"Informe: {destino}")


if __name__ == "__main__":
    main()
