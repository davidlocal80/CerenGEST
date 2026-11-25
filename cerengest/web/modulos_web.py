"""P24: Configuración → Módulos de la entidad (`estudio_modulos`, módulo configuración; solo socios).

Qué módulos usa esta entidad. Quitar uno lo esconde para todos (menú, ayuda y sus pantallas dan «no encontrado");
nunca borra sus datos. Las dependencias (`modulos.DEPENDE`) se aplican al guardar y se avisa de lo que se ha
quitado o activado de más.
"""

from __future__ import annotations

from flask import flash, render_template, request

from .. import entidad, modulos
from .. import usuarios as us


def registrar(app, con, ejecutar, volver):

    @app.route("/estudio/modulos", methods=["GET", "POST"])
    def estudio_modulos():
        if request.method == "POST":
            if request.form.get("clase"):
                marcados = modulos.de_partida(request.form["clase"])
            else:
                marcados = set(request.form.getlist("modulo"))
            avisos, ok = ejecutar(modulos.guardar, con, marcados, ok="Módulos guardados.")
            for aviso in avisos or []:
                flash(aviso, "importante")
            return volver()
        usados = modulos.activos(con)
        necesita = {m: [us.MODULOS[n] for n in modulos.DEPENDE.get(m, ())] for m in us.MODULOS}
        return render_template("modulos.html", MODULOS=us.MODULOS, usados=usados, SIEMPRE=modulos.SIEMPRE,
                               necesita=necesita, CLASES=modulos.CLASES, por_revisar=modulos.por_revisar(con),
                               de_prueba=entidad.de_prueba(con))

    @app.post("/estudio/de-prueba")
    def estudio_de_prueba():
        """Si la entidad es de prueba (se elimina sin exportación) o real. Las de antes de P24 se marcan una vez."""
        prueba = request.form.get("prueba") == "1"
        ejecutar(entidad.marcar_de_prueba, con, prueba,
                 ok="Marcada como de prueba." if prueba else "Marcada como entidad real.")
        return volver()
