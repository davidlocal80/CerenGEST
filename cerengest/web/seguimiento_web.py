"""Seguimiento de encargos (P9): pasos, plazos, trámites y la pantalla «Encargos → Control de encargos»."""

from __future__ import annotations

from flask import abort, render_template, request

from .. import bd, seguimiento
from .. import usuarios as us


def registrar(app, con, ejecutar, volver):

    def existe(id_expediente):
        if not con.execute("SELECT 1 FROM expedientes WHERE id = ?", (id_expediente,)).fetchone():
            abort(404)

    @app.context_processor
    def seguimiento_ctx():
        return {"PASOS_EXPEDIENTE": lambda id_e: seguimiento.pasos(con, id_e),
                "PLANTILLAS_PASOS": lambda: seguimiento.plantillas(con)}

    # --- Pasos ---
    @app.post("/encargos/<id_expediente>/pasos")
    def encargos_pasos(id_expediente):
        existe(id_expediente)
        if request.form.get("accion") == "copiar":
            n, ok = ejecutar(seguimiento.copiar_pasos, con, id_expediente)
            if ok and not n:
                from flask import flash

                flash("Este expediente ya tiene pasos (o su tipo de encargo no tiene lista).", "importante")
        else:
            ejecutar(seguimiento.anadir_paso, con, id_expediente, request.form.get("texto", ""), ok="Paso añadido.")
        return volver()

    @app.post("/encargos/paso/<id_paso>")
    def encargos_paso(id_paso):
        f = request.form
        accion = f.get("accion")
        if accion == "hecho":
            ejecutar(seguimiento.marcar_paso, con, id_paso, True, f.get("fecha") or None, f.get("nota"))
        elif accion == "pendiente":
            ejecutar(seguimiento.marcar_paso, con, id_paso, False)
        elif accion == "quitar":
            ejecutar(seguimiento.quitar_paso, con, id_paso, ok="Paso quitado de este encargo.")
        else:
            abort(404)
        return volver()

    @app.post("/estudio/pasos")
    def estudio_pasos():
        ejecutar(seguimiento.guardar_plantilla, con, request.form.get("categoria", ""), request.form.get("pasos", ""),
                 ok="Lista de pasos guardada. Vale para los encargos nuevos; los que ya tienen pasos no cambian.")
        return volver()

    # --- Control de encargos ---
    @app.get("/encargos")
    def encargos_pantalla():
        filtro, params = us.filtro_expedientes(con, bd.usuario_actual.get())
        filas = con.execute(
            f"""SELECT e.id, e.codigo, e.titulo, e.categoria, t.nombre AS cliente FROM expedientes e
                LEFT JOIN terceros t ON t.id = e.cliente_id
                WHERE e.estado = 'encargo'{filtro} ORDER BY e.codigo DESC""", params).fetchall()
        encargos = [{"e": f, **seguimiento.resumen(con, f["id"])} for f in filas]
        encargos.sort(key=lambda x: (x["orden"], x["e"]["codigo"]))
        return render_template("encargos.html", encargos=encargos)
