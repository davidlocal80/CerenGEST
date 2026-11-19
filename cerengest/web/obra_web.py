"""Diario de obra (P9): rutas. Todo del módulo `obra` (endpoints «encargos_…»)."""

from __future__ import annotations

import mimetypes
from datetime import date

from flask import abort, render_template, request, send_file

from .. import bd, contabilidad, obra
from .. import usuarios as us
from ..terceros import DatoInvalido


def registrar(app, con, ejecutar, volver, carpeta_documentos=None, carpeta_plantillas=None):

    def expediente_o_404(id_expediente):
        return con.execute("SELECT * FROM expedientes WHERE id = ?", (id_expediente,)).fetchone() or abort(404)

    @app.context_processor
    def obra_ctx():
        return {"CLASES_DIARIO": obra.CLASES, "ESTADOS_OBRA": obra.ESTADOS,
                "OBRA_EXPEDIENTE": lambda id_e: obra.datos(con, id_e),
                "DIARIO_RECIENTE": lambda id_e: obra.diario(con, id_e)[:5],
                "CERTIFICACIONES": lambda id_e: obra.certificaciones(con, id_e),
                "ACTAS_OBRA": lambda id_e: obra.actas(con, id_e)}

    @app.get("/encargos/obras")
    def encargos_obras():
        filtro, params = us.filtro_expedientes(con, bd.usuario_actual.get())
        return render_template("obras.html", obras=obra.obras(con, filtro, params))

    @app.get("/encargos/<id_expediente>/diario")
    def encargos_diario(id_expediente):
        e = expediente_o_404(id_expediente)
        clase = request.args.get("clase") if request.args.get("clase") in obra.CLASES else None
        return render_template("diario_obra.html", e=e, datos=obra.datos(con, id_expediente),
                               entradas=obra.diario(con, id_expediente, clase), clase=clase,
                               hoy=date.today().isoformat(),
                               contactos=con.execute("SELECT nombre, papel FROM expediente_contactos"
                                                     " WHERE expediente_id = ? ORDER BY orden", (id_expediente,)).fetchall())

    @app.post("/encargos/<id_expediente>/obra")
    def encargos_obra_datos(id_expediente):
        expediente_o_404(id_expediente)
        f = request.form

        def guardar():
            importe = f.get("importe_contrata", "").strip()
            obra.guardar_datos(con, id_expediente, fecha_inicio=f.get("fecha_inicio"),
                               fecha_fin_prevista=f.get("fecha_fin_prevista"), fecha_fin=f.get("fecha_fin"),
                               contratista=f.get("contratista"),
                               importe_contrata_cent=contabilidad.a_centimos(importe) if importe else None,
                               control_economico=bool(f.get("control_economico")), estado=f.get("estado", "en_curso"))

        ejecutar(guardar, ok="Datos de la obra guardados.")
        return volver()

    @app.post("/encargos/<id_expediente>/diario")
    def encargos_diario_nuevo(id_expediente):
        expediente_o_404(id_expediente)
        f = request.form
        adjuntos = [(a.filename, a.read()) for a in request.files.getlist("adjuntos") if a and a.filename]
        ejecutar(obra.anotar, con, id_expediente, clase=f.get("clase", ""), texto=f.get("texto", ""),
                 fecha=f.get("fecha"), asistentes=f.get("asistentes"), proxima_visita=f.get("proxima_visita"),
                 corrige_a=f.get("corrige_a") or None, adjuntos=adjuntos, carpeta_expedientes=carpeta_documentos,
                 ok="Anotado en el diario de obra.")
        return volver()

    @app.get("/encargos/<id_expediente>/libro")
    def encargos_libro(id_expediente):
        e = expediente_o_404(id_expediente)
        return render_template("libro_ordenes.html", e=e, datos=obra.datos(con, id_expediente),
                               ordenes=obra.libro(con, id_expediente),
                               estudio=dict(con.execute("SELECT clave, valor FROM metadatos").fetchall()))

    @app.get("/encargos/adjunto/<id_adjunto_obra>")
    def encargos_adjunto(id_adjunto_obra):
        if not carpeta_documentos:
            abort(404)
        try:
            ruta = obra.ruta_adjunto(con, id_adjunto_obra, carpeta_documentos)
        except DatoInvalido:
            abort(404)
        if not ruta.is_file():
            abort(404)
        en_linea = ruta.suffix.lower() in obra.SE_VEN_EN_LINEA
        r = send_file(ruta, mimetype=mimetypes.guess_type(ruta.name)[0] or "application/octet-stream",
                      as_attachment=not en_linea, download_name=ruta.name)
        r.headers["Content-Security-Policy"] = "sandbox"
        return r


    # --- Acta de visita ---
    @app.get("/encargos/entrada/<id_entrada>/acta")
    def encargos_acta(id_entrada):
        d = con.execute("SELECT * FROM obra_diario WHERE id = ?", (id_entrada,)).fetchone() or abort(404)
        e = expediente_o_404(d["expediente_id"])
        from .. import lector_claude

        borrador = obra.acta(con, id_entrada)
        return render_template("acta_visita.html", e=e, d=d, borrador=borrador,
                               fotos=con.execute("SELECT * FROM obra_adjuntos WHERE entrada_id = ? AND clase = 'foto'",
                                                 (id_entrada,)).fetchall(),
                               claude_no=lector_claude.disponible(),
                               actas=[a for a in obra.actas(con, d["expediente_id"]) if a["entrada_id"] == id_entrada],
                               hay_plantilla=bool(carpeta_plantillas and carpeta_documentos))

    @app.post("/encargos/entrada/<id_entrada>/acta")
    def encargos_acta_accion(id_entrada):
        f = request.form
        accion = f.get("accion")
        if accion == "borrador":
            ejecutar(obra.guardar_borrador, con, id_entrada, f.get("cuerpo", ""), ok="Borrador guardado.")
        elif accion == "proponer":
            ejecutar(obra.proponer_acta, con, id_entrada,
                     ok="Claude ha propuesto una redacción: revísala antes de generar el acta.")
        elif accion == "generar":
            archivos, ok = ejecutar(obra.generar_acta, con, id_entrada, carpeta_plantillas, carpeta_documentos,
                                    cuerpo=f.get("cuerpo"), fotos=f.getlist("foto"), pdf=bool(f.get("pdf")))
            if ok:
                from flask import flash

                flash("Acta guardada: " + ", ".join(a.name for a in archivos), "ok")
        else:
            abort(404)
        return volver()

    @app.get("/encargos/acta/<id_acta>")
    def encargos_acta_archivo(id_acta):
        if not carpeta_documentos:
            abort(404)
        try:
            ruta = obra.ruta_acta(con, id_acta, carpeta_documentos, pdf=request.args.get("pdf") == "1")
        except DatoInvalido:
            abort(404)
        if not ruta.is_file():
            abort(404)
        r = send_file(ruta, as_attachment=ruta.suffix.lower() != ".pdf", download_name=ruta.name,
                      mimetype=mimetypes.guess_type(ruta.name)[0] or "application/octet-stream")
        r.headers["Content-Security-Policy"] = "sandbox"
        return r

    # --- Certificaciones ---
    @app.post("/encargos/<id_expediente>/certificaciones")
    def encargos_certificaciones(id_expediente):
        expediente_o_404(id_expediente)
        f = request.form

        def anadir():
            importe = f.get("importe", "").strip()
            return obra.anadir_certificacion(con, id_expediente, f.get("fecha", ""),
                                             contabilidad.a_centimos(importe) if importe else None, f.get("nota"))

        ejecutar(anadir, ok="Certificación anotada.")
        return volver()

    @app.post("/encargos/certificacion/<id_certificacion>")
    def encargos_certificacion(id_certificacion):
        ejecutar(obra.anular_certificacion, con, id_certificacion, ok="Certificación anulada.")
        return volver()
