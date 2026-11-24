"""Preparar las operaciones de gastos: gastos con y sin factura, pagos y traspasos."""

from __future__ import annotations

import json
from decimal import Decimal
from ..contabilidad import Linea
from ..terceros import DatoInvalido
from .bolsas import _bolsa, _cuenta_de
from .calculo import _eur, _importe, _linea_iva, _p, _pct, _r, desglose_desde_total, leer_lineas_iva
from .comun import Plan, _banco, _expediente, _movimiento, _tercero, pendiente_de
from .. import limites
from .tipos import (CLASES_BIEN, GRUPOS_GASTO, JUSTIFICANTES, MANUTENCION, REPRESENTACION, TIPOS_A_PAGAR,
                    TIPOS_GASTO, TRATAMIENTOS, VEHICULO, tipos_gasto)

D = Decimal


def _coste_gastos(con, tipo_gasto: str, desde: str, hasta: str, socio: str | None = None) -> int:
    """Lo ya apuntado en un tipo de gasto entre dos fechas (lo que resta en el resultado), opcionalmente de un socio."""
    filas = con.execute(
        """SELECT o.datos, SUM(ap.debe_cent - ap.haber_cent) AS coste FROM operaciones o
           JOIN apuntes ap ON ap.asiento_id = o.asiento_id
           WHERE o.estado = 'activa' AND ap.cuenta = ? AND o.fecha BETWEEN ? AND ? GROUP BY o.id""",
        (tipo_gasto, desde, hasta)).fetchall()
    return sum(f["coste"] for f in filas
               if socio is None or (json.loads(f["datos"]).get("socio_imputado") or "") == (socio or ""))


def _exceso_manutencion(con, fecha, coste, socio, d, detalle) -> int:
    """Comida en viaje de trabajo: en efectivo no es deducible; con medio electrónico, hasta el límite diario."""
    if not d.get("pago_electronico"):
        detalle.append(("Comida pagada en efectivo: no deducible en el IRPF", coste))
        return coste
    limite = limites.de_fecha(fecha).manutencion(bool(d.get("pernocta")))
    ya = _coste_gastos(con, MANUTENCION, fecha, fecha, socio)
    exceso = max(0, ya + coste - limite) if ya < limite else coste
    if exceso:
        detalle.append((f"Pasa del límite diario de {_eur(limite)} € por persona: no deducible", min(exceso, coste)))
    return min(exceso, coste)


def _exceso_representacion(con, fecha, coste, detalle) -> int:
    """Atenciones a clientes: deducibles hasta un porcentaje de la cifra de negocios del año (estimada con lo
    facturado). El porcentaje es el del archivo de límites del año."""
    anio = fecha[:4]
    ingresos = -_movimiento(con, ["705"], f"{anio}-01-01", f"{anio}-12-31")
    porcentaje = limites.de_fecha(fecha).representacion_pct
    limite = _r(D(max(ingresos, 0)) * porcentaje / 100)
    ya = _coste_gastos(con, REPRESENTACION, f"{anio}-01-01", f"{anio}-12-31")
    exceso = min(coste, max(0, ya + coste - limite))
    if exceso:
        detalle.append((f"Pasa del {limites.pct(porcentaje)} % de la cifra de negocios ({_eur(limite)} € con lo "
                        "facturado hasta hoy): "
                        "no deducible", exceso))
    return exceso



def _lineas_iva_gasto(partes, deducible: bool, inversion: bool) -> list[dict]:
    """Líneas de IVA de un gasto: con deducción parcial, una deducible y otra con el resto (no deducible)."""
    lineas = []
    for b, p, c, b_ded, c_ded in partes:
        if not deducible or (b_ded, c_ded) == (b, c):
            lineas.append(_linea_iva("soportado", b, p, c, deducible, inversion))
        else:
            lineas.append(_linea_iva("soportado", b_ded, p, c_ded, True, inversion))
            lineas.append(_linea_iva("soportado", b - b_ded, p, c - c_ded, False, inversion))
    return lineas


