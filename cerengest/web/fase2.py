"""Pantallas de la fase 2: calculadora, presupuestos y configuración de honorarios."""

from __future__ import annotations

import json
from datetime import date
from decimal import Decimal

from flask import abort, flash, redirect, render_template, request, url_for

from .. import calculadora as calc
from .. import presupuestos as pres
from ..expedientes import leer_numero
from ..terceros import DatoInvalido

ETIQUETAS_PRESUPUESTO = {"borrador": "Borrador", "enviado": "Enviado", "aceptado": "Aceptado",
                         "rechazado": "Rechazado", "sustituido": "Sustituido"}
ETIQUETAS_BLOQUE_TAREA = {"TECNICO": "Técnico", "IMPREVISTO": "Imprevisto"}
ETIQUETAS_UNIDAD = {"FIJO": "Fijo", "UD": "Por unidad", "M2": "Por 100 m²", "HA": "Por hectárea",
                    "VISITA": "Por visita de obra"}


def _num(texto, defecto=None) -> Decimal | None:
    texto = (texto or "").strip()
    if not texto:
        return defecto
    try:
        return leer_numero(texto)
    except Exception as exc:
        raise DatoInvalido(f"«{texto}» no es un número.") from exc


def entrada_desde_formulario(form, cfg: calc.Config) -> calc.Entrada:
    """Convierte el formulario de la calculadora en una Entrada."""
    tipo = form.get("tipo", "")
    niveles = {}
    for factor in cfg.orden_factores:
        nivel = form.get(f"factor:{factor}")
        if nivel:
            niveles[factor] = nivel
    ajustes = {}
    if form.get("_tareas"):
        for orden in form.get("_tareas").split(","):
            if not orden:
                continue
            incluir = form.get(f"incluir:{orden}") == "1"
            horas = _num(form.get(f"horas:{orden}"))
            if not incluir or horas is not None:
                ajustes[int(orden)] = {"incluir": incluir, "horas": horas}
    manuales = []
    for i in range(1, 6):
        horas = _num(form.get(f"manual_horas:{i}"))
        if horas:
            manuales.append({"bloque": form.get(f"manual_bloque:{i}", "TECNICO"),
                             "tarea": form.get(f"manual_tarea:{i}", "").strip() or "Línea manual", "horas": horas})
    descuento = _num(form.get("descuento"), Decimal(0))
    usos = []
    for i in range(4):
        sup, tip = _num(form.get(f"uso_sup:{i}")), form.get(f"uso_tip:{i}", "")
        if sup and tip:
            uso, tipologia = tip.split("|", 1)
            usos.append({"superficie": sup, "uso": uso, "tipologia": tipologia,
                         "intervencion": form.get(f"uso_int:{i}", "Nueva planta")})
        elif sup and not tip:
            raise DatoInvalido(f"Fila {i + 1} de usos: elige el uso y la tipología.")
    from .. import casa

    factores_casa = {f: form.get(f"fc:{f}") for f in casa.FACTORES_COMPLEJIDAD + casa.FACTORES_RENDIMIENTO
                     if form.get(f"fc:{f}") not in (None, "", "Medio")}
    fases_casa = None
    if any(f"fase:{n}" in form for n in casa.FASES_DEFECTO):
        fases_casa = {n: (_num(form.get(f"fase:{n}"), Decimal(0)) / 100) for n in casa.FASES_DEFECTO}
        if sum(fases_casa.values()) > 1:
            raise DatoInvalido("Las fases no pueden sumar más del 100 %.")
        if fases_casa == dict(casa.FASES_DEFECTO):
            fases_casa = None
    return calc.Entrada(
        modo=form.get("modo", "superficie"), usos=usos, factores_casa=factores_casa, fases_casa=fases_casa,
        fuente_horas=form.get("fuente_horas") or "casa", horas_propias=_num(form.get("horas_propias")),
        horas_doc=_num(form.get("horas_doc"), Decimal(0)), horas_do=_num(form.get("horas_do"), Decimal(0)),
        importe_definitivo=_num(form.get("importe_definitivo")),
        tipo=tipo, superficie=_num(form.get("superficie"), Decimal(0)), unidades=_num(form.get("unidades"), Decimal(0)),
        visitas=_num(form.get("visitas"), Decimal(0)), km_ida=_num(form.get("km_ida"), Decimal(0)),
        viajes=_num(form.get("viajes")), pem=_num(form.get("pem")), suplidos=_num(form.get("suplidos"), Decimal(0)),
        externalizado=_num(form.get("externalizado"), Decimal(0)), descuento_pct=descuento / 100,
        plazo_semanas=_num(form.get("plazo_semanas")), niveles=niveles, subuso=form.get("subuso") or None,
        ajustes=ajustes, manuales=manuales,
    )


