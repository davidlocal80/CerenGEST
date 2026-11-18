"""P17: archivo de calendario (.ics, formato estándar iCalendar) con lo que el usuario ve en la agenda.

Escrito a mano, sin librerías. Cada evento lleva un identificador estable (`Evento.clave`), así al volver a importar
el archivo en Outlook o en el móvil se sustituyen en lugar de duplicarse. Las horas van sin zona («hora local»).
El archivo sale **sin el cifrado de CerenGEST**: la pantalla lo avisa antes.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from . import agenda


def _escapar(texto: str) -> str:
    return (texto or "").replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\r\n", "\\n") \
        .replace("\n", "\\n")


def _plegar(linea: str) -> list[str]:
    """Líneas de 75 octetos como máximo; las siguientes empiezan por un espacio."""
    trozos, actual = [], ""
    for c in linea:
        if len((actual + c).encode("utf-8")) > (75 if not trozos else 74):
            trozos.append(actual)
            actual = c
        else:
            actual += c
    trozos.append(actual)
    return [trozos[0]] + [" " + t for t in trozos[1:]]


def _dia(texto: str) -> str:
    return texto.replace("-", "")


def _momento(dia: str, hora: str) -> str:
    return f"{_dia(dia)}T{hora.replace(':', '')}00"


def texto(eventos: list[agenda.Evento], ahora: datetime | None = None) -> str:
    sello = (ahora or datetime.now(timezone.utc)).strftime("%Y%m%dT%H%M%SZ")
    lineas = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//CerenGEST//Agenda//ES", "CALSCALE:GREGORIAN",
              "METHOD:PUBLISH", "X-WR-CALNAME:CerenGEST"]
    for ev in eventos:
        lineas += ["BEGIN:VEVENT", f"UID:{ev.clave}@cerengest", f"DTSTAMP:{sello}",
                   f"SUMMARY:{_escapar(('✓ ' if ev.tachado else '') + ev.titulo)}"]
        if ev.hora_inicio and not ev.fecha_fin:
            lineas.append(f"DTSTART:{_momento(ev.fecha, ev.hora_inicio)}")
            if ev.hora_fin:
                lineas.append(f"DTEND:{_momento(ev.fecha, ev.hora_fin)}")
            else:
                inicio = datetime.fromisoformat(f"{ev.fecha}T{ev.hora_inicio}")
                lineas.append(f"DTEND:{(inicio + timedelta(hours=1)).strftime('%Y%m%dT%H%M%S')}")
        else:
            fin = date.fromisoformat(ev.ultimo_dia) + timedelta(days=1)       # el final no se incluye
            lineas += [f"DTSTART;VALUE=DATE:{_dia(ev.fecha)}", f"DTEND;VALUE=DATE:{fin.strftime('%Y%m%d')}",
                       "TRANSP:TRANSPARENT"]
        descripcion = " · ".join(x for x in (ev.nombre_clase, ev.codigo, ev.detalle) if x)
        lineas.append(f"DESCRIPTION:{_escapar(descripcion)}")
        if ev.lugar:
            lineas.append(f"LOCATION:{_escapar(ev.lugar)}")
        lineas.append(f"CATEGORIES:{_escapar(ev.nombre_clase)}")
        if ev.estado == "hecha":
            lineas.append("STATUS:CONFIRMED")
        lineas.append("END:VEVENT")
    lineas.append("END:VCALENDAR")
    salida = []
    for linea in lineas:
        salida += _plegar(linea)
    return "\r\n".join(salida) + "\r\n"


def exportar(con, usuario: str, desde: date, hasta: date, destino: Path, filtros: dict | None = None) -> int:
    """Escribe el archivo con lo que `usuario` ve entre las dos fechas. Devuelve cuántos eventos lleva."""
    lista = [ev for ev in agenda.eventos(con, desde, hasta, usuario, filtros) if ev.estado != "anulada"]
    destino.parent.mkdir(parents=True, exist_ok=True)
    destino.write_bytes(texto(lista).encode("utf-8"))
    return len(lista)
