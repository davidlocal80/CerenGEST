"""Paneles e informes (P12): el panel del estudio. Módulo `paneles`.

El módulo `paneles` da acceso a la pantalla; cada bloque exige además el módulo del que salen sus datos (lo decide
`panel.datos` con los niveles del usuario). Solo lee.
"""

from __future__ import annotations

from flask import render_template

from .. import bd, panel
from .. import usuarios as us


def registrar(app, con, ejecutar, volver):

    def _panel(*, cifras: bool = True) -> dict:
        usuario = bd.usuario_actual.get()
        filtro, params = us.filtro_expedientes(con, usuario)
        return panel.datos(con, us.permisos(con, usuario), filtro=filtro, params=params, cifras=cifras)

    @app.get("/panel")
    def panel_estudio():
        return render_template("panel.html", p=_panel())
