"""P17: agenda y dietario.

La agenda **no copia fechas**: las que viven en otro sitio (entrega de un expediente, hitos, presupuestos,
ausencias, impuestos…) se leen de su tabla cada vez con una «fuente». Lo único con tabla propia son las
anotaciones a mano (`agenda_eventos`). Cada fase que cree una tabla con fechas añade aquí su fuente a `FUENTES`.

Permisos: una fuente solo se consulta si el usuario tiene el módulo de su origen (nivel ≥ 1) y cada fecha de un
expediente, si puede ver ese expediente. Cambiarla desde la agenda exige el nivel de edición del origen.
Todo se calcula con la fecha de hoy que se pasa (`hoy`), para poder probarlo.
"""

from __future__ import annotations

import calendar
import json
from dataclasses import dataclass, field
from datetime import date, timedelta

from . import calendario_fiscal as cf
from . import formato
from . import usuarios as us

# clase → (nombre, letra). La letra va junto al color para que no dependa solo del color.
CLASES = {
    "reunion": ("Reunión", "R"), "visita": ("Visita", "V"), "llamada": ("Llamada", "L"), "tarea": ("Tarea", "T"),
    "recordatorio": ("Recordatorio", "M"), "formacion": ("Formación", "C"), "otro": ("Otro", "O"),
    "entrega": ("Entrega", "E"), "fin_previsto": ("Fin previsto", "P"), "hito": ("Hito de facturación", "H"),
    "presupuesto": ("Presupuesto", "S"), "ausencia": ("Ausencia", "A"), "festivo": ("Festivo", "F"),
    "impuesto": ("Impuestos", "I"), "recurrente": ("Factura que falta", "G"),
    "plazo": ("Plazo", "Z"), "tramite": ("Trámite", "X"),
    "cobro": ("Cobro que vence", "B"), "pago": ("Pago previsto", "D"),
    # P18: ausencia pendiente del visto bueno de un socio, y teletrabajo (no es una ausencia: no resta capacidad)
    "solicitada": ("Ausencia solicitada", "Q"), "teletrabajo": ("Teletrabajo", "W"),
    # P25: las fechas de un proyecto (viaje, reforma…) de una persona o de una pareja o familia, y sus tareas
    "proyecto": ("Proyecto", "J"),
}
CLASES_PROPIAS = ("reunion", "visita", "llamada", "tarea", "recordatorio", "formacion", "otro")
MOTIVOS = {"vacaciones": "vacaciones", "baja": "baja", "formacion": "formación", "teletrabajo": "teletrabajo",
           "otro": "otro motivo"}
DIAS_SIN_RESPUESTA = 15
_ACTIVOS = "e.estado NOT IN ('rechazado', 'archivado')"


@dataclass
class Evento:
    fecha: str
    titulo: str
    clase: str
    origen: str                         # nombre de la fuente («entrega», «anotacion»…)
    origen_id: str
    modulo: str                         # módulo del origen (para el permiso)
    fecha_fin: str | None = None        # si dura varios días
    hora_inicio: str | None = None
    hora_fin: str | None = None
    expediente_id: str | None = None
    codigo: str = ""                    # código del expediente
    personas: tuple = ()                # personas del estudio implicadas
    editable: bool = False              # el usuario puede cambiar la fecha desde la agenda
    estado: str = "pendiente"           # pendiente, hecha, anulada
    destino: tuple | None = None        # (endpoint, argumentos) del origen
    detalle: str = ""
    tachado: bool = False               # impuesto presentado
    creador: str | None = None          # anotaciones: quién la creó
    ocurrencia: str | None = None       # anotaciones repetidas: la fecha que tocaba
    repetida: bool = False
    aviso_dias: int = 0
    lugar: str = ""
    atrasado: bool = False

    @property
    def letra(self) -> str:
        return CLASES[self.clase][1]

    @property
    def nombre_clase(self) -> str:
        return CLASES[self.clase][0]

    @property
    def ultimo_dia(self) -> str:
        return self.fecha_fin or self.fecha

    def cubre(self, dia: str) -> bool:
        return self.fecha <= dia <= self.ultimo_dia

    @property
    def clave(self) -> str:
        """Identificador estable de esta aparición (archivo de calendario): no cambia al mover la fecha, así al
        volver a importar se sustituye en lugar de duplicarse. Una repetición lleva la fecha que tocaba."""
        return f"{self.origen}-{self.origen_id}" + (f"-{self.ocurrencia}" if self.ocurrencia else "")


@dataclass
class Contexto:
    usuario: str | None
    hoy: date
    niveles: dict
    visibles: set | None        # None = todos los expedientes
    socio: bool
    persona: str | None         # la persona del estudio que es este usuario

    def puede(self, modulo: str, nivel: int = 1) -> bool:
        return self.niveles.get(modulo, 0) >= nivel

    def ve(self, id_expediente: str | None) -> bool:
        return id_expediente is None or self.visibles is None or id_expediente in self.visibles


def contexto(con, usuario: str | None, hoy: date | None = None) -> Contexto:
    return Contexto(usuario, hoy or date.today(), us.permisos(con, usuario) if usuario else {},
                    us.expedientes_visibles(con, usuario), us.es_socio(con, usuario), us.persona_id_de(con, usuario))


def _iso(d: date) -> str:
    return d.isoformat()


def _alcance(ctx: Contexto, columna: str = "e.id") -> tuple[str, list]:
    if ctx.visibles is None:
        return "", []
    if not ctx.visibles:
        return " AND 0", []
    return f" AND {columna} IN ({', '.join('?' for _ in ctx.visibles)})", sorted(ctx.visibles)


def _euros(cent: int | None) -> str:
    return formato.euros(cent, sin_ceros=True)


# --- Fuentes ---------------------------------------------------------------------------------------

