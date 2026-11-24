"""Plan de la semana (P18): qué hace cada persona cada día, con sus horas frente a lo que puede.

No sustituye a la planificación por encargos (P3): la detalla. La capacidad de un día es la de la planificación
(horas semanales × parte facturable del año, entre cinco), a cero si ese día es festivo o la persona está ausente, y
menos lo que ya tiene comprometido en la agenda con hora (las anotaciones en que participa; sin hora de fin, una hora).
Las horas del día son las previstas de sus tareas con ese día previsto. Todo con `Decimal`.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from decimal import Decimal

from . import personas, planificacion

CERO = Decimal(0)
DIAS = ("lunes", "martes", "miércoles", "jueves", "viernes")


@dataclass
class Dia:
    fecha: date
    capacidad: Decimal               # lo que puede dedicar a tareas ese día (ya descontada la agenda)
    comprometido: Decimal            # horas de la agenda con hora
    libre: str = ""                  # «Festivo» o el motivo de la ausencia
    tareas: list = field(default_factory=list)

    @property
    def previstas(self) -> Decimal:
        return sum((Decimal(str(t["horas_previstas"] or 0)) for t in self.tareas), CERO)

    @property
    def sobrecargado(self) -> bool:
        return self.previstas > self.capacidad


@dataclass
class Fila:
    persona_id: str
    nombre: str
    dias: list[Dia]
    sin_dia: list = field(default_factory=list)      # tareas abiertas suyas sin día previsto

    @property
    def sin_nada(self) -> bool:
        return not any(d.tareas for d in self.dias)


def lunes_de(d: date) -> date:
    return planificacion.lunes_de(d)


def _horas_cita(hora_inicio: str, hora_fin: str | None) -> Decimal:
    ini = datetime.strptime(hora_inicio, "%H:%M")
    if not hora_fin:
        return Decimal(1)
    fin = datetime.strptime(hora_fin, "%H:%M")
    minutos = int((fin - ini).total_seconds() // 60)
    return Decimal(max(minutos, 0)) / 60


def comprometido(con, lunes: date) -> dict[tuple[str, str], Decimal]:
    """{(persona, día): horas} de las anotaciones con hora de lunes a viernes en que participa cada persona."""
    from . import agenda

    ctx = agenda.contexto(con, None)
    viernes = lunes + timedelta(days=4)
    resultado: dict[tuple[str, str], Decimal] = {}
    for ev in agenda._anotaciones(con, lunes, viernes, ctx, ver_todo=True):
        if not ev.hora_inicio or ev.fecha_fin:
            continue
        for p in ev.personas:
            clave = (p, ev.fecha)
            resultado[clave] = resultado.get(clave, CERO) + _horas_cita(ev.hora_inicio, ev.hora_fin)
    return resultado


def _libres(con, lunes: date) -> dict[tuple[str | None, str], str]:
    """{(persona o None si es de todos, día): por qué no trabaja}."""
    viernes = lunes + timedelta(days=4)
    libres: dict[tuple[str | None, str], str] = {}
    for f in con.execute("SELECT fecha FROM festivos WHERE fecha BETWEEN ? AND ?",
                         (lunes.isoformat(), viernes.isoformat())):
        libres[(None, f[0])] = "Festivo"
    for a in personas.ausencias_que_restan(con, lunes.isoformat(), viernes.isoformat()):
        d = max(date.fromisoformat(a["desde"]), lunes)
        fin = min(date.fromisoformat(a["hasta"]), viernes)
        while d <= fin:
            libres[(a["persona_id"], d.isoformat())] = personas.MOTIVOS_AUSENCIA.get(a["motivo"], "Ausente")
            d += timedelta(days=1)
    return libres


def plan(con, lunes: date, *, filtro: str = "", params=(), solo_persona: str | None = None) -> list[Fila]:
    """Una fila por persona activa (o solo `solo_persona`), con sus tareas de lunes a viernes.

    `filtro`/`params`: el alcance del usuario sobre `t.expediente_id` (las tareas que no ve no salen)."""
    from . import tareas

    lunes = lunes_de(lunes)
    viernes = lunes + timedelta(days=4)
    gente = personas.disponibilidad(con, lunes, 1)
    libres = _libres(con, lunes)
    agenda_horas = comprometido(con, lunes)
    lista = tareas.lista(con, filtro, params, estados=(*tareas.COLUMNAS,), desde=lunes.isoformat(),
                         hasta=viernes.isoformat())
    sin_dia = [t for t in tareas.lista(con, filtro, params, estados=tareas.ABIERTAS) if not t["dia_previsto"]]
    filas = []
    for p in gente.values():
        if solo_persona and p.id != solo_persona:
            continue
        por_dia = Decimal(str(p.horas_semana)) * p.pct_facturable / 5
        dias = []
        for i in range(5):
            d = lunes + timedelta(days=i)
            iso = d.isoformat()
            libre = libres.get((None, iso)) or libres.get((p.id, iso), "")
            ocupado = agenda_horas.get((p.id, iso), CERO)
            capacidad = CERO if libre else max(por_dia - ocupado, CERO)
            dias.append(Dia(d, capacidad, ocupado, libre,
                            [t for t in lista if t["persona_id"] == p.id and t["dia_previsto"] == iso]))
        filas.append(Fila(p.id, p.nombre, dias, [t for t in sin_dia if t["persona_id"] == p.id]))
    return filas


def sin_asignar(con, lunes: date, *, filtro: str = "", params=()) -> list:
    """Tareas con día previsto esta semana que no son de nadie."""
    from . import tareas

    lunes = lunes_de(lunes)
    return [t for t in tareas.lista(con, filtro, params, estados=tareas.ABIERTAS, desde=lunes.isoformat(),
                                    hasta=(lunes + timedelta(days=4)).isoformat()) if not t["persona_id"]]