class _PrepararGastos:
    @staticmethod
    def _gasto(con, fecha, concepto, d, con_factura: bool) -> Plan:
        if not con_factura and not concepto:
            raise DatoInvalido("Escribe el concepto del gasto.")
        ret = _pct(d.get("ret_pct"), "La retención") if con_factura else D(0)
        varios = leer_lineas_iva(d.get("lineas")) if con_factura else []
        if varios:
            # varios tipos de IVA: una base por tipo; el total sale de sumar
            tramos = [(b, p, _r(D(b) * p)) for b, p in varios]
            base = sum(b for b, _, _ in tramos)
            cuota_iva = sum(c for _, _, c in tramos)
            cuota_ret = _r(base * ret)
            total = base + cuota_iva - cuota_ret
            escrito = _importe(d.get("total"), "El total", opcional=True)
            if escrito and abs(escrito - total) > len(tramos):
                raise DatoInvalido(f"El total de la factura ({_eur(escrito)} €) no coincide con el calculado "
                                   f"con las bases ({_eur(total)} €). Revisa las bases y los tipos.")
        else:
            total = _importe(d.get("total"), "El importe")
            iva = _pct(d.get("iva_pct"), "El IVA") if con_factura else D(0)
            base, cuota_iva, cuota_ret = desglose_desde_total(total, iva, ret)
            tramos = [(base, iva, cuota_iva)] if con_factura else []
        tipo_gasto = d.get("tipo_gasto") or ""
        if tipo_gasto not in tipos_gasto(con):
            raise DatoInvalido("Elige el tipo de gasto.")
        grupo = d.get("grupo") or "comunes"
        if grupo not in GRUPOS_GASTO:
            raise DatoInvalido("Grupo de gasto desconocido.")
        e = _expediente(con, d.get("expediente"))
        id_e = e["id"] if e else None
        proveedor = _tercero(con, d.get("tercero"), False, "proveedor")
        imputado = d.get("socio_imputado") or None
        if imputado:
            _banco(con, imputado, "Gasto de un socio", ("socio",))
        trat = TRATAMIENTOS[tipo_gasto]
        # afectación exclusiva (vehículo usado solo en la actividad): se deduce todo, IVA e IRPF
        exclusivo = bool(d.get("afectacion_exclusiva"))
        no_deducible = bool(d.get("no_deducible")) or (not trat.irpf_deducible and not exclusivo)
        justificante = d.get("justificante") or ("factura" if con_factura else "recibo")
        if justificante not in JUSTIFICANTES:
            raise DatoInvalido("Tipo de justificante desconocido.")
        # El IVA solo se deduce con factura (o ticket con el NIF de CEREN) y nunca en atenciones a clientes
        # ni en la actividad exenta: si no, va al gasto. El tipo de gasto puede deducir solo una parte (vehículo).
        # Tampoco se deduce si la factura va a nombre de un socio: deduce quien figura como destinatario
        # (docs/consultas/respuesta_asesoria.md, punto 11). En las comidas en viaje el socio no es el
        # destinatario de la factura sino quien comió (para su límite diario): ahí manda el justificante.
        pct_deducible = 100 if exclusivo else trat.iva_deducible
        a_nombre_de_socio = bool(imputado) and tipo_gasto != MANUTENCION
        deducible = (grupo != "exenta" and justificante != "ticket" and pct_deducible > 0
                     and not a_nombre_de_socio)
        inversion = trat.inversion
        partes = []                    # por tramo: (base, %, cuota, base deducible, cuota deducible)
        for b, p, c in tramos:
            if not deducible:
                partes.append((b, p, c, 0, 0))
            elif pct_deducible == 100:
                partes.append((b, p, c, b, c))
            else:
                partes.append((b, p, c, _r(Decimal(b) * pct_deducible / 100), _r(Decimal(c) * pct_deducible / 100)))
        iva_deducido = sum(x[4] for x in partes)
        coste = base + cuota_iva - iva_deducido
        lineas = [Linea(tipo_gasto, debe_cent=coste, tercero_id=proveedor, expediente_id=id_e)]
        if iva_deducido:
            lineas.append(Linea("472", debe_cent=iva_deducido, tercero_id=proveedor))
        if cuota_ret:
            lineas.append(Linea("4751", haber_cent=cuota_ret, tercero_id=proveedor))
        pagador = d.get("banco") or ""
        if pagador == "pendiente":
            if not con_factura:
                raise DatoInvalido("Un gasto sin factura se apunta cuando se paga.")
            lineas.append(Linea("410", haber_cent=total, tercero_id=proveedor, expediente_id=id_e))
        else:
            b = _banco(con, pagador, "Pagado desde", ("banco", "socio"))
            if d.get("asume_socio") and b["clase"] != "socio":
                raise DatoInvalido("«Lo asume el socio» solo vale si lo ha pagado un socio de su bolsillo.")
            if b["clase"] == "socio" and d.get("asume_socio"):
                # Factura a nombre de CEREN que paga y asume el socio: CEREN no le debe nada;
                # lo pagado es una aportación suya a la comunidad.
                lineas.append(Linea(b["cuenta_aportaciones"] or "118", haber_cent=total,
                                    concepto=f"Gasto asumido por {b['nombre']}"))
            else:
                lineas.append(Linea(_cuenta_de(b), haber_cent=total, expediente_id=id_e))
        numero = (d.get("numero") or "").strip() or None
        nombre = concepto or tipos_gasto(con)[tipo_gasto]
        detalle = [("Base" + (" (suma de las bases)" if len(tramos) > 1 else ""), base)]
        if con_factura:
            nota = ("" if pct_deducible == 100 else
                    f" (deducible el {pct_deducible} %: el resto va al gasto)") if deducible else " (no deducible: va al gasto)"
            if len(tramos) > 1:
                detalle += [(f"IVA {_p(p)} % de {_eur(b)} €" + nota, c) for b, p, c in tramos]
            else:
                detalle.append((f"IVA {_p(tramos[0][1])} %" + nota, cuota_iva))
        if cuota_ret:
            detalle.append((f"Retención {_p(ret)} % (la ingresamos con el 111)", -cuota_ret))
        detalle.append(("Total a pagar", total))
        if imputado:
            detalle.append((f"A nombre de {_bolsa(con, imputado)['nombre']} (lo paga CEREN)", coste))
        importe_no_deducible = coste if no_deducible else 0
        if trat.limite_irpf == "manutencion" and not no_deducible:
            importe_no_deducible = _exceso_manutencion(con, fecha, coste, imputado, d, detalle)
        elif trat.limite_irpf == "representacion" and not no_deducible:
            importe_no_deducible = _exceso_representacion(con, fecha, coste, detalle)
        if cuota_iva and not deducible and con_factura and grupo != "exenta":
            motivo = ("ticket sin el NIF de CEREN" if justificante == "ticket"
                      else "la factura va a nombre de un socio" if a_nombre_de_socio and pct_deducible > 0
                      else "atenciones a clientes")
            detalle.append(("IVA no deducible: " + motivo, cuota_iva))
        elif cuota_iva and deducible and iva_deducido < cuota_iva:
            detalle.append((f"IVA que va al gasto (se deduce el {pct_deducible} %)", cuota_iva - iva_deducido))
        if no_deducible:
            detalle.append(("No deducible en el IRPF (cuenta en el resultado, no en los impuestos)"
                            + (": vehículo sin uso exclusivo en la actividad" if tipo_gasto == VEHICULO else ""), coste))
        bien = None
        if inversion:
            clase = CLASES_BIEN[tipo_gasto][0]
            del_anio = limites.de_fecha(fecha)
            pct = del_anio.amortizacion(tipo_gasto)
            escaso = coste <= del_anio.escaso_valor_cent
            bien = {"nombre": nombre, "cuenta": tipo_gasto, "fecha_alta": fecha, "valor_cent": coste,
                    "pct_anual": "100" if escaso else pct, "escaso_valor": int(escaso)}
            detalle.append((f"Bien de inversión ({clase.lower()}): " + (
                "de escaso valor, se amortiza entero este año" if escaso else f"se amortiza al {pct} % anual"), coste))
        return Plan("gasto_factura" if con_factura else "gasto_sin_factura", fecha,
                    nombre + (f" · factura {numero}" if numero else ""), total, lineas, id_e, proveedor, numero,
                    pendiente=pagador == "pendiente", grupo=grupo, detalle=detalle,
                    iva=_lineas_iva_gasto(partes, deducible, inversion), bien=bien,
                    datos_extra={"socio_imputado": imputado or "", "no_deducible": "1" if no_deducible else "",
                                 "importe_no_deducible": importe_no_deducible, "justificante": justificante})

    @staticmethod
    def gasto_factura(con, fecha, concepto, d) -> Plan:
        return _PrepararGastos._gasto(con, fecha, concepto, d, True)

    @staticmethod
    def gasto_sin_factura(con, fecha, concepto, d) -> Plan:
        return _PrepararGastos._gasto(con, fecha, concepto, d, False)

    @staticmethod
    def pago_proveedor(con, fecha, concepto, d) -> Plan:
        g = con.execute(f"SELECT * FROM operaciones WHERE id = ? AND tipo IN ({', '.join('?' for _ in TIPOS_A_PAGAR)})"
                        " AND pendiente = 1 AND estado = 'activa'", (d.get("gasto") or "", *TIPOS_A_PAGAR)).fetchone()
        if g is None:
            raise DatoInvalido("Elige el gasto pendiente que se paga.")
        pend = pendiente_de(con, g)
        importe = _importe(d.get("importe"), "El importe", opcional=True) or pend
        if pend <= 0:
            raise DatoInvalido("Ese gasto ya está pagado.")
        moneda = json.loads(g["datos"]).get("moneda") or "EUR"
        b = _banco(con, d.get("banco"), "De dónde sale", ("banco", "socio"))
        if d.get("liquida") and moneda != "EUR":
            # Factura en otra moneda: se salda entera; lo que el banco cargó de más o de menos
            # respecto a lo apuntado al cambio de la factura es diferencia de cambio (668 / 768).
            diferencia = importe - pend
            lineas = [Linea("410", debe_cent=pend, tercero_id=g["tercero_id"], expediente_id=g["expediente_id"]),
                      Linea(_cuenta_de(b), haber_cent=importe, expediente_id=g["expediente_id"])]
            if diferencia > 0:
                lineas.append(Linea("668", debe_cent=diferencia))
            elif diferencia < 0:
                lineas.append(Linea("768", haber_cent=-diferencia))
            detalle = [("Pendiente (al cambio de la factura)", pend), (f"Cargado por el banco (factura en {moneda})", importe),
                       ("Diferencia de cambio: " + ("pérdida" if diferencia > 0 else "ganancia"), abs(diferencia)),
                       ("Queda", 0)]
            return Plan("pago_proveedor", fecha, concepto or f"Pago: {g['concepto']}", pend, lineas,
                        g["expediente_id"], g["tercero_id"], g["referencia"], vinculo_id=g["id"], detalle=detalle,
                        datos_extra={"pagado_banco_cent": importe, "diferencia_cambio_cent": diferencia})
        if importe > pend:
            raise DatoInvalido(f"Solo quedan {pend / 100:.2f} € por pagar de ese gasto."
                               + (" Si la factura es en otra moneda, marca «Salda la factura»." if moneda != "EUR" else ""))
        lineas = [Linea("410", debe_cent=importe, tercero_id=g["tercero_id"], expediente_id=g["expediente_id"]),
                  Linea(_cuenta_de(b), haber_cent=importe, expediente_id=g["expediente_id"])]
        return Plan("pago_proveedor", fecha, concepto or f"Pago: {g['concepto']}", importe, lineas,
                    g["expediente_id"], g["tercero_id"], g["referencia"], vinculo_id=g["id"],
                    detalle=[("Pendiente antes", pend), ("Pagado", importe), ("Queda", pend - importe)])

    @staticmethod
    def traspaso(con, fecha, concepto, d) -> Plan:
        o, de = _banco(con, d.get("origen"), "Sale de"), _banco(con, d.get("destino"), "Entra en")
        if o["codigo"] == de["codigo"]:
            raise DatoInvalido("El origen y el destino son el mismo.")
        importe = _importe(d.get("importe"), "El importe")
        return Plan("traspaso", fecha, concepto or f"Traspaso {o['nombre']} → {de['nombre']}", importe,
                    [Linea(_cuenta_de(de), debe_cent=importe), Linea(_cuenta_de(o), haber_cent=importe)])
