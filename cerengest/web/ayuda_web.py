"""Ayuda (P16): una página por área del menú. Solo textos; la ve cualquier usuario con sesión (rutas «ayuda_…»)."""

from __future__ import annotations

from flask import render_template

from .. import ayuda


def registrar(app, areas: list) -> None:
    """`areas`: el menú completo (`AREAS` de la web), para describir sus opciones en su orden."""
    opciones_de = dict(areas)

    def pagina(area: str):
        def ver():
            return render_template("ayuda.html", ayuda=ayuda.de_area(area, opciones_de[area]),
                                   otras=[(a, ayuda.ruta_de(a)) for a in ayuda.AREAS])
        return ver

    for area in ayuda.AREAS:
        app.add_url_rule(f"/ayuda/{ayuda.slug_de(area)}", ayuda.ruta_de(area), pagina(area))