def _entregas(con, desde: date, hasta: date, ctx: Contexto) -> list[Evento]:
    sql, params = _alcance(ctx)
    filas = con.execute(
        f"""SELECT e.id, e.codigo, e.titulo, e.fecha_entrega, e.responsable_id, p.nombre AS responsable
            FROM expedientes e LEFT JOIN personas_equipo p ON p.id = e.responsable_id
            WHERE e.fecha_entrega BETWEEN ? AND ? AND {_ACTIVOS}{sql}""", [_iso(desde), _iso(hasta), *params])
    return [Evento(f["fecha_entrega"], f"Entrega · {f['codigo']} {f['titulo']}", "entrega", "entrega", f["id"],
                   "expedientes", expediente_id=f["id"], codigo=f["codigo"],
                   personas=(f["responsable_id"],) if f["responsable_id"] else (),
                   editable=ctx.puede("expedientes", 2), destino=("expediente", {"id_expediente": f["id"]}),
                   detalle=f"Responsable: {f['responsable']}" if f["responsable"] else "")
            for f in filas]


def _visitas(con, desde: date, hasta: date, ctx: Contexto) -> list[Evento]:
    sql, params = _alcance(ctx)
    filas = con.execute(f"SELECT e.id, e.codigo, e.titulo, e.fecha_visita, e.responsable_id FROM expedientes e"
                        f" WHERE e.fecha_visita BETWEEN ? AND ?{sql}", [_iso(desde), _iso(hasta), *params])
    return [Evento(f["fecha_visita"], f"Visita al encargo · {f['codigo']} {f['titulo']}", "visita", "visita_encargo",
                   f["id"], "expedientes", expediente_id=f["id"], codigo=f["codigo"],
                   personas=(f["responsable_id"],) if f["responsable_id"] else (),
                   editable=ctx.puede("expedientes", 2), destino=("expediente", {"id_expediente": f["id"]}))
            for f in filas]


def _fin_previsto(con, desde: date, hasta: date, ctx: Contexto) -> list[Evento]:
    if hasta < ctx.hoy - timedelta(days=7):
        return []                  # la planificación solo prevé de esta semana en adelante
    from . import carga_trabajo

    sql, params = us.filtro_expedientes(con, ctx.usuario)
    plan = carga_trabajo.plan(con, ctx.hoy, sql_alcance=sql, params=params)
    eventos = []
    for e in plan.encargos:
        if e.fin is None or not (desde <= e.fin <= hasta) or e.provisional:
            continue
        aviso = e.aviso
        marca = {"retraso": " (con retraso)", "ajustado": " (ajustado)"}.get(aviso or "", "")
        etiqueta = f" {e.etiqueta}" if e.etiqueta else ""
        detalle = f"Entrega prevista: {e.fecha_entrega.strftime('%d/%m/%Y')}" if e.fecha_entrega else ""
        eventos.append(Evento(_iso(e.fin), f"Fin previsto · {e.codigo}{etiqueta}{marca}", "fin_previsto",
                              "fin_previsto", e.id, "horas", expediente_id=e.exp_id, codigo=e.codigo,
                              personas=(e.persona_id,) if e.persona_id else (), destino=("planificacion_pantalla", {}),
                              detalle=detalle))
    return eventos


def _hitos(con, desde: date, hasta: date, ctx: Contexto) -> list[Evento]:
    sql, params = _alcance(ctx)
    filas = con.execute(
        f"""SELECT h.*, e.codigo, e.responsable_id FROM hitos_facturacion h JOIN expedientes e ON e.id = h.expediente_id
            WHERE h.estado = 'pendiente' AND h.fecha_prevista BETWEEN ? AND ?{sql}""",
        [_iso(desde), _iso(hasta), *params])
    return [Evento(f["fecha_prevista"], f"Facturar hito: {f['nombre']} ({_euros(f['importe_cent'])}) · {f['codigo']}",
                   "hito", "hito", f["id"], "honorarios", expediente_id=f["expediente_id"], codigo=f["codigo"],
                   personas=(f["responsable_id"],) if f["responsable_id"] else (),
                   editable=ctx.puede("honorarios", 2),
                   destino=("expediente", {"id_expediente": f["expediente_id"]}),
                   atrasado=f["fecha_prevista"] < _iso(ctx.hoy))
            for f in filas]


def hitos_sin_fecha(con, ctx: Contexto, id_expediente: str | None = None) -> list:
    """Hitos pendientes sin fecha prevista: van en una lista aparte, no en el calendario."""
    if not ctx.puede("honorarios"):
        return []
    sql, params = _alcance(ctx)
    if id_expediente:
        sql, params = sql + " AND e.id = ?", [*params, id_expediente]
    return con.execute(
        f"""SELECT h.*, e.codigo, e.titulo FROM hitos_facturacion h JOIN expedientes e ON e.id = h.expediente_id
            WHERE h.estado = 'pendiente' AND h.fecha_prevista IS NULL AND {_ACTIVOS}{sql}
            ORDER BY e.codigo, h.orden""", params).fetchall()


def _presupuestos(con, desde: date, hasta: date, ctx: Contexto) -> list[Evento]:
    sql, params = _alcance(ctx)
    eventos = []
    for f in con.execute(
            f"""SELECT p.id, p.fecha_envio, p.validez_dias, p.version, p.expediente_id, p.responsable_id, e.codigo,
                       t.nombre AS cliente, t.telefono
                FROM presupuestos p JOIN expedientes e ON e.id = p.expediente_id
                LEFT JOIN terceros t ON t.id = e.cliente_id
                WHERE p.estado = 'enviado' AND p.fecha_envio IS NOT NULL{sql}""", params):
        envio = date.fromisoformat(f["fecha_envio"])
        comun = dict(expediente_id=f["expediente_id"], codigo=f["codigo"],
                     personas=(f["responsable_id"],) if f["responsable_id"] else (),
                     destino=("presupuesto", {"id_presupuesto": f["id"]}))
        quien = f" a {f['cliente']}" if f["cliente"] else ""
        llamar = envio + timedelta(days=DIAS_SIN_RESPUESTA)
        if desde <= llamar <= hasta:
            eventos.append(Evento(_iso(llamar), f"Llamar: presupuesto de {f['codigo']} enviado{quien} hace "
                                  f"{DIAS_SIN_RESPUESTA} días", "presupuesto", "presupuesto_llamar", f["id"],
                                  "honorarios", detalle=f"Teléfono: {f['telefono']}" if f["telefono"] else "",
                                  **comun))
        caduca = envio + timedelta(days=f["validez_dias"] or 0)
        if f["validez_dias"] and desde <= caduca <= hasta:
            eventos.append(Evento(_iso(caduca), f"Caduca el presupuesto de {f['codigo']}", "presupuesto",
                                  "presupuesto_caduca", f["id"], "honorarios", **comun))
    return eventos


