"""Leer y redondear números (repaso de noviembre, F2): lo que estaba copiado igual en varios módulos.

- `decimal(x)`: un número guardado (texto, entero o REAL de la base) como `Decimal`, sin pasar por `float`; vacío = 0.
- `centimos(x)`: un `Decimal` de céntimos redondeado al céntimo (medio hacia arriba).
- `leer(texto)`: un número escrito por una persona, a la española o con punto: «245.000», «245.000,50», «186,4».
- `leer_pct(texto)`: un porcentaje escrito («35», «35,5» o «35 %») entre 0 y 100.
"""

from __future__ import annotations

import re
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

from .terceros import DatoInvalido

CERO = Decimal(0)
CIEN = Decimal(100)


def decimal(x) -> Decimal:
    return Decimal(str(x or 0))


def centimos(x: Decimal) -> int:
    return int(x.quantize(Decimal(1), rounding=ROUND_HALF_UP))


def leer(texto) -> Decimal:
    """«245.000» → 245000 · «245.000,50» → 245000.50 · «186,40» → 186.40 · «186.4» → 186.4. Lanza
    `InvalidOperation` si no es un número."""
    texto = str(texto).strip().replace(" ", "").replace("€", "")
    if "," in texto:
        texto = texto.replace(".", "").replace(",", ".")
    elif re.fullmatch(r"-?\d{1,3}(\.\d{3})+", texto):
        texto = texto.replace(".", "")
    return Decimal(texto)


def leer_pct(texto, *, que: str = "El porcentaje", campo: str = "pct", obligatorio: bool = True) -> Decimal | None:
    """Un porcentaje de 0 a 100 escrito por una persona. Vacío: None si no es obligatorio; si no, error."""
    limpio = str(texto if texto is not None else "").replace("%", "").strip()
    if not limpio:
        if obligatorio:
            raise DatoInvalido(f"{que} es un número de 0 a 100.", campo=campo)
        return None
    try:
        valor = Decimal(limpio.replace(",", "."))
    except InvalidOperation as exc:
        raise DatoInvalido(f"{que} es un número de 0 a 100.", campo=campo) from exc
    if not valor.is_finite() or not CERO <= valor <= CIEN:
        raise DatoInvalido(f"{que} va de 0 a 100.", campo=campo)
    return valor
