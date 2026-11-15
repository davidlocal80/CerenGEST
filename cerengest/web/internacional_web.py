"""Pantalla de operaciones internacionales: compras a la UE, servicios de fuera, importaciones, VIES y 349."""

from __future__ import annotations

from datetime import date

from flask import abort, redirect, render_template, request, url_for

from .. import internacional as intl
from .. import operaciones as op


def registrar(app, con, ejecutar, volver):
    @app.route("/contabilidad/internacional", methods=["GET", "POST"])
    def internacional():
        hoy = date.today()
        if request.method == "POST" and request.form.get("accion") == "vies":
            v, ok = ejecutar(intl.comprobar_vies, con, request.form.get("tercero", ""))
            if ok:
                from flask import flash

                flash(f"VIES: {v['nif']} " + ("es válido" + (f" ({v['nombre']})" if v["nombre"] else "") + "."
                                              if v["valido"] else "NO es válido."), "ok" if v["valido"] else "error")
            return redirect(url_for("internacional"))
        try:
            anio = int(request.args.get("anio") or hoy.year)
        except ValueError:
            abort(404)
        trimestres = op.trimestres_recientes(hoy, 6)
        trimestre = request.args.get("trimestre") or trimestres[0]
        try:
            r349 = intl.resumen_349(con, trimestre)
        except Exception:
            abort(404)
        return render_template(
            "internacional.html", anio=anio, anios=range(hoy.year, hoy.year - 6, -1),
            lista=intl.operaciones_del_anio(con, anio), sin_despacho=intl.importaciones_sin_despacho(con),
            proveedores=intl.proveedores_extranjeros(con), r349=r349, trimestre=trimestre, trimestres=trimestres,
            tipos=[(k, op.TIPOS[k]) for k in op.TIPOS_INTERNACIONALES])
