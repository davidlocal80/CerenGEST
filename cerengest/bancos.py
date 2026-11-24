"""Fase 7, bancos: importar extractos, proponer cómo apuntar cada movimiento y conciliar.

1. Importar: el extracto (Norma 43 o Excel del banco) se asocia a su banco por el IBAN (o, en
   Norma 43, por entidad, oficina y cuenta). Cada movimiento se guarda con una clave estable
   (fecha | importe | orden entre los del mismo día e importe): los extractos que se solapan, o el
   mismo periodo en Norma 43 y en Excel, no duplican nada; si el nuevo trae más datos (ordenante,
   observaciones), se completan.
2. Proponer: para cada movimiento pendiente, de lo más seguro a lo menos:
   ya apuntado (una operación de ese banco con ese importe y fecha cercana) · cobro de una factura o
   proforma · pago de un gasto pendiente · factura en la bandeja de recibidos · regla aprendida ·
   socio que aporta o retira (las nóminas de los socios, repartidas) · impuesto del trimestre ·
   traspaso entre bancos · comisiones y Seguridad Social.
3. Aplicar: con un clic (se apunta la operación y se enlaza) o abriendo el formulario relleno.
   Lo apuntado desde el formulario enseña una regla para la próxima vez.
4. Conciliar: saldo del banco frente al de la contabilidad en la fecha del último movimiento.
"""

from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

from . import extractos
from . import formato
from . import operaciones as op
from .bd import ahora, nuevo_id, transaccion
from .contabilidad import saldo as saldo_cuenta
from .terceros import DatoInvalido

D = Decimal

# Conceptos del banco que no dicen nada: el patrón de la regla sale de las observaciones.
GENERICOS = {"transferencias", "transferencia", "transferencia recibida", "transferencia emitida",
             "transferencia realizada", "adeudo a su cargo", "pago de nominas por su cuenta", "recibo",
             "abono", "cargo", "ingreso"}
# Operaciones que se aprenden como regla y lo que se guarda de ellas
DATOS_REGLA = ("tercero", "tipo_gasto", "grupo", "socio", "concepto", "iva_pct", "ret_pct", "justificante",
               "no_deducible", "socio_imputado", "expediente", "corriente", "clase", "moneda")
TIPOS_REGLA = ("gasto_factura", "gasto_sin_factura", "socio_retira", "socio_aporta", "pago_tasa_cliente",
               "provision_tasas", "compra_ue", "servicio_extranjero")
# Las que se pueden apuntar con un clic desde una regla (las demás abren el formulario relleno)
TIPOS_UN_CLIC = ("gasto_sin_factura", "socio_retira", "socio_aporta")
# Campo del importe y del banco en el formulario de cada tipo
CAMPO_IMPORTE = {"gasto_factura": "total", "gasto_sin_factura": "total", "cobro": "importe",
                 "cobro_proforma": "importe", "pago_proveedor": "importe", "traspaso": "importe",
                 "socio_retira": "importe", "socio_aporta": "importe", "provision_tasas": "importe",
                 "pago_tasa_cliente": "importe", "compra_ue": "base", "servicio_extranjero": "base",
                 "importacion": "base"}


def _eur(cent: int) -> str:
    """Para dejarlo escrito en un formulario: «1234,56», sin signo."""
    return formato.casilla(abs(cent))


def _plano(texto) -> str:
    t = unicodedata.normalize("NFKD", str(texto or "")).encode("ascii", "ignore").decode().lower()
    return re.sub(r"\s+", " ", re.sub(r"[^a-z ]+", " ", t)).strip()


def patron(mov) -> str:
    """Texto estable del movimiento para reconocerlo la próxima vez (sin números ni referencias)."""
    contraparte = _plano(mov["contraparte"])
    if contraparte:
        base = contraparte
    else:
        concepto = _plano(mov["concepto"])
        base = concepto if concepto and concepto not in GENERICOS else f"{concepto} {_plano(mov['observaciones'])}"
    base = re.sub(r"^(rcbo|recibo|trf|transf|transferencia|n)\b ", "", base.strip())
    palabras = [p for p in base.split() if len(p) > 1]
    return " ".join(palabras)[:48]