def _ausencias(con, desde: date, hasta: date, ctx: Contexto) -> list[Evento]:
    eventos = []
    for f in con.execute(
            """SELECT a.*, p.nombre FROM ausencias a JOIN personas_equipo p ON p.id = a.persona_id
               WHERE a.desde <= ? AND a.hasta >= ? AND a.estado <> 'rechazada' ORDER BY a.desde""",
            (_iso(hasta), _iso(desde))):
        propia = f["persona_id"] == ctx.persona
        # A quien no es socio, las ausencias de otra persona se le enseñan sin motivo (el teletrabajo, sí: no lo es).
        teletrabajo = f["motivo"] == "teletrabajo"
        motivo = MOTIVOS.get(f["motivo"], f["motivo"]) if (ctx.socio or propia or teletrabajo) else None
        titulo = f"{f['nombre']} · {motivo}" if motivo else f"{f['nombre']} · Ausente"
        clase = "ausencia"
        if f["estado"] == "solicitada":       # P18: pendiente del visto bueno de un socio
            clase, titulo = "solicitada", titulo + " (solicitada)"
        elif teletrabajo:
            clase = "teletrabajo"
        eventos.append(Evento(f["desde"], titulo, clase, "ausencia", f["id"], "agenda",
                              fecha_fin=f["hasta"] if f["hasta"] != f["desde"] else None, personas=(f["persona_id"],),
                              editable=ctx.puede("agenda", 2) and (ctx.socio or propia),
                              detalle=(f["nota"] or "") if (ctx.socio or propia) else ""))
    return eventos


def _festivos(con, desde: date, hasta: date, ctx: Contexto) -> list[Evento]:
    return [Evento(f["fecha"], f["nombre"], "festivo", "festivo", f["fecha"], "agenda")
            for f in con.execute("SELECT * FROM festivos WHERE fecha BETWEEN ? AND ? ORDER BY fecha",
                                 (_iso(desde), _iso(hasta)))]


def _impuestos(con, desde: date, hasta: date, ctx: Contexto) -> list[Evento]:
    presentados = {(m, int(a), p) for m, a, p in con.execute(
        "SELECT modelo, ejercicio, periodo FROM presentaciones WHERE estado = 'presentado'")}
    no_habiles = cf.festivos(con, desde - timedelta(days=10), hasta + timedelta(days=10))
    eventos = []
    for anio in range(desde.year - 1, hasta.year + 1):
        domiciliar = cf.domiciliaciones(con, anio)
        for modelo, periodo, fecha in cf.del_ejercicio(con, anio):
            hecho = (modelo, anio, periodo) in presentados
            cuando = f"del {periodo} de {anio}" if periodo != "0A" else f"de {anio}"
            if domiciliar.get((modelo, periodo)):
                dia_d = date.fromisoformat(domiciliar[(modelo, periodo)])
                if desde <= dia_d <= hasta:
                    eventos.append(Evento(
                        _iso(dia_d), f"Último día para domiciliar el {modelo} {cuando}", "impuesto",
                        "impuesto_domiciliacion", f"{anio}-{modelo}-{periodo}", "impuestos", tachado=hecho,
                        estado="hecha" if hecho else "pendiente",
                        destino=("modelo_pantalla", {"modelo": modelo, "anio": anio, "periodo": periodo}),
                        detalle="Si se paga por domiciliación; si no, vale hasta el último día del plazo."))
            dia = cf.habil(date.fromisoformat(fecha), no_habiles)
            if not desde <= dia <= hasta:
                continue
            eventos.append(Evento(_iso(dia), f"Presentar {modelo} {cuando}", "impuesto", "impuesto",
                                  f"{anio}-{modelo}-{periodo}", "impuestos", tachado=hecho,
                                  estado="hecha" if hecho else "pendiente",
                                  destino=("modelo_pantalla", {"modelo": modelo, "anio": anio, "periodo": periodo}),
                                  detalle=cf.NOMBRES.get(modelo, "").capitalize(),
                                  atrasado=not hecho and dia < ctx.hoy))
    return eventos


def _recurrentes(con, desde: date, hasta: date, ctx: Contexto) -> list[Evento]:
    from . import recurrentes

    if hasta < ctx.hoy - timedelta(days=200):
        return []
    eventos = []
    for r in recurrentes.faltan(con, ctx.hoy):
        anio, mes = (int(x) for x in r["periodo"].split("-"))
        dia = date(anio, mes, min(r["dia"], calendar.monthrange(anio, mes)[1]))
        if desde <= dia <= hasta:
            eventos.append(Evento(_iso(dia), f"No ha llegado la factura de {r['proveedor']} ({r['texto']})",
                                  "recurrente", "recurrente", f"{r['clave']}|{r['periodo']}", "contabilidad",
                                  destino=("recibidos", {}), detalle=f"Importe habitual: {_euros(r['importe'])}",
                                  atrasado=True))
    return eventos


def _plazos(con, desde: date, hasta: date, ctx: Contexto) -> list[Evento]:
    """P9: plazos de licencias, visados, caducidades… Atrasado si sigue pendiente pasada la fecha."""
    from .seguimiento import CLASES_PLAZO

    sql, params = _alcance(ctx)
    filas = con.execute(
        f"""SELECT p.*, e.codigo, e.titulo, e.responsable_id FROM plazos p JOIN expedientes e ON e.id = p.expediente_id
            WHERE p.estado <> 'anulado' AND p.fecha BETWEEN ? AND ?{sql}""", [_iso(desde), _iso(hasta), *params])
    return [Evento(f["fecha"], f"{CLASES_PLAZO[f['clase']]} · {f['codigo']} {f['descripcion']}", "plazo", "plazo",
                   f["id"], "obra", expediente_id=f["expediente_id"], codigo=f["codigo"],
                   personas=(f["responsable_id"],) if f["responsable_id"] else (),
                   estado="hecha" if f["estado"] == "cumplido" else "pendiente", aviso_dias=f["aviso_dias"],
                   destino=("expediente", {"id_expediente": f["expediente_id"], "bloque": "seguimiento"}),
                   atrasado=f["estado"] == "pendiente" and f["fecha"] < _iso(ctx.hoy), detalle=f["nota"] or "")
            for f in filas]


