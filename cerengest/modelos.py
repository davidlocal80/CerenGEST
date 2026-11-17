"""Fase 8: modelos de la AEAT. Borrador → autorizar → fichero → presentado.

1. Borrador: CerenGEST calcula las casillas con la contabilidad y lo enseña como el impreso, con
   comprobaciones (errores que impiden autorizar y avisos que conviene mirar).
2. Autorizar: un socio lo revisa y lo autoriza. Se guarda una copia fija (casillas, registros y
   opciones) con su huella. El fichero solo sale de esa copia; si después cambian los datos, la
   huella ya no coincide y hay que volver a autorizar.
3. Fichero: con el diseño de registro de la AEAT de cada modelo, para importarlo en el formulario
   de la sede (303, 111) o presentarlo por TGVI online (349).
4. Presentado: se anota el justificante y la fecha; se apunta el pago (o la compensación) y, desde
   ese momento, las cuentas del modelo quedan bloqueadas en su periodo (contabilidad.modelo_presentado).

Diseños de registro usados (sede de la AEAT, «Diseños de registro»):
- 303: DR303e26v101.xlsx (ejercicio 2026 y siguientes, versión 1.01).
- 111: dr111e16v18.xls (versión 1.8).
- 349: Orden HAC/174/2020, anexo (ejercicio 2020 y siguientes).
"""

from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from dataclasses import asdict, dataclass, field
from datetime import date
from decimal import ROUND_HALF_UP

from . import operaciones as op
from .bd import ahora, nuevo_id, transaccion, usuario_actual
from .terceros import DatoInvalido

PERIODOS = ("1T", "2T", "3T", "4T")
VERSION_PROGRAMA = "CG08"          # identificador de la versión del programa (cabecera <AUX>)


# --- Formato de los ficheros ----------------------------------------------------------------------

def texto_aeat(v) -> str:
    """Mayúsculas, sin tildes ni signos: solo letras (Ñ y Ç incluidas), números y blancos."""
    t = str(v or "").upper().replace("Ñ", "\0").replace("Ç", "\1")
    t = unicodedata.normalize("NFKD", t).encode("ascii", "ignore").decode().replace("\0", "Ñ").replace("\1", "Ç")
    return re.sub(r"\s+", " ", re.sub(r"[^A-Z0-9ÑÇ ]", " ", t)).strip()


def an(v, n: int) -> str:
    return texto_aeat(v)[:n].ljust(n)


def num(cent: int, n: int) -> str:
    """Número sin signo, ceros a la izquierda (importes en céntimos: 15 enteros + 2 decimales)."""
    if cent < 0:
        raise DatoInvalido(f"Importe negativo en un campo sin signo ({cent / 100:.2f}).")
    s = str(int(cent))
    if len(s) > n:
        raise DatoInvalido(f"El importe {cent / 100:.2f} no cabe en el campo ({n} posiciones).")
    return s.zfill(n)


def sn(cent: int, n: int) -> str:
    """Número con signo: los negativos llevan una N en la primera posición."""
    return "N" + num(-cent, n - 1) if cent < 0 else num(cent, n)


def nif9(nif) -> str:
    """NIF ajustado a la derecha y con ceros a la izquierda (declaraciones informativas)."""
    return re.sub(r"[^0-9A-Z]", "", str(nif or "").upper())[-9:].rjust(9, "0")


def _comprobar_largo(texto: str, largo: int, que: str) -> str:
    if len(texto) != largo:
        raise RuntimeError(f"{que}: el registro mide {len(texto)} posiciones y deben ser {largo}.")
    return texto


def _cabecera(modelo: str, ejercicio: int, periodo: str, nif_desarrollo: str) -> str:
    c = (f"<T{modelo}0{ejercicio}{periodo}0000><AUX>" + " " * 70 + VERSION_PROGRAMA + " " * 4
         + an(nif_desarrollo, 9) + " " * 213 + "</AUX>")
    return _comprobar_largo(c, 328, f"Cabecera {modelo}")


def _cierre(modelo: str, ejercicio: int, periodo: str) -> str:
    return f"</T{modelo}0{ejercicio}{periodo}0000>"


# --- Borrador ---------------------------------------------------------------------------------------

@dataclass
class Borrador:
    modelo: str
    ejercicio: int
    periodo: str
    titulo: str
    desde: str
    hasta: str
    cuentas: str                                            # se bloquean al presentar
    identificacion: dict = field(default_factory=dict)
    casillas: dict = field(default_factory=dict)            # «01» → céntimos
    secciones: list = field(default_factory=list)          # para enseñarlo como el impreso
    registros: list = field(default_factory=list)          # declaraciones informativas
    comprobaciones: list = field(default_factory=list)     # {"texto", "nivel": error | aviso | ok}
    tipos_declaracion: list = field(default_factory=list)  # [(clave, texto)]
    operaciones: list = field(default_factory=list)        # ids de las operaciones que lo forman
    presentacion: str = ""                                  # cómo se presenta en la sede
    rectificativa: dict = field(default_factory=dict)      # la presentación a la que corrige, si la hay

    def huella(self) -> str:
        datos = {"casillas": self.casillas, "registros": self.registros, "identificacion": self.identificacion,
                 "rectificativa": self.rectificativa}
        return hashlib.sha256(json.dumps(datos, sort_keys=True, ensure_ascii=False).encode()).hexdigest()

    def errores(self) -> list[str]:
        return [c["texto"] for c in self.comprobaciones if c["nivel"] == "error"]

    def _c(self, nivel: str, texto: str) -> None:
        self.comprobaciones.append({"nivel": nivel, "texto": texto})


def _meta(con) -> dict:
    return dict(con.execute("SELECT clave, valor FROM metadatos").fetchall())


def _identificacion(con, b: Borrador) -> None:
    m = _meta(con)
    b.identificacion = {"nif": (m.get("nif") or "").upper(), "nombre": texto_aeat(m.get("nombre") or ""),
                        "telefono": re.sub(r"\D", "", m.get("telefono") or "")[-9:],
                        "contacto": texto_aeat(m.get("contacto_fiscal") or "")}
    if not b.identificacion["nif"]:
        b._c("error", "Falta el NIF de CEREN: ponlo en Configuración → Datos del estudio.")


def _avisos_trimestre(con, b: Borrador) -> None:
    """Lo que puede faltar por apuntar en el periodo."""
    n = con.execute("SELECT count(*) FROM movimientos_banco WHERE estado = 'pendiente' AND fecha BETWEEN ? AND ?",
                    (b.desde, b.hasta)).fetchone()[0]
    if n:
        b._c("aviso", f"Hay {n} movimiento(s) del banco del periodo sin apuntar.")
    docs = [d for d in con.execute("SELECT lectura, recibido FROM documentos_recibidos WHERE estado = 'pendiente'")
            if b.desde <= ((json.loads(d["lectura"]) if d["lectura"] else {}).get("fecha") or d["recibido"][:10]) <= b.hasta]
    if docs:
        b._c("aviso", f"Hay {len(docs)} factura(s) o ticket(s) del periodo en la bandeja de recibidos sin validar.")


def _dentro(cent_desde: str, cent_hasta: str, fecha: str) -> bool:
    return cent_desde <= fecha <= cent_hasta


# --- Modelo 303 -------------------------------------------------------------------------------------

