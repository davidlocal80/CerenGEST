"""P22: la entrada para Claude. Rutas del módulo `claude` (endpoints «claude_…») y la entrada del puente.

- `/api/claude/<herramienta>`: lo que llama el puente (`claude_puente`), con la clave de este equipo en una
  cabecera. Solo `POST` (anota cada lectura y deja propuestas), sin sesión ni `_token`, como la extensión; nunca
  desde un navegador (una petición con «Origin» se rechaza). Apagada, no responde nada.
- `/este-equipo/claude`: encender, apagar y cambiar la clave (solo socios).
- `/ayuda/claude`: la página de ayuda (libre como las demás ayudas: solo textos y la orden de este equipo).
- `/claude`: la bandeja de propuestas. Confirmar y descartar son de aquí, con sesión y `_token`, como cualquier
  pantalla: el puente no llega a ellas.
"""

from __future__ import annotations

import json

from flask import abort, flash, g, jsonify, redirect, render_template, request, url_for

from .. import aeat_extension as aeat
from .. import bd
from .. import claude_bandeja as cb
from .. import claude_entrada as ce
from .. import claude_puente
from .. import usuarios as us
from .. import visitas_movil as vm
from ..terceros import DatoInvalido


def registrar(app, con, ejecutar, volver, carpeta_documentos=None, carpeta_recibidos=None):
    conexiones = aeat.Conexiones()      # en memoria: «Este equipo» enseña si Claude ha llegado a conectar

    @app.context_processor
    def claude_ctx():
        return {"CLAUDE_ENTRADA": lambda: {**ce.estado(con), "conexion": conexiones.estado(),
                                           "cuando": conexiones.cuando()},
                "CLAUDE_AVISO": ce.AVISO,
                # Inicio: cuántas propuestas esperan (de las que ve quien mira)
                "CLAUDE_RESUMEN": lambda: cb.resumen(con, bd.usuario_actual.get())}

    # --- Encender y apagar (en «Este equipo») ---
    @app.post("/este-equipo/claude")
    def claude_entrada_cambiar():                 # en `permisos.SOLO_SOCIOS`
        accion = request.form.get("accion", "")
        usuario = bd.usuario_actual.get()
        if accion == "encender":
            ejecutar(ce.encender, con, usuario,
                     ok="Entrada para Claude encendida en este equipo. Sigue los pasos de la ayuda para conectarlo.")
        elif accion == "apagar":
            ejecutar(ce.apagar, con, ok="Entrada para Claude apagada: ya no responde a nada.")
        elif accion == "clave":
            ejecutar(ce.cambiar_clave, con, usuario,
                     ok="Clave cambiada. Claude la toma sola la próxima vez que llame: no hay que copiarla.")
        return redirect(url_for("este_equipo"))

    # --- Ayuda: qué se le puede pedir, qué no, qué sale del ordenador y cómo se conecta (solo textos) ---
    @app.get("/ayuda/claude")
    def ayuda_claude():
        try:
            puerto = int(request.host.rsplit(":", 1)[1])
        except (IndexError, ValueError):
            puerto = claude_puente.PUERTO
        partes = claude_puente.orden(puerto)
        config = {"mcpServers": {"cerengest": {"command": partes[0], "args": partes[1:]}}}
        return render_template("ayuda_claude.html", config_escritorio=json.dumps(config, indent=2, ensure_ascii=False),
                               orden_claude_code="claude mcp add --transport stdio --scope user cerengest -- "
                                                 + " ".join(f'"{x}"' if " " in x or "\\" in x else x for x in partes))

    # --- La bandeja: ver, corregir, confirmar y descartar ---
    def usuario():
        return bd.usuario_actual.get()

    def propuesta_o_404(id_propuesta):
        try:
            return cb.obtener(con, id_propuesta, usuario())
        except DatoInvalido:
            abort(404)

    def enlace_al_apunte(p) -> str | None:
        """Dónde ver lo que se apuntó al confirmar (si quien mira tiene esa pantalla)."""
        id_e = (p["apuntado"] or {}).get("expediente_id") or p["expediente_id"]
        if p["tabla_creada"] == "obra_diario" and id_e:
            return url_for("encargos_diario", id_expediente=id_e)
        if p["tabla_creada"] == "partes_horas":
            return url_for("horas_pantalla")
        if p["tabla_creada"] == "notas_expediente" and id_e:
            return url_for("expediente", id_expediente=id_e)
        if p["tabla_creada"] == "proformas" and us.puede(con, usuario(), "contabilidad", 1):
            return url_for("contabilidad_facturas")
        if p["tabla_creada"] == "agenda_eventos" and p["id_creado"]:
            return url_for("agenda_anotacion", id_evento=p["id_creado"])
        return None

    @app.get("/claude")
    def claude_propuestas():
        estado = request.args.get("estado", "pendiente")
        estado = estado if estado in cb.ESTADOS else "pendiente"
        socio = us.es_socio(con, usuario())
        return render_template("claude_propuestas.html", estado=estado, propuestas=cb.lista(con, usuario(), estado),
                               estados=cb.ESTADOS, entrada=ce.estado(con), dias_aviso=cb.DIAS_AVISO,
                               # lo que ha leído Claude lo ven los socios (lleva el nombre de quien lo pidió)
                               lecturas=ce.lecturas(con, 30) if socio and request.args.get("lecturas") else None,
                               es_socio_aqui=socio)

    @app.get("/claude/<id_propuesta>")
    def claude_propuesta(id_propuesta, estado_http: int = 200):
        p = propuesta_o_404(id_propuesta)
        accion = ce.ACCIONES[p["accion"]]
        visitas = []
        if p["estado"] == "pendiente" and p["accion"] == "diario_obra" and carpeta_recibidos:
            visitas = vm.pendientes(carpeta_recibidos)
        valores = p["apuntado"] or p["datos"]
        id_e = p["apuntado"]["expediente_id"] if p["apuntado"] else p["expediente_id"]
        return render_template("claude_propuesta.html", p=p, accion=accion, valores=valores,
                               elegido=f"e:{id_e}" if id_e else valores.get("destino", ""),
                               destino=cb.opciones_de_destino(con, usuario(), p), visitas=visitas,
                               puede_apuntar=us.puede(con, usuario(), p["modulo"], 2),
                               hay_carpeta=bool(carpeta_documentos),
                               enlace=enlace_al_apunte(p) if p["estado"] == "confirmada" else None), estado_http

    @app.post("/claude/<id_propuesta>/confirmar")
    def claude_propuesta_confirmar(id_propuesta):
        p = propuesta_o_404(id_propuesta)
        f = request.form
        cambios = {c.nombre: f.get(c.nombre, "") for c in ce.ACCIONES[p["accion"]].campos if c.nombre in f}
        if "destino" in f:
            cambios["destino"] = f.get("destino", "")
        hecho, ok = ejecutar(cb.confirmar, con, id_propuesta, usuario(), cambios, carpeta_documentos=carpeta_documentos,
                             carpeta_recibidos=carpeta_recibidos, adjuntos=f.getlist("archivo"))
        if not ok:
            # La propuesta sigue pendiente y la pantalla se repinta con lo escrito.
            g.previo = {k: v for k, v in f.items() if k != "_token"}
            return claude_propuesta(id_propuesta, 200)
        flash(f"Confirmado y apuntado: {p['accion_nombre'].lower()}"
              + (" (con lo que has corregido)." if hecho["corregido"] else "."), "ok")
        for aviso in hecho["avisos"]:
            flash(aviso, "importante")
        if p["accion"] == "proforma_hito":
            flash("La proforma está en Facturas emitidas, pendiente de factura: su documento se genera allí, "
                  "como siempre.", "importante")
        return redirect(url_for("claude_propuestas"))

    @app.post("/claude/<id_propuesta>/descartar")
    def claude_propuesta_descartar(id_propuesta):
        propuesta_o_404(id_propuesta)
        _, ok = ejecutar(cb.descartar, con, id_propuesta, usuario(),
                         ok="Propuesta descartada: no se ha apuntado nada. Queda en «Descartadas».")
        return redirect(url_for("claude_propuestas")) if ok else redirect(
            url_for("claude_propuesta", id_propuesta=id_propuesta))

    # --- La entrada del puente ---
    @app.post("/api/claude/<herramienta>")
    def api_claude_llamar(herramienta):
        # Un navegador siempre manda «Origin» en un POST: aquí solo llama el puente, que no lo manda.
        if request.headers.get("Origin") is not None or not ce.estado(con)["encendida"]:
            return "", 404                        # apagada, como si no existiera
        acertada = ce.clave_valida(con, request.headers.get(ce.CABECERA))
        conexiones.anotar(acertada)
        if not acertada:
            return "", 401
        argumentos = request.get_json(silent=True) if request.is_json else None
        # Lo que deje la llamada (la propuesta, la lectura anotada) consta en el historial a nombre de quien
        # encendió la entrada.
        bd.fijar_usuario(con, ce.estado(con)["usuario"])
        try:
            return jsonify(ce.llamar(con, herramienta, argumentos, carpeta_recibidos=carpeta_recibidos))
        except ce.EntradaApagada:
            return "", 404
        except ce.HerramientaDesconocida:
            return jsonify({"error": "Esa herramienta no existe en CerenGEST."}), 400
        except DatoInvalido as exc:
            return jsonify({"error": str(exc)}), 422