def _tramites(con, desde: date, hasta: date, ctx: Contexto) -> list[Evento]:
    """P9: «Revisar: …» en la fecha de próxima revisión de los trámites abiertos."""
    sql, params = _alcance(ctx)
    filas = con.execute(
        f"""SELECT t.*, e.codigo, e.responsable_id FROM tramites t JOIN expedientes e ON e.id = t.expediente_id
            WHERE t.estado IN ('preparando', 'presentado', 'requerimiento') AND t.proxima_revision BETWEEN ? AND ?{sql}""",
        [_iso(desde), _iso(hasta), *params])
    return [Evento(f["proxima_revision"], f"Revisar: {f['asunto']} ({f['organismo']}) · {f['codigo']}", "tramite",
                   "tramite", f["id"], "obra", expediente_id=f["expediente_id"], codigo=f["codigo"],
                   personas=(f["responsable_id"],) if f["responsable_id"] else (),
                   destino=("expediente", {"id_expediente": f["expediente_id"], "bloque": "seguimiento"}),
                   atrasado=f["proxima_revision"] < _iso(ctx.hoy),
                   detalle=f"Registro {f['numero_registro']}" if f["numero_registro"] else "")
            for f in filas]


def _visitas_obra(con, desde: date, hasta: date, ctx: Contexto) -> list[Evento]:
    """P9: visitas de obra hechas (diario) y la próxima prevista (la de la última visita, si aún no se ha hecho)."""
    sql, params = _alcance(ctx)
    eventos_: list[Evento] = []
    for f in con.execute(
            f"""SELECT d.id, d.fecha, d.expediente_id, e.codigo, e.titulo, e.responsable_id FROM obra_diario d
                JOIN expedientes e ON e.id = d.expediente_id
                WHERE d.clase = 'visita' AND d.fecha BETWEEN ? AND ?{sql}""", [_iso(desde), _iso(hasta), *params]):
        eventos_.append(Evento(f["fecha"], f"Visita de obra · {f['codigo']} {f['titulo']}", "visita", "visita_obra",
                               f["id"], "obra", expediente_id=f["expediente_id"], codigo=f["codigo"], estado="hecha",
                               personas=(f["responsable_id"],) if f["responsable_id"] else (),
                               destino=("encargos_diario", {"id_expediente": f["expediente_id"]})))
    for f in con.execute(
            f"""SELECT d.id, d.proxima_visita, d.expediente_id, e.codigo, e.titulo, e.responsable_id
                FROM obra_diario d JOIN expedientes e ON e.id = d.expediente_id
                WHERE d.clase = 'visita' AND d.proxima_visita BETWEEN ? AND ?
                  AND NOT EXISTS (SELECT 1 FROM obra_diario x WHERE x.expediente_id = d.expediente_id
                                  AND x.clase = 'visita' AND x.fecha > d.fecha){sql}""",
            [_iso(desde), _iso(hasta), *params]):
        eventos_.append(Evento(f["proxima_visita"], f"Visita de obra prevista · {f['codigo']} {f['titulo']}", "visita",
                               "visita_obra_prevista", f["id"], "obra", expediente_id=f["expediente_id"],
                               codigo=f["codigo"], personas=(f["responsable_id"],) if f["responsable_id"] else (),
                               destino=("encargos_diario", {"id_expediente": f["expediente_id"]}),
                               atrasado=f["proxima_visita"] < _iso(ctx.hoy)))
    return eventos_


def _cobros(con, desde: date, hasta: date, ctx: Contexto) -> list[Evento]:
    """P10: vencimiento de cada factura emitida que sigue pendiente de cobro. El importe va en el detalle, no en el
    título (el título es lo que sale a Google Calendar o al archivo de calendario)."""
    from . import cobros

    eventos_ = []
    for p in cobros.pendientes_con_vencimiento(con, ctx.hoy):
        if not _iso(desde) <= p["vencimiento"] <= _iso(hasta):
            continue
        f = p["factura"]
        quien = f" · {f['tercero']}" if f["tercero"] else ""
        eventos_.append(Evento(p["vencimiento"], f"Vence la factura {f['referencia'] or ''}{quien}".replace("  ", " "),
                               "cobro", "cobro", f["id"], "contabilidad", destino=("contabilidad_cobros", {}),
                               expediente_id=f["expediente_id"], codigo=f["expediente"] or "",
                               detalle=f"Pendiente de cobro: {_euros(p['pendiente'])}", atrasado=p["dias"] > 0))
    return eventos_


def _pagos(con, desde: date, hasta: date, ctx: Contexto) -> list[Evento]:
    """P11: pagos previstos. Cada gasto pendiente que no va en una remesa, en su vencimiento, y cada remesa de
    transferencias preparada, en su fecha de pago (con lo que le queda por pagar)."""
    from . import remesas

    eventos_ = []
    for p in remesas.pagables(con):
        if not _iso(desde) <= p["vencimiento"] <= _iso(hasta):
            continue
        g = p["gasto"]
        quien = f" · {g['tercero']}" if g["tercero"] else ""
        eventos_.append(Evento(p["vencimiento"], f"Pagar: {g['concepto'] or g['referencia'] or 'gasto'}{quien}", "pago",
                               "pago", g["id"], "contabilidad", destino=("contabilidad_pagos", {}),
                               expediente_id=g["expediente_id"], codigo=g["expediente"] or "",
                               detalle=f"Pendiente de pago: {_euros(p['pendiente'])}",
                               atrasado=p["vencimiento"] < _iso(ctx.hoy)))
    for r in con.execute("SELECT * FROM remesas WHERE clase = 'pago' AND estado = 'preparada' AND fecha_cargo"
                         " BETWEEN ? AND ?", (_iso(desde), _iso(hasta))).fetchall():
        vivas = [x for x in remesas.lineas_vivas(con, r["id"]) if x["viva"]]
        if not vivas:
            continue                    # ya está toda pagada: no queda nada previsto
        eventos_.append(Evento(r["fecha_cargo"], f"Remesa de transferencias ({len(vivas)} pagos)", "pago",
                               "pago_remesa", r["id"], "contabilidad", destino=("contabilidad_pagos", {}),
                               detalle=f"Por pagar: {_euros(sum(x['importe_cent'] for x in vivas))}",
                               atrasado=r["fecha_cargo"] < _iso(ctx.hoy)))
    return eventos_


