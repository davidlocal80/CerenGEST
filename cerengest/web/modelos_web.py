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
                               anios=range(hoy.year, hoy.year - 6, -1), MODELOS=md.modelos_de(con),
                               datos_130=datos_130)

    @app.route("/contabilidad/modelos/<modelo>/<int:anio>/<periodo>", methods=["GET", "POST"])
    def modelo_pantalla(modelo, anio, periodo):
        # P15: cada modelo, en su entidad (el 184 en la comunidad; el 130 en la de cada persona)
        if modelo not in md.modelos_de(con) or periodo not in md.MODELOS[modelo]["periodos"]:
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
                               anteriores=anteriores, bancos=op.bolsas(con, "banco"), hoy=date.today().isoformat(),
                               a_mano=_a_mano_130(anio, periodo) if modelo == "130" else None)

    def _a_mano_130(anio, periodo) -> dict:
        """Lo que la persona escribe a mano en su 130, como se enseña en el formulario."""
        from ..modelos import modelo_130

        def escrito(per, casilla):
            valor = modelo_130.dato(con, anio, per, casilla)
            return "" if valor is None else op._eur(valor)
        return {"rendimiento_anterior": escrito("0A", modelo_130.DATO_RENDIMIENTO_ANTERIOR),
                "vivienda": escrito(periodo, modelo_130.DATO_VIVIENDA)}

    @app.post("/contabilidad/modelos/130/<int:anio>/<periodo>/datos")
    def modelo_130_datos(anio, periodo):
        from .. import contabilidad as cont
        from ..modelos import modelo_130

        if "130" not in md.modelos_de(con) or periodo not in md.PERIODOS:
            abort(404)

        def guardar():
            p = md.vigente(con, "130", anio, periodo)
            if p is not None and p["estado"] == "presentado" and not p["abierta"]:
                raise DatoInvalido("Ese trimestre ya está presentado: lo declarado no se cambia.")
            for campo, per, casilla in (("rendimiento_anterior", "0A", modelo_130.DATO_RENDIMIENTO_ANTERIOR),
                                        ("vivienda", periodo, modelo_130.DATO_VIVIENDA)):
                texto = request.form.get(campo, "").strip()
                try:
                    valor = cont.a_centimos(texto) if texto else None
                except (ValueError, DatoInvalido) as exc:
                    raise DatoInvalido("Escribe el importe en euros (por ejemplo, 8.500,00).", campo=campo) from exc
                modelo_130.guardar_dato(con, anio, per, casilla, valor)
        ejecutar(guardar, ok="Datos guardados.")
        return redirect(url_for("modelo_pantalla", modelo="130", anio=anio, periodo=periodo))

    @app.get("/contabilidad/modelos/renta")
    def modelo_renta():
        """P15: resumen anual de datos para la renta de la persona (solo en su entidad)."""
        from .. import imputaciones, renta

        if not op.es_persona(con):
            abort(404)
        hoy = date.today()
        try:
            anio = int(request.args.get("anio") or (hoy.year if hoy.month > 6 else hoy.year - 1))
        except ValueError:
            abort(404)
        return render_template("renta.html", r=renta.resumen(con, anio), anios=range(hoy.year, hoy.year - 6, -1),
                               PERIODOS=imputaciones.NOMBRE_PERIODO)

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
