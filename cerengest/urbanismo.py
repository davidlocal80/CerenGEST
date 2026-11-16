"""Estimación de horas de los encargos de urbanismo: 22 documentos en tres grupos
(instrumentos de ordenación, de ejecución y otros).

Para cada documento:

    H(x) = curva por tramos de la magnitud principal x (hectáreas, miles de habitantes, miles de m²
           o edificios): lineal (a·x), potencial (a·x^b) o, en urbanización, x·(A − B·ln x)
    horas = (H × (1 + nº de documentos opcionales × incremento) + horas por unidad × unidades)
            × factor (si se marca su casilla) × suma de las fases × innovación

Fases (iguales en todos): metodología y diagnóstico 10 %, avance 40 %, documento para aprobación
inicial 35 %, informe de alegaciones 5 %, documento para aprobación provisional 10 %. Quitar una
fase quita su parte. Innovación: nueva redacción 100 %, revisión 50 %, modificación 25 % (editable).
Al final se aplica un coeficiente propio del estudio (fijo, no se cambia desde la aplicación).
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from decimal import Decimal

D = Decimal
COEFICIENTE = D("0.917266645")

FASES_DEFECTO: dict[str, Decimal] = {
    "Metodología y diagnóstico": D("0.10"), "Avance": D("0.40"), "Documento para aprobación inicial": D("0.35"),
    "Informe técnico de alegaciones": D("0.05"), "Documento para aprobación provisional": D("0.10"),
}
INNOVACION: dict[str, Decimal] = {"Nueva redacción": D(1), "Revisión": D("0.50"), "Modificación": D("0.25")}

HA, HABITANTES, MILES_M2 = "Superficie del ámbito (ha)", "Habitantes (miles)", "Superficie del ámbito (miles de m²)"
PROPIETARIOS = ("Propietarios afectados", D(5))
NO_RESIDENCIAL = ("Uso no residencial", D("0.8"))
TOPOGRAFIA = ("Especial complejidad topográfica", D("1.1"))
NIVEL_1 = ("Municipio de nivel 1 (Anexo D.88/2025)", D("1.1"))
EDIFICACIONES = ("Edificaciones existentes", D("1.15"))

# Documentación opcional de cada documento
_PDATU = ("Memoria PDATUs", "Definición ámbito PDATUs", "Bases para la ordenación PDATUs",
          "Bases para la ejecución PDATUs", "Delimitación y bases para ejecución de nuevos elementos estructurantes",
          "Delimitación y bases de desarrollo de ATUs")
_ESTUDIOS = ("Estudio de inundabilidad", "Estudio arqueológico", "Estudio paisajístico", "Estudio lumínico",
             "Estudio de tráfico", "Estudio de servidumbres aeronáuticas")
_ATU = ("Memoria de sostenibilidad económica (ATUs)", "Memoria de viabilidad económica (ATUs)")
_GESTION = ("Relación de propietarios y ocupantes legales", "Memoria de gestión y ejecución")
_EIS = "Evaluación de impacto en la salud (EIS)"
_DAE = "Documento ambiental estratégico (EAE simplificada)"
_OPC_GENERAL = _PDATU + _ESTUDIOS
_OPC_BASICO = _ATU + _PDATU + _GESTION + _ESTUDIOS
_OPC_REFORMA = (_DAE, _EIS, "Estudio de inundabilidad", "Estudio acústico", "Estudio arqueológico",
                "Estudio paisajístico", "Estudio lumínico", "Estudio de tráfico", "Estudio de servidumbres aeronáuticas")
_OPC_URBANIZACION = ("Estudio de impacto ambiental", "Calificación ambiental con evaluación de impacto ambiental simplificada",
                     "Calificación ambiental sin evaluación de impacto ambiental simplificada")

# Tramos de la curva: (límite superior o None, límite incluido, forma, a, b)
#   forma "lin": a·x · "pot": a·x^b · "log": x·(a − b·ln x)
Tramo = tuple


@dataclass(frozen=True)
class Documento:
    nombre: str
    grupo: str
    magnitud: str                                  # qué es x
    tramos: tuple[Tramo, ...]
    extra: tuple[str, Decimal] | None = None       # dato que suma horas por unidad
    factor: tuple[str, Decimal] | None = None      # casilla que multiplica
    opcionales: tuple[str, ...] = ()
    incremento_opcional: Decimal = D(0)            # parte de H que suma cada documento opcional


def _pot(limite, incluido, a, b):
    return (limite, incluido, "pot", D(a), D(b))


def _lin(limite, incluido, a):
    return (limite, incluido, "lin", D(a), D(1))


ORDENACION, EJECUCION, OTROS = "Instrumentos de ordenación", "Instrumentos de ejecución", "Otros documentos"

DOCUMENTOS: dict[str, Documento] = {
    "URB_PLAN_GENERAL": Documento(
        "Plan general de ordenación urbanística municipal", ORDENACION, HABITANTES,
        (_lin(1, False, "647.9704"), _pot(None, True, "801.4771", "0.671998")),
        ("Núcleos de población", D(100)), NIVEL_1, _OPC_GENERAL, D(1) / 24),
    "URB_PLAN_INTERMUNICIPAL": Documento(
        "Plan de ordenación intermunicipal", ORDENACION, HABITANTES,
        (_pot(50, True, "907.2181", "1.055413"), _lin(None, True, "1129.6")),
        ("Municipios afectados", D(100)), NIVEL_1, _OPC_GENERAL, D(1) / 32),
    "URB_PLAN_BASICO": Documento(
        "Plan básico de ordenación municipal", ORDENACION, HABITANTES,
        (_lin(1, False, "647.9704"), _pot(None, True, "1144.9411", "0.672003")),
        ("Núcleos de población", D(100)), None, _OPC_BASICO, D(1) / 24),
    "URB_PLAN_ORDENACION_URBANA": Documento(
        "Plan de ordenación urbana", ORDENACION, HA,
        (_lin(1, False, "277.7157"), _pot(None, True, "343.4883", "0.671999")),
        ("Núcleos de población", D(100)), NIVEL_1, _OPC_BASICO, D(1) / 24),
    "URB_PLAN_PARCIAL": Documento(
        "Plan parcial de ordenación", ORDENACION, HA,
        (_lin(5, True, "132.16"), _pot(100, True, "348.7445", "0.527006"), _lin(None, True, "32.2")),
        ("Unidades de ejecución", D(1)), NO_RESIDENCIAL,
        (_EIS, "Estudio de inundabilidad", "Estudio acústico", "Estudio arqueológico", "Estudio paisajístico",
         "Estudio lumínico", "Estudio de tráfico", "Estudio de servidumbres aeronáuticas"), D(1) / 28),
    "URB_PLAN_REFORMA_INTERIOR": Documento(
        "Plan de reforma interior", ORDENACION, HA,
        (_lin(5, True, "222.0417"), _pot(100, True, "655.3751", "0.475998"), _lin(None, True, "47.71")),
        PROPIETARIOS, NO_RESIDENCIAL, _OPC_REFORMA, D(1) / 26),
    "URB_ESTUDIO_ORDENACION": Documento(
        "Estudio de ordenación", ORDENACION, HA,
        (_lin(5, True, "158.5989"), _pot(100, True, "415.3783", "0.525007"), _lin(None, True, "41.21")),
        PROPIETARIOS, NO_RESIDENCIAL, _OPC_REFORMA, D(1) / 26),
    "URB_PLAN_ESPECIAL": Documento(
        "Plan especial", ORDENACION, HA,
        (_lin(5, True, "47.6006"), _pot(100, True, "122.7589", "0.531986"), _lin(None, True, "12.67")),
        PROPIETARIOS, NO_RESIDENCIAL,
        ("Memoria económica", "Normativa urbanística") + _ATU + _GESTION
        + ("Memoria general justificativa", "Memoria descriptiva", "Fichas de elementos protegidos", _DAE, _EIS,
           "Estudio de inundabilidad", "Estudio acústico", "Estudio arqueológico", "Estudio paisajístico",
           "Estudio lumínico", "Estudio de tráfico", "Estudio de servidumbres aeronáuticas"), D(1) / 14),
    "URB_PLAN_ESPECIAL_PROTECCION": Documento(
        "Plan especial de protección", ORDENACION, HA,
        (_lin(5, True, "294.4558"), _pot(100, True, "761.2122", "0.532"), _lin(None, True, "78")),
        PROPIETARIOS, TOPOGRAFIA,
        ("Memoria económica",) + _ATU + _GESTION + (_EIS, "Estudio paisajístico", "Estudio lumínico"), D(1) / 26),
    "URB_ESTUDIO_DETALLE": Documento(
        "Estudio de detalle", ORDENACION, HA,
        (_pot(10, False, "50.4197", "0.600096"), _lin(None, True, "21")),
        PROPIETARIOS, TOPOGRAFIA,
        ("Memoria económica", "Normativa urbanística", "Estudio paisajístico", "Estudio de tráfico",
         "Estudio de servidumbres aeronáuticas"), D("0.10")),
    "URB_CATALOGO": Documento(
        "Catálogo", ORDENACION, "Edificios de uso residencial", (_lin(None, True, "30"),),
        ("Edificios de otros usos", D(15)), NIVEL_1, ("Estudio arqueológico",), D(1) / 6),
    "URB_PARCELACION": Documento(
        "Proyecto de parcelación, segregación o división", EJECUCION, HA,
        (_pot(50, True, "14.1565", "0.660033"), _lin(None, True, "2.64")), PROPIETARIOS, EDIFICACIONES),
    "URB_DELIMITACION_UE": Documento(
        "Delimitación de unidades de ejecución", EJECUCION, HA,
        (_pot(100, False, "8.6391", "0.532004"), _lin(None, True, "1.04")), PROPIETARIOS, EDIFICACIONES),
    "URB_REPARCELACION": Documento(
        "Proyecto de reparcelación", EJECUCION, HA,
        (_pot(100, False, "34.7296", "0.672001"), _lin(None, True, "6.58")), PROPIETARIOS, EDIFICACIONES),
    "URB_NORMALIZACION_FINCAS": Documento(
        "Proyecto de normalización de fincas", EJECUCION, HA,
        (_pot(100, False, "34.7296", "0.672001"), _lin(None, True, "6.58")), PROPIETARIOS, EDIFICACIONES),
    "URB_DISTRIBUCION_CARGAS": Documento(
        "Proyecto de distribución de cargas de urbanización", EJECUCION, HA,
        (_pot(100, False, "49.6137", "0.672001"), _lin(None, True, "9.4")), PROPIETARIOS, EDIFICACIONES),
    "URB_EXPROPIACION": Documento(
        "Proyecto de expropiación (tasación conjunta)", EJECUCION, HA,
        (_pot(100, False, "44.8486", "0.678014"), _lin(None, True, "9.25")), PROPIETARIOS, EDIFICACIONES),
    "URB_PROYECTO_URBANIZACION": Documento(
        "Proyecto de urbanización", EJECUCION, MILES_M2,
        ((100, False, "log", D("949.4"), D("135.7")), _lin(None, True, "250")),
        None, TOPOGRAFIA, _OPC_URBANIZACION, D("0.10")),
    "URB_OBRAS_ORDINARIAS": Documento(
        "Proyecto de obras ordinarias de urbanización", EJECUCION, MILES_M2,
        ((100, False, "log", D("949.4"), D("135.7")), _lin(None, True, "250")),
        None, TOPOGRAFIA, _OPC_URBANIZACION, D("0.10")),
    "URB_DELIMITACION_ATU": Documento(
        "Propuesta de delimitación de ATUs", OTROS, MILES_M2,
        (_lin(100, True, "6.6"), _pot(None, True, "101.8047", "0.671999")), PROPIETARIOS, NO_RESIDENCIAL),
    "URB_PLAN_ESPECIAL_ADECUACION": Documento(
        "Plan especial de adecuación ambiental y territorial", OTROS, MILES_M2,
        (_lin(1, True, "111.5055"), _pot(None, True, "152.8791", "0.616999")),
        PROPIETARIOS, TOPOGRAFIA, _ESTUDIOS, D(1) / 22),
    "URB_PROYECTO_ACTUACION": Documento(
        "Proyecto de actuación", OTROS, MILES_M2,
        (_lin(1, True, "10.1383"), _pot(None, True, "13.8975", "0.617008")),
        None, None, _ESTUDIOS, D("0.5")),
}

# Tipos de encargo que se calculan con un documento de otro nombre
EQUIVALENTES = {"URB_MODIFICACION": "URB_PLAN_GENERAL"}


def documento_de(tipo: str) -> str | None:
    """Documento de urbanismo que corresponde a un tipo de encargo (None si no hay)."""
    tipo = EQUIVALENTES.get(tipo, tipo)
    return tipo if tipo in DOCUMENTOS else None


def horas_base(documento: str, x: Decimal) -> Decimal:
    """Curva de horas de un documento según su magnitud principal."""
    if x <= 0:
        return D(0)
    for limite, incluido, forma, a, b in DOCUMENTOS[documento].tramos:
        if limite is None or x < limite or (incluido and x == limite):
            if forma == "lin":
                return a * x
            if forma == "pot":
                return a * D(str(math.pow(float(x), float(b))))
            return x * (a - b * D(str(math.log(float(x)))))
    raise AssertionError("el último tramo no tiene límite")


def horas(documento: str, x: Decimal, unidades: Decimal = D(0), opcionales: int = 0, factor: bool = False,
          fases: dict[str, Decimal] | None = None, innovacion: Decimal = D(1)) -> Decimal:
    """Horas totales de un documento de urbanismo."""
    doc = DOCUMENTOS[documento]
    total = horas_base(documento, x) * (1 + doc.incremento_opcional * opcionales)
    if doc.extra:
        total += doc.extra[1] * unidades
    if factor and doc.factor:
        total *= doc.factor[1]
    reparto = sum((fases or FASES_DEFECTO).values(), D(0))
    return total * reparto * innovacion * COEFICIENTE
