"""Calibración (P3, C7b): horas presupuestadas, rentables y apuntadas de los expedientes terminados.

Solo informa: no cambia el catálogo de tareas. Por expediente y agregada por tipo de encargo y por categoría, con el
consejo de siempre (más de un 10 % de desviación). Los porcentajes se calculan con `Decimal`.
"""

from __future__ import annotations

import json
from decimal import ROUND_HALF_UP, Decimal

CERO = Decimal(0)
MARGEN = Decimal("0.10")


def _d(x) -> Decimal:
    return Decimal(str(x or 0))


def _pct(x: Decimal) -> int:
    return int((x * 100).quantize(Decimal(1), rounding=ROUND_HALF_UP))


def consejo(presupuestadas: Decimal, reales: Decimal) -> str:
    if not presupuestadas or not reales:
        return "Faltan partes de horas en estos expedientes."
    factor = reales / presupuestadas
    if factor > 1 + MARGEN:
        return f"Se tarda un {_pct(factor - 1)} % más de lo presupuestado: sube las horas de la plantilla."
    if factor < 1 - MARGEN:
        return f"Se tarda un {_pct(1 - factor)} % menos: la plantilla está holgada."
    return "La plantilla está bien ajustada."


def por_expediente(con, sql_alcance: str = "", params: list | None = None) -> list[dict]:
    """Expedientes terminados o archivados con presupuesto aceptado (el de versión más alta)."""
    from . import calculadora as calc

    configs: dict[int, calc.Config] = {}
    sql = """SELECT e.id, e.codigo, e.titulo, k.nombre AS categoria, p.entrada, p.resultado, p.fecha,
                    p.horas_total, p.base_cent,
                    (SELECT COALESCE(SUM(ph.horas), 0) FROM partes_horas ph WHERE ph.expediente_id = e.id) AS reales
             FROM expedientes e
             JOIN presupuestos p ON p.id = (SELECT id FROM presupuestos WHERE expediente_id = e.id
                                            AND estado = 'aceptado' ORDER BY version DESC LIMIT 1)
             LEFT JOIN categorias_encargo k ON k.codigo = e.categoria
             WHERE e.estado IN ('terminado', 'archivado')"""
    filas = []
    for f in con.execute(sql + sql_alcance + " ORDER BY e.codigo DESC", list(params or [])):
        entrada, r = json.loads(f["entrada"]), json.loads(f["resultado"])
        anio = int(f["fecha"][:4])
        cfg = configs.setdefault(anio, calc.cargar_config(con, anio))
        disponible = _d(r["base"]) - _d(r.get("kilometraje")) - _d(r.get("rc")) - _d(entrada.get("externalizado"))
        rentables = calc.horas_rentables(cfg, disponible)["horas_con_beneficio"]
        presup, reales = _d(f["horas_total"]), _d(f["reales"])
        filas.append({
            "id": f["id"], "codigo": f["codigo"], "titulo": f["titulo"], "tipo": entrada.get("tipo") or "—",
            "categoria": f["categoria"] or "Sin categoría", "presupuestadas": presup, "rentables": rentables,
            "reales": reales, "base_cent": f["base_cent"],
            "desviacion": (reales - presup) / presup if presup else None,
            "eur_h_real": (Decimal(f["base_cent"]) / 100 / reales).quantize(Decimal("0.01"), ROUND_HALF_UP)
            if reales else None,
        })
    return filas


def agregado(filas: list[dict], clave: str) -> list[dict]:
    """Suma por `clave` («tipo» o «categoria»), con factor real / presupuestado y consejo."""
    grupos: dict[str, dict] = {}
    for f in filas:
        g = grupos.setdefault(f[clave], {"clave": f[clave], "expedientes": 0, "presupuestadas": CERO,
                                         "reales": CERO, "base_cent": 0, "base_con_horas_cent": 0})
        g["expedientes"] += 1
        g["presupuestadas"] += f["presupuestadas"]
        g["reales"] += f["reales"]
        g["base_cent"] += f["base_cent"]
        if f["reales"]:                     # el €/h real solo con los que tienen horas apuntadas
            g["base_con_horas_cent"] += f["base_cent"]
    resultado = []
    for g in sorted(grupos.values(), key=lambda x: x["clave"]):
        p, r = g["presupuestadas"], g["reales"]
        resultado.append({**g, "factor": r / p if p else None,
                          "eur_h_real": (Decimal(g["base_con_horas_cent"]) / 100 / r).quantize(Decimal("0.01"), ROUND_HALF_UP)
                          if r else None,
                          "consejo": consejo(p, r)})
    return resultado
