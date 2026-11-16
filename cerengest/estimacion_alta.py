"""Estimación alta de horas de un encargo de edificación, por superficie, PEM y tipología.

    horas base = k × (a × S^e + b × (PEM / 1.000)^e + c)
    horas al 100 % = horas base × (1 + Σ complejidad) × (1 + Σ rendimiento + distancia) × coeficiente

- S = superficie total (m²); PEM en euros; k = coeficiente de la tipología.
- Complejidad y rendimiento: cada factor suma su incremento según el nivel elegido.
- Distancia: incremento según los km de ida a la obra.
- Coeficiente propio del estudio (fijo, no se cambia desde la aplicación).
- Las horas se reparten en fases (estudios previos, básico, ejecución, dirección, liquidación…);
  cada fase tiene un mínimo de 4 h. Solo cuentan las fases que entran en el encargo.

Todos los datos están en el programa: no dependen de ningún archivo externo.
"""

from __future__ import annotations

import math
from decimal import Decimal

D = Decimal
CERO = D(0)
COEFICIENTE = D("1.02116675")
_A, _B, _C, _E = D("3.64243385"), D("4.20245448"), D("29.26160007"), 0.88
MINIMO_FASE = D(4)

# Coeficiente k de cada tipología
TIPOLOGIAS: dict[str, Decimal] = {
    "Unifamiliar aislada": D(1),
    "Unifamiliar en hilera < 10 viviendas": D("0.810127"),
    "Unifamiliar en hilera 10-25 viviendas": D("0.772152"),
    "Unifamiliar en hilera > 25 viviendas": D("0.727848"),
    "Garaje en vivienda unifamiliar": D("0.379747"),
    "Almacenes y trasteros en vivienda unifamiliar": D("0.335443"),
    "Plurifamiliar bloque aislado < 16 viviendas": D("0.683547"),
    "Plurifamiliar bloque aislado 16-40 viviendas": D("0.626585"),
    "Plurifamiliar bloque aislado > 40 viviendas": D("0.57595"),
    "Plurifamiliar manzana cerrada < 16 viviendas": D("0.632912"),
    "Plurifamiliar manzana cerrada 16-40 viviendas": D("0.588608"),
    "Plurifamiliar manzana cerrada > 40 viviendas": D("0.537975"),
    "Garaje en vivienda plurifamiliar": D("0.316456"),
    "Almacenes y trasteros en vivienda plurifamiliar": D("0.28481"),
    "Instalaciones y otros en vivienda plurifamiliar": D("0.291139"),
    "Oficinas sin decoración ni instalaciones": D("0.455696"),
    "Locales diáfanos en estructura, sin acabados": D("0.221519"),
}

# Factor → (grupo, {nivel: incremento}); el primer nivel de cada uno es el de partida (0)
FACTORES: dict[str, tuple[str, dict[str, Decimal]]] = {
    "Formal": ("complejidad", {"Básica": CERO, "Media": D("0.016202"), "Alta": D("0.03456")}),
    "Funcional": ("complejidad", {"Básica": CERO, "Media": D("0.016202"), "Alta": D("0.048605")}),
    "Topográfica": ("complejidad", {"Plana": CERO, "Desniveles mínimos": D("0.0054"),
                                    "Desniveles acusados": D("0.01404"), "Accidentada": D("0.02268"),
                                    "Muy accidentada": D("0.04212")}),
    "Constructiva": ("complejidad", {"Básica": CERO, "Media": D("0.02592"), "Alta": D("0.07776"),
                                     "Singular": D("0.108")}),
    "Estructural": ("complejidad", {"Básica": CERO, "Media": D("0.016202"), "Alta": D("0.06156"),
                                    "Singular": D("0.108")}),
    "Instalaciones": ("complejidad", {"Básica": CERO, "Media": D("0.016202"), "Alta": D("0.07884")}),
    "Índice documental": ("rendimiento", {"Básico": CERO, "Exhaustivo": D("0.032")}),
    "Especificación técnica": ("rendimiento", {"Básico": CERO, "Exhaustivo": D("0.052")}),
    "Control de obra": ("rendimiento", {"Según normativa": CERO, "Exhaustivo": D("0.05")}),
}

