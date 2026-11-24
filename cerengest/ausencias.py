"""Ausencias con visto bueno y saldo de vacaciones (P18).

- **Interruptor** «Las ausencias necesitan el visto bueno de un socio» (Datos del estudio; vale para todo el estudio y
  viaja a los equipos de los socios). **Apagado**, todo sigue como en P17: cada ausencia vale desde que se apunta.
  **Encendido**, la que apunta (o cambia) quien no es socio nace «solicitada»; un socio la aprueba o la rechaza, con una
  nota si quiere. Solo las aprobadas cuentan en la capacidad y en la planificación; las solicitadas se ven en la agenda
  con otro trazo y las rechazadas no salen.
- **Teletrabajo:** sale en la agenda y nunca reduce la capacidad.
- **Saldo de vacaciones** por persona y año, en días laborables (sin sábados, domingos ni festivos del estudio): los
  días que le tocan (`personas_equipo.dias_vacaciones`; vacío = 22), los ya disfrutados, los aprobados que vienen, los
  solicitados y los que quedan.
"""

from __future__ import annotations

from datetime import date, timedelta

from . import usuarios as us
from .bd import ahora, transaccion, usuario_actual
from .terceros import DatoInvalido

CLAVE = "ausencias_visto_bueno"         # en `metadatos`, sincronizada (`sincronizacion.METADATOS_SINCRONIZADOS`)
DIAS_DE_PARTIDA = 22                    # días laborables de vacaciones al año si no se escribe otra cosa
ESTADOS = {"aprobada": "Aprobada", "solicitada": "Solicitada", "rechazada": "Rechazada"}
DIAS_AVISO_RESUELTA = 14                # el solicitante ve en Inicio lo resuelto en las dos últimas semanas


# --- Interruptor ----------------------------------------------------------------------------------------------------

def visto_bueno_activo(con) -> bool:
    fila = con.execute("SELECT valor FROM metadatos WHERE clave = ?", (CLAVE,)).fetchone()
    return bool(fila and fila[0] == "1")


def guardar_visto_bueno(con, activo: bool) -> None:
    with transaccion(con):
        con.execute("INSERT INTO metadatos (clave, valor) VALUES (?, ?) ON CONFLICT (clave) DO UPDATE"
                    " SET valor = excluded.valor WHERE valor <> excluded.valor", (CLAVE, "1" if activo else "0"))


def necesita_visto_bueno(con, usuario: str | None) -> bool:
    """Lo que apunte o cambie este usuario queda solicitado (interruptor encendido y no es socio)."""
    return visto_bueno_activo(con) and not us.es_socio(con, usuario)


def estado_al_apuntar(con, usuario: str | None) -> str:
    return "solicitada" if necesita_visto_bueno(con, usuario) else "aprobada"


# --- Resolver -------------------------------------------------------------------------------------------------------

def resolver(con, id_ausencia: str, aprobar: bool, nota: str | None = None) -> None:
    """Un socio aprueba o rechaza una ausencia solicitada."""
    usuario = usuario_actual.get()
    if not us.es_socio(con, usuario):
        raise DatoInvalido("Las ausencias las aprueba o las rechaza un socio.")
    a = con.execute("SELECT estado FROM ausencias WHERE id = ?", (id_ausencia or "",)).fetchone()
    if a is None:
        raise DatoInvalido("Esa ausencia no existe.")
    if a["estado"] != "solicitada":
        raise DatoInvalido("Esa ausencia no está pendiente de visto bueno.")
    with transaccion(con):
        con.execute("UPDATE ausencias SET estado = ?, resuelta_por = ?, resuelta_fecha = ?, nota_resolucion = ?"
                    " WHERE id = ?", ("aprobada" if aprobar else "rechazada", usuario, ahora(),
                                      (nota or "").strip() or None, id_ausencia))


_SELECT = """SELECT a.*, p.nombre AS persona, COALESCE(u.nombre, a.resuelta_por) AS quien_resolvio
             FROM ausencias a JOIN personas_equipo p ON p.id = a.persona_id
             LEFT JOIN usuarios u ON u.id = a.resuelta_por"""


def pendientes(con, persona_id: str | None = None):
    sql, params = _SELECT + " WHERE a.estado = 'solicitada'", []
    if persona_id:
        sql += " AND a.persona_id = ?"
        params.append(persona_id)
    return con.execute(sql + " ORDER BY a.desde", params).fetchall()


