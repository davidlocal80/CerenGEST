"""Modelo 390: resumen anual del IVA."""

from __future__ import annotations

import json
from .. import operaciones as op
from .comun import Borrador, PERIODOS, _cabecera, _cierre, _identificacion, _meta, diseno, pagina, texto_aeat, vigente
from .modelo_303 import _borrador_303
from .modelo_347 import obligado_347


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
        """SELECT l.lado, l.pct, l.deducible, l.inversion, l.regimen, l.rectificacion, SUM(l.base_cent) AS base,
                  SUM(l.cuota_cent) AS cuota
           FROM iva_lineas l JOIN operaciones o ON o.id = l.operacion_id
           WHERE o.estado = 'activa' AND l.fecha BETWEEN ? AND ?
           GROUP BY l.lado, l.pct, l.deducible, l.inversion, l.regimen, l.rectificacion""", (desde, hasta)).fetchall()
    otros = no_sujetas = no_deducible = 0
    for f in filas:
        reg, pct = f["regimen"] or "interior", f["pct"]
        # facturas rectificativas (P7): modificación de bases y cuotas (29-30) y rectificación de deducciones (639-62)
        if f["rectificacion"] and f["lado"] == "repercutido":
            suma("29", f["base"])
            suma("30", f["cuota"])
            continue
        if f["rectificacion"] and f["deducible"]:
            suma("639", f["base"])
            suma("62", f["cuota"])
            continue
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
           ("547", "548"), ("551", "552"), ("27", "28"), ("29", "30")]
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
    # A03, «resto de actividades empresariales»: una comunidad de bienes se da de alta en la sección primera del IAE
    # (epígrafe 843.2, servicios técnicos de arquitectura y urbanismo) aunque en el IRPF sus rendimientos sigan
    # siendo profesionales. A05 sería la clave si el alta fuera en la sección segunda (epígrafe 411). Ver
    # docs/consultas/respuesta_aeat.md, punto 8.
    b._c("aviso", f"Clave de actividad {b.identificacion['clave_actividad']} (A03 va con un alta en la sección "
                  "primera del IAE, epígrafe 843.2): compruébala con el certificado de situación censal antes de autorizar.")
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
            ("29", "Modificación de bases y cuotas (facturas rectificativas): base", g("29", 0)),
            ("30", "… cuota", g("30", 0)),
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
            ("639", "Rectificación de deducciones (facturas rectificativas recibidas): base", g("639", 0)),
            ("62", "… cuota", g("62", 0)),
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
        21: "2", 22: "2", 23: 1 if rect else 0, 24: 0, 25: rect.get("justificante", ""), 26: ident["actividad"], 27: ident["clave_actividad"],
        28: "".join(x for x in ident["iae"] if x.isdigit()),     # «843.2» va como «8432» (cuatro posiciones), como en el 184
        44: "1" if ident["obligado_347"] else "0", 47: ident["representante_nif"], 48: ident["representante"]})
    cuerpo = p1
    for hoja in ("Pág. 2", "Pág. 2 bis", "Pág. 3", "Pág. 4", "Pág. 6", "Pág. 7"):
        cuerpo += pagina(paginas[hoja], c)
    return _cabecera("390", ej, "0A", ident["nif"]) + cuerpo + _cierre("390", ej, "0A")
