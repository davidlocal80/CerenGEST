"""Fechas, meses y trimestres (repaso de noviembre, F3): lo que estaba copiado en varios módulos.

Las fechas van como texto ISO (`AAAA-MM-DD`), los meses como `AAAA-MM` y los trimestres como `AAAA-nT`.
"""

from __future__ import annotations

import calendar
import re
from datetime import date

from .terceros import DatoInvalido


# --- Una fecha escrita por una persona -----------------------------------------------------------------------------------

def leer(texto, campo: str = "fecha", *, obligatoria: bool = False, hoy_si_falta: bool = False) -> str | None:
    """«2026-11-24» (lo que manda una casilla de fecha) → la misma fecha en ISO. Vacío: hoy (`hoy_si_falta`), error
    (`obligatoria`) o None."""
    texto = str(texto or "").strip()
    if not texto:
        if hoy_si_falta:
            return date.today().isoformat()
        if obligatoria:
            raise DatoInvalido("Falta la fecha.", campo=campo)
        return None
    try:
        return date.fromisoformat(texto).isoformat()
    except ValueError as exc:
        raise DatoInvalido("Fecha no válida (AAAA-MM-DD).", campo=campo) from exc


# --- Meses ----------------------------------------------------------------------------------------------------------------

def leer_mes(texto, campo: str = "mes") -> str:
    """«2026-3» o «2026-03» → «2026-03»."""
    try:
        anio, mes = (int(x) for x in str(texto or "").split("-"))
        date(anio, mes, 1)
    except ValueError as exc:
        raise DatoInvalido("Mes no válido (AAAA-MM).", campo=campo) from exc
    return f"{anio:04d}-{mes:02d}"


def dias_del_mes(mes: str) -> tuple[date, date]:
    """El primer y el último día de un mes «AAAA-MM»."""
    anio, m = (int(x) for x in mes.split("-"))
    return date(anio, m, 1), date(anio, m, calendar.monthrange(anio, m)[1])


def fin_de_mes(mes: str) -> str:
    return dias_del_mes(mes)[1].isoformat()


def ultimo_dia(d: date) -> date:
    return date(d.year, d.month, calendar.monthrange(d.year, d.month)[1])


def mes_anterior(mes: str) -> str:
    anio, m = (int(x) for x in mes.split("-"))
    return f"{anio - 1:04d}-12" if m == 1 else f"{anio:04d}-{m - 1:02d}"


def meses(desde: str, hasta: str) -> list[str]:
    """Los meses de `desde` a `hasta`, los dos incluidos."""
    lista, m = [], leer_mes(desde)
    hasta = leer_mes(hasta)
    while m <= hasta:
        lista.append(m)
        anio, n = (int(x) for x in m.split("-"))
        m = f"{anio + 1:04d}-01" if n == 12 else f"{anio:04d}-{n + 1:02d}"
    return lista


# --- Trimestres ------------------------------------------------------------------------------------------------------------

def trimestre_fechas(trimestre: str) -> tuple[str, str]:
    """«2026-3T» → ('2026-07-01', '2026-09-30')."""
    m = re.fullmatch(r"(\d{4})-([1-4])T", (trimestre or "").strip())
    if not m:
        raise DatoInvalido("El trimestre debe ser AAAA-nT (p. ej. 2026-3T).")
    anio, t = int(m.group(1)), int(m.group(2))
    return f"{anio}-{3 * t - 2:02d}-01", ultimo_dia(date(anio, 3 * t, 1)).isoformat()


def trimestre_de(d: date | str) -> tuple[int, str]:
    """El trimestre de una fecha: (2026, «3T»)."""
    d = date.fromisoformat(d) if isinstance(d, str) else d
    return d.year, f"{(d.month - 1) // 3 + 1}T"
