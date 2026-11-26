"""P20, parte 1: lo que llega desde el móvil por carpetas (rutas).

- Horas → «Horas desde el móvil»: partes de horas y fichajes de la jornada por archivo. Módulo `horas`.
- Encargos → «Visitas desde el móvil»: fotos y notas de voz al diario de obra. Módulo `obra` (endpoints
  «encargos_…»); el expediente elegido va en el campo `expediente`, que la protección de peticiones comprueba.

- Agenda → «Hoja del día»: un archivo HTML para consultar en el móvil. Módulo `agenda`.
- Importación de datos → «Desde el móvil»: la guía con los pasos de cada cosa. Libre, como Inicio.

Cada uno ve y apunta solo su archivo; los socios, el de cualquiera. Los `GET` solo leen la carpeta de entrada.
"""

from __future__ import annotations

from datetime import date

from flask import abort, current_app, flash, render_template, request

from .. import bd, fotos, hoja_dia
from .. import movil_archivos as ma
from .. import usuarios as us
from .. import visitas_movil as vm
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

    # --- Visitas: fotos y notas de voz al diario de obra (módulo obra) ---

    @app.get("/encargos/visitas-movil")
    def encargos_visitas_movil():
        lista = vm.pendientes(_recibidos())
        filtro, params = us.filtro_expedientes(con, bd.usuario_actual.get())
        visibles = con.execute("SELECT e.id, e.codigo, e.titulo FROM expedientes e WHERE e.estado NOT IN ('rechazado',"
                               f" 'archivado'){filtro} ORDER BY e.codigo DESC", params).fetchall()
        propuesto = fotos.propuesta(con, [f["fecha"] for f in lista], {e["id"] for e in visibles}) if lista else None
        return render_template("visitas_movil.html", pendientes=lista, expedientes=visibles, propuesto=propuesto,
                               entrada=vm.entrada(_recibidos()), hay_carpeta=bool(carpeta_documentos),
                               fecha=vm.fecha_propuesta(lista))

    @app.post("/encargos/visitas-movil/recoger")
    def encargos_visitas_movil_recoger():
        f = request.form
        res, ok = ejecutar(vm.recoger, con, f.get("expediente", ""), carpeta_documentos, _recibidos(),
                           f.getlist("archivo"), texto=f.get("texto", ""), fecha=f.get("fecha"),
                           asistentes=f.get("asistentes"), proxima_visita=f.get("proxima_visita"))
        if ok:
            flash(f"Visita anotada en el diario de obra con {res['fotos']} foto(s) y {res['audios']} nota(s) de voz.",
                  "ok")
            for nombre in res["sin_mover"]:
                flash(f"«{nombre}» está en el diario, pero no se ha podido apartar de la carpeta de entrada: "
                      "quítalo a mano para no recogerlo otra vez.", "error")
        return volver()

    # --- Guía «Desde el móvil»: libre como Inicio (solo pasos; cada apartado, si se tiene su módulo) ---

    @app.get("/movil")
    def movil_guia():
        usuario = bd.usuario_actual.get() or ""
        recibidos = _recibidos()
        mes = date.today().strftime("%Y-%m")
        niveles = us.permisos(con, usuario) if usuario else {}
        entrada = (ma.carpeta(recibidos).parent if recibidos else None)
        rutas_equipo = {"entrada": entrada, "fotos": fotos.entrada(recibidos), "visitas": vm.entrada(recibidos),
                        "whatsapp": entrada / "WhatsApp" if entrada else None,
                        "hoja": hoja_dia.estado(con, current_app.config.get("CARPETA_EXPORTACIONES"), usuario)["ruta"]
                        if niveles.get("agenda", 0) >= 1 else None}
        return render_template("movil_guia.html", rutas=rutas_equipo,
                               archivo_horas=f"horas_{usuario}_{mes}.txt", archivo_jornada=f"jornada_{usuario}_{mes}.txt")

    # --- Hoja del día (módulo agenda) ---

    @app.get("/agenda/hoja")
    def agenda_hoja():
        return render_template("hoja_dia.html", estado=hoja_dia.estado(
            con, current_app.config.get("CARPETA_EXPORTACIONES"), bd.usuario_actual.get()))

    @app.post("/agenda/hoja")
    def agenda_hoja_hacer():
        usuario = bd.usuario_actual.get()
        con_cifras = bool(request.form.get("cifras"))
        if con_cifras and not us.es_socio(con, usuario):
            abort(403)
        res, ok = ejecutar(hoja_dia.generar, con, usuario, current_app.config.get("CARPETA_EXPORTACIONES"),
                           con_cifras=con_cifras)
        if ok:
            flash(f"Hoja del día hecha: {res}. " + ("Lleva cifras económicas y no va cifrada: guárdala con cuidado."
                                                    if con_cifras else "No lleva cifras económicas."), "ok")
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
