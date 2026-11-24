"""Ayuda (P16): una página por área del menú. Solo textos; la ve cualquier usuario con sesión (rutas «ayuda_…»)."""

from __future__ import annotations

from flask import abort, render_template

from .. import ayuda


def registrar(app, areas: list, existe=None) -> None:
    """`areas`: el menú completo (`AREAS` de la web), para describir sus opciones en su orden. `existe(ruta)`: si
    esa pantalla existe en esta entidad (P15: las de una persona física no salen en la ayuda de la comunidad)."""
    opciones_de = dict(areas)

    def _con_pantallas(opciones) -> bool:
        return any(o[1] and not o[1].startswith("ayuda_") for o in opciones)

    def pagina(area: str):
        def ver():
            opciones = [o for o in opciones_de[area] if existe is None or existe(o[1])]
            if not _con_pantallas(opciones):     # un área entera que no existe en esta entidad (P15)
                abort(404)
            return render_template("ayuda.html", ayuda=ayuda.de_area(area, opciones),
                                   otras=[(a, ayuda.ruta_de(a)) for a in ayuda.AREAS
                                          if _con_pantallas([o for o in opciones_de[a]
                                                             if existe is None or existe(o[1])])])
        return ver

    for area in ayuda.AREAS:
        app.add_url_rule(f"/ayuda/{ayuda.slug_de(area)}", ayuda.ruta_de(area), pagina(area))
