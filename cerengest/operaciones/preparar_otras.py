"""Preparar los tipos de operación que faltaban (P7, tarea 6): facturas rectificativas emitidas y recibidas,
préstamos y sus cuotas, intereses a favor, venta o baja de un equipo, fianzas y multas."""

from __future__ import annotations

import json
from decimal import Decimal

from ..contabilidad import Linea
from ..terceros import DatoInvalido
from .bienes import amortizado
from .bolsas import _cuenta_de
from .calculo import _eur, _importe, _linea_iva, _p, _pct, _r
from .comun import Plan, _banco
from .tipos import CLASES_BIEN

D = Decimal
PLAZOS = {"prestamo": {"largo": "170", "corto": "520"},
          "fianza_entregada": {"largo": "260", "corto": "565"},
          "fianza_recibida": {"largo": "180", "corto": "560"}}


def _original(con, id_op: str | None, tipo: str, campo: str, que: str):
    o = con.execute("SELECT * FROM operaciones WHERE id = ? AND tipo = ? AND estado = 'activa'",
                    (id_op or "", tipo)).fetchone()
    if o is None:
        raise DatoInvalido(f"Elige {que}.", campo=campo)
    return o


def _ya_rectificado(con, id_original: str, tipo: str, clave: str) -> int:
    """Lo ya abonado de una factura en rectificativas anteriores (base o total, según `clave`)."""
    return con.execute(f"SELECT COALESCE(SUM(json_extract(datos, '$.{clave}')), 0) FROM operaciones"
                       " WHERE tipo = ? AND estado = 'activa' AND json_extract(datos, '$.original') = ?",
                       (tipo, id_original)).fetchone()[0]


def _repartir(total: int, partes: list[int]) -> list[int]:
    """Reparte `total` en proporción a `partes`; la última se lleva el redondeo."""
    suma = sum(partes)
    if not suma:
        return [0] * len(partes)
    salida = [_r(D(total) * p / suma) for p in partes[:-1]]
    return salida + [total - sum(salida)]


def _devolucion(con, d: dict, etiqueta: str):
    """«pendiente» (se descuenta de lo pendiente o queda a deber) o el banco en que se devuelve ya."""
    valor = d.get("banco") or "pendiente"
    return None if valor == "pendiente" else _banco(con, valor, etiqueta)


def prestamos_vivos(con) -> list[dict]:
    """Préstamos recibidos con lo que queda por devolver de capital."""
    lista = []
    for p in con.execute("SELECT * FROM prestamos WHERE estado = 'vivo' ORDER BY fecha"):
        devuelto = con.execute(
            "SELECT COALESCE(SUM(json_extract(datos, '$.capital_cent')), 0) FROM operaciones"
            " WHERE tipo = 'prestamo_cuota' AND estado = 'activa' AND json_extract(datos, '$.prestamo') = ?",
            (p["id"],)).fetchone()[0]
        lista.append({**dict(p), "pendiente_cent": p["capital_cent"] - devuelto})
    return lista


def facturas_a_favor(con) -> list[dict]:
    """Facturas emitidas con saldo a favor del cliente (pendiente negativo)."""
    from .comun import pendiente_de

    filas = con.execute("""SELECT o.*, t.nombre AS tercero FROM operaciones o LEFT JOIN terceros t ON t.id = o.tercero_id
                           WHERE o.tipo = 'factura_emitida' AND o.estado = 'activa' ORDER BY o.fecha""").fetchall()
    return [{**dict(f), "a_favor": -p} for f in filas if (p := pendiente_de(con, f)) < 0]