def _tareas_del_anio(con, desde: date, hasta: date, ctx: Contexto) -> list[Evento]:
    """P16: el 1 de enero de cada año, la lista de tareas de enero (hecha cuando no queda ninguna)."""
    from . import tareas_anuales

    eventos_ = []
    for anio in range(max(desde.year, tareas_anuales.ANIO_INICIAL), hasta.year + 1):
        dia = date(anio, 1, 1)
        if not desde <= dia <= hasta or anio > ctx.hoy.year + 1:
            continue
        quedan = tareas_anuales.pendientes(con, anio, ctx.hoy)
        total = len(tareas_anuales.TAREAS)
        eventos_.append(Evento(_iso(dia), f"Tareas de enero de {anio}", "tarea", "tareas_anio", str(anio),
                               "configuracion", estado="pendiente" if quedan else "hecha",
                               destino=("tareas_anio_pantalla", {"anio": anio}) if anio <= ctx.hoy.year else None,
                               detalle=(f"Quedan {quedan} de {total}: series de la AEAT, precios, festivos, límites "
                                        "fiscales…") if quedan else "Todas hechas."))
    return eventos_


def _tareas(con, desde: date, hasta: date, ctx: Contexto) -> list[Evento]:
    """P18: cada tarea con día previsto (o, si no lo tiene, con vencimiento), el día que toca. Las que no son de ningún
    expediente no las ve quien solo ve lo asignado."""
    from .tareas import ABIERTAS, PRIORIDADES

    sql, params = _alcance(ctx, "t.expediente_id")
    if ctx.visibles is not None:
        sql += " AND t.expediente_id IS NOT NULL"
    filas = con.execute(
        f"""SELECT t.*, e.codigo FROM tareas t LEFT JOIN expedientes e ON e.id = t.expediente_id
            WHERE t.estado <> 'anulada' AND COALESCE(t.dia_previsto, t.vence) BETWEEN ? AND ?{sql}""",
        [_iso(desde), _iso(hasta), *params])
    eventos_ = []
    for f in filas:
        detalle = []
        if f["dia_previsto"] and f["vence"]:
            detalle.append(f"Vence el {date.fromisoformat(f['vence']).strftime('%d/%m/%Y')}")
        if f["prioridad"] != "normal":
            detalle.append(f"Prioridad {PRIORIDADES[f['prioridad']].lower()}")
        if f["horas_previstas"]:
            detalle.append(f"{f['horas_previstas']:g} h previstas".replace(".", ","))
        abierta = f["estado"] in ABIERTAS
        eventos_.append(Evento(
            f["dia_previsto"] or f["vence"], (f"{f['codigo']} · " if f["codigo"] else "") + f["titulo"], "tarea",
            "tarea", f["id"], "obra", expediente_id=f["expediente_id"], codigo=f["codigo"] or "",
            personas=(f["persona_id"],) if f["persona_id"] else (), editable=ctx.puede("obra", 2),
            estado="pendiente" if abierta else "hecha", destino=("encargos_tarea", {"id_tarea": f["id"]}),
            detalle=" · ".join(detalle), creador=f["creada_por"],
            atrasado=abierta and bool(f["vence"]) and f["vence"] < _iso(ctx.hoy)))
    return eventos_


def _proyectos(con, desde: date, hasta: date, ctx: Contexto) -> list[Evento]:
    """P25: cada proyecto con fechas, de su principio a su final, y cada tarea suya con fecha."""
    from . import proyectos

    if not proyectos.existe_en(con):
        return []
    a, b = _iso(desde), _iso(hasta)
    eventos_ = []
    for p in con.execute("SELECT * FROM proyectos WHERE estado <> 'anulado' AND desde IS NOT NULL"
                         " AND desde <= ? AND COALESCE(hasta, desde) >= ?", (b, a)):
        eventos_.append(Evento(p["desde"], f"{p['codigo']} · {p['nombre']}", "proyecto", "proyecto", p["id"],
                               "proyectos", fecha_fin=p["hasta"] if p["hasta"] != p["desde"] else None,
                               estado="hecha" if p["estado"] == "terminado" else "pendiente",
                               destino=("proyecto_ficha", {"id_p": p["id"]}), detalle=proyectos.TIPOS[p["tipo"]]))
    for t in con.execute("SELECT t.*, p.codigo FROM proyecto_tareas t JOIN proyectos p ON p.id = t.proyecto_id"
                         " WHERE p.estado <> 'anulado' AND t.fecha BETWEEN ? AND ?", (a, b)):
        eventos_.append(Evento(t["fecha"], f"{t['codigo']} · {t['texto']}", "proyecto", "proyecto_tarea", t["id"],
                               "proyectos", estado="hecha" if t["hecha"] else "pendiente",
                               destino=("proyecto_ficha", {"id_p": t["proyecto_id"]}),
                               atrasado=not t["hecha"] and t["fecha"] < _iso(ctx.hoy)))
    return eventos_


# (módulo del origen, función). Las fases P8–P16 añaden aquí las suyas (entregas, plazos, trámites, visitas de
# obra, cobros, pagos, tareas de enero).
FUENTES = [
    ("expedientes", _entregas),
    ("expedientes", _visitas),
    ("horas", _fin_previsto),
    ("honorarios", _hitos),
    ("honorarios", _presupuestos),
    ("agenda", _ausencias),
    ("agenda", _festivos),
    ("impuestos", _impuestos),
    ("contabilidad", _recurrentes),
    ("obra", _plazos),
    ("obra", _tramites),
    ("obra", _visitas_obra),
    ("contabilidad", _cobros),
    ("contabilidad", _pagos),
    ("configuracion", _tareas_del_anio),
    ("obra", _tareas),
    ("proyectos", _proyectos),
]


# --- Anotaciones propias -----------------------------------------------------------------------------

def _sumar_meses(base: date, meses: int) -> date:
    """Mismo día del mes `meses` después; si ese mes no lo tiene (31, 29 de febrero), el último día."""
    total = base.month - 1 + meses
    anio, mes = base.year + total // 12, total % 12 + 1
    return date(anio, mes, min(base.day, calendar.monthrange(anio, mes)[1]))


