"""Guardar y deshacer operaciones."""

from __future__ import annotations

import json
from datetime import date
from ..bd import ahora, nuevo_id, transaccion, usuario_actual
from ..contabilidad import Linea, anular_asiento, registrar_asiento
from ..terceros import DatoInvalido
from .bienes import _insertar_bien, amortizado
from .comun import Plan
from .preparar import preparar
from .tipos import TIPOS_CIERRE, TIPOS_INTERNACIONALES


# --- Guardar y deshacer ----------------------------------------------------------------------------

def apuntar(con, tipo: str, datos: dict, usuario_id: str | None = None) -> str:
    with transaccion(con):
        plan = preparar(con, tipo, datos)
        id_op = _guardar(con, plan, datos, usuario_id)
        if plan.datos_extra.get("proforma") and tipo == "factura_emitida":
            _sustituir_proforma(con, plan, id_op, usuario_id)
    return id_op


def _sustituir_proforma(con, factura: Plan, id_factura: str, usuario_id) -> None:
    """Enlaza la proforma (y su hito) con la factura y le aplica lo cobrado de la proforma."""
    from .. import proformas

    id_p = factura.datos_extra["proforma"]
    proformas.vincular_factura(con, id_p, id_factura)
    anticipo = min(proformas.cobrado(con, id_p), factura.importe_cent)
    if anticipo > 0:
        lineas = [Linea("438", debe_cent=anticipo, tercero_id=factura.tercero_id, expediente_id=factura.expediente_id),
                  Linea("430", haber_cent=anticipo, tercero_id=factura.tercero_id, expediente_id=factura.expediente_id)]
        _guardar(con, Plan("aplicar_anticipo", factura.fecha, f"Anticipo aplicado a la factura {factura.referencia}",
                           anticipo, lineas, factura.expediente_id, factura.tercero_id, factura.referencia,
                           vinculo_id=id_factura, datos_extra={"proforma": id_p}), {}, usuario_id)


def siguiente_factura(con, anio: int | None = None, serie: str = "F") -> str:
    """Siguiente número de la serie de facturas del año (F26_001, F26_002...; rectificativas: R26_001...)."""
    anio = anio or date.today().year
    prefijo = f"{serie}{anio % 100:02d}_"
    tipo = "rectificativa_emitida" if serie == "R" else "factura_emitida"
    numeros = [int(r[0][len(prefijo):]) for r in con.execute(
        "SELECT referencia FROM operaciones WHERE tipo = ? AND referencia LIKE ?", (tipo, prefijo + "%"))
        if r[0][len(prefijo):].isdigit()]
    return f"{prefijo}{max(numeros, default=0) + 1:03d}"


def _guardar(con, plan: Plan, datos: dict, usuario_id: str | None = None) -> str:
    tipo = plan.tipo
    usuario_id = usuario_id or usuario_actual.get()
    datos = {**{k: v for k, v in datos.items() if not k.startswith("_")}, **plan.datos_extra}
    id_op = nuevo_id()
    with transaccion(con):
        id_asiento = registrar_asiento(con, plan.fecha, plan.concepto, plan.lineas, origen=tipo, origen_id=id_op,
                                       usuario_id=usuario_id)
        con.execute(
            "INSERT INTO operaciones (id, tipo, fecha, concepto, importe_cent, datos, asiento_id, expediente_id,"
            " tercero_id, referencia, vinculo_id, pendiente, grupo, usuario_id, creado, ambito)"
            " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (id_op, tipo, plan.fecha, plan.concepto, plan.importe_cent,
             json.dumps(datos, ensure_ascii=False),
             id_asiento, plan.expediente_id, plan.tercero_id, plan.referencia, plan.vinculo_id, int(plan.pendiente),
             plan.grupo, usuario_id, ahora(), plan.ambito))
        for l in plan.iva:
            con.execute("INSERT INTO iva_lineas (id, operacion_id, lado, fecha, base_cent, pct, cuota_cent, deducible,"
                        " inversion, regimen, rectificacion) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                        (nuevo_id(), id_op, l["lado"], plan.fecha, l["base_cent"], l["pct"], l["cuota_cent"],
                         l["deducible"], l["inversion"], l.get("regimen", "interior"), int(l.get("rectificacion", 0))))
        if plan.bien:
            b = plan.bien
            _insertar_bien(con, id_op, b["nombre"], b["cuenta"], b["fecha_alta"], b["valor_cent"],
                           b.get("pct_anual"), b.get("escaso_valor"))
        if plan.prestamo:
            p = plan.prestamo
            con.execute("INSERT INTO prestamos (id, operacion_id, nombre, banco, fecha, capital_cent, cuenta)"
                        " VALUES (?,?,?,?,?,?,?)", (nuevo_id(), id_op, p["nombre"], p["banco"], plan.fecha,
                                                     p["capital_cent"], p["cuenta"]))
        if plan.baja_bien:
            con.execute("UPDATE bienes SET estado = 'baja', fecha_baja = ? WHERE id = ?", (plan.fecha, plan.baja_bien))
    return id_op


