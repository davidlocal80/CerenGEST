"""Rentabilidad por expediente (P12): lo facturado frente a lo que ha costado hacerlo. Solo lee.

Por expediente en curso, terminado o archivado:

    margen = honorarios facturados − horas apuntadas × coste hora de cada persona ese año − gastos del expediente

- **Honorarios facturados:** la base (sin IVA ni suplidos) de las facturas emitidas apuntadas al expediente, lo mismo
  que «Facturado (base)» de su ficha. Una rectificativa o una factura deshecha restan solas.
- **Coste de las horas:** cada parte de horas por el coste hora de esa persona en el año del parte: su coste anual
  entre sus horas facturables (jornada × % facturable) de «Personas del estudio». Sin coste ese año (ni en los
  anteriores), el coste hora de su ficha; sin ninguno de los dos, cuenta a 0 y la fila queda marcada.
- **Gastos:** los gastos apuntados al expediente en la contabilidad (cuentas de gasto, sin IVA deducible).
- **Con estructura:** además se restan las horas por el coste indirecto por hora del estudio ese año, el mismo que usa
  la calculadora para las «horas rentables».

Se enseñan totales por expediente; nunca el coste de una persona. Importes en céntimos y `Decimal`.
"""

from __future__ import annotations

import json
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

CERO = Decimal(0)
ESTADOS = {"en_curso": ("encargo",), "terminados": ("terminado", "archivado")}
ETIQUETAS_ESTADO = {"en_curso": "En curso", "terminados": "Terminados"}
AGRUPACIONES = {"categoria": "Por tipo de encargo", "cliente": "Por cliente", "procedencia": "Por procedencia"}


def _d(x) -> Decimal:
    return Decimal(str(x or 0))


def _cent(x: Decimal) -> int:
    return int(x.quantize(Decimal(1), rounding=ROUND_HALF_UP))


def _pct(parte: int, total: int) -> Decimal | None:
    if not total:
        return None
    return (Decimal(parte) * 100 / Decimal(total)).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)


def _eur_h(cent: int, horas: Decimal) -> Decimal | None:
    if not horas or not cent:            # sin horas o sin nada facturado todavía no hay €/h que enseñar
        return None
    return (Decimal(cent) / 100 / horas).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


# --- Coste hora ------------------------------------------------------------------------------------------------------------

class _Costes:
    """Coste hora de cada persona y coste indirecto por hora del estudio, por año (leídos una vez)."""

    def __init__(self, con):
        self.con = con
        self._persona: dict[tuple[str, int], Decimal | None] = {}
        self._indirecto: dict[int, Decimal] = {}
        self._ficha = {f["id"]: f["coste_hora_cent"] for f in con.execute("SELECT id, coste_hora_cent FROM personas_equipo")}

    def persona(self, persona_id: str, anio: int) -> Decimal | None:
        """Céntimos por hora de esa persona ese año, o None si no se sabe."""
        clave = (persona_id, anio)
        if clave not in self._persona:
            f = self.con.execute(
                """SELECT c.coste_anual_cent, c.jornada_h, c.pct_facturable FROM personas_coste c
                   WHERE c.persona_id = ? AND c.anio = (SELECT MAX(anio) FROM personas_coste WHERE anio <= ?)""",
                (persona_id, anio)).fetchone()
            if f is not None:
                self._persona[clave] = Decimal(f["coste_anual_cent"]) / (_d(f["jornada_h"]) * _d(f["pct_facturable"]))
            else:
                ficha = self._ficha.get(persona_id)
                self._persona[clave] = Decimal(ficha) if ficha is not None else None
        return self._persona[clave]

    def indirecto(self, anio: int) -> Decimal:
        """Céntimos de estructura por hora ese año (el coste indirecto por hora de la calculadora)."""
        if anio not in self._indirecto:
            from . import calculadora as calc

            self._indirecto[anio] = calc.cargar_config(self.con, anio).coste_indirecto_hora * 100
        return self._indirecto[anio]


def coste_hora_persona(con, persona_id: str, anio: int) -> Decimal | None:
    """Coste de una hora de esa persona ese año, en céntimos (None si no tiene coste puesto)."""
    return _Costes(con).persona(persona_id, anio)


