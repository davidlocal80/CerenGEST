"""Facturas proforma.

Una proforma NO es una factura: no lleva QR tributario, no entra en Verifactu y no
tiene validez fiscal. Sirve para pedir un pago (provisión de fondos, hito del
encargo) antes de emitir la factura real en la aplicación de la AEAT. La AEAT la
admite siempre que después se sustituya por la factura oficial y esta se entregue
al cliente, y aconseja conservar un registro de las proformas: esta tabla.

Numeración propia P26_001, P26_002... para que nunca se confunda con la serie de
facturas (F26_001...). Las proformas anteriores conservan su número (PF26_...).

Si el cliente paga la proforma antes de que se emita la factura, el cobro se apunta como
anticipo (cuenta 438) y la proforma avisa de que hay que facturar: el IVA se devenga al
cobrar. Al apuntar la factura que la sustituye, la proforma, su hito y la factura quedan
enlazados y el anticipo se aplica a la factura.
"""

from __future__ import annotations

from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from .bd import ahora, nuevo_id, transaccion
from .terceros import DatoInvalido

MAX_LINEAS = 3     # casi siempre una; como mucho tres para aclarar al cliente qué se le factura

ESTADOS = {"emitida": "Emitida (pendiente de factura)", "facturada": "Sustituida por factura", "anulada": "Anulada"}
IVA_DEFECTO = Decimal(21)


def siguiente_numero(con, anio: int | None = None) -> str:
    anio = anio or date.today().year
    prefijo = f"P{anio % 100:02d}_"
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


def concepto_propuesto(con, id_expediente: str, id_hito: str | None = None) -> str:
    """Concepto de la proforma (y de la factura) a partir del hito o fase, del presupuesto y del expediente.

    «Proyecto básico (40 % de los honorarios). Proyecto básico y de ejecución de vivienda unifamiliar:
    Vivienda unifamiliar aislada en Ogíjares (Calle Real 12, Ogíjares). Según presupuesto E26_001 del
    3 de octubre de 2026.» Es una propuesta: se puede retocar en el formulario.
    """
    import json

    from . import expedientes
    from .documentos import fecha_larga

    e = con.execute("SELECT * FROM expedientes WHERE id = ?", (id_expediente,)).fetchone()
    h = con.execute("SELECT * FROM hitos_facturacion WHERE id = ?", (id_hito,)).fetchone() if id_hito else None
    p = None
    if h:
        p = con.execute("SELECT * FROM presupuestos WHERE id = ?", (h["presupuesto_id"],)).fetchone()
    if p is None:
        p = con.execute("SELECT * FROM presupuestos WHERE expediente_id = ? AND estado = 'aceptado'"
                        " ORDER BY version DESC LIMIT 1", (id_expediente,)).fetchone()
    partes = []
    if h:
        partes.append(f"{h['nombre']} ({h['pct'] * 100:g} % de los honorarios)")
    obra = e["titulo"]
    descripcion = json.loads(p["resultado"]).get("descripcion_tipo", "") if p else ""
    if descripcion and descripcion.lower() not in obra.lower():
        obra = f"{descripcion}: {obra}"
    ficha = expedientes.ficha(con, id_expediente)
    lugar = ", ".join(v for v in (ficha.get("emplazamiento.direccion"), ficha.get("emplazamiento.municipio")) if v)
    if lugar and lugar.lower() not in obra.lower():
        obra += f" ({lugar})"
    partes.append(obra)
    if p:
        from datetime import date as _date

        version = f" (versión {p['version']})" if p["version"] > 1 else ""
        partes.append(f"Según presupuesto {e['codigo']}{version} del {fecha_larga(_date.fromisoformat(p['fecha']))}")
    else:
        partes.append(f"Expediente {e['codigo']}")
    return ". ".join(partes) + "."


def exige_pedido(con, id_expediente: str) -> bool:
    fila = con.execute("SELECT t.exige_pedido FROM expedientes e JOIN terceros t ON t.id = e.cliente_id"
                       " WHERE e.id = ?", (id_expediente,)).fetchone()
    return bool(fila and fila[0])


def retencion_propuesta(con, id_expediente: str) -> int:
    """% de retención con el que se abre el formulario de proforma: 15 si el cliente es una persona jurídica."""
    fila = con.execute("SELECT t.tipo_persona FROM expedientes e JOIN terceros t ON t.id = e.cliente_id"
                       " WHERE e.id = ?", (id_expediente,)).fetchone()
    return 15 if fila and fila["tipo_persona"] == "juridica" else 0


def propuesta_de_hito(con, id_hito: str) -> dict:
    """Datos con los que se rellena el formulario de proforma de un hito."""
    h = con.execute("SELECT * FROM hitos_facturacion WHERE id = ?", (id_hito,)).fetchone()
    if h is None:
        raise DatoInvalido("No existe ese hito.")
    return {"concepto": concepto_propuesto(con, h["expediente_id"], id_hito),
            "base_cent": h["importe_cent"], "iva_pct": iva_del_presupuesto(con, h["presupuesto_id"])}


