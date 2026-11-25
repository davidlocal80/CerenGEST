"""Pantallas de P13: personal (solo socios) y protección de datos. El registro de jornada está en jornada_web.
P13B: tablas de nóminas, cálculo de la nómina del mes, recibo de salarios y fichero CRA."""

from __future__ import annotations

from datetime import date

from flask import abort, flash, redirect, render_template, request, url_for

from .. import ausencias
from .. import nominas_calculo as nc
from .. import nominas_cantidades as nq
from .. import nominas_documentos as nd
from .. import nominas_precios as np_
from .. import nominas_tablas as nt
from .. import operaciones as op
from .. import personal as pers
from .. import proteccion_datos as rgpd
from ..terceros import DatoInvalido


def registrar(app, con, ejecutar, volver):
    def _carpeta(clave):
        carpeta = app.config.get(clave)
        if not carpeta:
            abort(404)
        return carpeta

    # --- Personal ---
    @app.route("/personal", methods=["GET", "POST"])
    def personal_pantalla():
        mes = request.args.get("mes") or date.today().strftime("%Y-%m")
        if request.method == "POST":
            if request.form.get("accion") == "cra":
                ruta, ok = ejecutar(nd.cra, con, request.form.get("mes", ""), _carpeta("CARPETA_EXPORTACIONES"))
                if ok:
                    flash(f"Fichero CRA: {ruta}. Se importa en SILTRA, que lo valida y lo envía.", "ok")
                return volver()
            id_e, ok = ejecutar(pers.guardar, con, request.form.get("persona", ""), request.form.to_dict(),
                                ok="Ficha de personal creada.")
            return redirect(url_for("personal_ficha", id_e=id_e)) if ok else volver()
        con_ficha = {e["persona_id"] for e in pers.empleados(con)}
        personas = [p for p in con.execute("SELECT id, nombre FROM personas_equipo WHERE activo = 1 ORDER BY nombre")
                    if p["id"] not in con_ficha]
        return render_template("personal.html", lista=pers.empleados(con), personas=personas, mes=mes,
                               becarios=pers.dias_del_mes(con, mes), CLASES=pers.CLASES, hoy=date.today().isoformat())

    @app.route("/personal/<id_e>", methods=["GET", "POST"])
    def personal_ficha(id_e):
        try:
            e = pers.obtener(con, id_e)
        except DatoInvalido:
            abort(404)
        hoy = date.today()
        mes = request.args.get("mes") or hoy.strftime("%Y-%m")
        try:
            anio = int(request.args.get("anio") or hoy.year)
        except ValueError:
            abort(404)
        if request.method == "POST":
            accion = request.form.get("accion")
            if accion == "ficha":
                ejecutar(pers.guardar, con, e["persona_id"], request.form.to_dict(), id_e, ok="Ficha guardada.")
            elif accion == "145":
                ejecutar(pers.guardar_145, con, id_e, request.form.to_dict(), ok="Datos para la retención guardados.")
            elif accion == "recibo":
                ruta, ok = ejecutar(nd.recibo, con, request.form.get("nomina", ""), _carpeta("CARPETA_EXPORTACIONES"))
                if ok:
                    flash(f"Recibo de salarios: {ruta} (el PDF se saca con Word).", "ok")
            elif accion == "dias":
                ejecutar(pers.guardar_dias, con, id_e, request.form.get("mes", ""), request.form.get("dias"),
                         ok="Días de prácticas guardados.")
            elif accion == "coste":
                ejecutar(pers.aplicar_coste_real, con, id_e, int(request.form.get("anio") or hoy.year),
                         ok="Coste de sus nóminas puesto en la calculadora (coste hora).")
            elif accion == "contrato":
                archivo = request.files.get("contrato")
                if archivo is None or not archivo.filename:
                    flash("Elige el archivo del contrato.", "error")
                else:
                    ejecutar(pers.guardar_contrato, con, id_e, _carpeta("CARPETA_PERSONAL"), archivo.filename,
                             archivo.read(), ok="Contrato guardado en la carpeta de personal.")
            return volver()
        ficha = con.execute("SELECT ficha_jornada FROM personas_equipo WHERE id = ?", (e["persona_id"],)).fetchone()[0]
        propuesta = pers.propuesta_convenio(con, e["convenio_id"], e["nivel"], e["jornada_horas_semana"],
                                            bool(e["por_dias"]))
        mejora = nc.mejora_sobre_convenio(con, e, propuesta["anio"]) if propuesta else None
        saldo = ausencias.saldo(con, e["persona_id"], anio) if e["persona_id"] else None     # P26: para leer
        return render_template("personal_ficha.html", e=e, mes=mes, anio=anio, ficha_jornada=ficha, saldo=saldo,
                               nominas=pers.nominas(con, id_e), coste=pers.coste_real(con, id_e, anio),
                               CLASES=pers.CLASES, SITUACIONES=pers.SITUACIONES, CONTRATOS=pers.CONTRATOS,
                               CONVENIO=pers.CONVENIO, convenios=_convenios_para_la_ficha(hoy.year),
                               propuesta=propuesta, mejora=mejora, GRUPOS=nt.GRUPOS_COTIZACION,
                               OTRA=pers.OTRA_CATEGORIA,
                               d145=nc.datos_145(e), DISCAPACIDADES=pers.DISCAPACIDADES, EXTRAS=nc.EXTRAS)

    def _convenios_para_la_ficha(anio: int) -> list[dict]:
        """Cada convenio con la tabla de este año (o la más cercana) y, por nivel, lo que propone a jornada completa:
        lo que lee `static/personal_ficha.js` para rehacer la propuesta al cambiar el nivel o las horas."""
        salida = []
        for c in nt.convenios(con):
            tabla = nt.anio_de_tabla(con, c["id"], anio)
            if tabla is None:
                continue
            niveles = []
            for n in nt.niveles(con, c["id"], tabla):
                try:
                    p = nc.salario_convenio(con, c["id"], n["nivel"], tabla)
                except DatoInvalido:
                    continue
                niveles.append({"nivel": n["nivel"], "etiqueta": n["descripcion"] or n["nivel"], **p})
            salida.append({"id": c["id"], "nombre": c["nombre"], "anio": tabla, "otro_anio": tabla != anio,
                            "niveles": niveles})
        return salida

    @app.route("/personal/<id_e>/nomina", methods=["GET", "POST"])
    def personal_nomina(id_e):
        """El cálculo se ve con GET (no escribe nada); se apunta con POST, recalculado con los mismos datos."""
        import calendar

        try:
            e = pers.obtener(con, id_e)
        except DatoInvalido:
            abort(404)
        fuente = request.form if request.method == "POST" else request.args
        mes = fuente.get("mes") or date.today().strftime("%Y-%m")
        entradas = {k: fuente.get(k, "") for k in ("dias_sin_sueldo", "dias_trabajados", *nc.EXTRAS, *nq.CAMPOS)}
        calculo, ok = ejecutar(nc.calcular, con, id_e, mes, entradas)
        if not ok:
            return redirect(url_for("personal_ficha", id_e=id_e, mes=mes))
        if request.method == "POST":
            fin = f"{mes}-{calendar.monthrange(int(mes[:4]), int(mes[5:]))[1]:02d}"
            _, ok = ejecutar(op.apuntar, con, "nomina", {"fecha": fin, "empleado": id_e, "mes": mes, "calculo": calculo},
                             ok=f"Nómina de {mes} apuntada (asiento, 111 y 190). El recibo, en la lista de nóminas.")
            return redirect(url_for("personal_ficha", id_e=id_e)) if ok else volver()
        # P26: lo que se ha usado (con los días de teletrabajo propuestos) y la propuesta de horas extra del registro
        usadas = {**{k: v for k, v in entradas.items() if v}, **calculo["entradas"]}
        de_mas = nq.horas_de_mas(con, e, mes)
        usar_de_mas = None
        if de_mas and de_mas["horas"] and de_mas["horas"] != nq.leer_cantidad(entradas, "horas_extra_h"):
            usar_de_mas = url_for("personal_nomina", id_e=id_e, **{**usadas, "mes": mes,
                                                                    "horas_extra_h": nq.formato.numero(de_mas["horas"])})
        return render_template("personal_nomina.html", e=e, c=calculo, mes=mes, entradas=usadas, EXTRAS=nc.EXTRAS,
                               CANTIDADES=nq.CANTIDADES, A_MANO=nq.A_MANO, de_mas=de_mas, usar_de_mas=usar_de_mas,
                               TOPE=nq.TOPE_HORAS_EXTRA,
                               hay_a_mano=any(usadas.get(f"a_mano_{k}") for k in nq.A_MANO))

    app.jinja_env.globals.update(KM_ESTUDIO=lambda: nq.km_estudio(con))

    @app.post("/estudio/km-nominas")
    def estudio_km_nominas():
        """P26: el precio del kilómetro del estudio (Datos del estudio), para las nóminas sin precio del convenio."""
        ejecutar(nq.guardar_km_estudio, con, request.form.get("km_estudio", ""), ok="Precio del kilómetro guardado.")
        return volver()

    # --- Tablas de nóminas (P13B) ---
    @app.route("/personal/tablas", methods=["GET", "POST"])
    def personal_tablas():
        hoy = date.today()
        if request.method == "POST":
            f = request.form
            accion = f.get("accion")
            try:
                anio = int(f.get("anio") or 0)
                a = int(f.get("a") or 0)
            except ValueError:
                abort(400)
            if accion == "parametro":
                ejecutar(nt.guardar_parametro, con, anio, f.get("clave", ""), f.get("valor", ""), f.get("fuente"),
                         f.get("estado", "vigente"), ok="Guardado.")
            elif accion == "fijos":
                for clave in nt.FIJOS:
                    _, ok = ejecutar(nt.guardar_parametro, con, 0, clave, f.get(clave, ""), None, "vigente")
                    if not ok:
                        break
                else:
                    flash("Datos de la Seguridad Social del estudio guardados.", "ok")
            elif accion == "copiar_parametros":
                n, ok = ejecutar(nt.copiar_parametros, con, anio, a)
                if ok:
                    flash(f"{n} datos copiados de {anio} a {a}, marcados «a revisar».", "ok")
            elif accion == "convenio":
                ejecutar(nt.guardar_convenio, con, f.get("convenio", ""), f.to_dict(), ok="Convenio guardado.")
            elif accion == "nivel":
                ejecutar(nt.guardar_nivel, con, f.get("convenio", ""), anio, f.to_dict(), ok="Nivel guardado.")
            elif accion == "precio":
                ejecutar(np_.guardar, con, f.get("convenio", ""), anio, f.get("clave", ""), f.get("nivel"),
                         f.get("valor"), f.get("fuente"), f.get("estado"), ok="Precio guardado.")
            elif accion == "copiar_anio":
                n, ok = ejecutar(nt.copiar_anio, con, f.get("convenio", ""), anio, a)
                if ok:
                    flash(f"{n} niveles copiados de {anio} a {a}, marcados «a revisar».", "ok")
            elif accion == "cargar":
                n, ok = ejecutar(nt.cargar_referencia, con)
                if ok:
                    flash(f"{n} datos nuevos cargados (lo ya cambiado aquí no se toca).", "ok")
            return volver()
        anios = nt.anios(con) or [hoy.year]
        try:
            anio = int(request.args.get("anio") or (hoy.year if hoy.year in anios else anios[0]))
        except ValueError:
            abort(404)
        id_c = request.args.get("convenio") or ""
        convenio = con.execute("SELECT * FROM convenios WHERE id = ?", (id_c,)).fetchone() if id_c else None
        return render_template("personal_tablas.html", anio=anio, anios=anios, parametros=nt.parametros(con, anio),
                               fijos={k: nt.fijo(con, k) for k in nt.FIJOS}, FIJOS=nt.FIJOS,
                               convenios=nt.convenios(con), convenio=convenio,
                               niveles=nt.niveles(con, id_c, anio) if convenio else [],
                               anios_convenio=nt.anios_convenio(con, id_c) if convenio else [],
                               precios=np_.para_pantalla(con, id_c, anio) if convenio else [],
                               CLAVES_PRECIO=np_.CLAVES,
                               ESTADOS=nt.ESTADOS, COLUMNAS=nt.COLUMNAS, ETIQUETAS=nt.ETIQUETAS_COLUMNAS,
                               GRUPOS=nt.GRUPOS_COTIZACION, categorias_de=nt.categorias_de,
                               revisar=nt.por_revisar(con))

    # --- Protección de datos ---
    @app.route("/configuracion/proteccion-datos", methods=["GET", "POST"])
    def proteccion_datos():
        if request.method == "POST":
            if request.form.get("accion") == "registro":
                destino, ok = ejecutar(rgpd.registro_actividades, con, _carpeta("CARPETA_EXPORTACIONES"))
                if ok:
                    flash(f"Registro de actividades de tratamiento: {destino}.", "ok")
            else:
                ejecutar(rgpd.guardar_plazos, con, {k.split(":", 1)[1]: v for k, v in request.form.items()
                                                    if k.startswith("plazo:")}, ok="Plazos guardados.")
            return volver()
        return render_template("proteccion_datos.html", plazos=rgpd.plazos(con), PLAZOS=rgpd.PLAZOS,
                               pasados=rgpd.pasados_de_plazo(con), clausula=rgpd.clausula(con),
                               puede_exportar=app.config.get("CARPETA_EXPORTACIONES") is not None)

    @app.post("/terceros/<id_tercero>/consentimiento")
    def tercero_consentimiento(id_tercero):
        ejecutar(rgpd.anotar_consentimiento, con, id_tercero, request.form.get("fecha", ""),
                 request.form.get("clase", ""), request.form.get("documento"), request.form.get("nota"),
                 ok="Anotado.")
        return volver()

    @app.post("/terceros/<id_tercero>/datos")
    def tercero_datos(id_tercero):
        destino, ok = ejecutar(rgpd.exportar_persona, con, id_tercero, _carpeta("CARPETA_EXPORTACIONES"))
        if ok:
            flash(f"Todo lo de esta persona, en {destino}.", "ok")
        return volver()

    @app.post("/terceros/<id_tercero>/anonimizar")
    def tercero_anonimizar(id_tercero):
        ejecutar(rgpd.anonimizar, con, id_tercero, ok="Anonimizado: se han quitado el nombre, el NIF y el contacto.")
        return volver()

    app.jinja_env.globals.update(CLASES_CONSENTIMIENTO=rgpd.CLASES_CONSENTIMIENTO,
                                 consentimientos_de=lambda id_t: rgpd.consentimientos(con, id_t),
                                 puede_anonimizar=lambda id_t: rgpd.puede_anonimizar(con, id_t))
