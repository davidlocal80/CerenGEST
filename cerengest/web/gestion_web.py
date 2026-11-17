"""Gestión → Calibración (P3, C7b) y Gestión → Planificación (P3, C7c)."""

from __future__ import annotations

from flask import render_template

from .. import bd
from .. import calibracion as cal
from .. import usuarios as us


def registrar(app, con, ejecutar, volver):
    @app.get("/calibracion")
    def calibracion_pantalla():
        sql_alcance, params = us.filtro_expedientes(con, bd.usuario_actual.get())
        filas = cal.por_expediente(con, sql_alcance, params)
        return render_template("calibracion.html", filas=filas, por_tipo=cal.agregado(filas, "tipo"),
                               por_categoria=cal.agregado(filas, "categoria"))