def registrar(app, con, ejecutar, volver):
    from .. import casa

    app.jinja_env.globals.update(CASA=casa, FUENTES_HORAS=calc.FUENTES_HORAS)
    app.jinja_env.globals.update(ETIQUETAS_PRESUPUESTO=ETIQUETAS_PRESUPUESTO,
                                 ETIQUETAS_BLOQUE_TAREA=ETIQUETAS_BLOQUE_TAREA, ETIQUETAS_UNIDAD=ETIQUETAS_UNIDAD)
    app.jinja_env.filters["horas"] = lambda v: "" if v in (None, "") else f"{Decimal(str(v)):.1f}".replace(".", ",")
    app.jinja_env.filters["pct"] = lambda v: "" if v in (None, "") else f"{Decimal(str(v)) * 100:.1f} %".replace(".", ",")
    app.jinja_env.filters["tipo_de_entrada"] = lambda t: json.loads(t).get("tipo", "") if t else ""
    app.jinja_env.filters["eur"] = lambda v: "" if v in (None, "") else _euros_decimal(v)

    def config():
        return calc.cargar_config(con, date.today().year)

    # --- Presupuestos -----------------------------------------------------------------
    @app.get("/presupuestos")
    def presupuestos():
        filtro = request.args.get("estado", "")
        sql = """SELECT p.*, e.codigo, e.titulo, e.id AS expediente_id, t.nombre AS cliente
                 FROM presupuestos p JOIN expedientes e ON e.id = p.expediente_id
                 LEFT JOIN terceros t ON t.id = e.cliente_id"""
        params = []
        if filtro:
            sql += " WHERE p.estado = ?"
            params.append(filtro)
        filas = con.execute(sql + " ORDER BY p.fecha DESC, e.codigo DESC, p.version DESC LIMIT 300", params).fetchall()
        return render_template("presupuestos.html", presupuestos=filas, filtro=filtro,
                               pendientes=pres.pendientes_respuesta(con, 15), estadisticas=pres.estadisticas(con),
                               caducado=pres.caducado)

    @app.get("/expedientes/<id_expediente>/presupuesto/nuevo")
    def presupuesto_nuevo(id_expediente):
        e = con.execute("SELECT * FROM expedientes WHERE id = ?", (id_expediente,)).fetchone() or abort(404)
        cfg = config()
        if not cfg.tipos:
            flash("Antes de presupuestar hay que configurar al menos un tipo de encargo en la calculadora.", "error")
            return redirect(url_for("calculadora_config"))
        from .. import categorias as cat

        de_su_categoria = [t for t in cfg.tipos if e["categoria"] and cat.de_tipo(t) == e["categoria"]]
        tipo = (request.args.get("tipo") or (e["tipo_encargo"] if e["tipo_encargo"] in cfg.tipos else None)
                or (de_su_categoria[0] if de_su_categoria else next(iter(cfg.tipos))))
        from .. import expedientes as exp

        pem_ficha = exp.ficha(con, id_expediente).get("obra.pem")
        entrada = calc.Entrada(tipo=tipo, modo="superficie", pem=Decimal(pem_ficha) if pem_ficha else None)
        return render_template("calculadora.html", e=e, cfg=cfg, entrada=entrada, p=None, r=None, editable=True)

    @app.post("/expedientes/<id_expediente>/presupuesto")
    def presupuesto_crear(id_expediente):
        try:
            entrada = entrada_desde_formulario(request.form, config())
        except DatoInvalido as exc:
            flash(str(exc), "error")
            return volver()
        id_p, ok = ejecutar(pres.crear, con, id_expediente, entrada, notas=request.form.get("notas") or None,
                            ok="Presupuesto calculado y guardado como borrador.")
        return redirect(url_for("presupuesto", id_presupuesto=id_p)) if ok else volver()

    @app.get("/presupuestos/<id_presupuesto>")
    def presupuesto(id_presupuesto):
        p = con.execute("SELECT * FROM presupuestos WHERE id = ?", (id_presupuesto,)).fetchone() or abort(404)
        e = con.execute("SELECT * FROM expedientes WHERE id = ?", (p["expediente_id"],)).fetchone()
        entrada = calc.Entrada.desde_json(p["entrada"])
        cfg = calc.cargar_config(con, int(p["fecha"][:4]))
        hitos = con.execute("SELECT * FROM hitos_facturacion WHERE presupuesto_id = ? ORDER BY orden",
                            (id_presupuesto,)).fetchall()
        docs_p = con.execute("SELECT * FROM documentos WHERE presupuesto_id = ? ORDER BY generado DESC",
                             (id_presupuesto,)).fetchall()
        return render_template("calculadora.html", e=e, cfg=cfg, entrada=entrada, p=p, r=json.loads(p["resultado"]),
                               editable=p["estado"] == "borrador", hitos=hitos, caducado=pres.caducado(p),
                               docs_presupuesto=docs_p, doc_enviado=pres.documento_enviado(con, p),
                               hoy_iso=date.today().isoformat())

    @app.post("/presupuestos/<id_presupuesto>/recalcular")
    def presupuesto_recalcular(id_presupuesto):
        p = con.execute("SELECT * FROM presupuestos WHERE id = ?", (id_presupuesto,)).fetchone() or abort(404)
        try:
            entrada = entrada_desde_formulario(request.form, calc.cargar_config(con, int(p["fecha"][:4])))
        except DatoInvalido as exc:
            flash(str(exc), "error")
            return volver()
        ejecutar(pres.recalcular, con, id_presupuesto, entrada, request.form.get("notas") or None, ok="Recalculado.")
        return volver()

    @app.post("/presupuestos/<id_presupuesto>/<accion>")
    def presupuesto_accion(id_presupuesto, accion):
        if accion == "enviar":
            ejecutar(pres.enviar, con, id_presupuesto, request.form.get("fecha") or None,
                     ok="Marcado como enviado. Te avisaré si pasan 15 días sin respuesta.")
        elif accion == "aceptar":
            ejecutar(pres.aceptar, con, id_presupuesto, request.form.get("fecha") or None,
                     ok="Aceptado: el expediente pasa a encargo y se han creado los hitos de facturación.")
        elif accion == "rechazar":
            ejecutar(pres.rechazar, con, id_presupuesto, request.form.get("fecha") or None,
                     request.form.get("motivo") or None, ok="Marcado como rechazado.")
        elif accion == "nueva_version":
            id_nuevo, ok = ejecutar(pres.nueva_version, con, id_presupuesto, ok="Nueva versión creada como borrador.")
            if ok:
                return redirect(url_for("presupuesto", id_presupuesto=id_nuevo))
        else:
            abort(404)
        return volver()

    # --- Configuración de la calculadora -------------------------------------------------
    @app.get("/calculadora")
    def calculadora_config():
        anio = int(request.args.get("anio") or date.today().year)
        cfg = calc.cargar_config(con, anio)
        tipo_sel = request.args.get("tipo") or (next(iter(cfg.tipos)) if cfg.tipos else None)
        tareas = con.execute("SELECT * FROM plantillas_tareas WHERE tipo = ? ORDER BY orden", (tipo_sel,)).fetchall()
        grupos = sorted({g for g, in con.execute("SELECT DISTINCT grupo FROM fases_facturacion")} | {"TRABAJO"})
        return render_template("calculadora_config.html", cfg=cfg, anio=anio, parametros=calc.PARAMETROS,
                               tipo_sel=tipo_sel, tareas=tareas, grupos=grupos)

    @app.post("/calculadora/parametros")
    def calculadora_parametros():
        anio = int(request.form.get("anio") or date.today().year)
        errores = 0
        for clave in calc.PARAMETROS:
            if clave in request.form:
                _, ok = ejecutar(calc.guardar_parametro, con, anio, clave, request.form[clave].strip())
                errores += not ok
        if not errores:
            flash(f"Parámetros de {anio} guardados.", "ok")
        return volver()

    @app.post("/calculadora/tipo")
    def calculadora_tipo():
        f = request.form
        ejecutar(calc.guardar_tipo, con, f.get("codigo"), f.get("descripcion"), f.get("viajes_defecto"),
                 f.get("unidades"), f.get("grupo_fases"), ok="Tipo de encargo guardado.")
        return redirect(url_for("calculadora_config", tipo=(f.get("codigo") or "").strip().upper()))

    @app.post("/calculadora/tarea")
    def calculadora_tarea():
        f = request.form
        datos = (f.get("bloque"), f.get("tarea"), f.get("horas_fijas"), f.get("horas_unidad"), f.get("unidad"),
                 f.get("nota") or None, f.get("fase_arq") or None)
        if f.get("borrar"):
            ejecutar(calc.borrar_tarea, con, f["id"], ok="Tarea quitada de la plantilla.")
        elif f.get("id"):
            ejecutar(calc.modificar_tarea, con, f["id"], *datos, ok="Tarea guardada.")
        else:
            ejecutar(calc.nueva_tarea, con, f.get("tipo"), *datos, ok="Tarea añadida.")
        return volver()


