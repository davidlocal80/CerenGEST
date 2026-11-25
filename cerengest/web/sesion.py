"""Sesión de la web local: solo entra quien arranca CerenGEST en su sesión de Windows.

- Al arrancar se genera un código de entrada de un solo uso. El navegador se abre en `/entrar?c=<código>`, que
  lo consume y abre la sesión (cookie `HttpOnly`, `SameSite=Strict`). Sin sesión, todo da 403.
- Volver a entrar con el servidor ya en marcha: el arranque escribe `instancia-<entidad>.json` en la carpeta de
  configuración del usuario, con el puerto y una clave de reentrada. Un segundo arranque pide a la instancia viva un
  código nuevo (`POST /entrar/nuevo` con la cabecera `X-CerenGEST-Reentrada`) en lugar de levantar otra.
- La sesión caduca tras `minutos_inactividad` sin peticiones (sección «web» de `equipo.json`; 0 = nunca).
- Usuario (P2, cambiado en P24): con la sesión abierta, si este equipo recuerda a un usuario con contraseña
  («Recordarme en este equipo»), se entra como él; si no, pantalla de entrada con usuario y contraseña escritos (sin
  lista de nombres). Quien aún no tiene contraseña la pone ahí, y solo desde su propio equipo
  (`usuarios.puede_poner_la_primera`); con la clave de recuperación se pone otra a cualquier usuario. Solo la demo
  (y las pruebas, con `ENTRADA_DIRECTA`) entra sola con su único usuario sin contraseña. Al caducar por inactividad
  o al «Salir» se vuelve a esa pantalla. Cinco fallos seguidos → espera de 30 s.

- P5: lo que vale para todo el proceso (clave de las cookies, códigos de entrada, clave de reentrada y testigo de
  los formularios) va en una `Puerta`, que comparten la pantalla de entidades y la aplicación de la entidad abierta:
  cambiar de entidad no obliga a volver a entrar. El usuario sí se elige al abrir cada entidad.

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

from flask import Flask, flash, jsonify, make_response, redirect, render_template, request, session, url_for

from .. import bd
from .. import usuarios as us

MINUTOS_POR_DEFECTO = 120
CABECERA_REENTRADA = "X-CerenGEST-Reentrada"
# Rutas que no necesitan sesión: los archivos estáticos, la entrada y la API de la extensión (con su propia clave).
LIBRES = ("/static/", "/api/aeat/", "/api/claude/")
_ENTRADA = ("/entrar", "/entrar/nuevo")
# Rutas a las que se llega con sesión pero aún sin usuario.
SIN_USUARIO = ("/quien",)
FALLOS_MAXIMOS = 5
SEGUNDOS_DE_ESPERA = 30


class Puerta:
    """Lo que vale para todo el proceso, sea cual sea la entidad abierta."""

    def __init__(self) -> None:
        self.secret_key = secrets.token_bytes(32)
        self.cookie = f"cerengest_{secrets.token_hex(4)}"  # las cookies no distinguen puertos
        self.clave_reentrada = secrets.token_urlsafe(32)
        self.token = secrets.token_urlsafe(32)              # testigo de los formularios (_token)
        self.pendientes: set[str] = set()

    def nuevo_codigo(self) -> str:
        codigo = secrets.token_urlsafe(32)
        self.pendientes.add(codigo)
        return codigo

    def configurar(self, app: Flask, exigir: bool) -> None:
        app.secret_key = self.secret_key
        app.config.update(
            SESSION_COOKIE_NAME=self.cookie,
            SESSION_COOKIE_HTTPONLY=True,
            SESSION_COOKIE_SAMESITE="Strict",
            SESSION_COOKIE_SECURE=False,  # http local
            CLAVE_REENTRADA=self.clave_reentrada,
            EXIGIR_SESION=exigir,
            NUEVO_CODIGO=self.nuevo_codigo,
        )
        app.config["CODIGO_ENTRADA"] = self.nuevo_codigo()


def instalar_entrada(app: Flask, puerta: Puerta, destino: str) -> None:
    """`/entrar` (código de un solo uso) y `/entrar/nuevo` (reentrada), con la puerta del proceso."""

    @app.get("/entrar")
    def entrar():
        recibido = request.args.get("c", "")
        acertado = next((c for c in list(puerta.pendientes) if hmac.compare_digest(c, recibido)), None)
        if acertado is None:
            return _fuera("Este enlace de entrada ya se ha usado o no es válido.")
        puerta.pendientes.discard(acertado)
        session.clear()
        session["dentro"] = True
        session["ultima"] = time.time()
        return redirect(url_for(destino))

    @app.post("/entrar/nuevo")
    def entrar_nuevo():
        clave = request.headers.get(CABECERA_REENTRADA, "")
        if not hmac.compare_digest(clave, puerta.clave_reentrada):
            return _fuera("Clave de reentrada incorrecta.")
        return jsonify(codigo=puerta.nuevo_codigo())


def minutos_inactividad() -> int:
    from .. import equipo

    valor = equipo.leer_seccion("web").get("minutos_inactividad", MINUTOS_POR_DEFECTO)
    try:
        return max(0, int(valor))
    except (TypeError, ValueError):
        return MINUTOS_POR_DEFECTO


def _fuera(motivo: str):
    return make_response(render_template("fuera.html", motivo=motivo), 403)


def usuario_automatico(con, directa: bool = False) -> str | None:
    """Usuario con el que se entra sin escribir nada: el recordado en este equipo (si tiene contraseña).

    P24: con `directa` (solo la demo y las pruebas) también el único usuario activo sin contraseña."""
    recordado = us.sesion_recordada(con)
    if recordado:
        return recordado
    if directa:
        activos = us.lista(con, activos=True)
        if len(activos) == 1 and not activos[0]["contrasena"]:
            return activos[0]["id"]
    return None


def instalar(app: Flask, exigir: bool, con, puerta: Puerta | None = None) -> Puerta:
    """Añade la entrada, la reentrada, «¿Quién eres?» y la comprobación de sesión a la aplicación de la entidad.
    Sin `puerta`, una propia (una sola entidad en el proceso, como en las pruebas)."""
    from .. import entidad
    from ..demo import ID_DEMO

    puerta = puerta or Puerta()
    puerta.configurar(app, exigir)
    instalar_entrada(app, puerta, "inicio")
    id_entidad = entidad.info(con).id
    app.config["ID_ENTIDAD"] = id_entidad
    fallos = {"seguidos": 0, "hasta": 0.0}

    def pantalla_quien(estado: int = 200, modo: str = "entrar", usuario: str = ""):
        """P24: usuario y contraseña escritos, sin ninguna lista de nombres. `modo`: «entrar», «primera» (quien
        aún no tiene contraseña la pone) u «olvido» (poner otra con la clave de recuperación)."""
        return make_response(render_template(
            "quien.html", modo=modo, usuario=usuario, minimo=us.LARGO_MINIMO_CONTRASENA,
            con_lanzador=app.config.get("CON_LANZADOR"),
            espera=max(0, int(fallos["hasta"] - time.time()))), estado)

    def fallo(mensaje: str = "Usuario o contraseña incorrectos.", modo: str = "entrar", usuario: str = ""):
        fallos["seguidos"] += 1
        if fallos["seguidos"] >= FALLOS_MAXIMOS:
            fallos.update(seguidos=0, hasta=time.time() + SEGUNDOS_DE_ESPERA)
        flash(mensaje, "error")
        return pantalla_quien(403, modo, usuario)

    def dentro(usuario: str):
        fallos.update(seguidos=0, hasta=0.0)
        session["usuario"] = usuario
        session.pop("elegir", None)
        session["ultima"] = time.time()
        if request.form.get("recordar"):
            us.recordar_sesion(con, usuario)
        return redirect(url_for("inicio"))

    def nueva_valida(usuario: str, modo: str):
        """La contraseña nueva escrita dos veces; None si vale, o la respuesta con el error."""
        nueva = request.form.get("nueva", "")
        if nueva != request.form.get("repetida", ""):
            flash("Las dos contraseñas no coinciden.", "error")
            return pantalla_quien(400, modo, usuario)
        if len(nueva) < us.LARGO_MINIMO_CONTRASENA:
            flash(f"La contraseña debe tener al menos {us.LARGO_MINIMO_CONTRASENA} caracteres.", "error")
            return pantalla_quien(400, modo, usuario)
        return None

    @app.route("/quien", methods=["GET", "POST"])
    def quien():
        if request.method == "GET":
            return pantalla_quien(modo="olvido" if request.args.get("olvido") else "entrar")
        if time.time() < fallos["hasta"]:
            flash(f"Demasiados intentos fallidos. Espera {SEGUNDOS_DE_ESPERA} segundos.", "error")
            return pantalla_quien(429)
        usuario = request.form.get("usuario", "").strip().lower()
        modo = request.form.get("modo", "entrar")
        if modo == "olvido":
            # Con la clave de recuperación se pone contraseña nueva a cualquier usuario (la del administrador
            # olvidada, o la de otro). No entra como él: solo la deja puesta.
            fila = us.obtener(con, usuario)
            if fila is None or not fila["activo"] or not entidad.es_su_recuperacion(
                    con, request.form.get("recuperacion", "")):
                return fallo("Usuario o clave de recuperación incorrectos.", "olvido", usuario)
            error = nueva_valida(usuario, "olvido")
            if error:
                return error
            fallos.update(seguidos=0, hasta=0.0)
            us.fijar_contrasena(con, usuario, request.form["nueva"])
            flash("Contraseña nueva puesta. Ya se puede entrar con ella.", "ok")
            return redirect(url_for("quien"))
        if modo == "primera":
            if not us.puede_poner_la_primera(con, usuario):
                return fallo()
            error = nueva_valida(usuario, "primera")
            if error:
                return error
            us.fijar_contrasena(con, usuario, request.form["nueva"])
            return dentro(usuario)
        if us.comprobar_contrasena(con, usuario, request.form.get("contrasena", "")):
            return dentro(usuario)
        fila = us.obtener(con, usuario)
        if fila is not None and fila["activo"] and not fila["contrasena"]:
            # De antes de P24: quien no tiene contraseña tiene que ponérsela, y solo desde su propio equipo.
            if us.puede_poner_la_primera(con, usuario):
                flash("Todavía no tienes contraseña: elige una para entrar.", "importante")
                return pantalla_quien(200, "primera", usuario)
            return fallo("Ese usuario todavía no tiene contraseña: tiene que ponerla desde su propio equipo, o un "
                         "administrador le pone una con la clave de recuperación.")
        return fallo()

    @app.post("/salir")
    def salir():
        session.pop("usuario", None)
        session["elegir"] = True        # no volver a entrar solo con el usuario automático
        return redirect(url_for("quien"))

    def comprobar():
        """Devuelve una respuesta (403 o ir a «¿Quién eres?») si no puede seguir; None si puede.

        Deja fijado el usuario de la petición (`bd.usuario_actual`; en las que cambian algo, también el del
        historial de cambios)."""
        bd.usuario_actual.set(None)
        if request.path.startswith(LIBRES) or request.path in _ENTRADA:
            return None
        if exigir:
            if not session.get("dentro"):
                return _fuera("Abre CerenGEST desde su acceso directo.")
            minutos = minutos_inactividad()
            ahora = time.time()
            if minutos and ahora - session.get("ultima", 0) > minutos * 60 and session.get("usuario"):
                session.pop("usuario", None)
                session["elegir"] = True
                session["ultima"] = ahora
                flash("Sesión cerrada por inactividad. Vuelve a entrar.", "importante")
                return redirect(url_for("quien"))
            session["ultima"] = ahora
        if session.get("entidad") != id_entidad:
            # Otra entidad (P5, «Cambiar de entidad»): su usuario se elige de nuevo.
            session.pop("usuario", None)
            session.pop("elegir", None)
            session["entidad"] = id_entidad
        usuario = session.get("usuario")
        if usuario:
            fila = us.obtener(con, usuario)
            if fila is None or not fila["activo"]:
                session.pop("usuario", None)
                usuario = None
        if not usuario and not session.get("elegir"):
            usuario = usuario_automatico(con, directa=id_entidad == ID_DEMO or app.config.get("ENTRADA_DIRECTA"))
            if usuario:
                session["usuario"] = usuario
        if not usuario:
            return None if request.path in SIN_USUARIO else redirect(url_for("quien"))
        bd.usuario_actual.set(usuario)
        if request.method not in ("GET", "HEAD"):
            bd.fijar_usuario(con, usuario)
        return None

    app.config["COMPROBAR_SESION"] = comprobar
    return puerta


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
