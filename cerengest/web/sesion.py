"""Sesión de la web local: solo entra quien arranca CerenGEST en su sesión de Windows.

- Al arrancar se genera un código de entrada de un solo uso. El navegador se abre en `/entrar?c=<código>`, que
  lo consume y abre la sesión (cookie `HttpOnly`, `SameSite=Strict`). Sin sesión, todo da 403.
- Volver a entrar con el servidor ya en marcha: el arranque escribe `instancia-<entidad>.json` en la carpeta de
  configuración del usuario, con el puerto y una clave de reentrada. Un segundo arranque pide a la instancia viva un
  código nuevo (`POST /entrar/nuevo` con la cabecera `X-CerenGEST-Reentrada`) en lugar de levantar otra.
- La sesión caduca tras `minutos_inactividad` sin peticiones (sección «web» de `equipo.json`; 0 = nunca).

Contra qué no protege: un programa que se ejecute con la misma cuenta de Windows puede leer el archivo de
instancia y el almacén de claves.
"""

from __future__ import annotations

import hmac
import json
import os
import secrets
import time
import urllib.request
from pathlib import Path

from flask import Flask, jsonify, make_response, redirect, render_template, request, session, url_for

MINUTOS_POR_DEFECTO = 120
CABECERA_REENTRADA = "X-CerenGEST-Reentrada"
# Rutas que no necesitan sesión: los archivos estáticos, la entrada y la API de la extensión (con su propia clave).
LIBRES = ("/static/", "/api/aeat/")
_ENTRADA = ("/entrar", "/entrar/nuevo")


def minutos_inactividad() -> int:
    from .. import equipo

    valor = equipo.leer_seccion("web").get("minutos_inactividad", MINUTOS_POR_DEFECTO)
    try:
        return max(0, int(valor))
    except (TypeError, ValueError):
        return MINUTOS_POR_DEFECTO


def _fuera(motivo: str):
    return make_response(render_template("fuera.html", motivo=motivo), 403)


def instalar(app: Flask, exigir: bool) -> None:
    """Añade la entrada, la reentrada y la comprobación de sesión a la aplicación."""
    app.config.update(
        SESSION_COOKIE_NAME=f"cerengest_{secrets.token_hex(4)}",  # las cookies no distinguen puertos
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Strict",
        SESSION_COOKIE_SECURE=False,  # http local
        CLAVE_REENTRADA=secrets.token_urlsafe(32),
        EXIGIR_SESION=exigir,
    )
    pendientes: set[str] = set()

    def nuevo_codigo() -> str:
        codigo = secrets.token_urlsafe(32)
        pendientes.add(codigo)
        return codigo

    app.config["CODIGO_ENTRADA"] = nuevo_codigo()
    app.config["NUEVO_CODIGO"] = nuevo_codigo

    @app.get("/entrar")
    def entrar():
        recibido = request.args.get("c", "")
        acertado = next((c for c in list(pendientes) if hmac.compare_digest(c, recibido)), None)
        if acertado is None:
            return _fuera("Este enlace de entrada ya se ha usado o no es válido.")
        pendientes.discard(acertado)
        session.clear()
        session["dentro"] = True
        session["ultima"] = time.time()
        return redirect(url_for("inicio"))

    @app.post("/entrar/nuevo")
    def entrar_nuevo():
        clave = request.headers.get(CABECERA_REENTRADA, "")
        if not hmac.compare_digest(clave, app.config["CLAVE_REENTRADA"]):
            return _fuera("Clave de reentrada incorrecta.")
        return jsonify(codigo=nuevo_codigo())

    def comprobar():
        """Devuelve una respuesta 403 si hace falta sesión y no la hay; None si puede seguir."""
        if not exigir or request.path.startswith(LIBRES) or request.path in _ENTRADA:
            return None
        if not session.get("dentro"):
            return _fuera("Abre CerenGEST desde su acceso directo.")
        minutos = minutos_inactividad()
        ahora = time.time()
        if minutos and ahora - session.get("ultima", 0) > minutos * 60:
            session.clear()
            return _fuera("Sesión cerrada por inactividad. Vuelve a abrir CerenGEST desde su acceso directo.")
        session["ultima"] = ahora
        return None

    app.config["COMPROBAR_SESION"] = comprobar


# --- Archivo de instancia (para volver a entrar) ------------------------------------

def archivo_instancia(id_entidad: str) -> Path:
    from .. import equipo

    return equipo.archivo().parent / f"instancia-{id_entidad}.json"


def escribir_instancia(id_entidad: str, puerto: int, clave_reentrada: str) -> Path:
    ruta = archivo_instancia(id_entidad)
    ruta.parent.mkdir(parents=True, exist_ok=True)
    ruta.write_text(json.dumps({"puerto": puerto, "pid": os.getpid(), "clave_reentrada": clave_reentrada}),
                    encoding="utf-8")
    return ruta


def borrar_instancia(id_entidad: str) -> None:
    ruta = archivo_instancia(id_entidad)
    try:
        if json.loads(ruta.read_text(encoding="utf-8")).get("pid") == os.getpid():
            ruta.unlink()
    except (OSError, ValueError):
        pass


def pedir_codigo_a_instancia_viva(id_entidad: str, espera: float = 3.0) -> tuple[int, str] | None:
    """Si ya hay una instancia viva de la entidad, le pide un código de entrada: (puerto, código).

    Si el archivo está huérfano (la instancia no responde o no acepta la clave), lo borra y devuelve None.
    """
    ruta = archivo_instancia(id_entidad)
    if not ruta.exists():
        return None
    try:
        datos = json.loads(ruta.read_text(encoding="utf-8"))
        puerto = int(datos["puerto"])
        peticion = urllib.request.Request(
            f"http://127.0.0.1:{puerto}/entrar/nuevo", method="POST", data=b"",
            headers={CABECERA_REENTRADA: datos["clave_reentrada"]})
        with urllib.request.urlopen(peticion, timeout=espera) as respuesta:
            return puerto, json.loads(respuesta.read())["codigo"]
    except Exception:
        ruta.unlink(missing_ok=True)
        return None
