"""Facturas proforma.

Una proforma NO es una factura: no lleva QR tributario, no entra en Verifactu y no
tiene validez fiscal. Sirve para pedir un pago (provisión de fondos, hito del
encargo) antes de emitir la factura real en la aplicación de la AEAT. La AEAT la
admite siempre que después se sustituya por la factura oficial y esta se entregue
al cliente, y aconseja conservar un registro de las proformas: esta tabla.

Numeración propia PF26_001, PF26_002... para que nunca se confunda con la serie de
facturas (F26_xxx).
"""

from __future__ import annotations

from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from .bd import ahora, nuevo_id, transaccion
from .terceros import DatoInvalido

ESTADOS = {"emitida": "Emitida (pendiente de factura)", "facturada": "Sustituida por factura", "anulada": "Anulada"}
IVA_DEFECTO = Decimal(21)


def siguiente_numero(con, anio: int | None = None) -> str:
    anio = anio or date.today().year
    prefijo = f"PF{anio % 100:02d}_"
    filas = con.execute("SELECT numero FROM proformas WHERE numero LIKE ?", (prefijo + "%",)).fetchall()
    numeros = [int(f[0][len(prefijo):]) for f in filas if f[0][len(prefijo):].isdigit()]
    return f"{prefijo}{max(numeros, default=0) + 1:03d}"


def _iva_cent(base_cent: int, pct: Decimal) -> int:
    return int((Decimal(base_cent) * pct / 100).quantize(Decimal(1), rounding=ROUND_HALF_UP))


def iva_del_presupuesto(con, id_presupuesto: str | None) -> Decimal:
    """% de IVA del presupuesto (iva / base); 21 si no hay presupuesto."""
    if id_presupuesto:
        p = con.execute("SELECT base_cent, iva_cent FROM presupuestos WHERE id = ?", (id_presupuesto,)).fetchone()
        if p and p["base_cent"]:
            return (Decimal(p["iva_cent"]) * 100 / p["base_cent"]).quantize(Decimal(1), rounding=ROUND_HALF_UP)
    return IVA_DEFECTO


def propuesta_de_hito(con, id_hito: str) -> dict:
    """Datos con los que se rellena el formulario de proforma de un hito."""
    h = con.execute(
        """SELECT h.*, e.titulo FROM hitos_facturacion h JOIN expedientes e ON e.id = h.expediente_id
           WHERE h.id = ?""", (id_hito,)).fetchone()
    if h is None:
        raise DatoInvalido("No existe ese hito.")
    return {"concepto": f"{h['nombre']} ({h['pct'] * 100:g} % de los honorarios): {h['titulo']}",
            "base_cent": h["importe_cent"], "iva_pct": iva_del_presupuesto(con, h["presupuesto_id"])}


def crear(con, id_expediente: str, *, concepto: str, base_cent: int, iva_pct=IVA_DEFECTO, suplidos_cent: int = 0,
          hito_id: str | None = None, fecha: str | None = None, notas: str | None = None) -> str:
    if not con.execute("SELECT 1 FROM expedientes WHERE id = ?", (id_expediente,)).fetchone():
        raise DatoInvalido("No existe ese expediente.")
    concepto = (concepto or "").strip()
    if not concepto:
        raise DatoInvalido("Escribe el concepto de la proforma.")
    if base_cent <= 0:
        raise DatoInvalido("La base imponible debe ser mayor que cero.")
    if suplidos_cent < 0:
        raise DatoInvalido("Los suplidos no pueden ser negativos.")
    iva_pct = Decimal(str(iva_pct))
    if not 0 <= iva_pct <= 100:
        raise DatoInvalido("El IVA debe estar entre 0 y 100 %.")
    if hito_id:
        h = con.execute("SELECT expediente_id, estado FROM hitos_facturacion WHERE id = ?", (hito_id,)).fetchone()
        if h is None or h["expediente_id"] != id_expediente:
            raise DatoInvalido("Ese hito no es de este expediente.")
        if h["estado"] != "pendiente":
            raise DatoInvalido("Ese hito ya está facturado o anulado.")
    fecha = fecha or date.today().isoformat()
    iva = _iva_cent(base_cent, iva_pct)
    id_p = nuevo_id()
    with transaccion(con):
        numero = siguiente_numero(con, int(fecha[:4]))
        con.execute(
            "INSERT INTO proformas (id, expediente_id, hito_id, numero, fecha, concepto, base_cent, iva_pct, iva_cent,"
            " suplidos_cent, total_cent, notas, creado, modificado) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (id_p, id_expediente, hito_id, numero, fecha, concepto, base_cent, float(iva_pct), iva, suplidos_cent,
             base_cent + iva + suplidos_cent, notas, ahora(), ahora()))
    return id_p


def obtener(con, id_proforma: str):
    p = con.execute("SELECT * FROM proformas WHERE id = ?", (id_proforma,)).fetchone()
    if p is None:
        raise DatoInvalido("No existe esa proforma.")
    return p


def anular(con, id_proforma: str) -> None:
    if obtener(con, id_proforma)["estado"] != "emitida":
        raise DatoInvalido("Solo se puede anular una proforma pendiente de factura.")
    with transaccion(con):
        con.execute("UPDATE proformas SET estado = 'anulada', modificado = ? WHERE id = ?", (ahora(), id_proforma))


def sustituir_por_factura(con, id_proforma: str, numero_factura: str) -> None:
    """Anota la factura real (emitida en la AEAT) que sustituye a la proforma; su hito queda facturado."""
    p = obtener(con, id_proforma)
    numero_factura = (numero_factura or "").strip()
    if not numero_factura:
        raise DatoInvalido("Escribe el número de la factura emitida en la AEAT.")
    if p["estado"] != "emitida":
        raise DatoInvalido("Esa proforma ya está sustituida o anulada.")
    with transaccion(con):
        con.execute("UPDATE proformas SET estado = 'facturada', factura_ref = ?, modificado = ? WHERE id = ?",
                    (numero_factura, ahora(), id_proforma))
        if p["hito_id"]:
            con.execute("UPDATE hitos_facturacion SET estado = 'facturado', factura_ref = ? WHERE id = ?",
                        (numero_factura, p["hito_id"]))


def de_expediente(con, id_expediente: str):
    return con.execute("SELECT * FROM proformas WHERE expediente_id = ? ORDER BY numero DESC",
                       (id_expediente,)).fetchall()


def pendientes(con):
    """Proformas que aún no se han sustituido por factura (para no olvidar emitirla)."""
    return con.execute(
        """SELECT p.*, e.codigo AS expediente FROM proformas p JOIN expedientes e ON e.id = p.expediente_id
           WHERE p.estado = 'emitida' ORDER BY p.fecha""").fetchall()


def datos_plantilla(p) -> dict:
    from .documentos import euros, fecha_larga

    def e(cent):
        return euros(Decimal(cent) / 100)

    return {"numero": p["numero"], "fecha": fecha_larga(date.fromisoformat(p["fecha"])),
            "fecha_corta": date.fromisoformat(p["fecha"]).strftime("%d/%m/%Y"), "concepto": p["concepto"],
            "base": e(p["base_cent"]), "iva_pct": f"{p['iva_pct']:g} %", "iva": e(p["iva_cent"]),
            "suplidos": e(p["suplidos_cent"]) if p["suplidos_cent"] else "", "total": e(p["total_cent"]),
            "notas": p["notas"] or ""}
