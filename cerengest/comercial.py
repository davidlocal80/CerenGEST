"""Estadísticas comerciales (P12): aceptación de presupuestos, evolución por años, tiempo de respuesta e importes.

Cuenta, como `presupuestos.estadisticas`, **el último presupuesto decidido (aceptado o rechazado) de cada
expediente**, en el año de su fecha. Solo lee. Importes en céntimos; medias y porcentajes con `Decimal`.
"""

from __future__ import annotations

from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from . import graficos

CERO = Decimal(0)
AGRUPACIONES = {"procedencia": "Por procedencia", "tipo": "Por tipo de encargo"}


def _pct(parte: int, total: int) -> Decimal | None:
    if not total:
        return None
    return (Decimal(parte) * 100 / Decimal(total)).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)


def _media(total, n: int, decimales: str = "1") -> Decimal | None:
    if not n:
        return None
    return (Decimal(total) / n).quantize(Decimal(decimales), rounding=ROUND_HALF_UP)


def decididos(con, sql_alcance: str = "", params: list | None = None, anio: int | None = None) -> list[dict]:
    """El último presupuesto aceptado o rechazado de cada expediente (del año de su fecha, si se pide uno)."""
    filas = con.execute(
        f"""WITH ultimo AS (
                SELECT p.*, ROW_NUMBER() OVER (PARTITION BY p.expediente_id ORDER BY p.version DESC) AS n
                FROM presupuestos p WHERE p.estado IN ('aceptado', 'rechazado'))
            SELECT u.id, u.expediente_id, u.fecha, u.estado, u.base_cent, u.horas_total, u.fecha_envio,
                   u.fecha_respuesta, COALESCE(e.procedencia, 'Sin indicar') AS procedencia,
                   COALESCE(json_extract(u.entrada, '$.tipo'), '—') AS tipo
            FROM ultimo u JOIN expedientes e ON e.id = u.expediente_id
            WHERE u.n = 1{sql_alcance} ORDER BY u.fecha""", list(params or [])).fetchall()
    salida = []
    for f in filas:
        if anio is not None and int(f["fecha"][:4]) != anio:
            continue
        d = dict(f)
        d["anio"] = int(f["fecha"][:4])
        d["aceptado"] = f["estado"] == "aceptado"
        d["dias_respuesta"] = ((date.fromisoformat(f["fecha_respuesta"]) - date.fromisoformat(f["fecha_envio"])).days
                               if f["fecha_envio"] and f["fecha_respuesta"] else None)
        salida.append(d)
    return salida


def resumen(lista: list[dict], clave=None) -> dict:
    """Totales de una lista de presupuestos decididos."""
    aceptados = [p for p in lista if p["aceptado"]]
    con_respuesta = [p["dias_respuesta"] for p in lista if p["dias_respuesta"] is not None]
    horas = sum((Decimal(str(p["horas_total"])) for p in lista), CERO)
    base = sum(p["base_cent"] for p in lista)
    return {
        "clave": clave, "decididos": len(lista), "aceptados": len(aceptados),
        "pct": _pct(len(aceptados), len(lista)),
        "base_aceptada": sum(p["base_cent"] for p in aceptados),
        "base_media": int(_media(base, len(lista)) or 0) if lista else None,
        "base_media_aceptados": int(_media(sum(p["base_cent"] for p in aceptados), len(aceptados)) or 0)
        if aceptados else None,
        "dias_respuesta": _media(sum(con_respuesta), len(con_respuesta), "0.1"),
        "eur_h": (Decimal(base) / 100 / horas).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP) if horas else None,
    }


def agrupar(lista: list[dict], clave: str) -> list[dict]:
    """Resumen por «anio», «procedencia» o «tipo». Los años, en orden; lo demás, de más a menos presupuestos."""
    grupos: dict = {}
    for p in lista:
        grupos.setdefault(p[clave], []).append(p)
    filas = [resumen(ps, k) for k, ps in grupos.items()]
    if clave == "anio":
        return sorted(filas, key=lambda f: f["clave"])
    return sorted(filas, key=lambda f: (-f["decididos"], str(f["clave"])))


def aceptacion(con, anio: int, sql_alcance: str = "", params: list | None = None) -> dict:
    """Decididos y aceptados de un año (lo que enseña el panel del estudio)."""
    r = resumen(decididos(con, sql_alcance, params, anio))
    return {"anio": anio, "decididos": r["decididos"], "aceptados": r["aceptados"], "pct": r["pct"]}


def datos(con, sql_alcance: str = "", params: list | None = None, anio: int | None = None) -> dict:
    """Lo que enseña la pantalla: la evolución por años (siempre entera) y el detalle del año elegido (o de todos)."""
    todos = decididos(con, sql_alcance, params)
    elegidos = [p for p in todos if anio is None or p["anio"] == anio]
    por_anios = agrupar(todos, "anio")
    grupos = {clave: agrupar(elegidos, clave) for clave in AGRUPACIONES}
    return {
        "anio": anio, "anios": [f["clave"] for f in reversed(por_anios)], "total": resumen(elegidos),
        "por_anios": por_anios, "grupos": grupos,
        "grafico_anios": graficos.columnas(
            [(str(f["clave"]), [f["decididos"], f["aceptados"]], [str(f["decididos"]), str(f["aceptados"])])
             for f in por_anios], [("Decididos", "b"), ("Aceptados", "")]) if por_anios else None,
        "graficos": {clave: graficos.barras(
            [(str(f["clave"])[:22], int(f["pct"] * 10), f"{str(f['pct']).replace('.', ',')} % ({f['aceptados']} de {f['decididos']})",
              "") for f in filas]) for clave, filas in grupos.items() if filas},
    }
