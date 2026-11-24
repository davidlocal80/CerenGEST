"""P17: anotaciones propias de la agenda (reunión, visita, llamada, tarea, recordatorio, formación, otro).

Se corrigen y se anulan; no se borran (queda historial). Una repetición se guarda una sola vez y se despliega al
mostrarla; cambiar o anular «solo esta vez» crea una excepción (`agenda_excepciones`).
Pueden cambiarla quien la creó, sus participantes y los socios, siempre con el módulo agenda en edición.
"""

from __future__ import annotations

import re
from datetime import date, timedelta

from . import agenda
from .bd import ahora, nuevo_id, transaccion
from .terceros import DatoInvalido

VISIBILIDADES = {"estudio": "Todo el estudio", "participantes": "Quien la crea y los participantes",
                 "privado": "Solo yo"}
REPETICIONES = {"": "No se repite", "semanal": "Cada semana", "mensual": "Cada mes", "anual": "Cada año"}
ESTADOS = {"pendiente": "Pendiente", "hecha": "Hecha", "anulada": "Anulada"}
_HORA = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")
# Clase de la anotación → clase de la nota del bloc del expediente (P4)
_CLASE_NOTA = {"reunion": "reunion", "llamada": "llamada", "visita": "visita"}


def _fecha(valor, campo: str, obligatoria: bool = True) -> str | None:
    valor = (valor or "").strip()
    if not valor:
        if obligatoria:
            raise DatoInvalido("Escribe la fecha.", campo=campo)
        return None
    try:
        return date.fromisoformat(valor).isoformat()
    except ValueError as exc:
        raise DatoInvalido("Escribe una fecha válida.", campo=campo) from exc


def _hora(valor, campo: str) -> str | None:
    valor = (valor or "").strip()
    if not valor:
        return None
    if len(valor) == 4 and valor[1] == ":":
        valor = "0" + valor
    if not _HORA.match(valor):
        raise DatoInvalido("Escribe la hora como 09:30.", campo=campo)
    return valor


def obtener(con, id_evento: str):
    fila = con.execute("SELECT * FROM agenda_eventos WHERE id = ?", (id_evento or "",)).fetchone()
    if fila is None:
        raise DatoInvalido("Esa anotación no existe.")
    return fila


def participantes(con, id_evento: str) -> list[str]:
    return [p for (p,) in con.execute("SELECT persona_id FROM agenda_participantes WHERE evento_id = ?"
                                      " ORDER BY persona_id", (id_evento,))]


def puede_cambiar(con, fila, ctx: agenda.Contexto) -> bool:
    if not ctx.puede("agenda", 2) or not agenda.puede_ver_anotacion(con, fila, ctx):
        return False
    return (fila["usuario_id"] == ctx.usuario or ctx.socio
            or (ctx.persona is not None and ctx.persona in participantes(con, fila["id"])))


def _exigir(con, fila, ctx: agenda.Contexto) -> None:
    if not puede_cambiar(con, fila, ctx):
        raise DatoInvalido("No puedes cambiar esta anotación: la cambian quien la creó, sus participantes y los socios.")