def ocurrencias(fila, desde: date, hasta: date) -> list[date]:
    """Fechas en que toca una anotación (la original si no se repite) que pueden caer cerca del intervalo."""
    inicio = date.fromisoformat(fila["fecha"])
    if not fila["repeticion"]:
        return [inicio]
    tope = hasta + timedelta(days=400)
    if fila["repite_hasta"]:
        tope = min(tope, date.fromisoformat(fila["repite_hasta"]))
    margen = desde - timedelta(days=400)
    fechas, n = [], 0
    while True:
        if fila["repeticion"] == "semanal":
            d = inicio + timedelta(weeks=n)
        elif fila["repeticion"] == "mensual":
            d = _sumar_meses(inicio, n)
        else:
            d = _sumar_meses(inicio, 12 * n)
        if d > tope:
            return fechas
        if d >= margen:
            fechas.append(d)
        n += 1


def puede_ver_anotacion(con, fila, ctx: Contexto, participantes: set | None = None) -> bool:
    if fila["expediente_id"] and not ctx.ve(fila["expediente_id"]):
        return False
    if fila["visibilidad"] == "estudio" or fila["usuario_id"] == ctx.usuario:
        return True
    if fila["visibilidad"] == "privado":
        return False
    if participantes is None:
        participantes = {p for (p,) in con.execute("SELECT persona_id FROM agenda_participantes WHERE evento_id = ?",
                                                   (fila["id"],))}
    return ctx.persona is not None and ctx.persona in participantes


def _anotaciones(con, desde: date, hasta: date, ctx: Contexto, *, anuladas: bool = False,
                 ver_todo: bool = False) -> list[Evento]:
    """`ver_todo`: sin mirar quién la ve (solo para avisos internos que no enseñan el contenido)."""
    filas = con.execute(
        """SELECT a.*, e.codigo FROM agenda_eventos a LEFT JOIN expedientes e ON e.id = a.expediente_id
           WHERE a.fecha <= ? AND (COALESCE(a.fecha_fin, a.fecha) >= ? OR a.repeticion <> '')""",
        (_iso(hasta + timedelta(days=400)), _iso(desde - timedelta(days=400)))).fetchall()
    if not filas:
        return []
    participantes: dict[str, set] = {}
    for evento_id, persona in con.execute("SELECT evento_id, persona_id FROM agenda_participantes"):
        participantes.setdefault(evento_id, set()).add(persona)
    excepciones: dict[tuple, dict] = {(x["evento_id"], x["fecha"]): x for x in con.execute(
        "SELECT * FROM agenda_excepciones")}
    eventos = []
    for f in filas:
        if f["estado"] == "anulada" and not anuladas:
            continue
        if not ver_todo and not puede_ver_anotacion(con, f, ctx, participantes.get(f["id"], set())):
            continue
        inicio = date.fromisoformat(f["fecha"])
        duracion = (date.fromisoformat(f["fecha_fin"]) - inicio) if f["fecha_fin"] else None
        for d in ocurrencias(f, desde, hasta):
            x = excepciones.get((f["id"], _iso(d))) if f["repeticion"] else None
            if x is not None and x["anulada"]:
                continue
            dia = date.fromisoformat(x["nueva_fecha"]) if x is not None and x["nueva_fecha"] else d
            fin = dia + duracion if duracion else None
            if dia > hasta or (fin or dia) < desde:
                continue
            personas = tuple(sorted(participantes.get(f["id"], set())))
            editable = ctx.puede("agenda", 2) and (f["usuario_id"] == ctx.usuario or ctx.socio
                                                   or (ctx.persona is not None and ctx.persona in personas))
            eventos.append(Evento(
                _iso(dia), f["titulo"], f["clase"], "anotacion", f["id"], "agenda",
                fecha_fin=_iso(fin) if fin else None,
                hora_inicio=(x["nueva_hora_inicio"] if x is not None and x["nueva_hora_inicio"] else f["hora_inicio"]),
                hora_fin=(x["nueva_hora_fin"] if x is not None and x["nueva_hora_fin"] else f["hora_fin"]),
                expediente_id=f["expediente_id"], codigo=f["codigo"] or "", personas=personas, editable=editable,
                estado=f["estado"], destino=("agenda_anotacion", {"id_evento": f["id"]}),
                detalle=(x["nota"] if x is not None and x["nota"] else f["nota"]) or "", creador=f["usuario_id"],
                ocurrencia=_iso(d) if f["repeticion"] else None, repetida=bool(f["repeticion"]),
                aviso_dias=f["aviso_dias"], lugar=f["lugar"] or "",
                # Una repetición no sale como atrasada: se marca hecha la serie, no cada vez.
                atrasado=f["estado"] == "pendiente" and not f["repeticion"] and (fin or dia) < ctx.hoy))
    return eventos


# --- Consulta ------------------------------------------------------------------------------------------

VISTAS = ("semana", "semanas2", "semanas4", "mes", "trimestre", "anio", "lista", "dia")
FILTROS_VACIOS = {"persona": "", "expediente": "", "clases": [], "solo_mio": False, "vista": "mes"}


def _es_mio(ev: Evento, ctx: Contexto) -> bool:
    if ev.creador and ev.creador == ctx.usuario:
        return True
    if ev.personas:
        return ctx.persona in ev.personas
    return ev.clase != "ausencia"        # lo del estudio sin persona (impuestos, festivos) también es de todos


def filtrar(lista: list[Evento], ctx: Contexto, filtros: dict | None) -> list[Evento]:
    f = {**FILTROS_VACIOS, **(filtros or {})}
    resultado = []
    for ev in lista:
        if f["persona"] and f["persona"] not in ev.personas and ev.clase != "festivo":
            continue
        if f["expediente"] and ev.expediente_id != f["expediente"]:
            continue
        if f["clases"] and ev.clase not in f["clases"] and ev.clase != "festivo":
            continue
        if f["solo_mio"] and not _es_mio(ev, ctx):
            continue
        resultado.append(ev)
    return resultado


def _orden(ev: Evento):
    return (ev.fecha, ev.clase != "festivo", ev.hora_inicio is not None, ev.hora_inicio or "", ev.titulo)


