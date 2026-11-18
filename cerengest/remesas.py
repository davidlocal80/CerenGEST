"""Remesas de cobro por domiciliación (P7, tarea 10; petición de David del 18/11/2026).

Para cobrar a las comunidades de propietarios: un recibo por factura, de una vez, cargado en la cuenta del cliente.
CerenGEST prepara el archivo de adeudos directos SEPA básicos (ISO 20022 `pain.008.001.02`, esquema CORE, secuencia
«única» OOFF) para subirlo a la banca electrónica; no se conecta al banco. La remesa queda «preparada» y las facturas
no se dan por cobradas hasta que el abono llega en el extracto (se apunta con el cobro de siempre).

Las tablas `remesas` y `remesa_lineas` llevan `clase` ('cobro', 'pago') para que P11 añada las de pagos.
"""

from __future__ import annotations

import re
import unicodedata
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from xml.etree import ElementTree as ET

from . import operaciones as op
from .bd import ahora, nuevo_id, transaccion
from .terceros import DatoInvalido

NS = "urn:iso:std:iso:20022:tech:xsd:pain.008.001.02"
NS_TRANSFERENCIAS = "urn:iso:std:iso:20022:tech:xsd:pain.001.001.03"
ESQUEMAS = Path(__file__).parent / "referencias" / "sepa"
_PERMITIDOS = re.compile(r"[^A-Za-z0-9/\-?:().,'+ ]")


def validar_xsd(xml: bytes, formato: str) -> None:
    """Comprueba el archivo contra el esquema oficial de ISO 20022 (referencias/sepa/<formato>.xsd)."""
    from lxml import etree

    esquema = etree.XMLSchema(etree.parse(str(ESQUEMAS / f"{formato}.xsd")))
    doc = etree.fromstring(xml, parser=etree.XMLParser(resolve_entities=False, no_network=True))
    if not esquema.validate(doc):
        raise RuntimeError(f"El archivo {formato} no cumple el esquema: {esquema.error_log.last_error}")


# --- IBAN e identificador de acreedor ---------------------------------------------------------------------------------

def _mod97(texto: str) -> int:
    numero = "".join(str(int(c, 36)) for c in texto)       # letras: A=10 … Z=35
    return int(numero) % 97


def validar_iban(texto: str | None, campo: str = "iban") -> str:
    """IBAN sin espacios y en mayúsculas, con su dígito de control comprobado."""
    iban = re.sub(r"\s", "", texto or "").upper()
    if not re.fullmatch(r"[A-Z]{2}\d{2}[A-Z0-9]{10,30}", iban) or (iban.startswith("ES") and len(iban) != 24):
        raise DatoInvalido("El IBAN no tiene el formato correcto (ES y 22 cifras).", campo=campo)
    if _mod97(iban[4:] + iban[:4]) != 1:
        raise DatoInvalido("El IBAN no es correcto: revisa los dígitos.", campo=campo)
    return iban


def identificador_acreedor(nif: str, pais: str = "ES", sufijo: str = "000") -> str:
    """Identificador de acreedor SEPA: país + dígitos de control + sufijo comercial + NIF (el sufijo no cuenta)."""
    nif = re.sub(r"[^A-Z0-9]", "", (nif or "").upper())
    if not nif:
        raise DatoInvalido("Falta el NIF de la entidad: ponlo en Configuración → Datos del estudio.")
    control = 98 - _mod97(nif + pais + "00")
    return f"{pais}{control:02d}{sufijo}{nif}"


def _texto(valor: str | None, largo: int) -> str:
    """Texto con el juego de caracteres SEPA (sin tildes ni eñes) y su largo máximo."""
    t = unicodedata.normalize("NFKD", valor or "").encode("ascii", "ignore").decode().replace("_", "-")
    return re.sub(r"\s+", " ", _PERMITIDOS.sub(" ", t)).strip()[:largo] or "-"


# --- Datos del cliente ------------------------------------------------------------------------------------------------

