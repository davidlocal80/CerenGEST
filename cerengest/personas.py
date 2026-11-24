"""Personas del estudio (P3, C4): quién apunta horas, quién firma, colaboradores externos y su disponibilidad.

Se conservan las dos tablas de siempre y se enlazan:

- `personas_equipo`: personas del estudio que apuntan horas (jornada semanal, usuario si lo tiene).
- `tecnicos`: técnicos que firman. Los del estudio (`interno = 1`) apuntan a su persona con `persona_id`;
  los colaboradores externos (`interno = 0`) no tienen persona ni apuntan horas.

Disponibilidad: `festivos` del estudio y `ausencias` de cada persona. Coste por año: `personas_coste`
(coste anual en céntimos, horas de jornada al año y parte facturable).
"""

from __future__ import annotations

import unicodedata
from datetime import date, timedelta
from decimal import Decimal

from . import planificacion
from .bd import ahora, nuevo_id, transaccion
from .expedientes import leer_numero
from .terceros import DatoInvalido

MOTIVOS_AUSENCIA = {"vacaciones": "Vacaciones", "baja": "Baja", "formacion": "Formación", "teletrabajo": "Teletrabajo",
                    "otro": "Otro"}
# P18: solo las aprobadas restan capacidad, y el teletrabajo nunca (se trabaja, fuera del estudio).
QUE_RESTAN = "estado = 'aprobada' AND motivo <> 'teletrabajo'"
_DATOS_FIRMA = ("titulacion", "colegio", "num_colegiado", "nif")


def normalizar_nombre(nombre: str | None) -> str:
    """Minúsculas, sin tildes y con los espacios justos, para emparejar nombres escritos de dos maneras."""
    t = unicodedata.normalize("NFKD", nombre or "").encode("ascii", "ignore").decode()
    return " ".join(t.lower().split())


def _fecha(texto: str | None, campo: str) -> str:
    try:
        return date.fromisoformat((texto or "").strip()).isoformat()
    except ValueError as exc:
        raise DatoInvalido("Escribe una fecha válida.", campo=campo) from exc


def _decimal(texto, campo: str, nombre: str) -> Decimal:
    try:
        return leer_numero(str(texto))
    except Exception as exc:
        raise DatoInvalido(f"{nombre}: «{texto}» no es un número.", campo=campo) from exc


# --- Las tres listas de la pantalla ------------------------------------------------------

def del_estudio(con) -> list[dict]:
    """Personas del estudio con sus datos de firma, si firman."""
    filas = con.execute(
        """SELECT p.*, u.nombre AS usuario_nombre, t.id AS tecnico_id, t.titulacion, t.colegio, t.num_colegiado,
                  t.nif FROM personas_equipo p
           LEFT JOIN usuarios u ON u.id = p.usuario_id
           LEFT JOIN tecnicos t ON t.persona_id = p.id
           ORDER BY p.activo DESC, p.nombre COLLATE NOCASE""").fetchall()
    return [dict(f) for f in filas]


def tecnicos_sin_persona(con):
    """Técnicos del estudio (firman) que no están enlazados con ninguna persona: hay que enlazarlos a mano."""
    return con.execute("SELECT * FROM tecnicos WHERE interno = 1 AND persona_id IS NULL"
                       " ORDER BY nombre COLLATE NOCASE").fetchall()


def colaboradores_externos(con):
    return con.execute("SELECT * FROM tecnicos WHERE interno = 0 ORDER BY activo DESC, nombre COLLATE NOCASE"
                       ).fetchall()


# --- Altas y cambios ---------------------------------------------------------------------

def _datos_firma(datos: dict) -> dict:
    return {k: (datos.get(k) or "").strip() or None for k in _DATOS_FIRMA}


def crear(con, nombre: str, *, rol: str | None = None, horas_semana="40", usuario_id: str | None = None,
          firma: bool = False, **datos_firma) -> str:
    """Alta de una persona del estudio. Si firma, también su ficha de técnico del estudio, enlazada."""
    from . import horas

    nombre = (nombre or "").strip()
    if not nombre:
        raise DatoInvalido("El nombre es obligatorio.", campo="nombre")
    with transaccion(con):
        id_persona = horas.crear_persona(con, nombre, rol, horas_semana or 40, usuario_id=usuario_id)
        if firma:
            _guardar_firma(con, id_persona, nombre, _datos_firma(datos_firma))
    return id_persona


