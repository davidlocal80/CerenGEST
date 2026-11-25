"""Preparar las operaciones de socios e impuestos."""

from __future__ import annotations

from ..contabilidad import Linea
from ..terceros import DatoInvalido
from .bolsas import _cuenta_de, cuenta_resultado, es_grupo
from .calculo import _eur, _importe
from .comun import Plan, _banco, _movimiento, pendiente_compensar, trimestre_fechas


class _PrepararSociosImpuestos:

    @staticmethod
    def _socio(con, fecha, concepto, d, retira: bool) -> Plan:
        s = _banco(con, d.get("socio"), "Socio", ("socio",))
        b = _banco(con, d.get("banco"), "Banco")
        importe = _importe(d.get("importe"), "El importe")
        # Retirada a cuenta del beneficio → cuenta de resultado (557x); préstamos, devoluciones y
        # aportaciones → cuenta corriente (551x).
        # P25: en una pareja o familia no hay beneficio que repartir: todo va a la cuenta del miembro.
        cs = cuenta_resultado(s) if retira and not d.get("corriente") and not es_grupo(con) else _cuenta_de(s)
        cb = _cuenta_de(b)
        lineas = ([Linea(cs, debe_cent=importe), Linea(cb, haber_cent=importe)] if retira
                  else [Linea(cb, debe_cent=importe), Linea(cs, haber_cent=importe)])
        return Plan("socio_retira" if retira else "socio_aporta", fecha,
                    concepto or f"{'Retirada' if retira else 'Aportación'} de {s['nombre']}", importe, lineas)

    @staticmethod
    def socio_retira(con, fecha, concepto, d) -> Plan:
        return _PrepararSociosImpuestos._socio(con, fecha, concepto, d, True)

    @staticmethod
    def socio_aporta(con, fecha, concepto, d) -> Plan:
        return _PrepararSociosImpuestos._socio(con, fecha, concepto, d, False)

    @staticmethod
    def _impuesto(con, fecha, d, modelo: str) -> Plan:
        trimestre = (d.get("trimestre") or "").strip()
        desde, hasta = trimestre_fechas(trimestre)
        if d.get("rectificativa"):
            return _PrepararSociosImpuestos._impuesto_rectificativa(con, fecha, d, modelo, trimestre, desde, hasta)
        if con.execute("SELECT 1 FROM operaciones WHERE tipo = ? AND referencia = ? AND estado = 'activa'",
                       (f"impuesto_{modelo}", trimestre)).fetchone():
            raise DatoInvalido(f"El modelo {modelo} de {trimestre} ya está apuntado.")
        b = _banco(con, d.get("banco"), "De dónde sale", ("banco", "socio"))
        if modelo == "303":
            repercutido = -_movimiento(con, ["477"], desde, hasta, sin_liquidaciones=True)
            soportado = _movimiento(con, ["472"], desde, hasta, sin_liquidaciones=True)
            if not repercutido and not soportado:
                raise DatoInvalido(f"No hay IVA apuntado en {trimestre}.")
            resultado = repercutido - soportado
            # Casillas 110 y 78: lo que quedó a compensar de trimestres anteriores (4709) y lo que se aplica ahora
            pendiente = pendiente_compensar(con, trimestre)
            compensado = _importe(d.get("compensar"), "Lo que se compensa", opcional=True) or 0
            if compensado > pendiente:
                raise DatoInvalido(f"Solo quedan {_eur(pendiente)} € a compensar de trimestres anteriores.")
            if compensado > max(resultado, 0):
                raise DatoInvalido("No se puede compensar más de lo que sale a pagar este trimestre.")
            final = resultado - compensado
            devolver = d.get("negativo") == "devolver"
            if devolver and (final >= 0 or not trimestre.endswith("4T")):
                raise DatoInvalido("La devolución solo se pide en el 4T y cuando el resultado sale negativo.")
            lineas = []
            if repercutido:
                lineas.append(Linea("477", debe_cent=repercutido) if repercutido > 0 else Linea("477", haber_cent=-repercutido))
            if soportado:
                lineas.append(Linea("472", haber_cent=soportado) if soportado > 0 else Linea("472", debe_cent=-soportado))
            if compensado:
                lineas.append(Linea("4709", haber_cent=compensado))
            if final > 0:
                lineas.append(Linea(_cuenta_de(b), haber_cent=final))
            elif final < 0:
                lineas.append(Linea("4700" if devolver else "4709", debe_cent=-final))
            detalle = [("IVA cobrado a clientes", repercutido), ("IVA pagado a proveedores", -soportado)]
            if compensado:
                detalle.append(("Compensado de trimestres anteriores", -compensado))
            detalle.append(("A pagar" if final >= 0 else ("A devolver" if devolver else "A compensar"), final))
            return Plan("impuesto_303", fecha, f"IVA {trimestre} (modelo 303)", max(final, 0), lineas,
                        referencia=trimestre, detalle=detalle,
                        datos_extra={"compensado_cent": compensado, "pendiente_cent": pendiente})
        retenciones = -_movimiento(con, ["4751"], desde, hasta, sin_liquidaciones=True)
        if retenciones <= 0:
            raise DatoInvalido(f"No hay retenciones practicadas en {trimestre}.")
        return Plan("impuesto_111", fecha, f"Retenciones {trimestre} (modelo 111)", retenciones,
                    [Linea("4751", debe_cent=retenciones), Linea(_cuenta_de(b), haber_cent=retenciones)],
                    referencia=trimestre, detalle=[("Retenciones del trimestre", retenciones)])

    @staticmethod
    def _impuesto_rectificativa(con, fecha, d, modelo, trimestre, desde, hasta) -> Plan:
        """Pago de una rectificativa (303) o complementaria (111): lo que queda en las cuentas del trimestre
        después de lo ya liquidado en las declaraciones anteriores de ese trimestre."""
        cuentas = ("477", "472") if modelo == "303" else ("4751", None)
        tipo = f"impuesto_{modelo}"

        def liquidado(cuenta):
            return con.execute(
                """SELECT COALESCE(SUM(ap.debe_cent - ap.haber_cent), 0) FROM apuntes ap
                   JOIN operaciones o ON o.asiento_id = ap.asiento_id
                   WHERE o.tipo = ? AND o.estado = 'activa' AND ap.cuenta = ? AND (o.referencia = ? OR o.referencia LIKE ?)""",
                (tipo, cuenta, trimestre, f"{trimestre}-R%")).fetchone()[0]

        b = _banco(con, d.get("banco"), "De dónde sale", ("banco", "socio"))
        lineas, detalle = [], []
        if modelo == "303":
            rep = -_movimiento(con, ["477"], desde, hasta, sin_liquidaciones=True) - liquidado("477")
            sop = _movimiento(con, ["472"], desde, hasta, sin_liquidaciones=True) + liquidado("472")
            diferencia = rep - sop
            if rep:
                lineas.append(Linea("477", debe_cent=rep) if rep > 0 else Linea("477", haber_cent=-rep))
            if sop:
                lineas.append(Linea("472", haber_cent=sop) if sop > 0 else Linea("472", debe_cent=-sop))
            detalle = [("IVA cobrado que faltaba", rep), ("IVA deducible que faltaba", -sop)]
        else:
            diferencia = -_movimiento(con, ["4751"], desde, hasta, sin_liquidaciones=True) - liquidado("4751")
            if diferencia:
                lineas.append(Linea("4751", debe_cent=diferencia))
            detalle = [("Retenciones que faltaban", diferencia)]
        if diferencia <= 0:
            raise DatoInvalido("La rectificación no sale a ingresar: las que salen a devolver o a compensar aún no "
                               "están disponibles en CerenGEST (consúltalo con la asesoría).")
        lineas.append(Linea(_cuenta_de(b), haber_cent=diferencia))
        n = con.execute("SELECT count(*) FROM operaciones WHERE tipo = ? AND referencia LIKE ?",
                        (tipo, f"{trimestre}-R%")).fetchone()[0] + 1
        detalle.append(("A ingresar por la rectificación", diferencia))
        nombre = "IVA" if modelo == "303" else "Retenciones"
        return Plan(tipo, fecha, f"{nombre} {trimestre}: {'rectificativa' if modelo == '303' else 'complementaria'} "
                                 f"(modelo {modelo})", diferencia, lineas, referencia=f"{trimestre}-R{n}", detalle=detalle)

    @staticmethod
    def impuesto_303(con, fecha, concepto, d) -> Plan:
        return _PrepararSociosImpuestos._impuesto(con, fecha, d, "303")

    @staticmethod
    def impuesto_111(con, fecha, concepto, d) -> Plan:
        return _PrepararSociosImpuestos._impuesto(con, fecha, d, "111")

    @staticmethod
    def devolucion_hacienda(con, fecha, concepto, d) -> Plan:
        importe = _importe(d.get("importe"), "El importe")
        pendiente = _movimiento(con, ["4700"], "0000-01-01", fecha)
        if importe > pendiente:
            raise DatoInvalido(f"Solo hay {_eur(max(pendiente, 0))} € de IVA pedido a devolver.")
        b = _banco(con, d.get("banco"), "Dónde entra")
        return Plan("devolucion_hacienda", fecha, concepto or "Devolución de IVA de Hacienda", importe,
                    [Linea(_cuenta_de(b), debe_cent=importe), Linea("4700", haber_cent=importe)],
                    detalle=[("Pedido a devolver", pendiente), ("Devuelto", importe)])
