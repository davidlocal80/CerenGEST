"""P22: la entrada para Claude. Rutas del módulo `claude` (endpoints «claude_…») y la entrada del puente.

- `/api/claude/<herramienta>`: lo que llama el puente (`claude_puente`), con la clave de este equipo en una
  cabecera. Solo `POST` (anota cada lectura y deja propuestas), sin sesión ni `_token`, como la extensión; nunca
  desde un navegador (una petición con «Origin» se rechaza). Apagada, no responde nada.
- `/este-equipo/claude`: encender, apagar y cambiar la clave (solo socios).
"""

from __future__ import annotations

from flask import jsonify, redirect, request, url_for

from .. import aeat_extension as aeat
from .. import bd
from .. import claude_entrada as ce
from ..terceros import DatoInvalido


def registrar(app, con, ejecutar, volver, carpeta_documentos=None, carpeta_recibidos=None):
    conexiones = aeat.Conexiones()      # en memoria: «Este equipo» enseña si Claude ha llegado a conectar

    @app.context_processor
    def claude_ctx():
        return {"CLAUDE_ENTRADA": lambda: {**ce.estado(con), "conexion": conexiones.estado(),
                                           "cuando": conexiones.cuando()},
                "CLAUDE_AVISO": ce.AVISO}

    # --- Encender y apagar (en «Este equipo») ---
    @app.post("/este-equipo/claude")
    def claude_entrada_cambiar():                 # en `permisos.SOLO_SOCIOS`
        accion = request.form.get("accion", "")
        usuario = bd.usuario_actual.get()
        if accion == "encender":
            ejecutar(ce.encender, con, usuario,
                     ok="Entrada para Claude encendida en este equipo. Sigue los pasos de la ayuda para conectarlo.")
        elif accion == "apagar":
            ejecutar(ce.apagar, con, ok="Entrada para Claude apagada: ya no responde a nada.")
        elif accion == "clave":
            ejecutar(ce.cambiar_clave, con, usuario,
                     ok="Clave cambiada. Claude la toma sola la próxima vez que llame: no hay que copiarla.")
        return redirect(url_for("este_equipo"))

    # --- La entrada del puente ---
    @app.post("/api/claude/<herramienta>")
    def api_claude_llamar(herramienta):
        # Un navegador siempre manda «Origin» en un POST: aquí solo llama el puente, que no lo manda.
        if request.headers.get("Origin") is not None or not ce.estado(con)["encendida"]:
            return "", 404                        # apagada, como si no existiera
        acertada = ce.clave_valida(con, request.headers.get(ce.CABECERA))
        conexiones.anotar(acertada)
        if not acertada:
            return "", 401
        argumentos = request.get_json(silent=True) if request.is_json else None
        # Lo que deje la llamada (la propuesta, la lectura anotada) consta en el historial a nombre de quien
        # encendió la entrada.
        bd.fijar_usuario(con, ce.estado(con)["usuario"])
        try:
            return jsonify(ce.llamar(con, herramienta, argumentos, carpeta_recibidos=carpeta_recibidos))
        except ce.EntradaApagada:
            return "", 404
        except ce.HerramientaDesconocida:
            return jsonify({"error": "Esa herramienta no existe en CerenGEST."}), 400
        except DatoInvalido as exc:
            return jsonify({"error": str(exc)}), 422
