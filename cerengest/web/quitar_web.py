"""P24: Configuración → Quitar o eliminar la entidad (rutas de la entidad abierta).

- «Quitar de este equipo» (`quitar_entidad`, libre: cualquier usuario, con su contraseña).
- «Eliminar para todos» (`eliminar_entidad`, solo socios: contraseña, clave de recuperación y, en una entidad real,
  exportación completa antes).

Aquí solo se comprueba y se prepara (sincronizar, copia final, exportación, marca en Dropbox). Lo último, cerrar la
base y borrarla, lo hace el lanzador (`/entidades/quitar`), que es quien tiene la conexión: la pantalla «Último
paso» lleva ese botón. Sin lanzador (pruebas), se queda en ese paso.
"""

from __future__ import annotations

import time
from datetime import datetime
from pathlib import Path

from flask import abort, flash, render_template, request, session

from .. import bd, claves, copias, entidad, quitar_entidad
from .. import sincronizacion as sync
from .. import usuarios as us


def registrar(app, con, ejecutar, volver, *, clave: bytes | None, carpeta_copias: Path | None,
              carpeta_exportaciones: Path | None):

    def yo():
        return bd.usuario_actual.get()

    def contrasena_buena() -> bool:
        if us.comprobar_contrasena(con, yo() or "", request.form.get("contrasena", "")):
            return True
        flash("La contraseña no es correcta.", "error")
        return False

    def pantalla(estado: int = 200):
        cfg = sync.configuracion(con)
        marca = con.execute("SELECT valor FROM metadatos WHERE clave = 'eliminada_para_todos'").fetchone()
        return render_template("quitar.html", cfg=cfg, de_prueba=entidad.de_prueba(con),
                               sin_enviar=quitar_entidad.sin_enviar(con) if cfg else 0, socio=us.es_socio(con, yo()),
                               eliminada=bool(marca), carpeta_exportaciones=carpeta_exportaciones), estado

    def listo(borrar_copias: bool, lo_hecho: list[str]):
        session["quitar"] = {"id": entidad.info(con).id, "copias": borrar_copias, "t": time.time()}
        return render_template("quitar_listo.html", lo_hecho=lo_hecho, borrar_copias=borrar_copias)

    def sincronizar_antes() -> list[str]:
        """Sincroniza para no perder lo que aún no ha salido. Devuelve los avisos (si no se ha podido)."""
        cfg = sync.configuracion(con)
        if cfg is None:
            return []
        try:
            if entidad.es_limitada(con):
                from .. import sync_limitado

                sync_limitado.sincronizar(con)
            else:
                sync.sincronizar(con, clave)
        except Exception as exc:        # noqa: BLE001  (Dropbox parado, entidad eliminada…)
            return [f"No se ha podido sincronizar: {exc}"]
        return []

    @app.get("/entidad/quitar")
    def quitar_entidad_pantalla():
        return pantalla()

    @app.post("/entidad/quitar")
    def quitar_entidad_preparar():
        """Quitar de este equipo: la entidad sigue en los demás equipos y en Dropbox."""
        if not contrasena_buena():
            return pantalla(403)
        eliminada = con.execute("SELECT 1 FROM metadatos WHERE clave = 'eliminada_para_todos'").fetchone()
        if sync.configuracion(con) is None and not entidad.de_prueba(con):
            flash("Esta entidad solo está en este equipo (no se sincroniza): quitarla sería eliminarla. Usa «Eliminar "
                  "la entidad», que pide exportarla antes.", "error")
            return pantalla(400)
        avisos = [] if eliminada else sincronizar_antes()
        pendientes = 0 if eliminada or sync.configuracion(con) is None else quitar_entidad.sin_enviar(con)
        if (avisos or pendientes) and not request.form.get("aun_asi"):
            for a in avisos:
                flash(a, "error")
            if pendientes:
                flash(f"Quedan {pendientes} cambios de este equipo sin enviar: si la quitas, se pierden. Sincroniza "
                      "antes o marca «Quitarla aunque se pierda lo no enviado».", "error")
            return pantalla(409)
        hecho = []
        if request.form.get("copia_final") and carpeta_copias:
            clave_copia = clave or claves.leer_local(entidad.info(con).id)
            copia, ok = ejecutar(copias.hacer_copia, con, carpeta_copias, clave_copia)
            if not ok:
                return pantalla(400)
            hecho.append(f"Copia final guardada en {copia.ruta}.")
        return listo(False, hecho)

    @app.post("/entidad/eliminar")
    def eliminar_entidad():
        """Eliminar para todos: solo un administrador, con su contraseña y la clave de recuperación; una entidad
        real, con su exportación completa (cifrada y en Excel) antes."""
        if not contrasena_buena():
            return pantalla(403)
        if not entidad.es_su_recuperacion(con, request.form.get("recuperacion", "")):
            flash("Esa no es la clave de recuperación de esta entidad.", "error")
            return pantalla(403)
        hecho = []
        prueba = bool(entidad.de_prueba(con))
        if not prueba:
            if not carpeta_exportaciones:
                abort(404)
            datos = entidad.ruta_de(con).parent.resolve()
            destino = Path(carpeta_exportaciones).resolve()
            if destino == datos or datos in destino.parents:
                flash("La carpeta de exportaciones está dentro de la de datos: cámbiala en «Este equipo» antes de "
                      "eliminar (la exportación tiene que quedar fuera).", "error")
                return pantalla(400)
            contrasena = request.form.get("contrasena_exportacion", "")
            if contrasena != request.form.get("repetida_exportacion", ""):
                flash("Las dos contraseñas de la exportación no coinciden.", "error")
                return pantalla(400)
            base = f"{entidad.info(con).id}_{datetime.now():%Y-%m-%d_%H%M%S}"
            cifrada, ok = ejecutar(copias.exportar_con_contrasena, con, destino / f"{base}.cgexp", contrasena)
            if not ok:
                return pantalla(400)
            excel, ok = ejecutar(copias.exportar_excel, con, destino / f"{base}.xlsx")
            if not ok:
                return pantalla(400)
            hecho += [f"Exportación cifrada: {cifrada}.", f"Exportación en Excel (sin cifrar): {excel}."]
        cfg = sync.configuracion(con)
        if cfg is not None and not entidad.es_limitada(con):
            _, ok = ejecutar(quitar_entidad.marcar_eliminada, con, cfg, yo())
            if not ok:
                return pantalla(400)
            hecho.append("En Dropbox queda solo la marca de eliminada: los demás equipos lo verán al sincronizar.")
        return listo(prueba, hecho)

    # El aviso de Inicio cuando otro socio la ha eliminado para todos
    @app.context_processor
    def _eliminada():
        def eliminada_para_todos():
            import json

            fila = con.execute("SELECT valor FROM metadatos WHERE clave = 'eliminada_para_todos'").fetchone()
            return quitar_entidad.texto_marca(json.loads(fila[0])) if fila else None
        return {"eliminada_para_todos": eliminada_para_todos}
