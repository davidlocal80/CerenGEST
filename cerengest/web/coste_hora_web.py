"""Bloque «Coste hora de {año}» de Calculadora y tarifas anuales (P3, C5)."""

from __future__ import annotations

from datetime import date

from flask import flash, redirect, request, url_for

from .. import coste_hora, personas


def contexto(con, anio: int, con_propuesta: bool) -> dict:
    origen = coste_hora.origen_directos(con, anio)
    propios = personas.costes(con, anio)
    hay_persona = {f["persona_id"] for f in propios}
    if not propios and origen and origen[0] == "personas":
        hay_persona = {f["persona_id"] for f in personas.costes(con, origen[1])}
    anio_ind = coste_hora.anio_indirectos(con, anio)
    return {
        "origen": origen,
        "directos_propios": [{**dict(f), "coste_hora": personas.coste_hora_persona(f)} for f in propios],
        # Los de un año anterior se enseñan editables: al guardar, se copian a este año (P3B).
        "heredados": ([{**dict(f), "coste_hora": personas.coste_hora_persona(f)}
                       for f in personas.costes(con, origen[1])]
                      if origen and origen[0] == "personas" and origen[1] != anio else []),
        "sin_coste": [p for p in personas.del_estudio(con) if p["activo"] and p["id"] not in hay_persona],
        "calculadora": coste_hora.coste_personal(con, anio) if origen and origen[0] == "calculadora" else [],
        "anio_indirectos": anio_ind,
        "indirectos": [{**dict(f), "anual": coste_hora.anual(f)} for f in coste_hora.indirectos(con, anio)],
        "periodicidades": list(coste_hora.PERIODICIDADES),
        "propuesta": coste_hora.propuesta(con, anio - 1, anio) if con_propuesta else None,
        "profesionales": coste_hora.profesionales(con, anio - 1) if con_propuesta else None,
    }


def registrar(app, con, ejecutar, volver):
    def _anio():
        try:
            return int(request.form.get("anio") or date.today().year)
        except ValueError:
            return date.today().year

    def _a_coste(anio, **extra):
        # Se vuelve a la misma pantalla y altura (P3B); sin `Referer`, al bloque del año.
        if request.referrer:
            return volver()
        return redirect(url_for("calculadora_config", anio=anio, **extra) + "#coste-hora")

    @app.post("/calculadora/coste/copiar")
    def calculadora_coste_copiar():
        anio = _anio()
        hechos, ok = ejecutar(coste_hora.copiar_del_anterior, con, anio)
        if ok:
            flash(f"Copiados a {anio}: {hechos['personas'] + hechos['calculadora']} costes de personal y "
                  f"{hechos['indirectos']} indirectos.", "ok")
        return _a_coste(anio)

    def _avisar_copia(anio_origen, anio, ok):
        """Tras el primer cambio en un año que heredaba, dice de dónde se han copiado sus costes (P3B)."""
        if ok and anio_origen:
            flash(f"Copiados a {anio} los costes de {anio_origen} para poder cambiarlos.", "ok")

    def _origen_si_hereda(tabla, anio):
        if not coste_hora.hereda(con, tabla, anio):
            return None
        return con.execute(f"SELECT MAX(anio) FROM {tabla} WHERE anio < ?", (anio,)).fetchone()[0]

    @app.post("/calculadora/coste/persona")
    def calculadora_coste_persona():
        f, anio = request.form, _anio()
        origen = _origen_si_hereda("personas_coste", anio)
        if f.get("quitar"):
            ejecutar(coste_hora.quitar_coste_persona, con, f.get("persona_id", ""), anio, ok="Quitado.")
        else:
            _, ok = ejecutar(coste_hora.guardar_coste_persona, con, f.get("persona_id", ""), anio,
                             f.get("coste_anual", ""), f.get("jornada_h", ""), f.get("pct_facturable", ""),
                             ok="Coste guardado.")
            _avisar_copia(origen, anio, ok)
        return _a_coste(anio)

    @app.post("/calculadora/coste/indirecto")
    def calculadora_coste_indirecto():
        f, anio = request.form, _anio()
        origen = _origen_si_hereda("calc_coste_indirecto", anio)
        if f.get("quitar"):
            _, ok = ejecutar(coste_hora.quitar_indirecto, con, f.get("id", ""), anio, ok="Concepto quitado.")
        else:
            _, ok = ejecutar(coste_hora.guardar_indirecto, con, f.get("id") or None, anio, f.get("concepto", ""),
                             f.get("importe", ""), f.get("periodicidad", ""), ok="Guardado.")
        _avisar_copia(origen, anio, ok)
        return _a_coste(anio)

    @app.post("/calculadora/coste/aceptar")
    def calculadora_coste_aceptar():
        f, anio = request.form, _anio()
        if f.get("clave") == "asesoria_profesionales":
            ejecutar(coste_hora.aceptar_asesoria, con, anio, anio - 1, f.getlist("tercero"),
                     ok="Asesoría actualizada con los proveedores marcados.")
        else:
            try:
                importe = int(f.get("importe_cent", ""))
            except ValueError:
                importe = None
            if importe is None:
                flash("Importe no válido.", "error")
            else:
                ejecutar(coste_hora.aceptar_linea, con, anio, f.get("clave", ""), importe, ok="Línea aceptada.")
        return _a_coste(anio, propuesta=1)
