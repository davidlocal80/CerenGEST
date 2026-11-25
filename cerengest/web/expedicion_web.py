"""Facturas emitidas → expedir, la ficha de una factura expedida y el Registro de facturación (P23).

Endpoints «contabilidad_facturas_expedir…» (módulo «Expedir facturas»: expedir, rectificar, anular, sacar el
documento, el correo, las entregas y los ajustes) y «contabilidad_facturas_expedida…» / «…_registro» (contabilidad:
ver lo expedido, comprobar la cadena y el libro registro). Expedir lo hace siempre una persona: un GET solo enseña lo
que saldría; el POST lleva la confirmación.
"""

from __future__ import annotations

from datetime import date, datetime, timezone

from flask import abort, flash, redirect, render_template, request, send_file, url_for

from .. import bd
from .. import expedicion as ex
from .. import factura_documento as doc
from .. import facturas_expedidas as fx
from .. import sincronizacion as sync
from ..terceros import DatoInvalido


def registrar(app, con, ejecutar, volver, *, carpeta_plantillas=None, clave=None, sincronizador=None):
    def carpetas():
        return app.config.get("CARPETA_EXPEDIENTES"), app.config.get("CARPETA_EXPORTACIONES")

    def usuario():
        return bd.usuario_actual.get()

    def sincronizar() -> str | None:
        """Antes y después de expedir: trae lo del otro equipo y manda lo de este. Devuelve el error, si lo hay."""
        if sync.configuracion(con) is None:
            return None
        try:
            if sincronizador is not None:
                if sincronizador.una_vez() is None:
                    return sync.estado(con)["ultimo_error"] or "no se ha podido sincronizar"
                return None
            if clave is None:
                return "este equipo no tiene la clave de la entidad"
            sync.anotar_estado(con, informe=sync.sincronizar(con, clave))
        except Exception as exc:          # sin Dropbox o con un diario que no se puede leer: se avisa, no se para
            sync.anotar_estado(con, error=str(exc))
            return str(exc)
        return None

    def noticias() -> list[dict]:
        """Cuánto hace que no llega nada de cada uno de los otros equipos activos (más de 3 días: aviso)."""
        if sync.configuracion(con) is None:
            return []
        ahora = datetime.now(timezone.utc)
        salida = []
        for e in sync.equipos(con):
            if e["este"] or not e["activo"]:
                continue
            dias = None
            if e["ultimo"]:
                dias = (ahora - datetime.fromisoformat(e["ultimo"])).days
            salida.append({**e, "dias": dias, "viejo": dias is None or dias > ex.DIAS_SIN_NOTICIAS})
        return salida

    # --- Expedir ------------------------------------------------------------------------------------------------

    @app.route("/contabilidad/facturas/expedir/<id_proforma>", methods=["GET", "POST"])
    def contabilidad_facturas_expedir(id_proforma):
        try:
            r = ex.revisar(con, id_proforma)
        except DatoInvalido:
            abort(404)
        motivo = ex.puede_expedir(con, usuario())
        if request.method == "POST":
            avisos = noticias()
            if any(e["viejo"] for e in avisos) and not request.form.get("sin_noticias"):
                flash("Hace más de tres días que no llega nada de otro equipo: marca la casilla si quieres expedir "
                      "igualmente.", "error")
                flash("sin_noticias", "campo")
                return volver()
            error = sincronizar()
            if error and not request.form.get("sin_noticias"):
                flash(f"No se ha podido sincronizar antes de expedir ({error}). Si el otro equipo no ha expedido "
                      "nada, marca la casilla y vuelve a pulsar.", "error")
                flash("sin_noticias", "campo")
                return volver()
            id_f, ok = ejecutar(ex.expedir, con, id_proforma, usuario=usuario())
            if not ok:
                return volver()
            f = con.execute("SELECT referencia FROM facturas_expedidas WHERE id = ?", (id_f,)).fetchone()
            flash(f"Factura {f[0]} expedida y apuntada.", "ok")
            ejecutar(doc.sacar, con, id_f, carpeta_plantillas, *carpetas(), pdf=app.config.get("FACTURA_PDF", True),
                     ok="Su documento original está en la carpeta Facturas del expediente.")
            error = sincronizar()
            if error:
                flash(f"No se ha podido sincronizar después de expedir ({error}): se mandará en la próxima.", "error")
            return redirect(url_for("contabilidad_facturas_expedida", id_factura=id_f))
        return render_template("expedir.html", r=r, motivo=motivo, ultima=fx.ultima(con), noticias=noticias(),
                               atrasos=ex.atrasos(con), avisos=fx.avisos(con))

    # --- La ficha de una factura expedida -----------------------------------------------------------------------

    @app.get("/contabilidad/facturas/expedida/<id_factura>")
    def contabilidad_facturas_expedida(id_factura):
        try:
            ficha = fx.ficha(con, id_factura)
        except DatoInvalido:
            abort(404)
        exp_, exportaciones = carpetas()
        estado_docs = {}
        for d in ficha["documentos"]:
            try:
                estado_docs[d["id"]] = doc.sigue_igual(con, d["id"], exp_, exportaciones)
            except DatoInvalido:
                estado_docs[d["id"]] = None
        return render_template("factura_expedida.html", x=ficha, estado_docs=estado_docs, MEDIOS=doc.MEDIOS,
                               puede=ex.puede_expedir(con, usuario()) is None)

    @app.get("/contabilidad/facturas/expedida/documento/<id_documento>")
    def contabilidad_facturas_expedida_documento(id_documento):
        try:
            ruta = doc.ruta_documento(con, id_documento, *carpetas())
        except DatoInvalido:
            abort(404)
        if not ruta.exists():
            abort(404)
        pdf = ruta.suffix.lower() == ".pdf"
        respuesta = send_file(ruta, as_attachment=not pdf, download_name=ruta.name,
                              mimetype="application/pdf" if pdf else None)
        respuesta.headers["Content-Security-Policy"] = "sandbox"
        return respuesta

    @app.post("/contabilidad/facturas/expedida/<id_factura>/<accion>")
    def contabilidad_facturas_expedir_accion(id_factura, accion):
        if accion == "documento":
            ejecutar(doc.sacar, con, id_factura, carpeta_plantillas, *carpetas(),
                     pdf=app.config.get("FACTURA_PDF", True), ok="Documento sacado (en la carpeta Facturas).")
        elif accion == "entregada":
            ejecutar(doc.marcar_entregada, con, id_factura, "otro", request.form.get("nota"),
                     ok="Anotada la entrega.")
        elif accion == "correo":
            resultado, ok = ejecutar(doc.correo, con, id_factura, *carpetas())
            if ok:
                import io

                nombre, datos = resultado
                return send_file(io.BytesIO(datos), mimetype="message/rfc822", as_attachment=True,
                                 download_name=nombre)
        elif accion == "anular":
            ejecutar(ex.anular, con, id_factura, request.form.get("motivo", ""), usuario=usuario(),
                     ok="Factura anulada: su número no se vuelve a usar. La proforma vuelve a estar pendiente.")
        else:
            abort(404)
        return volver()

    # --- Rectificar ---------------------------------------------------------------------------------------------

    @app.route("/contabilidad/facturas/rectificar/<id_operacion>", methods=["GET", "POST"])
    def contabilidad_facturas_expedir_rectificar(id_operacion):
        try:
            o = ex.original(con, id_operacion)
        except DatoInvalido:
            abort(404)
        if request.method == "POST":
            f = request.form
            id_r, ok = ejecutar(ex.rectificar, con, id_operacion, forma=f.get("forma", ""), tipo=f.get("tipo", ""),
                                motivo=f.get("motivo", ""), base=f.get("base", ""), banco=f.get("banco") or None,
                                usuario=usuario())
            if ok:
                ref = con.execute("SELECT referencia FROM facturas_expedidas WHERE id = ?", (id_r,)).fetchone()[0]
                flash(f"Rectificativa {ref} expedida.", "ok")
                ejecutar(doc.sacar, con, id_r, carpeta_plantillas, *carpetas(),
                         pdf=app.config.get("FACTURA_PDF", True), ok="Su documento original está en la carpeta Facturas.")
                sincronizar()
                return redirect(url_for("contabilidad_facturas_expedida", id_factura=id_r))
            return volver()
        bancos = con.execute("SELECT codigo, nombre FROM bolsas WHERE clase = 'banco' AND activa = 1"
                             " ORDER BY nombre").fetchall()
        return render_template("rectificar.html", o=o, TIPOS=ex.TIPOS_RECTIFICATIVA, FORMAS=ex.FORMAS, bancos=bancos,
                               motivo=ex.puede_expedir(con, usuario()))

    # --- Registro de facturación: inicio, cadena, avisos y libro ------------------------------------------------

    @app.get("/contabilidad/facturas/registro")
    def contabilidad_facturas_registro():
        hoy = date.today()
        try:
            anio = int(request.args.get("anio") or hoy.year)
        except ValueError:
            abort(404)
        cadena = fx.comprobar_cadena(con) if request.args.get("comprobar") else None
        return render_template("registro_facturacion.html", a=ex.ajustes(con), cadena=cadena,
                               repetidas=fx.repetidas(con), atrasos=ex.atrasos(con), avisos=fx.avisos(con),
                               expedidas=fx.lista(con, anio), anio=anio, anios=range(hoy.year, hoy.year - 6, -1),
                               hay_expedidas=ex.hay_expedidas(con), ESTADOS=fx.ESTADOS,
                               puede=ex.puede_ajustar(con, usuario()) is None,
                               siguiente=ex.siguiente(con, "factura", hoy.year) if ex.iniciado(con) else None,
                               referencia=ex.referencia)

    @app.post("/contabilidad/facturas/registro/libro")
    def contabilidad_facturas_registro_libro():
        try:
            anio = int(request.form.get("anio") or date.today().year)
        except ValueError:
            abort(404)
        carpeta = app.config.get("CARPETA_EXPORTACIONES")
        if not carpeta:
            flash("Este equipo no tiene carpeta de exportaciones (Configuración → Este equipo).", "error")
            return volver()
        ruta, ok = ejecutar(fx.libro_excel, con, anio, carpeta)
        if ok:
            return send_file(ruta, as_attachment=True, download_name=ruta.name)
        return volver()

    @app.post("/contabilidad/facturas/registro/<accion>")
    def contabilidad_facturas_expedir_ajustes(accion):
        if accion == "inicio":
            ejecutar(ex.fijar_inicio, con, request.form.get("serie"), request.form.get("numero", ""), usuario(),
                     ok="Primera factura del programa fijada." if request.form.get("serie") else "Inicio quitado.")
        elif accion == "extension":
            ejecutar(ex.cambiar_extension, con, request.form.get("activa") == "1", usuario(),
                     ok="Extensión de Chrome cambiada.")
        elif accion == "atraso":
            ejecutar(ex.resolver_atraso, con, request.form.get("serie", ""), usuario(),
                     ok="Dado por resuelto: este equipo vuelve a expedir.")
        else:
            abort(404)
        return volver()
