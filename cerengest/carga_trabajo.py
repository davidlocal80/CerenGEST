"""Datos de la base para la planificación (P3, C7c): horas pendientes, cola de cada persona y plan.

La lógica del reparto está en `planificacion.py` (pura). Aquí se leen expedientes, presupuestos, partes de horas,
festivos y ausencias, y se guarda el orden manual de cada cola.
"""

from __future__ import annotations

import json
from datetime import date
from decimal import Decimal

from . import personas, planificacion
from .bd import ahora, transaccion
from .terceros import DatoInvalido

CERO = Decimal(0)


def _d(x) -> Decimal:
    return Decimal(str(x or 0))


def _fecha(x) -> date | None:
    return date.fromisoformat(x) if x else None


def horas_pendientes(con, e, hoy: date | None = None) -> Decimal:
    """Horas que faltan de un expediente.

    - Con corrección a mano: las escritas menos lo apuntado desde el día de la corrección.
    - Si no: horas del presupuesto aceptado menos todo lo apuntado. Nunca menos de 0.
    """
    if e["horas_faltan"] is not None:
        desde = e["horas_faltan_fecha"] or "0000-00-00"
        apuntadas = con.execute("SELECT COALESCE(SUM(horas), 0) FROM partes_horas WHERE expediente_id = ?"
                                " AND fecha >= ?", (e["id"], desde)).fetchone()[0]
        return max(_d(e["horas_faltan"]) - _d(apuntadas), CERO)
    p = con.execute("SELECT horas_total FROM presupuestos WHERE expediente_id = ? AND estado = 'aceptado'"
                    " ORDER BY version DESC LIMIT 1", (e["id"],)).fetchone()
    if p is None:
        return CERO
    apuntadas = con.execute("SELECT COALESCE(SUM(horas), 0) FROM partes_horas WHERE expediente_id = ?",
                            (e["id"],)).fetchone()[0]
    return max(_d(p[0]) - _d(apuntadas), CERO)


def _encargo(e, horas: Decimal, persona_id, provisional: bool, hito=None, paralelo=None) -> planificacion.Encargo:
    return planificacion.Encargo(
        id=hito["id"] if hito else e["id"], codigo=e["codigo"], titulo=e["titulo"], persona_id=persona_id,
        horas_pendientes=horas,
        fecha_entrega=_fecha((hito["fecha_prevista"] if hito else None) or e["fecha_entrega"]),
        orden=e["plan_orden"], no_antes=_fecha(e["plan_no_antes"]),
        horas_semana=_d(e["plan_horas_semana"]) if e["plan_horas_semana"] else None,
        paralelo=bool(e["plan_paralelo"]) if paralelo is None else paralelo, provisional=provisional,
        expediente_id=e["id"] if hito else None, etiqueta=hito["nombre"] if hito else "")


def por_hitos(con, e) -> list[planificacion.Encargo] | None:
    """P3C: un encargo por hito pendiente que depende del estudio, con sus horas (menos lo apuntado, en orden) y su
    fecha prevista. Pasado el último hito propio, el expediente sale de la planificación, salvo que lleve horas por
    semana «en paralelo» (dirección de obra). None si el expediente no tiene hitos con horas (antes de P3C) o si se
    han corregido a mano las horas que faltan."""
    if e["horas_faltan"] is not None:
        return None
    hitos = con.execute("SELECT * FROM hitos_facturacion WHERE expediente_id = ? AND estado <> 'anulado'"
                        " AND horas IS NOT NULL ORDER BY orden", (e["id"],)).fetchall()
    if not hitos or not any(h["horas"] for h in hitos):
        return None
    apuntadas = _d(con.execute("SELECT COALESCE(SUM(horas), 0) FROM partes_horas WHERE expediente_id = ?",
                               (e["id"],)).fetchone()[0])
    lista = []
    for h in hitos:
        horas = _d(h["horas"])
        gastadas = min(horas, apuntadas)
        apuntadas -= gastadas
        pendientes = horas - gastadas
        if h["estado"] != "pendiente" or pendientes <= 0:
            continue
        if h["depende_estudio"]:
            lista.append(_encargo(e, pendientes, e["responsable_id"], False, h))
        elif e["plan_paralelo"] and e["plan_horas_semana"]:
            lista.append(_encargo(e, pendientes, e["responsable_id"], False, h, paralelo=True))
    return lista