def _borrador_303(con, ejercicio: int, periodo: str) -> Borrador:
    desde, hasta = op.trimestre_fechas(f"{ejercicio}-{periodo}")
    b = Borrador("303", ejercicio, periodo, "IVA. Autoliquidación", desde, hasta, "472|477",
                 presentacion="Sede de la AEAT → IVA → Modelo 303 → Presentar: en la ventana inicial, «Importar» "
                              "el fichero. Revisa la vista previa, «Validar» y «Firmar y enviar».")
    _identificacion(con, b)
    t = op.iva_por_tipos(con, desde, hasta)
    c = {k: 0 for k in ("150", "152", "165", "167", "153", "155", "01", "03", "04", "06", "07", "09", "10", "11", "12",
                        "13", "14", "15", "27", "28", "29", "30", "31", "32", "33", "34", "35", "36", "37", "38", "39",
                        "40", "41", "42", "43", "44", "45", "46", "59", "60", "120", "122", "64", "66", "77", "110",
                        "78", "87", "69", "70", "71")}
    for k, v in t["casillas"].items():
        if k in c:
            c[k] = v
    # Facturas emitidas sin IVA (clientes de fuera): no sujetas por reglas de localización
    c["120"] = con.execute(
        """SELECT COALESCE(SUM(l.base_cent), 0) FROM iva_lineas l JOIN operaciones o ON o.id = l.operacion_id
           WHERE o.estado = 'activa' AND l.lado = 'repercutido' AND l.regimen = 'interior' AND l.pct = '0'
             AND l.fecha BETWEEN ? AND ?""", (desde, hasta)).fetchone()[0]
    if c["120"]:
        b._c("aviso", f"Hay facturas emitidas sin IVA por {op._eur(c['120'])} €: se declaran como no sujetas por "
                      "reglas de localización (casilla 120). Revisa que sean de clientes de fuera de España.")
    if t["otros_tipos"]:
        b._c("error", "Hay IVA cobrado a un tipo distinto del 4, 10 o 21 %: CerenGEST aún no lo lleva al 303.")
    if t["descuadre"]:
        b._c("aviso", f"Las cuentas de IVA no coinciden con las facturas (cobrado {op._eur(t['cuentas_repercutido'])} €, "
                      f"deducible {op._eur(t['cuentas_soportado'])} €): hay asientos manuales sin desglose por tipo.")
    c["64"] = c["46"]
    c["66"] = c["64"]                                           # 100 % atribuible al Estado
    c["110"] = op.pendiente_compensar(con, f"{ejercicio}-{periodo}")
    c["78"] = min(c["110"], max(c["66"], 0))
    c["87"] = c["110"] - c["78"]
    c["69"] = c["66"] - c["78"]
    c["71"] = c["69"]
    b.casillas = c
    b.operaciones = [r[0] for r in con.execute(
        "SELECT DISTINCT o.id FROM iva_lineas l JOIN operaciones o ON o.id = l.operacion_id"
        " WHERE o.estado = 'activa' AND l.fecha BETWEEN ? AND ?", (desde, hasta))]
    # Tipo de declaración según el resultado
    if c["71"] > 0:
        b.tipos_declaracion = [("U", "Domiciliar el pago en una cuenta"), ("I", "Ingreso: pago con NRC o cargo al presentar")]
    elif c["71"] < 0:
        b.tipos_declaracion = [("C", "A compensar en los siguientes trimestres")]
        if periodo == "4T":
            b.tipos_declaracion.append(("D", "Devolución por transferencia"))
    else:
        b.tipos_declaracion = [("N", "Sin actividad o resultado cero")]
    # Avisos del periodo
    _avisos_trimestre(con, b)
    sin_dua = con.execute("""SELECT count(*) FROM operaciones o WHERE o.tipo = 'importacion' AND o.estado = 'activa'
                             AND o.fecha BETWEEN ? AND ? AND NOT EXISTS (SELECT 1 FROM operaciones x
                             WHERE x.tipo = 'despacho_aduana' AND x.estado = 'activa'
                             AND json_extract(x.datos, '$.importacion') = o.id)""", (desde, hasta)).fetchone()[0]
    if sin_dua:
        b._c("aviso", f"{sin_dua} importación(es) del trimestre sin DUA: su IVA aún no se deduce.")
    proformas = con.execute("""SELECT count(*) FROM operaciones o JOIN proformas p ON p.id = json_extract(o.datos, '$.proforma')
                               WHERE o.tipo = 'cobro_proforma' AND o.estado = 'activa' AND p.estado = 'emitida'
                               AND o.fecha <= ?""", (hasta,)).fetchone()[0]
    if proformas:
        b._c("aviso", f"{proformas} proforma(s) cobrada(s) sin factura: el IVA se devengó al cobrar; emite la factura.")
    if periodo == "4T":
        b._c("aviso", "Es el último trimestre: después toca el resumen anual (modelo 390).")
    b.secciones = [
        {"titulo": "IVA devengado (cobrado a clientes y el que nos aplicamos)", "filas": [
            ("01", "Base al 4 %", c["01"]), ("03", "Cuota al 4 %", c["03"]),
            ("04", "Base al 10 %", c["04"]), ("06", "Cuota al 10 %", c["06"]),
            ("07", "Base al 21 %", c["07"]), ("09", "Cuota al 21 %", c["09"]),
            ("10", "Adquisiciones intracomunitarias de bienes y servicios: base", c["10"]), ("11", "… cuota", c["11"]),
            ("12", "Otras operaciones con inversión del sujeto pasivo: base", c["12"]), ("13", "… cuota", c["13"]),
            ("27", "Total cuota devengada", c["27"])]},
        {"titulo": "IVA deducible", "filas": [
            ("28", "Operaciones interiores corrientes: base", c["28"]), ("29", "… cuota", c["29"]),
            ("30", "Operaciones interiores con bienes de inversión: base", c["30"]), ("31", "… cuota", c["31"]),
            ("32", "Importaciones de bienes corrientes: base", c["32"]), ("33", "… cuota", c["33"]),
            ("34", "Importaciones de bienes de inversión: base", c["34"]), ("35", "… cuota", c["35"]),
            ("36", "Adquisiciones intracomunitarias corrientes: base", c["36"]), ("37", "… cuota", c["37"]),
            ("38", "Adquisiciones intracomunitarias de bienes de inversión: base", c["38"]), ("39", "… cuota", c["39"]),
            ("45", "Total a deducir", c["45"]), ("46", "Resultado del régimen general", c["46"])]},
        {"titulo": "Información adicional", "filas": [
            ("59", "Entregas intracomunitarias de bienes y servicios", c["59"]),
            ("60", "Exportaciones y operaciones asimiladas", c["60"]),
            ("120", "Operaciones no sujetas por reglas de localización", c["120"]),
            ("122", "Operaciones sujetas con inversión del sujeto pasivo", c["122"])]},
        {"titulo": "Resultado", "filas": [
            ("64", "Suma de resultados", c["64"]), ("65", "% atribuible a la Administración del Estado", "100 %"),
            ("66", "Atribuible a la Administración del Estado", c["66"]),
            ("110", "Cuotas a compensar pendientes de periodos anteriores", c["110"]),
            ("78", "Cuotas a compensar de periodos anteriores aplicadas en este periodo", c["78"]),
            ("87", "Cuotas a compensar pendientes para periodos posteriores", c["87"]),
            ("69", "Resultado de la autoliquidación", c["69"]),
            ("71", "Resultado", c["71"])]},
    ]
    return b


def _fichero_303(d: dict) -> str:
    c, ej, per = d["casillas"], d["ejercicio"], d["periodo"]
    ultimo = per == "4T"
    tipo = d["opciones"]["tipo"]
    ident = d["identificacion"]
    sin_actividad = not any(v for k, v in c.items() if k not in ("65",))
    p1 = ("<T30301000>" + " " + tipo + an(ident["nif"], 9) + an(ident["nombre"], 80) + str(ej) + per
          + "2" + "2" + "3" + "2" + "2" + "2"                   # foral, REDEME, solo RG, conjunta, caja, destinatario caja
          + ("2" if ultimo else " ") * 2                         # prorrata especial: opción y revocación
          + "2" + " " * 8 + " " + "2"                            # concurso, fecha, tipo; SII voluntario
          + ("2" if ultimo else "0") + "0" + "0")                # exonerado del 390, volumen anual, gasolinas
    importes = [("150", 0), ("151", "00000"), ("152", 0), ("165", 0), ("166", "00000"), ("167", 0),
                ("01", 0), ("02", "00400"), ("03", 0), ("153", 0), ("154", "00000"), ("155", 0),
                ("04", 0), ("05", "01000"), ("06", 0), ("07", 0), ("08", "02100"), ("09", 0),
                ("10", 0), ("11", 0), ("12", 0), ("13", 0), ("14", "N"), ("15", "N"),
                ("156", 0), ("157", "00175"), ("158", 0), ("168", 0), ("169", "00050"), ("170", 0),
                ("16", 0), ("17", "00000"), ("18", 0), ("19", 0), ("20", "00140"), ("21", 0),
                ("22", 0), ("23", "00520"), ("24", 0), ("25", "N"), ("26", "N"), ("27", "N")]
    importes += [(k, 0) for k in ("28", "29", "30", "31", "32", "33", "34", "35", "36", "37", "38", "39")]
    importes += [(k, "N") for k in ("40", "41", "42", "43", "44", "45", "46")]
    for k, forma in importes:
        if isinstance(forma, str) and forma != "N":
            p1 += forma                                          # tipo % constante
        else:
            p1 += (sn if forma == "N" else num)(c.get(k, 0), 17)
    p1 += " " * 521 + " " * 13 + "</T30301000>"
    _comprobar_largo(p1, 1581, "303 página 1")
    p3 = "<T30303000>"
    for k in ("59", "60", "120", "122", "123", "124", "62", "63", "74", "75", "76", "64"):
        p3 += sn(c.get(k, 0), 17)
    p3 += "10000" + sn(c["66"], 17) + num(c.get("77", 0), 17) + num(c["110"], 17) + num(c["78"], 17) + num(c["87"], 17)
    rect = d.get("rectificativa") or {}
    p3 += sn(0, 17) + sn(0, 17) + sn(c["69"], 17) + num(c.get("70", 0), 17) + num(0, 17) + num(0, 17) + sn(c["71"], 17)
    p3 += (("X" if sin_actividad else " ") + ("X" if rect else " ") + an(rect.get("justificante", ""), 13) + " "
           + num(0, 17) + ("X" if rect else " ") + " " + " " * 546 + "</T30303000>")
    _comprobar_largo(p3, 1017, "303 página 3")
    paginas = p1 + p3
    if tipo in ("U", "D"):
        iban = re.sub(r"\s", "", d["opciones"].get("iban") or "").upper()
        did = ("<T303DID00>" + " " * 11 + iban.ljust(34)[:34] + " " * 70 + " " * 35 + " " * 30 + "  "
               + ("1" if tipo == "D" and iban.startswith("ES") else "0") + " " * 617 + "</T303DID00>")
        paginas += _comprobar_largo(did, 823, "303 página DID")
    return _cabecera("303", ej, per, ident["nif"]) + paginas + _cierre("303", ej, per)


# --- Modelo 111 -------------------------------------------------------------------------------------

def _borrador_111(con, ejercicio: int, periodo: str) -> Borrador:
    desde, hasta = op.trimestre_fechas(f"{ejercicio}-{periodo}")
    b = Borrador("111", ejercicio, periodo, "Retenciones e ingresos a cuenta. Autoliquidación", desde, hasta, "4751",
                 presentacion="Sede de la AEAT → Modelo 111 → Presentar: importa el fichero en el formulario, "
                              "revisa, «Validar» y «Firmar y enviar».")
    _identificacion(con, b)
    filas = con.execute(
        """SELECT o.id, o.tercero_id, SUM(ap.haber_cent - ap.debe_cent) AS ret FROM operaciones o
           JOIN apuntes ap ON ap.asiento_id = o.asiento_id
           WHERE o.estado = 'activa' AND ap.cuenta = '4751' AND o.tipo <> 'impuesto_111' AND o.fecha BETWEEN ? AND ?
           GROUP BY o.id HAVING ret <> 0""", (desde, hasta)).fetchall()
    retenciones = sum(f["ret"] for f in filas)
    bases = 0
    for f in filas:
        base = con.execute("SELECT COALESCE(SUM(base_cent), 0) FROM iva_lineas WHERE operacion_id = ? AND lado = 'soportado'",
                           (f["id"],)).fetchone()[0]
        if not base:
            datos = json.loads(con.execute("SELECT datos FROM operaciones WHERE id = ?", (f["id"],)).fetchone()[0])
            pct = op._pct(datos.get("ret_pct") or "15", "La retención")
            base = op._r(op.D(f["ret"]) / pct) if pct else 0
            b._c("aviso", "Una operación con retención no tiene base apuntada: se ha deducido de la retención.")
        bases += base
    perceptores = len({f["tercero_id"] or f["id"] for f in filas})
    if any(not f["tercero_id"] for f in filas):
        b._c("aviso", "Hay retenciones apuntadas sin proveedor: cuentan como un perceptor cada una (y el 190 lo necesita).")
    cuenta = -op._movimiento(con, ["4751"], desde, hasta, sin_liquidaciones=True)
    if cuenta != retenciones:
        b._c("aviso", f"La cuenta de retenciones (4751) suma {op._eur(cuenta)} € y las operaciones {op._eur(retenciones)} €: "
                      "hay asientos manuales que no se reflejan aquí.")
    c = {k: 0 for k in ("01", "02", "03", "04", "05", "06", "10", "11", "12", "13", "14", "15", "16", "17", "18",
                        "19", "20", "21", "22", "23", "24", "25", "26", "27", "29")}
    c.update({"07": perceptores, "08": bases, "09": retenciones})
    c["28"] = sum(c[k] for k in ("03", "06", "09", "12", "15", "18", "21", "24", "27"))
    c["30"] = c["28"] - c["29"]
    b.casillas = c
    b.operaciones = [f["id"] for f in filas]
    b.tipos_declaracion = ([("U", "Domiciliar el pago en una cuenta"), ("I", "Ingreso: pago con NRC o cargo al presentar")]
                           if c["30"] > 0 else [("N", "Negativa: sin retenciones en el trimestre")])
    _avisos_trimestre(con, b)
    b.secciones = [
        {"titulo": "Rendimientos del trabajo", "filas": [
            ("01", "Nº de perceptores", ("n", c["01"])), ("02", "Importe de las percepciones", c["02"]),
            ("03", "Importe de las retenciones", c["03"])]},
        {"titulo": "Rendimientos de actividades económicas (profesionales que nos facturan con retención)", "filas": [
            ("07", "Nº de perceptores", ("n", c["07"])), ("08", "Importe de las percepciones", c["08"]),
            ("09", "Importe de las retenciones", c["09"])]},
        {"titulo": "Total liquidación", "filas": [
            ("28", "Suma de retenciones e ingresos a cuenta", c["28"]),
            ("29", "Resultado de anteriores declaraciones (complementaria)", c["29"]),
            ("30", "Resultado a ingresar", c["30"])]},
    ]
    return b


