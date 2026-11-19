"""Chats de WhatsApp exportados al expediente (P8): rutas."""

from __future__ import annotations

from flask import current_app, flash, render_template, request

from .. import bd, whatsapp
from .. import usuarios as us
from ..terceros import DatoInvalido


def _avisar(res: dict) -> None:
    partes = [f"{res['nuevos']} mensaje(s) nuevos"]
    if res["repetidos"]:
        partes.append(f"{res['repetidos']} ya estaban")
    if res["fotos"]:
        partes.append(f"{res['fotos']} foto(s) a la carpeta de fotos")
    if res["archivos"]:
        partes.append(f"{res['archivos']} archivo(s) junto al chat")
    flash("Chat archivado: " + ", ".join(partes) + ".", "ok")
    if res["no_guardados"]:
        flash("No se guardan (tipo de archivo no admitido): " + ", ".join(res["no_guardados"]), "importante")
    if res.get("no_movido"):
        flash("No se ha podido mover la exportación a Importados: quítala tú de la entrada.", "importante")


def registrar(app, con, ejecutar, volver, carpeta_documentos=None):

    def expedientes_visibles():
        filtro, params = us.filtro_expedientes(con, bd.usuario_actual.get())
        return con.execute(f"SELECT e.id, e.codigo, e.titulo FROM expedientes e WHERE e.estado <> 'rechazado'{filtro}"
                           " ORDER BY e.codigo DESC", params).fetchall()

    @app.get("/whatsapp")
    def whatsapp_pantalla():
        recibidos = current_app.config.get("CARPETA_RECIBIDOS")
        visibles = expedientes_visibles()
        ids = {e["id"] for e in visibles}
        filas = []
        for ruta in whatsapp.pendientes(recibidos):
            try:
                exp = whatsapp.leer(ruta.name, ruta.read_bytes())
                filas.append({"archivo": ruta.name, "chat": exp.nombre_chat, **whatsapp.reconocer(con, exp, ids),
                              "error": None})
            except (DatoInvalido, OSError) as ex:
                filas.append({"archivo": ruta.name, "error": str(ex)})
        return render_template("whatsapp.html", filas=filas, expedientes=visibles, entrada=whatsapp.entrada(recibidos),
                               hay_carpeta=bool(carpeta_documentos), preelegido=request.args.get("expediente"))

    @app.post("/whatsapp/archivar")
    def whatsapp_archivar():
        res, ok = ejecutar(whatsapp.archivar_de_entrada, con, request.form.get("archivo", ""),
                           request.form.get("expediente", ""), carpeta_documentos,
                           current_app.config.get("CARPETA_RECIBIDOS"))
        if ok:
            _avisar(res)
        return volver()

    @app.post("/whatsapp/subir")
    def whatsapp_subir():
        f = request.files.get("exportacion")

        def subir():
            if f is None or not f.filename:
                raise DatoInvalido("Elige el archivo exportado (.zip o .txt).", campo="exportacion")
            return whatsapp.archivar(con, whatsapp.leer(f.filename, f.read()), request.form.get("expediente", ""),
                                     carpeta_documentos)

        res, ok = ejecutar(subir)
        if ok:
            _avisar(res)
        return volver()

    @app.context_processor
    def whatsapp_ctx():
        return {"WHATSAPP_EXPEDIENTE": lambda id_e: whatsapp.de_expediente(con, id_e)}