def _id_movimiento(banco: str, clave: str) -> str:
    return "mb_" + hashlib.sha1(f"{banco}|{clave}".encode()).hexdigest()[:24]


# --- Bancos e importación ------------------------------------------------------------------------

def _cuenta_ccc(iban: str | None) -> str | None:
    """Entidad + oficina + cuenta de un IBAN español (lo que trae Norma 43, sin dígitos de control)."""
    iban = (iban or "").replace(" ", "").upper()
    return iban[4:12] + iban[14:] if len(iban) == 24 and iban.startswith("ES") else None


def _banco_del_extracto(con, ex: extractos.Extracto) -> str | None:
    cuenta = ex.cuenta_n43 or _cuenta_ccc(ex.iban)
    for b in op.bolsas(con, "banco", todas=True):
        iban = (b["iban"] or "").replace(" ", "").upper()
        if not iban:
            continue
        if (ex.iban and iban == ex.iban) or (cuenta and _cuenta_ccc(iban) == cuenta):
            return b["codigo"]
    return None


def fijar_iban(con, banco: str, iban: str | None) -> None:
    b = op._bolsa(con, banco)
    if b["clase"] != "banco":
        raise DatoInvalido("Elige un banco.")
    iban = re.sub(r"\s", "", iban or "").upper() or None
    with transaccion(con):
        con.execute("UPDATE bolsas SET iban = ? WHERE codigo = ?", (iban, banco))


def importar(con, nombre: str, contenido: bytes, banco: str | None = None, raiz: Path | str | None = None) -> dict:
    """Importa un extracto. Sin banco, lo reconoce por el IBAN; con banco, le guarda el IBAN si no lo tenía."""
    ex = extractos.leer(nombre, contenido)
    detectado = _banco_del_extracto(con, ex)
    if banco:
        b = op._bolsa(con, banco)
        if b["clase"] != "banco":
            raise DatoInvalido("Elige un banco.")
        if detectado and detectado != banco:
            raise DatoInvalido(f"Ese extracto es de la cuenta de «{op._bolsa(con, detectado)['nombre']}», "
                               f"no de «{b['nombre']}».")
    else:
        banco = detectado
        if not banco:
            cuenta = ex.iban or (f"{ex.cuenta_n43[:4]} {ex.cuenta_n43[4:8]} ** {ex.cuenta_n43[8:]}" if ex.cuenta_n43 else "")
            raise DatoInvalido("No sé de qué banco es este extracto" + (f" (cuenta {cuenta})" if cuenta else "")
                               + ": elige el banco en la lista y se recordará.")
    nuevos = repetidos = 0
    with transaccion(con):
        b = op._bolsa(con, banco)
        if ex.iban and (not b["iban"] or b["iban"].startswith("ES00")):
            # IBAN completo (o el que se dedujo de un Norma 43, que no trae los dígitos de control)
            con.execute("UPDATE bolsas SET iban = ? WHERE codigo = ?", (ex.iban, banco))
        elif ex.cuenta_n43 and not b["iban"]:
            # Norma 43 no trae el IBAN completo: se guarda la cuenta para reconocer los siguientes
            con.execute("UPDATE bolsas SET iban = ? WHERE codigo = ?",
                        ("ES00" + ex.cuenta_n43[:8] + "00" + ex.cuenta_n43[8:], banco))
        id_ex = nuevo_id()
        ruta = _archivar(raiz, banco, nombre, contenido)
        con.execute("INSERT INTO extractos (id, banco, nombre, ruta, formato, desde, hasta, importado)"
                    " VALUES (?,?,?,?,?,?,?,?)", (id_ex, banco, nombre, ruta, ex.formato, ex.desde, ex.hasta, ahora()))
        vistos: dict[tuple, int] = {}
        orden_dia: dict[str, int] = {}
        for m in ex.movimientos:
            k = vistos[(m.fecha, m.importe_cent)] = vistos.get((m.fecha, m.importe_cent), 0) + 1
            orden_dia[m.fecha] = orden_dia.get(m.fecha, 0) + 1
            clave = f"{m.fecha}|{m.importe_cent}|{k}"
            id_m = _id_movimiento(banco, clave)
            previo = con.execute("SELECT * FROM movimientos_banco WHERE id = ?", (id_m,)).fetchone()
            if previo:
                repetidos += 1
                # El extracto nuevo puede traer más datos (Excel frente a Norma 43): se completan.
                cambios = {c: v for c, v in (("contraparte", m.contraparte), ("observaciones", m.observaciones),
                                             ("referencia", m.referencia), ("saldo_cent", m.saldo_cent))
                           if v not in (None, "") and not previo[c]}
                if cambios:
                    sets = ", ".join(f"{c} = ?" for c in cambios)
                    con.execute(f"UPDATE movimientos_banco SET {sets}, modificado = ? WHERE id = ?",
                                (*cambios.values(), ahora(), id_m))
                continue
            nuevos += 1
            con.execute(
                "INSERT INTO movimientos_banco (id, banco, clave, fecha, fecha_valor, orden, importe_cent, saldo_cent,"
                " concepto, contraparte, observaciones, codigo, referencia, extracto_id, creado, modificado)"
                " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (id_m, banco, clave, m.fecha, m.fecha_valor, orden_dia[m.fecha], m.importe_cent, m.saldo_cent,
                 m.concepto or None, m.contraparte or None, m.observaciones or None, m.codigo or None,
                 m.referencia or None, id_ex, ahora(), ahora()))
        con.execute("UPDATE extractos SET nuevos = ?, repetidos = ? WHERE id = ?", (nuevos, repetidos, id_ex))
    return {"banco": banco, "nombre_banco": op._bolsa(con, banco)["nombre"], "formato": ex.formato,
            "nuevos": nuevos, "repetidos": repetidos, "desde": ex.desde, "hasta": ex.hasta,
            "saldo_final": ex.saldo_final_cent, "avisos": ex.avisos}