def cambiar_domiciliacion(con, id_tercero: str, iban: str | None, mandato: str | None, fecha_firma: str | None) -> None:
    """IBAN del cliente y su mandato SEPA (referencia y fecha de firma). Todo vacío lo quita."""
    if not (iban or "").strip() and not (mandato or "").strip():
        valores = (None, None, None)
    else:
        iban = validar_iban(iban)
        mandato = (mandato or "").strip()
        if not mandato or len(mandato) > 35 or _PERMITIDOS.search(mandato):
            raise DatoInvalido("Escribe la referencia del mandato (hasta 35 letras, cifras o guiones).", campo="mandato_ref")
        try:
            fecha_firma = date.fromisoformat(fecha_firma or "").isoformat()
        except ValueError as exc:
            raise DatoInvalido("Escribe la fecha en que el cliente firmó el mandato.", campo="mandato_fecha") from exc
        valores = (iban, mandato, fecha_firma)
    with transaccion(con):
        if con.execute("UPDATE terceros SET iban = ?, mandato_ref = ?, mandato_fecha = ?, modificado = ? WHERE id = ?",
                       (*valores, ahora(), id_tercero)).rowcount == 0:
            raise DatoInvalido("No existe ese cliente.")


def cambiar_iban(con, id_tercero: str, iban: str | None) -> None:
    """IBAN de un proveedor para pagarle por transferencia (P11). Vacío lo quita."""
    valor = validar_iban(iban) if (iban or "").strip() else None
    with transaccion(con):
        if con.execute("UPDATE terceros SET iban = ?, modificado = ? WHERE id = ?",
                       (valor, ahora(), id_tercero)).rowcount == 0:
            raise DatoInvalido("No existe ese proveedor.")


# --- Remesas ----------------------------------------------------------------------------------------------------------

def cobrables(con) -> list[dict]:
    """Facturas pendientes de cobro que no están en una remesa preparada, con si se pueden domiciliar."""
    en_remesa = {f[0] for f in con.execute(
        """SELECT l.operacion_id FROM remesa_lineas l JOIN remesas r ON r.id = l.remesa_id
           WHERE r.estado = 'preparada' AND r.clase = 'cobro'""")}
    lista = []
    for f, pendiente in op.pendientes(con, "factura_emitida"):
        if f["id"] in en_remesa:
            continue
        t = con.execute("SELECT * FROM terceros WHERE id = ?", (f["tercero_id"],)).fetchone() if f["tercero_id"] else None
        motivo = ("sin cliente" if t is None else "el cliente no tiene IBAN" if not t["iban"]
                  else "el cliente no tiene mandato firmado" if not (t["mandato_ref"] and t["mandato_fecha"]) else "")
        lista.append({"factura": f, "pendiente": pendiente, "tercero": t, "motivo": motivo})
    return lista


def bancos_con_iban(con) -> list:
    return [b for b in op.bolsas(con, "banco") if b["iban"]]


