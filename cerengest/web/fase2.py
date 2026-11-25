"""Pantallas de la fase 2: calculadora, presupuestos y configuración de honorarios."""

from __future__ import annotations

import json
from datetime import date
from decimal import Decimal

from flask import abort, current_app, flash, redirect, render_template, request, url_for

from .. import calculadora as calc
from .. import estimacion_alta as alta
from .. import estimacion_baja as baja
from .. import presupuestos as pres
from .. import expedientes as exp
from ..expedientes import leer_numero
from ..terceros import DatoInvalido
from .. import bd, formato, historial, rutas, urbanismo
from .. import usuarios as us

# Lo que se puede abrir en este equipo desde la lista de documentos de un expediente.
EXTENSIONES_QUE_SE_ABREN = frozenset({".docx", ".doc", ".odt", ".pdf", ".xlsx"})

ETIQUETAS_PRESUPUESTO = {"borrador": "Borrador", "enviado": "Enviado", "aceptado": "Aceptado",
                         "rechazado": "Rechazado", "sustituido": "Sustituido"}


def _num(texto, defecto=None, campo: str | None = None) -> Decimal | None:
    texto = (texto or "").strip()
    if not texto:
        return defecto
    try:
        return leer_numero(texto)
    except Exception as exc:
        raise DatoInvalido(f"«{texto}» no es un número.", campo) from exc


def _n(form, nombre: str, defecto=None) -> Decimal | None:
    """Número de una casilla del formulario; si no lo es, el error señala esa casilla."""
    return _num(form.get(nombre), defecto, nombre)


def _fases_del_formulario(form, prefijo: str, defecto: dict) -> dict | None:
    if not any(f"{prefijo}{n}" in form for n in defecto):
        return None
    fases = {n: (_n(form, f"{prefijo}{n}", Decimal(0)) / 100) for n in defecto}
    if sum(fases.values()) > 1:
        raise DatoInvalido("Las fases no pueden sumar más del 100 %.")
    return None if fases == dict(defecto) else fases


def entrada_desde_formulario(form, cfg: calc.Config, anterior: calc.Entrada | None = None) -> calc.Entrada:
    """Convierte el formulario de la calculadora en una Entrada.

    `anterior`: la entrada ya guardada; sus tareas conservan las horas que tenían en el catálogo.
    """
    usos: list[dict] = []          # P3C: salen de «Superficies y usos» (ver con_superficies)
    factores = {f: form.get(f"fb:{f}") for f in baja.FACTORES_COMPLEJIDAD + baja.FACTORES_RENDIMIENTO
                     if form.get(f"fb:{f}") not in (None, "", "Medio")}

    # Tareas: las marcadas del catálogo (o de la entrada anterior) y las líneas libres
    previas = {t["id"]: t for t in (anterior.tareas if anterior else []) if t.get("id")}
    tareas = []
    for clave in (form.get("_tareas") or "").split(","):
        if not clave or form.get(f"t_incluir:{clave}") != "1":
            continue
        cantidad = _n(form, f"t_cantidad:{clave}")      # vacía = la de los datos del encargo
        horas = _n(form, f"t_horas:{clave}")
        if clave in previas:
            tareas.append({**previas[clave], "cantidad": cantidad, "horas": horas})
        elif clave in cfg.catalogo:
            tareas.append(calc.tarea_de_catalogo(cfg.catalogo[clave], cantidad, horas))
    for i in range(1, 4):
        nombre, horas = (form.get(f"libre_nombre:{i}") or "").strip(), _n(form, f"libre_horas:{i}")
        if nombre or horas:
            if not (nombre and horas):
                raise DatoInvalido(f"Línea libre {i}: escribe la tarea y sus horas.")
            tareas.append({"id": None, "nombre": nombre, "unidad": "", "cantidad": None,
                           "horas_fijas": horas, "horas_unidad": Decimal(0), "horas": None})

    from .. import hitos as hitos_mod

    hitos = []
    for i in range(10):
        nombre, pct = (form.get(f"hito_nombre:{i}") or "").strip(), _n(form, f"hito_pct:{i}")
        if nombre or pct:
            if not (nombre and pct):
                raise DatoInvalido(f"Hito {i + 1}: escribe el nombre y el porcentaje.", "hitos")
            h = {"nombre": nombre, "pct": pct / 100}
            semanas = _n(form, f"hito_semanas:{i}")
            if semanas is not None:
                if semanas < 0:
                    raise DatoInvalido(f"Hito {i + 1}: las semanas no pueden ser negativas.", "hitos")
                h["semanas"] = semanas
            if f"hito_estudio_puesto:{i}" in form:
                estudio = form.get(f"hito_estudio:{i}") == "1"
                if estudio != hitos_mod.depende_del_estudio(nombre):
                    h["estudio"] = estudio
            hitos.append(h)
    # si son los de un grupo de fases tal cual (p. ej. al cambiar de tipo) y sin plazos, se usan los del tipo
    if (all(len(h) == 2 for h in hitos)
            and [(h["nombre"], h["pct"]) for h in hitos] in [list(v) for v in cfg.fases.values()]):
        hitos = []

    return calc.Entrada(
        tipo=form.get("tipo", ""), modo=form.get("modo", "tareas"), superficie=_n(form, "superficie", Decimal(0)),
        visitas=_n(form, "visitas", Decimal(0)), km_ida=_n(form, "km_ida", Decimal(0)),
        viajes=_n(form, "viajes"), suplidos=_n(form, "suplidos", Decimal(0)),
        externalizado=_n(form, "externalizado", Decimal(0)),
        descuento_pct=_n(form, "descuento", Decimal(0)) / 100, plazo_semanas=_n(form, "plazo_semanas"),
        importe_definitivo=_n(form, "importe_definitivo"),
        urgencia_pct=_n(form, "urgencia", Decimal(0)) / 100, visado_provincia=form.get("visado_provincia") or None,
        impresion=form.get("impresion") == "1", hitos=hitos or None,
        unidades=_n(form, "unidades", Decimal(0)), otro_precio=_n(form, "otro_precio"),
        usos=usos, factores=factores, fases=_fases_del_formulario(form, "fase:", baja.FASES_DEFECTO),
        pem=_n(form, "pem"), calidad=form.get("calidad") or "media",
        pem_modulos={k.split(":", 1)[1]: v for k in form if k.startswith("pem_modulo:")
                     if (v := _n(form, k)) is not None},
        fuente_horas=form.get("fuente_horas") or "baja", horas_propias=_n(form, "horas_propias"),
        horas_totales=_n(form, "horas_totales"),
        tareas=tareas,
        urb_x=_n(form, "urb_x", Decimal(0)), urb_unidades=_n(form, "urb_unidades", Decimal(0)),
        urb_factor=form.get("urb_factor") == "1", urb_opcionales=form.getlist("urb_opcional"),
        urb_fases=_fases_del_formulario(form, "urb_fase:", urbanismo.FASES_DEFECTO),
        urb_innovacion=_n(form, "urb_innovacion", Decimal(100)) / 100,
    )