def _archivar(raiz, banco: str, nombre: str, contenido: bytes) -> str | None:
    """Copia del extracto en <recibidos>/Extractos/<banco>/ (en Dropbox, para los demás equipos)."""
    if raiz is None:
        return None
    from .recibidos import _seguro

    h = hashlib.sha256(contenido).hexdigest()[:8]
    from .rutas import dentro_de

    relativa = Path("Extractos") / banco / f"{date.today():%Y-%m-%d}_{h}_{_seguro(nombre)}"
    destino = dentro_de(raiz, relativa)     # el código del banco no puede sacar el archivo de su carpeta
    destino.parent.mkdir(parents=True, exist_ok=True)
    if not destino.exists():
        destino.write_bytes(contenido)
    return relativa.as_posix()


# --- Consultas ----------------------------------------------------------------------------------

def obtener(con, id_m: str):
    m = con.execute("SELECT * FROM movimientos_banco WHERE id = ?", (id_m,)).fetchone()
    if m is None:
        raise DatoInvalido("No existe ese movimiento del banco.")
    return m


def lista(con, estado: str | None = "pendiente", banco: str | None = None, limite: int = 500) -> list[dict]:
    cond, params = ["1 = 1"], []
    if estado:
        cond.append("m.estado = ?")
        params.append(estado)
    if banco:
        cond.append("m.banco = ?")
        params.append(banco)
    filas = con.execute(
        f"""SELECT m.*, b.nombre AS nombre_banco FROM movimientos_banco m JOIN bolsas b ON b.codigo = m.banco
            WHERE {' AND '.join(cond)} ORDER BY m.fecha DESC, m.orden DESC LIMIT ?""", (*params, limite)).fetchall()
    resultado = []
    for f in filas:
        ops = con.execute("""SELECT o.id, o.tipo, o.concepto, o.estado FROM movimiento_operaciones mo
                             JOIN operaciones o ON o.id = mo.operacion_id WHERE mo.movimiento_id = ?""",
                          (f["id"],)).fetchall()
        resultado.append({**dict(f), "operaciones": [dict(o) for o in ops]})
    return resultado


