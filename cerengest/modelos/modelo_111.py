"""Modelo 111: retenciones a profesionales."""

from __future__ import annotations

import json
import re
from .. import operaciones as op
from .comun import Borrador, _avisos_trimestre, _cabecera, _cierre, _comprobar_largo, _identificacion, an, num, sn


# --- Modelo 111 -------------------------------------------------------------------------------------

def _borrador_111(con, ejercicio: int, periodo: str) -> Borrador:
    desde, hasta = op.trimestre_fechas(f"{ejercicio}-{periodo}")
    b = Borrador("111", ejercicio, periodo, "Retenciones e ingresos a cuenta. Autoliquidación", desde, hasta, "4751",
                 presentacion="Sede de la AEAT → Modelo 111 → Presentar: importa el fichero en el formulario, "
                              "revisa, «Validar» y «Firmar y enviar».")
    _identificacion(con, b)
    filas = con.execute(
        """SELECT o.id, o.tipo, o.datos, o.tercero_id, SUM(ap.haber_cent - ap.debe_cent) AS ret FROM operaciones o
           JOIN apuntes ap ON ap.asiento_id = o.asiento_id
           WHERE o.estado = 'activa' AND ap.cuenta = '4751' AND o.tipo <> 'impuesto_111' AND o.fecha BETWEEN ? AND ?
           GROUP BY o.id HAVING ret <> 0""", (desde, hasta)).fetchall()
    # P13: las nóminas son rendimientos del trabajo (casillas 01 a 03); el resto, de actividades (07 a 09)
    nominas = [f for f in filas if f["tipo"] == "nomina"]
    filas_trabajo = {"perceptores": len({json.loads(f["datos"])["empleado"] for f in nominas}),
                     "bases": sum(int(json.loads(f["datos"])["bruto_cent"]) for f in nominas),
                     "retenciones": sum(f["ret"] for f in nominas)}
    todas = filas
    filas = [f for f in filas if f["tipo"] != "nomina"]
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
    if cuenta != retenciones + filas_trabajo["retenciones"]:
        b._c("aviso", f"La cuenta de retenciones (4751) suma {op._eur(cuenta)} € y las operaciones {op._eur(retenciones)} €: "
                      "hay asientos manuales que no se reflejan aquí.")
    c = {k: 0 for k in ("01", "02", "03", "04", "05", "06", "10", "11", "12", "13", "14", "15", "16", "17", "18",
                        "19", "20", "21", "22", "23", "24", "25", "26", "27", "29")}
    c.update({"01": filas_trabajo["perceptores"], "02": filas_trabajo["bases"], "03": filas_trabajo["retenciones"],
              "07": perceptores if filas else 0, "08": bases, "09": retenciones})
    c["28"] = sum(c[k] for k in ("03", "06", "09", "12", "15", "18", "21", "24", "27"))
    c["30"] = c["28"] - c["29"]
    b.casillas = c
    b.operaciones = [f["id"] for f in todas]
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