def con_superficies(con, e, entrada: calc.Entrada, form, guardar: bool) -> calc.Entrada:
    """Presupuesto «por PEM y superficies» (P3C): las filas escritas se guardan en el expediente (es el mismo dato) y
    de ellas salen los usos de la estimación baja, la tipología de la alta y el PEM (el escrito o el estimado)."""
    from .. import superficies as sup
    from .superficies_web import filas_del_formulario

    escritas = filas_del_formulario(form)
    if guardar and int(form.get("s_n") or 0):
        sup.guardar_filas(con, e["id"], escritas)
        filas = sup.filas(con, e["id"])
    else:
        filas = escritas or sup.de_dicts(entrada.superficies)
    if not filas:
        return entrada
    ficha = exp.ficha(con, e["id"])
    try:
        viviendas = int(Decimal(ficha.get("obra.num_viviendas") or "1"))
    except Exception:
        viviendas = 1
    anio = date.today().year
    est = sup.estimar_pem(con, filas, anio, entrada.calidad,
                          {int(k): v for k, v in entrada.pem_modulos.items()})
    entrada.superficies = sup.a_dicts(filas)
    entrada.usos = sup.usos_baja(filas)
    entrada.tipologia_alta = sup.tipologia_alta(filas, viviendas)
    entrada.pem = entrada.pem if entrada.pem else est.pem
    return entrada


def bloque_pem(con, e, entrada: calc.Entrada, anio: int) -> dict:
    """Lo que enseña el bloque «Estimación del PEM» del presupuesto."""
    from .. import superficies as sup

    filas = sup.de_dicts(entrada.superficies) if entrada.superficies else sup.filas(con, e["id"])
    datos = {"filas_presupuesto": filas, "tipologias_sup": sup.tipologias(con, todas=True), "pem_est": None,
             "colegio": [], "pem_error": None}
    if not filas:
        return datos
    try:
        est = sup.estimar_pem(con, filas, anio, entrada.calidad, {int(k): v for k, v in entrada.pem_modulos.items()})
    except DatoInvalido as exc:
        datos["pem_error"] = str(exc)
        return datos
    ficha = exp.ficha(con, e["id"])
    try:
        plantas = int(Decimal(ficha.get("obra.plantas_sobre_rasante") or "2"))
    except Exception:
        plantas = 2
    try:
        viviendas = int(Decimal(ficha.get("obra.num_viviendas") or "1"))
    except Exception:
        viviendas = 1
    datos["tipologia_alta"] = sup.tipologia_alta(filas, viviendas)
    datos["pem_virtual"] = sup.pem_virtual(con, filas, anio)
    from .. import costes

    datos.update(pem_est=est, colegio=sup.comparar_colegio(
        filas, entrada.pem or est.pem, entrada.calidad, ficha.get("emplazamiento.municipio"),
        ficha.get("emplazamiento.provincia"), plantas, date(anio, 1, 1) if anio != date.today().year else date.today(),
        sup.modulos_colegio(con, anio)),
        referencias=sup.referencias(filas, entrada.calidad, costes.obras_como_fuentes(con)),
        tipo_referencia=[sup.tipo_referencia(f) for f in filas],
        municipio_obra=ficha.get("emplazamiento.municipio"))
    return datos


