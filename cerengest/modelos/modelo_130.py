"""Modelo 130: pago fraccionado del IRPF de una persona física en estimación directa (P15).

Se prepara en la entidad de la persona, con su actividad propia y con lo que le atribuye la comunidad (la imputación
traída, `imputaciones.del_periodo`). Todo va acumulado del 1 de enero al final del trimestre.

Casillas según las instrucciones del modelo en la sede de la AEAT (leídas el 23/11/2026; página del 11/09/2026):

- 01 ingresos y 02 gastos acumulados; en la modalidad simplificada la 02 incluye los gastos de difícil justificación.
  El tope anual de esos gastos es uno solo para todas las actividades de la persona: aquí se suman los de la
  actividad propia y los que vienen de la comunidad y se aplica el tope una vez.
- 03 = 01 − 02 · 04 = porcentaje del pago fraccionado sobre la 03 positiva · 05 = lo positivo de la 07 de los
  trimestres anteriores menos su 16 · 06 retenciones acumuladas · 07 = 04 − 05 − 06.
- 12 = la 07 (más la 11, de actividades agrícolas, que aquí no hay); si sale negativa, cero · 13 minoración según el
  rendimiento neto del año anterior · 14 = 12 − 13 · 15 resultados negativos de la 19 de trimestres anteriores, sin
  pasar de la 14 · 16 deducción por el préstamo de la vivienda habitual (la escribe la persona) · 17 = 14 − 15 − 16 ·
  18 lo ya ingresado, en una complementaria · 19 = 17 − 18.

Fichero para importar en el formulario de la sede: diseño de registro DR130e15v12.xls (versión 1.2, Orden
HAP/258/2015, «ejercicios 2019 y siguientes, actualizado marzo 2019»; leído el 24/11/2026). Una página de 600
posiciones, <T13001000>, entre la cabecera <AUX> común y el cierre </T1300AAAAPP0000>. El declarante va en dos
campos (apellidos, 60; nombre, 20): CerenGEST escribe el nombre de la entidad entero en el de los apellidos, así que
en «Datos del estudio» tiene que ir como «Apellido1 Apellido2 Nombre».
"""

from __future__ import annotations

import json
import re

from .. import limites
from .. import operaciones as op
from ..bd import ahora, id_fijo, transaccion
from ..terceros import DatoInvalido
from .comun import (PERIODOS, Borrador, _avisos_trimestre, _cabecera, _cierre, _comprobar_largo, _identificacion, an,
                    num, sn)
from .modelo_184 import rendimiento_fiscal

CUENTA_PAGO = "4732"       # Pagos fraccionados del IRPF (no es la 473 de las retenciones soportadas)
DATO_RENDIMIENTO_ANTERIOR = "rendimiento_anterior"     # del año anterior: para la minoración de la casilla 13
DATO_VIVIENDA = "16"
_SIN_ACTIVIDAD = "No hay ingresos, gastos ni imputación de la comunidad en lo que va de año."


# --- Lo que la persona escribe a mano ----------------------------------------------------------------------------------

def dato(con, ejercicio: int, periodo: str, casilla: str) -> int | None:
    fila = con.execute("SELECT importe_cent FROM modelo_datos WHERE modelo = '130' AND ejercicio = ? AND periodo = ?"
                       " AND casilla = ?", (int(ejercicio), periodo, casilla)).fetchone()
    return fila[0] if fila else None


def guardar_dato(con, ejercicio: int, periodo: str, casilla: str, importe_cent: int | None) -> None:
    """Guarda (o quita, con None) un dato escrito a mano. La fila tiene id fijo: dos equipos no la duplican."""
    if casilla not in (DATO_RENDIMIENTO_ANTERIOR, DATO_VIVIENDA):
        raise DatoInvalido("Esa casilla no se escribe a mano.")
    if periodo not in (*PERIODOS, "0A"):
        raise DatoInvalido("Periodo no válido.")
    if importe_cent is not None and casilla == DATO_VIVIENDA and importe_cent < 0:
        raise DatoInvalido("La deducción por vivienda no puede ser negativa.", campo="vivienda")
    id_d = id_fijo("modelo_datos", "130", int(ejercicio), periodo, casilla)
    with transaccion(con):
        if importe_cent is None:
            con.execute("DELETE FROM modelo_datos WHERE id = ?", (id_d,))
        else:
            con.execute("INSERT INTO modelo_datos (id, modelo, ejercicio, periodo, casilla, importe_cent, modificado)"
                        " VALUES (?, '130', ?, ?, ?, ?, ?) ON CONFLICT(id) DO UPDATE SET"
                        " importe_cent = excluded.importe_cent, modificado = excluded.modificado",
                        (id_d, int(ejercicio), periodo, casilla, int(importe_cent), ahora()))


