"""P19: comunicaciones (rutas). La petición de consentimiento desde la ficha del cliente es del módulo `clientes`;
las peticiones pendientes, la plantilla y la lista para boletines están en Protección de datos (`configuracion`), y
sacar la lista, que lleva nombres y correos sin cifrar, solo lo hace un socio (`permisos.SOLO_SOCIOS`)."""

from __future__ import annotations

from flask import current_app, flash, request

from .. import bd, comunicaciones


def registrar(app, con, ejecutar, volver):

    app.jinja_env.globals.update(
        PETICIONES_PENDIENTES=lambda: comunicaciones.pendientes(con),
        PETICIONES_DE=lambda id_t: comunicaciones.de_tercero(con, id_t),
        LISTA_BOLETIN=lambda: comunicaciones.lista_boletin(con),
        PLANTILLA_PETICION=lambda: comunicaciones.plantilla(con),
        CLASES_PEDIBLES=comunicaciones.CLASES_PEDIBLES, HUECOS_PETICION=comunicaciones.HUECOS_PETICION,
        AVISO_BOLETIN=comunicaciones.AVISO_BOLETIN, DIAS_RECORDATORIO=comunicaciones.DIAS_RECORDATORIO)

    @app.post("/terceros/<id_tercero>/peticion-consentimiento")
    def tercero_peticion_consentimiento(id_tercero):
        ejecutar(comunicaciones.pedir, con, id_tercero, request.form.getlist("clases"), bd.usuario_actual.get(),
                 ok="Petición preparada en un borrador de Outlook: revísala y envíala tú desde allí. Cuando conteste, "
                    "anota su respuesta aquí, en «Protección de datos».")
        return volver()

    @app.post("/configuracion/proteccion-datos/peticiones/<id_peticion>/recordar")
    def proteccion_datos_peticion_recordar(id_peticion):
        ejecutar(comunicaciones.recordar, con, id_peticion,
                 ok="Recordatorio preparado en un borrador de Outlook: revísalo y envíalo tú.")
        return volver()

    @app.post("/configuracion/proteccion-datos/peticiones/<id_peticion>/cerrar")
    def proteccion_datos_peticion_cerrar(id_peticion):
        ejecutar(comunicaciones.cerrar, con, id_peticion, request.form.get("nota"), ok="Petición cerrada.")
        return volver()

    @app.post("/configuracion/proteccion-datos/plantilla-peticion")
    def proteccion_datos_plantilla_peticion():
        ejecutar(comunicaciones.guardar_plantilla, con, request.form.get("asunto", ""), request.form.get("cuerpo", ""),
                 ok="Plantilla de la petición guardada.")
        return volver()

    @app.post("/configuracion/proteccion-datos/boletin")
    def proteccion_datos_boletin():
        resultado, ok = ejecutar(comunicaciones.exportar_boletin, con, current_app.config.get("CARPETA_EXPORTACIONES"))
        if ok:
            destino, n = resultado
            flash(f"Lista para boletines con {n} contacto{'s' if n != 1 else ''}: {destino}. "
                  + comunicaciones.AVISO_BOLETIN, "importante")
        return volver()