def crear(con, id_expediente: str, *, concepto: str, base_cent: int, iva_pct=IVA_DEFECTO, suplidos_cent: int = 0,
          hito_id: str | None = None, fecha: str | None = None, notas: str | None = None, ret_pct=0,
          pedido: str | None = None, lineas: list[tuple[str, int]] | None = None) -> str:
    """Crea una proforma. Con `lineas` [(descripción, base en céntimos)], la base es su suma."""
    import json

    lineas = [((d or "").strip(), b) for d, b in (lineas or []) if (d or "").strip() or b]
    if len(lineas) > MAX_LINEAS:
        raise DatoInvalido(f"Como mucho {MAX_LINEAS} líneas.")
    for d, b in lineas:
        if not d or b <= 0:
            raise DatoInvalido("Cada línea necesita su descripción y un importe mayor que cero.")
    if len(lineas) == 1:
        base_cent = lineas[0][1]      # una sola línea es el concepto de siempre, con su importe
        lineas = []
    if lineas:
        base_cent = sum(b for _, b in lineas)
    if not con.execute("SELECT 1 FROM expedientes WHERE id = ?", (id_expediente,)).fetchone():
        raise DatoInvalido("No existe ese expediente.")
    concepto = (concepto or "").strip()
    if not concepto:
        raise DatoInvalido("Escribe el concepto de la proforma.")
    pedido = (pedido or "").strip() or None
    if not pedido and exige_pedido(con, id_expediente):
        raise DatoInvalido("Este cliente exige su número de pedido en la factura: escríbelo.")
    if pedido and pedido not in concepto:
        concepto = f"{concepto} Pedido nº {pedido}."
    if base_cent <= 0:
        raise DatoInvalido("La base imponible debe ser mayor que cero.")
    if suplidos_cent < 0:
        raise DatoInvalido("Los suplidos no pueden ser negativos.")
    iva_pct = Decimal(str(iva_pct))
    if not 0 <= iva_pct <= 100:
        raise DatoInvalido("El IVA debe estar entre 0 y 100 %.")
    ret_pct = Decimal(str(ret_pct or 0))
    if not 0 <= ret_pct < 100:
        raise DatoInvalido("La retención debe estar entre 0 y 100 %.")
    if hito_id:
        h = con.execute("SELECT expediente_id, estado FROM hitos_facturacion WHERE id = ?", (hito_id,)).fetchone()
        if h is None or h["expediente_id"] != id_expediente:
            raise DatoInvalido("Ese hito no es de este expediente.")
        if h["estado"] != "pendiente":
            raise DatoInvalido("Ese hito ya está facturado o anulado.")
    fecha = fecha or date.today().isoformat()
    iva = _iva_cent(base_cent, iva_pct)
    ret = _iva_cent(base_cent, ret_pct)
    id_p = nuevo_id()
    with transaccion(con):
        numero = siguiente_numero(con, int(fecha[:4]))
        con.execute(
            "INSERT INTO proformas (id, expediente_id, hito_id, numero, fecha, concepto, base_cent, iva_pct, iva_cent,"
            " suplidos_cent, total_cent, notas, creado, modificado, ret_pct, ret_cent, pedido, lineas)"
            " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (id_p, id_expediente, hito_id, numero, fecha, concepto, base_cent, str(iva_pct), iva, suplidos_cent,
             base_cent + iva - ret + suplidos_cent, notas, ahora(), ahora(), str(ret_pct), ret, pedido,
             json.dumps([{"descripcion": d, "base_cent": b} for d, b in lineas], ensure_ascii=False) if lineas else None))
    return id_p


def obtener(con, id_proforma: str):
    p = con.execute("SELECT * FROM proformas WHERE id = ?", (id_proforma,)).fetchone()
    if p is None:
        raise DatoInvalido("No existe esa proforma.")
    return p


def cobrado(con, id_proforma: str) -> int:
    """Lo cobrado de una proforma antes de facturarla (anticipos activos)."""
    return con.execute(
        "SELECT COALESCE(SUM(importe_cent), 0) FROM operaciones WHERE tipo = 'cobro_proforma' AND estado = 'activa'"
        " AND json_extract(datos, '$.proforma') = ?", (id_proforma,)).fetchone()[0]


def anular(con, id_proforma: str) -> None:
    if obtener(con, id_proforma)["estado"] != "emitida":
        raise DatoInvalido("Solo se puede anular una proforma pendiente de factura.")
    if cobrado(con, id_proforma):
        raise DatoInvalido("Esa proforma ya se ha cobrado: emite su factura (o deshaz el cobro) en lugar de anularla.")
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
    from .expedicion import reservado

    if reservado(con, numero_factura):            # P23: esos números los pone CerenGEST al expedir
        raise DatoInvalido(f"La {numero_factura} es de las que numera CerenGEST: expide la factura desde Facturas "
                           "emitidas.")
    with transaccion(con):
        con.execute("UPDATE proformas SET estado = 'facturada', factura_ref = ?, modificado = ? WHERE id = ?",
                    (numero_factura, ahora(), id_proforma))
        if p["hito_id"]:
            con.execute("UPDATE hitos_facturacion SET estado = 'facturado', factura_ref = ? WHERE id = ?",
                        (numero_factura, p["hito_id"]))