def texto(mov) -> str:
    return " · ".join(x for x in (mov["contraparte"], mov["concepto"], mov["observaciones"]) if x)


# --- Propuestas ---------------------------------------------------------------------------------

def _p(texto_: str, accion: str, tipo: str | None = None, datos: dict | None = None, **extra) -> dict:
    return {"texto": texto_, "accion": accion, "tipo": tipo, "datos": datos or {}, **extra}


_FACTURA = re.compile(r"\bF\s?(\d{2})\s?[-_ ]?\s?(\d{3})\b")


def _facturas_mencionadas(mov) -> set[str]:
    return {f"F{a}_{b}" for a, b in _FACTURA.findall(" ".join(str(mov[c] or "") for c in
                                                              ("concepto", "observaciones", "contraparte")).upper())}


def _palabras(texto_) -> set[str]:
    return {p for p in _plano(texto_).split() if len(p) > 3 and p not in {"sociedad", "limitada", "arquitectura"}}


def propuestas(con, mov) -> list[dict]:
    """Lo que puede ser el movimiento, de lo más seguro a lo menos."""
    if isinstance(mov, str):
        mov = obtener(con, mov)
    b = op._bolsa(con, mov["banco"])
    cuenta = op._cuenta_de(b)
    importe, fecha, banco = mov["importe_cent"], mov["fecha"], mov["banco"]
    entra = importe > 0
    plano = _plano(texto(mov))
    props: list[dict] = []

    # 1. Ya apuntado en la contabilidad (migración, o apuntado a mano con ese banco)
    desde = (date.fromisoformat(fecha) - timedelta(days=6)).isoformat()
    hasta = (date.fromisoformat(fecha) + timedelta(days=6)).isoformat()
    for o in con.execute(
            """SELECT DISTINCT o.id, o.tipo, o.fecha, o.concepto FROM operaciones o
               JOIN apuntes ap ON ap.asiento_id = o.asiento_id
               WHERE o.estado = 'activa' AND ap.cuenta = ? AND ap.debe_cent - ap.haber_cent = ?
                 AND o.fecha BETWEEN ? AND ?
                 AND o.id NOT IN (SELECT operacion_id FROM movimiento_operaciones)
               ORDER BY abs(julianday(o.fecha) - julianday(?)) LIMIT 2""",
            (cuenta, importe, desde, hasta, fecha)).fetchall():
        props.append(_p(f"Ya está apuntado: {o['concepto']} ({o['fecha']})", "enlazar", operacion_id=o["id"]))

    # 1 bis. Una remesa preparada (cobros por domiciliación o transferencias, P7 y P11) por su total
    from . import remesas

    for r in remesas.remesas_por_importe(con, importe, fecha):
        que = "Cobro de la remesa de recibos" if entra else "Pago de la remesa de transferencias"
        props.append(_p(f"{que} del {r['fecha_cargo']} ({r['n']} {'recibos' if entra else 'pagos'}): se apuntan uno a uno",
                        "remesa", remesa_id=r["id"], fuerte=True))

    mencionadas = _facturas_mencionadas(mov)
    if entra:
        # 2. Cobro de una factura emitida pendiente (por su número o por el importe)
        for f, pend in op.pendientes(con, "factura_emitida"):
            por_numero = f["referencia"] in mencionadas
            if por_numero or pend == importe:
                if importe > pend:
                    continue
                props.append(_p(f"Cobro de la factura {f['referencia']} ({f['tercero'] or ''})"
                                + ("" if pend == importe else f": quedan {_eur(pend)} €"), "apuntar", "cobro",
                                {"fecha": fecha, "factura": f["id"], "importe": _eur(importe), "banco": banco},
                                fuerte=por_numero))
        from . import proformas

        for p in proformas.pendientes(con):
            if p["total_cent"] - p["cobrado"] == importe:
                props.append(_p(f"Cobro de la proforma {p['numero']} ({p['cliente'] or ''})", "apuntar",
                                "cobro_proforma", {"fecha": fecha, "proforma": p["id"], "importe": _eur(importe),
                                                   "banco": banco}))
    else:
        # 3. Pago de un gasto pendiente (también los internacionales; en otra moneda, con diferencia de cambio)
        for g, pend in op.pendientes(con, "gasto_factura"):
            datos_g = json.loads(g["datos"])
            nombre_coincide = bool(_palabras(g["tercero"]) & set(plano.split()))
            divisa = (datos_g.get("moneda") or "EUR") != "EUR"
            if pend == -importe:
                props.append(_p(f"Pago de {g['concepto']} ({g['tercero'] or ''})", "apuntar", "pago_proveedor",
                                {"fecha": fecha, "gasto": g["id"], "importe": _eur(importe), "banco": banco}))
            elif divisa and nombre_coincide:
                props.append(_p(f"Pago de {g['concepto']} ({g['tercero'] or ''}, en {datos_g['moneda']}): "
                                f"quedaban {_eur(pend)} €, la diferencia es de cambio", "apuntar", "pago_proveedor",
                                {"fecha": fecha, "gasto": g["id"], "importe": _eur(importe), "banco": banco,
                                 "liquida": "1"}))
        # 4. La factura está en la bandeja de recibidos sin validar
        for d in con.execute("SELECT id, nombre, lectura FROM documentos_recibidos WHERE estado = 'pendiente'"):
            lectura = json.loads(d["lectura"]) if d["lectura"] else {}
            try:
                total = op._importe(lectura.get("total"), "total", opcional=True)
            except DatoInvalido:
                total = None
            if total and total == -importe:
                props.append(_p(f"La factura «{d['nombre']}» de la bandeja de recibidos", "documento",
                                documento=d["id"]))

    # 5. Regla aprendida
    regla = con.execute("SELECT * FROM reglas_banco WHERE patron = ? AND sentido = ?",
                        (patron(mov), "entra" if entra else "sale")).fetchone()
    if regla:
        # Fecha, importe y banco del movimiento; lo demás (proveedor, tipo de gasto, concepto...), de la regla
        datos = {**_datos_movimiento(regla["tipo"], mov), **json.loads(regla["datos"])}
        nombre_tipo = op.TIPOS[regla["tipo"]]["nombre"]
        detalle = datos.get("concepto") or op.TIPOS_GASTO.get(datos.get("tipo_gasto", ""), "")
        props.append(_p(f"Como la última vez: {nombre_tipo.lower()}" + (f" · {detalle}" if detalle else ""),
                        "apuntar" if regla["tipo"] in TIPOS_UN_CLIC else "formulario", regla["tipo"], datos))

    # 6. Socios: aportan o retiran; las nóminas de los socios son retiradas
    socios = op.bolsas(con, "socio")
    nombrados = [s for s in socios if any(len(p) > 2 and p in plano.replace(" ", "")
                                          for p in _plano(s["nombre"]).split()[:1])]
    es_nomina = "nomina" in plano or (mov["codigo"] or "").endswith("317")
    if len(nombrados) == 1:
        s = nombrados[0]
        tipo = "socio_aporta" if entra else "socio_retira"
        props.append(_p(f"{'Aportación' if entra else 'Retirada'} de {s['nombre']}", "apuntar", tipo,
                        {"fecha": fecha, "socio": s["codigo"], "importe": _eur(importe), "banco": banco,
                         "concepto": texto(mov)[:80]}))
    elif not entra and es_nomina and socios:
        reparto = _reparto_socios(socios, -importe)
        if reparto:
            props.append(_p("Retirada de los socios, repartida por su participación: " + ", ".join(
                f"{s['nombre']} {_eur(c)} €" for s, c in reparto), "reparto", "socio_retira",
                {"fecha": fecha, "banco": banco, "concepto": texto(mov)[:80],
                 "reparto": [(s["codigo"], c) for s, c in reparto]}))

    # 7. Impuestos del trimestre (303 y 111) por su importe
    if not entra and ("impuesto" in plano or "tributo" in plano or (mov["codigo"] or "").endswith("326")):
        for t in op.trimestres_recientes(date.fromisoformat(fecha), 3):
            for modelo in ("303", "111"):
                try:
                    plan = op.preparar(con, f"impuesto_{modelo}", {"fecha": fecha, "trimestre": t, "banco": banco})
                except (DatoInvalido, ValueError):
                    continue
                if plan.importe_cent == -importe:
                    props.append(_p(f"Modelo {modelo} de {t}", "apuntar", f"impuesto_{modelo}",
                                    {"fecha": fecha, "trimestre": t, "banco": banco}))

    # 8. Traspaso entre bancos de CEREN (el movimiento contrario en otro banco)
    for o in con.execute(
            """SELECT m.*, b.nombre AS nombre_banco FROM movimientos_banco m JOIN bolsas b ON b.codigo = m.banco
               WHERE m.estado = 'pendiente' AND m.banco <> ? AND m.importe_cent = ?
                 AND abs(julianday(m.fecha) - julianday(?)) <= 3""", (banco, -importe, fecha)).fetchall():
        origen, destino = (o["banco"], banco) if entra else (banco, o["banco"])
        props.append(_p(f"Traspaso {'desde' if entra else 'a'} {o['nombre_banco']}", "apuntar", "traspaso",
                        {"fecha": fecha, "origen": origen, "destino": destino, "importe": _eur(importe),
                         "concepto": "Traspaso entre bancos"}, otro_movimiento=o["id"]))

    # 9. Comisiones del banco y Seguridad Social
    if not entra and not regla:
        if "comision" in plano or "cuota" in plano and "tarjeta" in plano:
            props.append(_p("Comisión del banco", "apuntar", "gasto_sin_factura",
                            {"fecha": fecha, "concepto": mov["concepto"] or "Comisión del banco", "total": _eur(importe),
                             "tipo_gasto": "626", "grupo": "comunes", "banco": banco}))
        if "seguros sociales" in plano or "tgss" in plano or (mov["codigo"] or "").endswith("121"):
            props.append(_p("Seguridad Social a cargo de CEREN", "apuntar", "gasto_sin_factura",
                            {"fecha": fecha, "concepto": "Seguridad Social", "total": _eur(importe),
                             "tipo_gasto": "642", "grupo": "comunes", "banco": banco}))
    # Lo más seguro primero: enlazar, lo que cita el número de factura, el resto en su orden
    props.sort(key=lambda p: (p["accion"] != "enlazar", not p.get("fuerte")))
    return props


