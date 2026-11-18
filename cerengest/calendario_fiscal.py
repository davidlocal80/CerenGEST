"""P17: calendario de impuestos de la agenda (hasta que exista el archivo de límites del año de P16).

Cada fila es (ejercicio, modelo, periodo, fecha límite). Un ejercicio sin filas guardadas usa el calendario de
partida, calculado sin escribir nada; al guardarlo, las filas guardadas mandan (quitar un modelo = no se presenta).
Si el día cae en sábado, domingo o festivo, la agenda enseña el siguiente día hábil.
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
        limpias.append((anio, modelo, periodo, fecha))
    with transaccion(con):
        actuales = {(m, p) for m, p in con.execute(
            "SELECT modelo, periodo FROM agenda_calendario_fiscal WHERE anio = ?", (anio,))}
        nuevas = {(m, p) for _, m, p, _ in limpias}
        for m, p in actuales - nuevas:
            con.execute("DELETE FROM agenda_calendario_fiscal WHERE anio = ? AND modelo = ? AND periodo = ?",
                        (anio, m, p))
        for fila in limpias:
            con.execute("INSERT INTO agenda_calendario_fiscal (anio, modelo, periodo, fecha) VALUES (?, ?, ?, ?)"
                        " ON CONFLICT (anio, modelo, periodo) DO UPDATE SET fecha = excluded.fecha"
                        " WHERE fecha <> excluded.fecha", fila)


def festivos(con, desde: date, hasta: date) -> set[date]:
    return {date.fromisoformat(f[0]) for f in con.execute(
        "SELECT fecha FROM festivos WHERE fecha BETWEEN ? AND ?", (desde.isoformat(), hasta.isoformat()))}


def habil(fecha: date, no_habiles: set[date]) -> date:
    """El mismo día o el siguiente que no sea sábado, domingo ni festivo."""
    while fecha.weekday() >= 5 or fecha in no_habiles:
        fecha += timedelta(days=1)
    return fecha
