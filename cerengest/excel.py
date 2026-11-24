"""Escritura de Excel sin fórmulas ajenas.

openpyxl guarda como fórmula cualquier texto que empiece por «=». Un nombre de cliente, un concepto o un aviso
escrito así (o llegado de otro equipo) se ejecutaría al abrir el Excel. Aquí todo texto se guarda como texto.
"""

from __future__ import annotations

from typing import Iterable


def celda_texto(celda):
    """Si la celda tiene un texto, lo deja como texto explícito (tipo «s»), nunca como fórmula."""
    if isinstance(celda.value, str):
        celda.data_type = "s"
    return celda


def anadir_fila(hoja, valores: Iterable) -> None:
    """Como `hoja.append(valores)`, pero con los textos siempre como texto."""
    hoja.append(list(valores))
    for celda in hoja[hoja.max_row]:
        celda_texto(celda)


# --- Lo común de las exportaciones (repaso de noviembre, F7) --------------------------------------------------------------

def libro_nuevo():
    """Un libro sin hojas: cada una se añade con `hoja`."""
    from openpyxl import Workbook

    libro = Workbook()
    libro.remove(libro.active)
    return libro


def hoja(libro, titulo: str, cabecera: list | None = None):
    """Una hoja nueva con su fila de títulos en negrita, fija al bajar y columnas con un ancho que se lea."""
    from openpyxl.styles import Font
    from openpyxl.utils import get_column_letter

    h = libro.create_sheet(titulo[:31])               # Excel no admite nombres de hoja más largos
    if cabecera:
        anadir_fila(h, cabecera)
        for celda in h[1]:
            celda.font = Font(bold=True)
        h.freeze_panes = "A2"
        for i, titulo_columna in enumerate(cabecera, start=1):
            h.column_dimensions[get_column_letter(i)].width = max(10, min(40, len(str(titulo_columna or "")) + 4))
    return h


def euros(cent):
    """Céntimos → euros (`Decimal`) para una celda; vacío si no hay importe."""
    from decimal import Decimal

    return None if cent is None else Decimal(int(cent)) / 100
