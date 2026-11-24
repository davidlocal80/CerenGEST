"""Ingresos personales sin factura y su tratamiento en la renta (P15).

No son de la actividad, pero algunos van a la renta. CerenGEST propone el tratamiento según la categoría del
ingreso y la persona decide en cada apunte. Aquí está la lista de tratamientos y el resumen del año para la renta.
"""

from __future__ import annotations

import json

# tratamiento → (cómo se llama, lo que propone CerenGEST)
TRATAMIENTOS = {
    "ninguno": ("Sin efecto en la renta", "Solo es dinero que entra: no se declara."),
    "capital_mobiliario": ("Dividendos e intereses",
                           "Rendimiento del capital mobiliario (base del ahorro). Se anota el importe íntegro y la "
                           "retención que te han practicado, que se descuenta en la renta."),
    "juego": ("Ganancias del juego",
              "Ganancia patrimonial, o gravamen especial si es un premio de loterías del Estado: revísalo en la renta."),
    "venta_objeto": ("Venta de objetos personales",
                     "Posible ganancia patrimonial: lo que te pagan menos lo que te costó. Si vendes por menos de lo "
                     "que costó, la pérdida por el uso no se declara."),
    "donacion": ("Donaciones recibidas",
                 "Fuera del IRPF. Puede tributar en el Impuesto sobre Sucesiones y Donaciones de tu comunidad "
                 "autónoma: míralo antes de un mes."),
    "propina": ("Propinas",
                "Si vienen de un trabajo o de tu actividad, son ingreso de ese trabajo o de la actividad; si no, solo "
                "es dinero que entra."),
}


def nombre(tratamiento: str) -> str:
    return TRATAMIENTOS.get(tratamiento, TRATAMIENTOS["ninguno"])[0]


def para_la_renta(con, ejercicio: int) -> list[dict]:
    """Por tratamiento (menos «ninguno»): cuántos ingresos, el íntegro, la retención y, en las ventas, el coste y
    la ganancia. Importes en céntimos."""
    filas = con.execute("SELECT datos FROM operaciones WHERE tipo = 'ingreso_personal' AND estado = 'activa'"
                        " AND substr(fecha, 1, 4) = ?", (str(int(ejercicio)),)).fetchall()
    por: dict[str, dict] = {}
    for f in filas:
        d = json.loads(f["datos"])
        t = d.get("tratamiento") or "ninguno"
        if t == "ninguno" or t not in TRATAMIENTOS:
            continue
        s = por.setdefault(t, {"tratamiento": t, "nombre": TRATAMIENTOS[t][0], "propuesta": TRATAMIENTOS[t][1],
                               "n": 0, "integro": 0, "retencion": 0, "coste": 0})
        s["n"] += 1
        s["integro"] += int(d.get("integro_cent") or 0)
        s["retencion"] += int(d.get("retencion_cent") or 0)
        s["coste"] += int(d.get("coste_cent") or 0)
    for s in por.values():
        s["ganancia"] = s["integro"] - s["coste"] if s["tratamiento"] == "venta_objeto" else None
    return [por[t] for t in TRATAMIENTOS if t in por]