def _guardar_firma(con, id_persona: str, nombre: str, firma: dict) -> None:
    from . import terceros as ter

    fila = con.execute("SELECT id FROM tecnicos WHERE persona_id = ?", (id_persona,)).fetchone()
    if fila:
        if firma.get("nif"):
            ter._preparar_nif(firma)
            firma.pop("tipo_persona", None)
        sets = ", ".join(f"{k} = ?" for k in firma)
        con.execute(f"UPDATE tecnicos SET {sets}, nombre = ?, interno = 1, activo = 1, modificado = ? WHERE id = ?",
                    [*firma.values(), nombre, ahora(), fila[0]])
    else:
        id_tecnico = ter.crear_tecnico(con, nombre=nombre, interno=1, **{k: v for k, v in firma.items() if v})
        con.execute("UPDATE tecnicos SET persona_id = ? WHERE id = ?", (id_persona, id_tecnico))


def modificar(con, id_persona: str, *, rol=None, horas_semana=None, activo=None, firma: bool | None = None,
              **datos_firma) -> None:
    """Cambia los datos de la persona y, si se indica, los de firma (firma=False la da de baja como firmante)."""
    from . import horas

    fila = con.execute("SELECT nombre FROM personas_equipo WHERE id = ?", (id_persona,)).fetchone()
    if fila is None:
        raise DatoInvalido("Esa persona no existe.")
    with transaccion(con):
        horas.modificar_persona(con, id_persona, rol=rol, horas_semana=horas_semana, activo=activo)
        if firma:
            _guardar_firma(con, id_persona, fila[0], _datos_firma(datos_firma))
        elif firma is False:
            con.execute("UPDATE tecnicos SET activo = 0, modificado = ? WHERE persona_id = ?", (ahora(), id_persona))


def enlazar(con, id_tecnico: str, id_persona: str | None) -> None:
    """Enlaza a mano un técnico del estudio con su persona (None lo desenlaza)."""
    t = con.execute("SELECT interno FROM tecnicos WHERE id = ?", (id_tecnico,)).fetchone()
    if t is None:
        raise DatoInvalido("Ese técnico no existe.")
    if id_persona:
        if not con.execute("SELECT 1 FROM personas_equipo WHERE id = ?", (id_persona,)).fetchone():
            raise DatoInvalido("Esa persona no existe.", campo="persona_id")
        otra = con.execute("SELECT nombre FROM tecnicos WHERE persona_id = ? AND id <> ?",
                           (id_persona, id_tecnico)).fetchone()
        if otra:
            raise DatoInvalido(f"Esa persona ya está enlazada con «{otra[0]}».", campo="persona_id")
    with transaccion(con):
        con.execute("UPDATE tecnicos SET persona_id = ?, interno = CASE WHEN ? IS NULL THEN interno ELSE 1 END,"
                    " modificado = ? WHERE id = ?", (id_persona or None, id_persona or None, ahora(), id_tecnico))


def crear_colaborador(con, nombre: str, **datos) -> str:
    """Colaborador externo: técnico que firma con el estudio pero no es del estudio ni apunta horas."""
    from . import terceros as ter

    if not (nombre or "").strip():
        raise DatoInvalido("El nombre es obligatorio.", campo="nombre")
    return ter.crear_tecnico(con, nombre=nombre.strip(), interno=0,
                             **{k: v.strip() for k, v in datos.items() if k in _DATOS_FIRMA and v and v.strip()})


def cambiar_activo_tecnico(con, id_tecnico: str, activo: bool) -> None:
    with transaccion(con):
        con.execute("UPDATE tecnicos SET activo = ?, modificado = ? WHERE id = ?",
                    (1 if activo else 0, ahora(), id_tecnico))


# --- Festivos y ausencias -----------------------------------------------------------------

