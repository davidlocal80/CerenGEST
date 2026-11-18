"""Configuración → Copias y claves (P5, tarea 6). Solo socios (endpoints «copia…», «exportar…»)."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

from flask import abort, flash, g, redirect, render_template, request, url_for

from .. import bd, claves, copias, entidad
from .. import sincronizacion as sync
from .. import sync_rotacion as rotacion
from .. import usuarios as us


def registrar(app, con, ejecutar, volver, *, clave=None, carpeta_copias=None, carpeta_copias2=None,
              carpeta_exportaciones=None, sincronizador=None):
    def id_entidad():
        return entidad.info(con).id

    def copia_elegida():
        """La copia del formulario, siempre una de la lista de esta entidad (nunca una ruta cualquiera)."""
        nombre = request.form.get("copia", "")
        for c in copias.listar(carpeta_copias, id_entidad()) if carpeta_copias else []:
            if c.ruta.name == nombre:
                return c
        abort(404)

    @app.get("/copias")
    def copias_pantalla():
        ident = id_entidad()
        lista = copias.listar(carpeta_copias, ident) if carpeta_copias else []
        segunda = {c.ruta.name for c in copias.listar(carpeta_copias2, ident)} if carpeta_copias2 else set()
        avisos = copias.avisos(con, carpeta_copias, carpeta_copias2)
        disco = copias.aviso_mismo_disco(entidad.ruta_de(con).parent, carpeta_copias, carpeta_copias2)
        if disco:
            avisos.append(disco)
        return render_template("copias.html", copias=lista, segunda=segunda, avisos=avisos, hay_clave=bool(clave),
                               carpeta_copias=carpeta_copias, carpeta_copias2=carpeta_copias2,
                               carpeta_exportaciones=carpeta_exportaciones, pendiente=copias.pendiente(ident),
                               probada=copias.fecha_probada(con),
                               rotacion_preparada=bool(clave) and rotacion.pendiente(con) is not None,
                               vinculada=sync.configuracion(con) is not None)

    @app.post("/copias/ahora")
    def copia_ahora():
        if not (clave and carpeta_copias):
            abort(404)
        copia, ok = ejecutar(copias.hacer_copia, con, carpeta_copias, clave)
        if ok:
            copias.rotar(carpeta_copias, id_entidad())
            flash(f"Copia hecha y verificada: {copia.ruta.name}", "ok")
            aviso = copias.duplicar_ultima(carpeta_copias, carpeta_copias2, id_entidad())
            if aviso:
                flash(aviso, "error")
        return volver()

    @app.post("/copias/probar")
    def copias_probar():
        if not clave:
            abort(404)
        c = copia_elegida()
        resultado, ok = ejecutar(copias.probar, c.ruta, clave, entidad.ruta_de(con).parent)
        if ok:
            flash(copias.texto_prueba(resultado), "ok" if resultado["bien"] else "error")
            if resultado["bien"]:
                copias.marcar_probada(con)
        return volver()

    @app.post("/copias/restaurar")
    def copias_restaurar():
        if not clave:
            abort(404)
        c = copia_elegida()
        info = entidad.info(con)
        escrito = request.form.get("confirmacion", "").strip().casefold()
        if escrito not in (info.nombre.casefold(), info.id.casefold()):
            flash(f"Para restaurar, escribe el nombre de la entidad: «{info.nombre}».", "error")
            g.campo_error = "confirmacion"
            flash("confirmacion", "campo")
            return volver()
        _, ok = ejecutar(copias.dejar_pendiente, info.id, c.ruta)
        if ok:
            flash(f"Restauración de la copia {c.ruta.name} preparada. Cierra CerenGEST y vuelve a abrirlo: se hará "
                  "antes de abrir la entidad. Lo que apuntes hasta entonces se perderá (la base de ahora queda "
                  "apartada).", "ok")
        return volver()

    @app.post("/copias/restaurar/anular")
    def copias_restaurar_anular():
        copias.anular_pendiente(id_entidad())
        flash("Restauración anulada.", "ok")
        return volver()

    @app.post("/exportar/contrasena")
    def exportar_contrasena():
        if not carpeta_exportaciones:
            abort(404)
        contrasena = request.form.get("contrasena", "")
        if contrasena != request.form.get("repetida", ""):
            flash("Las dos contraseñas no coinciden.", "error")
            return volver()
        destino = carpeta_exportaciones / f"{id_entidad()}_{datetime.now():%Y-%m-%d_%H%M%S}.cgexp"
        ejecutar(copias.exportar_con_contrasena, con, destino, contrasena,
                 ok=f"Exportada con contraseña a {destino}. Sin esa contraseña no se puede abrir.")
        return volver()

    @app.post("/exportar/excel")
    def exportar_excel():
        if not carpeta_exportaciones:
            abort(404)
        destino = carpeta_exportaciones / f"{id_entidad()}_{datetime.now():%Y-%m-%d_%H%M%S}.xlsx"
        ejecutar(copias.exportar_excel, con, destino,
                 ok=f"Exportado sin cifrar a {destino}. Guárdalo con cuidado.")
        return volver()

    @app.post("/exportar/sqlite")
    def exportar_sqlite():
        if not carpeta_exportaciones:
            abort(404)
        destino = carpeta_exportaciones / f"{id_entidad()}_{datetime.now():%Y-%m-%d_%H%M%S}_sin_cifrar.sqlite"
        ejecutar(copias.exportar_sin_cifrar, con, destino,
                 ok=f"Exportado sin cifrar a {destino}. Guárdalo con cuidado.")
        return volver()

    @app.post("/copias/clave-de-recuperacion")
    def copias_recuperacion():
        """Enseña la clave maestra para imprimirla. Pide la contraseña del socio (la página no se guarda en caché:
        cabecera no-store de todas las páginas)."""
        if not clave:
            abort(404)
        yo = us.obtener(con, bd.usuario_actual.get() or "") or abort(403)
        if not yo["contrasena"]:
            flash("Para ver la clave de recuperación, ponte antes una contraseña en «Mi contraseña».", "error")
            return redirect(url_for("copias_pantalla"))
        if not us.comprobar_contrasena(con, yo["id"], request.form.get("contrasena", "")):
            flash("La contraseña no es correcta.", "error")
            g.campo_error = "contrasena"
            flash("contrasena", "campo")
            return redirect(url_for("copias_pantalla"))
        return render_template("recuperacion_imprimir.html", recuperacion=claves.a_recuperacion(clave),
                               fecha=datetime.now())

    # --- Cambiar la clave maestra (P6 · B5) ---
    def comprobar_contrasena() -> bool:
        yo = us.obtener(con, bd.usuario_actual.get() or "") or abort(403)
        if not yo["contrasena"]:
            flash("Para cambiar la clave de la entidad, ponte antes una contraseña en «Mi contraseña».", "error")
            return False
        if not us.comprobar_contrasena(con, yo["id"], request.form.get("contrasena", "")):
            flash("La contraseña no es correcta.", "error")
            g.campo_error = "contrasena"
            flash("contrasena", "campo")
            return False
        return True

    @app.post("/copias/clave-maestra/preparar")
    def copia_maestra_preparar():
        """Genera la clave nueva y la enseña para imprimirla; aún no cambia nada."""
        if not clave:
            abort(404)
        if not comprobar_contrasena():
            return redirect(url_for("copias_pantalla"))
        texto, ok = ejecutar(rotacion.preparar, con, quien=bd.usuario_actual.get())
        if not ok:
            return redirect(url_for("copias_pantalla"))
        return render_template("clave_maestra_nueva.html", recuperacion=texto, fecha=datetime.now())

    @app.post("/copias/clave-maestra/confirmar")
    def copia_maestra_confirmar():
        if not clave:
            abort(404)
        actual = claves.leer_de_almacen(id_entidad()) or clave

        def cambiar():
            if sincronizador is not None:
                with sincronizador._cerrojo:        # nunca a la vez que la sincronización en segundo plano
                    return rotacion.confirmar(con, actual, request.form.get("control", ""),
                                              quien=bd.usuario_actual.get())
            return rotacion.confirmar(con, actual, request.form.get("control", ""), quien=bd.usuario_actual.get())

        resultado, ok = ejecutar(cambiar)
        if ok:
            texto = (f"Clave de la entidad cambiada: los diarios siguen en la generación {resultado['generacion']} y "
                     "los demás equipos de socio pasan a ella al sincronizar. Cierra la entidad y vuelve a abrirla en "
                     "este equipo para que las copias usen la clave nueva.")
            if resultado["sin_paquete"]:
                texto += (" Estos equipos no han podido recibirla y tendrán que unirse con la clave de recuperación "
                          "nueva: " + ", ".join(resultado["sin_paquete"]) + ".")
            flash(texto, "ok")
        else:
            return render_template("clave_maestra_nueva.html", recuperacion=rotacion.pendiente(con),
                                   fecha=datetime.now())
        return redirect(url_for("copias_pantalla"))

    @app.post("/copias/clave-maestra/anular")
    def copia_maestra_anular():
        rotacion.anular(con)
        flash("Cambio de clave anulado: la clave de la entidad sigue siendo la de siempre.", "ok")
        return redirect(url_for("copias_pantalla"))

    @app.post("/copias/clave-local")
    def copias_clave_local():
        _, ok = ejecutar(entidad.rotar_clave_local, con, entidad.ruta_de(con),
                         ok="Clave de este equipo cambiada. La clave de recuperación sigue siendo la misma.")
        return volver()