def crear_remesa(con, facturas: list[str], fecha_cargo: str, banco: str, carpeta: Path | str,
                 hoy: date | None = None) -> tuple[str, Path]:
    """Prepara la remesa con esas facturas: archivo pain.008 en la carpeta y remesa anotada como «preparada»."""
    hoy = hoy or date.today()
    try:
        cargo = date.fromisoformat(fecha_cargo or "")
    except ValueError as exc:
        raise DatoInvalido("Escribe la fecha de cargo.", campo="fecha_cargo") from exc
    if cargo <= hoy:
        raise DatoInvalido("La fecha de cargo tiene que ser posterior a hoy (el banco necesita al menos un día).",
                           campo="fecha_cargo")
    b = op._bolsa(con, banco)
    if b is None or b["clase"] != "banco" or not b["iban"]:
        raise DatoInvalido("Elige el banco en que se cobra (con su IBAN).", campo="banco")
    iban_abono = validar_iban(b["iban"], "banco")
    disponibles = {c["factura"]["id"]: c for c in cobrables(con)}
    elegidas = []
    for id_f in dict.fromkeys(facturas):
        c = disponibles.get(id_f)
        if c is None:
            raise DatoInvalido("Una de las facturas ya no está pendiente o ya está en otra remesa.")
        if c["motivo"]:
            raise DatoInvalido(f"La factura {c['factura']['referencia']} no se puede domiciliar: {c['motivo']}.")
        elegidas.append(c)
    if not elegidas:
        raise DatoInvalido("Marca al menos una factura.")
    meta = dict(con.execute("SELECT clave, valor FROM metadatos").fetchall())
    acreedor = identificador_acreedor(meta.get("nif") or "")
    nombre = meta.get("nombre") or "CEREN"
    id_r = nuevo_id()
    mensaje = f"CG-{datetime.now():%Y%m%d%H%M%S}-{id_r[-6:]}"
    lineas = [{"id": nuevo_id(), "operacion_id": c["factura"]["id"], "tercero_id": c["tercero"]["id"],
               "importe_cent": c["pendiente"], "referencia": _texto(c["factura"]["referencia"] or c["factura"]["id"], 35),
               "mandato_ref": c["tercero"]["mandato_ref"], "mandato_fecha": c["tercero"]["mandato_fecha"],
               "iban": c["tercero"]["iban"], "nombre": c["tercero"]["nombre"],
               "concepto": f"Factura {c['factura']['referencia']} {c['factura']['concepto'] or ''}"}
              for c in elegidas]
    xml = pain008(mensaje, nombre, acreedor, iban_abono, cargo.isoformat(), lineas)
    validar_xsd(xml, "pain.008.001.02")
    carpeta = Path(carpeta)
    carpeta.mkdir(parents=True, exist_ok=True)
    destino = carpeta / f"remesa_cobros_{cargo:%Y-%m-%d}_{datetime.now():%H%M%S}.xml"
    destino.write_bytes(xml)
    total = sum(x["importe_cent"] for x in lineas)
    with transaccion(con):
        con.execute("INSERT INTO remesas (id, clase, fecha_cargo, banco, estado, mensaje_id, archivo, n, total_cent, creado)"
                    " VALUES (?, 'cobro', ?, ?, 'preparada', ?, ?, ?, ?, ?)",
                    (id_r, cargo.isoformat(), banco, mensaje, destino.name, len(lineas), total, ahora()))
        for x in lineas:
            con.execute("INSERT INTO remesa_lineas (id, remesa_id, operacion_id, tercero_id, importe_cent, referencia,"
                        " mandato_ref, mandato_fecha, iban) VALUES (?,?,?,?,?,?,?,?,?)",
                        (x["id"], id_r, x["operacion_id"], x["tercero_id"], x["importe_cent"], x["referencia"],
                         x["mandato_ref"], x["mandato_fecha"], x["iban"]))
    return id_r, destino


def anular_remesa(con, id_r: str) -> None:
    """La remesa no se llegó a subir al banco (o el banco la rechazó): sus facturas vuelven a estar disponibles."""
    r = next((x for x in lista(con, "cobro") + lista(con, "pago") if x["id"] == id_r), None)
    if r is not None and r["hechas"]:
        raise DatoInvalido("Ya hay cobros o pagos de esa remesa apuntados: no se puede anular.")
    with transaccion(con):
        if con.execute("UPDATE remesas SET estado = 'anulada' WHERE id = ? AND estado = 'preparada'",
                       (id_r,)).rowcount == 0:
            raise DatoInvalido("Esa remesa no está preparada.")


def lista(con, clase: str = "cobro") -> list[dict]:
    """Remesas de esa clase, con cuántas de sus líneas ya están cobradas o pagadas («hechas»)."""
    salida = []
    for r in con.execute("""SELECT r.*, b.nombre AS nombre_banco FROM remesas r LEFT JOIN bolsas b ON b.codigo = r.banco
                            WHERE r.clase = ? ORDER BY r.creado DESC LIMIT 50""", (clase,)).fetchall():
        hechas = sum(1 for x in lineas_vivas(con, r["id"]) if not x["viva"])
        salida.append({**dict(r), "hechas": hechas})
    return salida


def lineas_vivas(con, id_r: str) -> list[dict]:
    """Líneas de la remesa y si su factura o gasto sigue pendiente por al menos su importe."""
    salida = []
    for x in con.execute("SELECT * FROM remesa_lineas WHERE remesa_id = ?", (id_r,)).fetchall():
        o = con.execute("SELECT * FROM operaciones WHERE id = ?", (x["operacion_id"],)).fetchone()
        viva = o is not None and o["estado"] == "activa" and op.pendiente_de(con, o) >= x["importe_cent"]
        salida.append({**dict(x), "viva": viva})
    return salida