def filas_tareas(con, cfg: calc.Config, categoria: str | None, entrada: calc.Entrada, nuevo: bool) -> tuple[list, list]:
    """Filas de la tabla de tareas del presupuesto y líneas libres.

    Se ven las tareas del catálogo de la categoría del expediente, las de la del tipo y las comunes,
    más las que ya tenga el presupuesto. En un presupuesto nuevo salen marcadas las que sugiere el tipo.
    """
    from .. import categorias as cat

    nombres = cat.nombres(con)
    tipo = cfg.tipos.get(entrada.tipo)
    elegidas = {t["id"]: t for t in entrada.tareas if t.get("id")}
    sugeridas = set(tipo.sugeridas) if (tipo and nuevo and not entrada.tareas) else set()
    filas = []

    def fila(clave, nombre, unidad, fijas, por_ud, nota, grupo, elegida):
        marcada = elegida is not None or clave in sugeridas
        escrita = elegida["cantidad"] if elegida else None
        automatica = calc.cantidad_de(unidad, entrada)
        cantidad = escrita if escrita is not None else automatica
        return {"clave": clave, "nombre": nombre, "unidad": unidad, "horas_fijas": fijas, "horas_unidad": por_ud,
                "nota": nota, "grupo": grupo, "marcada": marcada, "cantidad": escrita, "automatica": automatica,
                "horas": elegida["horas"] if elegida else None, "calculadas": fijas + por_ud * cantidad}

    orden = sorted(cfg.tareas_de(categoria, tipo.categoria if tipo else None),
                   key=lambda t: (t.categoria is None, t.id not in sugeridas))
    for t in orden:
        previa = elegidas.pop(t.id, None)
        fijas, por_ud = (previa["horas_fijas"], previa["horas_unidad"]) if previa else (t.horas_fijas, t.horas_unidad)
        grupo = nombres.get(t.categoria, t.categoria) if t.categoria else "Comunes a todos los encargos"
        filas.append(fila(t.id, t.nombre, t.unidad, fijas, por_ud, t.nota, grupo, previa))
    for clave, t in elegidas.items():   # tareas del presupuesto que ya no están en el catálogo
        filas.insert(0, fila(clave, t["nombre"], t.get("unidad") or "", t["horas_fijas"], t["horas_unidad"], None,
                             "Del presupuesto (ya no están en el catálogo)", t))
    libres = [t for t in entrada.tareas if not t.get("id")]
    return filas, libres


def _provincia_de_visado(texto: str | None) -> str | None:
    """Provincia de la ficha llevada a la lista de visado (sin importar tildes ni mayúsculas)."""
    import unicodedata

    from .. import visado

    llano = lambda t: unicodedata.normalize("NFKD", t or "").encode("ascii", "ignore").decode().strip().lower()  # noqa: E731
    return next((p for p in visado.PROVINCIAS if llano(p) == llano(texto)), None)


def tipos_del_expediente(cfg: calc.Config, e) -> dict[str, calc.TipoEncargo]:
    """Tipos de la calculadora de la categoría del expediente (todos, si no tiene o no hay ninguno)."""
    propios = {c: t for c, t in cfg.tipos.items() if e["categoria"] and t.categoria == e["categoria"]}
    return propios or cfg.tipos