def encargos(con, *, provisionales: bool = False, sql_alcance: str = "", params: list | None = None
             ) -> list[planificacion.Encargo]:
    """Expedientes en estado «encargo» y, si se pide, los que esperan respuesta a un presupuesto enviado."""
    estados = "('encargo', 'presupuesto')" if provisionales else "('encargo')"
    lista = []
    for e in con.execute(f"SELECT e.* FROM expedientes e WHERE e.estado IN {estados}" + sql_alcance
                         + " ORDER BY e.codigo", list(params or [])).fetchall():
        if e["estado"] == "encargo":
            de_hitos = por_hitos(con, e)
            if de_hitos is not None:
                lista.extend(de_hitos)
            else:
                lista.append(_encargo(e, horas_pendientes(con, e), e["responsable_id"], False))
            continue
        p = con.execute("SELECT horas_total, responsable_id FROM presupuestos WHERE expediente_id = ?"
                        " AND estado = 'enviado' ORDER BY version DESC LIMIT 1", (e["id"],)).fetchone()
        if p is not None:
            lista.append(_encargo(e, _d(p["horas_total"]), e["responsable_id"] or p["responsable_id"], True))
    return lista


def plan(con, hoy: date | None = None, *, provisionales: bool = False, sql_alcance: str = "",
         params: list | None = None) -> planificacion.Plan:
    hoy = hoy or date.today()
    lista = encargos(con, provisionales=provisionales, sql_alcance=sql_alcance, params=params)
    gente = personas.disponibilidad(con, planificacion.lunes_de(hoy), planificacion.HORIZONTE_MAXIMO)
    return planificacion.planificar(list(gente.values()), lista, hoy)


def mover(con, id_expediente: str, direccion: str) -> None:
    """Sube o baja un encargo en la cola de su responsable. Fija el orden de toda la cola tal como se ve."""
    if direccion not in ("subir", "bajar"):
        raise DatoInvalido("Dirección no válida.")
    e = con.execute("SELECT responsable_id FROM expedientes WHERE id = ?", (id_expediente,)).fetchone()
    if e is None:
        raise DatoInvalido("Ese expediente no existe.")
    if not e["responsable_id"]:
        raise DatoInvalido("Pon antes un responsable: el orden es el de su cola de trabajo.")
    cola = [x for x in planificacion.cola(encargos(con), e["responsable_id"]) if not x.paralelo]
    ids = list(dict.fromkeys(x.exp_id for x in cola))          # un expediente aunque vaya por hitos
    if id_expediente not in ids:
        raise DatoInvalido("Los encargos en paralelo no tienen orden en la cola.")
    i = ids.index(id_expediente)
    j = i - 1 if direccion == "subir" else i + 1
    if 0 <= j < len(ids):
        ids[i], ids[j] = ids[j], ids[i]
    with transaccion(con):
        for n, id_e in enumerate(ids, start=1):
            con.execute("UPDATE expedientes SET plan_orden = ?, modificado = ? WHERE id = ? AND plan_orden IS NOT ?",
                        (n, ahora(), id_e, n))


def quitar_orden(con, responsable_id: str) -> None:
    """Vuelve al orden automático (por fecha de entrega) en la cola de una persona."""
    with transaccion(con):
        con.execute("UPDATE expedientes SET plan_orden = NULL, modificado = ? WHERE responsable_id = ?"
                    " AND plan_orden IS NOT NULL", (ahora(), responsable_id))


def proponer_al_aceptar(con, id_presupuesto: str) -> None:
    """Al aceptar un presupuesto: si el expediente no tiene responsable, el del presupuesto; si no tiene fecha de
    entrega y el presupuesto dice un plazo en semanas, la fecha de aceptación más ese plazo."""
    from datetime import timedelta

    p = con.execute("SELECT expediente_id, responsable_id, entrada, fecha_respuesta FROM presupuestos WHERE id = ?",
                    (id_presupuesto,)).fetchone()
    e = con.execute("SELECT responsable_id, fecha_entrega FROM expedientes WHERE id = ?",
                    (p["expediente_id"],)).fetchone()
    cambios = {}
    if not e["responsable_id"] and p["responsable_id"]:
        cambios["responsable_id"] = p["responsable_id"]
    from .hitos import proxima_entrega

    plazo = json.loads(p["entrada"]).get("plazo_semanas")
    entrega = proxima_entrega(con, p["expediente_id"])
    if not entrega and plazo and p["fecha_respuesta"]:          # presupuestos anteriores a P3C
        entrega = (date.fromisoformat(p["fecha_respuesta"]) + timedelta(weeks=float(plazo))).isoformat()
    if not e["fecha_entrega"] and entrega:
        cambios["fecha_entrega"] = cambios["fecha_entrega_inicial"] = entrega
    if cambios:
        con.execute(f"UPDATE expedientes SET {', '.join(f'{c} = ?' for c in cambios)} WHERE id = ?",
                    [*cambios.values(), p["expediente_id"]])
