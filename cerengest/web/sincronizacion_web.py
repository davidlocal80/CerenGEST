"""Configuración → Sincronización (P6 · A5.1). Solo socios (endpoints «sincronizacion…»).

Vincular la entidad a la carpeta de sincronización de este equipo (la primera vez sube todo y hace la primera
foto), ver cómo va (último envío y recepción, cambios pendientes, equipos y avisos) y «Sincronizar ahora».
Con el lanzador, la sincronización la hace el hilo de `sync_hilo` con su propia conexión; sin él (pruebas), aquí
mismo con la conexión de la web.
"""

from __future__ import annotations

from flask import abort, flash, render_template, request

import json

from .. import bd
from .. import sincronizacion as sync
from .. import sync_codigos as codigos
from .. import sync_recepcion as recepcion
from .. import version


def registrar(app, con, ejecutar, volver, *, clave=None, sincronizador=None, carpeta_sincronizacion=None):
    def sincronizar_ya():
        if sincronizador is not None:
            informe = sincronizador.una_vez()
            if informe is None:
                raise ValueError(f"No se ha podido sincronizar: {sync.estado(con)['ultimo_error']}")
            return informe
        try:
            informe = sync.sincronizar(con, clave)
        except Exception as exc:
            sync.anotar_estado(con, error=str(exc))
            raise ValueError(f"No se ha podido sincronizar: {exc}") from exc
        sync.anotar_estado(con, informe=informe)
        return informe

    def contar(informe) -> str:
        texto = f"Sincronizado: {informe.enviados} cambio(s) enviado(s) y {informe.recibidos} recibido(s)."
        if informe.avisos:
            texto += f" Hay {len(informe.avisos)} aviso(s) nuevo(s): míralos abajo."
        return texto

    @app.get("/sincronizacion")
    def sincronizacion_pantalla():
        avisos = recepcion.avisos(con)
        return render_template("sincronizacion.html", estado=sync.estado(con), equipos=sync.equipos(con),
                               sin_actualizar=sync.equipos_sin_actualizar(con), version_programa=version.PROGRAMA,
                               avisos=[a for a in avisos if a["clase"] != "cruzado"],
                               cruzados=sum(a["clase"] == "cruzado" for a in avisos),
                               repetidos=len(codigos.repetidos(con)), hay_clave=bool(clave),
                               carpeta_defecto=carpeta_sincronizacion or "",
                               usuario_defecto=bd.usuario_actual.get() or "")

    @app.post("/sincronizacion/vincular")
    def sincronizacion_vincular():
        if not clave:
            abort(404)
        f = request.form
        carpeta = f.get("carpeta", "").strip()
        if not carpeta:
            flash("Escribe la carpeta de sincronización (la de Dropbox).", "error")
            return volver()
        _, ok = ejecutar(sync.vincular, con, carpeta, f.get("usuario", "").strip(),
                         nombre_dispositivo=f.get("equipo", "").strip())
        if ok:
            informe, ok = ejecutar(sincronizar_ya)
            if ok:
                flash("Entidad vinculada: ya está en la carpeta de sincronización y se ha hecho su primera foto. "
                      + contar(informe), "ok")
            if sincronizador is not None:
                sincronizador.arrancar()
        return volver()

    @app.post("/sincronizacion/ahora")
    def sincronizacion_ahora():
        if not clave or sync.configuracion(con) is None:
            abort(404)
        informe, ok = ejecutar(sincronizar_ya)
        if ok:
            flash(contar(informe), "ok" if not informe.avisos else "error")
        return volver()

    @app.post("/sincronizacion/avisos/<int:id_aviso>/visto")
    def sincronizacion_aviso_visto(id_aviso: int):
        with bd.transaccion(con):
            cur = con.execute("UPDATE sync_avisos SET revisado = ? WHERE id = ? AND revisado IS NULL",
                              (bd.ahora(), id_aviso))
        if not cur.rowcount:
            abort(404)
        flash("Aviso dado por visto.", "ok")
        return volver()

    # --- Cambios cruzados (A5.4) ---
    def valor(texto):
        dato = json.loads(texto) if texto else None
        return "(vacío)" if dato in (None, "") else dato

    @app.get("/sincronizacion/cruzados")
    def sincronizacion_cruzados():
        return render_template("sincronizacion_cruzados.html", cruzados=recepcion.avisos(con, clase="cruzado"),
                               valor=valor, se_puede_reponer=codigos.se_puede_reponer)

    @app.post("/sincronizacion/cruzados/<int:id_aviso>/reponer")
    def sincronizacion_cruzado_reponer(id_aviso: int):
        ejecutar(codigos.reponer, con, id_aviso, ok="Valor repuesto: se enviará a los demás equipos.")
        return volver()

    # --- Códigos repetidos (A5.5) ---
    @app.get("/sincronizacion/codigos")
    def sincronizacion_codigos():
        return render_template("sincronizacion_codigos.html", repetidos=codigos.repetidos(con))

    @app.post("/sincronizacion/codigos/renumerar")
    def sincronizacion_codigo_renumerar():
        nuevo, ok = ejecutar(codigos.renumerar, con, request.form.get("clase", ""), request.form.get("id", ""))
        if ok:
            flash(f"Código cambiado: ahora es {nuevo}.", "ok")
        return volver()
