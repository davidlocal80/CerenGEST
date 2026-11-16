"""Validación y normalización de identificadores fiscales: españoles (NIF, NIE, CIF) y extranjeros."""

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


# Prefijos del NIF-IVA de los demás países de la UE (Grecia usa EL; XI = Irlanda del Norte, que
# sigue en la UE para los bienes).
PAISES_UE = {"AT", "BE", "BG", "CY", "CZ", "DE", "DK", "EE", "EL", "FI", "FR", "HR", "HU", "IE", "IT", "LT",
             "LU", "LV", "MT", "NL", "PL", "PT", "RO", "SE", "SI", "SK", "XI"}
# Código de país (ISO) del prefijo del NIF-IVA
PAIS_DEL_PREFIJO = {"EL": "GR", "XI": "GB"}

# Tipo de identificador de un cliente o proveedor: nombre en pantalla y clave de la AEAT (IDType del
# SII y de VERI*FACTU). Los que no son «nif» ni «nif_iva» no se comprueban: se guardan tal cual.
TIPOS_IDENTIFICADOR = {
    "nif": ("NIF / NIE / CIF español", None),
    "nif_iva": ("NIF-IVA de otro país de la UE", "02"),
    "pasaporte": ("Pasaporte", "03"),
    "documento_pais": ("Documento oficial del país", "04"),
    "certificado_residencia": ("Certificado de residencia", "05"),
    "otro": ("Otro documento", "06"),
}
_TIPO_DE_NIF = {"dni": "nif", "nie": "nif", "cif": "nif", "especial": "nif", "ue": "nif_iva"}


def tipo_identificador(nif: "Nif") -> str | None:
    """Tipo de identificador que corresponde a un NIF ya validado (None si no se sabe)."""
    return _TIPO_DE_NIF.get(nif.tipo)


def prefijo_ue(nif: str | None) -> str | None:
    """«DE123456789» → «DE»; None si no es un NIF-IVA de otro país de la UE."""
    v = re.sub(r"[\s.\-/]", "", nif or "").upper()
    if len(v) >= 4 and v[:2] in PAISES_UE and v[2:].isalnum():
        return v[:2]
    return None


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


def validar(texto: str, pais: str | None = None, tipo: str | None = None) -> Nif:
    """Devuelve el NIF normalizado y su tipo, o lanza NifInvalido con el motivo.

    Tipos: 'dni', 'nie', 'cif', 'especial' (K, L, M), 'ue' (NIF-IVA de otro país de la UE, con su
    prefijo) y 'extranjero' (identificador fiscal de fuera de la UE: con `pais` distinto de ES o
    con prefijo GB). Los extranjeros no se comprueban aquí: el NIF-IVA de la UE se comprueba en VIES.

    `tipo` es el tipo de identificador elegido en la ficha (ver TIPOS_IDENTIFICADOR): con pasaporte,
    documento del país, certificado de residencia u otro documento solo se limpia el texto; con
    «nif» tiene que ser un NIF español y con «nif_iva», uno de la UE con su prefijo. Sin tipo, se deduce.
    """
    if tipo and tipo not in TIPOS_IDENTIFICADOR:
        raise NifInvalido(f"Tipo de identificador desconocido: {tipo}.")
    v = normalizar(texto) if tipo in (None, "nif", "nif_iva") else re.sub(r"[\s.\-/]", "", texto or "").upper()
    if not v:
        raise NifInvalido("El NIF está vacío.")
    if tipo and tipo not in ("nif", "nif_iva"):
        if not v.isalnum():
            raise NifInvalido("El documento solo puede tener letras y números.")
        return Nif(v, "extranjero")
    if tipo == "nif_iva":
        if not prefijo_ue(v):
            raise NifInvalido("Un NIF-IVA de la UE empieza por el prefijo de su país (DE…, FR…, PT…). "
                              "Si es de fuera de la UE, elige otro tipo de documento.")
        return Nif(v, "ue")
    if tipo == "nif":
        pais = None  # se comprueba como español aunque la dirección sea de otro país
    if prefijo_ue(v) and tipo != "nif":
        return Nif(v, "ue")
    if tipo != "nif" and (re.fullmatch(r"GB(\d{9}|\d{12}|GD\d{3}|HA\d{3})", v) or (pais and pais.upper() != "ES")):
        if not v.isalnum():
            raise NifInvalido("El identificador fiscal solo puede tener letras y números.")
        return Nif(v, "extranjero")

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

    raise NifInvalido("El formato no corresponde a un NIF, NIE ni CIF español. Si es un pasaporte o un "
                      "documento de otro país, elige ese tipo de documento y su país.")


def es_valido(texto: str) -> bool:
    try:
        validar(texto)
        return True
    except NifInvalido:
        return False