def _reparto_socios(socios, total: int) -> list[tuple]:
    """Reparte un importe entre los socios por su participación (el céntimo del redondeo, al último)."""
    pcts = [D(s["participacion"]) for s in socios if s["participacion"]]
    if len(pcts) != len(socios) or sum(pcts) != 100:
        return []
    partes = [op._r(D(total) * p / 100) for p in pcts]
    partes[-1] += total - sum(partes)
    return list(zip(socios, partes))


def _datos_movimiento(tipo: str, mov) -> dict:
    """Fecha, importe y banco del movimiento en los campos del formulario de ese tipo."""
    datos = {"fecha": mov["fecha"]}
    campo = CAMPO_IMPORTE.get(tipo)
    if campo:
        datos[campo] = _eur(mov["importe_cent"])
    if tipo == "traspaso":
        datos["origen" if mov["importe_cent"] < 0 else "destino"] = mov["banco"]
    elif tipo not in ("factura_emitida",):
        datos["banco"] = mov["banco"]
    if tipo in ("gasto_factura", "gasto_sin_factura", "provision_tasas", "pago_tasa_cliente", "socio_retira",
                "socio_aporta") and not datos.get("concepto"):
        datos["concepto"] = texto(mov)[:80]
    return datos


def datos_formulario(con, id_m: str, tipo: str) -> dict:
    """Para abrir el formulario de cualquier operación con el movimiento ya escrito."""
    if tipo not in op.TIPOS:
        raise DatoInvalido("Tipo de operación desconocido.")
    return _datos_movimiento(tipo, obtener(con, id_m))