def registrar(app, con, ejecutar, volver):
    from .. import visado
    from . import coste_hora_web, superficies_web

    coste_hora_web.registrar(app, con, ejecutar, volver)

    from .. import hitos as hitos_mod

    app.jinja_env.globals.update(PROVINCIAS_VISADO=visado.PROVINCIAS, DEPENDE_DEL_ESTUDIO=hitos_mod.depende_del_estudio)
    app.jinja_env.globals.update(BAJA=baja, ALTA=alta, URB=urbanismo, FUENTES_HORAS=calc.FUENTES_HORAS,
                                 METODOS=calc.METODOS, ETIQUETAS_PRESUPUESTO=ETIQUETAS_PRESUPUESTO)
    app.jinja_env.filters["horas"] = lambda v: "" if v in (None, "") else f"{Decimal(str(v)):.1f}".replace(".", ",")
    app.jinja_env.filters["pct"] = lambda v: "" if v in (None, "") else f"{Decimal(str(v)) * 100:.1f} %".replace(".", ",")
    app.jinja_env.filters["tipo_de_entrada"] = lambda t: json.loads(t).get("tipo", "") if t else ""
    app.jinja_env.filters["eur"] = lambda v: "" if v in (None, "") else _euros_decimal(v)

    def config():
        return calc.cargar_config(con, date.today().year)

    # --- Presupuestos -----------------------------------------------------------------
    def pantalla(e, cfg, entrada, p=None, r=None, **extra):
        filas, libres = filas_tareas(con, cfg, e["categoria"], entrada, nuevo=p is None and r is None)
        tipos = tipos_del_expediente(cfg, e)
        if entrada.tipo in cfg.tipos and entrada.tipo not in tipos:
            tipos = {entrada.tipo: cfg.tipos[entrada.tipo], **tipos}
        tipo = cfg.tipos.get(entrada.tipo)
        automaticas = calc.lineas_de_tareas(
            [calc.tarea_de_catalogo(cfg.catalogo[i]) for i in (tipo.sugeridas if tipo else []) if i in cfg.catalogo],
            entrada, cfg.tarifa)
        if entrada.modo == "superficie" or (tipo and tipo.modo == "superficie"):
            extra = {**bloque_pem(con, e, entrada, cfg.anio), **extra}
        return render_template("calculadora.html", e=e, cfg=cfg, entrada=entrada, p=p, r=r, tipos=tipos,
                               filas_tareas=filas, libres=libres, automaticas=automaticas, **extra)

    @app.get("/expedientes/<id_expediente>/presupuesto/nuevo")
    def presupuesto_nuevo(id_expediente):
        e = con.execute("SELECT * FROM expedientes WHERE id = ?", (id_expediente,)).fetchone() or abort(404)
        cfg = config()
        if not cfg.tipos:
            flash("Antes de presupuestar hay que configurar al menos un tipo de encargo en la calculadora.", "error")
            return redirect(url_for("calculadora_config"))
        tipos = tipos_del_expediente(cfg, e)
        pedido = request.args.get("tipo")
        tipo = ((pedido if pedido in cfg.tipos else None)
                or (e["tipo_encargo"] if e["tipo_encargo"] in tipos else None) or next(iter(tipos)))
        from .. import expedientes as exp

        modo = request.args.get("modo") if request.args.get("modo") in calc.MODOS else cfg.tipos[tipo].modo
        from .. import visado

        t = cfg.tipos[tipo]
        clase = visado.clase_de(tipo, t.categoria)
        provincia = _provincia_de_visado(exp.ficha(con, id_expediente).get("emplazamiento.provincia"))
        from .. import superficies as sup

        filas_e = sup.filas(con, id_expediente)
        construida = sup.superficie_construida(filas_e)
        entrada = calc.Entrada(tipo=tipo, modo=modo, fases=t.fases, superficie=construida,
                               calidad=exp.ficha(con, id_expediente).get("obra.calidad") or "media",
                               visado_provincia=provincia if t.categoria in ("EDIFICACION", "URBANISMO") else None,
                               impresion=clase in ("proyecto", "proyecto_cfo", "basico", "derribo", "urbanizacion"))
        return pantalla(e, cfg, entrada, editable=True)

    def avisar(exc: DatoInvalido):
        flash(str(exc), "error")
        if getattr(exc, "campo", None):
            flash(exc.campo, "campo")

    def solo_calcular(e, cfg, entrada, p=None, **extra):
        """«Calcular»: enseña el resultado sin guardar nada (para probar números antes de guardar)."""
        try:
            r = calc.calcular(cfg, entrada)
        except DatoInvalido as exc:
            avisar(exc)
            return volver()
        flash("Calculado. Aún no está guardado: pulsa «Guardar» cuando estés conforme.", "ok")
        return pantalla(e, cfg, entrada, p=p, r=json.loads(json.dumps(r.a_dict())), editable=True, sin_guardar=True,
                        notas=request.form.get("notas") or "", **extra)

    @app.post("/expedientes/<id_expediente>/presupuesto")
    def presupuesto_crear(id_expediente):
        e = con.execute("SELECT * FROM expedientes WHERE id = ?", (id_expediente,)).fetchone() or abort(404)
        cfg = config()
        try:
            entrada = entrada_desde_formulario(request.form, cfg)
            if entrada.modo == "superficie":
                entrada = con_superficies(con, e, entrada, request.form, guardar=True)
        except DatoInvalido as exc:
            avisar(exc)
            return volver()
        if request.form.get("accion") == "calcular":
            return solo_calcular(e, cfg, entrada)
        id_p, ok = ejecutar(pres.crear, con, id_expediente, entrada, notas=request.form.get("notas") or None,
                            ok="Presupuesto guardado como borrador.")
        if ok and entrada.modo == "superficie" and entrada.pem:
            exp.fijar_dato(con, id_expediente, "obra.pem", str(entrada.pem))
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
        return pantalla(e, cfg, entrada, p=p, r=json.loads(p["resultado"]), editable=p["estado"] == "borrador",
                        hitos=hitos, caducado=pres.caducado(p), docs_presupuesto=docs_p,
                        doc_enviado=pres.documento_enviado(con, p), hoy_iso=date.today().isoformat(),
                        cambios=historial.de_fila(con, "presupuestos", id_presupuesto))

    @app.post("/presupuestos/<id_presupuesto>/recalcular")
    def presupuesto_recalcular(id_presupuesto):
        p = con.execute("SELECT * FROM presupuestos WHERE id = ?", (id_presupuesto,)).fetchone() or abort(404)
        cfg = calc.cargar_config(con, int(p["fecha"][:4]))
        e = con.execute("SELECT * FROM expedientes WHERE id = ?", (p["expediente_id"],)).fetchone()
        try:
            entrada = entrada_desde_formulario(request.form, cfg, calc.Entrada.desde_json(p["entrada"]))
            if entrada.modo == "superficie":
                entrada = con_superficies(con, e, entrada, request.form, guardar=p["estado"] == "borrador")
        except DatoInvalido as exc:
            avisar(exc)
            return volver()
        if request.form.get("accion") == "calcular":
            return solo_calcular(e, cfg, entrada, p=p, hitos=[], docs_presupuesto=[], doc_enviado=None,
                                 hoy_iso=date.today().isoformat())
        _, ok = ejecutar(pres.recalcular, con, id_presupuesto, entrada, request.form.get("notas") or None,
                         ok="Cambios guardados.")
        return redirect(url_for("presupuesto", id_presupuesto=id_presupuesto)) if ok else volver()

    @app.post("/expedientes/<id_expediente>/hitos")
    def presupuesto_hitos(id_expediente):
        """Corregir, añadir o quitar hitos pendientes desde el expediente (P3C)."""
        from .. import contabilidad as cont
        from .. import hitos as hitos_mod

        f = request.form

        def filas():
            resultado = []
            for i in range(int(f.get("h_n") or 0)):
                nombre = (f.get(f"h_nombre:{i}") or "").strip()
                if not nombre and not f.get(f"h_id:{i}"):
                    continue
                importe = (f.get(f"h_importe:{i}") or "").strip()
                pct = _n(f, f"h_pct:{i}")
                resultado.append({"id": f.get(f"h_id:{i}") or None, "nombre": nombre,
                                  "pct": pct / 100 if pct is not None else None,
                                  "importe_cent": cont.a_centimos(importe) if importe else None,
                                  "fecha_prevista": f.get(f"h_fecha:{i}") or None,
                                  "estudio": f.get(f"h_estudio:{i}") == "1", "quitar": f.get(f"h_quitar:{i}") == "1"})
            return resultado

        lista, ok = ejecutar(filas)
        if ok:
            avisos, ok = ejecutar(hitos_mod.editar, con, id_expediente, lista, ok="Hitos guardados.")
            for a in avisos or []:
                flash(a, "importante")
        return volver()

    @app.post("/presupuestos/<id_presupuesto>/<accion>")
    def presupuesto_accion(id_presupuesto, accion):
        if accion == "enviar":
            ejecutar(pres.enviar, con, id_presupuesto, request.form.get("fecha") or None,
                     ok="Marcado como enviado. Te avisaré si pasan 15 días sin respuesta.")
        elif accion == "aceptar":
            _, ok = ejecutar(pres.aceptar, con, id_presupuesto, request.form.get("fecha") or None,
                             ok="Aceptado: el expediente pasa a encargo y se han creado los hitos de facturación.")
            if ok:
                from .archivo_web import al_aceptar

                id_e = con.execute("SELECT expediente_id FROM presupuestos WHERE id = ?", (id_presupuesto,)).fetchone()[0]
                al_aceptar(con, id_e, current_app.config.get("CARPETA_EXPEDIENTES"))
        elif accion == "rechazar":
            from .. import oportunidades      # P19: con el motivo de pérdida, si el expediente queda rechazado

            ejecutar(oportunidades.rechazar, con, id_presupuesto, request.form.get("fecha") or None,
                     request.form.get("motivo") or None, request.form.get("motivo_perdida") or None,
                     ok="Marcado como rechazado.")
        elif accion == "borrar":
            id_e, ok = ejecutar(pres.borrar, con, id_presupuesto, ok="Borrador eliminado.")
            if ok:
                return redirect(url_for("expediente", id_expediente=id_e))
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
        grupos = sorted({g for g, in con.execute("SELECT DISTINCT grupo FROM fases_facturacion")} | {"TRABAJO"})
        from .. import categorias as cat

        categorias = cat.lista(con, todas=True)
        nombres = {k["codigo"]: k["nombre"] for k in categorias}
        cat_sel = request.args.get("categoria")
        if cat_sel is None and tipo_sel in cfg.tipos:
            cat_sel = cfg.tipos[tipo_sel].categoria or ""
        catalogo = sorted(cfg.catalogo.values(), key=lambda t: (nombres.get(t.categoria, "~") if t.categoria else "", t.nombre))
        return render_template("calculadora_config.html", cfg=cfg, anio=anio, parametros=calc.PARAMETROS,
                               tipo_sel=tipo_sel, grupos=grupos, categorias=categorias, nombres_cat=nombres,
                               catalogo=catalogo, cat_sel=cat_sel or "",
                               coste=coste_hora_web.contexto(con, anio, bool(request.args.get("propuesta"))),
                               pem_mod=superficies_web.contexto_modulos(con, anio, cfg.factor))

    @app.post("/calculadora/parametros")
    def calculadora_parametros():
        anio = int(request.form.get("anio") or date.today().year)
        errores = 0
        for clave in calc.PARAMETROS:
            if clave in request.form:
                _, ok = ejecutar(calc.guardar_parametro, con, anio, clave, request.form[clave].strip())
                errores += not ok
        tipos = calc.cargar_config(con, anio).tipos
        for codigo in request.form.getlist("precio_tipo"):
            # P26: los tipos sin unidades no tienen casilla de importe por unidad: se queda el que hubiera
            por_unidad = request.form.get(f"precio_unidad:{codigo}")
            if por_unidad is None and codigo in tipos:
                por_unidad = tipos[codigo].precio_unidad
            _, ok = ejecutar(calc.guardar_precio, con, anio, codigo, request.form.get(f"precio_fijo:{codigo}"),
                             por_unidad)
            errores += not ok
        if not errores:
            flash(f"Precios y parámetros de {anio} guardados.", "ok")
        return volver()

    @app.post("/calculadora/tipo")
    def calculadora_tipo():
        f = request.form
        codigo = (f.get("codigo") or "").strip().upper()
        fases = None
        if f.get("metodo") == "superficie":
            fases = _fases_del_formulario(f, "fase_tipo:", baja.FASES_DEFECTO)
        _, ok = ejecutar(calc.guardar_tipo, con, codigo, f.get("descripcion"), f.get("viajes_defecto"),
                         f.get("unidades"), f.get("grupo_fases"), f.get("metodo") or None, f.get("categoria") or None,
                         f.get("documento_urbanismo") or None, fases,
                         f.getlist("sugerida") if f.get("_sugeridas") else None)
        if ok:
            flash("Tipo de encargo guardado.", "ok")
        return redirect(url_for("calculadora_config", tipo=codigo, anio=f.get("anio") or None))

    @app.post("/calculadora/inicial")
    def calculadora_inicial():
        hechos, ok = ejecutar(calc.cargar_configuracion_inicial, con)
        if ok:
            flash(f"Configuración inicial: {hechos['tipos']} tipos y {hechos['tareas']} tareas añadidos."
                  if hechos["tipos"] + hechos["tareas"] else "Ya estaba todo: no se ha cambiado nada.", "ok")
        return volver()

    @app.post("/calculadora/tarea")
    def calculadora_tarea():
        f = request.form
        if f.get("quitar"):
            ejecutar(calc.quitar_tarea, con, f["id"], ok="Tarea quitada del catálogo.")
        else:
            ejecutar(calc.guardar_tarea, con, f.get("id") or None, f.get("categoria") or None, f.get("nombre"),
                     f.get("unidad"), f.get("horas_fijas"), f.get("horas_unidad"), f.get("nota") or None,
                     ok="Tarea guardada." if f.get("id") else "Tarea añadida al catálogo.")
        if request.referrer:
            return volver()
        return redirect(url_for("calculadora_config", anio=f.get("anio") or None, categoria=f.get("ver") or None)
                        + "#catalogo")


