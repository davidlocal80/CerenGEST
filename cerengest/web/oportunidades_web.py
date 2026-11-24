"""P19: oportunidades (rutas). Módulo `honorarios` (endpoints «oportunidad…»), con el alcance por expediente de
quien mira. La lista de motivos de pérdida se edita en Datos del estudio (endpoints «estudio_motivos…»,
configuración)."""

from __future__ import annotations

from datetime import date

from flask import abort, render_template, request

from .. import bd, oportunidades
from .. import usuarios as us


def registrar(app, con, ejecutar, volver):

    def alcance():
        return us.filtro_expedientes(con, bd.usuario_actual.get())

    def de_expediente(id_expediente: str) -> dict | None:
        """Para el bloque del expediente: la oportunidad calculada (si está en presupuesto)."""
        sql, params = alcance()
        lista = oportunidades.lista(con, sql + " AND e.id = ?", [*params, id_expediente],
                                    usuario=bd.usuario_actual.get())
        return lista[0] if lista else None

    app.jinja_env.globals.update(
        OPORTUNIDAD_DE=de_expediente, PERDIDA_DE=lambda id_e: oportunidades.de_expediente(con, id_e),
        MOTIVOS_PERDIDA=lambda todos=False: oportunidades.motivos(con, todos),
        ETAPAS_OPORTUNIDAD=oportunidades.ETAPAS)

    @app.get("/oportunidades")
    def oportunidades_pantalla():
        hoy = date.today()
        sql, params = alcance()
        lista = oportunidades.lista(con, sql, params, hoy=hoy, usuario=bd.usuario_actual.get())
        columnas = {k: [o for o in lista if o["etapa"] == k] for k in oportunidades.ETAPAS}
        return render_template("oportunidades.html", columnas=columnas, r=oportunidades.resumen(lista, hoy),
                               dias_sin_contacto=oportunidades.DIAS_SIN_CONTACTO)

    @app.get("/oportunidades/perdidas")
    def oportunidades_perdidas():
        anio = request.args.get("anio") or ""
        if anio and not anio.isdigit():
            abort(404)
        sql, params = alcance()
        return render_template("oportunidades_perdidas.html",
                               d=oportunidades.perdidas(con, sql, params, int(anio) if anio else None),
                               agrupaciones=oportunidades.AGRUPACIONES)

    @app.post("/oportunidades/<id_expediente>")
    def oportunidad_guardar(id_expediente):
        f = request.form
        ejecutar(oportunidades.guardar, con, id_expediente, probabilidad=f.get("probabilidad"),
                 decision_prevista=f.get("decision_prevista"), etapa_fijada=f.get("etapa_fijada"),
                 ok="Oportunidad guardada.")
        return volver()

    @app.post("/oportunidades/<id_expediente>/perdida")
    def oportunidad_perdida(id_expediente):
        ejecutar(oportunidades.guardar_perdida, con, id_expediente, request.form.get("motivo_perdida"),
                 request.form.get("nota_perdida"), ok="Motivo de pérdida guardado.")
        return volver()

    # --- La lista de motivos (Datos del estudio) ---
    @app.post("/estudio/motivos-perdida")
    def estudio_motivos_perdida():
        f = request.form
        if (f.get("motivo_nuevo") or "").strip():
            ejecutar(oportunidades.crear_motivo, con, f["motivo_nuevo"], ok="Motivo añadido.")
            return volver()

        def guardar():
            for m in oportunidades.motivos(con, todos=True):
                if f"motivo_nombre:{m['codigo']}" in f:
                    oportunidades.cambiar_motivo(con, m["codigo"], nombre=f[f"motivo_nombre:{m['codigo']}"],
                                                 activo=bool(f.get(f"motivo_activo:{m['codigo']}")))

        ejecutar(guardar, ok="Motivos de pérdida guardados.")
        return volver()