def _limpiar(con, datos: dict, ctx: agenda.Contexto) -> tuple[dict, list[str]]:
    titulo = (datos.get("titulo") or "").strip()
    if not titulo:
        raise DatoInvalido("Escribe qué es (el título).", campo="titulo")
    clase = datos.get("clase") or "reunion"
    if clase not in agenda.CLASES_PROPIAS:
        raise DatoInvalido("Elige la clase.", campo="clase")
    fecha = _fecha(datos.get("fecha"), "fecha")
    fecha_fin = _fecha(datos.get("fecha_fin"), "fecha_fin", obligatoria=False)
    if fecha_fin and fecha_fin < fecha:
        raise DatoInvalido("La fecha final es anterior a la inicial.", campo="fecha_fin")
    if fecha_fin == fecha:
        fecha_fin = None
    hora_inicio, hora_fin = _hora(datos.get("hora_inicio"), "hora_inicio"), _hora(datos.get("hora_fin"), "hora_fin")
    if hora_fin and not hora_inicio:
        raise DatoInvalido("Pon también la hora de inicio.", campo="hora_inicio")
    if hora_inicio and hora_fin and hora_fin <= hora_inicio and not fecha_fin:
        raise DatoInvalido("La hora de fin es anterior a la de inicio.", campo="hora_fin")
    expediente = (datos.get("expediente_id") or "").strip() or None
    if expediente:
        if not con.execute("SELECT 1 FROM expedientes WHERE id = ?", (expediente,)).fetchone() \
                or not ctx.ve(expediente):
            raise DatoInvalido("Ese expediente no existe.", campo="expediente_id")
    tercero = (datos.get("tercero_id") or "").strip() or None
    if tercero and not con.execute("SELECT 1 FROM terceros WHERE id = ?", (tercero,)).fetchone():
        raise DatoInvalido("Ese cliente o proveedor no existe.", campo="tercero_id")
    visibilidad = datos.get("visibilidad") or "estudio"
    if visibilidad not in VISIBILIDADES:
        raise DatoInvalido("Elige quién la ve.", campo="visibilidad")
    repeticion = datos.get("repeticion") or ""
    if repeticion not in REPETICIONES:
        raise DatoInvalido("Elige la repetición.", campo="repeticion")
    repite_hasta = _fecha(datos.get("repite_hasta"), "repite_hasta", obligatoria=False) if repeticion else None
    if repite_hasta and repite_hasta < fecha:
        raise DatoInvalido("«Hasta» es anterior a la fecha.", campo="repite_hasta")
    try:
        aviso = int(str(datos.get("aviso_dias") or "0").strip() or 0)
    except ValueError as exc:
        raise DatoInvalido("El aviso previo va en días (un número).", campo="aviso_dias") from exc
    if aviso < 0 or aviso > 365:
        raise DatoInvalido("El aviso previo va de 0 a 365 días.", campo="aviso_dias")
    gente = []
    for p in datos.get("participantes") or []:
        if p and p not in gente:
            if not con.execute("SELECT 1 FROM personas_equipo WHERE id = ?", (p,)).fetchone():
                raise DatoInvalido("Esa persona del estudio no existe.", campo="participantes")
            gente.append(p)
    limpios = dict(clase=clase, titulo=titulo, fecha=fecha, fecha_fin=fecha_fin, hora_inicio=hora_inicio,
                   hora_fin=hora_fin, lugar=(datos.get("lugar") or "").strip() or None,
                   nota=(datos.get("nota") or "").strip() or None, expediente_id=expediente, tercero_id=tercero,
                   con_quien=(datos.get("con_quien") or "").strip() or None, visibilidad=visibilidad,
                   repeticion=repeticion, repite_hasta=repite_hasta, aviso_dias=aviso)
    return limpios, gente


def guardar(con, datos: dict, ctx: agenda.Contexto, id_evento: str | None = None) -> str:
    """Alta (sin `id_evento`) o cambio de una anotación. `datos['participantes']`: lista de personas."""
    if not ctx.puede("agenda", 2) or not ctx.usuario:
        raise DatoInvalido("Para apuntar en la agenda hace falta el permiso de edición de la agenda.")
    limpios, gente = _limpiar(con, datos, ctx)
    with transaccion(con):
        if id_evento is None:
            id_evento = nuevo_id()
            limpios.update(id=id_evento, estado="pendiente", usuario_id=ctx.usuario, creado=ahora(), modificado=ahora())
            con.execute(f"INSERT INTO agenda_eventos ({', '.join(limpios)}) VALUES ({', '.join('?' for _ in limpios)})",
                        list(limpios.values()))
        else:
            fila = obtener(con, id_evento)
            _exigir(con, fila, ctx)
            cambios = {k: v for k, v in limpios.items() if fila[k] != v}
            if cambios:
                cambios["modificado"] = ahora()
                con.execute(f"UPDATE agenda_eventos SET {', '.join(f'{c} = ?' for c in cambios)} WHERE id = ?",
                            [*cambios.values(), id_evento])
        actuales = set(participantes(con, id_evento))
        for p in actuales - set(gente):
            con.execute("DELETE FROM agenda_participantes WHERE evento_id = ? AND persona_id = ?", (id_evento, p))
        for p in [p for p in gente if p not in actuales]:
            con.execute("INSERT INTO agenda_participantes (evento_id, persona_id) VALUES (?, ?)", (id_evento, p))
    return id_evento


