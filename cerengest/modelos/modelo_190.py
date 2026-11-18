"""Modelo 190: resumen anual de retenciones."""

from __future__ import annotations

import json
import re
from .. import operaciones as op
from .comun import Borrador, PERIODOS, _comprobar_largo, _identificacion, an, nif9, num, texto_aeat, vigente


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
        """SELECT o.id, o.tipo, o.tercero_id, o.datos, SUM(ap.haber_cent - ap.debe_cent) AS ret FROM operaciones o
           JOIN apuntes ap ON ap.asiento_id = o.asiento_id
           WHERE o.estado = 'activa' AND ap.cuenta = '4751' AND o.tipo <> 'impuesto_111' AND o.fecha BETWEEN ? AND ?
           GROUP BY o.id HAVING ret <> 0""", (desde, hasta)).fetchall()
    perceptores: dict[tuple, dict] = {}
    trabajo: dict[str, dict] = {}            # P13: nóminas → clave A, por persona
    for f in filas:
        if f["tipo"] == "nomina":
            d = json.loads(f["datos"])
            r = trabajo.setdefault(d["empleado"], {"percepcion": 0, "retencion": 0, "gastos": 0, "exento": 0})
            r["percepcion"] += int(d.get("tributable_cent", d["bruto_cent"]))
            r["exento"] += int(d["bruto_cent"]) - int(d.get("tributable_cent", d["bruto_cent"]))
            r["retencion"] += f["ret"]
            r["gastos"] += int(d.get("ss_trabajador_cent") or 0)
    # también las nóminas sin retención (con retención 0 no entran en la consulta de 4751)
    for o in con.execute("""SELECT datos FROM operaciones WHERE tipo = 'nomina' AND estado = 'activa'
                             AND fecha BETWEEN ? AND ? AND COALESCE(json_extract(datos, '$.irpf_cent'), 0) = 0""",
                         (desde, hasta)):
        d = json.loads(o["datos"])
        r = trabajo.setdefault(d["empleado"], {"percepcion": 0, "retencion": 0, "gastos": 0, "exento": 0})
        r["percepcion"] += int(d.get("tributable_cent", d["bruto_cent"]))
        r["exento"] += int(d["bruto_cent"]) - int(d.get("tributable_cent", d["bruto_cent"]))
        r["gastos"] += int(d.get("ss_trabajador_cent") or 0)
    for id_e, r in sorted(trabajo.items()):
        e = con.execute("""SELECT e.*, p.nombre FROM empleados e JOIN personas_equipo p ON p.id = e.persona_id
                           WHERE e.id = ?""", (id_e,)).fetchone()
        if not (e["nif"] and e["nombre_fiscal"]):
            b._c("error", f"Falta el NIF o el nombre completo de {e['nombre']} (Personal).")
        if not e["anio_nacimiento"]:
            b._c("error", f"Falta el año de nacimiento de {e['nombre']} (Personal): el 190 lo pide en la clave A.")
        provincia = _provincia(e["cp"])
        if not provincia:
            b._c("error", f"Falta el código postal de {e['nombre']} (Personal): el 190 pide su provincia.")
        b.registros.append({"nif": e["nif"] or "", "nombre": texto_aeat(e["nombre_fiscal"] or e["nombre"]),
                            "provincia": provincia or "00", "clave": "A", "subclave": "  ",
                            "percepcion": r["percepcion"], "retencion": r["retencion"],
                            "anio_nacimiento": e["anio_nacimiento"] or 0, "situacion": e["situacion_familiar"],
                            "contrato": e["contrato"], "gastos": r["gastos"], "ejercicio": b.ejercicio,
                            "d145": json.loads(e["datos_145"] or "{}")})
        if not e["datos_145"]:
            b._c("aviso", f"{e['nombre']}: sin datos del modelo 145 en su ficha; hijos, ascendientes y discapacidad "
                          "van a cero.")
        if r["exento"]:
            b._c("aviso", f"{e['nombre']}: {r['exento'] / 100:.2f} € de dietas o kilometraje exentos no entran en la "
                          "clave A; van en la clave L.01 (añádelos en el formulario de la AEAT).")
    for f in filas:
        if f["tipo"] == "nomina":
            continue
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


