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