def _euros_decimal(v) -> str:
    from . import euros

    return euros(calc.centimos(Decimal(str(v))))


def registrar_horas(app, con, ejecutar, volver):
    from .. import horas

    app.jinja_env.globals.update(ETIQUETAS_TIPO_HORA=horas.ETIQUETAS_TIPO)

    def _expedientes_abiertos():
        return con.execute("SELECT id, codigo, titulo FROM expedientes WHERE estado IN ('presupuesto', 'encargo')"
                           " ORDER BY codigo DESC").fetchall()

    @app.get("/horas")
    def horas_pantalla():
        hoy = date.today()
        mes = request.args.get("mes") or hoy.strftime("%Y-%m")
        persona = request.args.get("persona") or ""
        return render_template(
            "horas.html", hoy=hoy.isoformat(), mes=mes, persona=persona, equipo=horas.equipo(con),
            expedientes=_expedientes_abiertos(),
            actividades=con.execute("SELECT * FROM actividades WHERE activo = 1 ORDER BY codigo").fetchall(),
            partes=horas.partes(con, persona_id=persona or None, mes=mes),
            resumen=horas.resumen_mensual(con, int(mes[:4])), calibracion=horas.calibracion(con),
            anio=int(mes[:4]))

    @app.post("/horas")
    def horas_registrar():
        f = request.form
        destino = f.get("destino", "")
        expediente_id, actividad = (destino[2:], None) if destino.startswith("e:") else (None, destino[2:] or None)
        ejecutar(horas.registrar, con, f.get("fecha", ""), f.get("persona_id", ""), f.get("horas", ""),
                 expediente_id=expediente_id, actividad=actividad, tipo=f.get("tipo", "TECNICO"),
                 nota=f.get("nota") or None, ok="Horas apuntadas.")
        return volver()

    @app.post("/horas/<id_parte>/borrar")
    def horas_borrar(id_parte):
        ejecutar(horas.borrar, con, id_parte, ok="Parte borrado.")
        return volver()

    @app.get("/equipo")
    def equipo_pantalla():
        return render_template("equipo.html", equipo=horas.equipo(con, solo_activos=False))

    @app.post("/equipo")
    def equipo_guardar():
        f = request.form
        if f.get("id"):
            ejecutar(horas.modificar_persona, con, f["id"], rol=f.get("rol", ""), horas_semana=f.get("horas_semana"),
                     coste_hora=f.get("coste_hora", ""), activo=bool(f.get("activo")), ok="Guardado.")
        else:
            ejecutar(horas.crear_persona, con, f.get("nombre", ""), f.get("rol"), f.get("horas_semana") or 40,
                     f.get("coste_hora") or None, ok="Persona añadida al equipo.")
        return volver()


