"""P18: subcontratos y pedidos (rutas). Módulo `honorarios` (endpoints «subcontrato…»); la hoja de pedido exige además
el de documentos, como cualquier documento del expediente."""

from __future__ import annotations

from pathlib import Path

from flask import abort, flash, request

from .. import bd, subcontratos
from .. import usuarios as us


def registrar(app, con, ejecutar, volver, carpeta_plantillas=None, carpeta_documentos=None):

    app.jinja_env.globals.update(SUBCONTRATOS_EXPEDIENTE=lambda id_e: subcontratos.de_expediente(con, id_e),
                                 ESTADOS_SUBCONTRATO=subcontratos.ESTADOS,
                                 FORMAS_PAGO_SUBCONTRATO=subcontratos.FORMAS_PAGO)

    def _datos(f):
        return dict(tercero_id=f.get("tercero_id", ""), concepto=f.get("concepto", ""), importe=f.get("importe", ""),
                    fecha=f.get("fecha"), forma_pago=f.get("forma_pago"), nota=f.get("nota"))

    @app.post("/expedientes/<id_expediente>/subcontratos")
    def subcontrato_nuevo(id_expediente):
        f = request.form
        d = _datos(f)
        ejecutar(subcontratos.crear, con, id_expediente, d.pop("tercero_id"), d.pop("concepto"), d.pop("importe"),
                 estado=f.get("estado", "propuesto"), **d, ok="Subcontrato añadido.")
        return volver()

    @app.post("/subcontratos/<id_subcontrato>")
    def subcontrato_guardar(id_subcontrato):
        f = request.form
        accion = f.get("accion", "")
        if accion == "guardar":
            ejecutar(subcontratos.guardar, con, id_subcontrato, **_datos(f), ok="Subcontrato guardado.")
        elif accion.startswith("estado_"):
            estado = accion[len("estado_"):]
            ejecutar(subcontratos.cambiar_estado, con, id_subcontrato, estado,
                     ok=f"Subcontrato {subcontratos.ESTADOS.get(estado, estado).lower()}.")
        elif accion == "ligar":
            avisos, ok = ejecutar(subcontratos.ligar, con, id_subcontrato, f.get("operacion", ""),
                                  ok="Factura ligada al subcontrato.")
            for aviso in (avisos or []) if ok else []:
                flash(aviso, "importante")
        elif accion == "desligar":
            ligado = con.execute("SELECT 1 FROM subcontrato_gastos WHERE id = ? AND subcontrato_id = ?",
                                 (f.get("ligado", ""), id_subcontrato)).fetchone()
            if ligado is None:
                abort(404)
            ejecutar(subcontratos.desligar, con, f.get("ligado"), ok="Factura desligada (no se ha tocado la factura).")
        elif accion == "pedido":
            if us.permiso(con, bd.usuario_actual.get(), "documentos") < 2:
                abort(403)
            if not (carpeta_plantillas and carpeta_documentos):
                abort(404)
            from .. import archivo
            from .. import documentos as docs

            def hacer():
                s = subcontratos.obtener(con, id_subcontrato)
                plantilla = Path(carpeta_plantillas) / docs.PLANTILLA_PEDIDO
                if not plantilla.exists():
                    from ..terceros import DatoInvalido

                    raise DatoInvalido(f"No está la plantilla {docs.PLANTILLA_PEDIDO} en la carpeta de plantillas.")
                archivos = docs.generar(con, plantilla, s["expediente_id"],
                                        archivo.carpeta_de(con, s["expediente_id"], carpeta_documentos),
                                        pdf=bool(f.get("pdf")), id_subcontrato=id_subcontrato)
                subcontratos.fijar_documento(con, id_subcontrato,
                                             docs.id_de_archivo(con, s["expediente_id"], archivos[0].name))
                return archivos

            archivos, ok = ejecutar(hacer)
            if ok:
                flash("Generado: " + ", ".join(a.name for a in archivos), "ok")
        else:
            abort(400)
        return volver()
