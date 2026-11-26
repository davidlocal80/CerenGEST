"""Correos de Outlook al cliente o al proveedor y, si se elige, a su expediente, y borradores (P8, tarea 2; P27): rutas."""

from __future__ import annotations

from flask import abort, current_app, render_template, request

from .. import bd, correo, outlook
from .. import usuarios as us
from ..terceros import DatoInvalido


def terceros_para_elegir(con, usuario, propuestos) -> list:
    """Los clientes y proveedores del desplegable: todos, si se tiene el módulo de clientes; si no, solo los que salen
    propuestos (sus nombres ya se ven en la lista)."""
    if us.permiso(con, usuario, "clientes") >= 1:
        return con.execute("SELECT id, nombre, es_cliente, es_proveedor FROM terceros ORDER BY nombre").fetchall()
    ids = sorted({i for i in propuestos if i})
    if not ids:
        return []
    return con.execute(f"SELECT id, nombre, es_cliente, es_proveedor FROM terceros WHERE id IN ({', '.join('?' for _ in ids)})"
                       " ORDER BY nombre", ids).fetchall()


def registrar(app, con, ejecutar, volver, carpeta_documentos=None):

    def expedientes_visibles():
        filtro, params = us.filtro_expedientes(con, bd.usuario_actual.get())
        return con.execute(f"SELECT e.id, e.codigo, e.titulo, e.cliente_id FROM expedientes e"
                           f" WHERE e.estado <> 'rechazado'{filtro} ORDER BY e.codigo DESC", params).fetchall()

    @app.get("/correos")
    def correos_pantalla():
        try:
            dias = max(1, min(int(request.args.get("dias") or 7), 60))
        except ValueError:
            dias = 7
        ok, motivo = outlook.disponible()
        usuario = bd.usuario_actual.get()
        filas, fuera, error = [], {"fuera": 0, "parecidos": 0}, None
        if ok:
            try:
                # P27: solo los de y para direcciones conocidas; de los demás, solo cuántos son
                filas, fuera = correo.de_conocidos(con, outlook.mensajes(dias), usuario)
            except DatoInvalido as ex:
                error = str(ex)
            except Exception as ex:          # Outlook ocupado, perfil sin abrir…
                error = f"Outlook no ha devuelto los mensajes: {ex}"
        return render_template("correos.html", disponible=ok, motivo=motivo, error=error, filas=filas, fuera=fuera,
                               dias=dias, expedientes=expedientes_visibles(),
                               terceros=terceros_para_elegir(con, usuario, [a["tercero"] for _, a in filas]),
                               donde={m.id_outlook: correo.donde_esta(con, a["archivado"]) for m, a in filas},
                               limitado=us.solo_asignados(con, usuario), hay_carpeta=bool(carpeta_documentos))

    @app.post("/correos/archivar")
    def correos_archivar():
        f = request.form
        ejecutar(outlook.archivar_desde_outlook, con, f.get("entry_id", ""), f.get("carpeta", ""),
                 f.get("expediente", ""), carpeta_documentos, f.get("tercero", ""), bd.usuario_actual.get(),
                 ok="Correo archivado.")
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
                # P27: los correos de un cliente o un proveedor, en su ficha
                "CORREOS_TERCERO": lambda id_t: correo.de_tercero(con, id_t, bd.usuario_actual.get()),
                "PLANTILLA_SEGUIMIENTO": lambda: correo.plantilla_seguimiento(con),
                "HUECOS_SEGUIMIENTO": correo.HUECOS_SEGUIMIENTO,
                "ADJUNTOS_FACTURA": correo.ADJUNTOS_FACTURA}