class _PrepararOtras:
    # --- Saldo a favor del cliente (P10) ----------------------------------------------------------------------------

    @staticmethod
    def _origen_a_favor(con, d):
        o = next((f for f in facturas_a_favor(con) if f["id"] == d.get("origen")), None)
        if o is None:
            raise DatoInvalido("Elige la factura con saldo a favor del cliente.", campo="origen")
        return o

    @staticmethod
    def aplicar_saldo_favor(con, fecha, concepto, d) -> Plan:
        from .comun import pendiente_de

        o = _PrepararOtras._origen_a_favor(con, d)
        f = con.execute("SELECT * FROM operaciones WHERE id = ? AND tipo = 'factura_emitida' AND estado = 'activa'",
                        (d.get("factura") or "",)).fetchone()
        if f is None or f["id"] == o["id"]:
            raise DatoInvalido("Elige la factura que se paga con el saldo.", campo="factura")
        if f["tercero_id"] != o["tercero_id"]:
            raise DatoInvalido("Las dos facturas tienen que ser del mismo cliente.", campo="factura")
        pendiente = pendiente_de(con, f)
        maximo = min(o["a_favor"], pendiente)
        if maximo <= 0:
            raise DatoInvalido("Esa factura no tiene nada pendiente.", campo="factura")
        importe = _importe(d.get("importe"), "El importe", opcional=True) or maximo
        if importe > maximo:
            raise DatoInvalido(f"Se pueden aplicar como mucho {_eur(maximo)} €.", campo="importe")
        t = o["tercero_id"]
        return Plan("aplicar_saldo_favor", fecha, concepto or f"Saldo de la {o['referencia']} aplicado a la {f['referencia']}",
                    importe, [Linea("430", debe_cent=importe, tercero_id=t, expediente_id=o["expediente_id"]),
                              Linea("430", haber_cent=importe, tercero_id=t, expediente_id=f["expediente_id"])],
                    f["expediente_id"], t, f["referencia"], vinculo_id=f["id"],
                    detalle=[(f"A favor del cliente en la {o['referencia']}", o["a_favor"]),
                             (f"Pendiente de la {f['referencia']}", pendiente), ("Se aplica", importe)],
                    datos_extra={"origen": o["id"]})

    @staticmethod
    def devolver_saldo_favor(con, fecha, concepto, d) -> Plan:
        o = _PrepararOtras._origen_a_favor(con, d)
        importe = _importe(d.get("importe"), "El importe", opcional=True) or o["a_favor"]
        if importe > o["a_favor"]:
            raise DatoInvalido(f"El cliente tiene a su favor {_eur(o['a_favor'])} €.", campo="importe")
        b = _banco(con, d.get("banco"), "De dónde sale")
        return Plan("devolver_saldo_favor", fecha, concepto or f"Devolución al cliente (factura {o['referencia']})",
                    importe, [Linea("430", debe_cent=importe, tercero_id=o["tercero_id"], expediente_id=o["expediente_id"]),
                              Linea(_cuenta_de(b), haber_cent=importe)],
                    o["expediente_id"], o["tercero_id"], o["referencia"],
                    detalle=[("A favor del cliente", o["a_favor"]), ("Se devuelve", importe),
                             ("Queda a su favor", o["a_favor"] - importe)],
                    datos_extra={"origen": o["id"]})

    # --- Facturas rectificativas ------------------------------------------------------------------------------------

    @staticmethod
    def rectificativa_emitida(con, fecha, concepto, d) -> Plan:
        f = _original(con, d.get("factura"), "factura_emitida", "factura", "la factura que se rectifica")
        numero = (d.get("numero") or "").strip()
        if not numero:
            raise DatoInvalido("Falta el número de la rectificativa.", campo="numero")
        from .comun import numero_a_mano

        numero_a_mano(con, numero, "la rectificativa")
        if con.execute("SELECT 1 FROM operaciones WHERE tipo IN ('factura_emitida', 'rectificativa_emitida')"
                       " AND referencia = ? AND estado = 'activa'", (numero,)).fetchone():
            raise DatoInvalido(f"La {numero} ya está apuntada.", campo="numero")
        if fecha < f["fecha"]:
            raise DatoInvalido("La rectificativa no puede ser anterior a la factura.", campo="fecha")
        lineas_iva = con.execute("SELECT * FROM iva_lineas WHERE operacion_id = ? AND lado = 'repercutido'"
                                 " ORDER BY base_cent DESC", (f["id"],)).fetchall()
        apuntes = con.execute("SELECT * FROM apuntes WHERE asiento_id = ?", (f["asiento_id"],)).fetchall()
        base_original = sum(x["base_cent"] for x in lineas_iva) or sum(
            a["haber_cent"] for a in apuntes if a["cuenta"].startswith("7"))
        queda = base_original - _ya_rectificado(con, f["id"], "rectificativa_emitida", "base_cent")
        base = _importe(d.get("base"), "La base", opcional=True) or queda
        if base <= 0 or base > queda:
            raise DatoInvalido(f"Se pueden abonar como mucho {_eur(queda)} € de base.", campo="base")
        bases = _repartir(base, [x["base_cent"] for x in lineas_iva]) if lineas_iva else []
        cuotas = [_r(D(x["cuota_cent"]) * b / x["base_cent"]) if x["base_cent"] else 0 for x, b in zip(lineas_iva, bases)]
        iva = sum(cuotas)
        ret_original = sum(a["debe_cent"] - a["haber_cent"] for a in apuntes if a["cuenta"].startswith("473"))
        ret = _r(D(ret_original) * base / base_original) if base_original else 0
        total = base + iva - ret
        ingreso = next((a["cuenta"] for a in apuntes if a["cuenta"].startswith("7") and a["haber_cent"]), "705")
        b = _devolucion(con, d, "Dónde se devuelve")
        e, t = f["expediente_id"], f["tercero_id"]
        lineas = [Linea(ingreso, debe_cent=base, expediente_id=e)]
        if iva:
            lineas.append(Linea("477", debe_cent=iva, tercero_id=t))
        lineas.append(Linea(_cuenta_de(b), haber_cent=total, expediente_id=e) if b else
                      Linea("430", haber_cent=total, tercero_id=t, expediente_id=e))
        if ret:
            lineas.append(Linea("473", haber_cent=ret, tercero_id=t))
        detalle = [("Base abonada", -base)] + [(f"IVA {x['pct']} % abonado", -c) for x, c in zip(lineas_iva, cuotas)]
        if ret:
            detalle.append(("Retención que ya no nos hacen", ret))
        detalle.append(("Total a favor del cliente", -total))
        detalle.append(("Devuelto ahora por el banco" if b else
                        "Se descuenta de lo que nos debe (si ya pagó, queda a su favor)", total))
        return Plan("rectificativa_emitida", fecha, concepto or f"Abono de la factura {f['referencia']}", total, lineas,
                    e, t, numero, vinculo_id=None if b else f["id"], detalle=detalle,
                    iva=[{**_linea_iva("repercutido", -bb, D(x["pct"]) / 100, -c), "rectificacion": 1}
                         for x, bb, c in zip(lineas_iva, bases, cuotas)],
                    datos_extra={"original": f["id"], "factura_original": f["referencia"], "base_cent": base,
                                 "ret_pct": json.loads(f["datos"]).get("ret_pct") or "0"})

    @staticmethod
    def rectificativa_recibida(con, fecha, concepto, d) -> Plan:
        g = _original(con, d.get("gasto"), "gasto_factura", "gasto", "la factura del proveedor que se rectifica")
        if fecha < g["fecha"]:
            raise DatoInvalido("La rectificativa no puede ser anterior a la factura.", campo="fecha")
        if con.execute("SELECT 1 FROM bienes WHERE operacion_id = ? AND estado <> 'anulado'", (g["id"],)).fetchone():
            raise DatoInvalido("Esa factura dio de alta un bien de inversión: deshazla y apúntala bien, o usa "
                               "«Venta o baja de un equipo».", campo="gasto")
        datos_g = json.loads(g["datos"])
        queda = g["importe_cent"] - _ya_rectificado(con, g["id"], "rectificativa_recibida", "total_cent")
        total = _importe(d.get("total"), "El total", opcional=True) or queda
        if total <= 0 or total > queda:
            raise DatoInvalido(f"Se pueden abonar como mucho {_eur(queda)} €.", campo="total")
        parte = D(total) / g["importe_cent"]
        apuntes = con.execute("SELECT * FROM apuntes WHERE asiento_id = ? ORDER BY linea", (g["asiento_id"],)).fetchall()
        b = _devolucion(con, d, "Dónde nos lo devuelven")
        t, e = g["tercero_id"], g["expediente_id"]
        lineas, haber = [], 0
        for a in apuntes:
            if a["debe_cent"]:                    # gasto e IVA deducible: salen
                v = _r(a["debe_cent"] * parte)
                if v:
                    lineas.append(Linea(a["cuenta"], haber_cent=v, tercero_id=a["tercero_id"],
                                        expediente_id=a["expediente_id"]))
                    haber += v
            elif a["cuenta"].startswith("4751"):  # la retención practicada: se devuelve
                v = _r(a["haber_cent"] * parte)
                if v:
                    lineas.append(Linea(a["cuenta"], debe_cent=v, tercero_id=t))
                    haber -= v
        lineas.append(Linea(_cuenta_de(b), debe_cent=haber) if b else
                      Linea("410", debe_cent=haber, tercero_id=t, expediente_id=e))
        iva = []
        for x in con.execute("SELECT * FROM iva_lineas WHERE operacion_id = ? AND lado = 'soportado'", (g["id"],)):
            iva.append({**_linea_iva("soportado", -_r(x["base_cent"] * parte), D(x["pct"]) / 100, -_r(x["cuota_cent"] * parte),
                                     bool(x["deducible"]), bool(x["inversion"])), "rectificacion": 1})
        no_deducible = -_r(int(datos_g.get("importe_no_deducible") or 0) * parte)
        detalle = [(f"Abono de la factura {g['referencia'] or g['concepto']} ({_p(parte.quantize(D("0.0001")))} %)", -haber)]
        detalle += [(f"IVA {x['pct']} % que deja de deducirse" if x["deducible"] else f"IVA {x['pct']} % (no deducible)",
                     x["cuota_cent"]) for x in iva]
        detalle.append(("Devuelto ahora al banco" if b else
                        "Se descuenta de lo que les debemos (si ya está pagada, nos lo deben)", haber))
        numero = (d.get("numero") or "").strip() or None
        return Plan("rectificativa_recibida", fecha, concepto or f"Abono de {g['concepto']}", haber, lineas, e, t,
                    numero, vinculo_id=None if b else g["id"], grupo=g["grupo"], detalle=detalle, iva=iva,
                    datos_extra={"original": g["id"], "total_cent": total, "tipo_gasto": datos_g.get("tipo_gasto"),
                                 "importe_no_deducible": no_deducible, "ret_pct": datos_g.get("ret_pct") or "0",
                                 "justificante": datos_g.get("justificante") or "factura"})

    # --- Bancos: préstamos e intereses ------------------------------------------------------------------------------

    @staticmethod
    def prestamo(con, fecha, concepto, d) -> Plan:
        nombre = (d.get("nombre") or "").strip()
        if not nombre:
            raise DatoInvalido("Ponle un nombre al préstamo.", campo="nombre")
        importe = _importe(d.get("importe"), "El capital")
        b = _banco(con, d.get("banco"), "Dónde entra")
        cuenta = PLAZOS["prestamo"].get(d.get("plazo") or "largo")
        if cuenta is None:
            raise DatoInvalido("Elige el plazo.", campo="plazo")
        return Plan("prestamo", fecha, concepto or f"Préstamo: {nombre}", importe,
                    [Linea(_cuenta_de(b), debe_cent=importe), Linea(cuenta, haber_cent=importe)],
                    detalle=[("Entra en " + b["nombre"], importe), ("Queda por devolver", importe)],
                    prestamo={"nombre": nombre, "banco": b["codigo"], "capital_cent": importe, "cuenta": cuenta})

    @staticmethod
    def prestamo_cuota(con, fecha, concepto, d) -> Plan:
        p = next((x for x in prestamos_vivos(con) if x["id"] == d.get("prestamo")), None)
        if p is None:
            raise DatoInvalido("Elige el préstamo.", campo="prestamo")
        capital = _importe(d.get("capital"), "El capital", opcional=True)
        intereses = _importe(d.get("intereses"), "Los intereses", opcional=True)
        if capital + intereses <= 0:
            raise DatoInvalido("Escribe el capital y los intereses de la cuota.", campo="capital")
        if capital > p["pendiente_cent"]:
            raise DatoInvalido(f"Solo quedan {_eur(p['pendiente_cent'])} € de capital por devolver.", campo="capital")
        b = _banco(con, d.get("banco"), "De dónde sale")
        lineas = []
        if capital:
            lineas.append(Linea(p["cuenta"], debe_cent=capital))
        if intereses:
            lineas.append(Linea("662", debe_cent=intereses))
        lineas.append(Linea(_cuenta_de(b), haber_cent=capital + intereses))
        return Plan("prestamo_cuota", fecha, concepto or f"Cuota del préstamo {p['nombre']}", capital + intereses,
                    lineas, detalle=[("Capital devuelto", capital), ("Intereses (gasto)", intereses),
                                     ("Queda por devolver", p["pendiente_cent"] - capital)],
                    datos_extra={"prestamo": p["id"], "capital_cent": capital, "intereses_cent": intereses})

    @staticmethod
    def intereses_a_favor(con, fecha, concepto, d) -> Plan:
        bruto = _importe(d.get("importe"), "El importe")
        ret = _r(D(bruto) * _pct(d.get("ret_pct") or "0", "La retención"))
        b = _banco(con, d.get("banco"), "Dónde entra")
        lineas = [Linea(_cuenta_de(b), debe_cent=bruto - ret)]
        if ret:
            lineas.append(Linea("473", debe_cent=ret))
        lineas.append(Linea("769", haber_cent=bruto))
        return Plan("intereses_a_favor", fecha, concepto or f"Intereses de {b['nombre']}", bruto, lineas,
                    detalle=[("Intereses brutos (no son de la actividad)", bruto), ("Retención", -ret),
                             ("Entra en el banco", bruto - ret)])

    @staticmethod
    def multa(con, fecha, concepto, d) -> Plan:
        if not concepto:
            raise DatoInvalido("Escribe el concepto.", campo="concepto")
        importe = _importe(d.get("importe"), "El importe")
        b = _banco(con, d.get("banco"), "Pagado desde", ("banco", "socio"))
        return Plan("multa", fecha, concepto, importe, [Linea("678", debe_cent=importe),
                                                         Linea(_cuenta_de(b), haber_cent=importe)],
                    detalle=[("Gasto que nunca se deduce (ni IVA ni IRPF)", importe)],
                    datos_extra={"tipo_gasto": "678", "importe_no_deducible": importe})

    # --- Fianzas ----------------------------------------------------------------------------------------------------

    @staticmethod
    def _fianza(con, tipo, fecha, concepto, d, damos: bool) -> Plan:
        importe = _importe(d.get("importe"), "El importe")
        cuenta = PLAZOS[tipo].get(d.get("plazo") or "largo")
        movimiento = d.get("movimiento") or "alta"
        if cuenta is None or movimiento not in ("alta", "devolucion"):
            raise DatoInvalido("Elige qué pasa y el plazo.")
        b = _banco(con, d.get("banco"), "Banco")
        sale_dinero = (movimiento == "alta") == damos
        lineas = ([Linea(cuenta, debe_cent=importe), Linea(_cuenta_de(b), haber_cent=importe)] if sale_dinero else
                  [Linea(_cuenta_de(b), debe_cent=importe), Linea(cuenta, haber_cent=importe)])
        texto = {(True, "alta"): "Fianza entregada", (True, "devolucion"): "Nos devuelven la fianza",
                 (False, "alta"): "Fianza recibida", (False, "devolucion"): "Devolvemos la fianza"}[(damos, movimiento)]
        return Plan(tipo, fecha, concepto or texto, importe, lineas,
                    detalle=[(texto + " (no es gasto ni ingreso)", importe)])

    @staticmethod
    def fianza_entregada(con, fecha, concepto, d) -> Plan:
        return _PrepararOtras._fianza(con, "fianza_entregada", fecha, concepto, d, True)

    @staticmethod
    def fianza_recibida(con, fecha, concepto, d) -> Plan:
        return _PrepararOtras._fianza(con, "fianza_recibida", fecha, concepto, d, False)

    # --- Venta o baja de un equipo ----------------------------------------------------------------------------------

    @staticmethod
    def venta_bien(con, fecha, concepto, d) -> Plan:
        bien = con.execute("SELECT * FROM bienes WHERE id = ? AND estado = 'activo'", (d.get("bien") or "",)).fetchone()
        if bien is None:
            raise DatoInvalido("Elige el bien que se vende o se da de baja.", campo="bien")
        if fecha < bien["fecha_alta"]:
            raise DatoInvalido("La baja no puede ser anterior al alta del bien.", campo="fecha")
        valor, acumulada = bien["valor_cent"], amortizado(con, bien["id"])
        cuenta_amort = CLASES_BIEN.get(bien["cuenta"], ("", "281"))[1]
        precio = _importe(d.get("precio"), "El precio", opcional=True)
        iva = _r(D(precio) * _pct(d.get("iva_pct") or "0", "El IVA")) if precio else 0
        neto = valor - acumulada
        diferencia = precio - neto
        lineas = []
        if acumulada:
            lineas.append(Linea(cuenta_amort, debe_cent=acumulada))
        if precio:
            b = _banco(con, d.get("banco"), "Dónde se cobra")
            lineas.append(Linea(_cuenta_de(b), debe_cent=precio + iva))
        if diferencia < 0:
            lineas.append(Linea("671", debe_cent=-diferencia))
        lineas.append(Linea(bien["cuenta"], haber_cent=valor))
        if iva:
            lineas.append(Linea("477", haber_cent=iva))
        if diferencia > 0:
            lineas.append(Linea("771", haber_cent=diferencia))
        detalle = [("Valor de compra", valor), ("Ya amortizado", -acumulada), ("Valor que queda", neto),
                   ("Precio de venta", precio)]
        if iva:
            detalle.append((f"IVA {_p(_pct(d.get('iva_pct'), 'El IVA'))} % (a pagar)", iva))
        detalle.append(("Beneficio" if diferencia > 0 else "Pérdida" if diferencia < 0 else "Ni gana ni pierde",
                        abs(diferencia)))
        anio = int(fecha[:4])
        avisos = []
        if int(bien["fecha_alta"][:4]) < anio and neto > 0 and not bien["escaso_valor"] and \
                amortizado(con, bien["id"], anio) == amortizado(con, bien["id"], anio - 1):
            avisos.append(f"No están apuntadas las amortizaciones de {anio}: apúntalas antes (Bienes y amortizaciones) "
                          "para que el resultado de la venta sea el bueno.")
        return Plan("venta_bien", fecha, concepto or (f"Venta de {bien['nombre']}" if precio else
                                                     f"Baja de {bien['nombre']}"),
                    precio + iva, lineas, detalle=detalle,
                    iva=[_linea_iva("repercutido", precio, _pct(d.get("iva_pct") or "0", "El IVA"), iva)]
                    if precio else [],
                    avisos=avisos, baja_bien=bien["id"], datos_extra={"bien": bien["id"]})
