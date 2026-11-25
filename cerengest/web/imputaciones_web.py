"""P15: imputación de la comunidad a sus socios. En la comunidad se vincula y se publica; en la entidad del socio se
vincula y se trae. Todas las rutas empiezan por «modelo_» (módulo de impuestos)."""

from __future__ import annotations

from datetime import date

from flask import abort, flash, redirect, render_template, request, url_for

from .. import imputaciones as imp
from .. import operaciones as op
from ..terceros import DatoInvalido

MAXIMO_ARCHIVO = 1_000_000      # un archivo de imputación ocupa unos cientos de bytes


def registrar(app, con, ejecutar, volver):
    recien = {}       # código de un vínculo recién creado: se enseña una vez, en la pantalla siguiente

    def _anio():
        hoy = date.today()
        try:
            return int(request.args.get("anio") or request.form.get("anio") or hoy.year)
        except ValueError:
            abort(404)

    def _carpeta():
        return app.config.get("CARPETA_EXPORTACIONES")

    @app.get("/contabilidad/modelos/imputaciones")
    def modelo_imputaciones():
        anio, hoy = _anio(), date.today()
        comunes = {"anio": anio, "anios": range(hoy.year, hoy.year - 6, -1), "PERIODOS": imp.NOMBRE_PERIODO,
                   "carpeta": _carpeta()}
        if op.es_persona(con):
            return render_template("imputaciones_persona.html", vinculos=imp.vinculos(con, "socio"),
                                   en_carpeta=imp.en_carpeta(con, _carpeta()), recibidas=imp.recibidas(con, anio, tipo="actividad"),
                                   historial=[f for f in imp.recibidas(con, anio, todas=True, tipo="actividad")
                                              if f["estado"] == "sustituida"], **comunes)
        socios = []
        for s in op.bolsas(con, "socio"):
            if not s["participacion"]:
                continue
            periodos = []
            for periodo in imp.PERIODOS:
                try:
                    datos, error = imp.datos_imputacion(con, s["codigo"], anio, periodo), None
                except DatoInvalido as exc:
                    datos, error = None, str(exc)
                publicada = con.execute(
                    "SELECT * FROM imputaciones WHERE sentido = 'publicada' AND socio = ? AND ejercicio = ?"
                    " AND periodo = ? AND estado = 'vigente'", (s["codigo"], anio, periodo)).fetchone()
                cambiada = bool(publicada and datos and imp._huella(datos) != publicada["huella"])
                periodos.append({"periodo": periodo, "datos": datos, "error": error, "publicada": publicada,
                                 "cambiada": cambiada})
            socios.append({"socio": s, "vinculo": imp.vinculo_de_socio(con, s["codigo"]), "periodos": periodos})
        return render_template("imputaciones_comunidad.html", socios=socios, codigo_nuevo=recien.pop("codigo", None),
                               historial=[f for f in imp.publicadas(con, anio) if f["estado"] == "sustituida"],
                               nombres={s["codigo"]: s["nombre"] for s in op.bolsas(con, "socio", todas=True)},
                               **comunes)

    @app.post("/contabilidad/modelos/imputaciones/vincular")
    def modelo_imputaciones_vincular():
        f = request.form
        if op.es_persona(con):
            ejecutar(imp.vincular_con_comunidad, con, f.get("nombre", ""), f.get("nif", ""), f.get("codigo", ""),
                     ok="Vinculada. Ya puedes traer las imputaciones que publique la comunidad.")
        else:
            codigo, ok = ejecutar(imp.crear_vinculo, con, f.get("socio", ""))
            if ok:
                recien["codigo"] = {"socio": op._bolsa(con, f.get("socio", ""))["nombre"], "codigo": codigo}
        return volver()

    @app.post("/contabilidad/modelos/imputaciones/anular-vinculo")
    def modelo_imputaciones_anular():
        ejecutar(imp.anular_vinculo, con, request.form.get("vinculo", ""), ok="Vínculo anulado.")
        return volver()

    @app.post("/contabilidad/modelos/imputaciones/publicar")
    def modelo_imputaciones_publicar():
        f = request.form
        r, ok = ejecutar(imp.publicar, con, f.get("socio", ""), _anio(), f.get("periodo", ""), _carpeta())
        if ok:
            if r["ruta"] is not None:
                flash(f"Publicada. El archivo para su entidad está en {r['ruta']}"
                      + (" (los datos no habían cambiado: se ha rehecho el archivo)." if r["sin_cambios"] else "."), "ok")
            elif r["sin_cambios"]:
                flash("Ya estaba publicada con estos mismos datos.", "ok")
            else:
                flash("Publicada. Este socio no tiene su entidad vinculada: dale el informe para imprimir.", "ok")
        return volver()

    @app.post("/contabilidad/modelos/imputaciones/traer")
    def modelo_imputaciones_traer():
        archivo = request.files.get("archivo")
        if archivo and archivo.filename:
            if not archivo.filename.lower().endswith(imp.EXTENSION):
                flash(f"Elige un archivo de imputación ({imp.EXTENSION}).", "error")
                return volver()
            crudo = archivo.read(MAXIMO_ARCHIVO + 1)
            if len(crudo) > MAXIMO_ARCHIVO:
                flash("Ese archivo es demasiado grande para ser una imputación.", "error")
                return volver()
            r, ok = ejecutar(imp.traer, con, crudo)
        else:
            r, ok = ejecutar(imp.traer_de_carpeta, con, _carpeta(), request.form.get("de_carpeta", ""))
        if ok:
            d = r["datos"]
            flash(f"Traída la imputación de {imp.NOMBRE_PERIODO[d['periodo']].lower()} de {d['ejercicio']}"
                  + (": sustituye a la anterior, que queda en el historial." if r["sustituye"] else "."), "ok")
        return volver()

    @app.get("/contabilidad/modelos/imputaciones/informe/<id_i>")
    def modelo_imputaciones_informe(id_i):
        try:
            fila = imp.obtener(con, id_i)
        except DatoInvalido:
            abort(404)
        return render_template("imputacion_informe.html", i=fila, d=fila["datos"], PERIODOS=imp.NOMBRE_PERIODO,
                               cambiada=fila["sentido"] == "publicada" and fila["estado"] == "vigente"
                               and imp.ha_cambiado(con, fila))