def registrar_documentos(app, con, ejecutar, volver, carpeta_plantillas=None, carpeta_documentos=None):
    """Datos del estudio y generación de documentos desde plantillas Word."""
    import os
    from pathlib import Path

    from .. import documentos as docs

    def carpeta_de(id_expediente):
        codigo = con.execute("SELECT codigo FROM expedientes WHERE id = ?", (id_expediente,)).fetchone()[0]
        return Path(carpeta_documentos) / codigo

    @app.context_processor
    def plantillas_ctx():
        lista = docs.plantillas_disponibles(carpeta_plantillas) if (carpeta_plantillas and carpeta_documentos) else []
        return {"plantillas_docx": [p.name for p in lista]}

    @app.post("/expedientes/<id_expediente>/documento")
    def documento_generar(id_expediente):
        nombre = request.form.get("plantilla", "")
        if not (carpeta_plantillas and carpeta_documentos) or Path(nombre).name != nombre:
            abort(404)
        plantilla = Path(carpeta_plantillas) / nombre
        if not plantilla.exists():
            abort(404)
        archivos, ok = ejecutar(docs.generar, con, plantilla, id_expediente, carpeta_de(id_expediente),
                                id_presupuesto=request.form.get("presupuesto_id") or None,
                                pdf=bool(request.form.get("pdf")))
        if ok:
            flash("Generado: " + ", ".join(a.name for a in archivos), "ok")
        return volver()

    @app.post("/presupuestos/<id_presupuesto>/envio")
    def presupuesto_envio(id_presupuesto):
        """Marca el presupuesto como enviado y guarda el documento que se envió (o lo añade después)."""
        p = con.execute("SELECT * FROM presupuestos WHERE id = ?", (id_presupuesto,)).fetchone() or abort(404)
        f = request.form
        modo = f.get("documento", "ninguno")

        def documento():
            if modo == "ninguno":
                return None
            if not carpeta_documentos:
                raise DatoInvalido("No hay carpeta de documentos configurada.")
            if modo == "generar":
                nombre = f.get("plantilla", "")
                plantilla = Path(carpeta_plantillas or "") / nombre
                if Path(nombre).name != nombre or not plantilla.exists():
                    raise DatoInvalido("Elige la plantilla del presupuesto.")
                archivos = docs.generar(con, plantilla, p["expediente_id"], carpeta_de(p["expediente_id"]),
                                        id_presupuesto=id_presupuesto, pdf=True)
                return docs.id_de_archivo(con, p["expediente_id"], archivos[-1].name)
            if modo == "existente":
                return f.get("documento_id") or None
            if modo == "adjunto":
                archivo = request.files.get("archivo")
                if archivo is None or not archivo.filename:
                    raise DatoInvalido("Elige el archivo que enviaste.")
                return docs.adjuntar(con, p["expediente_id"], carpeta_de(p["expediente_id"]), archivo.filename,
                                     archivo.read(), id_presupuesto=id_presupuesto, descripcion="presupuesto_enviado")
            raise DatoInvalido("Opción de documento desconocida.")

        def hacer():
            id_doc = documento()          # primero el archivo: si falla, el presupuesto sigue en borrador
            if p["estado"] == "borrador":
                pres.enviar(con, id_presupuesto, f.get("fecha") or None)
            if id_doc:
                pres.fijar_documento_enviado(con, id_presupuesto, id_doc)

        ejecutar(hacer, ok=("Marcado como enviado. Te avisaré si pasan 15 días sin respuesta."
                            if p["estado"] == "borrador" else "Documento enviado guardado."))
        return volver()

    @app.post("/documentos/<id_documento>/abrir")
    def documento_abrir(id_documento):
        d = con.execute("SELECT * FROM documentos WHERE id = ?", (id_documento,)).fetchone() or abort(404)
        if not carpeta_documentos:
            abort(404)
        ruta = carpeta_de(d["expediente_id"]) / d["archivo"]
        if not ruta.exists():
            flash(f"No se encuentra {ruta}: puede que se haya movido o borrado.", "error")
        else:
            os.startfile(ruta)  # se abre en este equipo con Word o el visor de PDF
        return volver()

    @app.route("/estudio", methods=["GET", "POST"])
    def estudio():
        if request.method == "POST":
            datos = {k: request.form.get(k, "") for k in docs.DATOS_ESTUDIO}
            ejecutar(docs.guardar_datos_estudio, con, ok="Datos del estudio guardados.", **datos)
            return volver()
        from .. import categorias as cat

        uso = dict(con.execute("SELECT categoria, count(*) FROM expedientes GROUP BY categoria").fetchall())
        return render_template("estudio.html", estudio=docs.datos_estudio(con), carpeta_plantillas=carpeta_plantillas,
                               categorias=cat.lista(con, todas=True), uso_categorias=uso,
                               plantillas=docs.plantillas_disponibles(carpeta_plantillas) if carpeta_plantillas else [])