# --- Por expediente ------------------------------------------------------------------------------------------------------

def _horas_rentables(con, hoy: date) -> dict[str, Decimal | None]:
    """Por expediente con presupuesto aceptado: las horas que caben con beneficio (como en su ficha)."""
    from . import calculadora as calc

    cfg = calc.cargar_config(con, hoy.year)
    salida = {}
    for p in con.execute("SELECT expediente_id, entrada, resultado FROM presupuestos WHERE estado = 'aceptado'"
                         " ORDER BY version"):                       # la versión más alta gana
        r, entrada = json.loads(p["resultado"]), json.loads(p["entrada"])
        if "base" not in r:
            continue
        disponible = _d(r["base"]) - _d(r.get("kilometraje")) - _d(r.get("rc")) - _d(entrada.get("externalizado"))
        salida[p["expediente_id"]] = calc.horas_rentables(cfg, disponible)["horas_con_beneficio"]
    return salida


def por_expediente(con, sql_alcance: str = "", params: list | None = None, *, estado: str = "",
                   hoy: date | None = None) -> list[dict]:
    """Una fila por expediente en curso, terminado o archivado que tenga algo facturado, apuntado o gastado.

    `estado`: «en_curso», «terminados» o vacío (todos). `sql_alcance`: el alcance del usuario."""
    hoy = hoy or date.today()
    estados = ESTADOS.get(estado) or tuple(e for grupo in ESTADOS.values() for e in grupo)
    costes = _Costes(con)
    dinero = {f["expediente_id"]: f for f in con.execute(
        """SELECT expediente_id,
                  SUM(CASE WHEN cuenta LIKE '705%' THEN haber_cent - debe_cent ELSE 0 END) AS facturado,
                  SUM(CASE WHEN cuenta LIKE '6%' THEN debe_cent - haber_cent ELSE 0 END) AS gastos
           FROM apuntes WHERE expediente_id IS NOT NULL GROUP BY expediente_id""")}
    partes: dict[str, list] = {}
    for f in con.execute("""SELECT expediente_id, persona_id, CAST(substr(fecha, 1, 4) AS INTEGER) AS anio,
                                   SUM(horas) AS horas FROM partes_horas WHERE expediente_id IS NOT NULL
                            GROUP BY expediente_id, persona_id, anio"""):
        partes.setdefault(f["expediente_id"], []).append(f)
    rentables = _horas_rentables(con, hoy)
    filas = []
    for e in con.execute(
            f"""SELECT e.id, e.codigo, e.titulo, e.estado, e.procedencia, t.nombre AS cliente, k.nombre AS categoria
                FROM expedientes e LEFT JOIN terceros t ON t.id = e.cliente_id
                LEFT JOIN categorias_encargo k ON k.codigo = e.categoria
                WHERE e.estado IN ({', '.join('?' for _ in estados)}){sql_alcance} ORDER BY e.codigo DESC""",
            [*estados, *(params or [])]):
        d = dinero.get(e["id"])
        facturado, gastos = (d["facturado"], d["gastos"]) if d else (0, 0)
        horas, coste_horas, estructura, sin_coste = CERO, 0, 0, False
        for p in partes.get(e["id"], []):
            h = _d(p["horas"])
            horas += h
            coste_h = costes.persona(p["persona_id"], p["anio"])
            if coste_h is None:
                sin_coste = True
            else:
                coste_horas += _cent(h * coste_h)
            estructura += _cent(h * costes.indirecto(p["anio"]))
        if not (facturado or gastos or horas):
            continue
        margen = facturado - coste_horas - gastos
        tope = rentables.get(e["id"])
        filas.append({
            "id": e["id"], "codigo": e["codigo"], "titulo": e["titulo"], "estado": e["estado"],
            "categoria": e["categoria"] or "Sin tipo de encargo", "cliente": e["cliente"] or "Sin cliente",
            "procedencia": e["procedencia"] or "Sin indicar",
            "facturado": facturado, "horas": horas, "coste_horas": coste_horas, "gastos": gastos,
            "estructura": estructura, "margen": margen, "margen_pct": _pct(margen, facturado),
            "margen_completo": margen - estructura, "margen_completo_pct": _pct(margen - estructura, facturado),
            "eur_h": _eur_h(facturado, horas), "sin_coste": sin_coste,
            "horas_rentables": tope, "pasado": tope is not None and horas > tope,
        })
    return filas