def _fichero_111(d: dict) -> str:
    c, ej, per, ident = d["casillas"], d["ejercicio"], d["periodo"], d["identificacion"]
    p = "<T11101000>" + " " + d["opciones"]["tipo"] + an(ident["nif"], 9) + an(ident["nombre"], 60) + " " * 20
    p += str(ej) + per
    for grupo in (("01", "02", "03"), ("04", "05", "06"), ("07", "08", "09"), ("10", "11", "12"), ("13", "14", "15"),
                  ("16", "17", "18"), ("19", "20", "21"), ("22", "23", "24")):
        p += num(c[grupo[0]], 8) + num(c[grupo[1]], 17) + num(c[grupo[2]], 17)
    p += num(c["25"], 8) + num(c["26"], 17) + num(c["27"], 17)
    p += num(c["28"], 17) + sn(c["29"], 17) + num(c["30"], 17)
    iban = re.sub(r"\s", "", d["opciones"].get("iban") or "").upper() if d["opciones"]["tipo"] == "U" else ""
    rect = d.get("rectificativa") or {}
    p += (("X" if rect else " ") + an(rect.get("justificante", ""), 13) + " " + iban.ljust(34)[:34] + " " * 389
          + " " * 13 + "</T11101000>")
    _comprobar_largo(p, 1000, "111 página 1")
    return _cabecera("111", ej, per, ident["nif"]) + p + _cierre("111", ej, per)


# --- Modelo 349 -------------------------------------------------------------------------------------

def _borrador_349(con, ejercicio: int, periodo: str) -> Borrador:
    from . import internacional as intl
    from . import nif as nifmod

    desde, hasta = op.trimestre_fechas(f"{ejercicio}-{periodo}")
    b = Borrador("349", ejercicio, periodo, "Declaración recapitulativa de operaciones intracomunitarias", desde, hasta,
                 "", presentacion="Sede de la AEAT → Modelo 349 → Presentación mediante fichero (TGVI online): "
                                  "«Leer fichero», «Validar», revisa el resumen y «Firmar y enviar».")
    _identificacion(con, b)
    r = intl.resumen_349(con, f"{ejercicio}-{periodo}")
    for l in r["lineas"]:
        if not nifmod.prefijo_ue(l["nif_completo"]):
            b._c("error", f"«{l['nombre']}» no tiene un NIF-IVA de la UE válido.")
            continue
        v = intl.ultima_vies(con, l["nif_completo"])
        if v is None:
            b._c("aviso", f"El NIF-IVA {l['nif_completo']} ({l['nombre']}) no se ha comprobado en VIES.")
        elif not v["valido"]:
            b._c("error", f"VIES dijo que {l['nif_completo']} ({l['nombre']}) no es válido.")
        b.registros.append({"pais": l["pais"], "nif": l["nif"], "nombre": texto_aeat(l["nombre"]), "clave": l["clave"],
                            "base": l["base"]})
    if not b.registros:
        b._c("error", "No hay operaciones intracomunitarias en el periodo: no hay que presentar el 349.")
    if not r["cuadra"]:
        b._c("error", f"No cuadra con la casilla 10 del 303 ({op._eur(r['casilla10'])} €).")
    if not b.identificacion["telefono"] or not b.identificacion["contacto"]:
        b._c("error", "Falta el teléfono o la persona de contacto: ponlos en Configuración → Datos del estudio.")
    b.casillas = {"operadores": len(b.registros), "importe": sum(x["base"] for x in b.registros)}
    b.tipos_declaracion = [("T", "Presentación por fichero")]
    b.operaciones = [x[0] for x in con.execute(
        """SELECT DISTINCT o.id FROM iva_lineas l JOIN operaciones o ON o.id = l.operacion_id WHERE o.estado = 'activa'
           AND l.regimen IN ('ue_bienes', 'ue_servicios') AND l.fecha BETWEEN ? AND ?""", (desde, hasta))]
    b.secciones = [{"titulo": "Resumen", "filas": [
        ("", "Número total de operadores intracomunitarios", ("n", b.casillas["operadores"])),
        ("", "Importe de las operaciones intracomunitarias", b.casillas["importe"])]}]
    return b


def _fichero_349(d: dict) -> str:
    ident, ej, per = d["identificacion"], d["ejercicio"], d["periodo"]
    regs = d["registros"]
    t1 = ("1349" + str(ej) + nif9(ident["nif"]) + an(ident["nombre"], 40) + " " + num(int(ident["telefono"] or 0), 9)
          + an(ident["contacto"], 40) + d["opciones"]["numero"] + _sustitutiva(d) + per
          + num(len(regs), 9) + num(sum(r["base"] for r in regs), 15) + num(0, 9) + num(0, 15) + " " + " " * 204
          + " " * 9 + " " * 101)
    lineas = [_comprobar_largo(t1, 500, "349 registro 1")]
    for r in regs:
        t2 = ("2349" + str(ej) + nif9(ident["nif"]) + " " * 58 + an(r["pais"], 2) + an(r["nif"], 15) + an(r["nombre"], 40)
              + r["clave"] + num(r["base"], 13) + " " * 32 + " " * 17 + " " * 40 + " " * 265)
        lineas.append(_comprobar_largo(t2, 500, "349 registro 2"))
    return "\r\n".join(lineas) + "\r\n"


# --- Escritor genérico con el diseño extraído de la AEAT --------------------------------------------

def diseno(modelo: str) -> dict:
    """Diseño de registro extraído del archivo oficial de la AEAT (cerengest/disenos/aeat_<modelo>.json)."""
    from pathlib import Path

    ruta = Path(__file__).parent / "disenos" / f"aeat_{modelo}.json"
    return json.loads(ruta.read_text(encoding="utf-8"))


def pagina(p: dict, valores: dict, especiales: dict | None = None) -> str:
    """Una página del diseño: constantes, casillas (céntimos) y campos especiales por número de campo.

    Lo que no tiene valor va a ceros (numéricos) o a blancos (texto), como piden los diseños.
    """
    especiales = especiales or {}
    salida = ""
    for c in p["campos"]:
        lon, tipo = c["lon"], c["tipo"]
        if c["n"] in especiales:
            v = especiales[c["n"]]
            trozo = (an(v, lon) if tipo in ("An", "A") else (sn if tipo == "N" else num)(int(v), lon))
        elif c["constante"] is not None and len(c["constante"]) == lon:
            trozo = c["constante"]
        elif c["casilla"] is not None and c["casilla"] in valores:
            v = valores[c["casilla"]]
            trozo = an(v, lon) if tipo in ("An", "A") else (sn if tipo == "N" else num)(int(v), lon)
        else:
            trozo = "0" * lon if tipo in ("N", "Num") else " " * lon
        if len(trozo) != lon:
            raise RuntimeError(f"Campo {c['n']} de {p['hoja']}: {len(trozo)} posiciones en lugar de {lon}.")
        salida += trozo
    return salida


# --- Modelo 390 -------------------------------------------------------------------------------------

_POR_TIPO_DEV = {"interior": {"4": ("01", "02"), "10": ("03", "04"), "21": ("05", "06")},
                 "ue_bienes": {"4": ("21", "22"), "10": ("23", "24"), "21": ("25", "26")},
                 "ue_servicios": {"4": ("545", "546"), "10": ("547", "548"), "21": ("551", "552")},
                 "isp_extranjero": {"4": ("27", "28"), "10": ("27", "28"), "21": ("27", "28")}}
_POR_TIPO_DED = {("interior", 0): ({"4": ("190", "191"), "10": ("603", "604"), "21": ("605", "606")}, ("48", "49")),
                 ("interior", 1): ({"4": ("196", "197"), "10": ("611", "612"), "21": ("613", "614")}, ("50", "51")),
                 ("importacion", 0): ({"4": ("202", "203"), "10": ("619", "620"), "21": ("621", "622")}, ("52", "53")),
                 ("importacion", 1): ({"4": ("208", "209"), "10": ("623", "624"), "21": ("625", "626")}, ("54", "55")),
                 ("ue_bienes", 0): ({"4": ("214", "215"), "10": ("627", "628"), "21": ("629", "630")}, ("56", "57")),
                 ("ue_bienes", 1): ({"4": ("220", "221"), "10": ("631", "632"), "21": ("633", "634")}, ("58", "59")),
                 ("ue_servicios", 0): ({"4": ("587", "588"), "10": ("635", "636"), "21": ("637", "638")}, ("597", "598")),
                 ("ue_servicios", 1): ({"4": ("587", "588"), "10": ("635", "636"), "21": ("637", "638")}, ("597", "598"))}


UMBRAL_347 = 300506                 # 3.005,06 € al año con una misma persona o entidad
UMBRAL_METALICO_347 = 600000        # cobros en efectivo de más de 6.000 €


