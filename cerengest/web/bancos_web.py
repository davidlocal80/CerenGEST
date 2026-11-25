"""Fase 7: importar extractos del banco, apuntar cada movimiento y conciliar."""

from __future__ import annotations

from flask import abort, flash, redirect, render_template, request, url_for

from .. import bancos, bd, modulos, persona
from .. import operaciones as op
from .. import usuarios as us
from ..terceros import DatoInvalido


def registrar(app, con, ejecutar, volver):
    app.jinja_env.globals.update(texto_movimiento=bancos.texto)

    def de_casa() -> bool:
        """P24: sin contabilidad (en la entidad o para este usuario) se apunta con palabras de casa: solo gastos e
        ingresos personales, compartidos y traspasos, por la pantalla de la economía personal."""
        return not (modulos.activo(con, "contabilidad") and us.puede(con, bd.usuario_actual.get(), "contabilidad", 2))

    def tipos_ofrecidos() -> dict:
        tipos = {k: t for k, t in persona.tipos_operacion(con).items() if k != "factura_emitida"}
        return {k: t for k, t in tipos.items() if k in persona.TIPOS_DE_CASA} if de_casa() else tipos

    def destino_apuntar() -> str:
        return "economia_apuntar" if de_casa() else "contabilidad_operacion"

    @app.route("/contabilidad/bancos", methods=["GET", "POST"])
    def bancos_pantalla():
        if request.method == "POST":
            accion = request.form.get("accion")
            if accion == "importar":
                archivo = request.files.get("archivo")
                if not archivo or not archivo.filename:
                    flash("Elige el archivo del extracto.", "error")
                else:
                    r, ok = ejecutar(bancos.importar, con, archivo.filename, archivo.read(),
                                     request.form.get("banco") or None, app.config.get("CARPETA_RECIBIDOS"))
                    if ok:
                        flash(f"{r['nombre_banco']}: {r['nuevos']} movimiento(s) nuevos"
                              + (f", {r['repetidos']} ya estaban" if r["repetidos"] else "") + ".", "ok")
                        for a in r["avisos"]:
                            flash(a, "error")
            elif accion == "iban":
                ejecutar(bancos.fijar_iban, con, request.form.get("banco", ""), request.form.get("iban", ""),
                         ok="IBAN guardado.")
            return redirect(url_for("bancos_pantalla", **_filtros()))
        f = _filtros()
        estado = f.get("estado", "pendiente")        # sin filtro, lo pendiente; «Todos» llega vacío
        movs = bancos.lista(con, estado or None, f.get("banco") or None)
        ofrecidos = tipos_ofrecidos()
        if estado in ("pendiente", ""):
            for m in movs:
                if m["estado"] != "pendiente":
                    continue
                try:
                    m["propuestas"] = [{**p, "indice": i} for i, p in enumerate(bancos.propuestas(con, m))
                                       if not p.get("tipo") or p["tipo"] in ofrecidos]
                except DatoInvalido:
                    m["propuestas"] = []
        return render_template("bancos.html", movs=movs, f=f, conciliacion=bancos.conciliacion(con),
                               bancos_lista=op.bolsas(con, "banco"), extractos=bancos.extractos_importados(con, 8),
                               tipos=list(ofrecidos.items()), destino_apuntar=destino_apuntar(), de_casa=de_casa())

    def _filtros():
        valores = request.values
        return {k: valores.get(k) for k in ("estado", "banco") if valores.get(k) is not None}

    @app.post("/contabilidad/bancos/<id_m>")
    def bancos_movimiento(id_m):
        accion = request.form.get("accion")
        try:
            bancos.obtener(con, id_m)
        except DatoInvalido:
            abort(404)
        if accion == "aplicar":
            try:
                indice = int(request.form.get("propuesta", ""))
            except ValueError:
                abort(400)
            try:
                propuesta = bancos.propuestas(con, bancos.obtener(con, id_m))[indice]
            except (IndexError, DatoInvalido):
                abort(400)
            if propuesta.get("tipo") and propuesta["tipo"] not in tipos_ofrecidos():
                abort(404)
            ejecutar(bancos.aplicar, con, id_m, indice, None, ok="Apuntado.")
        elif accion == "otra":
            tipo = request.form.get("tipo", "")
            if tipo not in tipos_ofrecidos():
                abort(404)
            datos, ok = ejecutar(bancos.datos_formulario, con, id_m, tipo)
            if ok:
                return redirect(url_for(destino_apuntar(), tipo=tipo, movimiento=id_m, **datos))
        elif accion == "documento":
            return redirect(url_for("recibido", id_doc=request.form.get("documento", ""), movimiento=id_m,
                                    banco=bancos.obtener(con, id_m)["banco"]))
        elif accion == "ignorar":
            ejecutar(bancos.ignorar, con, id_m, request.form.get("nota", ""), ok="Movimiento ignorado.")
        elif accion == "reabrir":
            ejecutar(bancos.reabrir, con, id_m, ok="Movimiento de nuevo por apuntar. Si la operación sobra, deshazla en Movimientos.")
        return redirect(request.form.get("_volver") or url_for("bancos_pantalla"))
