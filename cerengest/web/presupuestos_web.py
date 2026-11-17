"""Gestión → Presupuestos: registro filtrable, totales, exportación a Excel y estadísticas (P3, C7a)."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

from flask import abort, flash, render_template, request

from .. import bd
from .. import categorias as cat
from .. import presupuestos as pres
from .. import registro_presupuestos as reg
from .. import usuarios as us


def registrar(app, con, ejecutar, volver, carpeta_exportaciones: Path | None = None):
    def _filtros(origen) -> dict:
        return {k: (origen.get(k) or "").strip() for k in reg.FILTROS}

    def _filas(filtros):
        sql_alcance, params = us.filtro_expedientes(con, bd.usuario_actual.get())
        return reg.filas(con, filtros, sql_alcance, params)

    @app.get("/presupuestos")
    def presupuestos():
        filtros = _filtros(request.args)
        usuario = bd.usuario_actual.get()
        lista = _filas(filtros)
        visibles = us.expedientes_visibles(con, usuario)
        pendientes = [p for p in pres.pendientes_respuesta(con, 15) if visibles is None or p["expediente_id"] in visibles]
        return render_template("presupuestos.html", presupuestos=lista[:300], hay_mas=len(lista) > 300,
                               totales=reg.totales(lista), filtros=filtros, opciones=reg.opciones(con),
                               categorias=cat.lista(con, todas=True), pendientes=pendientes,
                               estadisticas=pres.estadisticas(con) if visibles is None else None,
                               caducado=pres.caducado, puede_exportar=carpeta_exportaciones is not None)

    @app.post("/presupuestos/exportar")
    def presupuestos_exportar():
        if not carpeta_exportaciones:
            abort(404)
        from .fase2 import ETIQUETAS_PRESUPUESTO

        destino = carpeta_exportaciones / f"registro_presupuestos_{datetime.now():%Y-%m-%d_%H%M%S}.xlsx"
        lista = _filas(_filtros(request.form))
        _, ok = ejecutar(reg.exportar_excel, lista, destino, ETIQUETAS_PRESUPUESTO)
        if ok:
            flash(f"Exportados {len(lista)} presupuestos a {destino}.", "ok")
        return volver()
