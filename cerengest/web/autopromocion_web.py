"""Cuadro de costes de autopromoción del expediente (P4, tarea 6): rutas."""

from __future__ import annotations

import json
from pathlib import Path

from flask import abort, flash, redirect, render_template, request, url_for

from .. import autopromocion as ap
from .. import documentos as docs
from .. import rutas
from ..terceros import DatoInvalido

ETIQUETAS = {
    "parcela_precio": "Precio de la parcela (€)", "itp_pct": "ITP (%)", "vendedor_empresa": "Vende una empresa (IVA + AJD)",
    "iva_parcela_pct": "IVA de la parcela (%)", "ajd_parcela_pct": "AJD de la parcela (%)",
    "notaria": "Notaría, registro y gestoría (€)",
    "pem": "PEM (€)", "iva_obra_pct": "IVA de la obra (%)",
    "proyecto_importe": "Proyecto presupuestado (€; vacío = % del PEM virtual)",
    "do_importe": "Dirección de obra presupuestada (€; vacío = %)", "proyecto_pct": "Proyecto (% del PEM virtual)",
    "do_pct": "Dirección de obra (%)", "de_pct": "Dirección de ejecución (%)", "css_pct": "Coordinación de SyS (%)",
    "geotecnico": "Estudio geotécnico (€)", "oct": "Organismo de control (€)", "iva_honorarios_pct": "IVA de honorarios (%)",
    "licencia_pct": "Licencia (% del PEM virtual)", "luz": "Enganche de luz (€)", "agua": "Enganche de agua (€)",
    "registro": "Registro de la propiedad (€)", "decenal_pct": "Seguro decenal (% del PEM)",
    "ajd_obra_pct": "AJD de obra nueva (% del PEM)", "para_vender": "Se quiere vender (suma decenal y AJD)",
    "sup_distribuida": "Superficie distribuida (m²)", "sup_no_distribuida": "No distribuida, garaje y ½ porches (m²)",
    "modulo_virtual": "Módulo para presupuesto (€/m²)", "base_pem": "Sale de", "no_distribuida_pct": "La no distribuida cuenta al (%)",
}
GRUPOS = [("Parcela", ["parcela_precio", "itp_pct", "vendedor_empresa", "iva_parcela_pct", "ajd_parcela_pct", "notaria"]),
          ("Ejecución", ["pem", "iva_obra_pct"]),
          ("PEM «virtual» (base de la licencia y de los honorarios en %)",
           ["base_pem", "sup_distribuida", "sup_no_distribuida", "no_distribuida_pct", "modulo_virtual"]),
          ("Honorarios", ["proyecto_importe", "do_importe", "proyecto_pct", "do_pct", "de_pct", "css_pct", "geotecnico", "oct",
                          "iva_honorarios_pct"]),
          ("Tasas, licencias y gestiones", ["licencia_pct", "luz", "agua", "registro", "decenal_pct", "ajd_obra_pct",
                                            "para_vender"])]


def registrar(app, con, ejecutar, volver, carpeta_plantillas=None, carpeta_documentos=None):
    def _expediente(id_expediente):
        return con.execute("SELECT * FROM expedientes WHERE id = ?", (id_expediente,)).fetchone() or abort(404)

    def _del_formulario():
        datos = {k: (request.form.get(k) == "1" if isinstance(v, bool) else request.form.get(k, ""))
                 for k, v in ap.PARTIDA.items()}
        # las fases de cobro y el presupuesto de origen se leen otra vez del expediente (no se escriben a mano)
        presupuestado = ap.honorarios_presupuestados(con, request.view_args["id_expediente"])
        datos.update(fases_cobro=presupuestado["fases_cobro"], presupuesto=presupuestado["presupuesto"],
                     calculos_pem=ap.calculos_del_expediente(con, request.view_args["id_expediente"]))
        return datos

    def _pantalla(e, datos, cuadro=None, sin_guardar=False):
        try:
            r = ap.calcular(datos)
        except DatoInvalido as exc:
            flash(str(exc), "error")
            r = None
        return render_template("autopromocion.html", e=e, datos=datos, r=r, cuadro=cuadro, sin_guardar=sin_guardar,
                               versiones=ap.versiones(con, e["id"]), ETIQUETAS=ETIQUETAS, GRUPOS=GRUPOS,
                               hay_plantilla=bool(carpeta_plantillas and carpeta_documentos and
                                                  (Path(carpeta_plantillas) / docs.PLANTILLA_AUTOPROMOCION).exists()))

    @app.get("/expedientes/<id_expediente>/autopromocion")
    def autopromocion_pantalla(id_expediente):
        e = _expediente(id_expediente)
        id_v = request.args.get("version")
        if id_v:
            cuadro = ap.obtener(con, id_v) if con.execute("SELECT 1 FROM autopromocion WHERE id = ? AND expediente_id = ?",
                                                         (id_v, id_expediente)).fetchone() else abort(404)
            return _pantalla(e, json.loads(cuadro["datos"]), cuadro)
        return _pantalla(e, ap.propuesta(con, id_expediente), ap.ultima(con, id_expediente))

    @app.post("/expedientes/<id_expediente>/autopromocion")
    def autopromocion_guardar(id_expediente):
        e = _expediente(id_expediente)
        datos = _del_formulario()
        if request.form.get("accion") == "calcular":
            return _pantalla(e, datos, sin_guardar=True)
        id_c, ok = ejecutar(ap.guardar, con, id_expediente, datos, ok="Cuadro de autopromoción guardado.")
        if not ok:
            return _pantalla(e, datos, sin_guardar=True)
        return redirect(url_for("autopromocion_pantalla", id_expediente=id_expediente, version=id_c))

    @app.post("/autopromocion/<id_cuadro>/documento")
    def autopromocion_documento(id_cuadro):
        try:
            cuadro = ap.obtener(con, id_cuadro)
        except DatoInvalido:
            abort(404)
        if not (carpeta_plantillas and carpeta_documentos):
            abort(404)
        plantilla = Path(carpeta_plantillas) / docs.PLANTILLA_AUTOPROMOCION
        if not plantilla.exists():
            abort(404)
        codigo = con.execute("SELECT codigo FROM expedientes WHERE id = ?", (cuadro["expediente_id"],)).fetchone()[0]
        archivos, ok = ejecutar(docs.generar, con, plantilla, cuadro["expediente_id"],
                                rutas.dentro_de(carpeta_documentos, codigo), id_autopromocion=id_cuadro,
                                pdf=bool(request.form.get("pdf")))
        if ok:
            flash("Generado: " + ", ".join(a.name for a in archivos), "ok")
        return volver()
