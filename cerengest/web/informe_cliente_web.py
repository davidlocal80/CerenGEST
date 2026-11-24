"""P19: informe de estado para el cliente (rutas). Módulo `documentos` (endpoints «documento_informe_cliente…»);
cada apartado exige además el módulo del que sale (`informe_cliente.MODULO_DE`)."""

from __future__ import annotations

import mimetypes

from flask import abort, flash, render_template, request, send_file

from .. import bd, informe_cliente
from .. import usuarios as us
from ..terceros import DatoInvalido


def registrar(app, con, ejecutar, volver, carpeta_plantillas=None, carpeta_documentos=None):

    def niveles():
        return us.permisos(con, bd.usuario_actual.get() or "")

    @app.route("/expedientes/<id_expediente>/informe-cliente", methods=["GET", "POST"])
    def documento_informe_cliente(id_expediente):
        e = con.execute("""SELECT e.*, t.nombre AS cliente, t.email FROM expedientes e
                           LEFT JOIN terceros t ON t.id = e.cliente_id WHERE e.id = ?""", (id_expediente,)).fetchone()
        if e is None:
            abort(404)
        if request.method == "POST":
            f = request.form
            archivos, ok = ejecutar(informe_cliente.generar, con, id_expediente, niveles(),
                                    claves=set(f.getlist("linea")), facturas=bool(f.get("facturas")),
                                    carpeta_plantillas=carpeta_plantillas, carpeta_expedientes=carpeta_documentos,
                                    pdf=bool(f.get("pdf")))
            if ok:
                flash("Informe para el cliente guardado en «Para el cliente»: " + ", ".join(a.name for a in archivos)
                      + ".", "ok")
                if f.get("correo"):
                    ejecutar(informe_cliente.borrador_correo, con, id_expediente, archivos[-1],
                             ok="Borrador en Outlook con el informe adjunto: revísalo y envíalo tú desde allí.")
            return volver()
        return render_template("informe_cliente.html", e=e, d=informe_cliente.lineas(con, id_expediente, niveles()),
                               SECCIONES=informe_cliente.SECCIONES,
                               generados=informe_cliente.generados(con, id_expediente, carpeta_documentos))

    @app.get("/expedientes/<id_expediente>/informe-cliente/<nombre>")
    def documento_informe_cliente_archivo(id_expediente, nombre):
        try:
            ruta = informe_cliente.ruta_generado(con, id_expediente, nombre, carpeta_documentos)
        except DatoInvalido:
            abort(404)
        if not ruta.is_file():
            abort(404)
        r = send_file(ruta, as_attachment=ruta.suffix.lower() != ".pdf", download_name=ruta.name,
                      mimetype=mimetypes.guess_type(ruta.name)[0] or "application/octet-stream")
        r.headers["Content-Security-Policy"] = "sandbox"
        return r