def eventos(con, desde: date, hasta: date, usuario: str | None, filtros: dict | None = None, *,
            hoy: date | None = None, ctx: Contexto | None = None) -> list[Evento]:
    """Todo lo que el usuario puede ver entre `desde` y `hasta` (ambos incluidos), ordenado."""
    ctx = ctx or contexto(con, usuario, hoy)
    lista: list[Evento] = []
    for modulo, fuente in FUENTES:
        if ctx.puede(modulo):
            lista += [ev for ev in fuente(con, desde, hasta, ctx) if ctx.ve(ev.expediente_id)]
    if ctx.puede("agenda"):
        lista += _anotaciones(con, desde, hasta, ctx)
    return sorted(filtrar(lista, ctx, filtros), key=_orden)


def por_dia(lista: list[Evento], desde: date, hasta: date) -> dict[str, list[Evento]]:
    dias = {}
    d = desde
    while d <= hasta:
        dias[_iso(d)] = [ev for ev in lista if ev.cubre(_iso(d))]
        d += timedelta(days=1)
    return dias


# --- Preferencias de cada usuario ---------------------------------------------------------------------

def preferencias(con, usuario: str | None) -> dict:
    fila = con.execute("SELECT filtros FROM agenda_preferencias WHERE usuario_id = ?", (usuario or "",)).fetchone()
    try:
        guardadas = json.loads(fila[0]) if fila else {}
    except ValueError:
        guardadas = {}
    return {**FILTROS_VACIOS, **{k: v for k, v in guardadas.items() if k in FILTROS_VACIOS}}


def guardar_preferencias(con, usuario: str, filtros: dict) -> None:
    from .bd import transaccion

    limpias = {**FILTROS_VACIOS, **{k: v for k, v in filtros.items() if k in FILTROS_VACIOS}}
    limpias["clases"] = [c for c in limpias["clases"] if c in CLASES]
    limpias["solo_mio"] = bool(limpias["solo_mio"])
    if limpias["vista"] not in VISTAS:
        limpias["vista"] = "mes"
    texto = json.dumps(limpias, sort_keys=True, ensure_ascii=False)
    with transaccion(con):
        con.execute("INSERT INTO agenda_preferencias (usuario_id, filtros) VALUES (?, ?) ON CONFLICT (usuario_id)"
                    " DO UPDATE SET filtros = excluded.filtros WHERE filtros <> excluded.filtros", (usuario, texto))


# --- Dietario ------------------------------------------------------------------------------------------

@dataclass
class Hecho:
    hora: str
    texto: str
    clase: str          # horas, nota, documento, presupuesto, anotacion
    destino: tuple | None = None
    expediente_id: str | None = None


@dataclass
class Dietario:
    fecha: str
    previsto: list[Evento] = field(default_factory=list)
    hecho: list[Hecho] = field(default_factory=list)
    nota: str = ""
    nota_compartida: bool = False
    compartidas: list[tuple[str, str]] = field(default_factory=list)    # (nombre, texto) de los demás


def _hora(marca: str | None) -> str:
    """HH:MM local de una marca de tiempo ISO en UTC (vacío si no la hay)."""
    if not marca or "T" not in marca:
        return ""
    from datetime import datetime

    try:
        return datetime.fromisoformat(marca).astimezone().strftime("%H:%M")
    except ValueError:
        return ""


def dietario(con, fecha: date, usuario: str | None, *, hoy: date | None = None) -> Dietario:
    """Lo previsto ese día, lo que de verdad quedó anotado en CerenGEST y la nota del día del usuario."""
    ctx = contexto(con, usuario, hoy)
    dia = _iso(fecha)
    d = Dietario(dia, previsto=eventos(con, fecha, fecha, usuario, ctx=ctx))
    sql, params = _alcance(ctx)
    if ctx.puede("horas"):
        # Quien solo ve lo asignado ve solo sus propios partes (como en Horas).
        propio = "" if ctx.visibles is None else " AND h.persona_id = ?"
        extra = [] if ctx.visibles is None else [ctx.persona or ""]
        for f in con.execute(
                f"""SELECT h.*, p.nombre, e.codigo, a.descripcion AS actividad_nombre FROM partes_horas h
                    JOIN personas_equipo p ON p.id = h.persona_id LEFT JOIN expedientes e ON e.id = h.expediente_id
                    LEFT JOIN actividades a ON a.codigo = h.actividad
                    WHERE h.fecha = ?{propio} ORDER BY h.creado""", [dia, *extra]):
            if f["expediente_id"] and not ctx.ve(f["expediente_id"]):
                continue
            que = f["codigo"] or f["actividad_nombre"] or f["actividad"]
            horas = f"{f['horas']:g}".replace(".", ",")
            d.hecho.append(Hecho(_hora(f["creado"]), f"{f['nombre']}: {horas} h en {que}"
                                 + (f" ({f['nota']})" if f["nota"] else ""), "horas", ("horas_pantalla", {}),
                                 f["expediente_id"]))
    if ctx.puede("expedientes"):
        for f in con.execute(f"""SELECT n.*, e.codigo FROM notas_expediente n JOIN expedientes e ON e.id = n.expediente_id
                                 WHERE n.fecha = ? AND n.anulada = 0{sql} ORDER BY n.creado""", [dia, *params]):
            texto = (f["texto"] or f["resumen"] or "").strip().splitlines()
            d.hecho.append(Hecho(_hora(f["creado"]), f"{f['codigo']} · {f['clase'].capitalize()}: "
                                 + (texto[0][:120] if texto else ""), "nota",
                                 ("expediente", {"id_expediente": f["expediente_id"], "bloque": "datos"}), f["expediente_id"]))
    if ctx.puede("documentos"):
        for f in con.execute(f"""SELECT dc.*, e.codigo FROM documentos dc JOIN expedientes e ON e.id = dc.expediente_id
                                 WHERE substr(dc.generado, 1, 10) = ?{sql} ORDER BY dc.generado""", [dia, *params]):
            d.hecho.append(Hecho(_hora(f["generado"]), f"{f['codigo']} · documento generado: {f['archivo']}",
                                 "documento", ("expediente", {"id_expediente": f["expediente_id"]}),
                                 f["expediente_id"]))
    if ctx.puede("honorarios"):
        for f in con.execute(f"""SELECT p.*, e.codigo FROM presupuestos p JOIN expedientes e ON e.id = p.expediente_id
                                 WHERE p.fecha_envio = ?{sql}""", [dia, *params]):
            d.hecho.append(Hecho("", f"{f['codigo']} · presupuesto enviado (versión {f['version']})", "presupuesto",
                                 ("presupuesto", {"id_presupuesto": f["id"]}), f["expediente_id"]))
    if ctx.puede("obra"):
        # P18: las tareas terminadas ese día (quien solo ve lo asignado, solo las de sus expedientes)
        sql_t, params_t = _alcance(ctx, "t.expediente_id")
        if ctx.visibles is not None:
            sql_t += " AND t.expediente_id IS NOT NULL"
        for f in con.execute(f"""SELECT t.*, e.codigo, p.nombre FROM tareas t
                                 LEFT JOIN expedientes e ON e.id = t.expediente_id
                                 LEFT JOIN personas_equipo p ON p.id = t.persona_id
                                 WHERE t.estado = 'hecha' AND substr(t.terminada, 1, 10) = ?{sql_t}
                                 ORDER BY t.terminada""", [dia, *params_t]):
            d.hecho.append(Hecho(_hora(f["terminada"]), (f"{f['codigo']} · " if f["codigo"] else "")
                                 + f"tarea hecha: {f['titulo']}" + (f" ({f['nombre']})" if f["nombre"] else ""),
                                 "tarea", ("encargos_tarea", {"id_tarea": f["id"]}), f["expediente_id"]))
    d.hecho.sort(key=lambda h: (h.hora == "", h.hora))
    if usuario:
        fila = con.execute("SELECT texto, compartida FROM agenda_notas_dia WHERE usuario_id = ? AND fecha = ?",
                           (usuario, dia)).fetchone()
        d.nota, d.nota_compartida = (fila[0], bool(fila[1])) if fila else ("", False)
    if ctx.puede("agenda"):
        d.compartidas = [(f[0], f[1]) for f in con.execute(
            """SELECT COALESCE(u.nombre, n.usuario_id), n.texto FROM agenda_notas_dia n
               LEFT JOIN usuarios u ON u.id = n.usuario_id
               WHERE n.fecha = ? AND n.compartida = 1 AND n.usuario_id <> ? ORDER BY 1""", (dia, usuario or ""))]
    return d


