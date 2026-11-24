"""Configuración → Personas del estudio (P3, C4): sustituye a «Técnicos» y a «Equipo y coste hora»."""

from __future__ import annotations

from datetime import date, timedelta

from flask import redirect, render_template, request, url_for

from .. import ausencias, personas


def registrar(app, con, ejecutar, volver):
    app.jinja_env.globals.update(MOTIVOS_AUSENCIA=personas.MOTIVOS_AUSENCIA)

    def _anio():
        try:
            return int(request.values.get("anio") or date.today().year)
        except ValueError:
            return date.today().year

    def _firma():
        return {k: request.form.get(k, "") for k in ("titulacion", "colegio", "num_colegiado", "nif")}

    @app.get("/personas")
    def personas_estudio():
        anio = _anio()
        hace_un_mes = (date.today() - timedelta(days=30)).isoformat()
        return render_template(
            "personas.html", anio=anio, equipo=personas.del_estudio(con),
            sin_enlazar=personas.tecnicos_sin_persona(con), externos=personas.colaboradores_externos(con),
            festivos=personas.festivos(con, anio), ausencias=personas.ausencias(con, desde=hace_un_mes),
            saldos=ausencias.saldos(con, anio))

    # Las direcciones antiguas llevan a la pantalla nueva.
    @app.get("/tecnicos")
    def tecnicos():
        return redirect(url_for("personas_estudio") + "#externos")

    @app.get("/equipo")
    def equipo_pantalla():
        return redirect(url_for("personas_estudio"))

    @app.post("/personas/nueva")
    def personas_nueva():
        f = request.form
        ejecutar(personas.crear, con, f.get("nombre", ""), rol=f.get("rol") or None,
                 horas_semana=f.get("horas_semana") or "40", firma=bool(f.get("firma")), **_firma(),
                 ok="Persona añadida.")
        return volver()

    @app.post("/personas/<id_persona>")
    def personas_guardar(id_persona):
        f = request.form
        ejecutar(personas.modificar, con, id_persona, rol=f.get("rol", ""), horas_semana=f.get("horas_semana"),
                 activo=bool(f.get("activo")), firma=bool(f.get("firma")), **_firma(), ok="Guardado.")
        return volver()

    @app.post("/personas/tecnico/<id_tecnico>/enlazar")
    def personas_enlazar(id_tecnico):
        ejecutar(personas.enlazar, con, id_tecnico, request.form.get("persona_id") or None, ok="Enlazado.")
        return volver()

    @app.post("/personas/colaborador")
    def personas_colaborador():
        f = request.form
        ejecutar(personas.crear_colaborador, con, f.get("nombre", ""), **_firma(), ok="Colaborador añadido.")
        return volver()

    @app.post("/personas/tecnico/<id_tecnico>/activo")
    def personas_tecnico_activo(id_tecnico):
        ejecutar(personas.cambiar_activo_tecnico, con, id_tecnico, request.form.get("activo") == "1",
                 ok="Guardado.")
        return volver()

    @app.post("/personas/festivos")
    def personas_festivo():
        ejecutar(personas.anadir_festivo, con, request.form.get("fecha", ""), request.form.get("nombre", ""),
                 ok="Festivo guardado.")
        return volver()

    @app.post("/personas/festivos/quitar")
    def personas_festivo_quitar():
        ejecutar(personas.quitar_festivo, con, request.form.get("fecha", ""), ok="Festivo quitado.")
        return volver()

    @app.post("/personas/festivos/copiar")
    def personas_festivos_copiar():
        anio = _anio()
        n, ok = ejecutar(personas.copiar_festivos, con, anio)
        if ok:
            from flask import flash

            flash(f"Copiados {n} festivos de {anio - 1}. Corrige los que cambian de fecha (Semana Santa…).", "ok")
        return volver()

    @app.post("/personas/ausencias")
    def personas_ausencia():
        f = request.form
        from .. import bd

        usuario = bd.usuario_actual.get()
        estado = ausencias.estado_al_apuntar(con, usuario)        # P18: con visto bueno, la de quien no es socio
        ejecutar(personas.anadir_ausencia, con, f.get("persona_id", ""), f.get("desde", ""), f.get("hasta", ""),
                 f.get("motivo", ""), f.get("nota"), estado=estado, pedida_por=usuario,
                 ok="Ausencia apuntada." if estado == "aprobada" else "Ausencia solicitada: falta el visto bueno de un socio.")
        return volver()

    @app.post("/personas/<id_persona>/vacaciones")
    def personas_vacaciones(id_persona):
        ejecutar(ausencias.guardar_dias, con, id_persona, request.form.get("dias_vacaciones", ""),
                 ok="Días de vacaciones guardados.")
        return volver()

    @app.post("/personas/ausencias/<id_ausencia>/quitar")
    def personas_ausencia_quitar(id_ausencia):
        ejecutar(personas.quitar_ausencia, con, id_ausencia, ok="Ausencia quitada.")
        return volver()