def _euros_decimal(v) -> str:
    from . import euros

    return euros(calc.centimos(Decimal(str(v))))


def registrar_horas(app, con, ejecutar, volver):
    from .. import horas

    app.jinja_env.globals.update(ETIQUETAS_TIPO_HORA=horas.ETIQUETAS_TIPO)

    def _expedientes_abiertos():
        return us.expedientes_abiertos(con, bd.usuario_actual.get())

    def _tareas_para_horas():
        """P18: las tareas abiertas de los expedientes visibles (solo si el usuario tiene el seguimiento)."""
        from .. import tareas

        usuario = bd.usuario_actual.get()
        if not us.puede(con, usuario, "obra"):
            return []
        sql_alcance, params = us.filtro_expedientes(con, usuario, "t.expediente_id")
        return tareas.para_horas(con, sql_alcance, params)

    @app.get("/horas")
    def horas_pantalla():
        from . import permisos

        hoy = date.today()
        mes = request.args.get("mes") or hoy.strftime("%Y-%m")
        persona = request.args.get("persona") or ""
        usuario = bd.usuario_actual.get()
        solo_suyo = us.solo_asignados(con, usuario)
        equipo = horas.equipo(con)
        if solo_suyo:       # solo ve y apunta sus propios partes, sin resúmenes del estudio
            persona = permisos.persona_propia(con, usuario) or "-"
            equipo = [p for p in equipo if p["id"] == persona]
        return render_template(
            "horas.html", hoy=hoy.isoformat(), mes=mes, persona=persona, equipo=equipo,
            expedientes=_expedientes_abiertos(),
            tareas_abiertas=_tareas_para_horas(),
            actividades=con.execute("SELECT * FROM actividades WHERE activo = 1 ORDER BY codigo").fetchall(),
            partes=horas.partes(con, persona_id=persona or None, mes=mes),
            resumen=None if solo_suyo else horas.resumen_mensual(con, int(mes[:4])),
            anio=int(mes[:4]))

    @app.post("/horas")
    def horas_registrar():
        f = request.form
        destino = f.get("destino", "")
        expediente_id, actividad = (destino[2:], None) if destino.startswith("e:") else (None, destino[2:] or None)
        ejecutar(horas.registrar, con, f.get("fecha", ""), f.get("persona_id", ""), f.get("horas", ""),
                 expediente_id=expediente_id, actividad=actividad, tipo=f.get("tipo", "TECNICO"),
                 nota=f.get("nota") or None, tarea_id=f.get("tarea_id") or None, ok="Horas apuntadas.")
        return volver()

    @app.post("/horas/<id_parte>/borrar")
    def horas_borrar(id_parte):
        ejecutar(horas.borrar, con, id_parte, ok="Parte borrado.")
        return volver()


