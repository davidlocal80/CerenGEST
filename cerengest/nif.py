"""Validación y normalización de identificadores fiscales españoles (NIF, NIE, CIF)."""

from __future__ import annotations

import re
from dataclasses import dataclass

_LETRAS_DNI = "TRWAGMYFPDXBNJZSQVHLCKE"
_LETRAS_CIF = "JABCDEFGHI"
_CIF_CONTROL_LETRA = set("NPQRSW")
_CIF_CONTROL_NUMERO = set("ABEH")


class NifInvalido(ValueError):
    pass


@dataclass(frozen=True)
class Nif:
    valor: str  # normalizado: mayúsculas, sin espacios ni guiones
    tipo: str   # 'dni', 'nie', 'cif', 'especial' (K, L, M)


def normalizar(texto: str) -> str:
    limpio = re.sub(r"[\s.\-/]", "", texto or "").upper()
    if limpio.startswith("ES") and len(limpio) == 11:  # NIF-IVA intracomunitario
        limpio = limpio[2:]
    return limpio


def _letra_dni(numero: int) -> str:
    return _LETRAS_DNI[numero % 23]


def _control_cif(digitos: str) -> int:
    suma = 0
    for i, d in enumerate(digitos):
        n = int(d)
        if i % 2 == 0:  # posiciones impares (1.ª, 3.ª, 5.ª, 7.ª)
            n *= 2
            n = n // 10 + n % 10
        suma += n
    return (10 - suma % 10) % 10


def validar(texto: str) -> Nif:
    """Devuelve el NIF normalizado y su tipo, o lanza NifInvalido con el motivo."""
    v = normalizar(texto)
    if not v:
        raise NifInvalido("El NIF está vacío.")

    # DNI: 8 cifras + letra (admite que falten ceros a la izquierda)
    m = re.fullmatch(r"(\d{1,8})([A-Z])", v)
    if m:
        numero, letra = int(m[1]), m[2]
        if _letra_dni(numero) != letra:
            raise NifInvalido(f"La letra del DNI no es correcta (debería ser {_letra_dni(numero)}).")
        return Nif(f"{numero:08d}{letra}", "dni")

    # NIE: X/Y/Z + 7 cifras + letra
    m = re.fullmatch(r"([XYZ])(\d{7})([A-Z])", v)
    if m:
        numero = int(str("XYZ".index(m[1])) + m[2])
        if _letra_dni(numero) != m[3]:
            raise NifInvalido(f"La letra del NIE no es correcta (debería ser {_letra_dni(numero)}).")
        return Nif(v, "nie")

    # NIF especiales de personas físicas: K, L, M + 7 cifras + letra
    m = re.fullmatch(r"([KLM])(\d{7})([A-Z])", v)
    if m:
        if _letra_dni(int(m[2])) != m[3]:
            raise NifInvalido("La letra de control no es correcta.")
        return Nif(v, "especial")

    # CIF / NIF de persona jurídica: letra + 7 cifras + control
    m = re.fullmatch(r"([ABCDEFGHJNPQRSUVW])(\d{7})([0-9A-J])", v)
    if m:
        letra_inicial, digitos, control = m[1], m[2], m[3]
        c = _control_cif(digitos)
        validos = {str(c), _LETRAS_CIF[c]}
        if letra_inicial in _CIF_CONTROL_LETRA:
            validos = {_LETRAS_CIF[c]}
        elif letra_inicial in _CIF_CONTROL_NUMERO:
            validos = {str(c)}
        if control not in validos:
            raise NifInvalido("El dígito de control del CIF no es correcto.")
        return Nif(v, "cif")

    raise NifInvalido("El formato no corresponde a un NIF, NIE ni CIF español.")


def es_valido(texto: str) -> bool:
    try:
        validar(texto)
        return True
    except NifInvalido:
        return False
