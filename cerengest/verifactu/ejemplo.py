"""Datos inventados para el prototipo: nunca de un cliente real.

Los NIF son de pruebas: 89890001K es el que usa la AEAT en los ejemplos de sus especificaciones (huella y QR) y
89890002E, el siguiente con su letra correcta. El envío al entorno de pruebas cambia el emisor por el NIF del
titular del certificado (lo escribe la persona al ejecutar la orden; ver `envio.py`).
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from ..registros_aeat.registro import Factura, LineaIva, Sistema

NIF_EMISOR = "89890001K"
NIF_CLIENTE = "89890002E"

SISTEMA = Sistema(productor_nombre="Estudio de pruebas C.B.", productor_nif=NIF_EMISOR, version="0.21-prototipo",
                  instalacion="PRUEBAS-1")


def factura(numero: str = "1", dia: date | None = None, base_cent: int = 100000, serie: str = "PRU27A-") -> Factura:
    """Una factura de honorarios inventada: 1.000,00 € de base y 21 % de IVA (la retención no va en el registro)."""
    cuota = int((Decimal(base_cent) * 21 / 100).quantize(Decimal(1), rounding="ROUND_HALF_UP"))
    return Factura(emisor_nif=NIF_EMISOR, emisor_nombre="Estudio de pruebas C.B.", serie=serie, numero=numero,
                   fecha=dia or date.today(), descripcion="Honorarios de prueba (factura inventada para el prototipo)",
                   destinatario_nombre="Cliente de pruebas S.L.", destinatario_nif=NIF_CLIENTE,
                   lineas=(LineaIva(base_cent=base_cent, tipo=Decimal("21"), cuota_cent=cuota),))