def festivos(con, anio: int | None = None):
    if anio is None:
        return con.execute("SELECT * FROM festivos ORDER BY fecha").fetchall()
    return con.execute("SELECT * FROM festivos WHERE fecha LIKE ? ORDER BY fecha", (f"{anio}-%",)).fetchall()


def anadir_festivo(con, fecha: str, nombre: str) -> None:
    fecha = _fecha(fecha, "fecha")
    if not (nombre or "").strip():
        raise DatoInvalido("Escribe el nombre del festivo.", campo="nombre")
    with transaccion(con):
        con.execute("INSERT INTO festivos (fecha, nombre) VALUES (?, ?)"
                    " ON CONFLICT(fecha) DO UPDATE SET nombre = excluded.nombre", (fecha, nombre.strip()))


def quitar_festivo(con, fecha: str) -> None:
    with transaccion(con):
        con.execute("DELETE FROM festivos WHERE fecha = ?", (fecha,))


def copiar_festivos(con, anio: int) -> int:
    """Copia al año `anio` los festivos del anterior, en el mismo día y mes. Solo si el año está vacío.

    Los festivos que cambian de fecha (Semana Santa…) hay que corregirlos a mano después."""
    if festivos(con, anio):
        raise DatoInvalido(f"{anio} ya tiene festivos: no se copia encima.")
    copiados = 0
    with transaccion(con):
        for f in festivos(con, anio - 1):
            d = date.fromisoformat(f["fecha"])
            try:
                nueva = d.replace(year=anio)
            except ValueError:            # 29 de febrero
                continue
            con.execute("INSERT OR IGNORE INTO festivos (fecha, nombre) VALUES (?, ?)", (nueva.isoformat(), f["nombre"]))
            copiados += 1
    return copiados


def ausencias(con, persona_id: str | None = None, desde: str | None = None):
    sql = ("SELECT a.*, p.nombre AS persona FROM ausencias a JOIN personas_equipo p ON p.id = a.persona_id"
           " WHERE 1 = 1")
    params: list = []
    if persona_id:
        sql += " AND a.persona_id = ?"
        params.append(persona_id)
    if desde:
        sql += " AND a.hasta >= ?"
        params.append(desde)
    return con.execute(sql + " ORDER BY a.desde, p.nombre", params).fetchall()


def ausencias_que_restan(con, desde: str, hasta: str, persona_id: str | None = None):
    """Las ausencias que quitan capacidad entre esos días (P18: la planificación, el plan de la semana y los avisos de
    la agenda las leen de aquí)."""
    sql = f"SELECT * FROM ausencias WHERE {QUE_RESTAN} AND hasta >= ? AND desde <= ?"
    params: list = [desde, hasta]
    if persona_id:
        sql += " AND persona_id = ?"
        params.append(persona_id)
    return con.execute(sql + " ORDER BY desde", params).fetchall()


