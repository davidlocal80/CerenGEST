"""Configuración de la calculadora: ejemplo para la demo e importación desde el Excel.

`CONFIG_DEMO` sigue la estructura de HONORARIOS_2026_2.xlsx con valores de ejemplo
(los mismos supuestos de ejemplo que trae el Excel). `leer_config_excel()` lee la
configuración real de un HONORARIOS_<año>.xlsx; solo lee, no toca el archivo.
"""

from __future__ import annotations

import warnings
from pathlib import Path

from .calculadora import FACTORES_ARQ

T, I = "TECNICO", "IMPREVISTO"


def _tareas(tipo, filas):
    return [dict(tipo=tipo, bloque=b, tarea=t, horas_fijas=f, horas_unidad=u, unidad=un, nota=n, fase_arq=fa)
            for b, t, f, u, un, n, fa in filas]


CONFIG_DEMO = {
    "parametros": {
        "tarifa_modo": "MANUAL", "tarifa_manual": "50", "impuestos": "0.2", "eur_km": "0.3", "velocidad": "80",
        "viaje_pct": "1", "prima_rc": "2500", "facturacion_anual": "60000", "franquicia": "0.03", "cese": "0.02",
        "iva": "0.21", "redondeo": "10", "beneficio_coste": "0.15", "semanas_anio": "46", "externalizado_pct": "0.1",
    },
    "tipos": [
        dict(codigo="IEE_ITE", descripcion="Informe de Evaluación del Edificio / ITE (incluye CEE del edificio)",
             viajes_defecto=4, unidades="viviendas + locales", grupo_fases="TRABAJO"),
        dict(codigo="CEE_PISO", descripcion="Certificado energético de vivienda en bloque",
             viajes_defecto=1, grupo_fases="TRABAJO"),
        dict(codigo="PROYECTO_DO", descripcion="Proyecto básico + ejecución + dirección de obra",
             viajes_defecto=2, grupo_fases="EDIF"),
        dict(codigo="INFORME", descripcion="Informe técnico o pericial", viajes_defecto=2, grupo_fases="TRABAJO"),
    ],
    "plantillas": (
        _tareas("IEE_ITE", [
            (T, "Documentación previa: catastro, archivo municipal, planos", 2, 0.05, "UD", None, None),
            (T, "Visita de inspección: fachadas, cubierta, portal y viviendas", 3, 0.2, "UD",
             "Solo tiempo en el edificio; el viaje va aparte", None),
            (T, "Segunda visita: viviendas sin acceso, cubierta", 2, 0, "FIJO", None, None),
            (T, "Croquis de planta tipo y fachadas (si no hay planos)", 1, 0.2, "M2",
             "Quítala si hay planos", None),
            (T, "Estado de conservación: fichas y fotografías", 3, 0.3, "UD", None, None),
            (T, "Accesibilidad: condiciones básicas y ajustes razonables", 2, 0.1, "UD", None, None),
            (T, "Certificado energético del edificio (CE3X)", 3, 0.4, "UD", "Quítala si hay CEE vigente", None),
            (T, "Registro del certificado energético", 0.5, 0, "FIJO", None, None),
            (T, "Redacción final, revisión y declaración responsable", 2, 0.1, "UD", None, None),
            (T, "Presentación telemática y explicación a la comunidad", 1, 0.05, "UD", None, None),
            (I, "Coordinación con administrador y presidente", 2, 0.3, "UD", None, None),
            (I, "Visita extra por viviendas cerradas o cubierta", 2, 0, "FIJO", None, None),
            (I, "Esperas y tiempos muertos en visitas", 1, 0.1, "UD", None, None),
            (I, "Pedir datos de cada vivienda a los vecinos", 1, 0.2, "UD", None, None),
            (I, "Deficiencias graves: comprobaciones y aviso urgente", 3, 0, "FIJO", None, None),
            (I, "Revisión del borrador con la comunidad y cambios", 2, 0, "FIJO", None, None),
            (I, "Asistencia a la junta de propietarios", 2, 0, "FIJO", None, None),
            (I, "Requerimientos o subsanaciones del Ayuntamiento", 3, 0, "FIJO", None, None),
            (I, "Consultas posteriores de vecinos", 1, 0.1, "UD", None, None),
            (I, "Incidencias con la tramitación telemática", 1, 0, "FIJO", None, None),
        ])
        + _tareas("CEE_PISO", [
            (T, "Gestión del encargo y cita", 0.5, 0, "FIJO", None, None),
            (T, "Visita y toma de datos", 1, 0.3, "M2", None, None),
            (T, "Modelización y cálculo", 1.5, 0.2, "M2", None, None),
            (T, "Informe, firma y registro", 1, 0, "FIJO", None, None),
            (I, "Datos que faltan o segunda visita", 0.5, 0, "FIJO", None, None),
        ])
        + _tareas("PROYECTO_DO", [
            (T, "Toma de datos y levantamiento del estado actual", 3, 1, "M2", None, "EP_AP"),
            (T, "Estudio previo / anteproyecto", 6, 2, "M2", None, "EP_AP"),
            (T, "Proyecto básico", 10, 5, "M2", None, "BASICO"),
            (T, "Proyecto de ejecución (memoria, CTE, planos, detalles)", 16, 10, "M2", None, "EJECUCION"),
            (T, "Mediciones y presupuesto", 4, 2, "M2", None, "EJECUCION"),
            (T, "Estudio de seguridad y salud y gestión de residuos", 3, 0.5, "M2", None, "EJECUCION"),
            (T, "Tramitación de licencia y visado", 3, 0, "FIJO", None, "BASICO"),
            (T, "Dirección de obra: visitas (tiempo en obra)", 0, 1.5, "VISITA",
             "Los viajes de obra se suman a los viajes por defecto", "DO"),
            (T, "Dirección de obra: actas, órdenes y certificaciones", 0, 0.5, "VISITA", None, "DO"),
            (T, "Certificado final, libro del edificio y liquidación", 4, 0.5, "M2", None, "LIQ"),
            (I, "Cambios del cliente durante el proyecto", 6, 2, "M2", None, "IMPREVISTOS"),
            (I, "Requerimientos del Ayuntamiento o del Colegio", 4, 0, "FIJO", None, "IMPREVISTOS"),
            (I, "Coordinación con constructora e industriales", 0, 0.5, "VISITA", None, "IMPREVISTOS"),
            (I, "Modificados y soluciones en obra", 4, 1, "M2", None, "IMPREVISTOS"),
            (I, "Reuniones extra con cliente", 4, 0, "FIJO", None, "IMPREVISTOS"),
            (I, "Postventa e incidencias tras la obra", 3, 0, "FIJO", None, "IMPREVISTOS"),
        ])
        + _tareas("INFORME", [
            (T, "Visita y toma de datos", 2, 0, "FIJO", None, None),
            (T, "Estudio y redacción", 4, 0.5, "UD", None, None),
            (I, "Ampliaciones o aclaraciones", 1, 0, "FIJO", None, None),
        ])
    ),
    "fases": {
        "EDIF": [("Estudio previo", 0.05), ("Anteproyecto", 0.2), ("Proyecto básico", 0.15),
                 ("Proyecto de ejecución", 0.3), ("Dirección de obra", 0.25), ("Liquidación de obra", 0.05)],
        "TRABAJO": [("Aceptación del encargo (provisión de fondos)", 0.3), ("Entrega del trabajo", 0.7)],
    },
    "factores": FACTORES_ARQ,
    "subusos": {"Unifamiliar aislada": 1, "Unifamiliar en hilera < 10 viviendas": 0.810127,
                "Plurifamiliar bloque aislado < 16 viviendas": 0.683547},
    "arq_fases": [
        ("Estudios previos y viabilidad del proyecto", 0.035, True, "EP_AP"), ("Anteproyecto", 0.14, True, "EP_AP"),
        ("Proyecto básico", 0.105, True, "BASICO"), ("Gestión de permiso de obra", 0.02, False, "BASICO"),
        ("Proyecto de ejecución", 0.175, True, "EJECUCION"),
        ("Presupuesto para la contratación", 0.03, True, "EJECUCION"),
        ("Estudio de seguridad y salud", 0.024, False, "EJECUCION"),
        ("Estudio de gestión de residuos", 0.005, True, "EJECUCION"),
        ("Dirección de obra", 0.14, True, "DO"), ("Detalles de ejecución", 0.035, True, "DO"),
        ("Asistente en la liquidación y recepción", 0.01, True, "LIQ"),
        ("Elaboración del Libro del edificio", 0.01, True, "LIQ"),
        ("Documentación final de obra", 0.015, True, "LIQ"),
    ],
    "arq_distancias": [(0, "Menos de 25 km", 0), (25, "25-100 km", 0.018), (100, "100-250 km", 0.026),
                       (250, "250-500 km", 0.042), (500, "Más de 500 km", 0.054)],
    "coste_personal": [dict(grupo="Arquitecto titular", coste_anual=36000, jornada_h=1760, pct_facturable=0.65)],
    "coste_indirecto": [
        dict(concepto="Cuota de autónomos o mutualidad", importe=320, periodicidad="mensual"),
        dict(concepto="Alquiler del estudio", importe=400, periodicidad="mensual"),
        dict(concepto="Suministros", importe=120, periodicidad="mensual"),
        dict(concepto="Seguros del despacho (sin RC)", importe=300, periodicidad="anual"),
        dict(concepto="Software y equipos", importe=2500, periodicidad="anual"),
        dict(concepto="Asesoría", importe=100, periodicidad="mensual"),
        dict(concepto="Cuotas del Colegio", importe=250, periodicidad="trimestral"),
    ],
}


