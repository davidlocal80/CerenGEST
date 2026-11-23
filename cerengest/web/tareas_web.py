"""Configuración → Tareas del año (P16). Solo socios (endpoints «tareas_anio…»)."""

from __future__ import annotations

from datetime import date

from flask import abort, render_template, request

from .. import limites
from .. import tareas_anuales as tareas
from ..terceros import DatoInvalido


def registrar(app, con, ejecutar, volver):
    @app.get("/tareas-del-anio")
    def tareas_anio_pantalla():
        hoy = date.today()
        try:
            anio = int(request.args.get("anio") or hoy.year)
            lista = tareas.lista(con, anio)
        except (ValueError, DatoInvalido):
            abort(404)
        return render_template("tareas_anio.html", anio=anio, anios=tareas.anios(hoy), lista=lista,
                               quedan=sum(not t["hecha"] for t in lista), limites=limites.estado(anio))

    @app.post("/tareas-del-anio/<int:anio>/<codigo>")
    def tareas_anio_marcar(anio: int, codigo: str):
        hecha = request.form.get("accion") != "pendiente"
        ejecutar(tareas.marcar, con, anio, codigo, hecha, request.form.get("nota", ""),
                 ok="Tarea marcada como hecha." if hecha else "Tarea pendiente otra vez.")
        return volver()
