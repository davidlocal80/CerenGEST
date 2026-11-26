"""Chats de WhatsApp exportados al cliente o al proveedor y, si se elige, a su expediente (P8, P27): rutas."""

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
        return con.execute(f"SELECT e.id, e.codigo, e.titulo, e.cliente_id FROM expedientes e"
                           f" WHERE e.estado <> 'rechazado'{filtro} ORDER BY e.codigo DESC", params).fetchall()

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
        from .correos_web import terceros_para_elegir

        usuario = bd.usuario_actual.get()
        preelegido = request.args.get("expediente")
        cliente_pre = next((e["cliente_id"] for e in visibles if e["id"] == preelegido), None)
        return render_template("whatsapp.html", filas=filas, expedientes=visibles, entrada=whatsapp.entrada(recibidos),
                               hay_carpeta=bool(carpeta_documentos), preelegido=preelegido,
                               tercero_pre=request.args.get("tercero") or cliente_pre,
                               # sin el módulo de clientes, solo los reconocidos y el del expediente elegido (nunca
                               # uno cualquiera pedido en la dirección)
                               terceros=terceros_para_elegir(con, usuario, [f.get("tercero") for f in filas]
                                                             + [cliente_pre]),
                               limitado=us.solo_asignados(con, usuario))

    @app.post("/whatsapp/archivar")
    def whatsapp_archivar():
        res, ok = ejecutar(whatsapp.archivar_de_entrada, con, request.form.get("archivo", ""),
                           request.form.get("expediente", ""), carpeta_documentos,
                           current_app.config.get("CARPETA_RECIBIDOS"), request.form.get("tercero", ""),
                           bd.usuario_actual.get())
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
                                     carpeta_documentos, request.form.get("tercero", ""), bd.usuario_actual.get())

        res, ok = ejecutar(subir)
        if ok:
            _avisar(res)
        return volver()

    @app.context_processor
    def whatsapp_ctx():
        return {"WHATSAPP_EXPEDIENTE": lambda id_e: whatsapp.de_expediente(con, id_e),
                # P27: los chats de un cliente o un proveedor, en su ficha
                "WHATSAPP_TERCERO": lambda id_t: whatsapp.de_tercero(con, id_t, bd.usuario_actual.get())}
