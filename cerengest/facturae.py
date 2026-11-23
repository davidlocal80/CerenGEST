"""Facturae para administraciones (P14): cambio de formato de una factura ya emitida en la AEAT.

CerenGEST no emite facturas. Cuando una administración exige factura electrónica, aquí se pasa a formato
Facturae una factura que **ya está expedida** en la aplicación VERI*FACTU de la AEAT y apuntada como «Factura
emitida». No es una factura nueva: mismo emisor, destinatario, serie, número, fecha, bases, tipos, cuotas,
retención y total. No se crea registro de facturación, numeración, huella ni QR, y no se envía nada a nadie: el
archivo se deja en una carpeta y la persona lo firma (fuera, con AutoFirma) y lo sube a FACe. El PDF de la AEAT
sigue siendo el original y se guarda al lado.
"""

from __future__ import annotations

import re

from .bd import ahora, transaccion
from .terceros import DatoInvalido

# Centros administrativos que pide FACe (Orden HAP/1074/2014, anexo I): código del rol dentro del Facturae, casilla
# de la ficha del cliente, nombre y si es obligatorio. El código de cada uno es el de la unidad en el directorio DIR3.
CENTROS = (
    ("01", "dir3_contable", "Oficina contable", True),
    ("02", "dir3_gestor", "Órgano gestor", True),
    ("03", "dir3_tramitadora", "Unidad tramitadora", True),
    ("04", "dir3_proponente", "Órgano proponente", False),
)
_DIR3 = re.compile(r"[A-Z][A-Z0-9]{8}")


def _dir3(valor: str | None, nombre: str, campo: str, obligatorio: bool) -> str | None:
    codigo = re.sub(r"\s+", "", valor or "").upper()
    if not codigo:
        if obligatorio:
            raise DatoInvalido(f"Falta el código DIR3 de: {nombre.lower()}.", campo=campo)
        return None
    if not _DIR3.fullmatch(codigo):
        raise DatoInvalido(f"{nombre}: un código DIR3 son 9 letras y cifras y empieza por letra (L01234567).",
                           campo=campo)
    return codigo


def cambiar_administracion(con, id_tercero: str, es_administracion: bool, codigos: dict) -> None:
    """Marca al cliente como administración pública y guarda sus códigos DIR3. Sin la marca, los quita."""
    valores = {campo: None for _, campo, _, _ in CENTROS}
    if es_administracion:
        for _, campo, nombre, obligatorio in CENTROS:
            valores[campo] = _dir3(codigos.get(campo), nombre, campo, obligatorio)
    with transaccion(con):
        cur = con.execute(
            "UPDATE terceros SET es_administracion = ?, dir3_contable = ?, dir3_gestor = ?, dir3_tramitadora = ?,"
            " dir3_proponente = ?, modificado = ? WHERE id = ?",
            (1 if es_administracion else 0, valores["dir3_contable"], valores["dir3_gestor"],
             valores["dir3_tramitadora"], valores["dir3_proponente"], ahora(), id_tercero))
        if cur.rowcount == 0:
            raise DatoInvalido("No existe ese cliente.")
