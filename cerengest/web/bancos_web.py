"""Fase 7: importar extractos del banco, apuntar cada movimiento y conciliar."""

from __future__ import annotations

from flask import abort, flash, redirect, render_template, request, url_for

from .. import bancos, bd, modulos, movimientos_entre, persona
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
                        # P24: nunca el mismo extracto en las dos entidades vinculadas
                        iban = con.execute("SELECT iban FROM bolsas WHERE nombre = ?", (r["nombre_banco"],)).fetchone()
                        otra = movimientos_entre.iban_de_la_otra(con, iban[0] if iban else None)
                        if otra:
                            flash(f"Ojo: este extracto es de una cuenta de «{otra}». Sus movimientos se apuntan allí; "
                                  "aquí no lo importes (ignora o deshaz lo importado).", "error")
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
                               tipos=list(ofrecidos.items()), destino_apuntar=destino_apuntar(), de_casa=de_casa(),
                               otras=movimientos_entre.otras(con),
                               en_bandeja=len(movimientos_entre.bandeja(con)))

    def _filtros():
        valores = request.values
        return {k: valores.get(k) for k in ("estado", "banco") if valores.get(k) is not None}

    # --- P24: movimientos que llegan de la otra entidad vinculada ---
    @app.get("/contabilidad/bancos/de-otra-entidad")
    def bancos_otra_entidad():
        carpeta = app.config.get("CARPETA_EXPORTACIONES")
        return render_template("bancos_otra_entidad.html", bandeja=movimientos_entre.bandeja(con, todos=True),
                               en_carpeta=movimientos_entre.en_carpeta(con, carpeta),
                               es_persona=persona.es_persona(con))

    @app.post("/contabilidad/bancos/de-otra-entidad/traer")
    def bancos_otra_entidad_traer():
        n, ok = ejecutar(movimientos_entre.traer, con, app.config.get("CARPETA_EXPORTACIONES"))
        if ok:
            flash(f"{n} movimiento(s) traído(s) a la bandeja.", "ok")
        return redirect(url_for("bancos_otra_entidad"))

    @app.post("/contabilidad/bancos/de-otra-entidad/<id_e>")
    def bancos_otra_entidad_resolver(id_e):
        try:
            movimientos_entre.obtener(con, id_e)
        except DatoInvalido:
            abort(404)
        if request.form.get("accion") == "rechazar":
            ejecutar(movimientos_entre.rechazar, con, id_e, ok="Rechazado: en la otra entidad sigue como deuda.")
        elif persona.es_persona(con):
            ejecutar(movimientos_entre.confirmar_persona, con, id_e, ok="Confirmado y apuntado.")
        else:
            tipo, datos = movimientos_entre.formulario_comunidad(con, id_e)
            return redirect(url_for("contabilidad_operacion", tipo=tipo, entre=id_e, **datos))
        return redirect(url_for("bancos_otra_entidad"))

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
        elif accion == "otra_entidad":       # P24: es de la entidad vinculada
            r, ok = ejecutar(movimientos_entre.marcar, con, id_m, request.form.get("vinculo", ""),
                             app.config.get("CARPETA_EXPORTACIONES"))
            if ok:
                flash("Apuntado como de la otra entidad" + (f"; su archivo está en {r['ruta']}: tráelo desde allí."
                                                            if r["ruta"] else "."), "ok")
        elif accion == "ignorar":
            ejecutar(bancos.ignorar, con, id_m, request.form.get("nota", ""), ok="Movimiento ignorado.")
        elif accion == "reabrir":
            ejecutar(bancos.reabrir, con, id_m, ok="Movimiento de nuevo por apuntar. Si la operación sobra, deshazla en Movimientos.")
        return redirect(request.form.get("_volver") or url_for("bancos_pantalla"))
