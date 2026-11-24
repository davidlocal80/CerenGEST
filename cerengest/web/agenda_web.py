"""P17: agenda y dietario (rutas). Módulo de permisos `agenda`."""

from __future__ import annotations

import calendar
from datetime import date, datetime, timedelta

from flask import abort, flash, redirect, render_template, request, url_for

from .. import agenda
from .. import agenda_anotaciones as an
from .. import agenda_cambios
from .. import agenda_google as gg
from .. import entidad
from .. import agenda_ics
from .. import calendario_fiscal as cf
from .. import bd
from .. import personas as personas_mod
from .. import usuarios as us
from . import seguridad

VISTAS = {"semana": "Semana", "semanas2": "2 semanas", "semanas4": "4 semanas", "mes": "Mes", "trimestre": "Trimestre",
          "anio": "Año", "lista": "Lista", "dia": "Día"}
HORAS_SEMANA = list(range(8, 20))           # filas de la vista de semana: de 8 a 20
MESES = ("enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre",
         "noviembre", "diciembre")
DIAS = ("lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo")


def _leer_fecha(texto: str | None, defecto: date) -> date:
    try:
        return date.fromisoformat(texto) if texto else defecto
    except ValueError:
        return defecto


def _dia_largo(d: date) -> str:
    return f"{DIAS[d.weekday()]} {d.day} de {MESES[d.month - 1]} de {d.year}"


def _semanas(lista, desde: date, hasta: date) -> list:
    """Semanas de la rejilla (lunes a domingo) con quién está ausente en cada una."""
    semanas = []
    d = desde
    while d <= hasta:
        semana = [d + timedelta(days=i) for i in range(7)]
        ausentes = []
        for ev in lista:
            if ev.clase == "ausencia" and ev.fecha <= semana[-1].isoformat() and ev.ultimo_dia >= d.isoformat()                     and ev.titulo not in ausentes:
                ausentes.append(ev.titulo)
        semanas.append((semana, ausentes))
        d += timedelta(days=7)
    return semanas


