"""Bloc de notas del expediente (P4, tarea 2): rutas."""

from __future__ import annotations

import mimetypes
from pathlib import Path

from flask import abort, request, send_file

from .. import notas, rutas
from ..terceros import DatoInvalido


def registrar(app, con, ejecutar, volver, carpeta_documentos=None):
    app.jinja_env.globals.update(CLASES_NOTA=notas.CLASES)

    def carpeta_de(id_expediente):
        if not carpeta_documentos:
            return None
        fila = con.execute("SELECT codigo FROM expedientes WHERE id = ?", (id_expediente,)).fetchone()
        if fila is None:
            abort(404)
        return rutas.dentro_de(carpeta_documentos, fila[0])

    def adjuntos_del_formulario():
        return [(f.filename, f.read()) for f in request.files.getlist("adjuntos") if f and f.filename]

    @app.post("/expedientes/<id_expediente>/notas")
    def expediente_notas(id_expediente):
        f = request.form
        ejecutar(notas.crear, con, id_expediente, fecha=f.get("fecha"), clase=f.get("clase", "nota"),
                 texto=f.get("texto", ""), resumen=f.get("resumen"), adjuntos=adjuntos_del_formulario(),
                 carpeta_expediente=carpeta_de(id_expediente), ok="Nota guardada.")
        return volver()

    @app.post("/notas/<id_nota>")
    def expediente_nota(id_nota):
        try:
            n = notas.obtener(con, id_nota)
        except DatoInvalido:
            abort(404)
        f = request.form
        if f.get("accion") in ("anular", "recuperar"):
            ejecutar(notas.anular, con, id_nota, f.get("accion") == "anular",
                     ok="Nota anulada." if f.get("accion") == "anular" else "Nota recuperada.")
        else:
            ejecutar(notas.corregir, con, id_nota, fecha=f.get("fecha"), clase=f.get("clase"),
                     texto=f.get("texto", ""), resumen=f.get("resumen"), adjuntos=adjuntos_del_formulario(),
                     carpeta_expediente=carpeta_de(n["expediente_id"]), ok="Nota corregida.")
        return volver()

    @app.get("/notas/adjunto/<id_adjunto>")
    def expediente_nota_adjunto(id_adjunto):
        fila = con.execute("SELECT n.expediente_id FROM notas_adjuntos a JOIN notas_expediente n ON n.id = a.nota_id"
                           " WHERE a.id = ?", (id_adjunto,)).fetchone()
        if fila is None or not carpeta_documentos:
            abort(404)
        try:
            ruta, _ = notas.adjunto(con, id_adjunto, carpeta_de(fila[0]))
        except DatoInvalido:
            abort(404)
        if not Path(ruta).exists():
            abort(404)
        en_linea = ruta.suffix.lower() in notas.SE_VEN_EN_LINEA
        respuesta = send_file(ruta, mimetype=mimetypes.guess_type(ruta.name)[0] or "application/octet-stream",
                              as_attachment=not en_linea, download_name=ruta.name)
        respuesta.headers["Content-Security-Policy"] = "sandbox"
        return respuesta