def registrar_actividades(app, con, ejecutar, volver):
    """Varios epígrafes del IAE y códigos CNAE del estudio (P4)."""
    from .. import actividades_estudio as act

    @app.post("/estudio/actividades")
    def estudio_actividades():
        f = request.form
        accion, id_a = f.get("accion", ""), f.get("id", "")
        if accion == "principal":
            ejecutar(act.hacer_principal, con, id_a, ok="Cambiada la actividad principal.")
        elif accion == "quitar":
            ejecutar(act.quitar, con, id_a, ok="Actividad quitada.")
        elif accion == "descripcion":
            ejecutar(act.cambiar_descripcion, con, id_a, f.get("descripcion"), ok="Guardado.")
        else:
            ejecutar(act.anadir, con, f.get("clase", ""), f.get("codigo", ""), f.get("descripcion"),
                     principal=f.get("principal") == "1", ok="Actividad añadida.")
        return volver()


def registrar_documentos(app, con, ejecutar, volver, carpeta_plantillas=None, carpeta_documentos=None):
    """Datos del estudio y generación de documentos desde plantillas Word."""
    import os
    from pathlib import Path

    from .. import documentos as docs

    def carpeta_de(id_expediente):
        # La ruta llega de la base (y, sincronizando, de otro equipo): la carpeta no puede salirse de su sitio.
        from .. import archivo

        return archivo.carpeta_de(con, id_expediente, carpeta_documentos)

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
                                pdf=bool(request.form.get("pdf")),
                                version_ficha=request.form.get("version_ficha") or None)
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

        def ruta_segura():
            nombre = rutas.nombre_simple(d["archivo"], EXTENSIONES_QUE_SE_ABREN)
            carpeta = carpeta_de(d["expediente_id"])
            return rutas.dentro_de(carpeta, nombre)

        ruta, ok = ejecutar(ruta_segura)
        if not ok:
            return volver()
        if not ruta.exists():
            flash(f"No se encuentra {ruta}: puede que se haya movido o borrado.", "error")
        else:
            os.startfile(ruta)  # se abre en este equipo con Word o el visor de PDF
        return volver()

    @app.route("/estudio", methods=["GET", "POST"])
    def estudio():
        if request.method == "POST":
            # el IAE se lleva en la lista de actividades (P4): aquí no se toca
            datos = {k: request.form.get(k, "") for k in docs.DATOS_ESTUDIO if k != "iae"}
            ejecutar(docs.guardar_datos_estudio, con, ok="Datos del estudio guardados.", **datos)
            return volver()
        from .. import categorias as cat

        uso = dict(con.execute("SELECT categoria, count(*) FROM expedientes GROUP BY categoria").fetchall())
        from .. import actividades_estudio as act

        return render_template("estudio.html", estudio=docs.datos_estudio(con), carpeta_plantillas=carpeta_plantillas,
                               actividades=act.lista(con), CLASES_ACTIVIDAD=act.CLASES,
                               categorias=cat.lista(con, todas=True), uso_categorias=uso,
                               uso_procedencias=dict(con.execute(
                                   "SELECT procedencia, COUNT(*) FROM expedientes WHERE procedencia IS NOT NULL"
                                   " GROUP BY procedencia").fetchall()),
                               plantillas=docs.plantillas_disponibles(carpeta_plantillas) if carpeta_plantillas else [])


