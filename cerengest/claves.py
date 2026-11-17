"""Claves de entidad: generación, clave de recuperación imprimible y almacén de Windows.

Cada entidad tiene una clave aleatoria de 32 bytes. Se guarda en el almacén de
credenciales de Windows (vía `keyring`) y se entrega una vez al crear la entidad
como «clave de recuperación» para imprimir y guardar en lugar seguro.
"""

from __future__ import annotations

import base64
import hashlib
import secrets

import keyring

SERVICIO = "CerenGEST"
LONGITUD_CLAVE = 32  # bytes


class ClaveRecuperacionInvalida(ValueError):
    """La clave de recuperación tiene un formato incorrecto o un error de tecleo."""


class ClaveYaExiste(ValueError):
    """El almacén ya guarda otra clave con ese nombre (casi siempre, otra base con el mismo identificador)."""

    def __init__(self, id_entidad: str):
        self.id_entidad = id_entidad
        super().__init__(
            f"Este equipo ya guarda otra clave para «{id_entidad}»: es de otra base con el mismo identificador. "
            "No se sustituye, para no dejar esa base sin poder abrirse. Usa otro identificador o, si esa otra base "
            "ya no existe, quita antes su clave de este equipo."
        )


def generar_clave() -> bytes:
    return secrets.token_bytes(LONGITUD_CLAVE)


def _control(clave: bytes) -> str:
    """Grupo de control de 4 caracteres para detectar errores al teclear."""
    return base64.b32encode(hashlib.sha256(clave).digest()[:3]).decode()[:4]


def a_recuperacion(clave: bytes) -> str:
    """Convierte la clave en texto imprimible: 13 grupos de 4 + 1 grupo de control.

    Usa base32 (A–Z y 2–7), sin caracteres ambiguos como 0/O ni 1/I.
    """
    texto = base64.b32encode(clave).decode().rstrip("=")
    grupos = [texto[i : i + 4] for i in range(0, len(texto), 4)]
    grupos.append(_control(clave))
    return "-".join(grupos)


def desde_recuperacion(texto: str) -> bytes:
    """Lee una clave de recuperación tecleada (admite minúsculas, espacios y guiones)."""
    limpio = "".join(c for c in texto.upper() if c.isalnum())
    limpio = limpio.replace("0", "O").replace("1", "I").replace("8", "B")
    if len(limpio) != 56:
        raise ClaveRecuperacionInvalida(
            f"La clave de recuperación debe tener 56 caracteres (tiene {len(limpio)})."
        )
    cuerpo, control = limpio[:52], limpio[52:]
    try:
        clave = base64.b32decode(cuerpo + "====")
    except Exception as exc:  # binascii.Error
        raise ClaveRecuperacionInvalida("La clave de recuperación contiene caracteres no válidos.") from exc
    if len(clave) != LONGITUD_CLAVE or _control(clave) != control:
        raise ClaveRecuperacionInvalida(
            "La clave de recuperación no es correcta: revisa si hay algún carácter mal tecleado."
        )
    return clave


def _usuario(id_entidad: str) -> str:
    return f"entidad:{id_entidad}"


def guardar_en_almacen(id_entidad: str, clave: bytes, sustituir: bool = False) -> None:
    """Guarda la clave. Si ya hay otra distinta con ese nombre, no la pisa (`ClaveYaExiste`) salvo que se pida
    `sustituir` a propósito. Guardar la misma clave otra vez no hace nada."""
    actual = leer_de_almacen(id_entidad)
    if actual == clave:
        return
    if actual is not None and not sustituir:
        raise ClaveYaExiste(id_entidad)
    keyring.set_password(SERVICIO, _usuario(id_entidad), clave.hex())


def comprobar_libre(id_entidad: str, clave: bytes | None = None) -> None:
    """Antes de crear o traer una base: que no haya otra clave con ese nombre (o que sea la misma)."""
    actual = leer_de_almacen(id_entidad)
    if actual is not None and actual != clave:
        raise ClaveYaExiste(id_entidad)


def leer_de_almacen(id_entidad: str) -> bytes | None:
    valor = keyring.get_password(SERVICIO, _usuario(id_entidad))
    return bytes.fromhex(valor) if valor else None


def borrar_de_almacen(id_entidad: str) -> None:
    try:
        keyring.delete_password(SERVICIO, _usuario(id_entidad))
    except keyring.errors.PasswordDeleteError:
        pass
