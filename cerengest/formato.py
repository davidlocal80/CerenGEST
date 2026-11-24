"""Cómo se escriben importes, números y fechas a la española, en pantalla, en los documentos y en los mensajes.

Un solo sitio (repaso de noviembre, F1): antes había trece copias que daban cuatro resultados distintos y dos pasaban
por `float`. Todo con enteros y `Decimal`.

- `euros(cent)` → «1.234,56 €» (lo de siempre en pantalla y en los documentos).
- `importe(cent)` → «1.234,56» (sin el símbolo: en una frase que ya dice «€» o en una casilla de un formulario).
- `euros(cent, sin_ceros=True)` → «300 €» si no tiene céntimos (textos que citan una cifra redonda).
- `casilla(cent)` → «1234,56» (sin puntos de miles: lo que se deja escrito en un formulario de otro programa).
- `numero(valor)` → «1.234,5» o «12» (cantidades que no son dinero: horas, metros, porcentajes).
- `fecha(iso)` → «24/11/2026».
"""

from __future__ import annotations

from decimal import Decimal, InvalidOperation


def miles(entero: str) -> str:
    """«-1234567» → «-1.234.567»."""
    signo, entero = ("-", entero[1:]) if entero.startswith("-") else ("", entero)
    grupos = []
    while len(entero) > 3:
        grupos.insert(0, entero[-3:])
        entero = entero[:-3]
    return signo + ".".join([entero] + grupos)


def euros(cent, *, simbolo: bool = True, sin_ceros: bool = False) -> str:
    """Céntimos (entero) → «1.234,56 €». Vacío si no hay importe."""
    if cent is None or cent == "":
        return ""
    cent = int(cent)
    entero, dec = divmod(abs(cent), 100)
    texto = ("-" if cent < 0 else "") + miles(str(entero)) + ("" if sin_ceros and not dec else f",{dec:02d}")
    return texto + (" €" if simbolo else "")


def importe(cent) -> str:
    """Céntimos → «1.234,56», sin el símbolo."""
    return euros(cent, simbolo=False)


def euros_de(valor) -> str:
    """Un importe en euros (`Decimal` o texto, no `float`) → «1.234,56 €», redondeado al céntimo."""
    from decimal import ROUND_HALF_UP

    return euros(int((Decimal(str(valor)) * 100).quantize(Decimal(1), rounding=ROUND_HALF_UP)))


def casilla(cent) -> str:
    """Céntimos → «1234,56»: sin puntos de miles, para dejarlo escrito en un formulario."""
    if cent is None or cent == "":
        return ""
    return format(Decimal(int(cent)) / 100, ".2f").replace(".", ",")


def numero(valor, decimales: int | None = None) -> str:
    """Un número que no es dinero: «1.234,5», «12». Con `decimales`, siempre esos. Lo que no es un número, tal cual."""
    if valor in (None, ""):
        return ""
    try:
        d = Decimal(str(valor))
    except InvalidOperation:
        return str(valor)
    if decimales is not None:
        d = d.quantize(Decimal(1).scaleb(-decimales))
    elif d == d.to_integral_value():
        d = d.quantize(Decimal(1))
    else:
        d = d.normalize()
    entero, _, dec = format(d, "f").partition(".")
    return miles(entero) + (f",{dec}" if dec else "")


def fecha(texto) -> str:
    """«2026-11-24» (o una marca de tiempo) → «24/11/2026»."""
    if not texto:
        return ""
    t = str(texto)[:10]
    return f"{t[8:10]}/{t[5:7]}/{t[0:4]}" if len(t) == 10 else t