# --- De dónde salen las cifras -------------------------------------------------------------------------------------------

def ligados(con, desde: str, hasta: str) -> dict:
    """Gastos propios de la persona ligados a la comunidad: los apuntados con esa marca (colegio, responsabilidad
    civil...) y la parte de la vivienda afecta que es para la comunidad. Y la parte de la vivienda de su actividad."""
    filas = con.execute(
        """SELECT o.datos, SUM(ap.debe_cent - ap.haber_cent) AS coste FROM operaciones o
           JOIN apuntes ap ON ap.asiento_id = o.asiento_id
           WHERE o.estado = 'activa' AND o.fecha BETWEEN ? AND ? AND ap.cuenta LIKE '6%'
             AND COALESCE(json_extract(o.datos, '$.ligado_comunidad'), '') <> '' GROUP BY o.id""",
        (desde, hasta)).fetchall()
    apuntados = sum(f["coste"] - int(json.loads(f["datos"]).get("importe_no_deducible") or 0) for f in filas)
    v = con.execute("SELECT COALESCE(SUM(deducible_cent), 0), COALESCE(SUM(deducible_comunidad_cent), 0)"
                    " FROM gastos_vivienda WHERE estado = 'activo' AND fecha BETWEEN ? AND ?", (desde, hasta)).fetchone()
    return {"apuntados": apuntados, "vivienda_propia": v[0] - v[1], "vivienda_comunidad": v[1]}


def actividad(con, ejercicio: int, hasta: str, periodo: str | None = None,
              con_ligados: bool | None = None) -> dict:
    """Lo fiscal de la persona del 1 de enero a `hasta`: su actividad, lo ligado a la comunidad, la imputación y
    los gastos de difícil justificación con un solo tope. Lo usan el 130 y el resumen para la renta, que pide la
    imputación del año completo (`periodo`) y cuenta siempre lo ligado a la comunidad (`con_ligados`)."""
    from .. import imputaciones, persona

    desde = f"{ejercicio}-01-01"
    r = rendimiento_fiscal(con, desde, hasta)
    lig = ligados(con, desde, hasta)
    en_130 = persona.activo(con, "ligados_en_130") if con_ligados is None else con_ligados
    periodo = periodo or _periodo_de(hasta)
    imputado = imputaciones.del_periodo(con, ejercicio, periodo)
    # Gastos propios: los de las cuentas, más la vivienda de su actividad (no pasa por las cuentas). Lo ligado a la
    # comunidad cuenta o no según la opción de la persona (pendiente de la asesoría).
    gastos = r["gastos"] + lig["vivienda_propia"]
    gastos += lig["vivienda_comunidad"] if en_130 else -lig["apuntados"]
    previo = r["ingresos"] - gastos
    lim = limites.del_anio(ejercicio)
    dj_propia = 0
    if persona.activo(con, "simplificada"):
        dj_propia = op._r(op.D(max(previo, 0)) * lim.dificil_justificacion_pct / 100)
    dj_sin_tope = dj_propia + imputado["dificil_justificacion"]
    dj = min(dj_sin_tope, lim.dificil_justificacion_maximo_cent)
    return {"desde": desde, "hasta": hasta, "periodo": periodo, "propia": r, "ligados": lig, "ligados_en_130": en_130,
            "gastos_propios": gastos, "previo_propio": previo, "imputado": imputado,
            "dj_propia": dj_propia, "dj_comunidad": imputado["dificil_justificacion"], "dj_sin_tope": dj_sin_tope,
            "dj": dj, "tope": lim.dificil_justificacion_maximo_cent,
            "ingresos": r["ingresos"] + imputado["ingresos"],
            "gastos": gastos + imputado["gastos"] + dj,
            "retenciones": r["retenciones"] + imputado["retenciones"]}