# (desde km, incremento)
DISTANCIAS = [(D(0), CERO), (D(25), D("0.018")), (D(100), D("0.026")), (D(250), D("0.042")), (D(500), D("0.054"))]

# Fases: (nombre, parte, incluida de partida, grupo). Grupos: EP_AP, BASICO, EJECUCION, DO, LIQ
FASES = [
    ("Estudios previos y viabilidad del proyecto", D("0.035"), True, "EP_AP"),
    ("Anteproyecto", D("0.14"), True, "EP_AP"),
    ("Proyecto básico", D("0.105"), True, "BASICO"),
    ("Gestión de permiso de obra", D("0.02"), False, "BASICO"),
    ("Documentación complementaria para la administración", D("0.012"), False, "BASICO"),
    ("Proyecto de ejecución", D("0.175"), True, "EJECUCION"),
    ("Presupuesto para la contratación", D("0.03"), True, "EJECUCION"),
    ("Estudio de seguridad y salud", D("0.024"), False, "EJECUCION"),
    ("Estudio de gestión de residuos", D("0.005"), True, "EJECUCION"),
    ("Dirección de obra", D("0.14"), True, "DO"),
    ("Detalles de ejecución", D("0.035"), True, "DO"),
    ("Coordinación de seguridad y salud", D("0.025"), False, "DO"),
    ("Asistencia en la liquidación y recepción", D("0.01"), True, "LIQ"),
    ("Aprobación de documentos", D("0.015"), False, "LIQ"),
    ("Asistencia en contratos, notaría y registro", D("0.015"), False, "LIQ"),
    ("Libro del edificio", D("0.01"), True, "LIQ"),
    ("Documentación final de obra", D("0.015"), True, "LIQ"),
]
GRUPOS = ("EP_AP", "BASICO", "EJECUCION", "DO", "LIQ")


def _potencia(x: Decimal) -> Decimal:
    return D(str(math.pow(float(x), _E))) if x > 0 else CERO


def calcular(superficie: Decimal, pem: Decimal, tipologia: str, niveles: dict[str, str] | None = None,
             km_ida: Decimal = CERO, partes: dict[str, Decimal] | None = None) -> dict:
    """Horas de la estimación alta.

    `niveles`: factor → nivel elegido (los que falten, en su nivel de partida).
    `partes`: grupo de fases → parte que entra en el encargo (1 = entera, 0 = no entra).
    """
    if tipologia not in TIPOLOGIAS:
        raise ValueError(f"Tipología desconocida: {tipologia}.")
    sumas = {"complejidad": CERO, "rendimiento": CERO}
    for factor, nivel in (niveles or {}).items():
        if factor not in FACTORES or nivel not in FACTORES[factor][1]:
            raise ValueError(f"Nivel «{nivel}» no válido para el factor {factor}.")
        grupo, opciones = FACTORES[factor]
        sumas[grupo] += opciones[nivel]
    base = TIPOLOGIAS[tipologia] * (_A * _potencia(superficie) + _B * _potencia(pem / 1000) + _C)
    distancia = CERO
    for desde, inc in DISTANCIAS:
        if km_ida >= desde:
            distancia = inc
    h100 = base * (1 + sumas["complejidad"]) * (1 + sumas["rendimiento"] + distancia) * COEFICIENTE
    partes = partes or {}
    fases = []
    for nombre, pct, incluir, grupo in FASES:
        parte = partes.get(grupo, D(1))
        horas = max(MINIMO_FASE, h100 * pct) * parte if (incluir and parte) else CERO
        fases.append({"nombre": nombre, "pct": pct, "incluir": incluir, "grupo": grupo, "horas": horas})
    total = sum((f["horas"] for f in fases), CERO)
    por_grupo = {g: sum((f["horas"] for f in fases if f["grupo"] == g), CERO) for g in GRUPOS}
    return {"k": TIPOLOGIAS[tipologia], "horas_base": base, "incremento_distancia": distancia, "horas_100": h100,
            "fases": fases, "total": total, "por_grupo": por_grupo}