def _estado(con, id_evento: str, ctx: agenda.Contexto, estado: str) -> None:
    fila = obtener(con, id_evento)
    _exigir(con, fila, ctx)
    if fila["estado"] != estado:
        with transaccion(con):
            con.execute("UPDATE agenda_eventos SET estado = ?, modificado = ? WHERE id = ?", (estado, ahora(), id_evento))


def anular(con, id_evento: str, ctx: agenda.Contexto) -> None:
    _estado(con, id_evento, ctx, "anulada")


def reabrir(con, id_evento: str, ctx: agenda.Contexto) -> None:
    _estado(con, id_evento, ctx, "pendiente")


def marcar_hecha(con, id_evento: str, ctx: agenda.Contexto, *, pasar_al_bloc: bool = False) -> str | None:
    """Marca hecha la anotación. Con `pasar_al_bloc`, si es de un expediente, su nota pasa al bloc de notas del
    expediente (P4), para no escribirla dos veces. Devuelve el id de la nota creada."""
    fila = obtener(con, id_evento)
    _exigir(con, fila, ctx)
    with transaccion(con):
        _estado(con, id_evento, ctx, "hecha")
        if not (pasar_al_bloc and fila["expediente_id"]):
            return None
        from . import notas

        texto = fila["titulo"] + (f"\n{fila['nota']}" if fila["nota"] else "")
        if fila["con_quien"]:
            texto += f"\nCon: {fila['con_quien']}"
        return notas.crear(con, fila["expediente_id"], fecha=min(fila["fecha"], ctx.hoy.isoformat()),
                           clase=_CLASE_NOTA.get(fila["clase"], "nota"), texto=texto)


def _ocurrencia(con, fila, fecha_original: str) -> str:
    original = _fecha(fecha_original, "fecha_original")
    if not fila["repeticion"]:
        raise DatoInvalido("Esta anotación no se repite: cámbiala entera.")
    d = date.fromisoformat(original)
    if d not in agenda.ocurrencias(fila, d, d):
        raise DatoInvalido("Ese día no toca esta anotación.")
    return original


def cambiar_una_vez(con, id_evento: str, fecha_original: str, ctx: agenda.Contexto, *, nueva_fecha=None,
                    hora_inicio=None, hora_fin=None, nota=None) -> None:
    fila = obtener(con, id_evento)
    _exigir(con, fila, ctx)
    original = _ocurrencia(con, fila, fecha_original)
    valores = (_fecha(nueva_fecha, "nueva_fecha", obligatoria=False), _hora(hora_inicio, "hora_inicio"),
               _hora(hora_fin, "hora_fin"), (nota or "").strip() or None)
    with transaccion(con):
        con.execute("""INSERT INTO agenda_excepciones (evento_id, fecha, anulada, nueva_fecha, nueva_hora_inicio,
                       nueva_hora_fin, nota) VALUES (?, ?, 0, ?, ?, ?, ?)
                       ON CONFLICT (evento_id, fecha) DO UPDATE SET anulada = 0, nueva_fecha = excluded.nueva_fecha,
                       nueva_hora_inicio = excluded.nueva_hora_inicio, nueva_hora_fin = excluded.nueva_hora_fin,
                       nota = excluded.nota""", (id_evento, original, *valores))


