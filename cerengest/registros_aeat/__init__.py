"""Registros de facturación en el formato oficial de la AEAT (Orden HAC/1177/2024) y su huella encadenada.

Salen del prototipo de P21 (`cerengest/verifactu`) y desde P23 los usa el programa: cada factura que expide CerenGEST
guarda su registro de alta (y, si se anula, el de anulación) tal como lo define el estándar, comprobado contra los
esquemas oficiales de `esquemas/`, con la huella SHA-256 de su especificación. No se envía nada a la AEAT: el envío y
el código QR siguen en el prototipo, fuera del programa y del instalador.
"""
