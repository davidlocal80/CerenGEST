"""Configuración → Calibración (P3, C7b) y Gestión → Planificación (P3, C7c)."""

from __future__ import annotations

from flask import render_template

from .. import bd
from .. import calibracion as cal
from .. import usuarios as us


def registrar(app, con, ejecutar, volver):
    @app.get("/calibracion")
    def calibracion_pantalla():
        sql_alcance, params = us.filtro_expedientes(con, bd.usuario_actual.get())
        filas = cal.por_expediente(con, sql_alcance, params)
        return render_template("calibracion.html", filas=filas, por_tipo=cal.agregado(filas, "tipo"),
                               por_categoria=cal.agregado(filas, "categoria"))

    # --- Planificación (C7c) --------------------------------------------------------------------
    from datetime import date

    from flask import request

    from .. import carga_trabajo as ct
    from .. import expedientes as exp
    from .. import personas
    from .. import planificacion as pl

    app.jinja_env.globals["PERSONAS_ESTUDIO"] = lambda: personas.del_estudio(con)
    AVISOS = {"retraso": "Retraso", "ajustado": "Ajustado", "ok": "OK", "sin_fin": "No acaba"}

    @app.get("/planificacion")
    def planificacion_pantalla():
        escala = request.args.get("escala") if request.args.get("escala") in pl.ESCALAS else "semanas"
        persona = request.args.get("persona") or ""
        provisionales = bool(request.args.get("provisionales"))
        sql_alcance, params = us.filtro_expedientes(con, bd.usuario_actual.get())
        plan = ct.plan(con, date.today(), provisionales=provisionales, sql_alcance=sql_alcance, params=params)
        columnas = pl.columnas(plan, escala)
        grupos = []
        for p in plan.personas:
            if persona and p.id != persona:
                continue
            cola = pl.cola(plan.encargos, p.id)
            secuenciales = [e for e in cola if not (e.paralelo and e.horas_semana)]
            grupos.append({"persona": p, "encargos": cola, "secuenciales": [e.id for e in secuenciales],
                           "carga": [pl.porcentaje(pl.carga_en(plan, p.id, c)) for c in columnas]})
        datos = {f["id"]: f for f in con.execute(
            "SELECT id, fecha_entrega_inicial, horas_faltan, horas_faltan_fecha, plan_paralelo FROM expedientes")}
        return render_template(
            "planificacion.html", plan=plan, columnas=columnas, grupos=grupos, escala=escala, escalas=pl.ESCALAS,
            persona=persona, provisionales=provisionales, editar=request.args.get("editar") or "",
            sin_responsable=[] if persona else plan.sin_responsable(), datos=datos, avisos=AVISOS,
            gente=personas.del_estudio(con), horas_en=pl.horas_en)

    @app.post("/planificacion/<id_expediente>")
    def planificacion_guardar(id_expediente):
        f = request.form
        datos = {k: f.get(k, "") for k in ("responsable_id", "fecha_entrega", "horas_faltan", "plan_no_antes",
                                           "plan_horas_semana") if k in f}
        datos["plan_paralelo"] = f.get("plan_paralelo") == "1"
        ejecutar(exp.cambiar_planificacion, con, id_expediente, ok="Planificación guardada.", **datos)
        return volver()

    @app.post("/planificacion/<id_expediente>/mover")
    def planificacion_mover(id_expediente):
        ejecutar(ct.mover, con, id_expediente, request.form.get("direccion", ""))
        return volver()

    @app.post("/planificacion/orden-automatico")
    def planificacion_orden_automatico():
        ejecutar(ct.quitar_orden, con, request.form.get("persona_id", ""),
                 ok="Vuelve el orden por fecha de entrega.")
        return volver()

    @app.post("/expedientes/<id_expediente>/plazo")
    def expediente_plazo(id_expediente):
        f = request.form
        ejecutar(exp.cambiar_planificacion, con, id_expediente, responsable_id=f.get("responsable_id", ""),
                 fecha_entrega=f.get("fecha_entrega", ""), ok="Guardado.")
        return volver()