def remesas_por_importe(con, importe_cent: int, fecha: str, dias: int = 10) -> list[dict]:
    """Remesas preparadas (de cobro si el importe entra, de pago si sale) con ese total, cerca de su fecha y con
    todas sus líneas aún pendientes: el abono o el cargo del extracto es la remesa entera."""
    clase = "cobro" if importe_cent > 0 else "pago"
    salida = []
    for r in con.execute("""SELECT * FROM remesas WHERE estado = 'preparada' AND clase = ? AND total_cent = ?
                              AND abs(julianday(fecha_cargo) - julianday(?)) <= ?""",
                         (clase, abs(importe_cent), fecha, dias)).fetchall():
        lineas = lineas_vivas(con, r["id"])
        if lineas and all(x["viva"] for x in lineas):
            salida.append({**dict(r), "lineas": lineas})
    return salida


# --- Transferencias a proveedores (P11) -------------------------------------------------------------------------------

def pagables(con) -> list[dict]:
    """Gastos pendientes de pago que no están en una remesa de pagos preparada, con su vencimiento y si se pueden
    pagar por transferencia."""
    import json

    from . import cobros

    en_remesa = {f[0] for f in con.execute(
        """SELECT l.operacion_id FROM remesa_lineas l JOIN remesas r ON r.id = l.remesa_id
           WHERE r.estado = 'preparada' AND r.clase = 'pago'""")}
    salida = []
    for g, pendiente in op.pendientes(con, "gasto_factura"):
        if g["id"] in en_remesa:
            continue
        t = con.execute("SELECT * FROM terceros WHERE id = ?", (g["tercero_id"],)).fetchone() if g["tercero_id"] else None
        datos = json.loads(g["datos"] or "{}")
        motivo = ("sin proveedor" if t is None else "el proveedor no tiene IBAN" if not t["iban"]
                  else "factura en otra moneda" if (datos.get("moneda") or "EUR") != "EUR" else "")
        salida.append({"gasto": g, "pendiente": pendiente, "tercero": t, "motivo": motivo,
                       "vencimiento": cobros.vencimiento_por_defecto(con, g["fecha"], g["tercero_id"])})
    return salida


def crear_remesa_pagos(con, gastos: list[str], fecha_pago: str, banco: str, carpeta: Path | str,
                       hoy: date | None = None) -> tuple[str, Path]:
    """Prepara las transferencias de esos gastos: archivo pain.001 en la carpeta y remesa de pagos «preparada»."""
    hoy = hoy or date.today()
    try:
        ejecucion = date.fromisoformat(fecha_pago or "")
    except ValueError as exc:
        raise DatoInvalido("Escribe la fecha de pago.", campo="fecha_pago") from exc
    if ejecucion < hoy:
        raise DatoInvalido("La fecha de pago no puede ser anterior a hoy.", campo="fecha_pago")
    b = op._bolsa(con, banco)
    if b is None or b["clase"] != "banco" or not b["iban"]:
        raise DatoInvalido("Elige el banco del que salen los pagos (con su IBAN).", campo="banco")
    iban_cargo = validar_iban(b["iban"], "banco")
    disponibles = {p["gasto"]["id"]: p for p in pagables(con)}
    elegidos = []
    for id_g in dict.fromkeys(gastos):
        p = disponibles.get(id_g)
        if p is None:
            raise DatoInvalido("Uno de los gastos ya no está pendiente o ya está en otra remesa.")
        if p["motivo"]:
            raise DatoInvalido(f"«{p['gasto']['concepto']}» no se puede pagar por transferencia: {p['motivo']}.")
        elegidos.append(p)
    if not elegidos:
        raise DatoInvalido("Marca al menos un gasto.")
    meta = dict(con.execute("SELECT clave, valor FROM metadatos").fetchall())
    nif = re.sub(r"[^A-Z0-9]", "", (meta.get("nif") or "").upper())
    if not nif:
        raise DatoInvalido("Falta el NIF de la entidad: ponlo en Configuración → Datos del estudio.")
    nombre = meta.get("nombre") or "CEREN"
    id_r = nuevo_id()
    mensaje = f"CG-T-{datetime.now():%Y%m%d%H%M%S}-{id_r[-6:]}"
    lineas = [{"id": nuevo_id(), "operacion_id": p["gasto"]["id"], "tercero_id": p["tercero"]["id"],
               "importe_cent": p["pendiente"],
               "referencia": _texto(p["gasto"]["referencia"] or p["gasto"]["id"][-12:], 35),
               "iban": p["tercero"]["iban"], "nombre": p["tercero"]["nombre"],
               "concepto": f"Pago factura {p['gasto']['referencia'] or ''} {p['gasto']['concepto'] or ''}"}
              for p in elegidos]
    xml = pain001(mensaje, nombre, nif, iban_cargo, ejecucion.isoformat(), lineas)
    validar_xsd(xml, "pain.001.001.03")
    carpeta = Path(carpeta)
    carpeta.mkdir(parents=True, exist_ok=True)
    destino = carpeta / f"transferencias_{ejecucion:%Y-%m-%d}_{datetime.now():%H%M%S}.xml"
    destino.write_bytes(xml)
    total = sum(x["importe_cent"] for x in lineas)
    with transaccion(con):
        con.execute("INSERT INTO remesas (id, clase, fecha_cargo, banco, estado, mensaje_id, archivo, n, total_cent,"
                    " creado) VALUES (?, 'pago', ?, ?, 'preparada', ?, ?, ?, ?, ?)",
                    (id_r, ejecucion.isoformat(), banco, mensaje, destino.name, len(lineas), total, ahora()))
        for x in lineas:
            con.execute("INSERT INTO remesa_lineas (id, remesa_id, operacion_id, tercero_id, importe_cent, referencia,"
                        " iban) VALUES (?,?,?,?,?,?,?)",
                        (x["id"], id_r, x["operacion_id"], x["tercero_id"], x["importe_cent"], x["referencia"],
                         x["iban"]))
    return id_r, destino


