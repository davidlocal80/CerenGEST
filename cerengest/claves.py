"""Claves de entidad: generación, clave de recuperación imprimible y almacén de Windows.

Cada entidad tiene dos claves aleatorias de 32 bytes (P5), las dos en el almacén de credenciales de Windows (vía
`keyring`):

- **Maestra** (`entidad:<id>`): es la clave de recuperación que se imprime. Cifra las copias de seguridad y de ella
  salen las claves de los diarios de sincronización. Solo la tienen los socios.
- **Local** (`local:<id>`): cifra la base de este equipo. No sale del equipo ni se imprime. Cada equipo la suya.

Mientras se cambia la local, la nueva se guarda antes con nombre provisional (`local-nueva:<id>`).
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


def huella(clave: bytes) -> str:
    """Huella de la clave maestra (se guarda en la base para comprobar una clave de recuperación sin descifrar nada
    con ella). No permite reconstruir la clave."""
    return hashlib.sha256(b"CerenGEST huella maestra " + clave).hexdigest()[:24]


def guardar_en_almacen(id_entidad: str, clave: bytes, sustituir: bool = False) -> None:
    """Guarda la clave. Si ya hay otra distinta con ese nombre, no la pisa (`ClaveYaExiste`) salvo que se pida
    `sustituir` a propósito. Guardar la misma clave otra vez no hace nada."""
    _guardar(_usuario(id_entidad), id_entidad, clave, sustituir)


def comprobar_libre(id_entidad: str, clave: bytes | None = None, local: bool = True) -> None:
    """Antes de crear o traer una base: que no haya otra clave maestra con ese nombre (o que sea la misma) ni, si
    `local`, una clave local de otra base con ese id."""
    actual = leer_de_almacen(id_entidad)
    if actual is not None and actual != clave:
        raise ClaveYaExiste(id_entidad)
    if local and leer_local(id_entidad) is not None:
        raise ClaveYaExiste(id_entidad)


def leer_de_almacen(id_entidad: str) -> bytes | None:
    return _leer(_usuario(id_entidad))


def borrar_de_almacen(id_entidad: str) -> None:
    _borrar(_usuario(id_entidad))


# --- Clave local de este equipo -------------------------------------------------------------------------------------

def _leer(usuario: str) -> bytes | None:
    valor = keyring.get_password(SERVICIO, usuario)
    return bytes.fromhex(valor) if valor else None


def _borrar(usuario: str) -> None:
    try:
        keyring.delete_password(SERVICIO, usuario)
    except keyring.errors.PasswordDeleteError:
        pass


def _guardar(usuario: str, id_entidad: str, clave: bytes, sustituir: bool) -> None:
    actual = _leer(usuario)
    if actual == clave:
        return
    if actual is not None and not sustituir:
        raise ClaveYaExiste(id_entidad)
    keyring.set_password(SERVICIO, usuario, clave.hex())


def guardar_local(id_entidad: str, clave: bytes, sustituir: bool = False) -> None:
    _guardar(f"local:{id_entidad}", id_entidad, clave, sustituir)


def leer_local(id_entidad: str) -> bytes | None:
    return _leer(f"local:{id_entidad}")


def borrar_local(id_entidad: str) -> None:
    _borrar(f"local:{id_entidad}")


def guardar_local_provisional(id_entidad: str, clave: bytes) -> None:
    keyring.set_password(SERVICIO, f"local-nueva:{id_entidad}", clave.hex())


def leer_local_provisional(id_entidad: str) -> bytes | None:
    return _leer(f"local-nueva:{id_entidad}")


def borrar_local_provisional(id_entidad: str) -> None:
    _borrar(f"local-nueva:{id_entidad}")


# --- Clave de firma de este equipo (P6) -------------------------------------------------------------------------
# Privada Ed25519 con la que este equipo firma su diario. La pública va en `dispositivos.clave_firma`. El nombre
# lleva el id del equipo en la sincronización: cada vez que un equipo se vincula o se une, estrena clave.

def guardar_firma(id_entidad: str, dispositivo: str, clave: bytes) -> None:
    _guardar(f"firma:{id_entidad}:{dispositivo}", id_entidad, clave, False)


def leer_firma(id_entidad: str, dispositivo: str) -> bytes | None:
    return _leer(f"firma:{id_entidad}:{dispositivo}")


def borrar_firma(id_entidad: str, dispositivo: str) -> None:
    _borrar(f"firma:{id_entidad}:{dispositivo}")


# --- Clave de recepción de este equipo (P6, parte B) -----------------------------------------------------------
# Privada X25519 con la que este equipo abre los paquetes de acceso que le escriben los socios. La pública va en
# `dispositivos.clave_recepcion` (y en la solicitud de acceso de un equipo nuevo).

def guardar_recepcion(id_entidad: str, dispositivo: str, clave: bytes) -> None:
    _guardar(f"recepcion:{id_entidad}:{dispositivo}", id_entidad, clave, False)


def leer_recepcion(id_entidad: str, dispositivo: str) -> bytes | None:
    return _leer(f"recepcion:{id_entidad}:{dispositivo}")


def borrar_recepcion(id_entidad: str, dispositivo: str) -> None:
    _borrar(f"recepcion:{id_entidad}:{dispositivo}")


# --- Verificador de una invitación pedida desde este equipo (P24) ------------------------------------------------
# Sale del código de invitación (que no se guarda): con él se comprueba que el paquete que llega es de quien dio la
# invitación. Se borra al entrar en la entidad o al anular la solicitud.

def guardar_invitacion(id_entidad: str, dispositivo: str, clave: bytes) -> None:
    keyring.set_password(SERVICIO, f"invitacion:{id_entidad}:{dispositivo}", clave.hex())


def leer_invitacion(id_entidad: str, dispositivo: str) -> bytes | None:
    return _leer(f"invitacion:{id_entidad}:{dispositivo}")


def borrar_invitacion(id_entidad: str, dispositivo: str) -> None:
    _borrar(f"invitacion:{id_entidad}:{dispositivo}")


# --- Maestra nueva mientras se cambia (P6 · B5) ------------------------------------------------------------------

def guardar_maestra_nueva(id_entidad: str, clave: bytes) -> None:
    keyring.set_password(SERVICIO, f"maestra-nueva:{id_entidad}", clave.hex())


def leer_maestra_nueva(id_entidad: str) -> bytes | None:
    return _leer(f"maestra-nueva:{id_entidad}")


def borrar_maestra_nueva(id_entidad: str) -> None:
    _borrar(f"maestra-nueva:{id_entidad}")
