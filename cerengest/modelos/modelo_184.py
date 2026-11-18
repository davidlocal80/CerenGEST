"""Modelo 184 (atribución de rentas) y datos del 130 de cada socio."""

from __future__ import annotations

import json
import re
from decimal import ROUND_HALF_UP
from .. import operaciones as op
from .comun import Borrador, _comprobar_largo, _identificacion, _meta, an, nif9, num, texto_aeat
from .modelo_190 import _provincia, _sustitutiva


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
    from .. import ejercicios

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
    from .. import ejercicios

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
