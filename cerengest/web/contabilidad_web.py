"""Pantallas de contabilidad para no contables: resumen por bolsas, operaciones guiadas y movimientos."""

from __future__ import annotations

from datetime import date

from flask import abort, flash, redirect, render_template, request, url_for

from .. import operaciones as op
from ..terceros import DatoInvalido


def registrar(app, con, ejecutar, volver):
    app.jinja_env.globals.update(TIPOS_OPERACION=op.TIPOS, CLASES_BOLSA=op.CLASES)

    def grupos_de_tipos():
        grupos: dict[str, list] = {}
        for codigo, t in op.TIPOS.items():
            grupos.setdefault(t["grupo"], []).append((codigo, t))
        return grupos

    @app.get("/contabilidad")
    def contabilidad():
        hoy = date.today()
        trimestres = op.trimestres_recientes(hoy, 2)
        return render_template(
            "contabilidad.html", saldos=op.saldos(con, hoy.year), anio=hoy.year, grupos=grupos_de_tipos(),
            iva=[op.iva_trimestre(con, t) for t in trimestres], recientes=op.movimientos(con, limite=12),
            por_cobrar=op.pendientes(con, "factura_emitida"), por_pagar=op.pendientes(con, "gasto_factura"))

    def opciones_formulario(tipo):
        return {
            "bancos": op.bolsas(con, "banco"), "socios": op.bolsas(con, "socio"),
            "expedientes": con.execute("SELECT id, codigo, titulo, cliente_id FROM expedientes"
                                       " WHERE estado <> 'archivado' ORDER BY codigo DESC").fetchall(),
            "terceros": con.execute("SELECT id, nombre FROM terceros WHERE baja = 0 ORDER BY nombre COLLATE NOCASE").fetchall(),
            "facturas": op.pendientes(con, "factura_emitida"), "gastos": op.pendientes(con, "gasto_factura"),
            "trimestres": op.trimestres_recientes(date.today(), 6), "tipos_gasto": op.TIPOS_GASTO,
            "grupos_gasto": op.GRUPOS_GASTO,
        }

    @app.route("/contabilidad/operacion/<tipo>", methods=["GET", "POST"])
    def contabilidad_operacion(tipo):
        if tipo not in op.TIPOS:
            abort(404)
        t = op.TIPOS[tipo]
        if request.method == "GET":
            datos = {c.nombre: c.defecto for c in t["campos"]}
            datos["fecha"] = date.today().isoformat()
            if tipo.startswith("impuesto_"):
                datos["trimestre"] = op.trimestres_recientes(date.today(), 2)[1]
            datos.update({k: v for k, v in request.args.items() if k in datos})
            return render_template("operacion.html", tipo=tipo, t=t, datos=datos, plan=None, queda=None,
                                   **opciones_formulario(tipo))
        datos = {c.nombre: request.form.get(c.nombre, "").strip() for c in t["campos"]}
        if request.form.get("accion") == "apuntar":
            id_op, ok = ejecutar(op.apuntar, con, tipo, datos, ok=f"Apuntado: {t['nombre'].lower()}.")
            if ok:
                return redirect(request.form.get("_volver") or url_for("contabilidad"))
        plan, queda = None, None
        try:
            plan = op.preparar(con, tipo, datos)
            queda = op.asi_queda(con, plan.lineas)
        except (DatoInvalido, ValueError) as exc:
            flash(str(exc), "error")
        return render_template("operacion.html", tipo=tipo, t=t, datos=datos, plan=plan, queda=queda,
                               **opciones_formulario(tipo))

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

    @app.route("/contabilidad/bolsas", methods=["GET", "POST"])
    def contabilidad_bolsas():
        if request.method == "POST":
            accion = request.form.get("accion")
            if accion == "banco":
                ejecutar(op.nuevo_banco, con, request.form.get("nombre", ""), ok="Banco añadido.")
            elif accion == "socio":
                ejecutar(op.nuevo_socio, con, request.form.get("nombre", ""), ok="Socio añadido.")
            else:
                def guardar():
                    for b in op.bolsas(con, todas=True):
                        nombre = request.form.get(f"nombre:{b['codigo']}")
                        if nombre is not None:
                            op.cambiar_bolsa(con, b["codigo"], nombre=nombre,
                                             activa=bool(request.form.get(f"activa:{b['codigo']}")))
                ejecutar(guardar, ok="Cambios guardados.")
            return volver()
        return render_template("bolsas.html", lista=op.bolsas(con, todas=True))
