"""Resumen anual de datos para la renta de una persona física (P15).

CerenGEST no presenta la renta ni la calcula: reúne en una página lo que la persona (o su asesoría) necesita para
rellenarla. Sale de la contabilidad de su entidad, de la imputación que publicó la comunidad y, si lleva la economía
personal, de los ingresos personales que ha marcado con su tratamiento.

P25: suma lo de todos sus vínculos, cada cosa con su origen: lo de actividad (de cada comunidad) y los intereses,
dividendos y ventas que le atribuye cada pareja o familia (capital mobiliario y ganancias o pérdidas).
"""

from __future__ import annotations

import json

from . import imputaciones, inversiones, limites
from . import operaciones as op
from .modelos import modelo_130
from .terceros import DatoInvalido

# Gastos de la persona que la renta pide aparte (cuenta → cómo se llama aquí)
GASTOS_DEL_TITULAR = {"6421": "Mutualidad o cuota de autónomos", "6294": "Colegio profesional",
                      "6251": "Seguro de responsabilidad civil"}


def _pagos_fraccionados(con, ejercicio: int) -> list[dict]:
    """Los 130 presentados del ejercicio con lo ingresado en cada uno."""
    filas = []
    for p in con.execute("SELECT periodo, datos, justificante, presentado_en FROM presentaciones WHERE modelo = '130'"
                         " AND ejercicio = ? AND estado = 'presentado' ORDER BY periodo", (ejercicio,)):
        casillas = json.loads(p["datos"])["casillas"]
        resultado = int(casillas.get("19", casillas.get("resultado", 0)) or 0)
        filas.append({"periodo": p["periodo"], "ingresado": max(resultado, 0), "justificante": p["justificante"],
                      "presentado_en": p["presentado_en"]})
    return filas


def resumen(con, ejercicio: int) -> dict:
    if not op.es_persona(con):
        raise DatoInvalido("El resumen para la renta es de la entidad de cada persona.")
    ejercicio = int(ejercicio)
    desde, hasta = f"{ejercicio}-01-01", f"{ejercicio}-12-31"
    # La imputación del año completo; si la comunidad aún no la ha publicado, la del último trimestre traído
    periodo_imputacion = next((p for p in ("0A", "4T", "3T", "2T", "1T")
                               if imputaciones.del_periodo(con, ejercicio, p)["n"]), "0A")
    a = modelo_130.actividad(con, ejercicio, hasta, periodo=periodo_imputacion, con_ligados=True)
    propia, lig, imputado = a["propia"], a["ligados"], a["imputado"]
    del_titular = [{"cuenta": cuenta, "nombre": nombre, "importe": op._movimiento(con, [cuenta], desde, hasta)}
                   for cuenta, nombre in GASTOS_DEL_TITULAR.items()]
    # La actividad propia sin lo ligado a la comunidad, que resta del rendimiento atribuido
    gastos_propios = propia["gastos"] - lig["apuntados"] + lig["vivienda_propia"]
    atribuido_previo = imputado["ingresos"] - imputado["gastos"]
    minoran = lig["apuntados"] + lig["vivienda_comunidad"]
    pagos = _pagos_fraccionados(con, ejercicio)
    avisos = []
    if imputaciones.vinculos(con, "socio") and periodo_imputacion != "0A":
        if imputado["n"]:
            avisos.append(f"La comunidad aún no ha publicado la imputación del año completo: se usa la de "
                          f"{imputaciones.NOMBRE_PERIODO[periodo_imputacion].lower()}, que puede no ser la definitiva.")
        else:
            avisos.append("No has traído ninguna imputación de la comunidad de este año.")
    if any(not f["datos"].get("ejercicio_cerrado") for f in imputado["filas"]):
        avisos.append("La comunidad no tenía cerrado el ejercicio al publicar: sus cifras pueden cambiar.")
    if a["dj_sin_tope"] > a["tope"]:
        avisos.append(f"Los gastos de difícil justificación pasan del máximo anual ({limites.euros(a['tope'])} €): "
                      "se aplica el máximo una sola vez, entre tu actividad y la comunidad.")
    if any(g["importe"] for g in del_titular if g["cuenta"] == "6421"):
        avisos.append("La mutualidad o la cuota de autónomos tiene su propio límite deducible cada año: confírmalo "
                      "con la asesoría (CerenGEST no lo aplica).")
    from . import economia_fiscal

    de_otras = de_parejas_y_familias(con, ejercicio)
    if inversiones.ganancias_del_anio(con, ejercicio)["planes_pensiones"]:
        avisos.append("Lo aportado a planes de pensiones reduce la base imponible con sus propios límites: "
                      "confírmalo con la asesoría (CerenGEST no los aplica).")
    if de_otras:
        avisos.append("Cómo se reparten en la renta los intereses y dividendos de una cuenta común de una pareja o "
                      "familia está pendiente de confirmar con la asesoría.")
    return {
        "ejercicio": ejercicio, "periodo_imputacion": periodo_imputacion, "avisos": avisos,
        "propia": {"ingresos": propia["ingresos"], "apartados": [x for x in propia["apartados"] if x[1]],
                   "gastos_apuntados": propia["gastos"] - lig["apuntados"], "vivienda": lig["vivienda_propia"],
                   "gastos": gastos_propios, "previo": propia["ingresos"] - gastos_propios,
                   "dificil_justificacion": a["dj_propia"], "retenciones": propia["retenciones"],
                   "del_titular": [g for g in del_titular if g["importe"]],
                   "otros_ingresos": propia["otros_ingresos"]},
        "atribuido": {"filas": imputado["filas"], "ingresos": imputado["ingresos"], "gastos": imputado["gastos"],
                      "previo": atribuido_previo, "ligados_apuntados": lig["apuntados"],
                      "vivienda": lig["vivienda_comunidad"], "minoran": minoran,
                      "previo_neto": atribuido_previo - minoran,
                      "dificil_justificacion": a["dj_comunidad"], "retenciones": imputado["retenciones"],
                      "pagos_a_cuenta": imputado["pagos_a_cuenta"]},
        "dificil_justificacion": {"sin_tope": a["dj_sin_tope"], "tope": a["tope"], "aplicada": a["dj"]},
        "rendimiento": a["ingresos"] - a["gastos"],
        "retenciones": a["retenciones"],
        "pagos_fraccionados": pagos, "total_fraccionado": sum(p["ingresado"] for p in pagos),
        "personales": economia_fiscal.para_la_renta(con, ejercicio),
        "de_otras": de_otras,
        "inversiones": inversiones.ganancias_del_anio(con, ejercicio),
        "capital_total": {c: sum(int(f[c]) for f in de_otras) for c in ("integro", "retenciones", "ganancias",
                                                                          "perdidas")},
    }


def de_parejas_y_familias(con, ejercicio: int) -> list[dict]:
    """Lo que atribuye a la persona cada pareja o familia vinculada en el año, con su origen (P25)."""
    salida = []
    for f in imputaciones.recibidas(con, int(ejercicio), tipo="capital_mobiliario"):
        d = f["datos"]
        salida.append({"de": f["comunidad"], "identificador": d["comunidad"]["nif"], "participacion": d["participacion"],
                       "integro": int(d.get("integro") or 0), "retenciones": int(d.get("retenciones") or 0),
                       "ganancias": int(d.get("ganancias") or 0), "perdidas": int(d.get("perdidas") or 0),
                       "publicada_en": f["publicada_en"]})
    return salida
