"""Superficies y usos del expediente y módulos de PEM en Configuración (P3C, tareas 1 y 2)."""

from __future__ import annotations

from decimal import Decimal

from flask import request

from .. import superficies as sup
from ..expedientes import leer_numero
from ..terceros import DatoInvalido

FILAS_VACIAS = 3


def filas_del_formulario(form, prefijo: str = "s_") -> list[sup.Fila]:
    """Filas de «Superficies y usos» escritas en un formulario (las vacías se ignoran)."""
    filas = []
    for i in range(int(form.get(f"{prefijo}n") or 0)):
        m2 = (form.get(f"{prefijo}m2:{i}") or "").strip()
        if not m2:
            continue
        try:
            valor = leer_numero(m2)
        except Exception as exc:
            raise DatoInvalido(f"Fila {i + 1} de superficies: «{m2}» no es un número.", campo=f"{prefijo}m2:{i}") from exc
        filas.append(sup.Fila(
            tipologia=form.get(f"{prefijo}tipologia:{i}", ""), clase=form.get(f"{prefijo}clase:{i}", ""),
            intervencion=form.get(f"{prefijo}intervencion:{i}", ""), m2=Decimal(valor),
            grado=form.get(f"{prefijo}grado:{i}") or None, concepto=form.get(f"{prefijo}concepto:{i}", ""),
            cerrado_tres_lados=form.get(f"{prefijo}cerrado:{i}") == "1", id=form.get(f"{prefijo}id:{i}") or None))
    return filas


def contexto_modulos(con, anio: int, factor) -> dict:
    """Bloque «Módulos de PEM de {año}» de la calculadora: módulos por clase, coeficientes y mediana de fuentes."""
    from .. import costes

    mediana = {}
    for clase, tipo in (("distribuida", "distribuida"), ("no_distribuida", "no_distribuida")):
        try:
            mediana[clase] = costes.partida(tipo, "unifamiliar_aislada", "media").valor
        except Exception:      # sin fuentes: no se enseña
            mediana[clase] = None
    origen = sup.anio_modulos(con, anio)
    escritos = {c: con.execute("SELECT 1 FROM pem_modulos WHERE clase = ? AND anio <= ?", (c, anio)).fetchone()
                is not None for c in sup.COLEGIOS}
    escritos.update({c: con.execute("SELECT 1 FROM pem_modulos WHERE clase = ? AND anio <= ?", (c, anio)).fetchone()
                     is not None for c in sup.VIRTUAL})
    return {"modulos": sup.modulos(con, anio), "anio_origen": origen, "factor": factor, "mediana": mediana,
            "virtual": sup.modulos_virtual(con, anio),
            "tipologias": sup.tipologias(con, todas=True), "colegios": sup.modulos_colegio(con, anio),
            "colegios_escritos": escritos}


def registrar(app, con, ejecutar, volver):
    app.jinja_env.globals.update(SUP=sup, FILAS_VACIAS_SUPERFICIES=FILAS_VACIAS)

    @app.post("/expedientes/<id_expediente>/superficies")
    def expediente_superficies(id_expediente):
        filas, ok = ejecutar(filas_del_formulario, request.form)
        if ok:
            ejecutar(sup.guardar_filas, con, id_expediente, filas, ok="Superficies guardadas.")
        return volver()

    @app.post("/calculadora/modulos")
    def calculadora_modulos():
        anio = int(request.form.get("anio") or 0) or None
        if anio is None:
            return volver()
        _, ok = ejecutar(sup.guardar_modulos, con, anio,
                         {c: request.form.get(f"modulo:{c}", "") for c in sup.MODULOS_INICIALES})
        if ok:
            _, ok = ejecutar(sup.guardar_modulos_colegio, con, anio,
                             {c: request.form.get(f"colegio:{c}", "") for c in sup.COLEGIOS})
        if ok:
            ejecutar(sup.guardar_modulos_virtual, con, anio,
                     {c: request.form.get(f"virtual:{c}", "") for c in sup.VIRTUAL},
                     ok=f"Módulos de {anio} guardados.")
        return volver()

    @app.post("/calculadora/tipologias")
    def calculadora_tipologias():
        def guardar():
            for t in sup.tipologias(con, todas=True):
                if f"coef:{t['codigo']}" in request.form:
                    sup.guardar_coeficiente(con, t["codigo"], request.form[f"coef:{t['codigo']}"],
                                            request.form.get(f"nombre:{t['codigo']}"),
                                            bool(request.form.get(f"activa:{t['codigo']}")))
        ejecutar(guardar, ok="Tipologías guardadas.")
        return volver()