def registrar_pem(app, con, ejecutar, volver):
    import json

    from .. import expedientes as exp
    from .. import pem

    app.jinja_env.globals.update(PEM=pem)

    def _expediente(id_expediente):
        return con.execute("SELECT * FROM expedientes WHERE id = ?", (id_expediente,)).fetchone() or abort(404)

    @app.get("/expedientes/<id_expediente>/pem")
    def pem_pantalla(id_expediente):
        e = _expediente(id_expediente)
        fila = pem.ultima(con, id_expediente)
        ficha = exp.ficha(con, id_expediente)
        if fila:
            entrada, resultado = pem.entrada_desde_json(fila["entrada"]), json.loads(fila["resultado"])
        else:
            muni = pem.buscar_municipio(ficha.get("emplazamiento.municipio", ""), ficha.get("emplazamiento.provincia"))
            sup = ficha.get("obra.sup_construida")
            entrada = pem.EntradaPEM([pem.Partida("distribuida", Decimal(sup))] if sup else [],
                                     codigo_ine=muni["codigo_ine"] if muni else None)
            resultado = None
        municipio = pem.municipios().get(entrada.codigo_ine) if entrada.codigo_ine else None
        from .. import costes

        obras = costes.obras_como_fuentes(con)
        recomendados = {t: costes.partida(t, entrada.tipologia, entrada.calidad, obras=obras).valor
                        for t in pem.TIPOS_PARTIDA}
        return render_template("pem.html", e=e, entrada=entrada, r=resultado, municipio=municipio, COSTES=costes,
                               modulos={t: (v if v is not None else pem.MODULOS_DEFECTO[t]) for t, v in recomendados.items()},
                               pem_ficha=ficha.get("obra.pem"), fila=fila)

    @app.post("/expedientes/<id_expediente>/pem")
    def pem_calcular(id_expediente):
        _expediente(id_expediente)
        f = request.form
        try:
            partidas = []
            for i in range(8):
                sup = _num(f.get(f"sup:{i}"))
                if not sup:
                    continue
                partidas.append(pem.Partida(f.get(f"tipo:{i}", "distribuida"), sup, _num(f.get(f"modulo:{i}")),
                                            (f.get(f"concepto:{i}") or "").strip(),
                                            f.get(f"grado:{i}", "completa")))
            muni = pem.buscar_municipio(f.get("municipio", ""), f.get("provincia") or None)
            if f.get("municipio") and not muni:
                flash(f"No encuentro el municipio «{f.get('municipio')}» en el Catastro: se calcula sin comparar con el colegio.",
                      "error")
            entrada = pem.EntradaPEM(partidas, f.get("tipologia", "unifamiliar_aislada"),
                                     int(f.get("plantas") or 2), muni["codigo_ine"] if muni else None,
                                     f.get("calidad", "media"))
        except DatoInvalido as exc:
            flash(str(exc), "error")
            return volver()
        ejecutar(pem.guardar, con, id_expediente, entrada, ok="PEM estimado.")
        return redirect(url_for("pem_pantalla", id_expediente=id_expediente))

    @app.post("/expedientes/<id_expediente>/pem/usar")
    def pem_usar(id_expediente):
        fila = pem.ultima(con, id_expediente) or abort(404)
        valor = Decimal(fila["pem_cent"]) / 100
        ejecutar(exp.fijar_dato, con, id_expediente, "obra.pem", str(valor),
                 ok=f"PEM de {valor} € guardado en la ficha del expediente.")
        return volver()


