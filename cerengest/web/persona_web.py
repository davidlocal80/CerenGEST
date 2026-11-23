"""P15: pantallas propias de la entidad de una persona física (no existen en la comunidad: `persona.endpoint_permitido`)."""

from __future__ import annotations

from flask import render_template, request

from .. import persona


def registrar(app, con, ejecutar, volver):
    @app.get("/persona/opciones")
    def titular_opciones():
        return render_template("titular_opciones.html", ajustes=persona.ajustes(con))

    @app.post("/persona/opciones")
    def titular_opciones_guardar():
        ejecutar(persona.guardar_ajustes, con, request.form.getlist("ajuste"), ok="Opciones guardadas.")
        return volver()
