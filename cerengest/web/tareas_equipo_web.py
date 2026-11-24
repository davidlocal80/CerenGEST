"""P18: tareas del estudio (rutas). Módulo de permisos `obra` (endpoints «encargos_tarea…»).

Quien solo ve sus expedientes asignados solo llega a las tareas de esos expedientes: `id_tarea` está en
`permisos._EXPEDIENTE_DE` y una tarea sin expediente da 404, como un expediente que no es suyo.
"""

from __future__ import annotations

from datetime import date

from flask import abort, redirect, render_template, request, url_for

from .. import bd, tareas
from .. import usuarios as us
from ..terceros import DatoInvalido


def registrar(app, con, ejecutar, volver):

    def usuario():
        return bd.usuario_actual.get()

    def alcance():
        """Filtro sobre `t.expediente_id` del usuario: quien solo ve lo asignado no ve las tareas sin expediente."""
        return us.filtro_expedientes(con, usuario(), "t.expediente_id")

    def gente():
        return con.execute("SELECT id, nombre FROM personas_equipo WHERE activo = 1 ORDER BY nombre COLLATE NOCASE"
                           ).fetchall()

    def expedientes_abiertos():
        sql, params = us.filtro_expedientes(con, usuario())
        return con.execute("SELECT e.id, e.codigo, e.titulo FROM expedientes e WHERE e.estado IN ('presupuesto',"
                           " 'encargo')" + sql + " ORDER BY e.codigo DESC", params).fetchall()

    def persona_propia():
        fila = con.execute("SELECT id FROM personas_equipo WHERE usuario_id = ? ORDER BY activo DESC LIMIT 1",
                           (usuario() or "",)).fetchone()
        return fila[0] if fila else None

    def solo_asignados() -> bool:
        return us.expedientes_visibles(con, usuario()) is not None

    @app.context_processor
    def tareas_ctx():
        return {"TAREAS_EXPEDIENTE": lambda id_e: tareas.de_expediente(con, id_e),
                "TAREAS_DE_PASOS": lambda id_e: tareas.abiertas_de_pasos(con, id_e),
                "GENTE_TAREAS": gente, "ESTADOS_TAREA": tareas.ESTADOS, "PRIORIDADES_TAREA": tareas.PRIORIDADES,
                "COLUMNAS_TAREA": tareas.COLUMNAS, "ORIGENES_TAREA": tareas.ORIGENES,
                "tarea_vencida": tareas.vencida}

    def _datos(f):
        return {k: f.get(k, "") for k in ("titulo", "detalle", "expediente_id", "persona_id", "vence", "dia_previsto",
                                          "horas_previstas", "prioridad")}

    # --- Alta ---------------------------------------------------------------------------------------------------------

    @app.post("/encargos/tareas")
    def encargos_tareas_nueva():
        d = _datos(request.form)

        def crear():
            if not d["expediente_id"] and solo_asignados():
                raise DatoInvalido("Elige uno de tus expedientes.", campo="expediente_id")
            return tareas.crear(con, d.pop("titulo"), **d)

        ejecutar(crear, ok="Tarea creada.")
        return volver()

    @app.post("/encargos/paso/<id_paso>/tarea")
    def encargos_paso_tarea(id_paso):
        ejecutar(tareas.desde_paso, con, id_paso, request.form.get("persona_id") or None,
                 ok="Tarea creada: al terminarla, el paso quedará hecho.")
        return volver()

    @app.post("/encargos/correo/<id_correo>/tarea")
    def encargos_correo_tarea(id_correo):
        ejecutar(tareas.desde_correo, con, id_correo, persona_propia(), ok="Tarea creada desde el correo.")
        return volver()

    @app.post("/encargos/nota/<id_nota>/tarea")
    def encargos_nota_tarea(id_nota):
        ejecutar(tareas.desde_nota, con, id_nota, persona_propia(), ok="Tarea creada desde la nota.")
        return volver()

    # --- Ficha ----------------------------------------------------------------------------------------------------------

    @app.get("/encargos/tarea/<id_tarea>")
    def encargos_tarea(id_tarea):
        try:
            t = tareas.ficha(con, id_tarea)
        except DatoInvalido:
            abort(404)
        if t["expediente_id"] is None and solo_asignados():
            abort(404)
        partes = con.execute("""SELECT h.fecha, h.horas, h.nota, p.nombre FROM partes_horas h
                                JOIN personas_equipo p ON p.id = h.persona_id WHERE h.tarea_id = ?
                                ORDER BY h.fecha DESC""", (id_tarea,)).fetchall()
        paso = None
        if t["origen"] == "paso":
            paso = con.execute("SELECT texto, hecho FROM expediente_pasos WHERE id = ?", (t["origen_id"],)).fetchone()
        return render_template("tarea.html", t=t, comentarios=tareas.comentarios(con, id_tarea), partes=partes,
                               paso=paso, expedientes=expedientes_abiertos(), hoy=date.today().isoformat())

    @app.post("/encargos/tarea/<id_tarea>")
    def encargos_tarea_guardar(id_tarea):
        f = request.form
        accion = f.get("accion", "guardar")
        if accion == "guardar":
            d = _datos(f)
            if not d["expediente_id"] and solo_asignados():
                abort(404)
            ejecutar(tareas.guardar, con, id_tarea, d, ok="Tarea guardada.")
        elif accion == "mover":
            estado = f.get("estado", "")
            ejecutar(tareas.mover, con, id_tarea, estado, f.get("antes_de") or None,
                     ok=f"Tarea en «{tareas.ESTADOS.get(estado, estado)}».")
        elif accion == "anular":
            ejecutar(tareas.anular, con, id_tarea, ok="Tarea anulada (no se borra: queda en el historial).")
        elif accion == "comentar":
            ejecutar(tareas.comentar, con, id_tarea, f.get("texto", ""), ok="Comentario añadido.")
        else:
            abort(400)
        return volver()

    # --- Desde la agenda (la ruta es de la agenda; crear la tarea exige además el seguimiento en edición) -------------

    @app.post("/agenda/anotacion/<id_evento>/tarea")
    def agenda_anotacion_tarea(id_evento):
        from .. import agenda

        id_t, ok = ejecutar(tareas.desde_anotacion, con, id_evento, agenda.contexto(con, usuario()),
                            ok="Pasada a tarea: la anotación queda anulada en la agenda.")
        if ok:
            return redirect(url_for("encargos_tarea", id_tarea=id_t))
        return volver()
