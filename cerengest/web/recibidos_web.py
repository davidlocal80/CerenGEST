"""Pantallas de la fase 6: facturas y tickets recibidos, gastos de la vivienda de los socios y rutas del equipo."""

from __future__ import annotations

import mimetypes
from datetime import date
from pathlib import Path

from flask import abort, flash, redirect, render_template, request, send_file, url_for

from .. import copias, bancos
from .. import contabilidad as cont
from .. import equipo
from .. import operaciones as op
from .. import recibidos as rec
from .. import lector_claude
from .. import recurrentes
from .. import version
from ..terceros import DatoInvalido
from . import sesion


# Archivos de la bandeja que se enseñan dentro de la página; el resto se descarga.
SE_VEN_EN_LINEA = frozenset({".pdf", ".jpg", ".jpeg", ".png", ".webp"})


def registrar(app, con, ejecutar, volver, carpeta_recibidos: Path | None):
    app.jinja_env.globals.update(TIPOS_RECIBIDO=rec.TIPOS, ESTADOS_RECIBIDO=rec.ESTADOS)

    def raiz() -> Path:
        if carpeta_recibidos is None:
            abort(404)
        return Path(carpeta_recibidos)

    def _ordenar():
        """Archiva por trimestres lo que toque. Es una ayuda: si falla, la bandeja se sigue viendo."""
        if carpeta_recibidos is None:
            return
        try:
            rec.ordenar_por_trimestre(con, Path(carpeta_recibidos))
        except Exception:
            pass

    _ordenar()   # al arrancar, no al pintar la bandeja (un GET no escribe)

    # --- Rutas de este equipo ---
    @app.route("/este-equipo", methods=["GET", "POST"])
    def este_equipo():
        if request.method == "POST":
            _, ok = ejecutar(equipo.guardar, {c: request.form.get(c, "") for c in equipo.CLAVES},
                             ok="Carpetas de este equipo guardadas. Cierra y vuelve a abrir CerenGEST para usarlas.")
            return redirect(url_for("este_equipo"))
        valores = equipo.leer()
        return render_template("este_equipo.html", rutas=equipo.RUTAS, valores=valores,
                               aviso_disco=copias.aviso_mismo_disco(valores["datos"], valores["copias"],
                                                                    valores["copias2"]),
                               avisos_carpetas=equipo.avisos(), programa=version.descripcion(),
                               configurado=equipo.configurado(), archivo=equipo.archivo(),
                               lector=lector_claude.config(), formas=lector_claude.FORMAS,
                               hay_clave=lector_claude.hay_clave(), claude_encontrado=lector_claude.ejecutable_claude(),
                               gasto=lector_claude.gasto_mes(con), minutos_inactividad=sesion.minutos_inactividad(),
                               exige_sesion=app.config.get("EXIGIR_SESION", True))

    @app.post("/este-equipo/lector")
    def este_equipo_lector():
        if request.form.get("accion") == "borrar_clave":
            ejecutar(lector_claude.borrar_clave, ok="Clave de la API borrada de este equipo.")
        else:
            ejecutar(lector_claude.guardar_config, request.form.get("forma", ""), request.form.get("claude", ""),
                     request.form.get("tope", ""), request.form.get("clave_api", ""), ok="Lector con Claude guardado.")
        return redirect(url_for("este_equipo"))

    # --- Bandeja de recibidos ---
    @app.get("/recibidos")
    def recibidos():
        estado = request.args.get("estado", "pendiente")
        return render_template("recibidos.html", lista=rec.lista(con, estado or None), estado=estado,
                               entrada=raiz() / "Entrada", faltan=recurrentes.faltan(con))

    @app.post("/recibidos/no-avisar")
    def recibidos_no_avisar():
        ejecutar(recurrentes.ignorar, con, request.form.get("clave", ""), request.form.get("periodo", ""),
                 ok="No se volverá a avisar de esa factura.")
        return redirect(url_for("recibidos"))

    @app.post("/recibidos/subir")
    def recibidos_subir():
        tipo = request.form.get("tipo", "factura")
        nuevos = 0
        for archivo in request.files.getlist("archivos"):
            if not archivo or not archivo.filename:
                continue
            _, ok = ejecutar(rec.anadir, con, raiz(), archivo.filename, archivo.read(), "subido", tipo)
            nuevos += ok
        if nuevos:
            flash(f"{nuevos} documento(s) añadidos a la bandeja.", "ok")
        return redirect(url_for("recibidos"))

    @app.post("/recibidos/recoger")
    def recibidos_recoger():
        r, ok = ejecutar(rec.recoger_entrada, con, raiz())
        _ordenar()
        if ok:
            texto = f"Recogidos {r['nuevos']} documento(s) de la carpeta de entrada."
            if r["repetidos"]:
                texto += f" {len(r['repetidos'])} ya estaban en la bandeja (movidos a Entrada/Repetidos)."
            if r["no_admitidos"]:
                texto += " No admitidos: " + ", ".join(r["no_admitidos"]) + "."
            flash(texto, "ok")
        return redirect(url_for("recibidos"))

    @app.get("/recibidos/<id_doc>/archivo")
    def recibido_archivo(id_doc):
        try:
            ruta = rec.archivo_de(raiz(), rec.obtener(con, id_doc))
        except DatoInvalido:
            abort(404)
        if not ruta.exists():
            abort(404)
        # En el visor solo PDF e imágenes; lo demás (XML, HEIC…) se descarga para que el navegador no lo interprete.
        en_linea = ruta.suffix.lower() in SE_VEN_EN_LINEA
        respuesta = send_file(ruta, mimetype=mimetypes.guess_type(ruta.name)[0] or "application/octet-stream",
                              as_attachment=not en_linea, download_name=ruta.name)
        respuesta.headers["Content-Security-Policy"] = "sandbox"
        return respuesta

    @app.route("/recibidos/<id_doc>", methods=["GET", "POST"])
    def recibido(id_doc):
        try:
            doc = rec.obtener(con, id_doc)
        except DatoInvalido:
            abort(404)
        if request.method == "POST":
            accion = request.form.get("accion")
            if accion == "tipo":
                tipo, _, socio = request.form.get("tipo", "").partition(":")    # «vivienda:socio_david»
                ejecutar(rec.cambiar_tipo, con, id_doc, tipo, socio or None)
                return redirect(url_for("recibido", id_doc=id_doc))
            if accion == "descartar":
                ejecutar(rec.descartar, con, id_doc, request.form.get("motivo", ""), ok="Documento descartado.")
                return redirect(url_for("recibidos"))
            if accion == "recuperar":
                ejecutar(rec.recuperar, con, id_doc, ok="Documento de nuevo por revisar.")
                return redirect(url_for("recibido", id_doc=id_doc))
            if accion == "releer":
                lectura, ok = ejecutar(rec.releer, con, raiz(), id_doc)
                if ok:
                    flash(f"Leído del {lectura['fuente']}." if lectura else "No se ha podido leer nada.",
                          "ok" if lectura else "error")
                return redirect(url_for("recibido", id_doc=id_doc))
            if accion == "claude":
                lectura, ok = ejecutar(rec.leer_con_claude, con, raiz(), id_doc)
                if ok:
                    flash("Leído con Claude: revisa los datos antes de validar.", "ok")
                return redirect(url_for("recibido", id_doc=id_doc))
            if accion == "alta_proveedor":
                id_t, ok = ejecutar(rec.alta_proveedor, con, request.form.get("nif", ""), request.form.get("nombre", ""),
                                    ok="Proveedor dado de alta.")
                return redirect(url_for("recibido", id_doc=id_doc, tercero=id_t) if ok else url_for("recibido", id_doc=id_doc))
            if accion == "vivienda":
                def anotar():
                    return rec.anotar_gasto_vivienda(con, request.form.get("socio", ""), request.form.get("fecha", ""),
                                                     request.form.get("concepto", ""), request.form.get("clase", ""),
                                                     cont.a_centimos(request.form.get("importe", "0") or "0"), id_doc,
                                                     raiz())
                _, ok = ejecutar(anotar, ok="Recibo anotado en los gastos de la vivienda.")
                return redirect(url_for("recibidos") if ok else url_for("recibido", id_doc=id_doc))
            campos = [c.nombre for c in op.TIPOS["gasto_factura"]["campos"]]
            datos = {c: request.form.get(c, "").strip() for c in campos}
            datos["lineas"] = ";".join(f"{b.strip()}:{p.strip()}" for b, p in
                                       zip(request.form.getlist("lineas_base"), request.form.getlist("lineas_pct"))
                                       if b.strip())
            if accion == "validar":
                id_op, ok = ejecutar(rec.validar, con, id_doc, datos, None, raiz(), ok="Gasto apuntado y documento validado.")
                movimiento = request.form.get("_movimiento") or None
                if ok and movimiento:      # se abrió desde un movimiento del banco: queda enlazado
                    ejecutar(bancos.apuntado_desde_formulario, con, movimiento, id_op, "documento", datos)
                    return redirect(url_for("bancos_pantalla"))
                if ok:
                    siguiente = con.execute("SELECT id FROM documentos_recibidos WHERE estado = 'pendiente'"
                                            " ORDER BY recibido LIMIT 1").fetchone()
                    return redirect(url_for("recibido", id_doc=siguiente[0]) if siguiente else url_for("recibidos"))
            leido = rec.propuesta(con, doc)
            datos.update({k: v for k, v in leido.items() if k.startswith("_") and k != "_proveedor_nuevo"})
            plan, queda = _previa(datos)
            return render_template("recibido.html", doc=doc, datos=datos, plan=plan, queda=queda,
                                   extranjero=rec.es_extranjero(con, datos),
                                   movimiento=request.form.get("_movimiento") or None, **_opciones())
        datos = rec.propuesta(con, doc, request.args.get("tercero") or None)
        if request.args.get("banco"):        # abierto desde un movimiento del banco: pagado desde ese banco
            datos["banco"] = request.args["banco"]
        return render_template("recibido.html", doc=doc, datos=datos, plan=None, queda=None,
                               extranjero=rec.es_extranjero(con, datos),
                               movimiento=request.args.get("movimiento") or None, **_opciones())

    @app.context_processor
    def _lector():
        return {"claude_no_disponible": lector_claude.disponible}

    def _previa(datos):
        tipo = "gasto_sin_factura" if datos.get("justificante") == "recibo" else "gasto_factura"
        try:
            plan = op.preparar(con, tipo, datos)
            return plan, op.asi_queda(con, plan.lineas)
        except (DatoInvalido, ValueError) as exc:
            flash(str(exc), "error")
            return None, None

    def _opciones():
        return {"bancos": op.bolsas(con, "banco"), "socios": op.bolsas(con, "socio"),
                "tipos_gasto": op.tipos_gasto(con), "grupos_gasto": op.GRUPOS_GASTO,
                "expedientes": con.execute("SELECT id, codigo, titulo FROM expedientes WHERE estado <> 'archivado'"
                                           " ORDER BY codigo DESC").fetchall(),
                "hoy": date.today().isoformat()}

    # --- Vivienda de los socios ---
    @app.route("/vivienda", methods=["GET", "POST"])
    def vivienda():
        hoy = date.today()
        if request.method == "POST":
            accion = request.form.get("accion")
            if accion == "afectar":
                ejecutar(rec.afectar_vivienda, con, request.form.get("socio", ""), request.form.get("m2_total", ""),
                         request.form.get("m2_afectos", ""), request.form.get("desde", ""),
                         request.form.get("notas", "").strip() or None, ok="Vivienda afecta guardada.")
            elif accion == "gasto":
                ejecutar(lambda: rec.anotar_gasto_vivienda(
                    con, request.form.get("socio", ""), request.form.get("fecha", ""), request.form.get("concepto", ""),
                    request.form.get("clase", ""), cont.a_centimos(request.form.get("importe", "0") or "0")),
                    ok="Recibo anotado.")
            elif accion == "anular":
                ejecutar(rec.anular_gasto_vivienda, con, request.form.get("gasto", ""), ok="Recibo anulado.")
            return redirect(url_for("vivienda", anio=request.form.get("anio") or hoy.year,
                                    socio=request.args.get("socio") or None))
        try:
            anio = int(request.args.get("anio") or hoy.year)
        except ValueError:
            abort(404)
        socios = {s["codigo"]: s["nombre"] for s in op.bolsas(con, "socio", todas=True)}
        socio = request.args.get("socio") or ""          # P7: abierta desde un socio del plan de cuentas
        if socio and socio not in socios:
            abort(404)
        de = (lambda filas: [f for f in filas if f["socio"] == socio]) if socio else list
        return render_template(
            "vivienda.html", anio=anio, anios=range(hoy.year, hoy.year - 6, -1), socios=socios, hoy=hoy.isoformat(),
            socio=socio,
            afectaciones=de(con.execute("SELECT * FROM viviendas_afectas ORDER BY socio, desde DESC").fetchall()),
            gastos=de(con.execute("SELECT * FROM gastos_vivienda WHERE estado = 'activo' AND substr(fecha, 1, 4) = ?"
                                  " ORDER BY fecha", (str(anio),)).fetchall()),
            resumen=de(rec.resumen_vivienda(con, anio)))