def lineas_para_imprimir(con, id_r: str) -> list[dict]:
    """Las líneas de una remesa con nombre y concepto (para hacer las transferencias a mano si el banco no admite
    el archivo)."""
    return [dict(x) for x in con.execute(
        """SELECT l.*, t.nombre, o.concepto, o.referencia AS factura FROM remesa_lineas l
           LEFT JOIN terceros t ON t.id = l.tercero_id LEFT JOIN operaciones o ON o.id = l.operacion_id
           WHERE l.remesa_id = ? ORDER BY t.nombre""", (id_r,))]


def pain001(mensaje: str, nombre: str, nif: str, iban: str, fecha: str, lineas: list[dict]) -> bytes:
    """Archivo de transferencias SEPA, formato pain.001.001.03."""
    def sub(padre, etiqueta, texto=None, **attrs):
        e = ET.SubElement(padre, etiqueta, attrs)
        if texto is not None:
            e.text = texto
        return e

    def eur(cent):
        return f"{Decimal(cent) / 100:.2f}"

    total = sum(x["importe_cent"] for x in lineas)
    raiz = ET.Element("Document", {"xmlns": NS_TRANSFERENCIAS,
                                   "xmlns:xsi": "http://www.w3.org/2001/XMLSchema-instance"})
    doc = sub(raiz, "CstmrCdtTrfInitn")
    cab = sub(doc, "GrpHdr")
    sub(cab, "MsgId", _texto(mensaje, 35))
    sub(cab, "CreDtTm", datetime.now().strftime("%Y-%m-%dT%H:%M:%S"))
    sub(cab, "NbOfTxs", str(len(lineas)))
    sub(cab, "CtrlSum", eur(total))
    ini = sub(cab, "InitgPty")
    sub(ini, "Nm", _texto(nombre, 70))
    sub(sub(sub(sub(ini, "Id"), "OrgId"), "Othr"), "Id", nif)
    pmt = sub(doc, "PmtInf")
    sub(pmt, "PmtInfId", _texto(mensaje + "-1", 35))
    sub(pmt, "PmtMtd", "TRF")
    sub(pmt, "BtchBookg", "true")
    sub(pmt, "NbOfTxs", str(len(lineas)))
    sub(pmt, "CtrlSum", eur(total))
    sub(sub(sub(pmt, "PmtTpInf"), "SvcLvl"), "Cd", "SEPA")
    sub(pmt, "ReqdExctnDt", fecha)
    sub(sub(pmt, "Dbtr"), "Nm", _texto(nombre, 70))
    sub(sub(sub(pmt, "DbtrAcct"), "Id"), "IBAN", iban)
    sub(sub(sub(sub(pmt, "DbtrAgt"), "FinInstnId"), "Othr"), "Id", "NOTPROVIDED")
    sub(pmt, "ChrgBr", "SLEV")
    for x in lineas:
        tx = sub(pmt, "CdtTrfTxInf")
        sub(sub(tx, "PmtId"), "EndToEndId", _texto(x["referencia"], 35))
        sub(sub(tx, "Amt"), "InstdAmt", eur(x["importe_cent"]), Ccy="EUR")
        sub(sub(tx, "Cdtr"), "Nm", _texto(x["nombre"], 70))
        sub(sub(sub(tx, "CdtrAcct"), "Id"), "IBAN", x["iban"])
        sub(sub(tx, "RmtInf"), "Ustrd", _texto(x["concepto"], 140))
    return b'<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(raiz, encoding="utf-8")