# --- Aplicar ------------------------------------------------------------------------------------

def _enlazar(con, id_m: str, id_op: str) -> None:
    con.execute("INSERT OR IGNORE INTO movimiento_operaciones (movimiento_id, operacion_id) VALUES (?, ?)", (id_m, id_op))
    con.execute("UPDATE movimientos_banco SET estado = 'apuntado', modificado = ? WHERE id = ?", (ahora(), id_m))


def aplicar(con, id_m: str, indice: int, usuario: str | None = None) -> list[str]:
    """Aplica la propuesta nº indice (se recalculan aquí: nunca se fía de lo que llega del navegador)."""
    mov = obtener(con, id_m)
    if mov["estado"] != "pendiente":
        raise DatoInvalido("Ese movimiento ya está apuntado o ignorado.")
    props = propuestas(con, mov)
    if not 0 <= indice < len(props):
        raise DatoInvalido("Esa propuesta ya no está: vuelve a cargar la página.")
    p = props[indice]
    ids = []
    with transaccion(con):
        if p["accion"] == "enlazar":
            ids.append(p["operacion_id"])
        elif p["accion"] == "apuntar":
            ids.append(op.apuntar(con, p["tipo"], p["datos"], usuario))
            if p.get("otro_movimiento"):
                _enlazar(con, p["otro_movimiento"], ids[0])
        elif p["accion"] == "remesa":
            from . import remesas

            r = con.execute("SELECT * FROM remesas WHERE id = ?", (p["remesa_id"],)).fetchone()
            tipo, campo = ("cobro", "factura") if r["clase"] == "cobro" else ("pago_proveedor", "gasto")
            for x in remesas.lineas_vivas(con, r["id"]):
                ids.append(op.apuntar(con, tipo, {"fecha": mov["fecha"], campo: x["operacion_id"],
                                                  "importe": _eur(x["importe_cent"]), "banco": mov["banco"],
                                                  "concepto": f"Remesa {r['fecha_cargo']}: {x['referencia']}"},
                                      usuario))
        elif p["accion"] == "reparto":
            for socio, cent in p["datos"]["reparto"]:
                ids.append(op.apuntar(con, "socio_retira", {**p["datos"], "socio": socio, "importe": _eur(cent),
                                                            "reparto": ""}, usuario))
        else:
            raise DatoInvalido("Esa propuesta se completa en su formulario.")
        for i in ids:
            _enlazar(con, id_m, i)
    return ids


