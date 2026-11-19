"""Seguimiento de encargos (P9): pasos, plazos, trámites y la pantalla «Encargos → Control de encargos»."""

from __future__ import annotations

from datetime import date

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
                "PLANTILLAS_PASOS": lambda: seguimiento.plantillas(con),
                "PLAZOS_EXPEDIENTE": lambda id_e: seguimiento.plazos(con, id_e),
                "TRAMITES_EXPEDIENTE": lambda id_e: seguimiento.tramites(con, id_e),
                "CLASES_PLAZO": seguimiento.CLASES_PLAZO, "ESTADOS_TRAMITE": seguimiento.ESTADOS_TRAMITE}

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

    # --- Plazos ---
    @app.post("/encargos/<id_expediente>/plazos")
    def encargos_plazos_nuevo(id_expediente):
        existe(id_expediente)
        f = request.form
        ejecutar(seguimiento.crear_plazo, con, id_expediente, f.get("clase", ""), f.get("descripcion", ""),
                 f.get("fecha", ""), f.get("aviso_dias", "7"), f.get("nota"), ok="Plazo anotado: sale en la agenda.")
        return volver()

    @app.post("/encargos/plazo/<id_plazo>")
    def encargos_plazo(id_plazo):
        ejecutar(seguimiento.cambiar_plazo, con, id_plazo, request.form.get("estado", ""))
        return volver()

    # --- Trámites ---
    def _datos_tramite(f):
        return dict(estado=f.get("estado", "preparando"), fecha_presentacion=f.get("fecha_presentacion"),
                    numero_registro=f.get("numero_registro"), proxima_revision=f.get("proxima_revision"),
                    nota=f.get("nota"))

    @app.post("/encargos/<id_expediente>/tramites")
    def encargos_tramites_nuevo(id_expediente):
        existe(id_expediente)
        f = request.form
        ejecutar(seguimiento.crear_tramite, con, id_expediente, f.get("organismo", ""), f.get("asunto", ""),
                 **_datos_tramite(f), ok="Trámite anotado.")
        return volver()

    @app.post("/encargos/tramite/<id_tramite>")
    def encargos_tramite(id_tramite):
        ejecutar(seguimiento.actualizar_tramite, con, id_tramite, **_datos_tramite(request.form),
                 ok="Trámite actualizado.")
        return volver()

    @app.get("/encargos/plazos")
    def encargos_plazos():
        filtro, params = us.filtro_expedientes(con, bd.usuario_actual.get())
        return render_template("encargos_plazos.html", plazos=seguimiento.plazos_pendientes(con, filtro, params),
                               tramites=seguimiento.tramites_abiertos(con, filtro, params),
                               hoy=date.today().isoformat())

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
        return render_template("encargos.html", encargos=encargos, hoy=date.today().isoformat())


def registrar_hitos_y_rc(app, con, ejecutar, volver):
    """P9, tareas 7 y 8: hitos ligados a pasos y obras para el seguro de RC."""
    from datetime import date as _date

    from flask import Response

    from .. import contabilidad

    @app.context_processor
    def hitos_rc_ctx():
        return {"HITOS_EXPEDIENTE": lambda id_e: seguimiento.hitos_del_expediente(con, id_e),
                "HITOS_POR_FACTURAR": lambda id_e: seguimiento.hitos_por_facturar(con, " AND e.id = ?", [id_e]),
                "RC_EXPEDIENTE": lambda id_e: con.execute("SELECT * FROM obras_rc WHERE expediente_id = ?"
                                                          " ORDER BY anio DESC", (id_e,)).fetchall()}

    @app.post("/presupuestos/hito/<id_hito>/paso")
    def presupuesto_hito_paso(id_hito):
        ejecutar(seguimiento.ligar_hito, con, id_hito, request.form.get("paso") or None,
                 ok="Hito ligado: cuando se haga el paso, saldrá el aviso de facturarlo.")
        return volver()

    def _anio():
        try:
            return int(request.values.get("anio") or _date.today().year - 1)
        except ValueError:
            return _date.today().year - 1

    @app.get("/encargos/rc")
    def encargos_rc():
        anio = _anio()
        filtro, params = us.filtro_expedientes(con, bd.usuario_actual.get())
        return render_template("obras_rc.html", anio=anio, obras=seguimiento.obras_rc(con, anio, filtro, params),
                               candidatas=seguimiento.candidatas_rc(con, anio, filtro, params))

    @app.get("/encargos/rc/excel")
    def encargos_rc_excel():
        anio = _anio()
        filtro, params = us.filtro_expedientes(con, bd.usuario_actual.get())
        contenido = seguimiento.excel_rc(con, anio, filtro, params)
        return Response(contenido, mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                        headers={"Content-Disposition": f'attachment; filename="obras_rc_{anio}.xlsx"',
                                 "Content-Security-Policy": "sandbox"})

    @app.post("/encargos/<id_expediente>/rc")
    def encargos_rc_guardar(id_expediente):
        f = request.form
        anio = _anio()
        if f.get("accion") == "proponer":
            ejecutar(lambda: seguimiento.guardar_rc(con, id_expediente, seguimiento.propuesta_rc(con, id_expediente,
                                                                                                  anio)),
                     ok=f"Añadida a la declaración de {anio} con los datos de la ficha: revísala.")
            return volver()

        def guardar():
            pem = f.get("pem", "").strip()
            datos = {k: f.get(k) for k in ("fecha_visado", "fecha_inicio", "fecha_fin", "coautoria_pct",
                                           "clase_intervencion", "uso", "superficie", "municipio", "nota")}
            return seguimiento.guardar_rc(con, id_expediente,
                                          {**datos, "anio": anio, "pem_cent": contabilidad.a_centimos(pem) if pem else None},
                                          f.get("id_rc") or None)

        ejecutar(guardar, ok="Obra guardada en la declaración.")
        return volver()

    @app.post("/encargos/rc/<id_rc>/quitar")
    def encargos_rc_quitar(id_rc):
        ejecutar(seguimiento.quitar_rc, con, id_rc, ok="Quitada de la declaración.")
        return volver()
