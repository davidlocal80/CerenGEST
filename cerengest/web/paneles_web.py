"""Paneles e informes (P12): el panel del estudio. Módulo `paneles`.

El módulo `paneles` da acceso a la pantalla; cada bloque exige además el módulo del que salen sus datos (lo decide
`panel.datos` con los niveles del usuario). Solo lee.
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

from flask import abort, flash, render_template, request

from .. import bd, comercial, panel
from .. import informes_archivo as ia
from .. import rentabilidad as rent
from .. import usuarios as us


REFRESCO_SEGUNDOS = 300      # modo pantalla: cada cuánto se vuelve a pedir el panel


def registrar(app, con, ejecutar, volver, carpeta_exportaciones: Path | None = None):

    def _exigir(*modulos: str) -> None:
        """Además de `paneles`, los módulos de los que salen los datos de la pantalla."""
        niveles = us.permisos(con, bd.usuario_actual.get() or "")
        if any(niveles.get(m, 0) < 1 for m in modulos):
            abort(403)

    def _panel(*, cifras: bool = True) -> dict:
        usuario = bd.usuario_actual.get()
        filtro, params = us.filtro_expedientes(con, usuario)
        return panel.datos(con, us.permisos(con, usuario), filtro=filtro, params=params, cifras=cifras,
                           usuario=usuario)

    @app.get("/panel")
    def panel_estudio():
        return render_template("panel.html", p=_panel())

    # --- Modo pantalla: el panel sin menú, para dejarlo en un monitor. Se pide de nuevo cada pocos minutos, y cada
    # petición renueva la sesión (como cualquier otra), así que no se cierra por inactividad mientras esté abierto.
    # De partida va sin cifras económicas; con ellas, solo si un socio lo pide a propósito.

    @app.get("/panel/pantalla")
    def panel_pantalla():
        cifras = request.args.get("cifras") == "1"
        if cifras and not us.es_socio(con, bd.usuario_actual.get()):
            abort(403)
        return render_template("panel_pantalla.html", p=_panel(cifras=cifras), cifras=cifras,
                               segundos=REFRESCO_SEGUNDOS, ahora=datetime.now().strftime("%H:%M"))

    # --- Informes en archivo: el estado lo ve quien tiene «paneles»; hacerlos y activarlos, solo un socio ---

    app.jinja_env.globals["INFORMES_DIARIOS"] = lambda: ia.diarios_activos(con)

    @app.get("/panel/informes")
    def panel_informes():
        return render_template("panel_informes.html", estado=ia.estado(con, carpeta_exportaciones), AVISO=ia.AVISO)

    @app.post("/panel/informes")
    def panel_informes_hacer():                 # en `permisos.SOLO_SOCIOS`: llevan todas las cifras del estudio
        destino, ok = ejecutar(ia.generar, con, carpeta_exportaciones)
        if ok:
            flash(f"Informes rehechos en {destino}. Llevan las cifras del estudio y no van cifrados: guárdalos con "
                  "cuidado.", "ok")
        return volver()

    @app.post("/este-equipo/informes")
    def este_equipo_informes():                 # en `permisos.SOLO_SOCIOS`
        activo = bool(request.form.get("diarios"))
        ia.activar_diarios(con, activo)
        flash("Desde ahora los informes en archivo se rehacen una vez al día al abrir CerenGEST en este equipo. "
              "Salen sin el cifrado de CerenGEST." if activo
              else "Los informes en archivo ya no se rehacen solos en este equipo: solo con su botón.", "ok")
        return volver()

    # --- Estadísticas comerciales: aceptación de presupuestos (honorarios) ---

    @app.get("/panel/comercial")
    def panel_comercial():
        _exigir("honorarios")
        try:
            anio = int(request.args["anio"]) if request.args.get("anio") else None
        except ValueError:
            abort(404)
        filtro, params = us.filtro_expedientes(con, bd.usuario_actual.get())
        return render_template("comercial.html", d=comercial.datos(con, filtro, params, anio),
                               AGRUPACIONES=comercial.AGRUPACIONES)

    # --- Rentabilidad: lo facturado (contabilidad) frente a las horas apuntadas (horas) ---

    def _rentabilidad(origen) -> tuple[str, list]:
        estado = origen.get("estado") if origen.get("estado") in rent.ESTADOS else ""
        filtro, params = us.filtro_expedientes(con, bd.usuario_actual.get())
        return estado, rent.por_expediente(con, filtro, params, estado=estado)

    @app.get("/panel/rentabilidad")
    def panel_rentabilidad():
        _exigir("contabilidad", "horas")
        estado, filas = _rentabilidad(request.args)
        return render_template(
            "rentabilidad.html", filas=filas, total=rent.totales(filas), estado=estado, ESTADOS=rent.ETIQUETAS_ESTADO,
            grupos=[(titulo, rent.agregado(filas, clave)) for clave, titulo in rent.AGRUPACIONES.items()],
            pasados=rent.pasados_de_horas(filas), puede_exportar=carpeta_exportaciones is not None)

    @app.post("/panel/rentabilidad/exportar")
    def panel_rentabilidad_exportar():
        _exigir("contabilidad", "horas")
        if not carpeta_exportaciones:
            abort(404)
        _, filas = _rentabilidad(request.form)
        destino = Path(carpeta_exportaciones) / f"rentabilidad_{datetime.now():%Y-%m-%d_%H%M%S}.xlsx"
        _, ok = ejecutar(rent.exportar_excel, filas, destino)
        if ok:
            flash(f"Exportada la rentabilidad de {len(filas)} expedientes a {destino}.", "ok")
        return volver()
