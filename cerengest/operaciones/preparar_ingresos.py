"""Preparar las operaciones de ingresos: facturas emitidas, cobros, provisiones y tasas."""

from __future__ import annotations

from datetime import date
from ..contabilidad import Linea
from ..terceros import DatoInvalido
from .bolsas import _cuenta_de
from .calculo import _importe, _linea_iva, _p, _pct, _r
from .comun import Plan, _banco, _expediente, _tercero, numero_a_mano, pendiente_de


class _PrepararIngresos:
    @staticmethod
    def factura_emitida(con, fecha, concepto, d) -> Plan:
        numero = (d.get("numero") or "").strip()
        if not numero:
            raise DatoInvalido("Falta el número de factura.")
        numero_a_mano(con, numero, "la factura")
        dup = con.execute("SELECT 1 FROM operaciones WHERE tipo = 'factura_emitida' AND referencia = ? AND estado = 'activa'",
                          (numero,)).fetchone()
        if dup:
            raise DatoInvalido(f"La factura {numero} ya está apuntada.")
        pro = None
        if d.get("proforma"):
            pro = con.execute("SELECT * FROM proformas WHERE id = ?", (d["proforma"],)).fetchone()
            if pro is None or pro["estado"] != "emitida":
                raise DatoInvalido("Esa proforma ya está sustituida por una factura o anulada.")
            if d.get("expediente") and d["expediente"] != pro["expediente_id"]:
                raise DatoInvalido(f"La proforma {pro['numero']} es de otro expediente.")
        e = _expediente(con, d.get("expediente") or (pro["expediente_id"] if pro else None))
        cliente = _tercero(con, d.get("tercero") or (e["cliente_id"] if e else None), True, "cliente")
        base = _importe(d.get("base"), "La base imponible")
        iva, ret = _pct(d.get("iva_pct"), "El IVA"), _pct(d.get("ret_pct"), "La retención")
        suplidos = _importe(d.get("suplidos"), "Los suplidos", opcional=True)
        cuota_iva, cuota_ret = _r(base * iva), _r(base * ret)
        total = base + cuota_iva - cuota_ret + suplidos
        id_e = e["id"] if e else None
        lineas = [Linea("430", debe_cent=total, tercero_id=cliente, expediente_id=id_e)]
        if cuota_ret:
            lineas.append(Linea("473", debe_cent=cuota_ret, tercero_id=cliente, expediente_id=id_e))
        lineas.append(Linea("705", haber_cent=base, tercero_id=cliente, expediente_id=id_e))
        if cuota_iva:
            lineas.append(Linea("477", haber_cent=cuota_iva, tercero_id=cliente, expediente_id=id_e))
        if suplidos:
            lineas.append(Linea("4400", haber_cent=suplidos, tercero_id=cliente, expediente_id=id_e))
        concepto = concepto or (f"{e['codigo']} {e['titulo']}" if e else "Factura")
        detalle = [("Base imponible", base), (f"IVA {_p(iva)} %", cuota_iva)]
        if cuota_ret:
            detalle.append((f"Retención {_p(ret)} %", -cuota_ret))
        if suplidos:
            detalle.append(("Suplidos", suplidos))
        detalle.append(("Total a cobrar", total))
        if pro:
            anticipo = con.execute(
                "SELECT COALESCE(SUM(importe_cent), 0) FROM operaciones WHERE tipo = 'cobro_proforma'"
                " AND estado = 'activa' AND json_extract(datos, '$.proforma') = ?", (pro["id"],)).fetchone()[0]
            detalle.append((f"Sustituye a la proforma {pro['numero']}", total))
            if anticipo:
                detalle.append(("Ya cobrado de la proforma (se aplica a la factura)", -min(anticipo, total)))
        from ..cobros import vencimiento_por_defecto

        vence = (d.get("vencimiento") or "").strip() or vencimiento_por_defecto(con, fecha, cliente)
        try:
            vence = date.fromisoformat(vence).isoformat()
        except ValueError as exc:
            raise DatoInvalido("Fecha de vencimiento no válida.", campo="vencimiento") from exc
        if vence < fecha:
            raise DatoInvalido("El vencimiento no puede ser anterior a la factura.", campo="vencimiento")
        detalle.append(("Vence el " + f"{vence[8:10]}/{vence[5:7]}/{vence[:4]}", total))
        return Plan("factura_emitida", fecha, f"Factura {numero} · {concepto}", total, lineas, id_e, cliente, numero,
                    pendiente=True, detalle=detalle,
                    iva=[_linea_iva("repercutido", base, iva, cuota_iva)],
                    datos_extra={"vencimiento": vence, **({"proforma": pro["id"]} if pro else {})})

    @staticmethod
    def cobro(con, fecha, concepto, d) -> Plan:
        f = con.execute("SELECT * FROM operaciones WHERE id = ? AND tipo = 'factura_emitida' AND estado = 'activa'",
                        (d.get("factura") or "",)).fetchone()
        if f is None:
            raise DatoInvalido("Elige la factura que se cobra.")
        pend = pendiente_de(con, f)
        importe = _importe(d.get("importe"), "El importe", opcional=True) or pend
        if pend <= 0:
            raise DatoInvalido(f"La factura {f['referencia']} ya está cobrada.")
        if importe > pend:
            raise DatoInvalido(f"Solo quedan {pend / 100:.2f} € por cobrar de la factura {f['referencia']}.")
        b = _banco(con, d.get("banco"), "Dónde entra", ("banco", "socio"))
        lineas = [Linea(_cuenta_de(b), debe_cent=importe, expediente_id=f["expediente_id"]),
                  Linea("430", haber_cent=importe, tercero_id=f["tercero_id"], expediente_id=f["expediente_id"])]
        return Plan("cobro", fecha, concepto or f"Cobro factura {f['referencia']}", importe, lineas,
                    f["expediente_id"], f["tercero_id"], f["referencia"], vinculo_id=f["id"],
                    detalle=[("Pendiente antes", pend), ("Cobrado", importe), ("Queda", pend - importe)])

    @staticmethod
    def cobro_proforma(con, fecha, concepto, d) -> Plan:
        from .. import proformas

        p = con.execute("SELECT * FROM proformas WHERE id = ?", (d.get("proforma") or "",)).fetchone()
        if p is None:
            raise DatoInvalido("Elige la proforma que se cobra.")
        if p["estado"] != "emitida":
            raise DatoInvalido(f"La proforma {p['numero']} ya está facturada o anulada: apunta el cobro de su factura.")
        pend = p["total_cent"] - proformas.cobrado(con, p["id"])
        if pend <= 0:
            raise DatoInvalido(f"La proforma {p['numero']} ya está cobrada entera.")
        importe = _importe(d.get("importe"), "El importe", opcional=True) or pend
        e = con.execute("SELECT cliente_id FROM expedientes WHERE id = ?", (p["expediente_id"],)).fetchone()
        b = _banco(con, d.get("banco"), "Dónde entra", ("banco", "socio"))
        lineas = [Linea(_cuenta_de(b), debe_cent=importe, expediente_id=p["expediente_id"]),
                  Linea("438", haber_cent=importe, tercero_id=e["cliente_id"], expediente_id=p["expediente_id"])]
        detalle = [("Total de la proforma", p["total_cent"]), ("Cobrado ahora", importe),
                   ("Queda por cobrar", pend - importe),
                   ("Aviso: el IVA ya se ha devengado; emite la factura en la AEAT", importe)]
        return Plan("cobro_proforma", fecha, concepto or f"Cobro proforma {p['numero']}", importe, lineas,
                    p["expediente_id"], e["cliente_id"], p["numero"], detalle=detalle,
                    datos_extra={"proforma": p["id"]})

    @staticmethod
    def provision_tasas(con, fecha, concepto, d) -> Plan:
        e = _expediente(con, d.get("expediente"), obligatorio=True)
        cliente = _tercero(con, d.get("tercero") or e["cliente_id"], False, "cliente")
        importe = _importe(d.get("importe"), "El importe")
        b = _banco(con, d.get("banco"), "Dónde entra", ("banco", "socio"))
        lineas = [Linea(_cuenta_de(b), debe_cent=importe, expediente_id=e["id"]),
                  Linea("4400", haber_cent=importe, tercero_id=cliente, expediente_id=e["id"])]
        return Plan("provision_tasas", fecha, concepto or f"Dinero para tasas · {e['codigo']}", importe, lineas,
                    e["id"], cliente)

    @staticmethod
    def pago_tasa_cliente(con, fecha, concepto, d) -> Plan:
        e = _expediente(con, d.get("expediente"), obligatorio=True)
        cliente = _tercero(con, d.get("tercero") or e["cliente_id"], False, "cliente")
        importe = _importe(d.get("importe"), "El importe")
        b = _banco(con, d.get("banco"), "De dónde sale", ("banco", "socio"))
        lineas = [Linea("4400", debe_cent=importe, tercero_id=cliente, expediente_id=e["id"]),
                  Linea(_cuenta_de(b), haber_cent=importe, expediente_id=e["id"])]
        return Plan("pago_tasa_cliente", fecha, concepto or f"Tasa por cuenta del cliente · {e['codigo']}", importe,
                    lineas, e["id"], cliente)