def registrar(app, con, ejecutar, volver, carpeta_exportaciones=None, enviador_google=None):
    def usuario():
        return bd.usuario_actual.get()

    def ctx():
        return agenda.contexto(con, usuario())

    def url_evento(ev: agenda.Evento) -> str | None:
        if ev.destino is None:
            return None
        endpoint, argumentos = ev.destino
        if ev.ocurrencia:
            argumentos = {**argumentos, "ocurrencia": ev.ocurrencia}
        return url_for(endpoint, **argumentos)

    def _expedientes_visibles():
        sql, params = us.filtro_expedientes(con, usuario())
        return con.execute("SELECT e.id, e.codigo, e.titulo FROM expedientes e WHERE e.estado IN ('presupuesto',"
                           " 'encargo')" + sql + " ORDER BY e.codigo DESC", params).fetchall()

    def bloque_inicio():
        """«Hoy y próximos 7 días» y avisos de la agenda, para Inicio."""
        u = usuario()
        if not u or not us.puede(con, u, "agenda"):
            return None
        hoy = date.today()
        c = agenda.contexto(con, u, hoy)
        proximos = agenda.eventos(con, hoy, hoy + timedelta(days=7), u, {"solo_mio": True}, ctx=c)
        return {"dias": {d: evs for d, evs in agenda.por_dia(proximos, hoy, hoy + timedelta(days=7)).items() if evs},
                "avisos": agenda.avisos(con, hoy, u)}

    def bloque_expediente(id_expediente):
        u = usuario()
        if not u or not us.puede(con, u, "agenda"):
            return None
        c = ctx()
        return {"eventos": an.proximas_de_expediente(con, id_expediente, c),
                "sin_fecha": agenda.hitos_sin_fecha(con, c, id_expediente)}

    app.jinja_env.globals.update(
        CLASES_AGENDA=agenda.CLASES, url_evento=url_evento, AGENDA_INICIO=bloque_inicio,
        AGENDA_EXPEDIENTE=bloque_expediente, dia_largo=_dia_largo)

    # --- Vistas ----------------------------------------------------------------------------------------

    @app.get("/agenda")
    def agenda_pantalla():
        u = usuario()
        c = ctx()
        filtros = agenda.preferencias(con, u)
        vista = request.args.get("vista") if request.args.get("vista") in VISTAS else filtros["vista"]
        ref = _leer_fecha(request.args.get("fecha"), c.hoy)
        comun = dict(vista=vista, VISTAS=VISTAS, ref=ref, hoy=c.hoy, filtros=filtros,
                     gente=personas_mod.del_estudio(con), expedientes=_expedientes_visibles(),
                     puede_editar=c.puede("agenda", 2), MESES=MESES, DIAS=DIAS)
        if vista in ("mes", "semanas2", "semanas4", "trimestre"):
            lunes_ref = ref - timedelta(days=ref.weekday())
            mes = None
            if vista == "mes":
                primero = ref.replace(day=1)
                ultimo = primero.replace(day=calendar.monthrange(ref.year, ref.month)[1])
                anterior, siguiente, mes = (primero - timedelta(days=1)).replace(day=1), ultimo + timedelta(days=1), primero
                titulo = f"{MESES[ref.month - 1].capitalize()} de {ref.year}"
            elif vista == "trimestre":
                t = (ref.month - 1) // 3
                primero = date(ref.year, 3 * t + 1, 1)
                ultimo = date(ref.year, 3 * t + 3, calendar.monthrange(ref.year, 3 * t + 3)[1])
                anterior, siguiente = (primero - timedelta(days=1)).replace(day=1), ultimo + timedelta(days=1)
                titulo = f"{t + 1}.º trimestre de {ref.year}"
            else:
                n = 2 if vista == "semanas2" else 4
                primero, ultimo = lunes_ref, lunes_ref + timedelta(days=7 * n - 1)
                anterior, siguiente = lunes_ref - timedelta(weeks=n), lunes_ref + timedelta(weeks=n)
                titulo = f"{n} semanas desde el {primero.day} de {MESES[primero.month - 1]}"
            desde = primero - timedelta(days=primero.weekday())
            hasta = ultimo + timedelta(days=6 - ultimo.weekday())
            lista = agenda.eventos(con, desde, hasta, u, filtros, ctx=c)
            return render_template("agenda_mes.html", semanas=_semanas(lista, desde, hasta),
                                   dias=agenda.por_dia(lista, desde, hasta), mes=mes, primero=primero, ultimo=ultimo,
                                   titulo=titulo, limite=2 if vista == "trimestre" else 4,
                                   anterior=anterior, siguiente=siguiente, sin_fecha=agenda.hitos_sin_fecha(con, c),
                                   **comun)
        if vista == "anio":
            desde, hasta = date(ref.year, 1, 1), date(ref.year, 12, 31)
            lista = agenda.eventos(con, desde, hasta, u, filtros, ctx=c)
            dias = agenda.por_dia(lista, desde, hasta)
            meses = []
            for m in range(1, 13):
                primero = date(ref.year, m, 1)
                ultimo = primero.replace(day=calendar.monthrange(ref.year, m)[1])
                inicio = primero - timedelta(days=primero.weekday())
                semanas = []
                d = inicio
                while d <= ultimo:
                    semanas.append([d + timedelta(days=i) for i in range(7)])
                    d += timedelta(days=7)
                meses.append((primero, semanas))
            return render_template("agenda_anio.html", meses=meses, dias=dias, anio=ref.year,
                                   anterior=date(ref.year - 1, 1, 1), siguiente=date(ref.year + 1, 1, 1), **comun)
        if vista == "semana":
            lunes = ref - timedelta(days=ref.weekday())
            domingo = lunes + timedelta(days=6)
            lista = agenda.eventos(con, lunes, domingo, u, filtros, ctx=c)
            dias = [lunes + timedelta(days=i) for i in range(7)]
            arriba = {d.isoformat(): [] for d in dias}
            por_hora = {h: {d.isoformat(): [] for d in dias} for h in HORAS_SEMANA}
            for ev in lista:
                for d in dias:
                    if not ev.cubre(d.isoformat()):
                        continue
                    if ev.hora_inicio and not ev.fecha_fin:
                        h = min(max(int(ev.hora_inicio[:2]), HORAS_SEMANA[0]), HORAS_SEMANA[-1])
                        por_hora[h][d.isoformat()].append(ev)
                    else:
                        arriba[d.isoformat()].append(ev)
            return render_template("agenda_semana.html", dias=dias, arriba=arriba, por_hora=por_hora,
                                   festivos={ev.fecha for ev in lista if ev.clase == "festivo"},
                                   anterior=lunes - timedelta(days=7), siguiente=lunes + timedelta(days=7), **comun)
        if vista == "lista":
            desde = _leer_fecha(request.args.get("desde"), ref)
            hasta = _leer_fecha(request.args.get("hasta"), desde + timedelta(days=30))
            if hasta < desde or (hasta - desde).days > 366:
                hasta = desde + timedelta(days=30)
            lista = agenda.eventos(con, desde, hasta, u, filtros, ctx=c)
            dias = [(date.fromisoformat(d), evs) for d, evs in agenda.por_dia(lista, desde, hasta).items() if evs]
            largo = (hasta - desde).days + 1
            comun["ref"] = desde
            return render_template("agenda_lista.html", dias=dias, desde=desde, hasta=hasta,
                                   anterior=desde - timedelta(days=largo), siguiente=hasta + timedelta(days=1),
                                   puede_exportar=carpeta_exportaciones is not None, plazo_ics=timedelta(days=90),
                                   **comun)
        d = agenda.dietario(con, ref, u)
        return render_template("agenda_dia.html", d=d, anterior=ref - timedelta(days=1),
                               siguiente=ref + timedelta(days=1), persona_propia=c.persona,
                               MOTIVOS_AUSENCIA=personas_mod.MOTIVOS_AUSENCIA, **comun)

    @app.post("/agenda/filtros")
    def agenda_filtros():
        f = request.form
        datos = {"persona": f.get("persona", ""), "expediente": f.get("expediente", ""),
                 "clases": f.getlist("clases"), "solo_mio": f.get("solo_mio") == "1",
                 "vista": f.get("vista", "mes")}
        if datos["expediente"] and not us.ve_expediente(con, usuario(), datos["expediente"]):
            datos["expediente"] = ""
        ejecutar(agenda.guardar_preferencias, con, usuario(), datos)
        return redirect(url_for("agenda_pantalla", vista=datos["vista"], fecha=f.get("fecha") or None))

    @app.post("/agenda/nota-del-dia")
    def agenda_nota_dia():
        ejecutar(agenda.guardar_nota_dia, con, usuario(), request.form.get("fecha", ""), request.form.get("texto", ""),
                 request.form.get("compartida") == "1", ok="Nota del día guardada.")
        return volver()

    # --- Anotaciones -----------------------------------------------------------------------------------

    def _vuelta(valor: str | None) -> str | None:
        return valor if valor and seguridad.mismo_origen(valor) else None

    @app.get("/agenda/anotacion/nueva")
    def agenda_anotacion_nueva():
        c = ctx()
        fecha = _leer_fecha(request.args.get("fecha"), c.hoy).isoformat()
        expediente = request.args.get("expediente") or ""
        propia = c.persona
        datos = {"fecha": fecha, "expediente_id": expediente, "clase": "reunion", "visibilidad": "estudio"}
        tercero = c.puede("clientes") and con.execute("SELECT id, nombre FROM terceros WHERE id = ?",
                                                      (request.args.get("tercero") or "",)).fetchone()
        if tercero:                      # P19: acción comercial desde la ficha del cliente
            datos.update(tercero_id=tercero["id"], tercero_nombre=tercero["nombre"], clase="llamada")
        return render_template("agenda_anotacion.html", a=None, datos=datos,
                               participantes=[propia] if propia else [], gente=personas_mod.del_estudio(con),
                               expedientes=_expedientes_visibles(), vuelta=_vuelta(request.referrer) or "",
                               ocurrencia=None, puede_cambiar=c.puede("agenda", 2), **_etiquetas())

    @app.get("/agenda/anotacion/<id_evento>")
    def agenda_anotacion(id_evento):
        c = ctx()
        fila = con.execute("SELECT * FROM agenda_eventos WHERE id = ?", (id_evento,)).fetchone()
        if fila is None or not agenda.puede_ver_anotacion(con, fila, c):
            abort(404)
        ocurrencia = request.args.get("ocurrencia") if fila["repeticion"] else None
        excepcion = con.execute("SELECT * FROM agenda_excepciones WHERE evento_id = ? AND fecha = ?",
                                (id_evento, ocurrencia or "")).fetchone()
        creador = us.obtener(con, fila["usuario_id"])
        datos = dict(fila)
        if fila["tercero_id"] and c.puede("clientes"):      # para que el buscador enseñe el nombre ya elegido
            nombre = con.execute("SELECT nombre FROM terceros WHERE id = ?", (fila["tercero_id"],)).fetchone()
            datos["tercero_nombre"] = nombre[0] if nombre else ""
        return render_template("agenda_anotacion.html", a=fila, datos=datos,
                               participantes=an.participantes(con, id_evento), gente=personas_mod.del_estudio(con),
                               expedientes=_expedientes_visibles(), vuelta=_vuelta(request.referrer) or "",
                               ocurrencia=ocurrencia, excepcion=excepcion, puede_cambiar=an.puede_cambiar(con, fila, c),
                               creador=creador["nombre"] if creador else fila["usuario_id"], **_etiquetas())

    def _etiquetas():
        return dict(VISIBILIDADES=an.VISIBILIDADES, REPETICIONES=an.REPETICIONES, ESTADOS_AGENDA=an.ESTADOS,
                    CLASES_PROPIAS=agenda.CLASES_PROPIAS)

    def _datos_formulario():
        f = request.form
        datos = {k: f.get(k, "") for k in ("titulo", "clase", "fecha", "fecha_fin", "hora_inicio", "hora_fin", "lugar",
                                           "nota", "expediente_id", "tercero_id", "con_quien", "visibilidad",
                                           "repeticion", "repite_hasta", "aviso_dias")}
        datos["participantes"] = f.getlist("participantes")
        return datos

    def _avisar(id_evento):
        for aviso in an.avisos_al_guardar(con, id_evento):
            flash(aviso, "importante")

    @app.post("/agenda/anotacion")
    def agenda_anotacion_crear():
        id_evento, ok = ejecutar(an.guardar, con, _datos_formulario(), ctx(), ok="Anotación guardada.")
        if not ok:
            return volver()
        _avisar(id_evento)
        destino = _vuelta(request.form.get("vuelta"))
        if destino:
            return redirect(destino)
        return redirect(url_for("agenda_pantalla", vista="dia", fecha=request.form.get("fecha")))

    @app.post("/agenda/anotacion/<id_evento>")
    def agenda_anotacion_guardar(id_evento):
        c = ctx()
        f = request.form
        accion = f.get("accion", "guardar")
        if accion == "guardar":
            _, ok = ejecutar(an.guardar, con, _datos_formulario(), c, id_evento, ok="Anotación guardada.")
            if ok:
                _avisar(id_evento)
        elif accion == "anular":
            ejecutar(an.anular, con, id_evento, c, ok="Anotación anulada (no se borra: queda en el historial).")
        elif accion == "reabrir":
            ejecutar(an.reabrir, con, id_evento, c, ok="Anotación pendiente otra vez.")
        elif accion == "hecha":
            nota, ok = ejecutar(an.marcar_hecha, con, id_evento, c, pasar_al_bloc=f.get("pasar_al_bloc") == "1",
                                ok="Marcada como hecha.")
            if ok and nota:
                flash("La nota ha pasado al bloc de notas del expediente.", "ok")
        elif accion == "cambiar_una_vez":
            ejecutar(an.cambiar_una_vez, con, id_evento, f.get("ocurrencia", ""), c, nueva_fecha=f.get("nueva_fecha"),
                     hora_inicio=f.get("nueva_hora_inicio"), hora_fin=f.get("nueva_hora_fin"), nota=f.get("nota_vez"),
                     ok="Cambiada solo esta vez.")
        elif accion == "anular_una_vez":
            ejecutar(an.anular_una_vez, con, id_evento, f.get("ocurrencia", ""), c, ok="Anulada solo esta vez.")
        else:
            abort(400)
        return volver()

    # --- Fechas de otro sitio y ausencias ---------------------------------------------------------------

    @app.post("/agenda/fecha")
    def agenda_cambiar_fecha():
        f = request.form
        avisos, ok = ejecutar(agenda_cambios.cambiar_fecha, con, ctx(), f.get("origen", ""), f.get("origen_id", ""),
                              f.get("fecha", ""), fecha_fin=f.get("fecha_fin"), quitar=f.get("quitar") == "1",
                              ok="Fecha cambiada en su sitio." if f.get("quitar") != "1" else "Ausencia quitada.")
        for aviso in (avisos or []) if ok else []:
            flash(aviso, "importante")
        return volver()

    @app.post("/agenda/ausencia")
    def agenda_ausencia():
        f = request.form
        avisos, ok = ejecutar(agenda_cambios.apuntar_ausencia, con, ctx(), f.get("persona_id", ""), f.get("desde", ""),
                              f.get("hasta", ""), f.get("motivo", ""), f.get("nota"), ok="Ausencia apuntada.")
        for aviso in (avisos or []) if ok else []:
            flash(aviso, "importante")
        return volver()

    # --- Salidas ---------------------------------------------------------------------------------------

    @app.post("/agenda/exportar")
    def agenda_exportar():
        if not carpeta_exportaciones:
            abort(404)
        hoy = date.today()
        desde = _leer_fecha(request.form.get("desde"), hoy)
        hasta = _leer_fecha(request.form.get("hasta"), desde + timedelta(days=90))
        if hasta < desde or (hasta - desde).days > 731:
            flash("Elige un intervalo de hasta dos años.", "error")
            return volver()
        destino = carpeta_exportaciones / f"agenda_{usuario()}_{datetime.now():%Y-%m-%d_%H%M%S}.ics"
        n, ok = ejecutar(agenda_ics.exportar, con, usuario(), desde, hasta, destino, agenda.preferencias(con, usuario()))
        if ok:
            flash(f"Exportados {n} eventos a {destino}. El archivo no va cifrado: guárdalo con cuidado.", "ok")
        return volver()

    # --- Calendario de impuestos (módulo impuestos) ------------------------------------------------------

    @app.route("/contabilidad/modelos/calendario/<int:anio>", methods=["GET", "POST"])
    def modelo_calendario(anio):
        if request.method == "POST":
            f = request.form
            filas = [{"modelo": m, "periodo": p, "fecha": fe, "domiciliacion": dm, "quitar": q == "1"}
                     for m, p, fe, dm, q in zip(f.getlist("modelo"), f.getlist("periodo"), f.getlist("fecha"),
                                                f.getlist("domiciliacion"), f.getlist("quitar_flag"))]
            if f.get("nuevo_modelo"):
                filas.append({"modelo": f.get("nuevo_modelo"), "periodo": f.get("nuevo_periodo", ""),
                              "fecha": f.get("nueva_fecha", "")})
            ejecutar(cf.guardar, con, anio, filas, ok=f"Calendario de impuestos de {anio} guardado.")
            return volver()
        return render_template("modelo_calendario.html", anio=anio, filas=cf.del_ejercicio(con, anio),
                               guardado=cf.guardado(con, anio), NOMBRES=cf.NOMBRES,
                               domiciliar=cf.domiciliaciones(con, anio),
                               PERIODOS=(*cf.TRIMESTRES, "0A"))

    # --- Google Calendar (David, 18/11/2026) ----------------------------------------------------------------------

    def _id_entidad():
        return entidad.info(con).id

    @app.get("/agenda/google")
    def agenda_google():
        u = usuario()
        return render_template("agenda_google.html", cliente=gg.cliente(), conectado=gg.conectado(_id_entidad(), u),
                               a=gg.ajustes(_id_entidad(), u), vuelta=url_for("agenda_google_vuelta", _external=True),
                               alcance=gg.ALCANCE, enlace=None)

    @app.post("/agenda/google/cliente")
    def agenda_google_cliente():
        ejecutar(gg.guardar_cliente, request.form.get("id_cliente", ""), request.form.get("secreto", ""),
                 ok="Cliente de Google guardado en el almacén de claves de este equipo.")
        return volver()

    @app.post("/agenda/google/conectar")
    def agenda_google_conectar():
        # La página enlaza a Google (un formulario no puede llevar a otra web: lo impide la política de seguridad).
        enlace, ok = ejecutar(gg.empezar, _id_entidad(), usuario(), url_for("agenda_google_vuelta", _external=True))
        if not ok:
            return volver()
        u = usuario()
        return render_template("agenda_google.html", cliente=gg.cliente(), conectado=gg.conectado(_id_entidad(), u),
                               a=gg.ajustes(_id_entidad(), u), vuelta=url_for("agenda_google_vuelta", _external=True),
                               alcance=gg.ALCANCE, enlace=enlace)

    @app.get("/agenda/google/vuelta")
    def agenda_google_vuelta():
        # Google vuelve aquí con el código; un GET no guarda nada: se termina con el botón (POST).
        return render_template("agenda_google_vuelta.html", estado=request.args.get("state", ""),
                               codigo=request.args.get("code", ""), error=request.args.get("error", ""))

    @app.post("/agenda/google/terminar")
    def agenda_google_terminar():
        _, ok = ejecutar(gg.terminar, _id_entidad(), usuario(), request.form.get("estado", ""),
                         request.form.get("codigo", ""), ok="Conectado: tu agenda irá al calendario «CerenGEST» de Google.")
        if ok:
            try:
                informe = gg.enviar(con, _id_entidad(), usuario())
                flash(f"Enviados a Google {informe.enviados} eventos.", "ok")
            except gg.ErrorGoogle as exc:
                flash(str(exc), "error")
        return redirect(url_for("agenda_google"))

    @app.post("/agenda/google/opciones")
    def agenda_google_opciones():
        f = request.form
        ejecutar(gg.cambiar_opciones, _id_entidad(), usuario(), enviar_sola=f.get("enviar_sola") == "1",
                 solo_mio=f.get("solo_mio") == "1", detalles=f.get("detalles") == "1", minutos=f.get("minutos", ""),
                 ok="Opciones guardadas: se aplican en el próximo envío.")
        return volver()

    @app.post("/agenda/google/enviar")
    def agenda_google_enviar():
        informe, ok = ejecutar(gg.enviar, con, _id_entidad(), usuario())
        if ok:
            flash(f"Google al día: {informe.enviados} enviados, {informe.quitados} quitados, {informe.iguales} sin "
                  "cambios.", "ok")
        return volver()

    @app.post("/agenda/google/desconectar")
    def agenda_google_desconectar():
        ejecutar(gg.desconectar, _id_entidad(), usuario(),
                 ok="Desconectado. El calendario «CerenGEST» sigue en tu Google: bórralo allí si ya no lo quieres.")
        return volver()

    @app.after_request
    def despertar_google(respuesta):
        # Tras un cambio en la agenda, el envío automático no espera a su próxima vuelta.
        if enviador_google is not None and request.method == "POST" and respuesta.status_code < 400:
            enviador_google.despertar()
        return respuesta
