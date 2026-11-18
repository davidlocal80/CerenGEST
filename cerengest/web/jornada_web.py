"""Registro de jornada (P13), dentro de Horas: el botón de fichar de la cabecera y la pantalla del registro.

Cada empleado ve lo suyo; los socios ven el de todos, corrigen, añaden días olvidados y exportan el mes.
"""

from __future__ import annotations

from datetime import date

from flask import abort, flash, render_template, request

from .. import bd
from .. import jornada
from .. import usuarios as us


def registrar(app, con, ejecutar, volver):
    @app.context_processor
    def _fichaje():
        """Botón «Entrar / Salir (fichar)» en la cabecera, solo para quien tiene que fichar hoy (nunca un socio)."""
        def estado():
            try:
                p = jornada.persona_que_ficha(con, bd.usuario_actual.get())
            except Exception:
                return None
            if p is None:
                return None
            return {"persona": p, "dentro": jornada.abierta(con, p["id"], date.today().isoformat()) is not None,
                    **{"hoy": jornada.hoy(con, p["id"])}}
        return {"FICHAJE": estado}

    @app.post("/horas/fichar")
    def horas_fichar():
        p = jornada.persona_que_ficha(con, bd.usuario_actual.get())
        if p is None:
            abort(404)
        res, ok = ejecutar(jornada.fichar, con, p["id"])
        if ok:
            flash("Entrada fichada." if res[0] == "entrada" else "Salida fichada.", "ok")
        return volver()

    @app.route("/horas/jornada", methods=["GET", "POST"])
    def horas_jornada():
        from . import permisos

        usuario = bd.usuario_actual.get()
        socio = us.es_socio(con, usuario)
        propia = permisos.persona_propia(con, usuario)
        if request.method == "POST":
            if not socio:
                abort(403)
            accion = request.form.get("accion")
            persona = request.form.get("persona", "")
            if accion == "corregir":
                ejecutar(jornada.corregir, con, request.form.get("jornada", ""), request.form.get("entrada", ""),
                         request.form.get("salida"), request.form.get("pausa_min"), request.form.get("motivo", ""),
                         ok="Corregido. La versión anterior queda en el historial.")
            elif accion == "anadir":
                ejecutar(jornada.anadir, con, persona, request.form.get("fecha", ""), request.form.get("entrada", ""),
                         request.form.get("salida"), request.form.get("pausa_min"), request.form.get("motivo", ""),
                         ok="Fichaje añadido.")
            elif accion == "exportar":
                carpeta = app.config.get("CARPETA_EXPORTACIONES")
                if not carpeta:
                    abort(404)
                res, ok = ejecutar(jornada.exportar_mes, con, persona, request.form.get("mes", ""), carpeta)
                if ok:
                    flash(f"Registro del mes exportado: {res[0].name} (para firmar; el PDF se saca con Word) y "
                          f"{res[1].name}.", "ok")
            return volver()
        mes = request.args.get("mes") or date.today().strftime("%Y-%m")
        personas = jornada.que_fichan(con) if socio else []
        persona = (request.args.get("persona") or (personas[0]["id"] if personas else "")) if socio else propia
        if not persona:
            return render_template("jornada.html", informe=None, personas=personas, persona="", mes=mes, socio=socio)
        if not socio and persona != propia:
            abort(403)
        return render_template("jornada.html", informe=jornada.informe_mes(con, persona, mes), personas=personas,
                               persona=persona, mes=mes, socio=socio,
                               historial=lambda id_j: jornada.historial(con, id_j))
