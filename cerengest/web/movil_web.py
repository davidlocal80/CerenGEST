"""P20, parte 1: lo que llega desde el móvil por carpetas (rutas).

- Horas → «Horas desde el móvil»: partes de horas (y fichajes) por archivo. Módulo `horas`.

Cada uno ve y apunta solo su archivo; los socios, el de cualquiera. Los `GET` solo leen la carpeta de entrada.
"""

from __future__ import annotations

from datetime import date

from flask import abort, current_app, flash, render_template, request

from .. import bd
from .. import movil_archivos as ma
from .. import usuarios as us
from ..terceros import DatoInvalido


def registrar(app, con, ejecutar, volver, carpeta_documentos=None):

    def _quien() -> tuple[str, bool]:
        """(usuario cuyo archivo se mira, si quien mira es socio). Solo un socio puede mirar el de otra persona."""
        actual = bd.usuario_actual.get()
        socio = us.es_socio(con, actual)
        de = (request.values.get("de") or "").strip()
        if not socio or not de or de == actual:
            return actual, socio
        if us.obtener(con, de) is None:
            abort(404)
        return de, socio

    def _mes() -> str:
        return (request.values.get("mes") or "").strip() or date.today().strftime("%Y-%m")

    def _recibidos():
        return current_app.config.get("CARPETA_RECIBIDOS")

    def _propuesta(funcion, usuario, mes):
        try:
            return funcion(con, _recibidos(), usuario, mes), None
        except DatoInvalido as exc:
            return None, str(exc)

    @app.get("/horas/movil")
    def horas_movil():
        usuario, socio = _quien()
        mes = _mes()
        horas, error_horas = _propuesta(ma.leer_horas, usuario, mes)
        jornada, error_jornada = _propuesta(ma.leer_jornada, usuario, mes)
        con_persona = {f[0] for f in con.execute("SELECT usuario_id FROM personas_equipo WHERE usuario_id IS NOT NULL")}
        return render_template(
            "movil_horas.html", mes=mes, de=usuario, socio=socio, horas=horas, error_horas=error_horas,
            jornada=jornada, error_jornada=error_jornada,
            carpeta=ma.carpeta(_recibidos()), ESTADOS=ma.ESTADOS,
            usuarios=[u for u in us.lista(con, activos=True) if u["id"] in con_persona or u["id"] == usuario]
            if socio else [])

    @app.post("/horas/movil/crear")
    def horas_movil_crear():
        usuario, _ = _quien()
        res, ok = ejecutar(ma.crear_archivo_horas, con, _recibidos(), usuario, _mes())
        if ok:
            flash(f"Creado {res.name} en la carpeta de entrada. Ya se puede rellenar desde el móvil.", "ok")
        return volver()

    @app.post("/horas/movil/apuntar")
    def horas_movil_apuntar():
        usuario, _ = _quien()
        res, ok = ejecutar(ma.apuntar_horas, con, _recibidos(), usuario, _mes(), request.form.get("huella", ""))
        if ok:
            flash(f"{res['apuntadas']} parte(s) de horas apuntados."
                  + (f" Quedan {res['errores']} línea(s) sin entender: corrígelas en el archivo." if res["errores"]
                     else ""), "ok")
        return volver()

    @app.post("/horas/movil/jornada/crear")
    def horas_movil_jornada_crear():
        usuario, _ = _quien()
        res, ok = ejecutar(ma.crear_archivo_jornada, con, _recibidos(), usuario, _mes())
        if ok:
            flash(f"Creado {res.name} en la carpeta de entrada.", "ok")
        return volver()

    @app.post("/horas/movil/jornada/apuntar")
    def horas_movil_jornada_apuntar():
        usuario, socio = _quien()
        if not socio:               # como en «Registro de jornada»: añadir o corregir un fichaje después es de un socio
            abort(403)
        res, ok = ejecutar(ma.apuntar_jornada, con, _recibidos(), usuario, _mes(), request.form.get("huella", ""))
        if ok:
            flash(f"Registro de jornada: {res['anadidos']} día(s) añadidos y {res['corregidos']} corregidos. "
                  "Lo anterior queda en el historial.", "ok")
        return volver()