def _familia(d145: dict, ejercicio: int) -> str:
    """Posiciones 223 a 253: descendientes, ascendientes y cómputo de los tres primeros hijos (P13B, del modelo 145).
    Edades a 31 de diciembre del ejercicio; «por entero» si no se comparte (descendientes) o si solo convive con
    este descendiente (ascendientes)."""
    des = sorted((x for x in d145.get("descendientes") or []
                  if ejercicio - int(x["anio"]) < 25 or int(x.get("discapacidad") or 0)), key=lambda x: int(x["anio"]))

    def menor3(x):
        adop = int(x.get("adopcion") or 0)
        return int(x["anio"]) > ejercicio - 3 or (adop >= int(x["anio"]) and adop > ejercicio - 3)

    def cuenta(lista, cond):
        sel = [x for x in lista if cond(x)]
        return len(sel), len([x for x in sel if x.get("entero", True)])

    m3, m3e = cuenta(des, menor3)
    resto, restoe = cuenta(des, lambda x: not menor3(x))
    d33, d33e = cuenta(des, lambda x: int(x.get("discapacidad") or 0) in (1, 2))
    dmov, dmove = cuenta(des, lambda x: int(x.get("discapacidad") or 0) == 2)
    d65, d65e = cuenta(des, lambda x: int(x.get("discapacidad") or 0) == 3)
    asc = [dict(x, entero=int(x.get("convivencia") or 1) == 1) for x in d145.get("ascendientes") or []
           if ejercicio - int(x["anio"]) >= 65 or int(x.get("discapacidad") or 0)]
    a75m, a75me = cuenta(asc, lambda x: ejercicio - int(x["anio"]) < 75)
    a75, a75e = cuenta(asc, lambda x: ejercicio - int(x["anio"]) >= 75)
    a33, a33e = cuenta(asc, lambda x: int(x.get("discapacidad") or 0) in (1, 2))
    amov, amove = cuenta(asc, lambda x: int(x.get("discapacidad") or 0) == 2)
    a65, a65e = cuenta(asc, lambda x: int(x.get("discapacidad") or 0) == 3)
    tres = "".join(("1" if x.get("entero", True) else "2") for x in des[:3]).ljust(3, "0")
    return (num(min(m3, 9), 1) + num(min(m3e, 9), 1) + num(resto, 2) + num(restoe, 2)
            + num(d33, 2) + num(d33e, 2) + num(dmov, 2) + num(dmove, 2) + num(d65, 2) + num(d65e, 2)
            + num(min(a75m, 9), 1) + num(min(a75me, 9), 1) + num(min(a75, 9), 1) + num(min(a75e, 9), 1)
            + num(min(a33, 9), 1) + num(min(a33e, 9), 1) + num(min(amov, 9), 1) + num(min(amove, 9), 1)
            + num(min(a65, 9), 1) + num(min(a65e, 9), 1) + tres)


def _datos_adicionales(r: dict) -> str:
    """Posiciones 153 a 254 (diseño de registro del 190 de 2025). Clave A: año de nacimiento, situación familiar, NIF
    del cónyuge (situación 2), discapacidad, contrato, movilidad geográfica, gastos deducibles (la Seguridad Social del
    trabajador), pensión compensatoria, anualidades, descendientes, ascendientes y préstamo de vivienda (P13B, con los
    datos del modelo 145 de la ficha)."""
    if r.get("clave") != "A":
        return "0" * 4 + "0" + " " * 9 + "0" * 88
    d145 = r.get("d145") or {}
    situacion = int(r.get("situacion") or 3)
    conyuge = nif9(d145["nif_conyuge"]) if situacion == 2 and d145.get("nif_conyuge") else " " * 9

    def cent(clave):
        return int(round(float(d145.get(clave) or 0) * 100))

    return (num(int(r.get("anio_nacimiento") or 0), 4) + str(situacion) + conyuge
            + str(int(d145.get("discapacidad") or 0)) + str(r.get("contrato") or 1) + "0"
            + ("1" if d145.get("movilidad") else "0") + "0" * 13 + num(int(r.get("gastos") or 0), 13)
            + num(cent("pension_compensatoria"), 13) + num(cent("anualidades"), 13)
            + _familia(d145, int(r.get("ejercicio") or 0)) + ("1" if d145.get("vivienda") else "0"))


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
              + _datos_adicionales(r)
              + " " + "0" * 26 + " " + "0" * 39 + "0" + "0" * 65 + "0" + "0" + "0" * 5 + " " * 106)
        lineas.append(_comprobar_largo(t2, 500, "190 registro 2"))
    return "\r\n".join(lineas) + "\r\n"
