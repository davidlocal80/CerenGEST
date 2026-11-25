"""Facturas emitidas: listado del año y lo pendiente de facturar.

Hasta P23 las facturas se expedían en la aplicación VERI*FACTU de la AEAT y se apuntaban a
mano; desde el número que fija un socio, las expide CerenGEST (`expedicion.py`) y su apunte
es el mismo. Aquí se ven las dos clases (operaciones «factura_emitida»), con lo cobrado, lo
pendiente y la proforma a la que sustituyen; y lo que falta por facturar: proformas
pendientes (sobre todo las ya cobradas, cuyo IVA ya se ha devengado) y anticipos de clientes
que no vienen de una proforma.
"""

from __future__ import annotations

from . import operaciones as op
from . import proformas


def del_anio(con, anio: int) -> list[dict]:
    filas = con.execute(
        """SELECT o.*, t.nombre AS cliente, t.nif, e.codigo AS expediente, p.numero AS proforma,
                  t.es_administracion AS es_administracion, fe.estado AS facturae, fx.id AS expedida
           FROM operaciones o LEFT JOIN terceros t ON t.id = o.tercero_id
           LEFT JOIN facturas_expedidas fx ON fx.operacion_id = o.id
           LEFT JOIN expedientes e ON e.id = o.expediente_id LEFT JOIN proformas p ON p.factura_op_id = o.id
           LEFT JOIN facturae fe ON fe.operacion_id = o.id
           WHERE o.tipo = 'factura_emitida' AND o.estado = 'activa' AND substr(o.fecha, 1, 4) = ?
           ORDER BY o.fecha, o.referencia""", (str(anio),)).fetchall()
    salida = []
    for f in filas:
        pend = op.pendiente_de(con, f)
        estado = "cobrada" if pend <= 0 else ("pendiente" if pend == f["importe_cent"] else "parcial")
        salida.append({**dict(f), "pendiente": max(pend, 0), "cobrado": f["importe_cent"] - max(pend, 0),
                       "estado_cobro": estado})
    return salida


def numeracion(con, anio: int) -> list[str]:
    """Avisos de la serie F<aa>_ del año: números repetidos o que faltan.

    Cuentan las apuntadas a mano y las expedidas aquí (P23; una anulada conserva su número). Un
    número que falta suele ser una factura emitida en la AEAT y no apuntada aquí.
    """
    prefijo = f"F{anio % 100:02d}_"
    filas = con.execute("SELECT referencia, estado FROM operaciones WHERE tipo = 'factura_emitida'"
                        " AND referencia LIKE ?", (prefijo + "%",)).fetchall()
    activos: dict[int, int] = {}
    usados: set[int] = set()
    for f in filas:
        resto = f["referencia"][len(prefijo):]
        if not resto.isdigit():
            continue
        usados.add(int(resto))
        if f["estado"] == "activa":
            activos[int(resto)] = activos.get(int(resto), 0) + 1
    avisos = [f"La factura {prefijo}{n:03d} está apuntada {veces} veces." for n, veces in sorted(activos.items())
              if veces > 1]
    if usados:
        faltan = [n for n in range(1, max(usados)) if n not in usados]
        if faltan:
            avisos.append("Faltan en la serie: " + ", ".join(f"{prefijo}{n:03d}" for n in faltan) +
                          ". ¿Se emitieron en la AEAT sin apuntarlas aquí?")
    # P23: los números del programa que salen dos veces (dos equipos sin conexión) los avisa `facturas_expedidas`.
    return avisos


def anticipos_sin_proforma(con) -> list[dict]:
    """Cobros a cuenta (cuenta 438) que no vienen de una proforma: cobrados sin factura emitida."""
    return [dict(f) for f in con.execute(
        """SELECT a.fecha, a.concepto, SUM(ap.haber_cent - ap.debe_cent) AS importe, e.codigo AS expediente
           FROM apuntes ap JOIN asientos a ON a.id = ap.asiento_id
           LEFT JOIN operaciones o ON o.asiento_id = a.id LEFT JOIN expedientes e ON e.id = ap.expediente_id
           WHERE ap.cuenta = '438' AND COALESCE(o.tipo, '') NOT IN ('cobro_proforma', 'aplicar_anticipo')
             AND COALESCE(o.estado, 'activa') = 'activa' AND a.anula_a IS NULL
             AND NOT EXISTS (SELECT 1 FROM asientos z WHERE z.anula_a = a.id)
           GROUP BY a.id HAVING importe <> 0 ORDER BY a.fecha""").fetchall()]


def resumen(con, anio: int) -> dict:
    facturas = del_anio(con, anio)
    pend_proformas = proformas.pendientes(con)
    return {
        "facturas": facturas,
        "total": sum(f["importe_cent"] for f in facturas),
        "pendiente": sum(f["pendiente"] for f in facturas),
        "proformas": pend_proformas,
        "proformas_cobradas": [p for p in pend_proformas if p["cobrado"]],
        "anticipos": anticipos_sin_proforma(con),
        "numeracion": numeracion(con, anio),
        "serie": f"F{anio % 100:02d}_",
    }