def registrar_costes_obras(app, con, ejecutar, volver):
    from .. import costes, pem

    @app.get("/costes-obras")
    def costes_obras():
        expediente_id = request.args.get("expediente") or ""
        exp_sel = con.execute("SELECT * FROM expedientes WHERE id = ?", (expediente_id,)).fetchone() if expediente_id else None
        filas = []
        for o in costes.obras(con):
            pem_m2 = costes.importe_a_pem(Decimal(o["importe_cent"]) / 100, o["tipo_importe"],
                                          Decimal(str(o["iva_pct"]))) / Decimal(str(o["superficie"]))
            muni = pem.municipios().get(o["codigo_ine"]) if o["codigo_ine"] else None
            filas.append({**dict(o), "pem_m2": pem_m2, "municipio": muni["municipio"].title() if muni else ""})
        expedientes = con.execute("SELECT id, codigo, titulo FROM expedientes ORDER BY codigo DESC").fetchall()
        return render_template("costes_obras.html", obras=filas, expedientes=expedientes, exp_sel=exp_sel,
                               hoy=date.today().strftime("%Y-%m"), COSTES=costes, PEM=pem)

    @app.post("/costes-obras")
    def costes_obras_nueva():
        f = request.form
        try:
            muni = pem.buscar_municipio(f.get("municipio", ""), f.get("provincia") or None) if f.get("municipio") else None
            if f.get("municipio") and not muni:
                raise DatoInvalido(f"No encuentro el municipio «{f.get('municipio')}».")
            superficie, importe = _num(f.get("superficie")), _num(f.get("importe"))
        except DatoInvalido as exc:
            flash(str(exc), "error")
            return volver()
        ejecutar(costes.registrar_obra, con, fecha=f.get("fecha", ""), tipologia=f.get("tipologia", ""),
                 calidad=f.get("calidad", "media"), superficie=superficie or 0, importe=importe or 0,
                 tipo_importe=f.get("tipo_importe", "PEC"), iva_pct=_num(f.get("iva_pct"), Decimal(10)),
                 expediente_id=f.get("expediente_id") or None, codigo_ine=muni["codigo_ine"] if muni else None,
                 origen=f.get("origen") or None, notas=f.get("notas") or None,
                 ok="Coste de obra apuntado: ya cuenta como fuente para estimar el PEM.")
        return volver()

    @app.post("/costes-obras/<id_obra>/borrar")
    def costes_obras_borrar(id_obra):
        ejecutar(costes.borrar_obra, con, id_obra, ok="Coste de obra borrado.")
        return volver()