def anadir_ausencia(con, persona_id: str, desde: str, hasta: str, motivo: str, nota: str | None = None, *,
                    estado: str = "aprobada", pedida_por: str | None = None) -> str:
    """Apunta una ausencia. `estado`: «aprobada» o, si hace falta el visto bueno de un socio, «solicitada» (P18)."""
    if not con.execute("SELECT 1 FROM personas_equipo WHERE id = ?", (persona_id or "",)).fetchone():
        raise DatoInvalido("Elige la persona.", campo="persona_id")
    desde, hasta = _fecha(desde, "desde"), _fecha(hasta or desde, "hasta")
    if hasta < desde:
        raise DatoInvalido("La fecha final es anterior a la inicial.", campo="hasta")
    if motivo not in MOTIVOS_AUSENCIA:
        raise DatoInvalido("Elige el motivo.", campo="motivo")
    id_a = nuevo_id()
    with transaccion(con):
        con.execute("INSERT INTO ausencias (id, persona_id, desde, hasta, motivo, nota, estado, pedida_por)"
                    " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                    (id_a, persona_id, desde, hasta, motivo, (nota or "").strip() or None, estado, pedida_por))
    return id_a


def cambiar_ausencia(con, id_ausencia: str, desde: str, hasta: str, *, volver_a_pedir: bool = False) -> None:
    """P17: cambia las fechas de una ausencia (desde la agenda). P18: con `volver_a_pedir` (quien no es socio, con el
    visto bueno encendido), vuelve a quedar solicitada."""
    if not con.execute("SELECT 1 FROM ausencias WHERE id = ?", (id_ausencia or "",)).fetchone():
        raise DatoInvalido("Esa ausencia no existe.")
    desde, hasta = _fecha(desde, "desde"), _fecha(hasta or desde, "hasta")
    if hasta < desde:
        raise DatoInvalido("La fecha final es anterior a la inicial.", campo="hasta")
    with transaccion(con):
        con.execute("UPDATE ausencias SET desde = ?, hasta = ? WHERE id = ?", (desde, hasta, id_ausencia))
        if volver_a_pedir:
            con.execute("UPDATE ausencias SET estado = 'solicitada', resuelta_por = NULL, resuelta_fecha = NULL,"
                        " nota_resolucion = NULL WHERE id = ? AND estado <> 'solicitada'", (id_ausencia,))


def quitar_ausencia(con, id_ausencia: str) -> None:
    with transaccion(con):
        con.execute("DELETE FROM ausencias WHERE id = ?", (id_ausencia,))


# --- Coste por persona y año ---------------------------------------------------------------

def guardar_coste(con, persona_id: str, anio: int, coste_anual, jornada_h, pct_facturable) -> None:
    """Coste anual (euros), horas de jornada al año y parte facturable (en %, «85» o «85 %»)."""
    from .contabilidad import a_centimos

    if not con.execute("SELECT 1 FROM personas_equipo WHERE id = ?", (persona_id,)).fetchone():
        raise DatoInvalido("Esa persona no existe.")
    try:
        cent = a_centimos(str(coste_anual))
    except Exception as exc:
        raise DatoInvalido(f"Coste anual: «{coste_anual}» no es un importe.", campo="coste_anual") from exc
    if cent < 0:
        raise DatoInvalido("El coste anual no puede ser negativo.", campo="coste_anual")
    jornada = _decimal(jornada_h, "jornada_h", "Horas de jornada al año")
    if jornada <= 0:
        raise DatoInvalido("Las horas de jornada al año tienen que ser más de 0.", campo="jornada_h")
    pct = _decimal(str(pct_facturable).replace("%", "").strip(), "pct_facturable", "Parte facturable") / 100
    if not (0 < pct <= 1):
        raise DatoInvalido("La parte facturable va de 1 a 100 %.", campo="pct_facturable")
    with transaccion(con):
        con.execute(
            """INSERT INTO personas_coste (persona_id, anio, coste_anual_cent, jornada_h, pct_facturable)
               VALUES (?, ?, ?, ?, ?) ON CONFLICT(persona_id, anio) DO UPDATE SET
               coste_anual_cent = excluded.coste_anual_cent, jornada_h = excluded.jornada_h,
               pct_facturable = excluded.pct_facturable""",
            (persona_id, int(anio), cent, float(jornada), float(pct)))


def quitar_coste(con, persona_id: str, anio: int) -> None:
    with transaccion(con):
        con.execute("DELETE FROM personas_coste WHERE persona_id = ? AND anio = ?", (persona_id, int(anio)))


def anio_de_costes(con, anio: int) -> int | None:
    """El año cuyos costes por persona valen para `anio`: el mismo o el último anterior que los tenga."""
    fila = con.execute("SELECT MAX(anio) FROM personas_coste WHERE anio <= ?", (anio,)).fetchone()
    return fila[0]


def costes(con, anio: int):
    """Costes por persona de ese año exacto, con el nombre."""
    return con.execute(
        """SELECT c.*, p.nombre FROM personas_coste c JOIN personas_equipo p ON p.id = c.persona_id
           WHERE c.anio = ? ORDER BY p.nombre COLLATE NOCASE""", (anio,)).fetchall()


def coste_hora_cent(fila) -> Decimal:
    """Coste hora de una fila de `personas_coste` = coste anual / (jornada × % facturable), en **céntimos**."""
    horas = Decimal(str(fila["jornada_h"])) * Decimal(str(fila["pct_facturable"]))
    return Decimal(fila["coste_anual_cent"]) / horas if horas else Decimal(0)


def coste_hora_euros(fila) -> Decimal:
    """Lo mismo que `coste_hora_cent`, en **euros** (para enseñarlo)."""
    return coste_hora_cent(fila) / 100


class CostesHora:
    """Coste hora de cada persona y coste indirecto por hora del estudio, por año, en céntimos (leídos una vez).

    Es el único sitio donde se calcula el coste de una hora apuntada: lo usan la rentabilidad y la producción. El de
    cada persona es el de su último año con coste hasta ese (el suyo, no el de otra persona); sin ninguno, el coste
    hora de su ficha; sin ninguno de los dos, None."""

    def __init__(self, con):
        self.con = con
        self._persona: dict[tuple[str, int], Decimal | None] = {}
        self._indirecto: dict[int, Decimal] = {}
        self._ficha = {f["id"]: f["coste_hora_cent"] for f in con.execute("SELECT id, coste_hora_cent FROM personas_equipo")}

    def persona(self, persona_id: str, anio: int) -> Decimal | None:
        clave = (persona_id, int(anio))
        if clave not in self._persona:
            f = self.con.execute("SELECT * FROM personas_coste WHERE persona_id = ? AND anio <= ?"
                                 " ORDER BY anio DESC LIMIT 1", (persona_id, int(anio))).fetchone()
            if f is not None:
                self._persona[clave] = coste_hora_cent(f)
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


def coste_hora_persona_cent(con, persona_id: str, anio: int) -> Decimal | None:
    """Coste de una hora de esa persona ese año, en céntimos (None si no tiene coste puesto)."""
    return CostesHora(con).persona(persona_id, anio)


def pct_facturable(con, persona_id: str, anio: int) -> Decimal:
    """Parte facturable de la persona en ese año (la del último año anterior con datos; si no hay, 100 %)."""
    fila = con.execute("SELECT pct_facturable FROM personas_coste WHERE persona_id = ? AND anio <= ?"
                       " ORDER BY anio DESC LIMIT 1", (persona_id, anio)).fetchone()
    return Decimal(str(fila[0])) if fila else Decimal(1)


# --- Capacidad -----------------------------------------------------------------------------

def disponibilidad(con, desde: date, semanas: int) -> dict:
    """Lo que necesita la planificación: por persona activa, horas semanales, % facturable y días libres."""
    hasta = desde + timedelta(weeks=semanas)
    libres_estudio = {date.fromisoformat(f) for f, in con.execute(
        "SELECT fecha FROM festivos WHERE fecha >= ? AND fecha < ?", (desde.isoformat(), hasta.isoformat()))}
    resultado = {}
    for p in con.execute("SELECT id, nombre, horas_semana FROM personas_equipo WHERE activo = 1"
                         " ORDER BY nombre COLLATE NOCASE"):
        libres = set(libres_estudio)
        for a in con.execute(f"SELECT desde, hasta FROM ausencias WHERE {QUE_RESTAN} AND persona_id = ?"
                             " AND hasta >= ? AND desde < ?",
                             (p["id"], desde.isoformat(), hasta.isoformat())):
            d, fin = date.fromisoformat(a["desde"]), date.fromisoformat(a["hasta"])
            while d <= fin:
                libres.add(d)
                d += timedelta(days=1)
        resultado[p["id"]] = planificacion.Persona(
            id=p["id"], nombre=p["nombre"], horas_semana=Decimal(str(p["horas_semana"])),
            pct_facturable=pct_facturable(con, p["id"], desde.year), dias_libres=frozenset(libres))
    return resultado


def capacidad_semanal(con, persona_id: str, lunes: date) -> Decimal:
    """Horas disponibles de la persona la semana que empieza en `lunes` (festivos y ausencias descontados)."""
    persona = disponibilidad(con, lunes, 1).get(persona_id)
    return planificacion.capacidad(persona, lunes) if persona else Decimal(0)
