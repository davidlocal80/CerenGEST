"""Fase 8: modelos de la AEAT (borrador, autorizar, fichero y presentación)."""

from __future__ import annotations

import json
from datetime import date

from flask import Response, abort, redirect, render_template, request, url_for

from .. import modelos as md
from .. import operaciones as op
from ..terceros import DatoInvalido


def registrar(app, con, ejecutar, volver):
    @app.get("/contabilidad/modelos")
    def modelos_pantalla():
        hoy = date.today()
        try:
            anio = int(request.args.get("anio") or (hoy.year if hoy.month > 1 else hoy.year - 1))
        except ValueError:
            abort(404)
        datos_130 = []
        for per in md.PERIODOS:
            try:
                datos_130.append((per, md.datos_130(con, anio, per)))
            except DatoInvalido:
                datos_130.append((per, []))
        return render_template("modelos.html", filas=md.resumen(con, anio), anio=anio,
                               anios=range(hoy.year, hoy.year - 6, -1), MODELOS=md.MODELOS, datos_130=datos_130)

    @app.route("/contabilidad/modelos/<modelo>/<int:anio>/<periodo>", methods=["GET", "POST"])
    def modelo_pantalla(modelo, anio, periodo):
        if modelo not in md.MODELOS or periodo not in md.MODELOS[modelo]["periodos"]:
            abort(404)
        if request.method == "POST":
            accion = request.form.get("accion")
            if accion == "autorizar":
                iban = request.form.get("iban", "")
                banco = request.form.get("banco_domiciliacion", "")
                if not iban and banco:
                    iban = op._bolsa(con, banco)["iban"] or ""
                ejecutar(md.autorizar, con, modelo, anio, periodo, request.form.get("tipo", ""), iban, None,
                         ok="Autorizado. Ya puedes descargar el fichero.")
            elif accion == "abrir_rectificacion":
                ejecutar(md.abrir_rectificacion, con, request.form.get("presentacion", ""), request.form.get("motivo", ""),
                         None, ok="Abierto para rectificar: corrige lo que haga falta y autoriza la rectificativa.")
            elif accion == "cancelar_rectificacion":
                ejecutar(md.cancelar_rectificacion, con, request.form.get("presentacion", ""),
                         ok="Rectificación cancelada: vuelve a estar cerrado.")
            elif accion == "anterior":      # P7: presentado fuera de CerenGEST
                ejecutar(md.registrar_anterior, con, modelo, anio, periodo, request.form.get("justificante", ""),
                         request.form.get("fecha", ""), request.form.get("resultado", ""),
                         request.form.get("a_compensar") or None, None,
                         ok="Presentación anterior registrada: el periodo queda cerrado para este modelo.")
            elif accion == "presentado":
                ejecutar(md.registrar_presentacion, con, request.form.get("presentacion", ""),
                         request.form.get("justificante", ""), request.form.get("fecha", ""),
                         request.form.get("banco") or None, None,
                         ok="Presentación registrada: el periodo queda cerrado para este modelo.")
            return redirect(url_for("modelo_pantalla", modelo=modelo, anio=anio, periodo=periodo))
        try:
            b = md.borrador(con, modelo, anio, periodo)
        except DatoInvalido as exc:
            return render_template("modelo.html", error=str(exc), modelo=modelo, anio=anio, periodo=periodo,
                                   m=md.MODELOS[modelo], b=None, p=None, guardado=None, cambiado=False)
        p = md.vigente(con, modelo, anio, periodo)
        guardado = json.loads(p["datos"]) if p else None
        cambiado = bool(p and p["estado"] == "autorizado" and p["huella"] != b.huella())
        anteriores = con.execute("SELECT * FROM presentaciones WHERE modelo = ? AND ejercicio = ? AND periodo = ?"
                                 " AND estado = 'sustituido' AND justificante IS NOT NULL ORDER BY presentado_en",
                                 (modelo, anio, periodo)).fetchall()
        return render_template("modelo.html", error=None, modelo=modelo, anio=anio, periodo=periodo,
                               m=md.MODELOS[modelo], b=b, p=p, guardado=guardado, cambiado=cambiado,
                               anteriores=anteriores, bancos=op.bolsas(con, "banco"), hoy=date.today().isoformat())

    @app.get("/contabilidad/modelos/fichero/<id_p>")
    def modelo_fichero(id_p):
        nombre, contenido, ok = None, None, False
        try:
            nombre, contenido = md.fichero(con, id_p)
            ok = True
        except DatoInvalido as exc:
            from flask import flash

            flash(str(exc), "error")
        if not ok:
            p = con.execute("SELECT modelo, ejercicio, periodo FROM presentaciones WHERE id = ?", (id_p,)).fetchone()
            return redirect(url_for("modelo_pantalla", modelo=p["modelo"], anio=p["ejercicio"], periodo=p["periodo"])
                            if p else url_for("modelos_pantalla"))
        return Response(contenido, mimetype="text/plain; charset=iso-8859-1",
                        headers={"Content-Disposition": f'attachment; filename="{nombre}"'})
