"""Fotos de obra al expediente (P8, tarea 3): rutas."""

from __future__ import annotations

from flask import current_app, flash, render_template, request

from .. import bd, fotos
from .. import usuarios as us
from ..terceros import DatoInvalido


def registrar(app, con, ejecutar, volver, carpeta_documentos=None):

    def expedientes_visibles():
        filtro, params = us.filtro_expedientes(con, bd.usuario_actual.get())
        return con.execute(f"SELECT e.id, e.codigo, e.titulo FROM expedientes e WHERE e.estado <> 'rechazado'{filtro}"
                           " ORDER BY e.codigo DESC", params).fetchall()

    @app.get("/fotos")
    def fotos_pantalla():
        recibidos = current_app.config.get("CARPETA_RECIBIDOS")
        lista = fotos.pendientes(recibidos)
        visibles = expedientes_visibles()
        propuesto = fotos.propuesta(con, [f["fecha"] for f in lista], {e["id"] for e in visibles}) if lista else None
        return render_template("fotos.html", pendientes=lista, expedientes=visibles, propuesto=propuesto,
                               entrada=fotos.entrada(recibidos), hay_carpeta=bool(carpeta_documentos),
                               preelegido=request.args.get("expediente"))

    @app.post("/fotos/recoger")
    def fotos_recoger():
        res, ok = ejecutar(fotos.recoger, con, request.form.get("expediente", ""), carpeta_documentos,
                           current_app.config.get("CARPETA_RECIBIDOS"), request.form.getlist("foto"))
        if ok:
            if res["movidas"]:
                flash(f"{len(res['movidas'])} foto(s) en el expediente.", "ok")
            for f in res["fallos"]:
                flash(f"No se ha recogido {f}", "error")
        return volver()

    @app.post("/fotos/subir")
    def fotos_subir():
        id_e = request.form.get("expediente", "")
        archivos = [f for f in request.files.getlist("fotos") if f and f.filename]

        def subir():
            if not archivos:
                raise DatoInvalido("Elige alguna foto.", campo="fotos")
            return [fotos.guardar(con, id_e, carpeta_documentos, f.filename, f.read()) for f in archivos]

        res, ok = ejecutar(subir)
        if ok:
            flash(f"{len(res)} foto(s) guardadas en el expediente.", "ok")
        return volver()