def _periodo_de(hasta: str) -> str:
    return {"03": "1T", "06": "2T", "09": "3T", "12": "4T"}[hasta[5:7]]


def _minoracion(lim, rendimiento_anterior: int | None) -> int:
    """Casilla 13: según el rendimiento neto del año anterior (tabla del archivo de límites); sin dato, nada."""
    if rendimiento_anterior is None:
        return 0
    for hasta_cent, importe_cent in lim.pago_fraccionado_minoracion:
        if rendimiento_anterior <= hasta_cent:
            return importe_cent
    return 0


def _presentado(con, ejercicio: int, periodo: str) -> dict | None:
    """Casillas del 130 presentado de ese trimestre (lo que de verdad se declaró), si lo hay."""
    p = con.execute("SELECT datos FROM presentaciones WHERE modelo = '130' AND ejercicio = ? AND periodo = ?"
                    " AND estado = 'presentado' ORDER BY autorizado_en DESC LIMIT 1", (ejercicio, periodo)).fetchone()
    if p is None:
        return None
    d = json.loads(p["datos"])
    if d.get("anterior"):          # presentado fuera de CerenGEST: solo se sabe el resultado
        resultado = int(d["casillas"].get("resultado") or 0)
        return {"07": max(resultado, 0), "15": 0, "16": 0, "19": resultado}
    return d["casillas"]


def calculo(con, ejercicio: int, periodo: str) -> dict:
    """Las casillas del 130 de ese trimestre y de dónde sale cada una."""
    ejercicio = int(ejercicio)
    if periodo not in PERIODOS:
        raise DatoInvalido("Periodo no válido.")
    _, hasta = op.trimestre_fechas(f"{ejercicio}-{periodo}")
    a = actividad(con, ejercicio, hasta)
    lim = limites.del_anio(ejercicio)
    c = {"01": a["ingresos"], "02": a["gastos"]}
    c["03"] = c["01"] - c["02"]
    c["04"] = op._r(op.D(max(c["03"], 0)) * lim.pago_fraccionado_pct / 100)
    anteriores = []
    for q in PERIODOS[:PERIODOS.index(periodo)]:
        anteriores.append(_presentado(con, ejercicio, q) or calculo(con, ejercicio, q)["casillas"])
    c["05"] = sum(max(int(x.get("07") or 0), 0) for x in anteriores) - sum(int(x.get("16") or 0) for x in anteriores)
    c["06"] = a["retenciones"]
    c["07"] = c["04"] - c["05"] - c["06"]
    c["12"] = max(c["07"], 0)
    rendimiento_anterior = dato(con, ejercicio, "0A", DATO_RENDIMIENTO_ANTERIOR)
    c["13"] = _minoracion(lim, rendimiento_anterior)
    c["14"] = c["12"] - c["13"]
    negativos = sum(-min(int(x.get("19") or 0), 0) for x in anteriores) - sum(int(x.get("15") or 0) for x in anteriores)
    c["15"] = min(max(negativos, 0), c["14"]) if c["14"] > 0 else 0
    vivienda = dato(con, ejercicio, periodo, DATO_VIVIENDA) or 0
    c["16"] = vivienda if c["14"] > 0 else 0
    c["17"] = c["14"] - c["15"] - c["16"]
    c["18"] = 0
    c["19"] = c["17"] - c["18"]
    maximo_vivienda = min(op._r(op.D(max(c["03"], 0)) * lim.pago_fraccionado_vivienda_pct / 100),
                          lim.pago_fraccionado_vivienda_maximo_cent, max(c["14"] - c["15"], 0))
    return {"casillas": c, "actividad": a, "rendimiento_anterior": rendimiento_anterior,
            "vivienda_escrita": vivienda, "maximo_vivienda": maximo_vivienda}


def retencion_anio_anterior(con, ejercicio: int) -> dict | None:
    """Qué parte de los ingresos profesionales del año anterior llevó retención (los propios y los atribuidos).
    None si no hay ingresos de ese año en esta entidad."""
    from .. import imputaciones

    anio = int(ejercicio) - 1
    desde, hasta = f"{anio}-01-01", f"{anio}-12-31"
    propios = rendimiento_fiscal(con, desde, hasta)["ingresos"]
    propios_con = imputaciones._con_retencion(con, desde, hasta)
    imputado = imputaciones.del_periodo(con, anio, "0A")
    if not imputado["n"]:
        imputado = imputaciones.del_periodo(con, anio, "4T")
    total = propios + imputado["ingresos"]
    if total <= 0:
        return None
    con_retencion = propios_con + imputado["ingresos_con_retencion"]
    return {"anio": anio, "total": total, "con_retencion": con_retencion,
            "pct": (op.D(con_retencion) * 100 / op.D(total)).quantize(op.D("0.1"))}