def vincular_factura(con, id_proforma: str, id_factura: str) -> None:
    """La factura (operación factura_emitida) sustituye a la proforma: proforma y hito quedan facturados."""
    p = obtener(con, id_proforma)
    if p["estado"] != "emitida":
        raise DatoInvalido(f"La proforma {p['numero']} ya está sustituida o anulada.")
    f = con.execute("SELECT referencia FROM operaciones WHERE id = ?", (id_factura,)).fetchone()
    with transaccion(con):
        con.execute("UPDATE proformas SET estado = 'facturada', factura_ref = ?, factura_op_id = ?, modificado = ?"
                    " WHERE id = ?", (f["referencia"], id_factura, ahora(), id_proforma))
        if p["hito_id"]:
            con.execute("UPDATE hitos_facturacion SET estado = 'facturado', factura_ref = ? WHERE id = ?",
                        (f["referencia"], p["hito_id"]))


def desvincular_factura(con, id_factura: str) -> None:
    """Al deshacer la factura, su proforma vuelve a estar pendiente (y su hito, sin facturar)."""
    for p in con.execute("SELECT * FROM proformas WHERE factura_op_id = ?", (id_factura,)).fetchall():
        con.execute("UPDATE proformas SET estado = 'emitida', factura_ref = NULL, factura_op_id = NULL, modificado = ?"
                    " WHERE id = ?", (ahora(), p["id"]))
        if p["hito_id"]:
            con.execute("UPDATE hitos_facturacion SET estado = 'pendiente', factura_ref = NULL WHERE id = ?",
                        (p["hito_id"],))


def de_expediente(con, id_expediente: str):
    filas = con.execute("SELECT * FROM proformas WHERE expediente_id = ? ORDER BY numero DESC",
                        (id_expediente,)).fetchall()
    return [{**dict(p), "cobrado": cobrado(con, p["id"])} for p in filas]


def pendientes(con):
    """Proformas que aún no se han sustituido por factura (para no olvidar emitirla), con lo ya cobrado."""
    filas = con.execute(
        """SELECT p.*, e.codigo AS expediente, e.titulo, t.nombre AS cliente FROM proformas p
           JOIN expedientes e ON e.id = p.expediente_id LEFT JOIN terceros t ON t.id = e.cliente_id
           WHERE p.estado = 'emitida' ORDER BY p.fecha""").fetchall()
    return [{**dict(p), "cobrado": cobrado(con, p["id"])} for p in filas]


def _coma(cent: int) -> str:
    return format(Decimal(cent) / 100, ".2f").replace(".", ",")


def datos_factura(con, id_proforma: str) -> dict:
    """Datos para el formulario «Factura emitida» que sustituye a una proforma."""
    p = obtener(con, id_proforma)
    e = con.execute("SELECT * FROM expedientes WHERE id = ?", (p["expediente_id"],)).fetchone()
    return {"proforma": p["id"], "expediente": p["expediente_id"], "tercero": e["cliente_id"] or "",
            "concepto": p["concepto"], "base": _coma(p["base_cent"]), "iva_pct": f"{p['iva_pct']:g}",
            "ret_pct": f"{p['ret_pct']:g}", "suplidos": _coma(p["suplidos_cent"]) if p["suplidos_cent"] else ""}


def lineas_de(p) -> list[dict]:
    """Líneas de la proforma: las desglosadas o, si no hay, una con el concepto y la base."""
    import json

    if p["lineas"]:
        return json.loads(p["lineas"])
    return [{"descripcion": p["concepto"], "base_cent": p["base_cent"]}]


def datos_plantilla(p) -> dict:
    from .documentos import euros, fecha_larga

    def e(cent):
        return euros(Decimal(cent) / 100)

    return {"numero": p["numero"], "fecha": fecha_larga(date.fromisoformat(p["fecha"])),
            "fecha_corta": date.fromisoformat(p["fecha"]).strftime("%d/%m/%Y"), "concepto": p["concepto"],
            "base": e(p["base_cent"]), "iva_pct": f"{p['iva_pct']:g} %", "iva": e(p["iva_cent"]),
            "desglose": bool(p["lineas"]),
            "lineas": [{"descripcion": l["descripcion"], "importe": e(l["base_cent"])} for l in lineas_de(p)],
            "pedido": p["pedido"] or "",
            "retencion_pct": f"{p['ret_pct']:g} %" if p["ret_cent"] else "",
            "retencion": e(p["ret_cent"]) if p["ret_cent"] else "",
            "suplidos": e(p["suplidos_cent"]) if p["suplidos_cent"] else "", "total": e(p["total_cent"]),
            "notas": p["notas"] or ""}
