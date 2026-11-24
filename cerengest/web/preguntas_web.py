"""P19: «Preguntar a los datos» (rutas). Módulo `paneles` (endpoints «panel_preguntar…»); cada vista exige además
su módulo (`preguntas.permitidas`). Quien solo ve sus expedientes asignados no la usa.

Preguntar (POST) es lo único que llama a Claude y lo único que escribe (la anotación de la pregunta). Ver un resultado
(GET) vuelve a ejecutar aquí la consulta ya comprobada, en solo lectura y sin llamar a Claude."""

from __future__ import annotations

from flask import Response, abort, redirect, render_template, request, url_for

from .. import bd, preguntas
from .. import usuarios as us
from ..terceros import DatoInvalido


def registrar(app, con, ejecutar, volver):

    def quien() -> tuple[str | None, dict]:
        usuario = bd.usuario_actual.get()
        if us.expedientes_visibles(con, usuario) is not None:
            abort(403)
        return usuario, us.permisos(con, usuario or "")

    @app.get("/panel/preguntar")
    def panel_preguntar():
        usuario, niveles = quien()
        resultado, error = None, None
        if request.args.get("ver"):
            fila = con.execute("SELECT * FROM preguntas_datos WHERE id = ?", (request.args["ver"],)).fetchone()
            if fila is None or fila["usuario_id"] != usuario:
                abort(404)
            if fila["estado"] == "ejecutada":
                try:
                    resultado = preguntas.repetir(con, fila["id"], niveles, usuario)
                except DatoInvalido as exc:
                    error = str(exc)
            else:
                resultado = {"id": fila["id"], "pregunta": fila["pregunta"], "consulta": fila["consulta"],
                             "explicacion": fila["explicacion"], "columnas": [], "filas": [], "recortado": False,
                             "error": fila["motivo"]}
        return render_template("preguntar.html", vistas=preguntas.permitidas(niveles), resultado=resultado,
                               error=error, recientes=preguntas.recientes(con, usuario), AVISO=preguntas.AVISO,
                               no_disponible=preguntas.disponible(), TOPE=preguntas.TOPE_FILAS,
                               titulo_columna=preguntas.titulo_columna, celdas=preguntas.celdas,
                               es_importe=preguntas.es_importe)

    @app.post("/panel/preguntar")
    def panel_preguntar_enviar():
        usuario, niveles = quien()
        resultado, ok = ejecutar(preguntas.preguntar, con, request.form.get("pregunta", ""), niveles, usuario)
        if ok:
            return redirect(url_for("panel_preguntar", ver=resultado["id"]))
        return volver()

    @app.get("/panel/preguntar/<id_pregunta>/excel")
    def panel_preguntar_excel(id_pregunta):
        usuario, niveles = quien()
        try:
            resultado = preguntas.repetir(con, id_pregunta, niveles, usuario)
        except DatoInvalido:
            abort(404)
        return Response(preguntas.excel(resultado), headers={
            "Content-Disposition": "attachment; filename=pregunta.xlsx", "Content-Security-Policy": "sandbox"},
            mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
