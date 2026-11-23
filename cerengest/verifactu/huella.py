"""Huella («hash») de los registros de facturación (prototipo P21).

Tal como la describe la AEAT en «Detalle de las especificaciones técnicas para generación de la huella o hash de
los registros de facturación» (v0.1.2, 27/08/2024), que desarrolla el art. 13 de la Orden HAC/1177/2024:

- Se toman unos campos del propio XML del registro, en un orden fijo, y se escriben `nombre=valor` unidos con `&`.
- A cada valor se le quitan los espacios del principio y del final; si el campo no está o va vacío, queda
  `nombre=` (el primer registro de la cadena no tiene huella anterior).
- La cadena, en UTF-8, pasa por SHA-256; el resultado va en hexadecimal y en mayúsculas (64 caracteres).

La huella se calcula leyendo el XML ya escrito, no los datos de partida: así lo que se firma es lo que se envía.
"""

from __future__ import annotations

import hashlib

from .registro import NS_SF

# Campos de cada tipo de registro, en el orden de la especificación, con su ruta dentro del registro.
CAMPOS_ALTA = (
    ("IDEmisorFactura", "sf:IDFactura/sf:IDEmisorFactura"),
    ("NumSerieFactura", "sf:IDFactura/sf:NumSerieFactura"),
    ("FechaExpedicionFactura", "sf:IDFactura/sf:FechaExpedicionFactura"),
    ("TipoFactura", "sf:TipoFactura"),
    ("CuotaTotal", "sf:CuotaTotal"),
    ("ImporteTotal", "sf:ImporteTotal"),
    ("Huella", "sf:Encadenamiento/sf:RegistroAnterior/sf:Huella"),
    ("FechaHoraHusoGenRegistro", "sf:FechaHoraHusoGenRegistro"),
)
CAMPOS_ANULACION = (
    ("IDEmisorFacturaAnulada", "sf:IDFactura/sf:IDEmisorFacturaAnulada"),
    ("NumSerieFacturaAnulada", "sf:IDFactura/sf:NumSerieFacturaAnulada"),
    ("FechaExpedicionFacturaAnulada", "sf:IDFactura/sf:FechaExpedicionFacturaAnulada"),
    ("Huella", "sf:Encadenamiento/sf:RegistroAnterior/sf:Huella"),
    ("FechaHoraHusoGenRegistro", "sf:FechaHoraHusoGenRegistro"),
)
_NS = {"sf": NS_SF}


def calcular(texto: str) -> str:
    """SHA-256 de la cadena en UTF-8, en hexadecimal y mayúsculas."""
    return hashlib.sha256(texto.encode("utf-8")).hexdigest().upper()


def cadena(campos: list[tuple[str, str | None]]) -> str:
    """`nombre1=valor1&nombre2=valor2…`, con los valores sin espacios a los lados y vacíos si no hay valor."""
    return "&".join(f"{nombre}={(valor or '').strip()}" for nombre, valor in campos)


def cadena_de(registro) -> str:
    """La cadena de un `sf:RegistroAlta` o `sf:RegistroAnulacion` ya escrito."""
    nombre = registro.tag.rsplit("}", 1)[-1]
    campos = {"RegistroAlta": CAMPOS_ALTA, "RegistroAnulacion": CAMPOS_ANULACION}.get(nombre)
    if campos is None:
        raise ValueError(f"No es un registro de facturación: {nombre}.")
    return cadena([(n, registro.findtext(ruta, namespaces=_NS)) for n, ruta in campos])


def de_registro(registro) -> str:
    return calcular(cadena_de(registro))


def poner(registro) -> str:
    """Calcula la huella del registro y la escribe en su campo `Huella`; la devuelve."""
    valor = de_registro(registro)
    registro.find("sf:Huella", namespaces=_NS).text = valor
    return valor
