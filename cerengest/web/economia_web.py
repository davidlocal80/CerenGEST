"""P15: economía personal de una persona física. Solo existe en su entidad y si la lleva
(`persona.endpoint_permitido`); módulo «economia»."""

from __future__ import annotations

from datetime import date

from flask import abort, render_template, request

from .. import contabilidad as cont
from .. import economia as eco
from .. import economia_fiscal
from .. import operaciones as op
from ..terceros import DatoInvalido


def registrar(app, con, ejecutar, volver):
    def _anio() -> int:
        try:
            return int(request.args.get("anio") or request.form.get("anio") or date.today().year)
        except ValueError:
            abort(404)

    def _anios():
        return range(date.today().year + 1, date.today().year - 6, -1)

    @app.get("/economia")
    def economia_panel():
        anio = _anio()
        return render_template("economia_panel.html", p=eco.panel(con, anio), anio=anio, anios=_anios(),
                               MESES=eco.MESES)

    @app.get("/economia/movimientos")
    def economia_movimientos():
        anio = _anio()
        try:
            mes = int(request.args.get("mes") or 0) or None
        except ValueError:
            abort(404)
        categoria = request.args.get("categoria") or None
        return render_template("economia_movimientos.html", anio=anio, anios=_anios(), mes=mes, categoria=categoria,
                               movimientos=eco.movimientos(con, anio, mes=mes, categoria_id=categoria),
                               categorias=eco.categorias(con, todas=True), MESES=eco.MESES,
                               TRATAMIENTOS=economia_fiscal.TRATAMIENTOS)

    @app.route("/economia/presupuesto", methods=["GET", "POST"])
    def economia_presupuesto():
        anio = _anio()
        if request.method == "POST":
            def guardar():
                valores = {}
                for c in eco.categorias(con, todas=True):
                    texto = request.form.get(f"mes:{c['id']}")
                    if texto is None:
                        continue
                    try:
                        valores[c["id"]] = cont.a_centimos(texto) if texto.strip() else None
                    except (ValueError, DatoInvalido) as exc:
                        raise DatoInvalido(f"{c['nombre']}: escribe el importe al mes en euros.") from exc
                eco.guardar_presupuesto(con, anio, valores)
            ejecutar(guardar, ok=f"Presupuesto de {anio} guardado.")
            return volver()
        previsto = eco.presupuesto(con, anio)
        return render_template("economia_presupuesto.html", anio=anio, anios=_anios(), panel=eco.panel(con, anio),
                               previsto={k: op._eur(v) for k, v in previsto.items()}, CLASES=eco.CLASES)

    @app.route("/economia/categorias", methods=["GET", "POST"])
    def economia_categorias():
        if request.method == "POST":
            f = request.form
            if f.get("accion") == "nueva":
                ejecutar(eco.crear_categoria, con, f.get("nombre", ""), f.get("clase", ""),
                         f.get("tratamiento", "") or "ninguno", ok="Categoría añadida.")
            else:
                def guardar():
                    for c in eco.categorias(con, todas=True):
                        nombre = f.get(f"nombre:{c['id']}")
                        if nombre is None:
                            continue
                        eco.cambiar_categoria(
                            con, c["id"], nombre=nombre, activa=bool(f.get(f"activa:{c['id']}")),
                            clase=f.get(f"clase:{c['id']}") if c["sentido"] == "gasto" else None,
                            tratamiento=f.get(f"tratamiento:{c['id']}") if c["sentido"] == "ingreso" else None)
                ejecutar(guardar, ok="Categorías guardadas.")
            return volver()
        return render_template("economia_categorias.html", categorias=eco.categorias(con, todas=True),
                               CLASES=eco.CLASES, CLASES_GASTO=eco.CLASES_GASTO,
                               TRATAMIENTOS=economia_fiscal.TRATAMIENTOS)
