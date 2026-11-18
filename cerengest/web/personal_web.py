"""Pantallas de P13: personal (solo socios), fichaje de cada empleado y protección de datos."""

from __future__ import annotations

from datetime import date

from flask import abort, flash, redirect, render_template, request, url_for

from .. import bd
from .. import personal as pers
from .. import proteccion_datos as rgpd
from ..terceros import DatoInvalido


def registrar(app, con, ejecutar, volver):
    def _carpeta(clave):
        carpeta = app.config.get(clave)
        if not carpeta:
            abort(404)
        return carpeta

    @app.context_processor
    def _fichaje():
        """Botón «Entrar» / «Salir» en la cabecera, solo para quien tiene ficha de empleado o becario (no socios)."""
        def estado():
            try:
                e = pers.empleado_de_usuario(con, bd.usuario_actual.get())
            except Exception:
                return None
            if e is None:
                return None
            return {"empleado": e, "dentro": pers.abierta(con, e["id"], date.today().isoformat()) is not None}
        return {"FICHAJE": estado}

    # --- Personal ---
    @app.route("/personal", methods=["GET", "POST"])
    def personal_pantalla():
        mes = request.args.get("mes") or date.today().strftime("%Y-%m")
        if request.method == "POST":
            id_e, ok = ejecutar(pers.guardar, con, request.form.get("persona", ""), request.form.to_dict(),
                                ok="Ficha de personal creada.")
            return redirect(url_for("personal_ficha", id_e=id_e)) if ok else volver()
        con_ficha = {e["persona_id"] for e in pers.empleados(con)}
        personas = [p for p in con.execute("SELECT id, nombre FROM personas_equipo WHERE activo = 1 ORDER BY nombre")
                    if p["id"] not in con_ficha]
        return render_template("personal.html", lista=pers.empleados(con), personas=personas, mes=mes,
                               becarios=pers.dias_del_mes(con, mes), CLASES=pers.CLASES, hoy=date.today().isoformat())

    @app.route("/personal/<id_e>", methods=["GET", "POST"])
    def personal_ficha(id_e):
        try:
            e = pers.obtener(con, id_e)
        except DatoInvalido:
            abort(404)
        hoy = date.today()
        mes = request.args.get("mes") or hoy.strftime("%Y-%m")
        try:
            anio = int(request.args.get("anio") or hoy.year)
        except ValueError:
            abort(404)
        if request.method == "POST":
            accion = request.form.get("accion")
            if accion == "ficha":
                ejecutar(pers.guardar, con, e["persona_id"], request.form.to_dict(), id_e, ok="Ficha guardada.")
            elif accion == "dias":
                ejecutar(pers.guardar_dias, con, id_e, request.form.get("mes", ""), request.form.get("dias"),
                         ok="Días de prácticas guardados.")
            elif accion == "coste":
                ejecutar(pers.aplicar_coste_real, con, id_e, int(request.form.get("anio") or hoy.year),
                         ok="Coste de sus nóminas puesto en la calculadora (coste hora).")
            elif accion == "contrato":
                archivo = request.files.get("contrato")
                if archivo is None or not archivo.filename:
                    flash("Elige el archivo del contrato.", "error")
                else:
                    ejecutar(pers.guardar_contrato, con, id_e, _carpeta("CARPETA_PERSONAL"), archivo.filename,
                             archivo.read(), ok="Contrato guardado en la carpeta de personal.")
            elif accion == "corregir":
                ejecutar(pers.corregir, con, request.form.get("jornada", ""), request.form.get("entrada", ""),
                         request.form.get("salida"), request.form.get("pausa_min"), request.form.get("motivo", ""),
                         ok="Corregido. La versión anterior queda en el historial.")
            elif accion == "anadir":
                ejecutar(pers.anadir, con, id_e, request.form.get("fecha", ""), request.form.get("entrada", ""),
                         request.form.get("salida"), request.form.get("pausa_min"), request.form.get("motivo", ""),
                         ok="Fichaje añadido.")
            elif accion == "exportar":
                res, ok = ejecutar(pers.exportar_mes, con, id_e, request.form.get("mes", mes),
                                   _carpeta("CARPETA_EXPORTACIONES"))
                if ok:
                    flash(f"Registro del mes exportado: {res[0].name} (para firmar; el PDF se saca con Word) y "
                          f"{res[1].name}.", "ok")
            return volver()
        return render_template("personal_ficha.html", e=e, mes=mes, anio=anio, informe=pers.informe_mes(con, id_e, mes),
                               nominas=pers.nominas(con, id_e), coste=pers.coste_real(con, id_e, anio),
                               CLASES=pers.CLASES, SITUACIONES=pers.SITUACIONES, CONTRATOS=pers.CONTRATOS,
                               CONVENIO=pers.CONVENIO, historial=lambda id_j: pers.historial(con, id_j))

    # --- Fichaje de cada empleado (libre: la ruta comprueba que tiene ficha) ---
    @app.route("/fichaje", methods=["GET", "POST"])
    def fichaje_mio():
        e = pers.empleado_de_usuario(con, bd.usuario_actual.get())
        if e is None:
            abort(404)
        if request.method == "POST":
            res, ok = ejecutar(pers.fichar, con, e["id"])
            if ok:
                flash("Entrada fichada." if res[0] == "entrada" else "Salida fichada.", "ok")
            return volver()
        mes = request.args.get("mes") or date.today().strftime("%Y-%m")
        return render_template("fichaje.html", informe=pers.informe_mes(con, e["id"], mes), mes=mes, minutos=pers.minutos)

    # --- Protección de datos ---
    @app.route("/configuracion/proteccion-datos", methods=["GET", "POST"])
    def proteccion_datos():
        if request.method == "POST":
            if request.form.get("accion") == "registro":
                destino, ok = ejecutar(rgpd.registro_actividades, con, _carpeta("CARPETA_EXPORTACIONES"))
                if ok:
                    flash(f"Registro de actividades de tratamiento: {destino}.", "ok")
            else:
                ejecutar(rgpd.guardar_plazos, con, {k.split(":", 1)[1]: v for k, v in request.form.items()
                                                    if k.startswith("plazo:")}, ok="Plazos guardados.")
            return volver()
        return render_template("proteccion_datos.html", plazos=rgpd.plazos(con), PLAZOS=rgpd.PLAZOS,
                               pasados=rgpd.pasados_de_plazo(con), clausula=rgpd.clausula(con),
                               puede_exportar=app.config.get("CARPETA_EXPORTACIONES") is not None)

    @app.post("/terceros/<id_tercero>/consentimiento")
    def tercero_consentimiento(id_tercero):
        ejecutar(rgpd.anotar_consentimiento, con, id_tercero, request.form.get("fecha", ""),
                 request.form.get("clase", ""), request.form.get("documento"), request.form.get("nota"),
                 ok="Anotado.")
        return volver()

    @app.post("/terceros/<id_tercero>/datos")
    def tercero_datos(id_tercero):
        destino, ok = ejecutar(rgpd.exportar_persona, con, id_tercero, _carpeta("CARPETA_EXPORTACIONES"))
        if ok:
            flash(f"Todo lo de esta persona, en {destino}.", "ok")
        return volver()

    @app.post("/terceros/<id_tercero>/anonimizar")
    def tercero_anonimizar(id_tercero):
        ejecutar(rgpd.anonimizar, con, id_tercero, ok="Anonimizado: se han quitado el nombre, el NIF y el contacto.")
        return volver()

    app.jinja_env.globals.update(CLASES_CONSENTIMIENTO=rgpd.CLASES_CONSENTIMIENTO,
                                 consentimientos_de=lambda id_t: rgpd.consentimientos(con, id_t),
                                 puede_anonimizar=lambda id_t: rgpd.puede_anonimizar(con, id_t))
