"""Correos de Outlook al expediente y borradores (P8, tarea 2): rutas."""

from __future__ import annotations

from flask import abort, current_app, render_template, request

from .. import bd, correo, outlook
from .. import usuarios as us
from ..terceros import DatoInvalido


def registrar(app, con, ejecutar, volver, carpeta_documentos=None):

    def expedientes_visibles():
        filtro, params = us.filtro_expedientes(con, bd.usuario_actual.get())
        return con.execute(f"SELECT e.id, e.codigo, e.titulo FROM expedientes e WHERE e.estado <> 'rechazado'{filtro}"
                           " ORDER BY e.codigo DESC", params).fetchall()

    @app.get("/correos")
    def correos_pantalla():
        try:
            dias = max(1, min(int(request.args.get("dias") or 7), 60))
        except ValueError:
            dias = 7
        ok, motivo = outlook.disponible()
        filas, error = [], None
        if ok:
            try:
                usuario = bd.usuario_actual.get()
                filas = [(m, correo.analizar(con, m, usuario)) for m in outlook.mensajes(dias)]
            except DatoInvalido as ex:
                error = str(ex)
            except Exception as ex:          # Outlook ocupado, perfil sin abrir…
                error = f"Outlook no ha devuelto los mensajes: {ex}"
        codigos = {f["id"]: f["codigo"] for f in con.execute("SELECT id, codigo FROM expedientes")}
        return render_template("correos.html", disponible=ok, motivo=motivo, error=error, filas=filas, dias=dias,
                               expedientes=expedientes_visibles(), codigos=codigos,
                               hay_carpeta=bool(carpeta_documentos))

    @app.post("/correos/archivar")
    def correos_archivar():
        f = request.form
        ejecutar(outlook.archivar_desde_outlook, con, f.get("entry_id", ""), f.get("carpeta", ""),
                 f.get("expediente", ""), carpeta_documentos, ok="Correo archivado en el expediente.")
        return volver()

    @app.post("/correos/<id_correo>/recibidos")
    def correo_a_recibidos(id_correo):
        if us.permisos(con, bd.usuario_actual.get()).get("contabilidad", 0) < 2:
            abort(403)
        ejecutar(correo.llevar_a_recibidos, con, id_correo, request.form.get("adjunto", ""), carpeta_documentos,
                 current_app.config.get("CARPETA_RECIBIDOS"), bool(request.form.get("confirmado")),
                 ok="Llevado a la bandeja de recibidos: allí se revisa y se apunta.")
        return volver()

    @app.post("/presupuestos/<id_presupuesto>/seguimiento")
    def presupuesto_seguimiento(id_presupuesto):
        def hacer():
            para, asunto, cuerpo = correo.seguimiento_presupuesto(con, id_presupuesto)
            correo.borrador(para, asunto, cuerpo)

        ejecutar(hacer, ok="Borrador creado en Outlook: revísalo y envíalo tú desde allí.")
        return volver()

    @app.post("/estudio/plantilla-seguimiento")
    def estudio_plantilla_seguimiento():
        ejecutar(correo.guardar_plantilla_seguimiento, con, request.form.get("asunto", ""),
                 request.form.get("cuerpo", ""), ok="Plantilla del seguimiento guardada.")
        return volver()

    @app.context_processor
    def correos_ctx():
        return {"CORREOS_EXPEDIENTE": lambda id_e: correo.de_expediente(con, id_e),
                "PLANTILLA_SEGUIMIENTO": lambda: correo.plantilla_seguimiento(con),
                "HUECOS_SEGUIMIENTO": correo.HUECOS_SEGUIMIENTO,
                "ADJUNTOS_FACTURA": correo.ADJUNTOS_FACTURA}