def registrar_pem(app, con, ejecutar, volver):
    import json

    from .. import expedientes as exp
    from .. import pem

    app.jinja_env.globals.update(PEM=pem)

    def _expediente(id_expediente):
        return con.execute("SELECT * FROM expedientes WHERE id = ?", (id_expediente,)).fetchone() or abort(404)

    # P3C: el PEM se estima dentro del presupuesto de edificación con las superficies del expediente.
    @app.get("/expedientes/<id_expediente>/pem")
    def pem_pantalla(id_expediente):
        _expediente(id_expediente)
        flash("El PEM se estima ahora dentro del presupuesto «por PEM y superficies», con las superficies de aquí.",
              "importante")
        return redirect(url_for("expediente", id_expediente=id_expediente, bloque="datos") + "#superficies")


def registrar_costes_obras(app, con, ejecutar, volver):
    from .. import costes, pem
    from .. import superficies as sup_m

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
        sql_alcance, params = us.filtro_expedientes(con, bd.usuario_actual.get())
        expedientes = con.execute("SELECT e.id, e.codigo, e.titulo FROM expedientes e WHERE 1 = 1" + sql_alcance
                                  + " ORDER BY e.codigo DESC", params).fetchall()
        return render_template("costes_obras.html", obras=filas, tipologias_sup=sup_m.tipologias(con),
                               expedientes=expedientes, exp_sel=exp_sel,
                               hoy=date.today().strftime("%Y-%m"), COSTES=costes, PEM=pem)

    @app.post("/costes-obras")
    def costes_obras_nueva():
        f = request.form
        try:
            muni = pem.buscar_municipio(f.get("municipio", ""), f.get("provincia") or None) if f.get("municipio") else None
            if f.get("municipio") and not muni:
                raise DatoInvalido(f"No encuentro el municipio «{f.get('municipio')}».")
            superficie, importe = _n(f, "superficie"), _n(f, "importe")
        except DatoInvalido as exc:
            flash(str(exc), "error")
            return volver()
        from .. import superficies as sup

        # P3C: la misma tipología que «Superficies y usos»; se guarda con su equivalente de las fuentes de costes
        tipologia = sup._PEM_DE_TIPOLOGIA.get(f.get("tipologia", ""), f.get("tipologia", ""))
        ejecutar(costes.registrar_obra, con, fecha=f.get("fecha", ""), tipologia=tipologia,
                 calidad=f.get("calidad", "media"), superficie=superficie or 0, importe=importe or 0,
                 tipo_importe=f.get("tipo_importe", "PEC"), iva_pct=_n(f, "iva_pct", Decimal(10)),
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
    from .. import archivo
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
        base_txt = formato.importe(propuesta["base_cent"]) if propuesta["base_cent"] else ""
        ret_defecto = pf.retencion_propuesta(con, id_expediente)
        hitos_pendientes = con.execute(
            "SELECT * FROM hitos_facturacion WHERE expediente_id = ? AND estado = 'pendiente' ORDER BY orden",
            (id_expediente,)).fetchall()
        return render_template("proforma.html", e=e, id_hito=id_hito, propuesta=propuesta, base_txt=base_txt,
                               hitos_pendientes=hitos_pendientes,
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
            archivos, generado = ejecutar(docs.generar, con, plantilla(), id_expediente,
                                          archivo.carpeta_de(con, id_expediente, carpeta_documentos), id_proforma=id_p,
                                          pdf=bool(f.get("pdf")))
            if generado:
                flash("Generado: " + ", ".join(a.name for a in archivos), "ok")
        # P3B: las proformas se hacen desde Facturación y se vuelve allí.
        return redirect(url_for("contabilidad_facturas"))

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
            archivos, ok = ejecutar(docs.generar, con, plantilla(), p["expediente_id"],
                                    archivo.carpeta_de(con, p["expediente_id"], carpeta_documentos),
                                    id_proforma=id_proforma, pdf=True)
            if ok:
                flash("Generado: " + ", ".join(a.name for a in archivos), "ok")
        return volver()
