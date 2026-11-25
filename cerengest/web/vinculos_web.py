"""P25: vínculos de esta entidad con otras. Solo en la entidad de una persona (con varias entidades: su comunidad, su
pareja o familia) y en una pareja o familia (con la entidad de cada miembro); en la comunidad sigue la pantalla de P15
en Modelos de impuestos (`persona.endpoint_permitido`). Módulo «configuracion»; vincular, crear el código, anular y
publicar, solo socios."""

from __future__ import annotations

from datetime import date

from flask import abort, flash, render_template, request

from .. import contabilidad as cont
from .. import grupo
from .. import grupo_reparto
from .. import imputaciones as imp
from .. import operaciones as op
from ..terceros import DatoInvalido

MAXIMO_ARCHIVO = 1_000_000


def registrar(app, con, ejecutar, volver):
    recien = {}       # código de un vínculo recién creado: se enseña una vez

    def _anio() -> int:
        try:
            return int(request.args.get("anio") or request.form.get("anio") or date.today().year - 1)
        except ValueError:
            abort(404)

    def _carpeta():
        return app.config.get("CARPETA_EXPORTACIONES")

    @app.get("/configuracion/vinculos")
    def vinculos_pantalla():
        anio, hoy = _anio(), date.today()
        comunes = {"anio": anio, "anios": range(hoy.year, hoy.year - 6, -1), "MOTIVOS": imp.MOTIVOS,
                   "TIPOS": imp.TIPOS, "PERIODOS": imp.NOMBRE_PERIODO, "carpeta": _carpeta()}
        if op.es_grupo(con):
            filas = []
            for m in grupo_reparto.miembros(con):
                try:
                    datos, error = imp.datos_imputacion(con, m["codigo"], anio, "0A"), None
                except DatoInvalido as exc:
                    datos, error = None, str(exc)
                publicada = con.execute(
                    "SELECT * FROM imputaciones WHERE sentido = 'publicada' AND socio = ? AND ejercicio = ?"
                    " AND periodo = '0A' AND estado = 'vigente'", (m["codigo"], anio)).fetchone()
                filas.append({"miembro": m, "vinculo": imp.vinculo_de_socio(con, m["codigo"]), "datos": datos,
                              "error": error, "publicada": publicada,
                              "cambiada": bool(publicada and datos and imp._huella(datos) != publicada["huella"])})
            return render_template("vinculos_grupo.html", filas=filas, identificador=grupo.identificador(con),
                                   codigo_nuevo=recien.pop("codigo", None), **comunes)
        vinculos = [{**dict(v), "cuenta": imp.cuenta_de(v), "saldo": cont.saldo(con, imp.cuenta_de(v))}
                    for v in imp.vinculos(con, "socio")]
        return render_template("vinculos_persona.html", vinculos=vinculos, en_carpeta=imp.en_carpeta(con, _carpeta()),
                               recibidas=imp.recibidas(con, anio, tipo="capital_mobiliario"), **comunes)

    @app.post("/configuracion/vinculos/vincular")
    def vinculos_vincular():
        f = request.form
        ejecutar(imp.vincular_con_comunidad, con, f.get("nombre", ""), f.get("nif", ""), f.get("codigo", ""),
                 f.get("motivo", ""), ok="Vinculada. Ya puedes traer lo que publique y mandarle movimientos.")
        return volver()

    @app.post("/configuracion/vinculos/crear")
    def vinculos_crear():
        f = request.form
        codigo, ok = ejecutar(imp.crear_vinculo, con, f.get("socio", ""), f.get("motivo", ""))
        if ok:
            recien["codigo"] = {"socio": op._bolsa(con, f.get("socio", ""))["nombre"], "codigo": codigo}
        return volver()

    @app.post("/configuracion/vinculos/anular")
    def vinculos_anular():
        ejecutar(imp.anular_vinculo, con, request.form.get("vinculo", ""), ok="Vínculo anulado.")
        return volver()

    @app.post("/configuracion/vinculos/publicar")
    def vinculos_publicar():
        r, ok = ejecutar(imp.publicar, con, request.form.get("socio", ""), _anio(), "0A", _carpeta())
        if ok:
            if r["ruta"] is not None:
                flash(f"Publicado. El archivo para su entidad está en {r['ruta']}.", "ok")
            else:
                flash("Publicado. Este miembro no tiene su entidad vinculada: dale el informe para imprimir.", "ok")
        return volver()

    @app.post("/configuracion/vinculos/traer")
    def vinculos_traer():
        archivo = request.files.get("archivo")
        if archivo and archivo.filename:
            if not archivo.filename.lower().endswith(imp.EXTENSION):
                flash(f"Elige un archivo de otra entidad ({imp.EXTENSION}).", "error")
                return volver()
            crudo = archivo.read(MAXIMO_ARCHIVO + 1)
            if len(crudo) > MAXIMO_ARCHIVO:
                flash("Ese archivo es demasiado grande.", "error")
                return volver()
            r, ok = ejecutar(imp.traer, con, crudo)
        else:
            r, ok = ejecutar(imp.traer_de_carpeta, con, _carpeta(), request.form.get("de_carpeta", ""))
        if ok:
            d = r["datos"]
            flash(f"Traído lo de {d['comunidad']['nombre']} ({imp.NOMBRE_PERIODO[d['periodo']].lower()} de "
                  f"{d['ejercicio']})" + (": sustituye a lo anterior, que queda en el historial." if r["sustituye"]
                                          else "."), "ok")
        return volver()
