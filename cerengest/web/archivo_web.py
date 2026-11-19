"""Archivo del expediente (P8): carpeta con su estructura, y su configuración por categoría."""

from __future__ import annotations

import os

from flask import abort, flash, request

from .. import archivo
from ..terceros import DatoInvalido


def registrar(app, con, ejecutar, volver, carpeta_documentos=None):

    def datos_carpeta(id_expediente):
        """Lo que enseña el bloque «Carpeta» del expediente (None si este equipo no tiene carpeta de expedientes)."""
        if not carpeta_documentos:
            return None
        e = con.execute("SELECT codigo, carpeta FROM expedientes WHERE id = ?", (id_expediente,)).fetchone()
        if e is None:
            return None
        try:
            ruta = archivo.carpeta_de(con, id_expediente, carpeta_documentos)
            propuesta = None if e["carpeta"] else archivo.propuesta(con, id_expediente, carpeta_documentos)
        except (DatoInvalido, OSError):
            return None
        return {"relativa": e["carpeta"] or e["codigo"], "definitiva": bool(e["carpeta"]), "existe": ruta.is_dir(),
                "propuesta": propuesta, "ruta": str(ruta)}

    app.jinja_env.globals.update(CARPETA_EXPEDIENTE=datos_carpeta)

    @app.post("/expedientes/<id_expediente>/carpeta")
    def expediente_carpeta(id_expediente):
        if not con.execute("SELECT 1 FROM expedientes WHERE id = ?", (id_expediente,)).fetchone():
            abort(404)
        resultado, ok = ejecutar(archivo.crear_carpeta, con, id_expediente, carpeta_documentos)
        if ok:
            ruta, avisos = resultado
            flash(f"Carpeta lista: {ruta}", "ok")
            for a in avisos:
                flash(a, "importante")
        return volver()

    @app.post("/expedientes/<id_expediente>/carpeta/abrir")
    def expediente_carpeta_abrir(id_expediente):
        if not carpeta_documentos:
            abort(404)
        ruta, ok = ejecutar(archivo.carpeta_de, con, id_expediente, carpeta_documentos)
        if ok:
            if ruta.is_dir():
                os.startfile(ruta)  # se abre en el Explorador de este equipo
            else:
                flash(f"La carpeta {ruta} aún no existe en este equipo.", "error")
        return volver()

    @app.post("/estudio/carpetas")
    def estudio_carpetas():
        f = request.form
        ejecutar(archivo.guardar_estructura, con, f.get("categoria", ""), f.get("raiz", ""),
                 f.get("subcarpetas", ""), f.get("carpeta_fotos", ""), ok="Estructura de carpetas guardada.")
        return volver()

    @app.context_processor
    def estructuras_ctx():
        return {"ESTRUCTURAS_CARPETA": lambda: archivo.lista_estructuras(con)}


def al_aceptar(con, id_expediente, carpeta_documentos) -> None:
    """Tras aceptar un presupuesto: crea la carpeta definitiva. Si falla, el presupuesto queda aceptado y se avisa."""
    if not carpeta_documentos:
        return
    try:
        ruta, avisos = archivo.crear_carpeta(con, id_expediente, carpeta_documentos)
    except DatoInvalido as ex:
        flash(f"La carpeta del expediente no se ha creado: {ex} ", "importante")
        return
    flash(f"Carpeta del encargo creada: {ruta}", "ok")
    for a in avisos:
        flash(a, "importante")
