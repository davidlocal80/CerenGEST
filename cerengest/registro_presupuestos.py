"""Registro de presupuestos (P3, C7a): la lista filtrable con fechas, días sin respuesta, €/h y totales.

Sustituye a la hoja REGISTRO del Excel de honorarios. Las estadísticas de aceptación siguen en
`presupuestos.estadisticas`.
"""

from __future__ import annotations

from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

FILTROS = ("anio", "estado", "categoria", "responsable", "procedencia")


def _eur_h(base_cent: int, horas) -> Decimal | None:
    h = Decimal(str(horas or 0))
    if not h:
        return None
    return (Decimal(base_cent) / 100 / h).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def filas(con, filtros: dict, sql_alcance: str = "", params_alcance: list | None = None,
          hoy: date | None = None, limite: int = 2000) -> list[dict]:
    """Presupuestos que cumplen los filtros (vacíos = todos), del más reciente al más antiguo."""
    hoy = hoy or date.today()
    sql = """SELECT p.*, e.codigo, e.titulo, e.id AS expediente_id, e.procedencia, t.nombre AS cliente,
                    k.nombre AS categoria, pe.nombre AS responsable
             FROM presupuestos p JOIN expedientes e ON e.id = p.expediente_id
             LEFT JOIN terceros t ON t.id = e.cliente_id
             LEFT JOIN categorias_encargo k ON k.codigo = e.categoria
             LEFT JOIN personas_equipo pe ON pe.id = p.responsable_id WHERE 1 = 1"""
    params = list(params_alcance or [])
    sql += sql_alcance
    condiciones = {"anio": "substr(p.fecha, 1, 4) = ?", "estado": "p.estado = ?", "categoria": "e.categoria = ?",
                   "responsable": "p.responsable_id = ?",
                   "procedencia": "COALESCE(e.procedencia, '') = ?"}
    for clave, condicion in condiciones.items():
        valor = filtros.get(clave)
        if valor not in (None, ""):
            sql += f" AND {condicion}"
            params.append("" if valor == "-" else str(valor))
    resultado = []
    for f in con.execute(sql + " ORDER BY p.fecha DESC, e.codigo DESC, p.version DESC LIMIT ?", [*params, limite]):
        d = dict(f)
        d["dias_sin_respuesta"] = ((hoy - date.fromisoformat(f["fecha_envio"])).days
                                   if f["estado"] == "enviado" and f["fecha_envio"] and not f["fecha_respuesta"]
                                   else None)
        d["eur_h"] = _eur_h(f["base_cent"], f["horas_total"])
        resultado.append(d)
    return resultado


def totales(lista: list[dict]) -> dict:
    horas = sum((Decimal(str(f["horas_total"])) for f in lista), Decimal(0))
    base = sum(f["base_cent"] for f in lista)
    return {"presupuestos": len(lista), "horas": horas, "base_cent": base,
            "total_cent": sum(f["total_cent"] for f in lista), "eur_h": _eur_h(base, horas),
            "aceptados": sum(1 for f in lista if f["estado"] == "aceptado")}


def opciones(con) -> dict:
    """Valores para las listas de los filtros."""
    return {
        "anios": [a for a, in con.execute("SELECT DISTINCT substr(fecha, 1, 4) FROM presupuestos ORDER BY 1 DESC")],
        "procedencias": [p for p, in con.execute(
            "SELECT DISTINCT procedencia FROM expedientes WHERE COALESCE(procedencia, '') <> '' ORDER BY 1")],
        "responsables": con.execute("SELECT id, nombre FROM personas_equipo ORDER BY activo DESC, nombre").fetchall(),
    }


COLUMNAS = ("Expediente", "Versión", "Título", "Cliente", "Categoría", "Procedencia", "Responsable", "Fecha",
            "Envío", "Respuesta", "Días sin respuesta", "Estado", "Horas", "Base (€)", "Total (€)", "€/h")


def exportar_excel(lista: list[dict], destino: Path | str, etiquetas_estado: dict[str, str]) -> Path:
    from openpyxl import Workbook

    from .excel import anadir_fila

    destino = Path(destino)
    destino.parent.mkdir(parents=True, exist_ok=True)
    libro = Workbook()
    hoja = libro.active
    hoja.title = "Registro"
    anadir_fila(hoja, COLUMNAS)
    for f in lista:
        anadir_fila(hoja, [f["codigo"], f["version"], f["titulo"], f["cliente"] or "", f["categoria"] or "",
                           f["procedencia"] or "", f["responsable"] or "", f["fecha"], f["fecha_envio"] or "",
                           f["fecha_respuesta"] or "", f["dias_sin_respuesta"], etiquetas_estado.get(f["estado"], f["estado"]),
                           Decimal(str(f["horas_total"])), Decimal(f["base_cent"]) / 100,
                           Decimal(f["total_cent"]) / 100, f["eur_h"]])
    t = totales(lista)
    anadir_fila(hoja, ["Total", None, f"{t['presupuestos']} presupuestos", None, None, None, None, None, None, None,
                       None, None, t["horas"], Decimal(t["base_cent"]) / 100, Decimal(t["total_cent"]) / 100,
                       t["eur_h"]])
    libro.save(destino)
    return destino