_SUMAS = ("facturado", "coste_horas", "gastos", "estructura", "margen", "margen_completo")


def _cerrar(g: dict) -> dict:
    return {**g, "margen_pct": _pct(g["margen"], g["facturado"]),
            "margen_completo_pct": _pct(g["margen_completo"], g["facturado"]),
            "eur_h": _eur_h(g["facturado"], g["horas"])}


def _vacio(clave: str) -> dict:
    return {"clave": clave, "expedientes": 0, "horas": CERO, "sin_coste": False, **dict.fromkeys(_SUMAS, 0)}


def _sumar(g: dict, f: dict) -> None:
    g["expedientes"] += 1
    g["horas"] += f["horas"]
    g["sin_coste"] = g["sin_coste"] or f["sin_coste"]
    for campo in _SUMAS:
        g[campo] += f[campo]


def agregado(filas: list[dict], clave: str) -> list[dict]:
    """Suma por `clave` («categoria», «cliente» o «procedencia»), de mayor a menor facturado."""
    grupos: dict[str, dict] = {}
    for f in filas:
        _sumar(grupos.setdefault(f[clave], _vacio(f[clave])), f)
    return [_cerrar(g) for g in sorted(grupos.values(), key=lambda g: (-g["facturado"], g["clave"]))]


def totales(filas: list[dict]) -> dict:
    total = _vacio("Total")
    for f in filas:
        _sumar(total, f)
    return _cerrar(total)


def pasados_de_horas(filas: list[dict]) -> list[dict]:
    """Expedientes en curso cuyas horas apuntadas ya superan las rentables de su presupuesto aceptado."""
    return [f for f in filas if f["pasado"] and f["estado"] == "encargo"]


# --- Excel -----------------------------------------------------------------------------------------------------------------

COLUMNAS = ("Expedientes", "Facturado (€)", "Horas", "Coste de las horas (€)", "Gastos (€)", "Margen (€)", "Margen (%)",
            "Estructura (€)", "Margen con estructura (€)", "Margen con estructura (%)", "€/h real")


def _valores(f: dict) -> list:
    return [Decimal(f["facturado"]) / 100, f["horas"], Decimal(f["coste_horas"]) / 100, Decimal(f["gastos"]) / 100,
            Decimal(f["margen"]) / 100, f["margen_pct"], Decimal(f["estructura"]) / 100,
            Decimal(f["margen_completo"]) / 100, f["margen_completo_pct"], f["eur_h"]]


def libro_excel(filas: list[dict]):
    """Libro con una hoja por expediente y una por cada agrupación."""
    from openpyxl import Workbook

    from .excel import anadir_fila

    libro = Workbook()
    hoja = libro.active
    hoja.title = "Por expediente"
    anadir_fila(hoja, ["Expediente", "Título", "Estado", "Tipo de encargo", "Cliente", "Procedencia", *COLUMNAS[1:],
                       "Horas rentables", "Falta el coste hora de alguien"])
    for f in filas:
        anadir_fila(hoja, [f["codigo"], f["titulo"], f["estado"], f["categoria"], f["cliente"], f["procedencia"],
                           *_valores(f), f["horas_rentables"], "sí" if f["sin_coste"] else ""])
    t = totales(filas)
    anadir_fila(hoja, ["Total", f"{t['expedientes']} expedientes", None, None, None, None, *_valores(t)])
    for clave, titulo in AGRUPACIONES.items():
        hoja = libro.create_sheet(titulo)
        anadir_fila(hoja, [titulo.removeprefix("Por ").capitalize(), *COLUMNAS])
        for g in agregado(filas, clave):
            anadir_fila(hoja, [g["clave"], g["expedientes"], *_valores(g)])
    return libro


def exportar_excel(filas: list[dict], destino: Path | str) -> Path:
    destino = Path(destino)
    destino.parent.mkdir(parents=True, exist_ok=True)
    libro_excel(filas).save(destino)
    return destino