def apuntado_desde_formulario(con, id_m: str, id_op: str, tipo: str, datos: dict) -> None:
    """Se ha apuntado una operación desde el formulario abierto para el movimiento: se enlaza y se aprende."""
    mov = obtener(con, id_m)
    with transaccion(con):
        _enlazar(con, id_m, id_op)
        if tipo in TIPOS_REGLA:
            aprender(con, mov, tipo, datos)


def aprender(con, mov, tipo: str, datos: dict) -> None:
    pat = patron(mov)
    if not pat:
        return
    sentido = "entra" if mov["importe_cent"] > 0 else "sale"
    guardar = {k: v for k, v in datos.items() if k in DATOS_REGLA and v not in (None, "")}
    id_r = "rb_" + hashlib.sha1(f"{pat}|{sentido}".encode()).hexdigest()[:24]
    con.execute("""INSERT INTO reglas_banco (id, patron, sentido, tipo, datos, veces, modificado) VALUES (?,?,?,?,?,1,?)
                   ON CONFLICT(id) DO UPDATE SET tipo = excluded.tipo, datos = excluded.datos, veces = veces + 1,
                   modificado = excluded.modificado""",
                (id_r, pat, sentido, tipo, json.dumps(guardar, ensure_ascii=False), ahora()))


def ignorar(con, id_m: str, nota: str = "") -> None:
    """Movimiento que no se apunta (por ejemplo, uno que ya recoge otro apunte)."""
    mov = obtener(con, id_m)
    if mov["estado"] != "pendiente":
        raise DatoInvalido("Solo se ignora un movimiento pendiente.")
    with transaccion(con):
        con.execute("UPDATE movimientos_banco SET estado = 'ignorado', nota = ?, modificado = ? WHERE id = ?",
                    ((nota or "").strip() or None, ahora(), id_m))


