"""Pantallas de contabilidad para no contables: resumen por bolsas, operaciones guiadas y movimientos."""

from __future__ import annotations

from datetime import date

from flask import abort, flash, jsonify, redirect, render_template, request, url_for

from .. import aeat_extension as aeat
from .. import bd
from .. import usuarios as us
from .. import ejercicios as ej
from .. import facturas as fac
from .. import informes_contables as inf
from .. import libros
from .. import operaciones as op
from .. import plan_cuentas
from .. import proformas as pf
from ..documentos import MESES
from ..terceros import DatoInvalido


def registrar(app, con, ejecutar, volver):
    aeat.asegurar_clave(con)   # al arrancar, no al pintar una pantalla (un GET no escribe)

    def nombre_tercero(id_t):
        if not id_t:
            return ""
        f = con.execute("SELECT nombre FROM terceros WHERE id = ?", (id_t,)).fetchone()
        return f[0] if f else ""

    from .. import persona, recibidos

    from .. import bancos
    from .. import internacional as intl

    app.jinja_env.globals.update(TIPOS_OPERACION=op.TIPOS, CLASES_BOLSA=op.CLASES, nombre_tercero=nombre_tercero,
                                 JUSTIFICANTES=recibidos.JUSTIFICANTES, TIPOS_A_PAGAR=op.TIPOS_A_PAGAR,
                                 CASILLAS_303=op.CASILLAS_303, REGIMENES_IVA=intl.REGIMENES,
                                 TIPOS_CON_OPCIONES=op.TIPOS_CON_OPCIONES,
                                 abrir_mas_opciones=lambda tipo, datos: op.abrir_mas_opciones(con, tipo, datos))

    @app.context_processor
    def tipos_de_esta_entidad():
        # P15: los tipos de operación que se ofrecen dependen de si la entidad es la comunidad o una persona
        return {"TIPOS_OPERACION": persona.tipos_operacion(con)}

    def grupos_de_tipos(fuera=()):
        """Las operaciones que se ofrecen, por grupos; las internacionales tienen su propia pantalla."""
        grupos: dict[str, list] = {}
        for codigo, t in persona.tipos_operacion(con).items():     # P15: según sea la comunidad o una persona
            if t.get("pantalla") != "internacional" and codigo not in fuera:
                grupos.setdefault(t["grupo"], []).append((codigo, t))
        return grupos

    @app.get("/contabilidad")
    def contabilidad():
        # P27: «Operaciones». Las habituales a la vista y las demás en «Más operaciones»; el resumen de las cuentas
        # está en Paneles (`contabilidad_resumen`).
        tipos = persona.tipos_operacion(con)
        habituales = persona.habituales(con)
        return render_template("contabilidad.html", habituales=[(c, tipos[c]) for c in habituales],
                               grupos=grupos_de_tipos(fuera=habituales), recientes=op.movimientos(con, limite=12))

    @app.get("/contabilidad/resumen")
    def contabilidad_resumen():
        hoy = date.today()
        try:
            anio = int(request.args.get("anio") or hoy.year)
        except ValueError:
            abort(404)
        trimestres = op.trimestres_recientes(hoy, 2)
        return render_template(
            "contabilidad_resumen.html", saldos=op.saldos(con, anio), anio=anio,
            anios=range(hoy.year, hoy.year - 6, -1),
            iva=[op.iva_trimestre(con, t) for t in trimestres], recientes=op.movimientos(con, limite=12),
            por_cobrar=op.pendientes(con, "factura_emitida"), por_pagar=op.pendientes(con, "gasto_factura"),
            cobros_esperados=_cobros_esperados(hoy),
            resultado=inf.resultado_mensual(con, anio, hoy), meses=MESES,
            balance=inf.balance(con, inf.fecha_balance(anio, hoy)))

    def _cobros_esperados(hoy):
        from .. import hitos

        return hitos.cobros_esperados(con, hoy)

    def opciones_formulario(tipo):
        return {
            "bancos": op.bolsas(con, "banco"), "socios": op.bolsas(con, "socio"),
            "expedientes": con.execute("SELECT id, codigo, titulo, cliente_id FROM expedientes"
                                       " WHERE estado <> 'archivado' ORDER BY codigo DESC").fetchall(),
            "facturas": op.pendientes(con, "factura_emitida"), "gastos": op.pendientes(con, "gasto_factura"),
            "trimestres": op.trimestres_recientes(date.today(), 6), "tipos_gasto": op.tipos_gasto(con),
            "grupos_gasto": op.GRUPOS_GASTO, "proformas": pf.pendientes(con),
            "importaciones": intl.importaciones_sin_despacho(con) if tipo == "despacho_aduana" else [],
            # P7: facturas y gastos que se pueden rectificar, préstamos vivos y bienes en uso
            "facturas_todas": _operaciones_de(("factura_emitida",)) if tipo == "rectificativa_emitida" else [],
            "gastos_todos": _operaciones_de(("gasto_factura",)) if tipo == "rectificativa_recibida" else [],
            "prestamos": op.prestamos_vivos(con) if tipo == "prestamo_cuota" else [],
            "facturas_a_favor": op.facturas_a_favor(con) if tipo.endswith("saldo_favor") else [],
            # P13: personas con ficha de personal y nóminas sin pagar
            "empleados": con.execute("SELECT e.id, e.clase, p.nombre FROM empleados e JOIN personas_equipo p"
                                     " ON p.id = e.persona_id ORDER BY p.nombre").fetchall() if tipo == "nomina" else [],
            "nominas_pendientes": op.pendientes(con, "nomina") if tipo == "pago_nomina" else [],
            "bienes_activos": [b for b in op.bienes(con) if b["estado"] == "activo"] if tipo == "venta_bien" else [],
            # P15: categorías de la economía personal
            "categorias_gasto": _categorias("gasto") if tipo == "gasto_personal" else [],
            "categorias_ingreso": _categorias("ingreso") if tipo == "ingreso_personal" else [],
        }

    def _categorias(sentido):
        from .. import economia

        return economia.categorias(con, sentido)

    def _operaciones_de(tipos):
        return con.execute(
            f"""SELECT o.*, t.nombre AS tercero FROM operaciones o LEFT JOIN terceros t ON t.id = o.tercero_id
                WHERE o.estado = 'activa' AND o.tipo IN ({', '.join('?' for _ in tipos)})
                ORDER BY o.fecha DESC LIMIT 300""", tipos).fetchall()

    @app.route("/contabilidad/operacion/<tipo>", methods=["GET", "POST"])
    def contabilidad_operacion(tipo):
        tipos = persona.tipos_operacion(con)
        # P24: la misma pantalla como «economia_apuntar» (módulo economía), solo con los tipos de casa: así se apunta
        # en una entidad sin contabilidad
        de_casa = request.endpoint == "economia_apuntar"
        if tipo not in tipos or (de_casa and tipo not in persona.tipos_de_casa(con)):
            abort(404)
        t = tipos[tipo]
        if request.method == "GET":
            datos = {c.nombre: c.defecto for c in t["campos"]}
            datos["fecha"] = date.today().isoformat()
            if tipo.startswith("impuesto_"):
                datos["trimestre"] = op.trimestres_recientes(date.today(), 2)[1]
            from .. import expedicion as ex

            if tipo == "factura_emitida":
                datos["numero"] = "" if ex.iniciado(con) else op.siguiente_factura(con)
            if tipo == "rectificativa_emitida":
                datos["numero"] = "" if ex.iniciado(con) else op.siguiente_factura(con, serie="R")
            if tipo in ("factura_emitida", "rectificativa_emitida") and ex.iniciado(con):
                flash("Las facturas de las series F y R las expide CerenGEST (Facturas emitidas). Aquí se apuntan "
                      "solo las expedidas fuera, con otra serie.", "importante")
                if request.args.get("proforma"):
                    try:
                        datos.update(pf.datos_factura(con, request.args["proforma"]))
                    except DatoInvalido as exc:
                        flash(str(exc), "error")
            documento = request.args.get("documento") or None
            if documento and tipo in op.TIPOS_INTERNACIONALES:
                datos.update(_desde_documento(documento, t))
            datos.update({k: v for k, v in request.args.items() if k in datos})
            return render_template("operacion.html", tipo=tipo, t=t, datos=datos, plan=None, queda=None,
                                   documento=documento, movimiento=_movimiento(request.args.get("movimiento")),
                                   entre=request.args.get("entre"), **opciones_formulario(tipo))
        datos = {c.nombre: request.form.get(c.nombre, "").strip() for c in t["campos"]}
        for c in t["campos"]:
            if c.clase == "lineas_iva":
                # varios tipos de IVA: filas base / % del formulario → «base:pct;base:pct»
                pares = zip(request.form.getlist(f"{c.nombre}_base"), request.form.getlist(f"{c.nombre}_pct"))
                datos[c.nombre] = ";".join(f"{b.strip()}:{p.strip()}" for b, p in pares if b.strip())
        if request.form.get("accion") == "apuntar":
            documento = request.form.get("_documento") or None
            movimiento = request.form.get("_movimiento") or None
            if documento:      # viene de la bandeja de recibidos: el documento queda validado y enlazado
                id_op, ok = ejecutar(recibidos.validar_como, con, documento, tipo, datos, None,
                                     app.config.get("CARPETA_RECIBIDOS"),
                                     ok=f"Apuntado: {t['nombre'].lower()}. Documento validado.")
            else:
                id_op, ok = ejecutar(op.apuntar, con, tipo, datos, ok=f"Apuntado: {t['nombre'].lower()}.")
            if ok:                  # P18: factura de un proveedor con subcontrato en ese expediente
                from .. import subcontratos

                try:
                    for aviso in subcontratos.al_apuntar(con, id_op):
                        flash(aviso, "importante")
                except DatoInvalido as exc:      # el gasto ya está apuntado: solo no se ha podido ligar
                    flash(f"No se ha ligado a su subcontrato: {exc}", "importante")
            entre = request.form.get("_entre") or None
            if ok and entre:        # P24: viene de la bandeja de movimientos de la otra entidad
                from .. import movimientos_entre

                ejecutar(movimientos_entre.confirmar_con, con, entre, id_op)
                return redirect(url_for("bancos_otra_entidad"))
            if ok and movimiento:   # viene de un movimiento del banco: se enlaza y se aprende la regla
                ejecutar(bancos.apuntado_desde_formulario, con, movimiento, id_op, tipo, datos)
                return redirect(url_for("bancos_pantalla"))
            if ok:
                if documento:
                    return redirect(url_for("recibidos"))
                destino = request.form.get("_volver") or ""
                if not destino.startswith("/") or destino.startswith("//"):
                    destino = url_for("economia_movimientos" if de_casa else t.get("pantalla") or "contabilidad")
                return redirect(destino)
        plan, queda = None, None
        try:
            plan = op.preparar(con, tipo, datos)
            queda = op.asi_queda(con, plan.lineas)
        except (DatoInvalido, ValueError) as exc:
            flash(str(exc), "error")
        return render_template("operacion.html", tipo=tipo, t=t, datos=datos, plan=plan, queda=queda,
                               documento=request.form.get("_documento") or None, entre=request.form.get("_entre"),
                               movimiento=_movimiento(request.form.get("_movimiento")), **opciones_formulario(tipo))

    app.add_url_rule("/economia/apuntar/<tipo>", "economia_apuntar", contabilidad_operacion, methods=["GET", "POST"])

    def _movimiento(id_m):
        if not id_m:
            return None
        try:
            return bancos.obtener(con, id_m)
        except DatoInvalido:
            return None

    def _desde_documento(id_doc, t) -> dict:
        """Lo leído del documento de la bandeja que encaja en el formulario (fecha, número, proveedor...)."""
        try:
            prop = recibidos.propuesta(con, recibidos.obtener(con, id_doc))
        except DatoInvalido:
            return {}
        nombres = {c.nombre for c in t["campos"]}
        datos = {k: v for k, v in prop.items() if k in nombres and k not in ("iva_pct", "tipo_gasto", "grupo", "banco")}
        if "base" in nombres and prop.get("total") and not prop.get("iva_pct", "").strip("0"):
            datos["base"] = prop["total"]          # factura sin IVA: el total es la base
        return datos

    @app.post("/contabilidad/operaciones/<id_op>/deshacer")
    def contabilidad_deshacer(id_op):
        ejecutar(op.deshacer, con, id_op, request.form.get("motivo", "").strip(),
                 ok="Operación deshecha: se ha apuntado la inversa. Ahora puedes apuntarla bien.")
        return volver()

    @app.get("/contabilidad/movimientos")
    def contabilidad_movimientos():
        f = {k: request.args.get(k, "").strip() for k in ("bolsa", "expediente", "desde", "hasta")}
        try:
            filas = op.movimientos(con, bolsa=f["bolsa"] or None, expediente_id=f["expediente"] or None,
                                   desde=f["desde"] or None, hasta=f["hasta"] or None)
        except DatoInvalido as exc:
            flash(str(exc), "error")
            filas = []
        bolsa = next((b for b in op.bolsas(con, todas=True) if b["codigo"] == f["bolsa"]), None)
        return render_template(
            "movimientos.html", filas=filas, f=f, bolsa=bolsa, bolsas=op.bolsas(con),
            expedientes=con.execute("SELECT id, codigo, titulo FROM expedientes ORDER BY codigo DESC").fetchall())

    # --- Libros para la asesoría (P7) ---
    @app.get("/contabilidad/libros")
    def contabilidad_libros():
        hoy = date.today()
        try:
            anio = int(request.args.get("anio") or hoy.year)
        except ValueError:
            abort(404)
        desde = request.args.get("desde") or f"{anio}-01-01"
        hasta = request.args.get("hasta") or f"{anio}-12-31"
        try:
            date.fromisoformat(desde), date.fromisoformat(hasta)
        except ValueError:
            abort(404)
        cuenta = (request.args.get("cuenta") or "").strip()
        return render_template(
            "libros.html", anio=anio, desde=desde, hasta=hasta, cuenta=cuenta,
            mayor=libros.mayor(con, cuenta, desde, hasta) if cuenta else None,
            sumas=libros.sumas_y_saldos(con, desde, hasta),
            cuentas=con.execute("SELECT codigo, nombre FROM cuentas ORDER BY codigo").fetchall(),
            puede_exportar=app.config.get("CARPETA_EXPORTACIONES") is not None,
            anios=range(hoy.year, hoy.year - 6, -1))

    @app.post("/contabilidad/libros/exportar")
    def contabilidad_libros_exportar():
        carpeta = app.config.get("CARPETA_EXPORTACIONES")
        if not carpeta:
            abort(404)
        destino, ok = ejecutar(libros.exportar, con, carpeta, int(request.form.get("anio") or date.today().year))
        if ok:
            flash(f"Libros exportados a {destino}.", "ok")
        return volver()

    @app.post("/contabilidad/libros/bolsas")
    def contabilidad_libros_bolsas():
        carpeta = app.config.get("CARPETA_EXPORTACIONES")
        if not carpeta:
            abort(404)
        from .. import entidad

        destino, ok = ejecutar(libros.exportar_bolsas, con, carpeta, int(request.form.get("anio") or date.today().year),
                               entidad.info(con).id)
        if ok:
            flash(f"Bolsas exportadas a {destino} (el mismo archivo cada vez, para enlazarlo desde otro Excel).", "ok")
        return volver()

    # --- Cobros pendientes, reclamaciones y por facturar (P10) ---
    @app.route("/contabilidad/cobros", methods=["GET", "POST"])
    def contabilidad_cobros():
        from .. import cobros

        if request.method == "POST":
            ejecutar(cobros.guardar_plantilla, con, request.form.get("nivel", ""), request.form.get("asunto", ""),
                     request.form.get("cuerpo", ""), ok="Plantilla guardada.")
            return volver()
        return render_template("cobros.html", d=cobros.deuda(con), TRAMOS=cobros.TRAMOS, NIVELES=cobros.NIVELES,
                               plantillas={n: cobros.plantilla(con, n) for n in cobros.NIVELES},
                               HUECOS=cobros.HUECOS, por_facturar=cobros.por_facturar(con))

    @app.post("/contabilidad/cobros/reclamar")
    def contabilidad_cobros_reclamar():
        from flask import Response

        from .. import cobros

        if request.form.get("como") == "outlook":
            # P8: el borrador va directamente a Outlook clásico (nunca se envía).
            def a_outlook():
                from email import message_from_bytes, policy

                from .. import correo, outlook
                from ..bd import transaccion

                disponible, motivo = outlook.disponible()
                if not disponible:
                    raise DatoInvalido(motivo + " Usa «Descargar .eml».")
                id_r, _, contenido = cobros.preparar_reclamacion(con, request.form.get("factura", ""),
                                                                 request.form.get("nivel") or None,
                                                                 request.form.get("nota"))
                m = message_from_bytes(contenido, policy=policy.default)
                try:
                    correo.borrador(str(m["To"] or ""), str(m["Subject"] or ""), m.get_content())
                except DatoInvalido:
                    with transaccion(con):          # sin borrador no hay reclamación que anotar
                        con.execute("DELETE FROM reclamaciones WHERE id = ?", (id_r,))
                    raise

            ejecutar(a_outlook, ok="Reclamación en los borradores de Outlook: revísala y envíala tú.")
            return volver()
        res, ok = ejecutar(cobros.preparar_reclamacion, con, request.form.get("factura", ""),
                           request.form.get("nivel") or None, request.form.get("nota"))
        if not ok:
            return volver()
        _, nombre, contenido = res
        return Response(contenido, mimetype="message/rfc822", headers={
            "Content-Disposition": f'attachment; filename="{nombre}"', "Content-Security-Policy": "sandbox"})

    # --- Previsión de tesorería e impuestos (P11) ---
    @app.route("/contabilidad/prevision", methods=["GET", "POST"])
    def contabilidad_prevision():
        from .. import tesoreria

        if request.method == "POST":
            ejecutar(tesoreria.guardar_ajustes, con, request.form.get("colchon"), request.form.get("retiradas"),
                     ok="Ajustes guardados.")
            return volver()
        hoy = date.today()
        probable = None
        usuario = bd.usuario_actual.get()
        if us.puede(con, usuario, "honorarios"):        # P19: sale de los presupuestos, que son de los honorarios
            from .. import oportunidades

            filtro, params = us.filtro_expedientes(con, usuario)
            probable = oportunidades.probable_por_meses(con, filtro, params, hoy=hoy, usuario=usuario)
        return render_template("prevision.html", p=tesoreria.prevision(con, hoy),
                               impuestos=tesoreria.impuestos(con, hoy), socios=tesoreria.provision_socios(con, hoy),
                               colchon_escrito=tesoreria.ajuste(con, "colchon_cent"), probable=probable)

    # --- Presupuesto anual (P11) ---
    @app.route("/contabilidad/presupuesto", methods=["GET", "POST"])
    def contabilidad_presupuesto():
        from .. import presupuesto_anual as pa

        hoy = date.today()
        try:
            anio = int(request.values.get("anio") or hoy.year)
        except ValueError:
            abort(404)
        if request.method == "POST":
            if request.form.get("accion") == "proponer":
                ejecutar(pa.proponer, con, anio, ok=f"Propuesto con lo real de {anio - 1}.")
            else:
                ejecutar(pa.guardar, con, anio, {k.split(":", 1)[1]: v for k, v in request.form.items()
                                                 if k.startswith("importe:")}, ok="Presupuesto guardado.")
            return volver()
        return render_template("presupuesto_anual.html", r=pa.informe(con, anio, hoy), anio=anio,
                               anios=range(hoy.year + 1, hoy.year - 5, -1))

    # --- Pagos a proveedores por transferencia (P11) ---
    @app.route("/contabilidad/pagos", methods=["GET", "POST"])
    def contabilidad_pagos():
        from .. import remesas

        carpeta = app.config.get("CARPETA_EXPORTACIONES")
        if request.method == "POST":
            if request.form.get("accion") == "anular":
                ejecutar(remesas.anular_remesa, con, request.form.get("remesa", ""),
                         ok="Remesa anulada: sus gastos vuelven a estar disponibles.")
            else:
                if not carpeta:
                    abort(404)
                res, ok = ejecutar(remesas.crear_remesa_pagos, con, request.form.getlist("gasto"),
                                   request.form.get("fecha_pago", ""), request.form.get("banco", ""), carpeta)
                if ok:
                    flash(f"Transferencias preparadas: {res[1]}. Súbelo a la banca electrónica.", "ok")
            return volver()
        return render_template("pagos.html", pagables=remesas.pagables(con), bancos=remesas.bancos_con_iban(con),
                               remesas=remesas.lista(con, "pago"), puede_preparar=carpeta is not None,
                               hoy=date.today().isoformat())

    @app.get("/contabilidad/pagos/<id_r>/lista")
    def contabilidad_pagos_lista(id_r):
        from .. import remesas

        r = con.execute("SELECT r.*, b.nombre AS nombre_banco, b.iban AS iban_banco FROM remesas r"
                        " LEFT JOIN bolsas b ON b.codigo = r.banco WHERE r.id = ? AND r.clase = 'pago'",
                        (id_r,)).fetchone() or abort(404)
        return render_template("pagos_lista.html", r=r, lineas=remesas.lineas_para_imprimir(con, id_r))

    # --- Remesas de cobro por domiciliación (P7, tarea 10) ---
    @app.route("/contabilidad/remesas", methods=["GET", "POST"])
    def contabilidad_remesas():
        from .. import remesas

        carpeta = app.config.get("CARPETA_EXPORTACIONES")
        if request.method == "POST":
            if request.form.get("accion") == "anular":
                ejecutar(remesas.anular_remesa, con, request.form.get("remesa", ""),
                         ok="Remesa anulada: sus facturas vuelven a estar disponibles.")
            else:
                if not carpeta:
                    abort(404)
                res, ok = ejecutar(remesas.crear_remesa, con, request.form.getlist("factura"),
                                   request.form.get("fecha_cargo", ""), request.form.get("banco", ""), carpeta)
                if ok:
                    flash(f"Remesa preparada: {res[1]}. Súbela a la banca electrónica (adeudos SEPA básicos).", "ok")
            return volver()
        return render_template("remesas.html", cobrables=remesas.cobrables(con), bancos=remesas.bancos_con_iban(con),
                               remesas=remesas.lista(con), puede_preparar=carpeta is not None,
                               manana=date.fromordinal(date.today().toordinal() + 1).isoformat())

    @app.route("/contabilidad/bolsas", methods=["GET", "POST"])
    @app.route("/configuracion/plan-de-cuentas", methods=["GET", "POST"])
    def contabilidad_bolsas():
        """Plan de cuentas (P7): bancos y caja, socios y el resto de cuentas por grupos."""
        if request.method == "POST":
            accion = request.form.get("accion")
            if accion == "banco":
                ejecutar(op.nuevo_banco, con, request.form.get("nombre", ""), ok="Banco añadido.")
            elif accion == "socio":
                ejecutar(op.nuevo_socio, con, request.form.get("nombre", ""), request.form.get("participacion", ""),
                         ok="Socio añadido.")
            elif accion == "subcuenta":
                codigo, ok = ejecutar(plan_cuentas.alta_subcuenta, con, request.form.get("padre", ""),
                                      request.form.get("nombre_subcuenta", ""), ok="Subcuenta añadida.")
                if not ok:
                    return _pantalla_plan()
            elif accion == "cuentas":
                cambios = {k.split(":", 1)[1]: (v, bool(request.form.get("activa_cuenta:" + k.split(":", 1)[1])))
                           for k, v in request.form.items() if k.startswith("cuenta:")}
                ejecutar(plan_cuentas.guardar, con, cambios, ok="Cuentas guardadas.")
            else:
                def guardar():
                    for b in op.bolsas(con, todas=True):
                        nombre = request.form.get(f"nombre:{b['codigo']}")
                        if nombre is not None:
                            op.cambiar_bolsa(con, b["codigo"], nombre=nombre,
                                             activa=bool(request.form.get(f"activa:{b['codigo']}")),
                                             participacion=request.form.get(f"participacion:{b['codigo']}"),
                                             nif=request.form.get(f"nif:{b['codigo']}"),
                                             nombre_fiscal=request.form.get(f"nombre_fiscal:{b['codigo']}"),
                                             domicilio=request.form.get(f"domicilio:{b['codigo']}"),
                                             cp=request.form.get(f"cp:{b['codigo']}"))
                ejecutar(guardar, ok="Cambios guardados.")
            return volver()
        return _pantalla_plan()

    def _pantalla_plan():
        return render_template("bolsas.html", lista=op.bolsas(con, todas=True), participaciones=op.participaciones(con),
                               grupos=plan_cuentas.cuentas_por_grupos(con), PGC=plan_cuentas.pgc(),
                               GRUPOS_PGC=plan_cuentas.GRUPOS)

    @app.get("/contabilidad/iva")
    def contabilidad_iva():
        hoy = date.today()
        try:
            anio = int(request.args.get("anio") or hoy.year)
        except ValueError:
            abort(404)
        libro = request.args.get("libro", "")
        filas = op.libro_registro(con, "repercutido" if libro == "emitidas" else "soportado",
                                  f"{anio}-01-01", f"{anio}-12-31") if libro in ("emitidas", "recibidas") else None
        return render_template("iva.html", r=op.resumen_anual_iva(con, anio), anio=anio, libro=libro, filas=filas,
                               anios=range(hoy.year, hoy.year - 6, -1))

    @app.route("/contabilidad/bienes", methods=["GET", "POST"])
    def contabilidad_bienes():
        hoy = date.today()
        try:
            anio = int(request.values.get("anio") or (hoy.year if hoy.month > 1 else hoy.year - 1))
        except ValueError:
            abort(404)
        if request.method == "POST":
            accion = request.form.get("accion")
            id_b = request.form.get("bien", "")
            if accion == "amortizar":
                ejecutar(op.apuntar_amortizaciones, con, anio, ok=f"Amortizaciones de {anio} apuntadas.")
            elif accion == "baja":
                ejecutar(op.baja_bien, con, id_b, request.form.get("fecha", ""), ok="Bien dado de baja.")
            elif accion == "guardar":
                ejecutar(op.cambiar_bien, con, id_b, nombre=request.form.get("nombre"),
                         fecha_alta=request.form.get("fecha_alta"), pct_anual=request.form.get("pct_anual"),
                         escaso_valor=bool(request.form.get("escaso_valor")), ok="Bien guardado.")
            return redirect(url_for("contabilidad_bienes", anio=anio))
        plan = op.plan_amortizacion(con, anio)
        return render_template("bienes.html", lista=op.bienes(con), plan=plan, anio=anio,
                               queda=op.asi_queda(con, plan["lineas"]) if plan["lineas"] else [],
                               anios=range(hoy.year, hoy.year - 6, -1), CLASES_BIEN=op.CLASES_BIEN)

    @app.route("/contabilidad/cierre", methods=["GET", "POST"])
    def contabilidad_cierre():
        hoy = date.today()
        lista = ej.anios(con, hoy)
        try:
            anio = int(request.values.get("anio") or next(
                (a["anio"] for a in reversed(lista) if a["estado"] == "abierto"), hoy.year))
        except ValueError:
            abort(404)
        if request.method == "POST":
            accion = request.form.get("accion")
            if accion == "cerrar":
                p = ej.preparar_cierre(con, anio, hoy)
                if p["avisos"] and not request.form.get("revisado"):
                    flash("Marca «He revisado los avisos» para cerrar el ejercicio.", "error")
                else:
                    ejecutar(ej.cerrar, con, anio, ok=f"Ejercicio {anio} cerrado.")
            elif accion == "reabrir":
                ejecutar(ej.reabrir, con, anio, request.form.get("motivo", ""),
                         ok=f"Ejercicio {anio} reabierto: se han deshecho los asientos del cierre.")
            return redirect(url_for("contabilidad_cierre", anio=anio))
        actual = next((a for a in lista if a["anio"] == anio), {"anio": anio, "estado": ej.estado(con, anio)})
        p = ej.preparar_cierre(con, anio, hoy) if actual["estado"] == "abierto" else None
        return render_template(
            "cierre.html", lista=lista, anio=anio, actual=actual, p=p, historial=ej.historial(con),
            queda_reg=op.asi_queda(con, p["regularizacion"]) if p and p["regularizacion"] else [],
            queda_rep=op.asi_queda(con, p["lineas_reparto"]) if p and p["lineas_reparto"] else [],
            cierre=ej.resumen_cierre(con, anio) if actual["estado"] == "cerrado" else None)

    @app.route("/contabilidad/facturas", methods=["GET", "POST"])
    def contabilidad_facturas():
        hoy = date.today()
        if request.method == "POST" and request.form.get("accion") == "nueva_clave":
            aeat.nueva_clave(con)
            flash("Clave de la extensión cambiada: ponla en la extensión.", "ok")
            return redirect(url_for("contabilidad_facturas"))
        try:
            anio = int(request.args.get("anio") or hoy.year)
        except ValueError:
            abort(404)
        expedientes = con.execute("SELECT id, codigo, titulo FROM expedientes WHERE estado IN ('encargo', 'presupuesto')"
                                  " ORDER BY codigo DESC").fetchall()
        from .. import documentos as docs_mod

        url_verifactu = docs_mod.datos_estudio(con).get("url_verifactu") or docs_mod.URL_VERIFACTU
        from .. import expedicion as ex
        from .. import facturas_expedidas as fx

        return render_template("facturas.html", r=fac.resumen(con, anio), anio=anio, expedientes=expedientes,
                               url_verifactu=url_verifactu,
                               anios=range(hoy.year, hoy.year - 6, -1), clave_extension=aeat.clave(con),
                               ajustes=ex.ajustes(con), iniciado=ex.iniciado(con),
                               extension=ex.extension_permitida(con), avisos_expedidas=fx.avisos(con),
                               puede_expedir=ex.puede_expedir(con, bd.usuario_actual.get()) is None)

    # --- Facturae para administraciones (P14): cambio de formato de una factura ya emitida en la AEAT ---

    def _carpetas_facturae():
        return app.config.get("CARPETA_EXPEDIENTES"), app.config.get("CARPETA_EXPORTACIONES")

    @app.route("/contabilidad/facturas/<id_op>/facturae", methods=["GET", "POST"])
    def contabilidad_facturas_facturae(id_op):
        from .. import facturae

        try:
            factura = facturae.revisar(con, id_op)
        except DatoInvalido:
            abort(404)
        if request.method == "POST" and request.form.get("accion") == "seguimiento":
            ejecutar(facturae.anotar_seguimiento, con, id_op, request.form.get("estado", ""),
                     request.form.get("fecha_subida"), request.form.get("registro"), request.form.get("csv"),
                     request.form.get("nota"), ok="Seguimiento en FACe anotado.")
            return volver()
        if request.method == "POST" and factura["expedida"]:          # P23: expedida aquí, es el original
            ejecutar(facturae.generar_original, con, id_op, *_carpetas_facturae(),
                     ok="Facturae generado junto al documento de la factura. Falta firmarlo y subirlo a FACe.")
            return volver()
        if request.method == "POST":
            pdf = request.files.get("pdf")
            ejecutar(facturae.generar, con, id_op, pdf.read() if pdf and pdf.filename else b"",
                     *_carpetas_facturae(),
                     ok="Facturae generado y guardado junto al PDF de la AEAT. Falta firmarlo y subirlo a FACe.")
            return volver()
        anotado = facturae.registro(con, id_op)
        carpeta = None
        if anotado is not None:
            try:
                carpeta = facturae.carpeta_de(con, factura, *_carpetas_facturae())
            except DatoInvalido:
                carpeta = None
        return render_template("facturae.html", f=factura, anotado=anotado, carpeta=carpeta,
                               hay_archivo=bool(carpeta and (carpeta / anotado["archivo"]).exists()))

    @app.get("/contabilidad/facturas/<id_op>/facturae/archivo")
    def contabilidad_facturas_facturae_archivo(id_op):
        """Descarga del Facturae generado (sin firmar) o, con `?cual=pdf`, del PDF de la AEAT guardado a su lado."""
        from flask import send_file

        from .. import facturae, rutas

        anotado = facturae.registro(con, id_op)
        if anotado is None:
            abort(404)
        cual = "pdf" if request.args.get("cual") == "pdf" else "archivo"
        try:
            carpeta = facturae.carpeta_de(con, facturae.revisar(con, id_op), *_carpetas_facturae())
            ruta = rutas.dentro_de(carpeta, rutas.nombre_simple(anotado[cual], {".pdf"} if cual == "pdf" else {".xml"}))
        except DatoInvalido:
            abort(404)
        if not ruta.exists():
            abort(404)
        respuesta = send_file(ruta, mimetype="application/pdf" if cual == "pdf" else "application/xml",
                              as_attachment=True, download_name=ruta.name)
        respuesta.headers["Content-Security-Policy"] = "sandbox"
        return respuesta

    @app.get("/proformas/nueva")
    def proforma_elegir():
        id_e = request.args.get("expediente") or ""
        if not con.execute("SELECT 1 FROM expedientes WHERE id = ?", (id_e,)).fetchone():
            flash("Elige el expediente de la proforma.", "error")
            return redirect(url_for("contabilidad_facturas"))
        return redirect(url_for("proforma_nueva", id_expediente=id_e))

    # --- API para la extensión de Chrome (solo lectura, con la clave de este equipo) ---
    conexiones = aeat.Conexiones()

    def _clave_ok():
        acertada = aeat.clave_valida(con, request.headers.get("X-CerenGEST-Clave"))
        conexiones.anotar(acertada)       # en memoria: «Extensión de Chrome» enseña si conecta
        return acertada

    @app.get("/contabilidad/facturas/extension")
    def contabilidad_facturas_extension():
        """Facturas emitidas → Extensión: cómo instalarla paso a paso y si conecta (P16)."""
        carpeta = aeat.carpeta()
        return render_template("extension.html", carpeta=carpeta, hay_carpeta=(carpeta / "manifest.json").exists(),
                               clave_extension=aeat.clave(con), estado=conexiones.estado(),
                               cuando=conexiones.cuando())

    @app.post("/contabilidad/facturas/extension/clave")
    def contabilidad_facturas_extension_clave():
        ejecutar(aeat.nueva_clave, con, ok="Clave de la extensión cambiada: ponla en la extensión.")
        return redirect(url_for("contabilidad_facturas_extension"))

    def _extension_apagada():
        """P23: desde la primera factura del programa, la extensión no recibe datos (salvo que se encienda en el
        Registro de facturación): el número que propondría sería de los que numera CerenGEST."""
        from .. import expedicion as ex

        if ex.extension_permitida(con):
            return None
        return jsonify({"error": "CerenGEST ya expide las facturas: expídela desde Facturas emitidas."}), 409

    @app.get("/api/aeat/proformas")
    def api_aeat_proformas():
        if not _clave_ok():
            return jsonify({"error": "Clave de la extensión incorrecta."}), 401
        if _extension_apagada():
            return _extension_apagada()
        return jsonify({"entidad": con.execute("SELECT valor FROM metadatos WHERE clave = 'nombre'").fetchone()[0],
                        "proformas": aeat.lista(con)})

    @app.get("/api/aeat/proformas/<id_proforma>")
    def api_aeat_proforma(id_proforma):
        if not _clave_ok():
            return jsonify({"error": "Clave de la extensión incorrecta."}), 401
        if _extension_apagada():
            return _extension_apagada()
        try:
            return jsonify(aeat.ficha(con, id_proforma))
        except DatoInvalido as exc:
            return jsonify({"error": str(exc)}), 400