def pain008(mensaje: str, nombre: str, acreedor: str, iban: str, fecha_cargo: str, lineas: list[dict]) -> bytes:
    """Archivo de adeudos directos SEPA básicos (CORE, OOFF), formato pain.008.001.02."""
    def sub(padre, etiqueta, texto=None, **attrs):
        e = ET.SubElement(padre, etiqueta, attrs)
        if texto is not None:
            e.text = texto
        return e

    def eur(cent):
        return f"{Decimal(cent) / 100:.2f}"

    def sin_bic(padre):
        sub(sub(sub(padre, "FinInstnId"), "Othr"), "Id", "NOTPROVIDED")

    total = sum(x["importe_cent"] for x in lineas)
    raiz = ET.Element("Document", {"xmlns": NS, "xmlns:xsi": "http://www.w3.org/2001/XMLSchema-instance"})
    doc = sub(raiz, "CstmrDrctDbtInitn")
    cab = sub(doc, "GrpHdr")
    sub(cab, "MsgId", _texto(mensaje, 35))
    sub(cab, "CreDtTm", datetime.now().strftime("%Y-%m-%dT%H:%M:%S"))
    sub(cab, "NbOfTxs", str(len(lineas)))
    sub(cab, "CtrlSum", eur(total))
    ini = sub(cab, "InitgPty")
    sub(ini, "Nm", _texto(nombre, 70))
    sub(sub(sub(sub(ini, "Id"), "OrgId"), "Othr"), "Id", acreedor)
    pmt = sub(doc, "PmtInf")
    sub(pmt, "PmtInfId", _texto(mensaje + "-1", 35))
    sub(pmt, "PmtMtd", "DD")
    sub(pmt, "BtchBookg", "true")
    sub(pmt, "NbOfTxs", str(len(lineas)))
    sub(pmt, "CtrlSum", eur(total))
    tipo = sub(pmt, "PmtTpInf")
    sub(sub(tipo, "SvcLvl"), "Cd", "SEPA")
    sub(sub(tipo, "LclInstrm"), "Cd", "CORE")
    sub(tipo, "SeqTp", "OOFF")
    sub(pmt, "ReqdColltnDt", fecha_cargo)
    sub(sub(pmt, "Cdtr"), "Nm", _texto(nombre, 70))
    sub(sub(sub(pmt, "CdtrAcct"), "Id"), "IBAN", iban)
    sin_bic(sub(pmt, "CdtrAgt"))
    sub(pmt, "ChrgBr", "SLEV")
    othr = sub(sub(sub(sub(pmt, "CdtrSchmeId"), "Id"), "PrvtId"), "Othr")
    sub(othr, "Id", acreedor)
    sub(sub(othr, "SchmeNm"), "Prtry", "SEPA")
    for x in lineas:
        tx = sub(pmt, "DrctDbtTxInf")
        sub(sub(tx, "PmtId"), "EndToEndId", _texto(x["referencia"], 35))
        sub(tx, "InstdAmt", eur(x["importe_cent"]), Ccy="EUR")
        mandato = sub(sub(tx, "DrctDbtTx"), "MndtRltdInf")
        sub(mandato, "MndtId", _texto(x["mandato_ref"], 35))
        sub(mandato, "DtOfSgntr", x["mandato_fecha"])
        sin_bic(sub(tx, "DbtrAgt"))
        sub(sub(tx, "Dbtr"), "Nm", _texto(x["nombre"], 70))
        sub(sub(sub(tx, "DbtrAcct"), "Id"), "IBAN", x["iban"])
        sub(sub(tx, "RmtInf"), "Ustrd", _texto(x["concepto"], 140))
    return b'<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(raiz, encoding="utf-8")