def operaciones_347(con, ejercicio: int) -> list[dict]:
    """Clientes (clave B) y proveedores (clave A) que pasan de 3.005,06 € en el año, IVA incluido.

    Solo operaciones interiores con factura: fuera quedan las compras y ventas con otros países (349,
    importaciones), los gastos sin factura y todo lo que lleva retención, que ya se declara en un 190:
    las compras a profesionales (en el nuestro) y las ventas en que el cliente nos retiene (en el suyo).
    """
    filas = con.execute(
        """SELECT o.id, o.tipo, o.fecha, o.tercero_id, o.datos,
                  SUM(l.base_cent + l.cuota_cent) AS importe
           FROM operaciones o JOIN iva_lineas l ON l.operacion_id = o.id
           WHERE o.estado = 'activa' AND o.tipo IN ('factura_emitida', 'gasto_factura') AND substr(o.fecha, 1, 4) = ?
             AND l.regimen = 'interior' AND l.lado = CASE o.tipo WHEN 'factura_emitida' THEN 'repercutido' ELSE 'soportado' END
           GROUP BY o.id""", (str(ejercicio),)).fetchall()
    por_tercero: dict[tuple, dict] = {}
    for f in filas:
        datos = json.loads(f["datos"])
        if (datos.get("ret_pct") or "0").strip("0,. ") != "":
            continue                                    # con retención: ya está declarado en un 190 (RGAT 33.2.i)
        if datos.get("justificante") == "ticket":
            continue                                    # ticket sin nuestro NIF: no identifica al destinatario (33.2.a)
        clave = "B" if f["tipo"] == "factura_emitida" else "A"
        r = por_tercero.setdefault((f["tercero_id"], clave), {"total": 0, "trimestres": [0, 0, 0, 0]})
        r["total"] += f["importe"]
        r["trimestres"][(int(f["fecha"][5:7]) - 1) // 3] += f["importe"]
    # Cobros en efectivo (caja, 570) de cada cliente
    metalico = dict(con.execute(
        """SELECT o.tercero_id, SUM(ap.debe_cent - ap.haber_cent) FROM operaciones o
           JOIN apuntes ap ON ap.asiento_id = o.asiento_id
           WHERE o.estado = 'activa' AND o.tipo IN ('cobro', 'cobro_proforma') AND ap.cuenta LIKE '570%'
             AND substr(o.fecha, 1, 4) = ? GROUP BY o.tercero_id""", (str(ejercicio),)).fetchall())
    resultado = []
    for (id_t, clave), r in por_tercero.items():
        if r["total"] <= UMBRAL_347:
            continue
        t = con.execute("SELECT * FROM terceros WHERE id = ?", (id_t,)).fetchone() if id_t else None
        efectivo = metalico.get(id_t, 0) if clave == "B" else 0
        resultado.append({"tercero_id": id_t, "nif": (t["nif"] if t else "") or "", "nombre": t["nombre"] if t else "",
                          "cp": t["cp"] if t else None, "pais": (t["pais"] if t else "ES") or "ES", "clave": clave,
                          "total": r["total"], "trimestres": r["trimestres"],
                          "metalico": efectivo if efectivo > UMBRAL_METALICO_347 else 0})
    return sorted(resultado, key=lambda x: (x["clave"], x["nombre"]))


def obligado_347(con, ejercicio: int) -> bool:
    """Si hay que presentar el 347: algún cliente o proveedor pasa de 3.005,06 € en el año."""
    return bool(operaciones_347(con, ejercicio))


def _borrador_347(con, ejercicio: int, periodo: str) -> Borrador:
    desde, hasta = f"{ejercicio}-01-01", f"{ejercicio}-12-31"
    b = Borrador("347", ejercicio, "0A", "Declaración anual de operaciones con terceras personas", desde, hasta, "",
                 presentacion="Sede de la AEAT → Modelo 347 → Presentación mediante fichero (TGVI online): "
                              "«Leer fichero», «Validar», revisa el resumen y «Firmar y enviar».")
    _identificacion(con, b)
    for x in operaciones_347(con, ejercicio):
        if not x["nif"]:
            b._c("error", f"«{x['nombre'] or 'Sin nombre'}» pasa de 3.005,06 € y no tiene NIF.")
        provincia = _provincia(x["cp"])
        if not provincia:
            b._c("error", f"«{x['nombre']}» no tiene código postal: el 347 pide su provincia.")
        b.registros.append({"nif": x["nif"], "nombre": texto_aeat(x["nombre"]), "provincia": provincia or "00",
                            "clave": x["clave"], "total": x["total"], "trimestres": x["trimestres"],
                            "metalico": x["metalico"]})
    if not b.registros:
        b._c("error", "Nadie pasa de 3.005,06 € en el año: no hay que presentar el 347.")
    if not b.identificacion["telefono"] or not b.identificacion["contacto"]:
        b._c("error", "Falta el teléfono o la persona de contacto: ponlos en Configuración → Datos del estudio.")
    b.casillas = {"declarados": len(b.registros), "importe": sum(r["total"] for r in b.registros)}
    b.tipos_declaracion = [("T", "Presentación por fichero")]
    b.secciones = [{"titulo": "Resumen", "filas": [
        ("", "Número total de personas y entidades", ("n", b.casillas["declarados"])),
        ("", "Importe total anual de las operaciones", b.casillas["importe"])]}]
    return b


def _fichero_347(d: dict) -> str:
    ident, ej, regs, c = d["identificacion"], d["ejercicio"], d["registros"], d["casillas"]
    t1 = ("1347" + str(ej) + nif9(ident["nif"]) + an(ident["nombre"], 40) + "T" + num(int(ident["telefono"] or 0), 9)
          + an(ident["contacto"], 40) + d["opciones"]["numero"] + _sustitutiva(d) + num(c["declarados"], 9)
          + _signo(c["importe"], 15) + num(0, 9) + _signo(0, 15) + " " * 205 + " " * 9 + " " * 88 + " " * 13)
    lineas = [_comprobar_largo(t1, 500, "347 registro 1")]
    for r in regs:
        trimestres = "".join(_signo(v, 15) + _signo(0, 15) for v in r["trimestres"])
        t2 = ("2347" + str(ej) + nif9(ident["nif"]) + nif9(r["nif"]) + " " * 9 + an(r["nombre"], 40) + "D"
              + r["provincia"] + "  " + " " + r["clave"] + _signo(r["total"], 15) + " " + " "
              + num(r["metalico"], 15) + _signo(0, 15) + (str(ej) if r["metalico"] else "0000") + trimestres
              + " " * 17 + " " + " " + " " + _signo(0, 15) + "000000" + " " * 195)
        lineas.append(_comprobar_largo(t2, 500, "347 registro de declarado"))
    return "\r\n".join(lineas) + "\r\n"


def _borrador_390(con, ejercicio: int, periodo: str) -> Borrador:
    desde, hasta = f"{ejercicio}-01-01", f"{ejercicio}-12-31"
    b = Borrador("390", ejercicio, "0A", "IVA. Declaración-resumen anual", desde, hasta, "472|477",
                 presentacion="Sede de la AEAT → Modelo 390 → «Presentación (con fichero)»: «Leer declaración», "
                              "revisa con «Ver fichero» y después «Firmar y enviar».")
    _identificacion(con, b)
    m = _meta(con)
    c: dict[str, int] = {}

    def suma(k, v):
        c[k] = c.get(k, 0) + v

    filas = con.execute(
        """SELECT l.lado, l.pct, l.deducible, l.inversion, l.regimen, SUM(l.base_cent) AS base, SUM(l.cuota_cent) AS cuota
           FROM iva_lineas l JOIN operaciones o ON o.id = l.operacion_id
           WHERE o.estado = 'activa' AND l.fecha BETWEEN ? AND ?
           GROUP BY l.lado, l.pct, l.deducible, l.inversion, l.regimen""", (desde, hasta)).fetchall()
    otros = no_sujetas = no_deducible = 0
    for f in filas:
        reg, pct = f["regimen"] or "interior", f["pct"]
        if f["lado"] == "repercutido":
            if reg == "interior" and pct == "0":
                no_sujetas += f["base"]
                continue
            par = _POR_TIPO_DEV.get(reg, {}).get(pct)
            if not par:
                otros += 1
                continue
            suma(par[0], f["base"])
            suma(par[1], f["cuota"])
        elif not f["deducible"]:
            no_deducible += f["base"]
        else:
            grupo = "interior" if reg == "isp_extranjero" else reg
            tipos, total = _POR_TIPO_DED[(grupo, int(bool(f["inversion"])))]
            par = tipos.get(pct)
            if not par:
                otros += 1
                continue
            suma(par[0], f["base"])
            suma(par[1], f["cuota"])
            suma(total[0], f["base"])
            suma(total[1], f["cuota"])
    if otros:
        b._c("error", "Hay IVA a un tipo distinto del 4, 10 o 21 %: CerenGEST aún no lo lleva al 390.")
    dev = [("01", "02"), ("03", "04"), ("05", "06"), ("21", "22"), ("23", "24"), ("25", "26"), ("545", "546"),
           ("547", "548"), ("551", "552"), ("27", "28")]
    c["33"] = sum(c.get(x, 0) for x, _ in dev)
    c["34"] = sum(c.get(y, 0) for _, y in dev)
    c["47"] = c["34"]
    c["64"] = sum(c.get(k, 0) for k in ("49", "51", "53", "55", "57", "59", "598", "61", "661", "62", "652", "63", "522"))
    c["65"] = c["47"] - c["64"]
    c["84"] = c["65"]
    # Compensaciones y resultados de los cuatro 303 del año (por orden: primero lo más antiguo)
    pendientes_antes = op.pendiente_compensar(con, f"{ejercicio}-1T")
    generado, aplicado_anterior, positivos, ultimo = [], 0, 0, None
    for per in PERIODOS:
        t = _borrador_303(con, ejercicio, per).casillas
        aplicar = t["78"]
        del_anterior = min(aplicar, pendientes_antes)
        pendientes_antes -= del_anterior
        aplicado_anterior += del_anterior
        aplicar -= del_anterior
        while aplicar and generado:
            usado = min(aplicar, generado[0])
            generado[0] -= usado
            aplicar -= usado
            if not generado[0]:
                generado.pop(0)
        if t["71"] > 0:
            positivos += t["71"]
        elif t["71"] < 0 and per != "4T":
            generado.append(-t["71"])
        if per == "4T":
            ultimo = t["71"]
        v = vigente(con, "303", ejercicio, per)
        if v is None or v["estado"] != "presentado":
            b._c("aviso", f"El 303 del {per} aún no está presentado: el 390 debe coincidir con los cuatro trimestres.")
    c["85"] = aplicado_anterior
    c["86"] = c["84"] - c["85"]
    c["92"], c["93"], c["94"] = c["84"], c["85"], c["86"]
    c["95"] = positivos
    tipo_4t = None
    v4 = vigente(con, "303", ejercicio, "4T")
    if v4 is not None:
        tipo_4t = json.loads(v4["datos"])["opciones"]["tipo"]
    if ultimo is not None and ultimo < 0:
        c["98" if tipo_4t == "D" else "97"] = -ultimo
    c["662"] = sum(generado)
    # Volumen de operaciones
    c["99"] = c.get("01", 0) + c.get("03", 0) + c.get("05", 0)
    c["110"] = no_sujetas
    c["108"] = c["99"] + c["110"]
    c["232"] = no_deducible
    b.casillas = c
    b.identificacion.update({"actividad": texto_aeat(m.get("actividad_390") or "SERVICIOS DE ARQUITECTURA"),
                             "clave_actividad": (m.get("clave_actividad_390") or "A03").upper(),
                             "iae": (m.get("iae") or "").strip(),
                             "representante_nif": (m.get("representante_nif") or "").upper(),
                             "representante": texto_aeat(m.get("representante_nombre") or ""),
                             "obligado_347": obligado_347(con, ejercicio)})
    if not b.identificacion["iae"]:
        b._c("error", "Falta el epígrafe del IAE: ponlo en Configuración → Datos del estudio.")
    if not b.identificacion["representante_nif"]:
        b._c("aviso", "No hay representante de la comunidad de bienes en Datos del estudio.")
    b._c("aviso", f"Clave de actividad {b.identificacion['clave_actividad']} (profesional): compruébala en las "
                  "instrucciones del 390 antes de autorizar.")
    b.tipos_declaracion = [("T", "Presentación con fichero")]
    b.operaciones = [r[0] for r in con.execute(
        "SELECT DISTINCT o.id FROM iva_lineas l JOIN operaciones o ON o.id = l.operacion_id"
        " WHERE o.estado = 'activa' AND l.fecha BETWEEN ? AND ?", (desde, hasta))]
    g = c.get
    b.secciones = [
        {"titulo": "Datos estadísticos", "filas": [
            ("A", "Actividad principal", b.identificacion["actividad"]),
            ("B", "Clave de actividad", b.identificacion["clave_actividad"]),
            ("C", "Epígrafe del IAE", b.identificacion["iae"] or "—"),
            ("D", "Obligado a la declaración de operaciones con terceros (347)",
             "Sí" if b.identificacion["obligado_347"] else "No")]},
        {"titulo": "IVA devengado", "filas": [
            ("01", "Régimen ordinario 4 %: base", g("01", 0)), ("02", "… cuota", g("02", 0)),
            ("03", "Régimen ordinario 10 %: base", g("03", 0)), ("04", "… cuota", g("04", 0)),
            ("05", "Régimen ordinario 21 %: base", g("05", 0)), ("06", "… cuota", g("06", 0)),
            ("25", "Adquisiciones intracomunitarias de bienes 21 %: base", g("25", 0)), ("26", "… cuota", g("26", 0)),
            ("551", "Adquisiciones intracomunitarias de servicios 21 %: base", g("551", 0)), ("552", "… cuota", g("552", 0)),
            ("27", "IVA devengado por inversión del sujeto pasivo: base", g("27", 0)), ("28", "… cuota", g("28", 0)),
            ("33", "Total bases", c["33"]), ("34", "Total cuotas", c["34"]),
            ("47", "Total cuotas de IVA y recargo de equivalencia", c["47"])]},
        {"titulo": "IVA deducible", "filas": [
            ("48", "Operaciones interiores corrientes: base", g("48", 0)), ("49", "… cuota", g("49", 0)),
            ("50", "Operaciones interiores con bienes de inversión: base", g("50", 0)), ("51", "… cuota", g("51", 0)),
            ("52", "Importaciones de bienes corrientes: base", g("52", 0)), ("53", "… cuota", g("53", 0)),
            ("54", "Importaciones de bienes de inversión: base", g("54", 0)), ("55", "… cuota", g("55", 0)),
            ("56", "Adquisiciones intracomunitarias de bienes corrientes: base", g("56", 0)), ("57", "… cuota", g("57", 0)),
            ("58", "Adquisiciones intracomunitarias de bienes de inversión: base", g("58", 0)), ("59", "… cuota", g("59", 0)),
            ("597", "Adquisiciones intracomunitarias de servicios: base", g("597", 0)), ("598", "… cuota", g("598", 0)),
            ("64", "Suma de deducciones", c["64"]), ("65", "Resultado del régimen general", c["65"])]},
        {"titulo": "Resultado de las liquidaciones", "filas": [
            ("84", "Suma de resultados", c["84"]), ("85", "Compensación de cuotas del ejercicio anterior", c["85"]),
            ("86", "Resultado de la liquidación", c["86"]),
            ("95", "Total resultados a ingresar en las autoliquidaciones del ejercicio", c["95"]),
            ("97", "Resultado del último periodo: a compensar", g("97", 0)),
            ("98", "Resultado del último periodo: a devolver", g("98", 0)),
            ("662", "Cuotas pendientes de compensación generadas en el ejercicio", c["662"])]},
        {"titulo": "Volumen de operaciones", "filas": [
            ("99", "Operaciones en régimen general", c["99"]),
            ("110", "Operaciones no sujetas por reglas de localización", c["110"]),
            ("108", "Total volumen de operaciones", c["108"]),
            ("232", "Bases del IVA soportado no deducible", c["232"])]},
    ]
    return b


def _fichero_390(d: dict) -> str:
    dis = diseno("390")
    paginas = {p["hoja"]: p for p in dis["paginas"]}
    c, ej, ident = dict(d["casillas"]), d["ejercicio"], d["identificacion"]
    c["87"] = 10000                                             # 100 % territorio común
    rect = d.get("rectificativa") or {}
    p1 = pagina(paginas["Pág. 1"], {}, {
        7: ident["nif"], 8: ident["nombre"], 10: ej, 12: "0", 13: "0", 15: "0", 16: "0", 17: "0", 19: "2", 20: "2",
        21: "2", 22: "2", 23: 1 if rect else 0, 24: 0, 25: rect.get("justificante", ""), 26: ident["actividad"], 27: ident["clave_actividad"], 28: ident["iae"],
        44: "1" if ident["obligado_347"] else "0", 47: ident["representante_nif"], 48: ident["representante"]})
    cuerpo = p1
    for hoja in ("Pág. 2", "Pág. 2 bis", "Pág. 3", "Pág. 4", "Pág. 6", "Pág. 7"):
        cuerpo += pagina(paginas[hoja], c)
    return _cabecera("390", ej, "0A", ident["nif"]) + cuerpo + _cierre("390", ej, "0A")


# --- Modelo 190 -------------------------------------------------------------------------------------

def _provincia(cp) -> str | None:
    cp = re.sub(r"\D", "", str(cp or ""))
    return cp[:2] if len(cp) == 5 and 1 <= int(cp[:2]) <= 52 else None


def _sustitutiva(d: dict) -> str:
    """Posiciones 121-135 de las informativas: «S» (sustitutiva) y el número de la declaración a la que sustituye."""
    rect = d.get("rectificativa") or {}
    if not rect:
        return "  " + "0" * 13
    return " S" + num(int(rect["numero"] or 0), 13)


def _numero_declaracion(con, modelo: str, ejercicio: int) -> str:
    n = con.execute("SELECT count(*) FROM presentaciones WHERE modelo = ?", (modelo,)).fetchone()[0]
    return f"{modelo}{ejercicio}{n + 1:06d}"


def _borrador_190(con, ejercicio: int, periodo: str) -> Borrador:
    desde, hasta = f"{ejercicio}-01-01", f"{ejercicio}-12-31"
    b = Borrador("190", ejercicio, "0A", "Retenciones e ingresos a cuenta. Resumen anual", desde, hasta, "4751",
                 presentacion="Sede de la AEAT → Modelo 190 → Presentación mediante fichero (TGVI online): "
                              "«Leer fichero», «Validar», revisa el resumen y «Firmar y enviar».")
    _identificacion(con, b)
    filas = con.execute(
        """SELECT o.id, o.tercero_id, o.datos, SUM(ap.haber_cent - ap.debe_cent) AS ret FROM operaciones o
           JOIN apuntes ap ON ap.asiento_id = o.asiento_id
           WHERE o.estado = 'activa' AND ap.cuenta = '4751' AND o.tipo <> 'impuesto_111' AND o.fecha BETWEEN ? AND ?
           GROUP BY o.id HAVING ret <> 0""", (desde, hasta)).fetchall()
    perceptores: dict[tuple, dict] = {}
    for f in filas:
        base = con.execute("SELECT COALESCE(SUM(base_cent), 0) FROM iva_lineas WHERE operacion_id = ? AND lado = 'soportado'",
                           (f["id"],)).fetchone()[0]
        pct = (json.loads(f["datos"]).get("ret_pct") or "15").replace(",", ".")
        subclave = "03" if op.D(pct) == 7 else "01"
        if not f["tercero_id"]:
            b._c("error", "Hay una retención apuntada sin proveedor: el 190 necesita el NIF de cada perceptor.")
            continue
        r = perceptores.setdefault((f["tercero_id"], subclave), {"percepcion": 0, "retencion": 0})
        r["percepcion"] += base
        r["retencion"] += f["ret"]
    for (id_t, subclave), r in sorted(perceptores.items(), key=lambda kv: kv[0]):
        t = con.execute("SELECT * FROM terceros WHERE id = ?", (id_t,)).fetchone()
        if not t["nif"]:
            b._c("error", f"«{t['nombre']}» no tiene NIF.")
        provincia = _provincia(t["cp"])
        if not provincia:
            b._c("error", f"«{t['nombre']}» no tiene código postal: el 190 pide la provincia del perceptor.")
        b.registros.append({"nif": t["nif"] or "", "nombre": texto_aeat(t["nombre"]), "provincia": provincia or "00",
                            "clave": "G", "subclave": subclave, "percepcion": r["percepcion"], "retencion": r["retencion"]})
    total_ret = sum(r["retencion"] for r in b.registros)
    b.casillas = {"percepciones": len(b.registros), "importe": sum(r["percepcion"] for r in b.registros),
                  "retenciones": total_ret}
    suma_111 = 0
    for per in PERIODOS:
        v = vigente(con, "111", ejercicio, per)
        if v is None or v["estado"] != "presentado":
            b._c("aviso", f"El 111 del {per} aún no está presentado.")
        else:
            suma_111 += json.loads(v["datos"])["casillas"]["28"]
    if suma_111 and suma_111 != total_ret:
        b._c("error", f"Las retenciones del año ({op._eur(total_ret)} €) no cuadran con los 111 presentados "
                      f"({op._eur(suma_111)} €).")
    if not b.registros:
        b._c("error", "No hay retenciones en el año: no hay que presentar el 190.")
    if not b.identificacion["telefono"] or not b.identificacion["contacto"]:
        b._c("error", "Falta el teléfono o la persona de contacto: ponlos en Configuración → Datos del estudio.")
    b.tipos_declaracion = [("T", "Presentación por fichero")]
    b.operaciones = [f["id"] for f in filas]
    b.secciones = [{"titulo": "Resumen", "filas": [
        ("", "Número total de percepciones", ("n", b.casillas["percepciones"])),
        ("", "Importe total de las percepciones", b.casillas["importe"]),
        ("", "Importe total de las retenciones", total_ret)]}]
    return b


def _fichero_190(d: dict) -> str:
    ident, ej, regs, c = d["identificacion"], d["ejercicio"], d["registros"], d["casillas"]
    t1 = ("1190" + str(ej) + nif9(ident["nif"]) + an(ident["nombre"], 40) + "T" + num(int(ident["telefono"] or 0), 9)
          + an(ident["contacto"], 40) + d["opciones"]["numero"] + _sustitutiva(d) + num(c["percepciones"], 9)
          + " " + num(c["importe"], 15) + num(c["retenciones"], 15) + " " * 50 + " " * 262 + " " * 13)
    lineas = [_comprobar_largo(t1, 500, "190 registro 1")]
    for r in regs:
        t2 = ("2190" + str(ej) + nif9(ident["nif"]) + nif9(r["nif"]) + " " * 9 + an(r["nombre"], 40) + r["provincia"]
              + r["clave"] + r["subclave"] + " " + num(r["percepcion"], 13) + num(r["retencion"], 13)
              + " " + "0" * 13 + "0" * 13 + "0" * 13 + "0000" + "0"
              + "0" * 4 + "0" + " " * 9 + "0" * 88
              + " " + "0" * 26 + " " + "0" * 39 + "0" + "0" * 65 + "0" + "0" + "0" * 5 + " " * 106)
        lineas.append(_comprobar_largo(t2, 500, "190 registro 2"))
    return "\r\n".join(lineas) + "\r\n"


# --- Modelo 184 y datos del 130 de cada socio --------------------------------------------------------

# Apartados del detalle de gastos de actividades (184, registro de la entidad): cuentas → posición
APARTADOS_GASTOS = [("Gastos de personal", ("640", "642")), ("Consumos de explotación", ("600",)),
                    ("Tributos fiscalmente deducibles", ("631",)), ("Arrendamientos y cánones", ("621",)),
                    ("Reparaciones y conservación", ("622",)), ("Servicios profesionales independientes", ("623",)),
                    ("Suministros", ("628",)), ("Gastos financieros", ("626", "668")), ("Amortizaciones", ("681",)),
                    ("Provisiones", ()), ("Otros gastos fiscalmente deducibles", None)]
LIMITE_DIFICIL_JUSTIFICACION = 200000           # 2.000 € por socio
INGRESOS_DE_LA_ACTIVIDAD = ("705", "759", "768")


def rendimiento_fiscal(con, desde: str, hasta: str) -> dict:
    """Ingresos computables, gastos deducibles (por apartados) y retenciones soportadas de la actividad."""
    filas = con.execute(
        f"""SELECT ap.cuenta, SUM(ap.debe_cent - ap.haber_cent) AS saldo FROM apuntes ap JOIN asientos a ON a.id = ap.asiento_id
            WHERE (ap.cuenta LIKE '6%' OR ap.cuenta LIKE '7%') AND a.fecha BETWEEN ? AND ? AND {op.SIN_REGULARIZACION}
            GROUP BY ap.cuenta""", (desde, hasta)).fetchall()
    ingresos, otros_ingresos, gastos_cuenta = 0, 0, {}
    for f in filas:
        if f["cuenta"].startswith("7"):
            if f["cuenta"].startswith(INGRESOS_DE_LA_ACTIVIDAD):
                ingresos -= f["saldo"]
            else:
                otros_ingresos -= f["saldo"]
        else:
            gastos_cuenta[f["cuenta"]] = gastos_cuenta.get(f["cuenta"], 0) + f["saldo"]
    # Lo no deducible en el IRPF (sin justificante, donaciones, exceso de comidas...) se resta de su cuenta
    for o in con.execute("""SELECT datos FROM operaciones WHERE estado = 'activa' AND fecha BETWEEN ? AND ?
                            AND COALESCE(json_extract(datos, '$.importe_no_deducible'), 0) <> 0""", (desde, hasta)):
        d = json.loads(o["datos"])
        cuenta = d.get("tipo_gasto") or "629"
        gastos_cuenta[cuenta] = gastos_cuenta.get(cuenta, 0) - int(d["importe_no_deducible"])
    apartados = []
    usadas = set()
    for nombre, cuentas in APARTADOS_GASTOS:
        if cuentas is None:
            importe = sum(v for k, v in gastos_cuenta.items() if k not in usadas)
        else:
            importe = sum(v for k, v in gastos_cuenta.items() if k.startswith(cuentas))
            usadas |= {k for k in gastos_cuenta if k.startswith(cuentas)} if cuentas else set()
        apartados.append((nombre, importe))
    gastos = sum(v for _, v in apartados)
    retenciones = op._movimiento(con, ["473"], desde, hasta)
    return {"ingresos": ingresos, "gastos": gastos, "rendimiento": ingresos - gastos, "apartados": apartados,
            "retenciones": retenciones, "otros_ingresos": otros_ingresos,
            "cifra_negocios": -op._movimiento(con, ["705"], desde, hasta)}


def atribucion(con, desde: str, hasta: str) -> dict:
    """Lo que corresponde a cada socio: rendimiento (con sus gastos imputados) y retenciones."""
    from . import ejercicios

    r = rendimiento_fiscal(con, desde, hasta)
    imputados = ejercicios.gastos_imputados(con, int(desde[:4]))
    socios = []
    rend = dict((s["codigo"], v) for s, v in ejercicios._reparto(con, r["rendimiento"], imputados))
    ret = dict((s["codigo"], v) for s, v in ejercicios._reparto(con, r["retenciones"]))
    ing = dict((s["codigo"], v) for s, v in ejercicios._reparto(con, r["ingresos"]))
    for s in op.bolsas(con, "socio"):
        if not s["participacion"]:
            continue
        previo = rend.get(s["codigo"], 0)
        provision = min(op._r(op.D(max(r["rendimiento"], 0)) * op.D("0.05") * op.D(s["participacion"]) / 100),
                        LIMITE_DIFICIL_JUSTIFICACION)
        socios.append({"socio": s, "participacion": s["participacion"], "ingresos": ing.get(s["codigo"], 0),
                       "gastos": ing.get(s["codigo"], 0) - previo, "previo": previo, "provision": provision,
                       "rendimiento": previo - provision, "retenciones": ret.get(s["codigo"], 0)})
    return {**r, "socios": socios}


def datos_130(con, ejercicio: int, periodo: str) -> list[dict]:
    """Para el 130 de cada socio (en sus cuentas personales): lo acumulado del 1 de enero al final del trimestre.

    Casillas 01 (ingresos), 02 (gastos) y 06 (retenciones) por su parte; el 5 % de gastos de difícil
    justificación no va en el 130 (sí en la renta).
    """
    _, hasta = op.trimestre_fechas(f"{ejercicio}-{periodo}")
    a = atribucion(con, f"{ejercicio}-01-01", hasta)
    return [{"socio": s["socio"]["nombre"], "participacion": s["participacion"], "01": s["ingresos"], "02": s["gastos"],
             "03": s["previo"], "06": s["retenciones"]} for s in a["socios"]]


def _borrador_184(con, ejercicio: int, periodo: str) -> Borrador:
    desde, hasta = f"{ejercicio}-01-01", f"{ejercicio}-12-31"
    b = Borrador("184", ejercicio, "0A", "Entidades en régimen de atribución de rentas. Declaración anual", desde, hasta,
                 "", presentacion="Sede de la AEAT → Modelo 184 → Presentación mediante fichero (TGVI online): "
                                         "«Leer fichero», «Validar», revisa el resumen y «Firmar y enviar».")
    _identificacion(con, b)
    m = _meta(con)
    a = atribucion(con, desde, hasta)
    iae = re.sub(r"\D", "", m.get("iae") or "")
    if not iae:
        b._c("error", "Falta el epígrafe del IAE: ponlo en Configuración → Datos del estudio.")
    if not (m.get("representante_nif") and m.get("representante_nombre")):
        b._c("error", "Falta el representante de la comunidad de bienes en Datos del estudio.")
    if not b.identificacion["telefono"] or not b.identificacion["contacto"]:
        b._c("error", "Falta el teléfono o la persona de contacto: ponlos en Configuración → Datos del estudio.")
    from . import ejercicios

    if ejercicios.estado(con, ejercicio) != "cerrado":
        b._c("aviso", f"El ejercicio {ejercicio} no está cerrado: cierra el año (amortizaciones incluidas) antes de "
                      "presentar el 184, para que los rendimientos ya no cambien.")
    if a["otros_ingresos"]:
        b._c("aviso", f"Hay {op._eur(a['otros_ingresos'])} € de otros ingresos (intereses del banco...): no son de la "
                      "actividad y CerenGEST aún no los declara como capital mobiliario.")
    suma_part = sum(op.D(s["participacion"]) for s in a["socios"])
    if not a["socios"] or suma_part != 100:
        b._c("error", "Las participaciones de los socios deben sumar el 100 % (Bancos y socios).")
    socios = []
    for s in a["socios"]:
        x = s["socio"]
        if not (x["nif"] and x["nombre_fiscal"]):
            b._c("error", f"Falta el NIF o el nombre completo de {x['nombre']} (Bancos y socios).")
        if not (x["domicilio"] and _provincia(x["cp"])):
            b._c("error", f"Falta el domicilio fiscal o el código postal de {x['nombre']} (Bancos y socios).")
        socios.append({"nif": x["nif"] or "", "nombre": texto_aeat(x["nombre_fiscal"] or x["nombre"]),
                       "provincia": _provincia(x["cp"]) or "00", "domicilio": texto_aeat(x["domicilio"] or ""),
                       "participacion": str(s["participacion"]), "rendimiento": s["rendimiento"],
                       "provision": s["provision"], "retenciones": s["retenciones"], "previo": s["previo"]})
    if 300000 >= a["ingresos"] and not socios:
        b._c("aviso", "Sin actividad ni socios: revisa si hay que presentar el 184.")
    b.registros = socios
    b.casillas = {"ingresos": a["ingresos"], "gastos": a["gastos"], "rendimiento": a["rendimiento"],
                  "retenciones": a["retenciones"], "cifra_negocios": a["cifra_negocios"],
                  "apartados": [[n, v] for n, v in a["apartados"]]}
    b.identificacion.update({"iae": iae, "representante_nif": (m.get("representante_nif") or "").upper(),
                             "representante": texto_aeat(m.get("representante_nombre") or "")})
    b.tipos_declaracion = [("T", "Presentación por fichero")]
    b.secciones = [
        {"titulo": "Rendimientos de la actividad (clave D, estimación directa simplificada)", "filas": [
            ("", "Ingresos íntegros", a["ingresos"]), ("", "Gastos fiscalmente deducibles", a["gastos"]),
            ("", "Rendimiento neto atribuible previo", a["rendimiento"]),
            ("", "Retenciones e ingresos a cuenta soportados (clave K)", a["retenciones"])]},
        {"titulo": "Detalle de gastos", "filas": [("", n, v) for n, v in a["apartados"] if v]},
    ] + [{"titulo": f"{s['nombre']} · {s['participacion']} %", "filas": [
        ("", "Rendimiento neto previo atribuido", s["previo"]),
        ("", "Provisiones y gastos de difícil justificación (5 %, máx. 2.000 €)", s["provision"]),
        ("", "Rendimiento atribuido", s["rendimiento"]), ("", "Retenciones atribuidas", s["retenciones"])]}
        for s in socios]
    return b


def _signo(cent: int, n: int) -> str:
    """Signo («N» o espacio) seguido del importe sin signo."""
    return ("N" if cent < 0 else " ") + num(abs(cent), n)


def _pct184(texto: str) -> str:
    """Porcentaje con 3 enteros y 4 decimales (p. ej. 33,3333 → «0333333»), redondeado a la cuarta cifra."""
    v = op.D(str(texto).replace(",", ".")).quantize(op.D("0.0001"), rounding=ROUND_HALF_UP)
    entero = int(v)
    return f"{entero:03d}{int((v - entero) * 10000):04d}"


def _fichero_184(d: dict) -> str:
    ident, ej, c, socios = d["identificacion"], d["ejercicio"], d["casillas"], d["registros"]
    dias = 366 if ej % 4 == 0 and (ej % 100 != 0 or ej % 400 == 0) else 365
    con_k = c["retenciones"] > 0          # solo se declaran las claves con importe
    registros_s = (2 if con_k else 1) * len(socios)
    registros_e = 2 if con_k else 1
    t1 = ("1184" + str(ej) + nif9(ident["nif"]) + an(ident["nombre"], 40) + "T" + num(int(ident["telefono"] or 0), 9)
          + an(ident["contacto"], 40) + d["opciones"]["numero"] + _sustitutiva(d) + num(registros_s, 9)
          + "2" + "2" + "0" + " " + "  " + "00000" + " " + num(max(c["cifra_negocios"], 0), 15)
          + nif9(ident["representante_nif"]) + an(ident["representante"], 40) + num(registros_e, 9)
          + " " * 258 + " " * 13)
    lineas = [_comprobar_largo(t1, 500, "184 registro 1")]
    cab = "2184" + str(ej) + nif9(ident["nif"]) + nif9(ident["nif"]) + " " * 9 + an(ident["nombre"], 40) + "E"
    # Rendimientos de la actividad: clave D, subclave 01 (España), régimen 2 (directa simplificada), tipo 5 (profesional)
    detalle = "".join(num(max(v, 0), 12) for _, v in c["apartados"][:-1]) + num(max(c["apartados"][-1][1], 0), 10)
    d01 = (cab + "D" + "01" + "  " + "2" + "5" + num(int(ident["iae"] or 0), 4) + " " * 9 + " " * 20 + "0" * 8
           + "0" * 13 + "0" * 13 + _signo(c["ingresos"], 13) + num(max(c["gastos"], 0), 12) + _signo(c["rendimiento"], 13)
           + "0" * 5 + " " + "0" * 11 + "0" * 13 + "0" * 12 + "0" * 12 + "0" + " " * 20 + detalle + " "
           + "0" * 101 + "000")
    k03 = (cab + "K" + "03" + "  " + "0" + "0" + "0000" + " " * 9 + " " * 20 + "0" * 8 + "0" * 13 + "0" * 13
           + " " + "0" * 13 + "0" * 12 + " " + "0" * 13 + "0" * 5 + " " + "0" * 11 + "0" * 13 + "0" * 12
           + num(c["retenciones"], 12) + "0" + " " * 20 + "0" * 130 + " " + "0" * 101 + "000")
    lineas.append(_comprobar_largo(d01, 500, "184 registro de la entidad (D)"))
    if con_k:
        lineas.append(_comprobar_largo(k03, 500, "184 registro de la entidad (K)"))
    for s in socios:
        base = ("2184" + str(ej) + nif9(ident["nif"]) + nif9(s["nif"]) + " " * 9 + an(s["nombre"], 40) + "S"
                + s["provincia"] + "  " + "1" + "X" + num(dias, 3) + _pct184(s["participacion"]))
        resto = lambda provision: (an(s["domicilio"], 40) + num(provision, 12) + "0" + "0" + " " * 20 + " " + "0" * 5
                                   + "000" + "0" * 13 + " " + "0" * 13 + " " * 271)
        sd = base + "D" + "02" + _signo(s["rendimiento"], 12) + "0" * 11 + resto(s["provision"])
        sk = base + "K" + "03" + _signo(s["retenciones"], 12) + "0" * 11 + resto(0)
        lineas.append(_comprobar_largo(sd, 500, "184 registro del socio (D)"))
        if con_k:
            lineas.append(_comprobar_largo(sk, 500, "184 registro del socio (K)"))
    return "\r\n".join(lineas) + "\r\n"


MODELOS = {
    "303": {"nombre": "IVA trimestral", "borrador": _borrador_303, "fichero": _fichero_303, "pago": "impuesto_303",
            "periodos": PERIODOS},
    "111": {"nombre": "Retenciones a profesionales", "borrador": _borrador_111, "fichero": _fichero_111,
            "pago": "impuesto_111", "periodos": PERIODOS},
    "349": {"nombre": "Operaciones intracomunitarias", "borrador": _borrador_349, "fichero": _fichero_349, "pago": None,
            "periodos": PERIODOS},
    "390": {"nombre": "IVA: resumen anual", "borrador": _borrador_390, "fichero": _fichero_390, "pago": None,
            "periodos": ("0A",)},
    "190": {"nombre": "Retenciones: resumen anual", "borrador": _borrador_190, "fichero": _fichero_190, "pago": None,
            "periodos": ("0A",)},
    "184": {"nombre": "Atribución de rentas (comunidad de bienes)", "borrador": _borrador_184, "fichero": _fichero_184,
            "pago": None, "periodos": ("0A",)},
    "347": {"nombre": "Operaciones con terceros (más de 3.005,06 €)", "borrador": _borrador_347,
            "fichero": _fichero_347, "pago": None, "periodos": ("0A",)},
}


# --- Flujo: borrador → autorizar → fichero → presentado --------------------------------------------

def _modelo(modelo: str):
    if modelo not in MODELOS:
        raise DatoInvalido("Modelo desconocido.")
    return MODELOS[modelo]


def _periodo(modelo: str, ejercicio, periodo) -> tuple[int, str]:
    try:
        ejercicio = int(ejercicio)
    except (TypeError, ValueError) as exc:
        raise DatoInvalido("Ejercicio no válido.") from exc
    if periodo not in _modelo(modelo)["periodos"]:
        raise DatoInvalido("Periodo no válido.")
    return ejercicio, periodo


def borrador(con, modelo: str, ejercicio, periodo: str) -> Borrador:
    ejercicio, periodo = _periodo(modelo, ejercicio, periodo)
    b = _modelo(modelo)["borrador"](con, ejercicio, periodo)
    abierta = con.execute("SELECT * FROM presentaciones WHERE modelo = ? AND ejercicio = ? AND periodo = ?"
                          " AND estado = 'presentado' AND abierta = 1", (modelo, ejercicio, periodo)).fetchone()
    if abierta is not None:
        _como_rectificativa(b, abierta)
    return b


def _como_rectificativa(b: Borrador, anterior) -> None:
    """El borrador corrige una declaración presentada: rectificativa (303), complementaria (111) o sustitutiva."""
    d = json.loads(anterior["datos"])
    b.rectificativa = {"id": anterior["id"], "justificante": anterior["justificante"],
                       "numero": d["opciones"].get("numero") or "", "motivo": anterior["motivo_rectificacion"] or ""}
    c, previo = b.casillas, d["casillas"]
    if c == previo and b.registros == d["registros"]:
        b._c("error", "No hay nada que rectificar: los datos son los mismos que los presentados. Corrige lo que haga "
                      "falta o cancela la rectificación.")
        b.titulo = f"{b.titulo} · abierto para rectificar"
        return
    if b.modelo == "303":
        c["70"] = max(previo["71"], 0)                      # lo ya ingresado con la declaración anterior
        c["71"] = c["69"] - c["70"]
        b.tipos_declaracion = ([("U", "Domiciliar el pago de la diferencia"), ("I", "Ingreso de la diferencia")]
                               if c["71"] > 0 else [])
        if c["71"] <= 0:
            b._c("error", "La rectificación no sale a ingresar: las que salen a devolver o a compensar aún no están "
                          "disponibles en CerenGEST (consúltalo con la asesoría).")
        b.secciones[-1]["filas"] = [f for f in b.secciones[-1]["filas"] if f[0] != "71"] + [
            ("70", "Resultados a ingresar de autoliquidaciones anteriores del periodo", c["70"]),
            ("71", "Resultado de la rectificativa", c["71"])]
    elif b.modelo == "111":
        c["29"] = previo["30"]
        c["30"] = c["28"] - c["29"]
        b.tipos_declaracion = ([("U", "Domiciliar el pago de la diferencia"), ("I", "Ingreso de la diferencia")]
                               if c["30"] > 0 else [])
        if c["30"] <= 0:
            b._c("error", "La complementaria no sale a ingresar: si sobran retenciones declaradas, consúltalo con la asesoría.")
        b.secciones[-1]["filas"] = [("28", "Suma de retenciones e ingresos a cuenta", c["28"]),
                                    ("29", "Resultado de anteriores declaraciones", c["29"]),
                                    ("30", "Resultado a ingresar", c["30"])]
    nombre = {"303": "rectificativa", "111": "complementaria"}.get(b.modelo, "sustitutiva")
    b.titulo = f"{b.titulo} · {nombre} de la {anterior['justificante']}"
    b._c("aviso", f"Es una declaración {nombre}: corrige la presentada el {anterior['presentado_en']} "
                  f"(justificante {anterior['justificante']}). Motivo: {b.rectificativa['motivo'] or '—'}.")


def abrir_rectificacion(con, id_p: str, motivo: str, usuario: str | None = None) -> None:
    """Abre a propósito una declaración presentada para corregirla: su periodo deja de estar bloqueado."""
    p = obtener(con, id_p)
    if p["estado"] != "presentado":
        raise DatoInvalido("Solo se rectifica una declaración presentada.")
    if p["abierta"]:
        raise DatoInvalido("Ya está abierta para rectificar.")
    if not (motivo or "").strip():
        raise DatoInvalido("Escribe el motivo de la rectificación (queda anotado).")
    with transaccion(con):
        con.execute("UPDATE presentaciones SET abierta = 1, motivo_rectificacion = ? WHERE id = ?",
                    (motivo.strip(), id_p))


def cancelar_rectificacion(con, id_p: str) -> None:
    """Vuelve a cerrar la declaración presentada sin rectificarla (si no ha cambiado nada)."""
    p = obtener(con, id_p)
    if not p["abierta"]:
        raise DatoInvalido("No está abierta para rectificar.")
    actual = _modelo(p["modelo"])["borrador"](con, p["ejercicio"], p["periodo"])
    if actual.casillas != json.loads(p["datos"])["casillas"] or actual.registros != json.loads(p["datos"])["registros"]:
        raise DatoInvalido("Los datos ya no son los presentados: presenta la rectificativa o deshaz los cambios.")
    with transaccion(con):
        con.execute("UPDATE presentaciones SET abierta = 0 WHERE id = ?", (id_p,))
        con.execute("UPDATE presentaciones SET estado = 'sustituido' WHERE rectifica_a = ? AND estado = 'autorizado'",
                    (id_p,))


def vigente(con, modelo: str, ejercicio, periodo: str):
    """La presentación autorizada o presentada de ese modelo y periodo (la última), si la hay."""
    return con.execute("SELECT * FROM presentaciones WHERE modelo = ? AND ejercicio = ? AND periodo = ?"
                       " AND estado IN ('autorizado', 'presentado') ORDER BY autorizado_en DESC LIMIT 1",
                       (modelo, int(ejercicio), periodo)).fetchone()


def autorizar(con, modelo: str, ejercicio, periodo: str, tipo: str, iban: str | None = None,
              usuario: str | None = None) -> str:
    b = borrador(con, modelo, ejercicio, periodo)
    if b.errores():
        raise DatoInvalido("No se puede autorizar: " + " ".join(b.errores()))
    if tipo not in [k for k, _ in b.tipos_declaracion]:
        raise DatoInvalido("Elige cómo se paga o qué se hace con el resultado.")
    iban = re.sub(r"\s", "", iban or "").upper() or None
    if tipo in ("U", "D") and not (iban and re.fullmatch(r"[A-Z]{2}\d{2}[0-9A-Z]{10,30}", iban)):
        raise DatoInvalido("Para domiciliar o pedir la devolución hace falta el IBAN de la cuenta.")
    previa = vigente(con, modelo, b.ejercicio, b.periodo)
    if previa and previa["estado"] == "presentado" and not previa["abierta"]:
        raise DatoInvalido("Ese modelo ya está presentado. Para corregirlo, ábrelo para rectificar.")
    if b.rectificativa and b.casillas == json.loads(previa["datos"])["casillas"] \
            and b.registros == json.loads(previa["datos"])["registros"]:
        raise DatoInvalido("No hay nada que rectificar: los datos son los mismos que los presentados.")
    opciones = {"tipo": tipo, "iban": iban if tipo in ("U", "D") else None}
    if modelo in ("349", "190", "184", "347"):    # número identificativo de la declaración (13 cifras)
        opciones["numero"] = _numero_declaracion(con, modelo, b.ejercicio)
    if modelo == "390" and not b.identificacion.get("iae"):
        raise DatoInvalido("Falta el epígrafe del IAE.")
    datos = {**asdict(b), "opciones": opciones, "huella": b.huella()}
    id_p = nuevo_id()
    with transaccion(con):
        con.execute("UPDATE presentaciones SET estado = 'sustituido' WHERE modelo = ? AND ejercicio = ? AND periodo = ?"
                    " AND estado = 'autorizado'", (modelo, b.ejercicio, b.periodo))
        con.execute("INSERT INTO presentaciones (id, modelo, ejercicio, periodo, desde, hasta, cuentas, estado, datos,"
                    " huella, autorizado_por, autorizado_en, rectifica_a) VALUES (?,?,?,?,?,?,?,'autorizado',?,?,?,?,?)",
                    (id_p, modelo, b.ejercicio, b.periodo, b.desde, b.hasta, b.cuentas,
                     json.dumps(datos, ensure_ascii=False), b.huella(), usuario or usuario_actual.get(), ahora(),
                     b.rectificativa.get("id")))
    return id_p


def obtener(con, id_p: str):
    p = con.execute("SELECT * FROM presentaciones WHERE id = ?", (id_p,)).fetchone()
    if p is None:
        raise DatoInvalido("No existe esa presentación.")
    return p


def ha_cambiado(con, p) -> bool:
    """Los datos de la contabilidad ya no son los que se autorizaron."""
    return borrador(con, p["modelo"], p["ejercicio"], p["periodo"]).huella() != p["huella"]


def fichero(con, id_p: str) -> tuple[str, bytes]:
    """El fichero para la sede, hecho solo con la copia autorizada."""
    p = obtener(con, id_p)
    if p["estado"] == "sustituido":
        raise DatoInvalido("Esa autorización se ha sustituido por otra más reciente.")
    if p["estado"] == "autorizado" and ha_cambiado(con, p):
        raise DatoInvalido("Los datos han cambiado desde que se autorizó: revisa el borrador y vuelve a autorizarlo.")
    texto = _modelo(p["modelo"])["fichero"](json.loads(p["datos"]))
    return f"{p['modelo']}_{p['ejercicio']}_{p['periodo']}.txt", texto.encode("latin-1")


def registrar_presentacion(con, id_p: str, justificante: str, fecha: str, banco: str | None = None,
                           usuario: str | None = None) -> str | None:
    """Anota que está presentado: apunta el pago o la compensación y bloquea el periodo."""
    p = obtener(con, id_p)
    if p["estado"] != "autorizado":
        raise DatoInvalido("Solo se registra la presentación de un modelo autorizado.")
    if ha_cambiado(con, p):
        raise DatoInvalido("Los datos han cambiado desde que se autorizó: vuelve a autorizarlo antes de presentarlo.")
    justificante = re.sub(r"\s", "", justificante or "")
    if not re.fullmatch(r"\d{13}", justificante):
        raise DatoInvalido("El número de justificante de la AEAT tiene 13 cifras.")
    try:
        date.fromisoformat(fecha)
    except (TypeError, ValueError) as exc:
        raise DatoInvalido("Fecha de presentación no válida.") from exc
    if fecha <= p["hasta"]:
        raise DatoInvalido("La fecha de presentación es anterior al final del periodo declarado.")
    d = json.loads(p["datos"])
    pago = _modelo(p["modelo"])["pago"]
    id_op = None
    rect = d.get("rectificativa") or {}
    with transaccion(con):
        if rect:
            # Rectificativa o complementaria: se paga la diferencia; la anterior queda sustituida y el periodo
            # se vuelve a cerrar con esta.
            if pago:
                id_op = op.apuntar(con, pago, {"fecha": fecha, "trimestre": f"{p['ejercicio']}-{p['periodo']}",
                                               "banco": banco or _primer_banco(con), "rectificativa": "1"}, usuario)
            con.execute("UPDATE presentaciones SET estado = 'sustituido', abierta = 0 WHERE id = ?", (rect["id"],))
            con.execute("UPDATE presentaciones SET estado = 'presentado', justificante = ?, presentado_en = ?,"
                        " operacion_id = ? WHERE id = ?", (justificante, fecha, id_op, id_p))
            return id_op
        if pago == "impuesto_303" and any(v for k, v in d["casillas"].items() if k in ("27", "45")):
            datos_pago = {"fecha": fecha, "trimestre": f"{p['ejercicio']}-{p['periodo']}",
                          "banco": banco or _primer_banco(con), "compensar": op._eur(d["casillas"]["78"]),
                          "negativo": "devolver" if d["opciones"]["tipo"] == "D" else "compensar"}
            plan = op.preparar(con, "impuesto_303", datos_pago)
            if plan.importe_cent != max(d["casillas"]["71"], 0):
                raise DatoInvalido(f"El pago calculado con las cuentas ({op._eur(plan.importe_cent)} €) no coincide con "
                                   f"la casilla 71 ({op._eur(d['casillas']['71'])} €): revisa los asientos manuales de IVA.")
            id_op = op.apuntar(con, "impuesto_303", datos_pago, usuario)
        elif pago == "impuesto_111" and d["casillas"]["28"]:
            id_op = op.apuntar(con, "impuesto_111", {"fecha": fecha, "trimestre": f"{p['ejercicio']}-{p['periodo']}",
                                                     "banco": banco or _primer_banco(con)}, usuario)
        con.execute("UPDATE presentaciones SET estado = 'presentado', justificante = ?, presentado_en = ?,"
                    " operacion_id = ? WHERE id = ?", (justificante, fecha, id_op, id_p))
    return id_op


def _primer_banco(con) -> str:
    b = op.bolsas(con, "banco")
    if not b:
        raise DatoInvalido("No hay ningún banco dado de alta.")
    return b[0]["codigo"]


def resumen(con, ejercicio: int) -> list[dict]:
    """Estado de cada modelo y trimestre del año, para la pantalla de modelos."""
    filas = []
    for modelo, m in MODELOS.items():
        for periodo in m["periodos"]:
            p = vigente(con, modelo, ejercicio, periodo)
            estado = "sin preparar"
            if p is not None:
                estado = p["estado"]
                if estado == "autorizado" and ha_cambiado(con, p):
                    estado = "cambiado"
                elif estado == "presentado" and p["abierta"]:
                    estado = "rectificando"
            filas.append({"modelo": modelo, "nombre": m["nombre"], "periodo": periodo, "estado": estado,
                          "presentacion": p})
    return filas
