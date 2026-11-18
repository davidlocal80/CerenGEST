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

            flash(f"Equipo «{solicitud['nombre']}» de {solicitud['usuario']} aprobado. Su paquete de acceso se "
                  "escribe en la próxima sincronización (o pulsa «Sincronizar ahora» en Configuración → "
                  "Sincronización).", "ok")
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
