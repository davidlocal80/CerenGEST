"""P18: ausencias con visto bueno y saldo de vacaciones (rutas).

- «Gestión → Agenda → Ausencias y vacaciones» (`agenda_ausencias`, módulo agenda): lo pendiente de visto bueno, las del año y
  el saldo de vacaciones. Quien no es socio ve las suyas. P26: es el único sitio de las ausencias (Personas del
  estudio solo enlaza): apuntar o pedir (cada uno las suyas; los socios, las de cualquiera; con la misma ruta que la
  agenda), quitar y los días de vacaciones de cada persona (los cambia un socio). Un socio puede ver solo las de una
  persona (`?persona=`).
- Aprobar o rechazar (`agenda_ausencia_resolver`) y los días de vacaciones (`agenda_ausencias_vacaciones`): solo
  socios (`permisos.SOLO_SOCIOS`).
- El interruptor, en Datos del estudio (`estudio_ausencias`): solo socios.
"""

from __future__ import annotations

from datetime import date

from flask import render_template, request

from .. import ausencias, bd, personas
from .. import usuarios as us


def registrar(app, con, ejecutar, volver):

    def persona_propia(usuario):
        return us.persona_id_de(con, usuario)

    def bloque_inicio():
        """Avisos de Inicio: al socio, lo pendiente de visto bueno; a cada uno, lo suyo resuelto hace poco."""
        usuario = bd.usuario_actual.get()
        if not usuario or not us.puede(con, usuario, "agenda"):
            return None
        socio = us.es_socio(con, usuario)
        propia = persona_propia(usuario)
        return {"pendientes": len(ausencias.pendientes(con)) if socio else 0,
                "resueltas": ausencias.resueltas_recientes(con, propia) if propia else []}

    app.jinja_env.globals.update(AUSENCIAS_INICIO=bloque_inicio, ESTADOS_AUSENCIA=ausencias.ESTADOS,
                                 VISTO_BUENO_AUSENCIAS=lambda: ausencias.visto_bueno_activo(con))

    @app.get("/agenda/ausencias")
    def agenda_ausencias():
        usuario = bd.usuario_actual.get()
        socio = us.es_socio(con, usuario)
        propia = persona_propia(usuario)
        try:
            anio = int(request.args.get("anio") or date.today().year)
        except ValueError:
            anio = date.today().year
        gente = [g for g in personas.del_estudio(con) if g["activo"]]
        if socio:
            solo = request.args.get("persona") or None
            if solo and solo not in {g["id"] for g in personas.del_estudio(con)}:
                solo = None
        else:
            solo = propia or "-"
        return render_template(
            "ausencias.html", anio=anio, socio=socio, persona_propia=propia, filtro=solo if socio else None,
            visto_bueno=ausencias.visto_bueno_activo(con),
            pendientes=ausencias.pendientes(con, solo), lista=ausencias.del_anio(con, anio, solo),
            saldos=ausencias.saldos(con, anio, persona_id=solo), gente=gente,
            puede_apuntar=us.puede(con, usuario, "agenda", 2) and bool(socio or propia),
            hoy=date.today().isoformat())

    @app.post("/agenda/ausencias/<id_persona>/vacaciones")
    def agenda_ausencias_vacaciones(id_persona):
        """P26: los días de vacaciones que le tocan a una persona (antes en Personas del estudio). Solo socios."""
        ejecutar(ausencias.guardar_dias, con, id_persona, request.form.get("dias_vacaciones", ""),
                 ok="Días de vacaciones guardados.")
        return volver()

    @app.post("/agenda/ausencia/<id_ausencia>/resolver")
    def agenda_ausencia_resolver(id_ausencia):
        f = request.form
        aprobar = f.get("accion") == "aprobar"
        ejecutar(ausencias.resolver, con, id_ausencia, aprobar, f.get("nota"),
                 ok="Ausencia aprobada: ya cuenta en la planificación." if aprobar else "Ausencia rechazada.")
        return volver()

    @app.post("/estudio/ausencias")
    def estudio_ausencias():
        activo = request.form.get("visto_bueno") == "1"
        ejecutar(ausencias.guardar_visto_bueno, con, activo,
                 ok="Desde ahora, las ausencias de quien no es socio necesitan el visto bueno de un socio." if activo
                 else "Las ausencias valen desde que se apuntan, sin visto bueno.")
        return volver()
