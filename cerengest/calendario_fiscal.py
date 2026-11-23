"""P17: calendario de impuestos de la agenda. Se queda en su tabla (P16: el archivo de límites del año lleva importes y
porcentajes, no fechas; las fechas se revisan cada enero en la agenda).

Cada fila es (ejercicio, modelo, periodo, fecha límite). Un ejercicio sin filas guardadas usa el calendario de
partida, calculado sin escribir nada; al guardarlo, las filas guardadas mandan (quitar un modelo = no se presenta).
Si el día cae en sábado, domingo o festivo, la agenda enseña el siguiente día hábil.

Fechas de partida comprobadas en el calendario del contribuyente de 2026 de la sede de la AEAT (18/11/2026): 303, 111
y 349 hasta el 20 de abril, julio y octubre; 4T del 303 y del 349 hasta el 30 de enero y del 111 hasta el 20; 390
hasta el 30 de enero; 190 y 184 hasta el 31 de enero (2 de febrero en 2026, por caer en sábado); 347 hasta el último
día de febrero (2 de marzo en 2026). Domiciliación del pago (303 y 111): hasta el 15 del mes; en el 4T, el 15 de enero
el 111 y el 25 de enero el 303 (regla general de la sede; en 2026 la sede dio el 27, que se puede escribir a mano).
"""

from __future__ import annotations

import calendar
from datetime import date, timedelta

from .bd import transaccion
from .terceros import DatoInvalido

TRIMESTRES = ("1T", "2T", "3T", "4T")
NOMBRES = {"303": "IVA", "111": "retenciones", "349": "intracomunitarias", "390": "resumen anual de IVA",
           "190": "resumen anual de retenciones", "184": "atribución de rentas", "347": "operaciones con terceros"}


def _fin_de_febrero(anio: int) -> date:
    return date(anio, 2, calendar.monthrange(anio, 2)[1])


def _trimestrales(anio: int, dia_4t: int) -> list[tuple[str, date]]:
    return [("1T", date(anio, 4, 20)), ("2T", date(anio, 7, 20)), ("3T", date(anio, 10, 20)),
            ("4T", date(anio + 1, 1, dia_4t))]


def de_partida(con, anio: int) -> list[tuple[str, str, str]]:
    """[(modelo, periodo, fecha)] de partida del ejercicio `anio`: solo los modelos que presenta la entidad."""
    filas = [("303", p, f) for p, f in _trimestrales(anio, 30)]
    filas += [("111", p, f) for p, f in _trimestrales(anio, 20)]
    # El 349 solo si la entidad lo ha presentado alguna vez (tiene operaciones intracomunitarias).
    if con.execute("SELECT 1 FROM presentaciones WHERE modelo = '349' LIMIT 1").fetchone():
        filas += [("349", p, f) for p, f in _trimestrales(anio, 30)]
    filas += [("390", "0A", date(anio + 1, 1, 30)), ("190", "0A", date(anio + 1, 1, 31)),
              ("347", "0A", _fin_de_febrero(anio + 1))]
    tipo = con.execute("SELECT valor FROM metadatos WHERE clave = 'tipo'").fetchone()
    if tipo and tipo[0] == "comunidad_bienes":
        filas.append(("184", "0A", date(anio + 1, 1, 31)))
    return sorted(((m, p, f.isoformat()) for m, p, f in filas), key=lambda x: (x[2], x[0]))


CON_DOMICILIACION = ("303", "111")


def domiciliacion_de_partida(modelo: str, periodo: str, anio: int) -> str | None:
    if modelo not in CON_DOMICILIACION:
        return None
    if periodo == "4T":
        return date(anio + 1, 1, 25 if modelo == "303" else 15).isoformat()
    mes = {"1T": 4, "2T": 7, "3T": 10}.get(periodo)
    return date(anio, mes, 15).isoformat() if mes else None


