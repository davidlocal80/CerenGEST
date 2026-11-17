"""Cabeceras de seguridad de todas las respuestas de la web local.

- Content-Security-Policy: solo recursos propios; ningún JavaScript escrito en las plantillas (todo va en
  `static/`), estilos en línea permitidos; ningún formulario envía a otro sitio; ninguna página ajena puede meter
  CerenGEST en un marco.
- Los archivos de la bandeja de recibidos sí se pueden ver en un marco de la propia aplicación (el visor).
- Nada se guarda en la caché del navegador salvo lo de `static/`.
"""

from __future__ import annotations

from flask import Flask, request

CSP = ("default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; "
       "object-src 'none'; base-uri 'none'; form-action 'self'; frame-src 'self'; frame-ancestors {marcos}")
# Respuestas que la propia aplicación enseña dentro de un <iframe> (visor de la bandeja de recibidos).
EN_MARCO_PROPIO = {"recibido_archivo"}


def instalar_cabeceras(app: Flask) -> None:
    @app.after_request
    def cabeceras(respuesta):
        propio = request.endpoint in EN_MARCO_PROPIO
        # `add` y no `set`: una ruta puede haber puesto ya otra política (p. ej. «sandbox») y se aplican las dos.
        respuesta.headers.add("Content-Security-Policy", CSP.format(marcos="'self'" if propio else "'none'"))
        respuesta.headers["X-Content-Type-Options"] = "nosniff"
        respuesta.headers["X-Frame-Options"] = "SAMEORIGIN" if propio else "DENY"
        respuesta.headers["Referrer-Policy"] = "same-origin"
        if not request.path.startswith("/static/"):
            respuesta.headers["Cache-Control"] = "no-store"
        return respuesta
