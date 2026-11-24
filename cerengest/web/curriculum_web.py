"""P19: currículum de proyectos (rutas). Módulo `expedientes` (endpoints «curriculum…»), con el alcance por
expediente de quien mira: solo se ven, se eligen y se publican los expedientes que ve.

Generar el documento escribe en la carpeta de exportaciones de este equipo (un POST); los archivos se descargan desde
la propia pantalla."""

from __future__ import annotations

import json
import mimetypes
from pathlib import Path

from flask import abort, current_app, flash, redirect, render_template, request, send_file, url_for

from .. import bd, curriculum
from .. import usuarios as us
from ..terceros import DatoInvalido

EXTENSIONES_SALIDA = frozenset({".docx", ".pdf"})


def registrar(app, con, ejecutar, volver, carpeta_plantillas=None, carpeta_documentos=None):

    def alcance():
        return us.filtro_expedientes(con, bd.usuario_actual.get())

    def solo_asignados() -> bool:
        return us.expedientes_visibles(con, bd.usuario_actual.get()) is not None

    def carpeta_salida() -> Path | None:
        c = current_app.config.get("CARPETA_EXPORTACIONES")
        return Path(c) if c else None

    def del_expediente(id_expediente: str) -> dict:
        """Para el bloque «Para el currículum» del expediente."""
        d = curriculum.datos(con, id_expediente)
        d["fotos_elegidas"] = curriculum.fotos_elegidas(con, id_expediente)
        d["fotos_disponibles"] = curriculum.fotos_disponibles(con, id_expediente, carpeta_documentos)
        d["cliente_publico"] = curriculum.nombre_publico(con, id_expediente)
        return d

    app.jinja_env.globals.update(CURRICULUM_DE=del_expediente, CURRICULUM_MAX_FOTOS=curriculum.MAX_FOTOS,
                                 PROMOTOR_PRIVADO=curriculum.PROMOTOR_PRIVADO)

    @app.post("/curriculum/<id_expediente>")
    def curriculum_guardar(id_expediente):
        f = request.form
        elegidas = sorted((r for r in f.getlist("foto") if r),
                          key=lambda r: (int(f.get(f"orden_foto:{r}") or 99) if (f.get(f"orden_foto:{r}") or "").isdigit()
                                         else 99))
        ejecutar(curriculum.guardar, con, id_expediente, {c: f.get(c) for c in curriculum.CAMPOS},
                 bool(f.get("incluir")), elegidas if "fotos_enviadas" in f else None, carpeta_documentos,
                 ok="Datos del currículum guardados.")
        return volver()

    @app.get("/curriculum/<id_expediente>/foto")
    def curriculum_foto(id_expediente):
        try:
            ruta = curriculum.ruta_foto(con, id_expediente, request.args.get("ruta") or "", carpeta_documentos)
        except DatoInvalido:
            abort(404)
        if not ruta.is_file():
            abort(404)
        r = send_file(ruta, mimetype=mimetypes.guess_type(ruta.name)[0] or "image/jpeg", download_name=ruta.name)
        r.headers["Content-Security-Policy"] = "sandbox"
        return r

    # --- La pantalla ---

    def _filtros_pedidos(base: dict | None = None) -> dict:
        filtros = dict(base or {})
        for k in curriculum.FILTROS + ("orden",):
            if k in request.args:
                filtros[k] = request.args.get(k, "").strip()
        return {k: v for k, v in filtros.items() if v}

    @app.get("/curriculum")
    def curriculum_pantalla():
        sel = curriculum.seleccion(con, request.args.get("seleccion") or "") if request.args.get("seleccion") else None
        filtros = _filtros_pedidos(json.loads(sel["filtros"]) if sel else None)
        sql, params = alcance()
        lista = curriculum.proyectos(con, filtros, sql, params, orden=filtros.get("orden", "anio"))
        elegidos = json.loads(sel["expedientes"]) if sel else [p["expediente_id"] for p in lista]
        if sel:            # en el orden guardado; los nuevos que cumplan los filtros, al final y sin marcar
            posicion = {id_e: i for i, id_e in enumerate(elegidos)}
            lista.sort(key=lambda p: posicion.get(p["expediente_id"], len(posicion)))
        archivos = []
        salida = carpeta_salida()
        # Lo generado en este equipo puede llevar proyectos que no ve quien solo tiene sus expedientes asignados.
        if salida and (salida / curriculum.CARPETA).is_dir() and not solo_asignados():
            archivos = sorted((p for p in (salida / curriculum.CARPETA).iterdir()
                               if p.suffix.lower() in EXTENSIONES_SALIDA), key=lambda p: p.name, reverse=True)[:10]
        return render_template("curriculum.html", lista=lista, filtros=filtros, elegidos=set(elegidos), sel=sel,
                               selecciones=curriculum.selecciones(con), opciones=curriculum.opciones(con),
                               categorias=con.execute("SELECT codigo, nombre FROM categorias_encargo ORDER BY orden").fetchall(),
                               presentacion=(sel["presentacion"] if sel and sel["presentacion"]
                                             else curriculum.presentacion_de_partida(con)),
                               archivos=archivos, hay_salida=salida is not None,
                               TIPOS_CLIENTE=curriculum.TIPOS_CLIENTE, ORDENES=curriculum.ORDENES,
                               FORMATOS=curriculum.FORMATOS)

    def _elegidos_en_orden() -> list[str]:
        """Los proyectos marcados, en el orden escrito, y solo de los que ve quien lo pide."""
        f = request.form
        sql, params = alcance()
        visibles = {p["expediente_id"] for p in curriculum.proyectos(con, {}, sql, params)}
        marcados = [x for x in f.getlist("proyecto") if x in visibles]

        def orden(id_e):
            texto = (f.get(f"orden:{id_e}") or "").strip()
            return (int(texto) if texto.isdigit() else 9999, marcados.index(id_e))

        return sorted(marcados, key=orden)

    @app.post("/curriculum/generar")
    def curriculum_generar():
        f = request.form
        archivos, ok = ejecutar(curriculum.generar, con, _elegidos_en_orden(), carpeta_plantillas=carpeta_plantillas,
                                carpeta_salida=carpeta_salida(), carpeta_expedientes=carpeta_documentos,
                                formato=f.get("formato") or "fichas", titulo=f.get("titulo") or "",
                                presentacion=f.get("presentacion") or "", pdf=bool(f.get("pdf")))
        if ok:
            flash("Currículum generado: " + ", ".join(a.name for a in archivos)
                  + f" (en {archivos[0].parent}). Sale sin el cifrado de CerenGEST, como cualquier documento.", "ok")
        return volver()

    @app.post("/curriculum/selecciones")
    def curriculum_seleccion_guardar():
        f = request.form
        filtros = {k: f.get(f"filtro_{k}") for k in curriculum.FILTROS + ("orden",)}
        id_s, ok = ejecutar(curriculum.guardar_seleccion, con, f.get("nombre_seleccion"), filtros,
                            _elegidos_en_orden(), f.get("formato") or "fichas", f.get("presentacion") or "",
                            bd.usuario_actual.get(), ok="Selección guardada.")
        if ok:
            return redirect(url_for("curriculum_pantalla", seleccion=id_s))
        return volver()

    @app.post("/curriculum/selecciones/<id_seleccion>/borrar")
    def curriculum_seleccion_borrar(id_seleccion):
        ejecutar(curriculum.borrar_seleccion, con, id_seleccion, ok="Selección borrada.")
        return redirect(url_for("curriculum_pantalla"))

    @app.get("/curriculum/archivos/<nombre>")
    def curriculum_archivo(nombre):
        salida = carpeta_salida()
        if solo_asignados():
            abort(404)
        try:
            if salida is None:
                raise DatoInvalido("Sin carpeta de exportaciones.")
            from .. import rutas

            ruta = rutas.dentro_de(salida / curriculum.CARPETA, rutas.nombre_simple(nombre, EXTENSIONES_SALIDA))
        except DatoInvalido:
            abort(404)
        if not ruta.is_file():
            abort(404)
        r = send_file(ruta, as_attachment=ruta.suffix.lower() != ".pdf", download_name=ruta.name,
                      mimetype=mimetypes.guess_type(ruta.name)[0] or "application/octet-stream")
        r.headers["Content-Security-Policy"] = "sandbox"
        return r