def reabrir(con, id_m: str) -> None:
    """Vuelve a dejarlo pendiente. Las operaciones apuntadas siguen ahí: si sobran, se deshacen aparte."""
    obtener(con, id_m)
    with transaccion(con):
        con.execute("DELETE FROM movimiento_operaciones WHERE movimiento_id = ?", (id_m,))
        con.execute("UPDATE movimientos_banco SET estado = 'pendiente', nota = NULL, modificado = ? WHERE id = ?",
                    (ahora(), id_m))


def al_deshacer(con, id_op: str) -> None:
    """La operación se ha deshecho: sus movimientos del banco vuelven a estar pendientes."""
    movs = [r[0] for r in con.execute("SELECT movimiento_id FROM movimiento_operaciones WHERE operacion_id = ?", (id_op,))]
    con.execute("DELETE FROM movimiento_operaciones WHERE operacion_id = ?", (id_op,))
    for id_m in movs:
        if not con.execute("SELECT 1 FROM movimiento_operaciones WHERE movimiento_id = ?", (id_m,)).fetchone():
            con.execute("UPDATE movimientos_banco SET estado = 'pendiente', modificado = ? WHERE id = ?", (ahora(), id_m))


# --- Conciliación -------------------------------------------------------------------------------

def conciliacion(con) -> list[dict]:
    """Por banco: saldo del último extracto frente al de la contabilidad en esa fecha."""
    resultado = []
    for b in op.bolsas(con, "banco"):
        ultimo = con.execute("SELECT * FROM movimientos_banco WHERE banco = ? AND saldo_cent IS NOT NULL"
                             " ORDER BY fecha DESC, orden DESC LIMIT 1", (b["codigo"],)).fetchone()
        n = con.execute("SELECT count(*), COALESCE(SUM(importe_cent), 0) FROM movimientos_banco"
                        " WHERE banco = ? AND estado = 'pendiente'", (b["codigo"],)).fetchone()
        fila = {"banco": b["codigo"], "nombre": b["nombre"], "iban": b["iban"], "pendientes": n[0],
                "suma_pendientes": n[1], "fecha": None, "saldo_banco": None, "saldo_contable": None}
        if ultimo:
            contable = saldo_cuenta(con, op._cuenta_de(b), hasta=ultimo["fecha"])
            pend_hasta = con.execute("SELECT COALESCE(SUM(importe_cent), 0) FROM movimientos_banco WHERE banco = ?"
                                     " AND estado = 'pendiente' AND fecha <= ?", (b["codigo"], ultimo["fecha"])).fetchone()[0]
            fila.update(fecha=ultimo["fecha"], saldo_banco=ultimo["saldo_cent"], saldo_contable=contable,
                        diferencia=ultimo["saldo_cent"] - contable,
                        sin_explicar=ultimo["saldo_cent"] - contable - pend_hasta)
        resultado.append(fila)
    return resultado


def extractos_importados(con, limite: int = 20):
    return con.execute("""SELECT e.*, b.nombre AS nombre_banco FROM extractos e JOIN bolsas b ON b.codigo = e.banco
                          ORDER BY e.importado DESC LIMIT ?""", (limite,)).fetchall()