def anular_una_vez(con, id_evento: str, fecha_original: str, ctx: agenda.Contexto) -> None:
    fila = obtener(con, id_evento)
    _exigir(con, fila, ctx)
    original = _ocurrencia(con, fila, fecha_original)
    with transaccion(con):
        con.execute("INSERT INTO agenda_excepciones (evento_id, fecha, anulada) VALUES (?, ?, 1)"
                    " ON CONFLICT (evento_id, fecha) DO UPDATE SET anulada = 1", (id_evento, original))


# --- Avisos al guardar (no bloquean) ----------------------------------------------------------------------

def _minutos(hora: str) -> int:
    h, m = hora.split(":")
    return int(h) * 60 + int(m)


def _solapan(a_ini: str, a_fin: str | None, b_ini: str, b_fin: str | None) -> bool:
    """Dos citas con hora se pisan. Sin hora de fin, se cuenta una hora."""
    a0, b0 = _minutos(a_ini), _minutos(b_ini)
    a1 = _minutos(a_fin) if a_fin else a0 + 60
    b1 = _minutos(b_fin) if b_fin else b0 + 60
    return a0 < b1 and b0 < a1


def avisos_al_guardar(con, id_evento: str, hoy: date | None = None) -> list[str]:
    """Si cae en festivo, si un participante está ausente o si se pisa con otra cita con hora de la misma persona."""
    fila = obtener(con, id_evento)
    gente = participantes(con, id_evento)
    nombres = dict(con.execute("SELECT id, nombre FROM personas_equipo"))
    inicio = date.fromisoformat(fila["fecha"])
    fin = date.fromisoformat(fila["fecha_fin"] or fila["fecha"])
    avisos = []
    for f in con.execute("SELECT fecha, nombre FROM festivos WHERE fecha BETWEEN ? AND ? ORDER BY fecha",
                         (inicio.isoformat(), fin.isoformat())):
        avisos.append(f"El {date.fromisoformat(f[0]).strftime('%d/%m/%Y')} es festivo ({f[1]}).")
    for p in gente:
        if con.execute("SELECT 1 FROM ausencias WHERE estado = 'aprobada' AND motivo <> 'teletrabajo'"
                       " AND persona_id = ? AND desde <= ? AND hasta >= ?",
                       (p, fin.isoformat(), inicio.isoformat())).fetchone():
            avisos.append(f"{nombres.get(p, 'Un participante')} está ausente ese día.")
    if fila["hora_inicio"] and gente:
        todos = agenda.Contexto(None, hoy or date.today(), {"agenda": 2}, None, True, None)
        for otro in agenda._anotaciones(con, inicio, fin, todos, ver_todo=True):
            if otro.origen_id == id_evento or not otro.hora_inicio or otro.estado == "anulada":
                continue
            comunes = set(otro.personas) & set(gente)
            if comunes and otro.fecha <= fila["fecha"] <= otro.ultimo_dia and _solapan(
                    fila["hora_inicio"], fila["hora_fin"], otro.hora_inicio, otro.hora_fin):
                quien = ", ".join(sorted(nombres.get(p, "?") for p in comunes))
                avisos.append(f"{quien} ya tiene otra cita a esa hora el "
                              f"{date.fromisoformat(otro.fecha).strftime('%d/%m/%Y')}.")
    return avisos


def proximas_de_expediente(con, id_expediente: str, ctx: agenda.Contexto, dias: int = 90) -> list[agenda.Evento]:
    """Fechas del expediente (de todas las fuentes) de hace 30 días a dentro de `dias`."""
    desde, hasta = ctx.hoy - timedelta(days=30), ctx.hoy + timedelta(days=dias)
    return agenda.eventos(con, desde, hasta, ctx.usuario, {"expediente": id_expediente}, ctx=ctx)
