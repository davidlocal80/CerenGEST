"""Estimación de horas según la herramienta CASA - Edificación (CACOA / COACYLE).

Método deducido el 13/11/2026 a partir de unas 100 simulaciones en
https://casa3coacyle.cacoa.es (sin guardar nada en la cuenta). Reproduce sus
resultados al céntimo de hora (salvo ±0,01 por redondeos internos de la web).

    horas al 100 % = b(S) × Σ (Sᵢ × kᵢ × intervenciónᵢ) × (1 + Σ complejidad) × (1 + Σ rendimiento)

- S = superficie TOTAL del encargo (suma de todas las filas de uso).
- b(S) = horas por m² de la curva base: redondeo a 2 decimales de 2,4031 − 0,13722·ln(S).
  (1 m² → 2,40 · 100 m² → 1,77 · 500 m² → 1,55 · 1.000 m² → 1,46 · 5.000 m² → 1,23)
- kᵢ = coeficiente de la tipología (unifamiliar 1,15, plurifamiliar 1,20, hotel 5* 2,95…).
- intervención: nueva planta 1; reformas 0,25 / 0,50 / 0,75; rehabilitación 1,4 / 1,8.
- Complejidad: 6 factores, cada uno −2 % / 0 / +5 %, se suman entre sí.
  Rendimiento: 6 factores, cada uno −2 % / 0 / +3 %, se suman entre sí.
  Los dos grupos se multiplican.
- Fases (por defecto 5/20/15/30/25/5 %): las horas se reparten según su %;
  documentación = estudio previo + anteproyecto + básico + ejecución,
  dirección de obra = dirección + liquidación. Quitar una fase quita sus horas.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal

D = Decimal
_A, _B = 2.4031, 0.13722

# Coeficiente por (uso, tipología). Obtenidos a 500 m² (b = 1,55) y comprobados a 100 m².
TIPOLOGIAS: dict[str, dict[str, Decimal]] = {
    "Residencial": {"Unifamiliar": D("1.15"), "Plurifamiliar": D("1.20")},
    "Comercial": {"Local en estructura": D("0.40"), "Local terminado": D("1.10"), "Edificio comercial": D("1.30")},
    "Aparcamiento": {"Bajo rasante": D("0.65"), "Edificio de aparcamientos": D("0.70"),
                     "Al aire libre con visera": D("0.28")},
    "Naves": {"Naves sin cerrar": D("0.30"), "Naves industriales": D("0.45")},
    "Oficina": {"Oficina en otro edificio": D("1.05"), "Edificio exclusivo": D("1.50"),
                "Edificio de la Administración": D("1.90")},
    "Hostelería": {"Bar / cafetería": D("1.40"), "Restaurante": D("1.50"), "Hotel 1* / pensión / motel": D("1.20"),
                   "Hotel 2* / 3*": D("1.95"), "Hotel 4*": D("2.40"), "Hotel 5*": D("2.95")},
    "Pública concurrencia": {"Cine": D("2.05"), "Discoteca / club": D("1.65"), "Teatro": D("2.60"),
                             "Palacio de congresos": D("2.45"), "Museo / sala de exposiciones": D("2.15"),
                             "Estadio / plaza de toros / hipódromo": D("1.10")},
    "Docente": {"Colegio / instituto / centro FP": D("1.40"), "Escuelas y facultades": D("1.80"),
                "Bibliotecas": D("1.85"), "Centros de investigación": D("1.85"),
                "Residencias universitarias": D("1.90")},
    "Deportivo": {"Gimnasio": D("1.35"), "Graderío": D("0.40"), "Palacio de deportes / polideportivo": D("1.50"),
                  "Piscina cubierta": D("1.35"), "Piscina descubierta": D("0.60"), "Pista al aire libre": D("0.08")},
    "Sanitario": {"Centro de salud / ambulatorio": D("1.65"), "Clínicas": D("2.40"), "Hospital": D("2.70"),
                  "Residencias de ancianos o enfermos": D("1.55"), "Tanatorio": D("1.60")},
    "Religioso": {"Lugares de culto": D("1.45"), "Centro parroquial": D("1.20"),
                  "Seminarios / conventos / monasterios": D("1.40")},
    "Transporte": {"Estación de autobuses": D("1.30"), "Estación de metro": D("1.65"),
                   "Estación de trenes": D("1.90"), "Estación marítima": D("1.75"), "Aeropuerto": D("2.55")},
    "Urbanización": {"Calle con todos los servicios": D("0.08"), "Ajardinamiento": D("0.15")},
}

INTERVENCIONES: dict[str, Decimal] = {
    "Nueva planta": D(1), "Reforma menor": D("0.25"), "Reforma parcial": D("0.50"),
    "Reforma general": D("0.75"), "Rehabilitación parcial": D("1.4"), "Rehabilitación general": D("1.8"),
}

NIVELES = ("Bajo", "Medio", "Alto")
FACTORES_COMPLEJIDAD = ("Formal", "Funcional", "Topográfica", "Constructiva", "Estructural", "Instalaciones")
FACTORES_RENDIMIENTO = ("Posicionamiento", "Distancia", "Productividad", "Recursos financieros", "Tramitación", "Otros")
COMPLEJIDAD = set(FACTORES_COMPLEJIDAD)
RENDIMIENTO = set(FACTORES_RENDIMIENTO)
_PCT = {"complejidad": {"Bajo": D("-0.02"), "Medio": D(0), "Alto": D("0.05")},
        "rendimiento": {"Bajo": D("-0.02"), "Medio": D(0), "Alto": D("0.03")}}

FASES_DEFECTO = {"Estudio previo": D("0.05"), "Anteproyecto": D("0.20"), "Proyecto básico": D("0.15"),
                 "Proyecto de ejecución": D("0.30"), "Dirección de obra": D("0.25"), "Liquidación de obra": D("0.05")}
FASES_DIRECCION = {"Dirección de obra", "Liquidación de obra"}


@dataclass
class Uso:
    superficie: Decimal
    uso: str
    tipologia: str
    intervencion: str = "Nueva planta"


@dataclass
class EntradaCasa:
    usos: list[Uso]
    factores: dict[str, str] = field(default_factory=dict)   # factor → Bajo / Medio / Alto
    fases: dict[str, Decimal] = field(default_factory=lambda: dict(FASES_DEFECTO))


@dataclass
class ResultadoCasa:
    superficie_total: Decimal
    horas_m2_base: Decimal
    factor_complejidad: Decimal
    factor_rendimiento: Decimal
    horas_100: Decimal          # sin repartir por fases (todas las fases al 100 %)
    horas_documentacion: Decimal
    horas_direccion: Decimal
    horas_total: Decimal


def horas_m2_base(superficie_total) -> Decimal:
    s = float(superficie_total)
    if s <= 0:
        return D(0)
    return D(repr(_A - _B * math.log(s))).quantize(D("0.01"), rounding=ROUND_HALF_UP)


def calcular(e: EntradaCasa) -> ResultadoCasa:
    if not e.usos:
        raise ValueError("Añade al menos un uso con su superficie.")
    total_s = sum((D(u.superficie) for u in e.usos), D(0))
    ponderada = D(0)
    for u in e.usos:
        try:
            k = TIPOLOGIAS[u.uso][u.tipologia]
        except KeyError as exc:
            raise ValueError(f"Uso o tipología desconocidos: {u.uso} / {u.tipologia}.") from exc
        if u.intervencion not in INTERVENCIONES:
            raise ValueError(f"Intervención desconocida: {u.intervencion}.")
        ponderada += D(u.superficie) * k * INTERVENCIONES[u.intervencion]
    sumas = {"complejidad": D(0), "rendimiento": D(0)}
    for factor, nivel in e.factores.items():
        grupo = "complejidad" if factor in COMPLEJIDAD else "rendimiento" if factor in RENDIMIENTO else None
        if grupo is None or nivel not in NIVELES:
            raise ValueError(f"Factor o nivel no válido: {factor} = {nivel}.")
        sumas[grupo] += _PCT[grupo][nivel]
    fc, fr = 1 + sumas["complejidad"], 1 + sumas["rendimiento"]
    base = horas_m2_base(total_s)
    h100 = base * ponderada * fc * fr
    doc = sum((h100 * pct for f, pct in e.fases.items() if f not in FASES_DIRECCION), D(0))
    direc = sum((h100 * pct for f, pct in e.fases.items() if f in FASES_DIRECCION), D(0))
    r2 = lambda x: x.quantize(D("0.01"), rounding=ROUND_HALF_UP)  # noqa: E731
    return ResultadoCasa(total_s, base, fc, fr, r2(h100), r2(doc), r2(direc), r2(doc) + r2(direc))
