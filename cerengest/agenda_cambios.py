"""P17: cambiar desde la agenda fechas que viven en otro sitio, y apuntar ausencias.

La agenda nunca escribe en la tabla de origen: llama a la función de negocio del origen y exige el permiso de
edición **del origen** (expedientes para la entrega y la visita, honorarios para los hitos). Las ausencias son de la
planificación (P3): cada persona cambia las suyas y los socios las de todos, con la agenda en edición.
"""

from __future__ import annotations

from datetime import date

from . import agenda
from . import carga_trabajo
from . import expedientes as exp
from . import hitos
from . import personas
from .terceros import DatoInvalido

# origen → (módulo cuyo permiso de edición hace falta, consulta del expediente del objeto)
ORIGENES = {
    "entrega": ("expedientes", "SELECT id FROM expedientes WHERE id = ?"),
    "visita_encargo": ("expedientes", "SELECT id FROM expedientes WHERE id = ?"),
    "hito": ("honorarios", "SELECT expediente_id FROM hitos_facturacion WHERE id = ?"),
}


def _fin_por_encargo(plan) -> dict[str, tuple]:
    return {e.id: (e.codigo, e.etiqueta, e.fin, e.holgura, e.persona_id) for e in plan.encargos if not e.provisional}


def _retrasos(antes: dict, despues: dict, persona: str | None = None) -> list[str]:
    """Encargos (de `persona`, si se da) que quedan con retraso o con más retraso que antes."""
    avisos = []
    for id_e, (codigo, etiqueta, fin, holgura, quien) in despues.items():
        if persona and quien != persona or holgura is None or holgura >= 0:
            continue
        previo = antes.get(id_e)
        if previo is not None and previo[3] is not None and previo[3] <= holgura:
            continue
        dias = -holgura
        cuanto = (f"{dias // 7} semana{'s' if dias // 7 > 1 else ''}" if dias % 7 == 0 else f"{dias} días")
        avisos.append(f"Con estas fechas, la entrega de {codigo}{' ' + etiqueta if etiqueta else ''} queda con "
                      f"{cuanto} de retraso.")
    return avisos


def _plan(con, ctx: agenda.Contexto):
    return _fin_por_encargo(carga_trabajo.plan(con, ctx.hoy))


def _ausencia_propia_o_socio(con, ctx: agenda.Contexto, persona_id: str) -> None:
    if not ctx.puede("agenda", 2):
        raise DatoInvalido("Para apuntar ausencias hace falta el permiso de edición de la agenda.")
    if not ctx.socio and persona_id != ctx.persona:
        raise DatoInvalido("Cada persona apunta sus ausencias; las de otros, los socios.")


def apuntar_ausencia(con, ctx: agenda.Contexto, persona_id: str, desde: str, hasta: str, motivo: str,
                     nota: str | None = None) -> list[str]:
    """Apunta una ausencia y devuelve los avisos de retraso en la planificación (no bloquean).

    P18: con el visto bueno encendido, la de quien no es socio queda solicitada y no mueve nada hasta que se aprueba."""
    from . import ausencias

    _ausencia_propia_o_socio(con, ctx, persona_id or ctx.persona or "")
    estado = ausencias.estado_al_apuntar(con, ctx.usuario)
    antes = _plan(con, ctx)
    personas.anadir_ausencia(con, persona_id or ctx.persona or "", desde, hasta, motivo, nota, estado=estado,
                             pedida_por=ctx.usuario)
    if estado == "solicitada":
        return ["Queda solicitada: cuenta cuando un socio le dé el visto bueno."]
    return _retrasos(antes, _plan(con, ctx), persona_id or ctx.persona)


def cambiar_fecha(con, ctx: agenda.Contexto, origen: str, origen_id: str, fecha: str, *, fecha_fin: str | None = None,
                  quitar: bool = False) -> list[str]:
    """Cambia la fecha en su origen. Devuelve avisos de la planificación."""
    if origen == "ausencia":
        fila = con.execute("SELECT * FROM ausencias WHERE id = ?", (origen_id or "",)).fetchone()
        if fila is None:
            raise DatoInvalido("Esa ausencia no existe.")
        _ausencia_propia_o_socio(con, ctx, fila["persona_id"])
        antes = _plan(con, ctx)
        if quitar:
            personas.quitar_ausencia(con, origen_id)
        else:
            from . import ausencias

            otra_vez = ausencias.necesita_visto_bueno(con, ctx.usuario)
            personas.cambiar_ausencia(con, origen_id, fecha, fecha_fin or fecha, volver_a_pedir=otra_vez)
            if otra_vez:
                return ["Con las fechas nuevas queda solicitada otra vez: cuenta cuando un socio le dé el visto bueno."]
        return _retrasos(antes, _plan(con, ctx), fila["persona_id"])
    if origen not in ORIGENES:
        raise DatoInvalido("Esa fecha no se cambia desde la agenda: ábrela en su sitio.")
    modulo, sql = ORIGENES[origen]
    fila = con.execute(sql, (origen_id or "",)).fetchone()
    if fila is None or not ctx.ve(fila[0]):
        raise DatoInvalido("Eso ya no existe.")
    if not ctx.puede(modulo, 2):
        raise DatoInvalido("Para cambiar esta fecha hace falta el permiso de edición de donde vive.")
    try:
        date.fromisoformat(fecha or "")
    except ValueError as exc:
        raise DatoInvalido("Escribe una fecha válida.", campo="fecha") from exc
    antes = _plan(con, ctx) if origen in ("entrega", "hito") else {}
    if origen == "entrega":
        exp.cambiar_planificacion(con, origen_id, fecha_entrega=fecha)
    elif origen == "visita_encargo":
        exp.cambiar_visita(con, origen_id, fecha)
    else:
        hitos.cambiar_fecha(con, origen_id, fecha)
    return _retrasos(antes, _plan(con, ctx)) if antes else []
