"""Impresos de colegios y ayuntamientos rellenados desde la ficha (P8, tarea 5): rutas."""

from __future__ import annotations

from flask import abort, flash, request

from .. import archivo, impresos


def registrar(app, con, ejecutar, volver, carpeta_plantillas=None, carpeta_documentos=None):

    def de_expediente(id_expediente):
        if not (carpeta_plantillas and carpeta_documentos):
            return []
        fila = con.execute("SELECT categoria FROM expedientes WHERE id = ?", (id_expediente,)).fetchone()
        return impresos.para_categoria(carpeta_plantillas, fila["categoria"] if fila else None)

    @app.context_processor
    def impresos_ctx():
        return {"IMPRESOS_EXPEDIENTE": de_expediente,
                "IMPRESOS_CATALOGO": lambda: impresos.catalogo(carpeta_plantillas),
                "CARPETA_IMPRESOS": (str(carpeta_plantillas) + "\\" + impresos.CARPETA) if carpeta_plantillas else ""}

    @app.post("/expedientes/<id_expediente>/impreso")
    def documento_impreso(id_expediente):
        if not (carpeta_plantillas and carpeta_documentos):
            abort(404)
        nombre = request.form.get("impreso", "")

        def hacer():
            return impresos.rellenar(con, id_expediente, nombre, carpeta_plantillas,
                                     archivo.carpeta_de(con, id_expediente, carpeta_documentos))

        res, ok = ejecutar(hacer)
        if ok:
            ruta, vacios = res
            flash(f"Impreso relleno: {ruta.name}. Ábrelo y completa a mano lo que no sale de la ficha.", "ok")
            if vacios:
                flash(f"{len(vacios)} casilla(s) se han quedado vacías porque falta el dato en la ficha.", "importante")
        return volver()

    @app.post("/expedientes/<id_expediente>/cajetin")
    def documento_cajetin(id_expediente):
        from .. import cajetin

        if not carpeta_documentos:
            abort(404)
        ruta, ok = ejecutar(lambda: cajetin.exportar(con, id_expediente,
                                                     archivo.carpeta_de(con, id_expediente, carpeta_documentos)))
        if ok:
            flash(f"Datos del cajetín en {ruta}. En AutoCAD, carga {cajetin.RUTINA} (APPLOAD) y escribe CAJETIN.", "ok")
        return volver()
