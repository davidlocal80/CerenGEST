"""P18: producción del mes (rutas). Módulo `honorarios` (endpoints «contabilidad_produccion…»), aunque vive en el
área de Contabilidad: es información de gestión y no genera asientos."""

from __future__ import annotations

from datetime import date

from flask import abort, flash, redirect, render_template, request, url_for

from .. import bd, produccion
from .. import usuarios as us
from ..terceros import DatoInvalido


def registrar(app, con, ejecutar, volver):

    def alcance():
        return us.filtro_expedientes(con, bd.usuario_actual.get())

    def obra_en_curso(anio: int) -> dict:
        """Para la pantalla del cierre del ejercicio: la obra en curso al 31 de diciembre."""
        sql, params = alcance()
        return produccion.obra_en_curso_al(con, date(int(anio), 12, 31), sql, params)

    app.jinja_env.globals.update(OBRA_EN_CURSO=obra_en_curso)

    def _mes_pedido(defecto: str) -> str:
        try:
            return produccion._mes(request.values.get("mes") or defecto)
        except DatoInvalido:
            abort(404)

    @app.get("/contabilidad/produccion")
    def contabilidad_produccion():
        hoy = date.today()
        mes = _mes_pedido(f"{hoy.year:04d}-{hoy.month:02d}")
        sql, params = alcance()
        filas = produccion.del_mes(con, mes, sql, params)
        return render_template("produccion.html", mes=mes, filas=filas, con_propuesta=bool(request.args.get("propuesta")),
                               anterior=produccion.mes_anterior(mes), total=sum(f["producido"] for f in filas))

    @app.post("/contabilidad/produccion")
    def contabilidad_produccion_guardar():
        f = request.form
        mes = _mes_pedido("")
        sql, params = alcance()
        hitos = produccion.hitos(con, sql, params)
        visibles = {h["id"] for h in hitos}
        nombres = {h["id"]: f"{h['codigo']} · {h['nombre']}" for h in hitos}

        def guardar():
            """Toda la pantalla de una vez: si un hito tiene un error, no se guarda ninguno (y se dice cuál)."""
            n = 0
            with bd.transaccion(con):
                for h in visibles:
                    valor = (f.get(f"pct_{h}") or "").strip()
                    if valor:
                        try:
                            produccion.anotar(con, h, mes, valor, f.get(f"nota_{h}"))
                        except DatoInvalido as ex:
                            raise DatoInvalido(f"{nombres[h]}: {ex} No se ha guardado nada.", campo=f"pct_{h}") from ex
                        n += 1
                    elif f.get(f"quitar_{h}"):
                        produccion.quitar(con, h, mes)
            return n

        n, ok = ejecutar(guardar)
        if ok:
            flash(f"Avance de {n} hito{'s' if n != 1 else ''} guardado para {mes}.", "ok")
        return redirect(url_for("contabilidad_produccion", mes=mes))

    @app.get("/contabilidad/produccion/informe")
    def contabilidad_produccion_informe():
        hoy = date.today()
        desde = request.args.get("desde") or f"{hoy.year:04d}-01"
        hasta = request.args.get("hasta") or f"{hoy.year:04d}-{hoy.month:02d}"
        sql, params = alcance()
        try:
            datos = produccion.informe(con, desde, hasta, sql, params)
        except DatoInvalido as ex:
            flash(str(ex), "error")
            return redirect(url_for("contabilidad_produccion_informe"))
        return render_template("produccion_informe.html", d=datos)
