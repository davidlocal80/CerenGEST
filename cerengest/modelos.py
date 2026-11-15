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

from . import operaciones as op
from .bd import ahora, nuevo_id, transaccion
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

    def huella(self) -> str:
        datos = {"casillas": self.casillas, "registros": self.registros, "identificacion": self.identificacion}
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
    p3 += sn(0, 17) + sn(0, 17) + sn(c["69"], 17) + num(0, 17) + num(0, 17) + num(0, 17) + sn(c["71"], 17)
    p3 += ("X" if sin_actividad else " ") + " " + " " * 13 + " " + num(0, 17) + " " + " " + " " * 546 + "</T30303000>"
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
    p += " " + " " * 13 + " " + iban.ljust(34)[:34] + " " * 389 + " " * 13 + "</T11101000>"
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
          + an(ident["contacto"], 40) + d["opciones"]["numero"] + "  " + "0" * 13 + per
          + num(len(regs), 9) + num(sum(r["base"] for r in regs), 15) + num(0, 9) + num(0, 15) + " " + " " * 204
          + " " * 9 + " " * 101)
    lineas = [_comprobar_largo(t1, 500, "349 registro 1")]
    for r in regs:
        t2 = ("2349" + str(ej) + nif9(ident["nif"]) + " " * 58 + an(r["pais"], 2) + an(r["nif"], 15) + an(r["nombre"], 40)
              + r["clave"] + num(r["base"], 13) + " " * 32 + " " * 17 + " " * 40 + " " * 265)
        lineas.append(_comprobar_largo(t2, 500, "349 registro 2"))
    return "\r\n".join(lineas) + "\r\n"


MODELOS = {
    "303": {"nombre": "IVA trimestral", "borrador": _borrador_303, "fichero": _fichero_303, "pago": "impuesto_303"},
    "111": {"nombre": "Retenciones a profesionales", "borrador": _borrador_111, "fichero": _fichero_111,
            "pago": "impuesto_111"},
    "349": {"nombre": "Operaciones intracomunitarias", "borrador": _borrador_349, "fichero": _fichero_349, "pago": None},
}


# --- Flujo: borrador → autorizar → fichero → presentado --------------------------------------------

def _modelo(modelo: str):
    if modelo not in MODELOS:
        raise DatoInvalido("Modelo desconocido.")
    return MODELOS[modelo]


def _periodo(ejercicio, periodo) -> tuple[int, str]:
    try:
        ejercicio = int(ejercicio)
    except (TypeError, ValueError) as exc:
        raise DatoInvalido("Ejercicio no válido.") from exc
    if periodo not in PERIODOS:
        raise DatoInvalido("Periodo no válido.")
    return ejercicio, periodo


def borrador(con, modelo: str, ejercicio, periodo: str) -> Borrador:
    ejercicio, periodo = _periodo(ejercicio, periodo)
    return _modelo(modelo)["borrador"](con, ejercicio, periodo)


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
    if previa and previa["estado"] == "presentado":
        raise DatoInvalido("Ese modelo ya está presentado. Las correcciones van en una complementaria (aún no disponible).")
    opciones = {"tipo": tipo, "iban": iban if tipo in ("U", "D") else None}
    if modelo == "349":
        n = con.execute("SELECT count(*) FROM presentaciones WHERE modelo = '349'").fetchone()[0]
        opciones["numero"] = f"349{b.ejercicio}{PERIODOS.index(b.periodo) + 1}{n + 1:05d}"
    datos = {**asdict(b), "opciones": opciones, "huella": b.huella()}
    id_p = nuevo_id()
    with transaccion(con):
        con.execute("UPDATE presentaciones SET estado = 'sustituido' WHERE modelo = ? AND ejercicio = ? AND periodo = ?"
                    " AND estado = 'autorizado'", (modelo, b.ejercicio, b.periodo))
        con.execute("INSERT INTO presentaciones (id, modelo, ejercicio, periodo, desde, hasta, cuentas, estado, datos,"
                    " huella, autorizado_por, autorizado_en) VALUES (?,?,?,?,?,?,?,'autorizado',?,?,?,?)",
                    (id_p, modelo, b.ejercicio, b.periodo, b.desde, b.hasta, b.cuentas,
                     json.dumps(datos, ensure_ascii=False), b.huella(), usuario, ahora()))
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
    with transaccion(con):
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
        for periodo in PERIODOS:
            p = vigente(con, modelo, ejercicio, periodo)
            estado = "sin preparar"
            if p is not None:
                estado = p["estado"]
                if estado == "autorizado" and ha_cambiado(con, p):
                    estado = "cambiado"
            filas.append({"modelo": modelo, "nombre": m["nombre"], "periodo": periodo, "estado": estado,
                          "presentacion": p})
    return filas