def deshacer(con, id_op: str, motivo: str = "", usuario_id: str | None = None, *, _reapertura: bool = False) -> None:
    """Registra el asiento inverso (con la misma fecha) y marca la operación como deshecha."""
    op = con.execute("SELECT * FROM operaciones WHERE id = ?", (id_op,)).fetchone()
    if op is None:
        raise DatoInvalido("No existe esa operación.")
    if op["tipo"] in TIPOS_CIERRE and not _reapertura:
        raise DatoInvalido("Es un asiento del cierre del ejercicio: para deshacerlo, reabre el ejercicio.")
    if op["estado"] != "activa":
        raise DatoInvalido("Esa operación ya está deshecha.")
    if op["tipo"] == "aplicar_anticipo":
        raise DatoInvalido("Se deshace junto con su factura.")
    from .comun import NUMERA_EL_PROGRAMA, es_expedida

    expedida = es_expedida(con, id_op)
    if expedida and not NUMERA_EL_PROGRAMA.get():
        raise DatoInvalido(f"Es la factura expedida {expedida}: no se deshace. Se corrige con una rectificativa o, si "
                           "no se ha entregado, se anula desde su ficha (Facturas emitidas).")
    if op["tipo"] == "importacion" and con.execute(
            "SELECT 1 FROM operaciones WHERE tipo = 'despacho_aduana' AND estado = 'activa'"
            " AND json_extract(datos, '$.importacion') = ?", (id_op,)).fetchone():
        raise DatoInvalido("Tiene el despacho de aduana apuntado: deshaz antes el despacho.")
    if op["tipo"] == "prestamo" and con.execute(
            """SELECT 1 FROM operaciones o JOIN prestamos p ON p.id = json_extract(o.datos, '$.prestamo')
               WHERE o.tipo = 'prestamo_cuota' AND o.estado = 'activa' AND p.operacion_id = ?""", (id_op,)).fetchone():
        raise DatoInvalido("El préstamo tiene cuotas apuntadas: deshazlas antes.")
    if op["tipo"] == "cobro_proforma":
        p = con.execute("SELECT numero, estado FROM proformas WHERE id = ?",
                        (json.loads(op["datos"]).get("proforma"),)).fetchone()
        if p and p["estado"] == "facturada":
            raise DatoInvalido(f"La proforma {p['numero']} ya está facturada: deshaz antes su factura.")
    with transaccion(con):
        # El anticipo aplicado a una factura se deshace con ella.
        for (id_ap,) in con.execute("SELECT id FROM operaciones WHERE vinculo_id = ? AND tipo = 'aplicar_anticipo'"
                                    " AND estado = 'activa'", (id_op,)).fetchall():
            ap = con.execute("SELECT * FROM operaciones WHERE id = ?", (id_ap,)).fetchone()
            anular_asiento(con, ap["asiento_id"], ap["fecha"], motivo or "deshecha con su factura", usuario_id)
            con.execute("UPDATE operaciones SET estado = 'deshecha' WHERE id = ?", (id_ap,))
        if con.execute("SELECT 1 FROM operaciones WHERE vinculo_id = ? AND estado = 'activa'", (id_op,)).fetchone():
            raise DatoInvalido("Tiene cobros o pagos apuntados: deshaz antes esos.")
        if con.execute("SELECT 1 FROM operaciones WHERE estado = 'activa' AND json_extract(datos, '$.original') = ?",
                       (id_op,)).fetchone():
            raise DatoInvalido("Tiene facturas rectificativas apuntadas: deshaz antes esas.")
        if con.execute("SELECT 1 FROM operaciones WHERE estado = 'activa' AND json_extract(datos, '$.origen') = ?",
                       (id_op,)).fetchone():
            raise DatoInvalido("Su saldo a favor se ha aplicado o devuelto: deshaz antes esa operación.")
        bienes_op = [b["id"] for b in con.execute("SELECT id FROM bienes WHERE operacion_id = ? AND estado <> 'anulado'",
                                                  (id_op,))]
        if any(amortizado(con, b) for b in bienes_op):
            raise DatoInvalido("El bien comprado con este gasto ya tiene amortizaciones apuntadas: deshaz antes esas.")
        anular_asiento(con, op["asiento_id"], op["fecha"], motivo or "deshecha", usuario_id)
        con.execute("UPDATE operaciones SET estado = 'deshecha' WHERE id = ?", (id_op,))
        con.execute("UPDATE bienes SET estado = 'anulado' WHERE operacion_id = ?", (id_op,))
        con.execute("UPDATE prestamos SET estado = 'anulado' WHERE operacion_id = ?", (id_op,))
        if op["tipo"] == "venta_bien":          # el bien vuelve a estar en uso
            con.execute("UPDATE bienes SET estado = 'activo', fecha_baja = NULL WHERE id = ? AND estado = 'baja'",
                        (json.loads(op["datos"]).get("bien"),))
        if op["tipo"] == "factura_emitida":
            from .. import proformas

            proformas.desvincular_factura(con, id_op)
        if op["tipo"] in ("gasto_factura", "gasto_sin_factura", *TIPOS_INTERNACIONALES):
            from .. import recibidos

            recibidos.al_deshacer(con, id_op)
        from .. import bancos

        bancos.al_deshacer(con, id_op)       # sus movimientos del banco vuelven a estar por apuntar