def domiciliaciones(con, anio: int) -> dict[tuple[str, str], str | None]:
    """Último día para domiciliar el pago de cada modelo del ejercicio (None = no se domicilia)."""
    if guardado(con, anio):
        return {(m, p): d for m, p, d in con.execute(
            "SELECT modelo, periodo, domiciliacion FROM agenda_calendario_fiscal WHERE anio = ?", (anio,))}
    return {(m, p): domiciliacion_de_partida(m, p, anio) for m, p, _ in de_partida(con, anio)}


def guardado(con, anio: int) -> bool:
    return con.execute("SELECT 1 FROM agenda_calendario_fiscal WHERE anio = ? LIMIT 1", (anio,)).fetchone() is not None


def del_ejercicio(con, anio: int) -> list[tuple[str, str, str]]:
    filas = con.execute("SELECT modelo, periodo, fecha FROM agenda_calendario_fiscal WHERE anio = ?"
                        " ORDER BY fecha, modelo", (anio,)).fetchall()
    return [tuple(f) for f in filas] if filas else de_partida(con, anio)


def guardar(con, anio, filas: list[dict]) -> None:
    """Sustituye el calendario del ejercicio. `filas`: [{modelo, periodo, fecha, quitar}]."""
    try:
        anio = int(anio)
    except (TypeError, ValueError) as exc:
        raise DatoInvalido("Ejercicio no válido.") from exc
    limpias = []
    for f in filas:
        if f.get("quitar"):
            continue
        modelo, periodo = (f.get("modelo") or "").strip(), (f.get("periodo") or "").strip()
        if modelo not in NOMBRES or periodo not in (*TRIMESTRES, "0A"):
            raise DatoInvalido("Modelo o periodo no válido.", campo="calendario")
        try:
            fecha = date.fromisoformat(f.get("fecha") or "").isoformat()
        except ValueError as exc:
            raise DatoInvalido(f"Modelo {modelo} {periodo}: la fecha no es válida.", campo="calendario") from exc
        domiciliacion = None
        if (f.get("domiciliacion") or "").strip():
            try:
                domiciliacion = date.fromisoformat(f["domiciliacion"].strip()).isoformat()
            except ValueError as exc:
                raise DatoInvalido(f"Modelo {modelo} {periodo}: la fecha de domiciliación no es válida.",
                                   campo="calendario") from exc
            if domiciliacion > fecha:
                raise DatoInvalido(f"Modelo {modelo} {periodo}: la domiciliación acaba después del plazo.",
                                   campo="calendario")
        limpias.append((anio, modelo, periodo, fecha, domiciliacion))
    with transaccion(con):
        actuales = {(m, p) for m, p in con.execute(
            "SELECT modelo, periodo FROM agenda_calendario_fiscal WHERE anio = ?", (anio,))}
        nuevas = {(m, p) for _, m, p, _, _ in limpias}
        for m, p in actuales - nuevas:
            con.execute("DELETE FROM agenda_calendario_fiscal WHERE anio = ? AND modelo = ? AND periodo = ?",
                        (anio, m, p))
        for fila in limpias:
            con.execute("INSERT INTO agenda_calendario_fiscal (anio, modelo, periodo, fecha, domiciliacion)"
                        " VALUES (?, ?, ?, ?, ?) ON CONFLICT (anio, modelo, periodo) DO UPDATE SET"
                        " fecha = excluded.fecha, domiciliacion = excluded.domiciliacion"
                        " WHERE fecha <> excluded.fecha OR domiciliacion IS NOT excluded.domiciliacion", fila)


def festivos(con, desde: date, hasta: date) -> set[date]:
    return {date.fromisoformat(f[0]) for f in con.execute(
        "SELECT fecha FROM festivos WHERE fecha BETWEEN ? AND ?", (desde.isoformat(), hasta.isoformat()))}


def habil(fecha: date, no_habiles: set[date]) -> date:
    """El mismo día o el siguiente que no sea sábado, domingo ni festivo."""
    while fecha.weekday() >= 5 or fecha in no_habiles:
        fecha += timedelta(days=1)
    return fecha