# --- Borrador ------------------------------------------------------------------------------------------------------------

def _borrador_130(con, ejercicio: int, periodo: str) -> Borrador:
    from .. import imputaciones

    if not op.es_persona(con):
        raise DatoInvalido("El 130 lo presenta cada socio: se prepara en la entidad de cada persona, no en la comunidad.")
    desde, hasta = op.trimestre_fechas(f"{ejercicio}-{periodo}")
    b = Borrador("130", ejercicio, periodo, "Pago fraccionado del IRPF. Actividades económicas en estimación directa",
                 desde, hasta, "",
                 presentacion="Sede de la AEAT → Modelo 130 → formulario: importa el fichero (o copia las casillas), "
                              "revisa que el resultado que calcula el formulario coincide con la casilla 19 y, si "
                              "coincide, firma y envía. Tu nombre va como en Datos del estudio: «Apellido1 Apellido2 "
                              "Nombre».")
    _identificacion(con, b)
    calc = calculo(con, ejercicio, periodo)
    c, a = calc["casillas"], calc["actividad"]
    lim = limites.del_anio(ejercicio)
    b.casillas = c
    if not (a["ingresos"] or a["gastos"] or a["retenciones"]):
        b._c("aviso", _SIN_ACTIVIDAD)
    # La imputación de cada comunidad vinculada tiene que estar traída para este trimestre
    traidas = {f["vinculo_id"] for f in a["imputado"]["filas"]}
    for v in imputaciones.vinculos(con, "socio"):
        if v["id"] not in traidas:
            b._c("aviso", f"No has traído la imputación de {v['nombre']} de este trimestre: el borrador no lleva tu "
                          "parte de esa comunidad. Tráela en Modelos de impuestos → Imputación de la comunidad.")
    if a["dj_sin_tope"] > a["tope"]:
        b._c("aviso", f"Los gastos de difícil justificación suman {op._eur(a['dj_sin_tope'])} € entre tu actividad y la "
                      f"comunidad: se aplica el máximo anual, {limites.euros(a['tope'])} €, una sola vez.")
    if calc["vivienda_escrita"] and c["14"] <= 0:
        b._c("aviso", "La deducción por vivienda escrita no se aplica: la casilla 14 no es positiva.")
    elif calc["vivienda_escrita"] > calc["maximo_vivienda"]:
        b._c("error", f"La deducción por vivienda (casilla 16) no puede pasar de {op._eur(calc['maximo_vivienda'])} € "
                      "en este trimestre.")
    if calc["rendimiento_anterior"] is None:
        b._c("aviso", "Si tu rendimiento neto de actividades del año anterior no pasó de "
                      f"{limites.euros(lim.pago_fraccionado_minoracion[-1][0])} €, escríbelo abajo: da derecho a una "
                      "minoración (casilla 13).")
    ret = retencion_anio_anterior(con, ejercicio)
    if ret and ret["pct"] >= lim.pago_fraccionado_sin_obligacion_pct:
        b._c("aviso", f"En {ret['anio']}, el {limites.pct(ret['pct'])} % de tus ingresos profesionales llevó retención "
                      f"(con los datos de esta entidad). Con el {limites.pct(lim.pago_fraccionado_sin_obligacion_pct)} % "
                      "o más, un profesional no está obligado a presentar el 130. Compruébalo y decide tú.")
    _avisos_trimestre(con, b)
    if c["19"] > 0:
        b.tipos_declaracion = [("U", "Domiciliar el pago"), ("I", "Ingreso")]
    elif c["19"] < 0 and periodo != "4T":
        b.tipos_declaracion = [("B", "A deducir en los trimestres siguientes")]
    else:
        b.tipos_declaracion = [("N", "Negativa")]
    propia, imputado, lig = a["propia"], a["imputado"], a["ligados"]
    origen = [("", "Tu actividad: ingresos", propia["ingresos"]),
              ("", "Tu actividad: gastos deducibles apuntados", propia["gastos"])]
    if lig["vivienda_propia"]:
        origen.append(("", "Vivienda afecta, parte de tu actividad", lig["vivienda_propia"]))
    if lig["apuntados"] or lig["vivienda_comunidad"]:
        if a["ligados_en_130"]:
            texto = "Gastos tuyos ligados a la comunidad (ya en los apuntados) y su parte de la vivienda"
        else:
            texto = "Gastos tuyos ligados a la comunidad: no cuentan en el 130 (opción de la persona)"
        origen.append(("", texto, lig["apuntados"] + lig["vivienda_comunidad"]))
    for f in imputado["filas"]:
        d = f["datos"]
        origen += [("", f"{f['comunidad']}: ingresos atribuidos", d["ingresos"]),
                   ("", f"{f['comunidad']}: gastos atribuidos", d["gastos"]),
                   ("", f"{f['comunidad']}: retenciones atribuidas", d["retenciones"])]
    origen += [("", "Gastos de difícil justificación de tu actividad", a["dj_propia"]),
               ("", "Gastos de difícil justificación que vienen de la comunidad", a["dj_comunidad"]),
               ("", f"Gastos de difícil justificación aplicados (máximo {limites.euros(a['tope'])} € al año)", a["dj"]),
               ("", "Retenciones de tus propias facturas", propia["retenciones"])]
    b.secciones = [
        {"titulo": "I. Actividades económicas en estimación directa (acumulado desde el 1 de enero)", "filas": [
            ("01", "Ingresos computables", c["01"]),
            ("02", "Gastos fiscalmente deducibles", c["02"]),
            ("03", "Rendimiento neto", c["03"]),
            ("04", f"{limites.pct(lim.pago_fraccionado_pct)} % de la casilla 03", c["04"]),
            ("05", "A deducir: de los trimestres anteriores", c["05"]),
            ("06", "A deducir: retenciones e ingresos a cuenta soportados", c["06"]),
            ("07", "Pago fraccionado previo del trimestre", c["07"])]},
        {"titulo": "III. Total liquidación", "filas": [
            ("12", "Suma de pagos fraccionados previos del trimestre", c["12"]),
            ("13", "Minoración por rendimientos netos bajos del año anterior", c["13"]),
            ("14", "Diferencia", c["14"]),
            ("15", "A deducir: resultados negativos de trimestres anteriores", c["15"]),
            ("16", "A deducir: pagos del préstamo de la vivienda habitual", c["16"]),
            ("17", "Total", c["17"]),
            ("18", "A deducir: resultado de las anteriores autoliquidaciones de este periodo", c["18"]),
            ("19", "Resultado de la autoliquidación", c["19"])]},
        {"titulo": "De dónde sale", "filas": origen},
    ]
    return b


