"""Consolidación de fuentes de coste de construcción (PEM €/m²).

Cada fuente de referencias/costes_referencia.json se normaliza a PEM €/m² de hoy:
  valor_pem = valor / factor_pem (contrata → PEM) × IPC(hoy) / IPC(fecha de la fuente)
El módulo recomendado es la MEDIANA de las fuentes disponibles (un dato extremo no lo
arrastra) y se acompaña del mínimo, el máximo y el detalle de cada fuente.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from functools import lru_cache
from pathlib import Path
from statistics import median

D = Decimal
ARCHIVO = Path(__file__).parent / "referencias" / "costes_referencia.json"
CALIDADES = {"basica": "Básica", "media": "Media", "alta": "Alta"}

# Tipología del estimador de PEM → clave de las fuentes
CLAVE_FUENTE = {
    "unifamiliar_aislada": "unifamiliar_aislada", "unifamiliar_pareada": "unifamiliar_hilera",
    "unifamiliar_hilera": "unifamiliar_hilera", "colectiva_abierta": "colectiva", "colectiva_manzana": "colectiva",
    "oficinas": "oficinas", "comercial_local": "oficinas", "nave_almacen": "nave", "nave_fabricacion": "nave",
    "garaje": "garaje",
}


@lru_cache(maxsize=1)
def datos() -> dict:
    return json.loads(ARCHIVO.read_text(encoding="utf-8"))


def _mes(m: str) -> int:
    a, mm = m.split("-")
    return int(a) * 12 + int(mm) - 1


def indice_ipc(mes: str) -> Decimal:
    """IPC interpolado linealmente entre los puntos conocidos (fuera de rango: el extremo)."""
    puntos = sorted((_mes(k), D(str(v))) for k, v in datos()["ipc"].items() if not k.startswith("_"))
    x = _mes(mes)
    if x <= puntos[0][0]:
        return puntos[0][1]
    if x >= puntos[-1][0]:
        return puntos[-1][1]
    for (x0, y0), (x1, y1) in zip(puntos, puntos[1:]):
        if x0 <= x <= x1:
            return y0 + (y1 - y0) * (x - x0) / (x1 - x0)
    return puntos[-1][1]


def factor_ipc(desde: str, hasta: str) -> Decimal:
    return indice_ipc(hasta) / indice_ipc(desde)


@dataclass
class Consolidado:
    valor: Decimal | None
    minimo: Decimal | None
    maximo: Decimal | None
    fuentes: list[dict]

    @property
    def n(self) -> int:
        return len(self.fuentes)


def _r(x) -> Decimal:
    return D(str(x)).quantize(D(1), rounding=ROUND_HALF_UP)


def _resumen(fuentes: list[dict]) -> Consolidado:
    if not fuentes:
        return Consolidado(None, None, None, [])
    vals = [f["pem"] for f in fuentes]
    return Consolidado(_r(median(vals)), _r(min(vals)), _r(max(vals)), sorted(fuentes, key=lambda f: f["pem"]))


def principal(tipologia: str, calidad: str, hoy: date | None = None) -> Consolidado:
    """€/m² de PEM de la parte principal (superficie distribuida) de una tipología."""
    clave = CLAVE_FUENTE.get(tipologia, tipologia)
    hasta = (hoy or date.today()).strftime("%Y-%m")
    fuentes = []
    for f in datos()["fuentes"]:
        v = f["valores"].get(clave, {}).get(calidad)
        if v is None:
            continue
        pem = D(str(v)) / D(str(f["factor_pem"]))
        act = factor_ipc(f["fecha"], hasta) if f["actualizar_ipc"] else D(1)
        fuentes.append({"id": f["id"], "nombre": f["nombre"], "ambito": f["ambito"], "original": D(str(v)),
                        "tipo": f["tipo"], "actualizacion": act, "pem": _r(pem * act), "nota": f.get("nota", ""),
                        "url": f.get("url")})
    est = datos()["estudio"]["valores"].get(clave)
    if est is not None and calidad == "media":
        fuentes.append({"id": "estudio", "nombre": "Módulo que venía usando el estudio", "ambito": "PBE del estudio",
                        "original": D(est), "tipo": "PEM", "actualizacion": D(1), "pem": _r(est), "nota": "", "url": None})
    return _resumen(fuentes)


def partida(tipo: str, tipologia: str, calidad: str, hoy: date | None = None) -> Consolidado:
    """€/m² recomendado para una partida del estimador (distribuida, no distribuida, rehabilitación...)."""
    if tipo == "distribuida":
        return principal(tipologia, calidad, hoy)
    base = principal(tipologia, calidad, hoy)
    fuentes = []
    if tipo == "no_distribuida":
        for f in datos()["fuentes"]:
            v = f["valores"].get("no_distribuida", {}).get(calidad)
            if v is not None:
                fuentes.append({"id": f["id"], "nombre": f["nombre"] + " (garaje en vivienda)", "ambito": f["ambito"],
                                "original": D(str(v)), "tipo": "PEM", "actualizacion": D(1), "pem": _r(v),
                                "nota": f.get("nota", ""), "url": f.get("url")})
    for p in datos()["proporciones"].get(tipo, []):
        if base.valor:
            fuentes.append({"id": p["id"], "nombre": p["nombre"], "ambito": "proporción sobre la parte principal",
                            "original": D(str(p["factor"])), "tipo": "proporción", "actualizacion": D(1),
                            "pem": _r(base.valor * D(str(p["factor"]))), "nota": "", "url": None})
    est = datos()["estudio"]["valores"].get(tipo)
    if est is not None and (calidad == "media" or tipo == "demolicion"):
        fuentes.append({"id": "estudio", "nombre": "Módulo que venía usando el estudio", "ambito": "PBE del estudio",
                        "original": D(est), "tipo": "PEM", "actualizacion": D(1), "pem": _r(est), "nota": "", "url": None})
    return _resumen(fuentes)


def tabla_recomendada(hoy: date | None = None) -> dict:
    """Módulos recomendados de todas las tipologías y calidades (para consulta)."""
    from .pem import TIPOLOGIAS

    return {t: {c: principal(t, c, hoy) for c in CALIDADES} for t in TIPOLOGIAS}