def resueltas_recientes(con, persona_id: str, hoy: date | None = None):
    """Las suyas que un socio ha aprobado o rechazado en las dos últimas semanas (aviso en Inicio)."""
    desde = ((hoy or date.today()) - timedelta(days=DIAS_AVISO_RESUELTA)).isoformat()
    return con.execute(_SELECT + " WHERE a.persona_id = ? AND a.resuelta_fecha >= ? ORDER BY a.resuelta_fecha DESC",
                       (persona_id, desde)).fetchall()


def del_anio(con, anio: int, persona_id: str | None = None):
    sql, params = _SELECT + " WHERE a.hasta >= ? AND a.desde <= ?", [f"{anio}-01-01", f"{anio}-12-31"]
    if persona_id:
        sql += " AND a.persona_id = ?"
        params.append(persona_id)
    return con.execute(sql + " ORDER BY a.desde, p.nombre", params).fetchall()


# --- Saldo de vacaciones --------------------------------------------------------------------------------------------

def laborables(con, desde: date, hasta: date) -> int:
    """Días de lunes a viernes entre esas fechas (ambas incluidas) que no son festivo del estudio."""
    if hasta < desde:
        return 0
    festivos = {f for (f,) in con.execute("SELECT fecha FROM festivos WHERE fecha BETWEEN ? AND ?",
                                          (desde.isoformat(), hasta.isoformat()))}
    n, d = 0, desde
    while d <= hasta:
        if d.weekday() < 5 and d.isoformat() not in festivos:
            n += 1
        d += timedelta(days=1)
    return n


def dias_que_tocan(con, persona_id: str) -> int:
    fila = con.execute("SELECT dias_vacaciones FROM personas_equipo WHERE id = ?", (persona_id,)).fetchone()
    return DIAS_DE_PARTIDA if fila is None or fila[0] is None else int(fila[0])


def guardar_dias(con, persona_id: str, dias) -> None:
    texto = str(dias or "").strip()
    valor = None
    if texto:
        try:
            valor = int(texto)
        except ValueError as ex:
            raise DatoInvalido("Los días de vacaciones, con un número entero.", campo="dias_vacaciones") from ex
        if not 0 <= valor <= 60:
            raise DatoInvalido("Los días de vacaciones, entre 0 y 60.", campo="dias_vacaciones")
    if not con.execute("SELECT 1 FROM personas_equipo WHERE id = ?", (persona_id or "",)).fetchone():
        raise DatoInvalido("Esa persona no existe.")
    with transaccion(con):
        con.execute("UPDATE personas_equipo SET dias_vacaciones = ? WHERE id = ? AND dias_vacaciones IS NOT ?",
                    (valor, persona_id, valor))


def saldo(con, persona_id: str, anio: int, hoy: date | None = None) -> dict:
    """Vacaciones de la persona en ese año, en días laborables."""
    hoy = hoy or date.today()
    inicio, fin = date(anio, 1, 1), date(anio, 12, 31)
    disfrutados = aprobados = solicitados = 0
    for a in con.execute("SELECT desde, hasta, estado FROM ausencias WHERE persona_id = ? AND motivo = 'vacaciones'"
                         " AND estado <> 'rechazada' AND hasta >= ? AND desde <= ?",
                         (persona_id, inicio.isoformat(), fin.isoformat())):
        desde = max(date.fromisoformat(a["desde"]), inicio)
        hasta = min(date.fromisoformat(a["hasta"]), fin)
        if a["estado"] == "solicitada":
            solicitados += laborables(con, desde, hasta)
            continue
        disfrutados += laborables(con, desde, min(hasta, hoy))
        aprobados += laborables(con, max(desde, hoy + timedelta(days=1)), hasta)
    tocan = dias_que_tocan(con, persona_id)
    return {"tocan": tocan, "disfrutados": disfrutados, "aprobados": aprobados, "solicitados": solicitados,
            "quedan": tocan - disfrutados - aprobados}


def saldos(con, anio: int, hoy: date | None = None, persona_id: str | None = None) -> list[dict]:
    filas = []
    for p in con.execute("SELECT id, nombre FROM personas_equipo WHERE activo = 1 ORDER BY nombre COLLATE NOCASE"):
        if persona_id and p["id"] != persona_id:
            continue
        filas.append({"persona_id": p["id"], "nombre": p["nombre"], **saldo(con, p["id"], anio, hoy)})
    return filas
