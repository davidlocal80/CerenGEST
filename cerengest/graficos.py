"""Gráficos sencillos sin librerías (P12): barras, columnas y una línea.

Aquí solo se calcula la geometría, en números enteros (píxeles); el dibujo es SVG escrito por las plantillas
(`_graficos.html`), con el escapado de siempre. Cada gráfico va acompañado en pantalla de su tabla de datos: el
gráfico es para verlo de un vistazo, las cifras exactas están en la tabla.
"""

from __future__ import annotations

ANCHO = 560


def barras(filas: list[tuple], *, ancho: int = ANCHO, alto_fila: int = 22, hueco: int = 6, etiqueta: int = 130,
           valor: int = 120) -> dict:
    """Barras horizontales. `filas`: [(etiqueta, valor entero, texto del valor, clase)]."""
    tope = max((abs(f[1]) for f in filas), default=0) or 1
    util = ancho - etiqueta - valor
    salida = []
    for i, (texto, v, escrito, clase) in enumerate(filas):
        largo = abs(v) * util // tope
        salida.append({"y": i * (alto_fila + hueco), "largo": max(largo, 2) if v else 0, "etiqueta": texto,
                       "texto": escrito, "clase": clase or ""})
    return {"ancho": ancho, "alto": max(len(filas) * (alto_fila + hueco) - hueco, 1), "x0": etiqueta,
            "alto_fila": alto_fila, "filas": salida}


def _escala(valores: list[int], alto: int, arriba: int, abajo: int) -> tuple[int, int, int]:
    """(máximo, rango, alto útil) de unos valores, contando siempre el cero."""
    maximo, minimo = max([0, *valores]), min([0, *valores])
    return maximo, (maximo - minimo) or 1, alto - arriba - abajo


def columnas(grupos: list[tuple], series: list[tuple], *, ancho: int = ANCHO, alto: int = 170) -> dict:
    """Columnas agrupadas, con valores negativos hacia abajo.

    `grupos`: [(etiqueta, [valor o None por serie], [texto por serie])]; `series`: [(nombre, clase)]."""
    arriba, abajo = 8, 18
    maximo, rango, util = _escala([v for g in grupos for v in g[1] if v is not None], alto, arriba, abajo)
    y_cero = arriba + maximo * util // rango
    paso = min(ancho // max(len(grupos), 1), 90)          # con pocos grupos, columnas de ancho razonable
    ancho_barra = max((paso - 8) // max(len(series), 1), 2)
    barras_, etiquetas = [], []
    for i, (texto, valores, escritos) in enumerate(grupos):
        x = i * paso + 4
        etiquetas.append({"x": i * paso + paso // 2, "texto": texto})
        for n, v in enumerate(valores):
            if v is None:
                continue
            largo = abs(v) * util // rango
            barras_.append({"x": x + n * ancho_barra, "y": y_cero - largo if v >= 0 else y_cero,
                            "ancho": max(ancho_barra - 1, 1), "alto": max(largo, 1) if v else 0,
                            "clase": series[n][1], "titulo": f"{texto} · {series[n][0]}: {escritos[n]}"})
    return {"ancho": ancho, "alto": alto, "y_cero": y_cero, "y_etiquetas": alto - 4, "barras": barras_,
            "etiquetas": etiquetas, "series": [{"nombre": n, "clase": c} for n, c in series]}


def linea(puntos: list[tuple], *, referencia: int | None = None, texto_referencia: str = "", ancho: int = ANCHO,
          alto: int = 170, cada: int = 1) -> dict:
    """Una línea. `puntos`: [(etiqueta, valor entero, texto del valor)]; `referencia`: valor de una raya horizontal."""
    arriba, abajo, lado = 10, 18, 16
    valores = [p[1] for p in puntos] + ([referencia] if referencia is not None else [])
    maximo, rango, util = _escala(valores, alto, arriba, abajo)

    def y(v: int) -> int:
        return arriba + (maximo - v) * util // rango

    tramo = max(len(puntos) - 1, 1)
    marcas = [{"x": lado + i * (ancho - 2 * lado) // tramo, "y": y(v), "etiqueta": texto if i % cada == 0 else "",
               "titulo": f"{texto}: {escrito}"} for i, (texto, v, escrito) in enumerate(puntos)]
    return {"ancho": ancho, "alto": alto, "y_cero": y(0), "y_etiquetas": alto - 4,
            "trazo": " ".join(f"{m['x']},{m['y']}" for m in marcas), "marcas": marcas,
            "y_referencia": y(referencia) if referencia is not None else None, "texto_referencia": texto_referencia}