# --- Lectura del Excel de honorarios -------------------------------------------------------

_MAPA_PARAMETROS = {  # celda de PARAMETROS → clave
    "C5": "tarifa_modo", "C6": "tarifa_manual", "C9": "impuestos", "C10": "eur_km", "C11": "velocidad",
    "C12": "viaje_pct", "C13": "prima_rc", "C14": "facturacion_anual", "C15": "franquicia", "C16": "cese",
    "C18": "iva", "C19": "redondeo",
}


def _bloque(texto):
    t = (texto or "").upper().replace("É", "E")
    return t if t in ("TECNICO", "IMPREVISTO") else None


def leer_config_excel(ruta: Path | str) -> dict:
    """Lee parámetros, tipos, plantillas, fases, factores, ArquiCOSTES y coste hora."""
    import openpyxl

    with warnings.catch_warnings():
        warnings.simplefilter("ignore", UserWarning)
        libro = openpyxl.load_workbook(ruta, data_only=False)
    par, coste, arq = libro["PARAMETROS"], libro["COSTE HORA"], libro["ARQUICOSTES"]

    datos: dict = {"parametros": {}, "tipos": [], "plantillas": [], "fases": {}, "factores": {},
                   "subusos": {}, "arq_fases": [], "arq_distancias": [], "coste_personal": [], "coste_indirecto": []}
    for celda, clave in _MAPA_PARAMETROS.items():
        v = par[celda].value
        if v is not None and not (isinstance(v, str) and v.startswith("=")):
            datos["parametros"][clave] = str(v)
    for celda, clave in (("C32", "beneficio_coste"), ("C34", "semanas_anio"), ("C36", "externalizado_pct")):
        v = coste[celda].value
        if isinstance(v, (int, float)):
            datos["parametros"][clave] = str(v)
    for celda, clave in (("C6", "arq_a"), ("C7", "arq_b"), ("C8", "arq_c"), ("C9", "arq_e")):
        if isinstance(arq[celda].value, (int, float)):
            datos["parametros"][clave] = str(arq[celda].value)

    for fila in par.iter_rows(min_row=29, max_row=44, min_col=2, max_col=7, values_only=True):
        if fila[0]:
            datos["tipos"].append(dict(codigo=fila[0], viajes_defecto=fila[1] or 0, descripcion=fila[2] or fila[0],
                                       unidades=None if fila[3] in (None, "-") else fila[3],
                                       contraste=fila[4], grupo_fases=fila[5] or "TRABAJO"))
    for fila in par.iter_rows(min_row=48, max_row=77, min_col=2, max_col=4, values_only=True):
        if fila[0] and fila[2] and isinstance(fila[1], (int, float)):
            datos["fases"].setdefault(fila[0], []).append((fila[2], fila[1]))

    tipos = {t["codigo"] for t in datos["tipos"]}
    for fila in libro["PLANTILLAS"].iter_rows(min_row=5, max_row=400, min_col=2, max_col=9, values_only=True):
        tipo, bloque, tarea, fijas, por_ud, unidad, nota, fase = fila
        if tipo in tipos and tarea and _bloque(bloque):
            datos["plantillas"].append(dict(tipo=tipo, bloque=_bloque(bloque), tarea=tarea, horas_fijas=fijas or 0,
                                            horas_unidad=por_ud or 0, unidad=(unidad or "FIJO").upper(),
                                            nota=nota, fase_arq=fase))

    complejidad = {"Formal", "Funcional", "Topográfica", "Constructiva", "Estructural", "Instalaciones"}
    for fila in arq.iter_rows(min_row=31, max_row=58, min_col=2, max_col=4, values_only=True):
        factor, nivel, inc = fila
        if factor and nivel is not None and isinstance(inc, (int, float)):
            grupo = "complejidad" if factor in complejidad else "rendimiento"
            datos["factores"].setdefault(grupo, {}).setdefault(factor, {})[nivel] = inc
    for fila in arq.iter_rows(min_row=12, max_row=28, min_col=2, max_col=3, values_only=True):
        if fila[0] and isinstance(fila[1], (int, float)):
            datos["subusos"][fila[0]] = fila[1]
    for fila in arq.iter_rows(min_row=74, max_row=90, min_col=2, max_col=5, values_only=True):
        if fila[0] and isinstance(fila[1], (int, float)):
            datos["arq_fases"].append((fila[0], fila[1], fila[2] == "SI", fila[3]))
    for fila in arq.iter_rows(min_row=64, max_row=68, min_col=2, max_col=4, values_only=True):
        if isinstance(fila[0], (int, float)):
            datos["arq_distancias"].append((fila[0], fila[1], fila[2]))

    for fila in coste.iter_rows(min_row=6, max_row=10, min_col=2, max_col=6, values_only=True):
        if fila[0] and isinstance(fila[1], (int, float)):
            datos["coste_personal"].append(dict(grupo=fila[0], coste_anual=fila[1], jornada_h=fila[2] or 0,
                                                pct_facturable=fila[3] or 0, personas=fila[4] or 1))
    for fila in coste.iter_rows(min_row=15, max_row=25, min_col=2, max_col=4, values_only=True):
        if fila[0] and isinstance(fila[1], (int, float)):
            datos["coste_indirecto"].append(dict(concepto=fila[0], importe=fila[1],
                                                 periodicidad=(fila[2] or "anual").lower()))
    libro.close()
    return datos