# --- Fichero (DR130e15v12, versión 1.2) ----------------------------------------------------------------------------------

# Casillas de la página 1, en su orden. Las de «N» admiten signo (una N delante si son negativas); las demás, no.
CASILLAS_FICHERO = ("01", "02", "03", "04", "05", "06", "07", "08", "09", "10", "11", "12", "13", "14", "15", "16",
                    "17", "18", "19")
CON_SIGNO = ("03", "07", "11", "14", "17", "19")


def _fichero_130(d: dict) -> str:
    c, ej, per, ident = d["casillas"], d["ejercicio"], d["periodo"], d["identificacion"]
    p = "<T13001000>" + " " + d["opciones"]["tipo"] + an(ident["nif"], 9) + an(ident["nombre"], 60) + " " * 20
    p += str(ej) + per
    for k in CASILLAS_FICHERO:
        valor = int(c.get(k) or 0)
        p += sn(valor, 17) if k in CON_SIGNO else num(valor, 17)
    iban = re.sub(r"\s", "", d["opciones"].get("iban") or "").upper() if d["opciones"]["tipo"] == "U" else ""
    rect = d.get("rectificativa") or {}
    p += ("X" if rect else " ") + an(rect.get("justificante", ""), 13) + iban.ljust(34)[:34]
    p += " " * 96 + " " * 13 + "</T13001000>"
    _comprobar_largo(p, 600, "130 página 1")
    return _cabecera("130", ej, per, ident["nif"]) + p + _cierre("130", ej, per)
