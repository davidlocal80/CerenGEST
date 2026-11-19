"""Entregas con versiones (P8, tarea 4): rutas."""

from __future__ import annotations

from flask import abort, render_template, request

from .. import entregas
from ..terceros import DatoInvalido


def registrar(app, con, ejecutar, volver, carpeta_documentos=None):

    @app.get("/entregas/<id_expediente>")
    def entregas_expediente(id_expediente):
        e = con.execute("SELECT * FROM expedientes WHERE id = ?", (id_expediente,)).fetchone() or abort(404)
        try:
            lista = entregas.archivos_entregables(con, id_expediente, carpeta_documentos) if carpeta_documentos else []
        except (DatoInvalido, OSError):
            lista = []
        return render_template("entregas.html", e=e, archivos=lista, anteriores=entregas.de_expediente(con, id_expediente),
                               hay_carpeta=bool(carpeta_documentos), maximo=entregas.MAX_LISTA)

    @app.post("/entregas/<id_expediente>/nueva")
    def entregas_nueva(id_expediente):
        f = request.form
        ejecutar(entregas.nueva, con, id_expediente, carpeta_documentos, f.getlist("archivo"), f.get("descripcion", ""),
                 f.get("fecha") or None, ok="Entrega guardada en su carpeta de versión.")
        return volver()

    @app.context_processor
    def entregas_ctx():
        return {"ENTREGAS_EXPEDIENTE": lambda id_e: entregas.de_expediente(con, id_e)}
