"""P25: proyectos (viajes, reformas, inversiones) de una persona o de una pareja o familia. Módulo «proyectos»;
solo existen en esas entidades (`persona.endpoint_permitido`). Todas las rutas empiezan por «proyecto»."""

from __future__ import annotations

from pathlib import Path

from flask import abort, flash, redirect, render_template, request, send_file, url_for

from .. import grupo_reparto
from .. import operaciones as op
from .. import proyectos as pr
from ..terceros import DatoInvalido

MAXIMO_SUBIDA = pr.MAX_BYTES


def registrar(app, con, ejecutar, volver):

    def _carpeta():
        return app.config.get("CARPETA_EXPEDIENTES")

    def _proyecto(id_p):
        try:
            return pr.obtener(con, id_p)
        except DatoInvalido:
            abort(404)

    @app.get("/proyectos")
    def proyectos_pantalla():
        return render_template("proyectos.html", proyectos=pr.lista(con, todos=request.args.get("todos") == "1"),
                               TIPOS=pr.TIPOS, ESTADOS=pr.ESTADOS, todos=request.args.get("todos") == "1")

    @app.post("/proyectos/nuevo")
    def proyectos_crear():
        f = request.form
        id_p, ok = ejecutar(pr.crear, con, f.get("nombre", ""), f.get("tipo", ""), f.get("desde"), f.get("hasta"),
                            f.get("notas"), ok="Proyecto creado.")
        if ok:
            return redirect(url_for("proyecto_ficha", id_p=id_p))
        return volver()

    @app.get("/proyectos/<id_p>")
    def proyecto_ficha(id_p):
        _proyecto(id_p)
        r = pr.resumen(con, id_p)
        nombres = {x["partida"]["id"]: x["partida"]["nombre"] for x in r["partidas"]}
        miembros = grupo_reparto.miembros(con, todos=True) if op.es_grupo(con) else []
        return render_template("proyecto_ficha.html", r=r, p=r["proyecto"], TIPOS=pr.TIPOS, ESTADOS=pr.ESTADOS,
                               nombres_partida=nombres, miembros=miembros, es_grupo=op.es_grupo(con),
                               tareas=pr.tareas(con, id_p), documentos=pr.documentos(con, id_p),
                               carpeta=_carpeta(), bolsas={b["codigo"]: b["nombre"] for b in op.bolsas(con, todas=True)})

    @app.post("/proyectos/<id_p>/datos")
    def proyecto_datos(id_p):
        f = request.form
        ejecutar(pr.cambiar, con, id_p, f.get("nombre", ""), f.get("tipo", ""), f.get("desde"), f.get("hasta"),
                 f.get("notas"), f.get("estado", ""), ok="Proyecto guardado.")
        return volver()

    @app.post("/proyectos/<id_p>/partida")
    def proyecto_partida(id_p):
        _proyecto(id_p)
        ejecutar(pr.anadir_partida, con, id_p, request.form.get("partida", ""), request.form.get("previsto", ""),
                 ok="Partida añadida.")
        return volver()

    @app.post("/proyectos/<id_p>/previsto")
    def proyecto_previsto(id_p):
        _proyecto(id_p)

        def guardar():
            for x in pr.partidas(con, id_p):
                texto = request.form.get(f"previsto:{x['id']}")
                if texto is not None:
                    pr.cambiar_previsto(con, x["id"], texto)
        ejecutar(guardar, ok="Presupuesto guardado.")
        return volver()

    @app.post("/proyectos/<id_p>/reparto")
    def proyecto_reparto(id_p):
        _proyecto(id_p)
        if request.form.get("accion") == "quitar":
            ejecutar(pr.fijar_reparto, con, id_p, None, ok="El proyecto vuelve al reparto de los miembros.")
        else:
            valores = {m["codigo"]: request.form.get(f"pct:{m['codigo']}", "")
                       for m in grupo_reparto.miembros(con, todos=True)}
            ejecutar(pr.fijar_reparto, con, id_p, valores, ok="Reparto del proyecto guardado.")
        return volver()

    @app.post("/proyectos/<id_p>/tarea")
    def proyecto_tarea(id_p):
        _proyecto(id_p)
        ejecutar(pr.anadir_tarea, con, id_p, request.form.get("texto", ""), request.form.get("fecha"),
                 ok="Tarea añadida.")
        return volver()

    @app.post("/proyectos/tarea/<id_tarea>")
    def proyecto_tarea_marcar(id_tarea):
        if not con.execute("SELECT 1 FROM proyecto_tareas WHERE id = ?", (id_tarea,)).fetchone():
            abort(404)
        ejecutar(pr.marcar_tarea, con, id_tarea, request.form.get("hecha") == "1")
        return volver()

    @app.post("/proyectos/<id_p>/documento")
    def proyecto_documento_subir(id_p):
        _proyecto(id_p)
        archivo = request.files.get("archivo")
        if not archivo or not archivo.filename:
            flash("Elige un archivo.", "error")
            return volver()
        contenido = archivo.read(MAXIMO_SUBIDA + 1)
        ejecutar(pr.subir, con, id_p, archivo.filename, contenido, _carpeta(), ok="Documento guardado.")
        return volver()

    @app.get("/proyectos/documento/<id_documento>")
    def proyecto_documento(id_documento):
        try:
            ruta = pr.ruta_documento(con, id_documento, _carpeta())
        except DatoInvalido:
            abort(404)
        if not ruta.is_file():
            abort(404)
        en_linea = Path(ruta).suffix.lower() in pr.SE_VEN_EN_LINEA
        respuesta = send_file(ruta, as_attachment=not en_linea, download_name=ruta.name)
        respuesta.headers["Content-Security-Policy"] = "sandbox"
        return respuesta