def guardar_nota_dia(con, usuario: str, fecha: str, texto: str, compartida: bool = False) -> None:
    """La nota del día es del usuario; con `compartida`, la ven también los demás usuarios con agenda en su día."""
    from .bd import ahora, transaccion
    from .terceros import DatoInvalido

    try:
        dia = date.fromisoformat(fecha).isoformat()
    except (TypeError, ValueError) as exc:
        raise DatoInvalido("Fecha no válida.") from exc
    texto = (texto or "").strip()
    with transaccion(con):
        if not texto:
            con.execute("DELETE FROM agenda_notas_dia WHERE usuario_id = ? AND fecha = ?", (usuario, dia))
        else:
            con.execute("INSERT INTO agenda_notas_dia (usuario_id, fecha, texto, modificado, compartida)"
                        " VALUES (?, ?, ?, ?, ?) ON CONFLICT (usuario_id, fecha) DO UPDATE SET texto = excluded.texto,"
                        " modificado = excluded.modificado, compartida = excluded.compartida"
                        " WHERE texto <> excluded.texto OR compartida <> excluded.compartida",
                        (usuario, dia, texto, ahora(), int(bool(compartida))))


# --- Avisos (Inicio) -----------------------------------------------------------------------------------

@dataclass
class Avisos:
    hoy: list[Evento] = field(default_factory=list)
    atrasados: list[Evento] = field(default_factory=list)
    previos: list[Evento] = field(default_factory=list)     # entran en su aviso previo
    textos: list[str] = field(default_factory=list)         # entregas en semanas de ausencia del responsable

    def __bool__(self) -> bool:
        return bool(self.hoy or self.atrasados or self.previos or self.textos)


def avisos(con, hoy: date, usuario: str | None) -> Avisos:
    """Lo de hoy, lo atrasado sin marcar (60 días), lo que entra en su aviso previo y las entregas que caen en una
    semana en que su responsable está ausente. Solo «lo mío». Son avisos: nada se bloquea."""
    ctx = contexto(con, usuario, hoy)
    mio = {"solo_mio": True}
    a = Avisos()
    a.hoy = [ev for ev in eventos(con, hoy, hoy, usuario, mio, ctx=ctx) if ev.clase not in ("festivo",)
             and ev.estado != "hecha"]
    a.atrasados = [ev for ev in eventos(con, hoy - timedelta(days=60), hoy - timedelta(days=1), usuario, mio, ctx=ctx)
                   if ev.atrasado]
    a.previos = [ev for ev in eventos(con, hoy + timedelta(days=1), hoy + timedelta(days=365), usuario, mio, ctx=ctx)
                 if ev.origen in ("anotacion", "plazo") and ev.aviso_dias and ev.estado == "pendiente"
                 and date.fromisoformat(ev.fecha) - timedelta(days=ev.aviso_dias) <= hoy]
    if ctx.puede("expedientes"):
        nombres = dict(con.execute("SELECT id, nombre FROM personas_equipo"))
        for ev in _entregas(con, hoy, hoy + timedelta(days=60), ctx):
            if not ev.personas or not _es_mio(ev, ctx) and not ctx.socio:
                continue
            d = date.fromisoformat(ev.fecha)
            lunes, viernes = d - timedelta(days=d.weekday()), d - timedelta(days=d.weekday()) + timedelta(days=4)
            if con.execute("SELECT 1 FROM ausencias WHERE estado = 'aprobada' AND motivo <> 'teletrabajo'"
                           " AND persona_id = ? AND desde <= ? AND hasta >= ?",
                           (ev.personas[0], _iso(viernes), _iso(lunes))).fetchone():
                a.textos.append(f"La entrega de {ev.codigo} ({d.strftime('%d/%m/%Y')}) cae en una semana en que "
                                f"{nombres.get(ev.personas[0], 'su responsable')} está ausente.")
    return a
