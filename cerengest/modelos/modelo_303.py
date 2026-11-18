"""Modelo 303: IVA trimestral."""

from __future__ import annotations

import re
from .. import operaciones as op
from .comun import Borrador, _avisos_trimestre, _cabecera, _cierre, _comprobar_largo, _identificacion, an, num, sn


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
            ("14", "Modificación de bases y cuotas (facturas rectificativas): base", c["14"]), ("15", "… cuota", c["15"]),
            ("27", "Total cuota devengada", c["27"])]},
        {"titulo": "IVA deducible", "filas": [
            ("28", "Operaciones interiores corrientes: base", c["28"]), ("29", "… cuota", c["29"]),
            ("30", "Operaciones interiores con bienes de inversión: base", c["30"]), ("31", "… cuota", c["31"]),
            ("32", "Importaciones de bienes corrientes: base", c["32"]), ("33", "… cuota", c["33"]),
            ("34", "Importaciones de bienes de inversión: base", c["34"]), ("35", "… cuota", c["35"]),
            ("36", "Adquisiciones intracomunitarias corrientes: base", c["36"]), ("37", "… cuota", c["37"]),
            ("38", "Adquisiciones intracomunitarias de bienes de inversión: base", c["38"]), ("39", "… cuota", c["39"]),
            ("40", "Rectificación de deducciones (facturas rectificativas recibidas): base", c["40"]),
            ("41", "… cuota", c["41"]),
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
