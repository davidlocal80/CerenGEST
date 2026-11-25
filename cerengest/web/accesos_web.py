"""Usuarios → Equipos (P6 · B1, B5). Solo socios (endpoints «usuario…»).

Solicitudes de acceso de equipos nuevos (en las carpetas de intercambio), aprobación con el código de
comprobación, equipos dados de alta con «Dar de baja» y la carpeta de intercambio de cada usuario limitado.
"""

from __future__ import annotations

from flask import abort, render_template, request

from .. import bd
from .. import sincronizacion as sync
from .. import sync_accesos as accesos
from .. import sync_paquetes as paquetes
from .. import usuarios as us


def registrar(app, con, ejecutar, volver):
    def quien():
        return bd.usuario_actual.get()

    @app.get("/usuarios/equipos")
    def usuarios_equipos():
        cfg = sync.configuracion(con)
        carpetas = dict(con.execute("SELECT usuario_id, carpeta FROM intercambios"))
        limitados = [u for u in us.lista(con) if u["perfil"] != "socio"]
        equipos = con.execute("SELECT d.*, u.nombre AS persona, u.perfil FROM dispositivos d"
                              " LEFT JOIN usuarios u ON u.id = d.usuario_id ORDER BY d.activo DESC, u.nombre, d.creado"
                              ).fetchall()
        propia = con.execute("SELECT clave_firma FROM dispositivos WHERE id = ?",
                             (cfg.dispositivo,)).fetchone() if cfg else None
        return render_template("equipos.html", cfg=cfg,
                               codigo_propio=paquetes.codigo(propia[0]) if propia and propia[0] else None,
                               solicitudes=paquetes.pendientes(con, cfg) if cfg else [],
                               equipos=equipos, limitados=limitados, carpetas=carpetas,
                               propio=cfg.dispositivo if cfg else None,
                               rutas={u: str(r) for u, r in accesos.intercambios(con, cfg.carpeta)} if cfg else {})

    @app.post("/usuarios/equipos/aprobar")
    def usuario_equipo_aprobar():
        cfg = sync.configuracion(con)
        if cfg is None:
            abort(404)
        solicitud, ok = ejecutar(paquetes.aprobar, con, cfg, request.form.get("dispositivo", ""),
                                 request.form.get("codigo", ""), quien=quien())
        if ok:
            from flask import flash

            if us.es_socio(con, solicitud["usuario"]):
                flash(f"Equipo «{solicitud['nombre']}» de {solicitud['usuario']} aprobado: ya tiene su paquete con la "
                      "clave de la entidad. En cuanto Dropbox lo lleve, podrá entrar.", "ok")
            else:
                flash(f"Equipo «{solicitud['nombre']}» de {solicitud['usuario']} aprobado. Su paquete de acceso se "
                      "escribe en la próxima sincronización (o pulsa «Sincronizar ahora» en Configuración → "
                      "Sincronización).", "ok")
        return volver()

    @app.post("/usuarios/<id_usuario>/invitacion")
    def usuario_invitacion(id_usuario):
        """P24: invitación de un solo uso (7 días) para que la persona una su equipo. El código se enseña aquí una
        sola vez (no se guarda: solo su verificador)."""
        from .. import sync_invitaciones as inv

        u = us.obtener(con, id_usuario) or abort(404)
        creada, ok = ejecutar(inv.crear, con, id_usuario, quien=quien())
        if not ok:
            return volver()
        cfg = sync.configuracion(con)
        carpeta = (str(cfg.carpeta) if u["perfil"] == "socio" else
                   dict(accesos.intercambios(con, cfg.carpeta)).get(id_usuario)) if cfg else None
        return render_template("invitacion.html", u=u, codigo=creada[1], cfg=cfg, carpeta=carpeta,
                               dias=inv.DIAS_DE_VALIDEZ)

    @app.post("/usuarios/<id_usuario>/invitacion/<id_invitacion>/anular")
    def usuario_invitacion_anular(id_usuario, id_invitacion):
        from .. import sync_invitaciones as inv

        ejecutar(inv.anular, con, id_invitacion, quien=quien(), ok="Invitación anulada.")
        return volver()

    @app.post("/usuarios/equipos/<id_equipo>/baja")
    def usuario_equipo_baja(id_equipo):
        ejecutar(accesos.dar_de_baja_equipo, con, id_equipo, quien=quien(),
                 ok="Equipo dado de baja: deja de recibir nada nuevo y lo que escriba se rechaza.")
        return volver()

    @app.post("/usuarios/<id_usuario>/intercambio")
    def usuario_intercambio(id_usuario):
        if not us.obtener(con, id_usuario):
            abort(404)
        ejecutar(accesos.fijar_intercambio, con, id_usuario, request.form.get("carpeta", ""), quien=quien(),
                 ok="Carpeta de intercambio guardada.")
        return volver()
