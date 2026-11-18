"""Formato del diario de sincronización, versión 2 (P6).

Archivo: ``<carpeta>/<entidad>/g<generación>/<usuario>/<dispositivo>.cglog``. Una línea por evento::

    2:<etiqueta>:<seq>:<hash_anterior>:<carga>:<firma>

- etiqueta: 16 hex que identifican la clave del compartimento (sin decir cuál es; `sync_mapa.etiqueta`);
- seq: contador del archivo, desde 1 y sin huecos;
- hash_anterior: 16 hex del SHA-256 de la línea anterior completa (``0…0`` en la primera);
- carga: base64 de nonce (12 bytes) + AES-256-GCM del evento en JSON, con datos asociados
  ``entidad|generación|dispositivo|seq|etiqueta|hash_anterior`` (una línea copiada a otro archivo o a otro
  sitio del mismo no se descifra);
- firma: base64 de la firma Ed25519 del equipo sobre todo lo anterior de la línea.

Así, quitar, reordenar, copiar o recortar líneas se detecta, y nadie sin la clave de firma de un equipo puede
escribir en su nombre.
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import re
from dataclasses import dataclass

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

from . import sync_mapa as mapa

VERSION = "2"
HASH_CERO = "0" * 16
_LINEA = re.compile(r"^2:([0-9a-f]{16}):([1-9][0-9]{0,11}):([0-9a-f]{16}):([A-Za-z0-9+/=]+):([A-Za-z0-9+/=]+)$")


class ErrorDiario(Exception):
    """Una línea o un archivo que no supera las comprobaciones."""


def hash_linea(texto: str) -> str:
    return hashlib.sha256(texto.encode()).hexdigest()[:16]


# --- Claves de firma de cada equipo ---------------------------------------------------------------------------

def nueva_clave_firma() -> bytes:
    """Clave privada Ed25519 nueva (32 bytes en bruto; va al almacén de Windows)."""
    from cryptography.hazmat.primitives.serialization import NoEncryption, PrivateFormat

    return Ed25519PrivateKey.generate().private_bytes(Encoding.Raw, PrivateFormat.Raw, NoEncryption())


def publica_de(privada: bytes) -> str:
    """Clave pública (base64) de una privada en bruto: es la que se guarda en `dispositivos.clave_firma`."""
    publica = Ed25519PrivateKey.from_private_bytes(privada).public_key()
    return base64.b64encode(publica.public_bytes(Encoding.Raw, PublicFormat.Raw)).decode()


# --- Llavero: las claves de compartimento que conoce este equipo ------------------------------------------------

class Llavero:
    """Claves de compartimento por etiqueta. Un equipo de socio las deriva todas de la maestra."""

    def __init__(self, maestra: bytes | None = None):
        self._maestra = maestra
        # Con la maestra se puede leer todo: una línea que no se descifra es un error, no algo ajeno.
        self.completo = maestra is not None
        self._por_etiqueta: dict[str, tuple[str, int, bytes]] = {}
        self._ultima: dict[str, tuple[int, bytes, str]] = {}

    def anadir(self, compartimento: str, epoca: int = 1, clave: bytes | None = None) -> None:
        if clave is None:
            if self._maestra is None:
                raise ErrorDiario(f"No hay clave para {compartimento}.")
            clave = mapa.clave(self._maestra, compartimento, epoca)
        etiqueta = mapa.etiqueta(clave)
        self._por_etiqueta[etiqueta] = (compartimento, epoca, clave)
        if compartimento not in self._ultima or self._ultima[compartimento][0] < epoca:
            self._ultima[compartimento] = (epoca, clave, etiqueta)

    def conoce(self, compartimento: str) -> bool:
        return compartimento in self._ultima

    def para_escribir(self, compartimento: str) -> tuple[bytes, str]:
        """(clave, etiqueta) de la época más reciente del compartimento."""
        if compartimento not in self._ultima:
            self.anadir(compartimento)
        _, clave, etiqueta = self._ultima[compartimento]
        return clave, etiqueta

    def buscar(self, etiqueta: str) -> tuple[str, bytes] | None:
        dato = self._por_etiqueta.get(etiqueta)
        return (dato[0], dato[2]) if dato else None


def llavero_de_socio(con, maestra: bytes) -> Llavero:
    """Todas las claves que un equipo de socio puede necesitar: admin, cada módulo y cada compartimento de
    expediente anunciado en `compartimento_epocas`."""
    from .usuarios import MODULOS

    llavero = Llavero(maestra)
    llavero.anadir(mapa.ADMIN)
    for modulo in MODULOS:
        llavero.anadir(mapa.nombre(modulo))
    for compartimento, epoca in con.execute("SELECT compartimento, epoca FROM compartimento_epocas").fetchall():
        llavero.anadir(compartimento, epoca)
    return llavero


# --- Líneas ---------------------------------------------------------------------------------------------------

@dataclass(frozen=True)
class Linea:
    texto: str
    etiqueta: str
    seq: int
    hash_anterior: str
    carga: str
    firma: str

    @property
    def firmado(self) -> str:
        return self.texto.rsplit(":", 1)[0]


def _aad(entidad: str, generacion: int, dispositivo: str, seq: int, etiqueta: str, hash_anterior: str,
         canal: str = "") -> bytes:
    """Datos asociados. `canal`: vacío en el diario de un equipo; «a:<usuario>» en lo que un socio reenvía a la
    carpeta de intercambio de un colaborador (P6 · B3), para que una línea no pase de un archivo al otro."""
    base = f"{entidad}|{generacion}|{dispositivo}|{seq}|{etiqueta}|{hash_anterior}"
    return (base + f"|{canal}" if canal else base).encode()


def componer(evento: dict, *, clave: bytes, etiqueta: str, entidad: str, generacion: int, dispositivo: str,
             seq: int, hash_anterior: str, firma: bytes, canal: str = "") -> str:
    nonce = os.urandom(12)
    datos = json.dumps(evento, ensure_ascii=False, separators=(",", ":")).encode()
    cifrado = AESGCM(clave).encrypt(nonce, datos, _aad(entidad, generacion, dispositivo, seq, etiqueta,
                                                        hash_anterior, canal))
    cuerpo = f"{VERSION}:{etiqueta}:{seq}:{hash_anterior}:{base64.b64encode(nonce + cifrado).decode()}"
    sello = Ed25519PrivateKey.from_private_bytes(firma).sign(cuerpo.encode())
    return f"{cuerpo}:{base64.b64encode(sello).decode()}"


def partir(texto: str) -> Linea:
    if texto.split(":", 1)[0] != VERSION:
        raise ErrorDiario("una línea tiene un formato más nuevo o desconocido (¿hay que actualizar CerenGEST?)")
    m = _LINEA.match(texto)
    if not m:
        raise ErrorDiario("una línea tiene un formato incorrecto")
    return Linea(texto, m[1], int(m[2]), m[3], m[4], m[5])


def firma_valida(linea: Linea, publica_b64: str) -> bool:
    try:
        publica = Ed25519PublicKey.from_public_bytes(base64.b64decode(publica_b64))
        publica.verify(base64.b64decode(linea.firma), linea.firmado.encode())
        return True
    except (InvalidSignature, ValueError):
        return False


def descifrar(linea: Linea, clave: bytes, *, entidad: str, generacion: int, dispositivo: str,
              canal: str = "") -> dict:
    try:
        crudo = base64.b64decode(linea.carga, validate=True)
        datos = AESGCM(clave).decrypt(crudo[:12], crudo[12:], _aad(entidad, generacion, dispositivo, linea.seq,
                                                                     linea.etiqueta, linea.hash_anterior, canal))
        return json.loads(datos)
    except Exception as exc:
        raise ErrorDiario(f"la línea {linea.seq} no se puede descifrar: está dañada, manipulada o viene de otro "
                          "archivo") from exc
