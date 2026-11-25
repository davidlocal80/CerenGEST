"""Lanzador (P5, tarea 7): elegir, crear e importar entidades desde la aplicación.

Es un envoltorio WSGI: atiende `/entidades…` (y todo, mientras no hay entidad abierta) con su propia aplicación
Flask, y el resto lo pasa a la aplicación de la entidad abierta (`crear_app`, sin cambios en cómo reciben `con` los
módulos `*_web.py`). **Una entidad cada vez por proceso**: «Cambiar de entidad» cierra la conexión, descarta esa
aplicación y vuelve aquí. La sesión del navegador (P1) vale para todo el proceso (`sesion.Puerta`); el usuario (P2)
se elige al abrir cada entidad.
"""

from __future__ import annotations

import hmac
import secrets
import time
from datetime import datetime
from pathlib import Path

from flask import Flask, abort, flash, redirect, render_template, request, session, url_for

from .. import claves, copias, entidad, equipo, persona, sync_limitado
from ..terceros import DatoInvalido
from . import seguridad, sesion


class Lanzador:
    def __init__(self, rutas: dict, *, exigir_sesion: bool = True, avisar=print) -> None:
        self.rutas = rutas
        self.exigir = exigir_sesion
        self.avisar = avisar
        self.puerta = sesion.Puerta()
        self.actual: dict | None = None     # {"id", "con", "app", "sincronizador"}
        self.al_apagar = None               # lo pone el arranque: para el servidor («Cerrar CerenGEST», P16)
        self.app = self._crear_app()

    # --- WSGI ----------------------------------------------------------------------------------------------------
    def __call__(self, environ, start_response):
        ruta = environ.get("PATH_INFO", "")
        if self.actual is None or ruta == "/entidades" or ruta.startswith("/entidades/"):
            return self.app(environ, start_response)
        return self.actual["app"](environ, start_response)

    # --- Abrir y cerrar ------------------------------------------------------------------------------------------
    @property
    def carpeta_datos(self) -> Path:
        return Path(self.rutas["datos"])

    def abrir(self, id_entidad: str, con=None, recuperacion: str | None = None) -> None:
        """Abre la entidad (o usa la conexión ya abierta de una recién creada o importada) y monta su aplicación."""
        from ..demo import ID_DEMO, completar_demo_fase2, completar_demo_p23, completar_demo_p26, crear_demo
        from ..plantillas_ejemplo import crear_si_faltan
        from . import crear_app

        self.cerrar()
        if con is None:
            aviso = copias.ejecutar_pendiente(id_entidad, self.carpeta_datos)
            if aviso:
                self.avisar(aviso)
            ruta = entidad.ruta_entidad(self.carpeta_datos, id_entidad)
            if ruta.exists():
                con = entidad.abrir_entidad(ruta)
            elif id_entidad == ID_DEMO:
                con, recuperacion = crear_demo(self.carpeta_datos)
                completar_demo_p23(con)       # P23: facturas expedidas, una rectificativa y una anulada
                completar_demo_p26(con)       # P26: una empleada y precios del convenio para la nómina
            else:
                raise entidad.ErrorEntidad(f"No existe la entidad «{id_entidad}» en {self.carpeta_datos}.")
        try:
            if id_entidad == ID_DEMO and not con.execute("SELECT 1 FROM tipos_encargo").fetchone():
                completar_demo_fase2(con)  # demo creada antes de la fase 2
            clave = claves.leer_de_almacen(id_entidad)
            limitada = entidad.es_limitada(con)
            # Un equipo con acceso limitado no tiene la maestra: su copia diaria va con su clave local (P6 · B3).
            clave_copias = clave or (claves.leer_local(id_entidad) if limitada else None)
            if clave_copias and self.rutas.get("copias"):
                copia = copias.copia_si_toca(con, self.rutas["copias"], clave_copias)
                if copia:
                    self.avisar(f"Copia de seguridad del día: {copia.ruta}")
                aviso = copias.duplicar_ultima(self.rutas["copias"], self.rutas.get("copias2"), id_entidad)
                if aviso:
                    self.avisar(f"Aviso: {aviso}")
            if self.rutas.get("plantillas"):
                crear_si_faltan(self.rutas["plantillas"])
            from .. import salud
            from .. import sincronizacion as sync
            from ..sync_hilo import Sincronizador

            # Sincronización en segundo plano (P6): con la maestra o, en un equipo limitado, con su paquete de acceso;
            # arranca si la entidad ya está vinculada.
            sincronizador = (Sincronizador(entidad.ruta_de(con), id_entidad, clave, avisar=self.avisar)
                             if clave or limitada else None)

            # Agenda en Google Calendar (P17): manda lo cambiado de los usuarios conectados desde este equipo.
            from ..agenda_google import Enviador

            ruta_base = entidad.ruta_de(con)
            enviador_google = Enviador(lambda: entidad._conectar(ruta_base, claves.leer_local(id_entidad)), id_entidad,
                                       avisar=self.avisar)

            problemas = salud.comprobar_si_toca(con, self.rutas.get("expedientes"), self.rutas.get("recibidos"))
            if problemas:
                self.avisar(f"Comprobación semanal: {len(problemas)} aviso(s); se ven en Inicio.")
            self._informes_del_dia(con)
            app = crear_app(con, recuperacion, clave=clave, carpeta_copias=self.rutas.get("copias"),
                            carpeta_copias2=self.rutas.get("copias2"),
                            carpeta_exportaciones=self.rutas.get("exportaciones"),
                            carpeta_plantillas=self.rutas.get("plantillas"),
                            carpeta_documentos=self.rutas.get("expedientes"),
                            carpeta_recibidos=self.rutas.get("recibidos"),
                            carpeta_personal=self.rutas.get("personal"),
                            exigir_sesion=self.exigir or id_entidad != ID_DEMO, puerta=self.puerta, con_lanzador=True,
                            sincronizador=sincronizador, carpeta_sincronizacion=self.rutas.get("sincronizacion"),
                            enviador_google=enviador_google)
        except Exception:
            con.close()
            raise
        self.actual = {"id": id_entidad, "con": con, "app": app, "sincronizador": sincronizador,
                       "enviador_google": enviador_google}
        enviador_google.arrancar()
        if sincronizador is not None and sync.configuracion(con) is not None:
            sincronizador.arrancar()
        equipo.anotar_uso(id_entidad, datetime.now().isoformat(timespec="minutes"))

    def _informes_del_dia(self, con) -> None:
        """P12: si un socio lo activó en «Este equipo», rehace los informes en archivo una vez al día. Un fallo aquí
        no impide abrir la entidad: se anota y se avisa."""
        from .. import informes_archivo, registro

        try:
            hechos = informes_archivo.hacer_si_toca(con, self.rutas.get("exportaciones"))
        except Exception as exc:        # noqa: BLE001  (carpeta sin permiso, disco lleno, un dato inesperado…)
            registro.anotar_error("ARRANQUE", "informes en archivo", exc)
            self.avisar("No se han podido rehacer los informes en archivo de hoy (queda anotado en el registro).")
            return
        if hechos:
            self.avisar(f"Informes en archivo del día: {hechos}")

    def cerrar(self) -> None:
        if self.actual is not None:
            try:
                sincronizador = self.actual.get("sincronizador")
                if sincronizador is not None and sincronizador.activo:
                    sincronizador.parar()        # con una última vuelta, antes de cerrar la base
                if self.actual.get("enviador_google") is not None:
                    self.actual["enviador_google"].parar()
                self.actual["con"].close()
            finally:
                self.actual = None

    def codigo_entrada(self) -> str:
        return self.puerta.nuevo_codigo()

    # --- Pantalla de entidades ------------------------------------------------------------------------------------
    def _crear_app(self) -> Flask:
        from ..demo import ID_DEMO

        app = Flask(__name__)
        self.puerta.configurar(app, self.exigir)
        sesion.instalar_entrada(app, self.puerta, "entidades")
        seguridad.instalar_cabeceras(app)
        seguridad.instalar_limite_de_subida(app)
        lanzador = self

        @app.before_request
        def proteger():
            host = (request.host or "").split(":")[0]
            if host not in seguridad.NOMBRES_LOCALES:
                abort(403)
            if request.path.startswith("/static/") or request.path in ("/entrar", "/entrar/nuevo"):
                return None
            if request.path == "/entidades/apagar" and request.method == "POST" and hmac.compare_digest(
                    request.headers.get(sesion.CABECERA_REENTRADA, ""), self.puerta.clave_reentrada):
                return None     # lo pide otro arranque de este usuario de Windows (el instalador, al actualizar)
            if self.exigir and not session.get("dentro"):
                return sesion._fuera("Abre CerenGEST desde su acceso directo.")
            if request.method == "POST":
                if not seguridad.origen_valido() or request.form.get("_token") != self.puerta.token:
                    abort(403)
            return None

        def ejecutar(funcion, *args, **kwargs):
            try:
                return funcion(*args, **kwargs), True
            except (DatoInvalido, ValueError) as exc:
                flash(str(exc), "error")
                return None, False

        @app.get("/")
        def raiz():
            return redirect(url_for("entidades"))

        @app.get("/entidades")
        def entidades():
            """P24: un recorrido lineal. Sin ninguna entidad que este equipo pueda abrir, solo «Crear» y «Unirme»
            (y la demo, aparte). Nunca se enseñan las bases que este equipo no puede abrir ni nombres de usuarios."""
            from .. import modulos
            from .. import usuarios as us

            bases = [b for b in entidad.bases_en(self.carpeta_datos) if b.id != ID_DEMO]
            con_clave = [b for b in bases if b.nombre]
            usos = equipo.usos_entidades()
            con_clave.sort(key=lambda b: usos.get(b.id) or "", reverse=True)
            paso = request.args.get("paso", "")
            return render_template(
                "entidades.html", token=self.puerta.token, abierta=self.actual["id"] if self.actual else None,
                paso=paso if paso in ("crear", "unirse", "otras") else "", previo=session.pop("previo", {}),
                con_clave=con_clave, sin_clave=sum(1 for b in bases if not b.nombre),
                sin_marcar=any(b.de_prueba is None for b in con_clave), usos=usos,
                tipos=entidad.TIPOS_ENTIDAD, nombre_tipo=persona.nombre_tipo, clases=modulos.CLASES,
                minimo=us.LARGO_MINIMO_CONTRASENA, id_demo=ID_DEMO,
                carpeta_sync=self.rutas.get("sincronizacion") or "", pedidos=sync_limitado.pedidos(),
                pedido_nuevo=session.pop("pedido_nuevo", None))

        def con_lo_escrito(paso: str, *quitar: str):
            """Tras un error, se vuelve al paso con lo escrito (nunca las contraseñas ni las claves)."""
            session["previo"] = {k: v for k, v in request.form.items()
                                 if k not in ("_token", "contrasena", "repetida", "recuperacion", "invitacion", *quitar)}
            return redirect(url_for("entidades", paso=paso))

        def entrar_como(id_entidad: str, usuario: str) -> None:
            """Quien acaba de escribir su contraseña (al crear la entidad) entra sin volver a escribirla."""
            session["usuario"] = usuario
            session["entidad"] = id_entidad
            session.pop("elegir", None)

        @app.post("/entidades/abrir")
        def entidades_abrir():
            _, ok = ejecutar(lanzador.abrir, request.form.get("entidad", ""))
            return redirect("/" if ok else url_for("entidades"))

        @app.post("/entidades/cerrar")
        def entidades_cerrar():
            lanzador.cerrar()
            # P24: salir de una entidad es salir de su usuario; al volver a abrirla se entra otra vez
            session.pop("usuario", None)
            session.pop("entidad", None)
            return redirect(url_for("entidades"))

        @app.post("/entidades/apagar")
        def entidades_apagar():
            """«Cerrar CerenGEST»: cierra la entidad (con su última sincronización) y para el programa. Instalado
            no hay consola en la que pulsar Ctrl+C: esta es la forma de cerrarlo."""
            lanzador.cerrar()
            if lanzador.al_apagar is None:      # arrancado de otra forma (pruebas): no hay servidor que parar
                return redirect(url_for("entidades"))
            lanzador.al_apagar()
            return render_template("cerrado.html")

        @app.post("/entidades/crear")
        def entidades_crear():
            """P24: la entidad nace con su administrador (un socio con contraseña), sus módulos y la marca de prueba.
            Después se enseña la clave de recuperación y no se sigue hasta confirmar que está guardada."""
            f = request.form
            lanzador.cerrar()
            usuario = f.get("usuario", "").strip().lower()
            creada, ok = ejecutar(entidad.crear_con_administrador, self.carpeta_datos, f.get("id", "").strip(),
                                  f.get("nombre", ""), f.get("tipo", ""), usuario=usuario,
                                  nombre_usuario=f.get("nombre_usuario", ""), contrasena=f.get("contrasena", ""),
                                  repetida=f.get("repetida", ""), clase=f.get("clase") or None,
                                  prueba=bool(f.get("prueba")))
            if not ok:
                return con_lo_escrito("crear")
            con, recuperacion = creada
            id_entidad = entidad.info(con).id
            lanzador.abrir(id_entidad, con=con, recuperacion=recuperacion)
            entrar_como(id_entidad, usuario)
            return redirect("/clave-de-recuperacion")

        @app.post("/entidades/importar")
        def entidades_importar():
            archivo = request.files.get("archivo")
            if not archivo or not archivo.filename:
                flash("Elige el archivo de la exportación (.cgexp).", "error")
                return redirect(url_for("entidades"))
            lanzador.cerrar()
            self.carpeta_datos.mkdir(parents=True, exist_ok=True)
            temporal = self.carpeta_datos / f".importando-{secrets.token_hex(4)}.cgexp"
            archivo.save(temporal)
            try:
                importada, ok = ejecutar(copias.importar_exportacion, temporal, request.form.get("contrasena", ""),
                                         self.carpeta_datos)
            finally:
                temporal.unlink(missing_ok=True)
            if not ok:
                return redirect(url_for("entidades"))
            con, recuperacion = importada
            lanzador.abrir(entidad.info(con).id, con=con, recuperacion=recuperacion)
            return redirect("/")

        @app.post("/entidades/unirse")
        def entidades_unirse():
            f = request.form
            lanzador.cerrar()
            con, ok = ejecutar(entidad.unirse_a_entidad, self.carpeta_datos, f.get("carpeta", "").strip(),
                               f.get("id", "").strip(), f.get("recuperacion", ""), f.get("usuario", "").strip(),
                               f.get("equipo", "").strip())
            if not ok:
                return con_lo_escrito("otras")
            lanzador.abrir(entidad.info(con).id, con=con)
            return redirect("/")

        @app.post("/entidades/quitar")
        def entidades_quitar():
            """P24: último paso de «Quitar de este equipo» o de «Eliminar para todos». Lo prepara la entidad abierta
            (contraseña, sincronizar, copia final, exportación y marca) y deja en la sesión qué entidad, hace poco."""
            from .. import quitar_entidad

            pedido = session.pop("quitar", None)
            if (not pedido or self.actual is None or pedido.get("id") != self.actual["id"]
                    or time.time() - pedido.get("t", 0) > 600):
                flash("Ese paso ha caducado: vuelve a empezar desde la entidad (Configuración → Quitar o eliminar).",
                      "error")
                return redirect(url_for("entidades"))
            id_entidad, con = self.actual["id"], self.actual["con"]
            nombres = quitar_entidad.nombres_en_el_almacen(con)
            lanzador.cerrar()
            quitar_entidad.borrar_del_equipo(self.carpeta_datos, id_entidad, nombres,
                                             carpeta_copias=self.rutas.get("copias"),
                                             borrar_copias=bool(pedido.get("copias")))
            session.pop("usuario", None)
            session.pop("entidad", None)
            flash("Entidad quitada de este equipo.", "ok")
            return redirect(url_for("entidades"))

        # --- P24: unirse con una invitación (socio o colaborador) ---
        @app.post("/entidades/invitacion")
        def entidades_invitacion():
            f = request.form
            pedido, ok = ejecutar(sync_limitado.pedir_acceso, self.carpeta_datos, f.get("carpeta", ""),
                                  f.get("id", ""), f.get("usuario", ""), f.get("equipo", ""),
                                  invitacion=f.get("invitacion", ""))
            if not ok:
                return con_lo_escrito("unirse")
            session["pedido_nuevo"] = pedido["id"]
            flash(f"Petición enviada. Léele al administrador este código: {pedido['codigo']}.", "ok")
            return redirect(url_for("entidades"))

        # --- Equipo con acceso limitado (P6 · B1, B3) ---
        @app.post("/entidades/pedir-acceso")
        def entidades_pedir_acceso():
            f = request.form
            pedido, ok = ejecutar(sync_limitado.pedir_acceso, self.carpeta_datos, f.get("carpeta", ""),
                                  f.get("id", ""), f.get("usuario", ""), f.get("equipo", ""))
            if ok:
                session["pedido_nuevo"] = pedido["id"]
                flash(f"Solicitud enviada. Llama al estudio y léeles este código: {pedido['codigo']}.", "ok")
            return redirect(url_for("entidades"))

        @app.post("/entidades/acceso/<id_entidad>/crear")
        def entidades_acceso_crear(id_entidad):
            lanzador.cerrar()
            if request.form.get("socio"):
                # P24: un socio invitado entra con la clave de la entidad que trae su paquete
                from .. import sync_invitaciones

                con, ok = ejecutar(sync_invitaciones.unirse, self.carpeta_datos, id_entidad)
            else:
                con, ok = ejecutar(sync_limitado.crear_copia, self.carpeta_datos, id_entidad,
                                   request.form.get("codigo", ""))
            if not ok:
                return redirect(url_for("entidades"))
            lanzador.abrir(id_entidad, con=con)
            return redirect("/")

        @app.post("/entidades/acceso/<id_entidad>/anular")
        def entidades_acceso_anular(id_entidad):
            sync_limitado.anular_pedido(id_entidad)
            flash("Solicitud de acceso anulada en este equipo.", "ok")
            return redirect(url_for("entidades"))

        @app.post("/entidades/recuperar")
        def entidades_recuperar():
            id_entidad = request.form.get("entidad", "").strip()
            if id_entidad not in {b.id for b in entidad.bases_en(self.carpeta_datos)}:
                flash("No hay ninguna base con ese código en la carpeta de datos de este equipo.", "error")
                return redirect(url_for("entidades", paso="otras"))
            lanzador.cerrar()
            con, ok = ejecutar(entidad.restaurar_con_recuperacion, entidad.ruta_entidad(self.carpeta_datos, id_entidad),
                               request.form.get("recuperacion", ""))
            if not ok:
                return redirect(url_for("entidades"))
            lanzador.abrir(id_entidad, con=con)
            return redirect("/")

        return app