def registrar_proformas(app, con, ejecutar, volver, carpeta_plantillas=None, carpeta_documentos=None):
    """Facturas proforma (sin validez fiscal) a partir de los hitos de facturación."""
    from pathlib import Path

    from .. import contabilidad as cont
    from .. import documentos as docs
    from .. import proformas as pf

    app.jinja_env.globals.update(ESTADOS_PROFORMA=pf.ESTADOS)

    def plantilla():
        if carpeta_plantillas and carpeta_documentos:
            ruta = Path(carpeta_plantillas) / docs.PLANTILLA_PROFORMA
            return ruta if ruta.exists() else None
        return None

    @app.context_processor
    def proformas_ctx():
        return {"hay_plantilla_proforma": plantilla() is not None}

    @app.get("/expedientes/<id_expediente>/proforma/nueva")
    def proforma_nueva(id_expediente):
        e = con.execute("SELECT * FROM expedientes WHERE id = ?", (id_expediente,)).fetchone() or abort(404)
        id_hito = request.args.get("hito") or None
        if id_hito:
            propuesta, ok = ejecutar(pf.propuesta_de_hito, con, id_hito)
            if not ok:
                return volver()
        else:
            ultimo = con.execute("SELECT id FROM presupuestos WHERE expediente_id = ? AND estado = 'aceptado'"
                                 " ORDER BY version DESC LIMIT 1", (id_expediente,)).fetchone()
            propuesta = {"concepto": pf.concepto_propuesto(con, id_expediente), "base_cent": 0,
                         "iva_pct": pf.iva_del_presupuesto(con, ultimo[0] if ultimo else None)}
        base_txt = docs.euros(Decimal(propuesta["base_cent"]) / 100)[:-2] if propuesta["base_cent"] else ""
        cliente = con.execute("SELECT tipo_persona FROM terceros WHERE id = ?", (e["cliente_id"],)).fetchone() \
            if e["cliente_id"] else None
        ret_defecto = 15 if cliente and cliente["tipo_persona"] == "juridica" else 0
        return render_template("proforma.html", e=e, id_hito=id_hito, propuesta=propuesta, base_txt=base_txt,
                               numero=pf.siguiente_numero(con), hoy=date.today().isoformat(), ret_defecto=ret_defecto,
                               exige_pedido=pf.exige_pedido(con, id_expediente))

    @app.post("/expedientes/<id_expediente>/proforma")
    def proforma_crear(id_expediente):
        f = request.form

        def crear():
            lineas = [(d, cont.a_centimos(b) if b.strip() else 0)
                      for d, b in zip(f.getlist("linea_desc"), f.getlist("linea_base")) if d.strip() or b.strip()]
            if not lineas and not f.get("base", "").strip():
                raise DatoInvalido("Escribe la base imponible o desglosa la proforma en líneas.")
            base = cont.a_centimos(f.get("base", "")) if f.get("base", "").strip() else 0
            suplidos = cont.a_centimos(f.get("suplidos", "")) if f.get("suplidos", "").strip() else 0
            try:
                iva = Decimal(f.get("iva_pct", "21").replace(",", "."))
                ret = Decimal((f.get("ret_pct", "") or "0").replace(",", "."))
            except Exception as exc:
                raise DatoInvalido("El IVA o la retención no son un número.") from exc
            return pf.crear(con, id_expediente, concepto=f.get("concepto", ""), base_cent=base, iva_pct=iva,
                            suplidos_cent=suplidos, hito_id=f.get("hito_id") or None, fecha=f.get("fecha") or None,
                            notas=f.get("notas", "").strip() or None, ret_pct=ret, pedido=f.get("pedido"),
                            lineas=lineas)

        id_p, ok = ejecutar(crear, ok="Proforma creada.")
        if not ok:
            return volver()
        if plantilla() is not None:
            codigo = con.execute("SELECT codigo FROM expedientes WHERE id = ?", (id_expediente,)).fetchone()[0]
            archivos, generado = ejecutar(docs.generar, con, plantilla(), id_expediente,
                                          Path(carpeta_documentos) / codigo, id_proforma=id_p,
                                          pdf=bool(f.get("pdf")))
            if generado:
                flash("Generado: " + ", ".join(a.name for a in archivos), "ok")
        return redirect(url_for("expediente", id_expediente=id_expediente) + "#proformas")

    @app.post("/proformas/<id_proforma>")
    def proforma_accion(id_proforma):
        accion = request.form.get("accion")
        if accion == "anular":
            ejecutar(pf.anular, con, id_proforma, ok="Proforma anulada.")
        elif accion == "factura":
            ejecutar(pf.sustituir_por_factura, con, id_proforma, request.form.get("factura", ""),
                     ok="Anotada la factura que sustituye a la proforma.")
        elif accion == "documento" and plantilla() is not None:
            p = con.execute("SELECT * FROM proformas WHERE id = ?", (id_proforma,)).fetchone() or abort(404)
            codigo = con.execute("SELECT codigo FROM expedientes WHERE id = ?", (p["expediente_id"],)).fetchone()[0]
            archivos, ok = ejecutar(docs.generar, con, plantilla(), p["expediente_id"],
                                    Path(carpeta_documentos) / codigo, id_proforma=id_proforma, pdf=True)
            if ok:
                flash("Generado: " + ", ".join(a.name for a in archivos), "ok")
        return volver()
