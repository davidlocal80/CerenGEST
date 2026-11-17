"""Planificación de encargos (P3, C7c). Lógica pura: recibe datos y devuelve el plan, sin tocar la base.

Reglas (decididas con David el 17/11/2026):

- Capacidad semanal de una persona = horas semanales × parte facturable, quitando 1/5 por cada día laborable
  (lunes a viernes) que sea festivo o esté de ausencia.
- Cada persona tiene su cola de encargos. Van primero los que tienen orden manual (en ese orden) y después los
  demás por fecha de entrega (los que no tienen, al final, por código). Los presupuestos pendientes (provisionales)
  van siempre detrás de los encargos.
- Cada semana, primero avanzan los encargos «en paralelo» (cada uno con sus horas por semana) y la capacidad que
  queda se reparte por la cola: cada encargo toma lo que necesite, sin pasar de sus horas por semana si las tiene,
  y lo que sobre pasa al siguiente.
- Un encargo no empieza antes de su fecha «no empezar antes de» (desde la semana que la contiene).
- Fin previsto = viernes de la última semana con horas. Holgura = entrega − fin: «retraso» si es negativa,
  «ajustado» si es de menos de 7 días, «ok» en lo demás.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal

CERO = Decimal(0)
HORIZONTE_MAXIMO = 520            # semanas (10 años): lo que no acabe antes queda «sin fin previsto»
ESCALAS = {"semanas": "16 semanas", "meses": "12 meses", "trimestres": "3 años"}


@dataclass(frozen=True)
class Persona:
    id: str
    nombre: str
    horas_semana: Decimal
    pct_facturable: Decimal = Decimal(1)
    dias_libres: frozenset = frozenset()          # fechas (date) de festivos y ausencias


@dataclass
class Encargo:
    id: str
    codigo: str
    titulo: str
    persona_id: str | None
    horas_pendientes: Decimal
    fecha_entrega: date | None = None
    orden: int | None = None
    no_antes: date | None = None
    horas_semana: Decimal | None = None
    paralelo: bool = False
    provisional: bool = False                     # presupuesto aún sin aceptar
    expediente_id: str | None = None              # P3C: si el encargo es un hito, su expediente
    etiqueta: str = ""                            # P3C: nombre del hito («Proyecto básico»)
    # Resultado
    horas: dict[int, Decimal] = field(default_factory=dict)   # nº de semana → horas
    inicio: date | None = None
    fin: date | None = None

    @property
    def exp_id(self) -> str:
        return self.expediente_id or self.id

    @property
    def holgura(self) -> int | None:
        if self.fin is None or self.fecha_entrega is None:
            return None
        return (self.fecha_entrega - self.fin).days

    @property
    def aviso(self) -> str | None:
        h = self.holgura
        if h is None:
            return "sin_fin" if self.horas_pendientes > 0 and self.fin is None and self.persona_id else None
        return "retraso" if h < 0 else "ajustado" if h < 7 else "ok"


@dataclass
class Plan:
    desde: date                                     # lunes de la primera semana
    encargos: list[Encargo]
    personas: list[Persona]
    capacidad: dict[str, dict[int, Decimal]]        # persona → semana → horas disponibles
    usado: dict[str, dict[int, Decimal]]            # persona → semana → horas asignadas
    semanas: int                                    # semanas calculadas

    def lunes(self, semana: int) -> date:
        return self.desde + timedelta(weeks=semana)

    def cap(self, persona_id: str, semana: int) -> Decimal:
        """Horas disponibles de la persona esa semana (calculadas aunque no tenga nada que hacer)."""
        if semana in self.capacidad.get(persona_id, {}):
            return self.capacidad[persona_id][semana]
        persona = next((p for p in self.personas if p.id == persona_id), None)
        return capacidad(persona, self.lunes(semana)) if persona else CERO

    def carga(self, persona_id: str, semana: int) -> Decimal | None:
        """Carga de la semana en tanto por uno de la capacidad (None si no hay capacidad)."""
        cap = self.cap(persona_id, semana)
        usado = self.usado.get(persona_id, {}).get(semana, CERO)
        if not cap:
            return None if not usado else Decimal(1)
        return usado / cap

    def sin_responsable(self) -> list[Encargo]:
        ids = {p.id for p in self.personas}
        return [e for e in self.encargos if e.persona_id not in ids]


def lunes_de(d: date) -> date:
    return d - timedelta(days=d.weekday())


def capacidad(persona: Persona, lunes: date) -> Decimal:
    laborables = sum(1 for i in range(5) if lunes + timedelta(days=i) not in persona.dias_libres)
    return persona.horas_semana * persona.pct_facturable * laborables / 5


def _clave_cola(e: Encargo):
    return (e.provisional, e.orden is None, e.orden or 0, e.fecha_entrega is None,
            e.fecha_entrega or date.max, e.codigo, e.etiqueta)


def cola(encargos: list[Encargo], persona_id: str) -> list[Encargo]:
    """Encargos de una persona en el orden en que se atienden."""
    return sorted((e for e in encargos if e.persona_id == persona_id), key=_clave_cola)


def planificar(personas: list[Persona], encargos: list[Encargo], hoy: date,
               horizonte: int = HORIZONTE_MAXIMO) -> Plan:
    desde = lunes_de(hoy)
    plan = Plan(desde=desde, encargos=encargos, personas=personas, capacidad={}, usado={}, semanas=0)
    for persona in personas:
        pendientes = {e.id: e.horas_pendientes for e in encargos if e.persona_id == persona.id}
        en_cola = cola(encargos, persona.id)
        paralelos = [e for e in en_cola if e.paralelo and e.horas_semana]
        secuenciales = [e for e in en_cola if e not in paralelos]
        cap_p, uso_p = plan.capacidad.setdefault(persona.id, {}), plan.usado.setdefault(persona.id, {})
        semana = 0
        while semana < horizonte and any(h > 0 for h in pendientes.values()):
            lunes = desde + timedelta(weeks=semana)
            libre = cap_p[semana] = capacidad(persona, lunes)
            for e in paralelos + secuenciales:
                if libre <= 0:
                    break
                if pendientes[e.id] <= 0 or (e.no_antes and e.no_antes > lunes + timedelta(days=6)):
                    continue
                toma = min(pendientes[e.id], libre, e.horas_semana or libre)
                if toma <= 0:
                    continue
                e.horas[semana] = toma
                if e.inicio is None:
                    e.inicio = max(lunes, e.no_antes) if e.no_antes else lunes
                pendientes[e.id] -= toma
                libre -= toma
                if pendientes[e.id] <= 0:
                    e.fin = lunes + timedelta(days=4)
            uso_p[semana] = cap_p[semana] - libre
            semana += 1
        plan.semanas = max(plan.semanas, semana)
    return plan


# --- Columnas de la pantalla ---------------------------------------------------------------

@dataclass
class Columna:
    etiqueta: str
    desde: date                                     # primer día incluido
    hasta: date                                     # último día incluido
    semanas: list[int]                              # semanas del plan que caen en ella

    def contiene(self, d: date | None) -> bool:
        return d is not None and self.desde <= d <= self.hasta


_MESES = ("ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic")


def columnas(plan: Plan, escala: str = "semanas") -> list[Columna]:
    """16 semanas, 12 meses o 12 trimestres (3 años) desde la semana actual. Cada semana del plan cuenta en la
    columna que contiene su lunes."""
    d0 = plan.desde
    cols: list[Columna] = []
    if escala == "meses" or escala == "trimestres":
        paso = 1 if escala == "meses" else 3
        anio, mes = d0.year, (d0.month - 1) // paso * paso + 1
        for _ in range(12):
            inicio = date(anio, mes, 1)
            mes2, anio2 = mes + paso, anio
            if mes2 > 12:
                mes2, anio2 = mes2 - 12, anio + 1
            fin = date(anio2, mes2, 1) - timedelta(days=1)
            etiqueta = (f"{_MESES[mes - 1]} {anio % 100:02d}" if paso == 1
                        else f"{(mes - 1) // 3 + 1}T {anio % 100:02d}")
            cols.append(Columna(etiqueta, max(inicio, d0), fin, []))
            anio, mes = anio2, mes2
    else:
        for s in range(16):
            lunes = d0 + timedelta(weeks=s)
            cols.append(Columna(f"{lunes.day}/{lunes.month}", lunes, lunes + timedelta(days=6), []))
    for c in cols:
        primera = max(0, (c.desde - d0).days // 7 + (1 if (c.desde - d0).days % 7 else 0))
        s = primera
        while d0 + timedelta(weeks=s) <= c.hasta:
            c.semanas.append(s)
            s += 1
    return cols


def horas_en(e: Encargo, col: Columna) -> Decimal:
    return sum((e.horas.get(s, CERO) for s in col.semanas), CERO)


def carga_en(plan: Plan, persona_id: str, col: Columna) -> Decimal | None:
    cap = sum((plan.cap(persona_id, s) for s in col.semanas), CERO)
    usado = sum((plan.usado.get(persona_id, {}).get(s, CERO) for s in col.semanas), CERO)
    if not cap:
        return None
    return usado / cap


def porcentaje(x: Decimal | None) -> int | None:
    return None if x is None else int((x * 100).quantize(Decimal(1), rounding=ROUND_HALF_UP))
