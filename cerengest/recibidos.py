"""Facturas y tickets recibidos: bandeja de documentos, validación y gastos de la vivienda de los socios.

Los documentos (PDF, fotos, XML) llegan de tres maneras: se suben desde la pantalla, se
dejan en la carpeta «Entrada» de la carpeta de recibidos (en Dropbox, también desde el
móvil) o, más adelante, desde el correo. CerenGEST guarda una copia archivada por años en
la carpeta de recibidos y la anota aquí, sin duplicados (por el hash del archivo).

Cada documento pasa de «pendiente» a «validado» (un socio revisa los datos y se apunta el
gasto, enlazado al documento) o a «descartado». Si el gasto se deshace, el documento vuelve
a estar pendiente.

Los recibos de la vivienda en la que trabaja un socio no son gasto de CEREN: se anotan en
gastos_vivienda con la parte deducible (suministros: 30 % de la parte afecta; gastos del
inmueble: la parte afecta) para que el socio la reste en su IRPF.
"""

from __future__ import annotations

import hashlib
import json
import re
import shutil
import unicodedata
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

from . import operaciones as op
from .bd import ahora, nuevo_id, transaccion
from .terceros import DatoInvalido

EXTENSIONES = {".pdf", ".jpg", ".jpeg", ".png", ".webp", ".heic", ".xml"}
TIPOS = {"factura": "Factura", "ticket": "Ticket", "vivienda": "Recibo de la vivienda de un socio"}
ESTADOS = {"pendiente": "Por revisar", "validado": "Validado", "descartado": "Descartado"}
JUSTIFICANTES = {
    "factura": "Factura a nombre de CEREN",
    "ticket_nif": "Ticket con el NIF de CEREN (factura simplificada cualificada)",
    "ticket": "Ticket sin el NIF de CEREN: el IVA no se deduce",
    "recibo": "Recibo o extracto sin IVA (cuotas, seguros, banco, tasas...)",
}


def _seguro(nombre: str) -> str:
    base = unicodedata.normalize("NFKD", nombre).encode("ascii", "ignore").decode()
    return re.sub(r"[^A-Za-z0-9._-]+", "_", base).strip("_")[:80] or "documento"


def _hash(contenido: bytes) -> str:
    return hashlib.sha256(contenido).hexdigest()


def anadir(con, raiz: Path | str, nombre: str, contenido: bytes, origen: str = "subido",
           tipo: str = "factura", hoy: date | None = None) -> str:
    """Archiva el documento en <raiz>/<año>/ y lo anota como pendiente. Rechaza los repetidos."""
    raiz = Path(raiz)
    ext = Path(nombre).suffix.lower()
    if ext not in EXTENSIONES:
        raise DatoInvalido(f"«{nombre}»: tipo de archivo no admitido (PDF, foto o XML).")
    if not contenido:
        raise DatoInvalido(f"«{nombre}» está vacío.")
    if tipo not in TIPOS:
        raise DatoInvalido("Tipo de documento desconocido.")
    h = _hash(contenido)
    previo = con.execute("SELECT nombre, estado FROM documentos_recibidos WHERE hash = ?", (h,)).fetchone()
    if previo:
        raise DatoInvalido(f"«{nombre}» ya está en la bandeja (como «{previo['nombre']}», {ESTADOS[previo['estado']].lower()}).")
    hoy = hoy or date.today()
    relativa = Path(str(hoy.year)) / f"{hoy:%Y-%m-%d}_{h[:8]}_{_seguro(Path(nombre).stem)}{ext}"
    destino = raiz / relativa
    destino.parent.mkdir(parents=True, exist_ok=True)
    destino.write_bytes(contenido)
    id_d = nuevo_id()
    lectura = None
    try:
        from . import lector

        propio = con.execute("SELECT valor FROM metadatos WHERE clave = 'nif'").fetchone()
        lectura = lector.leer(destino, propio[0] if propio else None)
    except Exception:     # leer es solo una ayuda: si falla, se rellena a mano
        lectura = None
    with transaccion(con):
        con.execute(
            "INSERT INTO documentos_recibidos (id, hash, nombre, ruta, tipo, origen, recibido, lectura, modificado)"
            " VALUES (?,?,?,?,?,?,?,?,?)",
            (id_d, h, nombre, relativa.as_posix(), tipo, origen, ahora(),
             json.dumps(lectura, ensure_ascii=False) if lectura else None, ahora()))
    return id_d


def recoger_entrada(con, raiz: Path | str) -> dict:
    """Recoge lo que haya en <raiz>/Entrada: lo archiva, lo anota y lo quita de la entrada.

    Los repetidos van a <raiz>/Entrada/Repetidos para que nadie los pierda de vista.
    """
    raiz = Path(raiz)
    entrada = raiz / "Entrada"
    entrada.mkdir(parents=True, exist_ok=True)
    resultado = {"nuevos": 0, "repetidos": [], "no_admitidos": []}
    for archivo in sorted(p for p in entrada.iterdir() if p.is_file()):
        if archivo.suffix.lower() not in EXTENSIONES:
            resultado["no_admitidos"].append(archivo.name)
            continue
        try:
            anadir(con, raiz, archivo.name, archivo.read_bytes(), origen="entrada")
        except DatoInvalido:
            (entrada / "Repetidos").mkdir(exist_ok=True)
            shutil.move(str(archivo), str(entrada / "Repetidos" / archivo.name))
            resultado["repetidos"].append(archivo.name)
            continue
        archivo.unlink()
        resultado["nuevos"] += 1
    return resultado


def obtener(con, id_doc: str):
    d = con.execute("SELECT * FROM documentos_recibidos WHERE id = ?", (id_doc,)).fetchone()
    if d is None:
        raise DatoInvalido("No existe ese documento.")
    return d


def archivo_de(raiz: Path | str, doc) -> Path:
    """Ruta del archivo en este equipo, sin salir de la carpeta de recibidos."""
    raiz = Path(raiz).resolve()
    ruta = (raiz / doc["ruta"]).resolve()
    if raiz not in ruta.parents:
        raise DatoInvalido("Ruta de documento no válida.")
    return ruta


def lista(con, estado: str | None = "pendiente"):
    sql = """SELECT d.*, o.referencia, o.importe_cent, t.nombre AS proveedor FROM documentos_recibidos d
             LEFT JOIN operaciones o ON o.id = d.operacion_id LEFT JOIN terceros t ON t.id = o.tercero_id"""
    params = []
    if estado:
        sql += " WHERE d.estado = ?"
        params.append(estado)
    return con.execute(sql + " ORDER BY d.recibido DESC", params).fetchall()


def cambiar_tipo(con, id_doc: str, tipo: str) -> None:
    if tipo not in TIPOS:
        raise DatoInvalido("Tipo de documento desconocido.")
    with transaccion(con):
        con.execute("UPDATE documentos_recibidos SET tipo = ?, modificado = ? WHERE id = ? AND estado = 'pendiente'",
                    (tipo, ahora(), id_doc))


def propuesta(con, doc, tercero_id: str | None = None) -> dict:
    """Datos para el formulario: lo leído del documento y lo habitual del proveedor."""
    lectura = json.loads(doc["lectura"]) if doc["lectura"] else {}
    datos = {"fecha": lectura.get("fecha") or date.today().isoformat(), "numero": lectura.get("numero", ""),
             "total": lectura.get("total", ""), "iva_pct": lectura.get("iva_pct", "21"),
             "ret_pct": lectura.get("ret_pct", "0"),
             "lineas": lectura.get("lineas", ""), "concepto": lectura.get("concepto", ""),
             "justificante": "ticket" if doc["tipo"] == "ticket" else "factura", "grupo": "comunes"}
    if not tercero_id and lectura.get("nif"):
        fila = con.execute("SELECT id FROM terceros WHERE nif = ?", (lectura["nif"],)).fetchone()
        tercero_id = fila[0] if fila else None
    if tercero_id:
        datos["tercero"] = tercero_id
        habitual = habitual_del_proveedor(con, tercero_id)
        # Lo leído del documento manda sobre lo habitual en importes y tipos.
        datos.update({k: v for k, v in habitual.items() if not lectura.get(k)})
    elif lectura.get("nif"):
        datos["_proveedor_nuevo"] = {"nif": lectura["nif"], "nombre": lectura.get("nombre", "")}
    datos["_fuente"] = lectura.get("fuente", "")
    datos["_avisos"] = lectura.get("avisos", [])
    datos["_verifactu"] = lectura.get("verifactu", "")
    return datos


def alta_proveedor(con, nif: str, nombre: str) -> str:
    """Da de alta el proveedor leído del documento (o devuelve el que ya tiene ese NIF)."""
    from . import nif as nifmod
    from . import terceros as ter

    n = nifmod.normalizar(nif)
    fila = con.execute("SELECT id FROM terceros WHERE nif = ?", (n,)).fetchone()
    if fila:
        ter.modificar_tercero(con, fila[0], es_proveedor=1)
        return fila[0]
    if not (nombre or "").strip():
        raise DatoInvalido("Escribe el nombre del proveedor.")
    return ter.crear_tercero(con, nombre=nombre.strip(), nif=n, es_proveedor=1,
                             tipo_persona="juridica" if n[:1].isalpha() and n[:1] not in "XYZ" else "fisica")


def habitual_del_proveedor(con, tercero_id: str) -> dict:
    """Lo que se puso en el último gasto de ese proveedor: tipo de gasto, grupo, pagador, socio..."""
    fila = con.execute(
        """SELECT datos FROM operaciones WHERE tercero_id = ? AND tipo IN ('gasto_factura', 'gasto_sin_factura')
           AND estado = 'activa' ORDER BY fecha DESC, creado DESC LIMIT 1""", (tercero_id,)).fetchone()
    if not fila:
        return {}
    d = json.loads(fila[0])
    return {k: d[k] for k in ("tipo_gasto", "grupo", "banco", "socio_imputado", "asume_socio", "no_deducible",
                              "iva_pct", "ret_pct", "justificante", "concepto") if d.get(k)}


def validar(con, id_doc: str, datos: dict, usuario: str | None = None) -> str:
    """Apunta el gasto del documento (factura o ticket) y lo enlaza. Devuelve la operación."""
    doc = obtener(con, id_doc)
    if doc["estado"] != "pendiente":
        raise DatoInvalido("Ese documento ya está validado o descartado.")
    if doc["tipo"] == "vivienda":
        raise DatoInvalido("Es un recibo de la vivienda de un socio: se anota en «Gastos de la vivienda».")
    justificante = datos.get("justificante") or "factura"
    if justificante not in JUSTIFICANTES:
        raise DatoInvalido("Elige el tipo de justificante.")
    tipo = "gasto_sin_factura" if justificante == "recibo" else "gasto_factura"
    datos = {**datos, "documento": id_doc, "justificante": justificante}
    with transaccion(con):
        id_op = op.apuntar(con, tipo, datos, usuario)
        con.execute("UPDATE documentos_recibidos SET estado = 'validado', operacion_id = ?, validado_por = ?,"
                    " validado_en = ?, modificado = ? WHERE id = ?", (id_op, usuario, ahora(), ahora(), id_doc))
    return id_op


def releer(con, raiz: Path | str, id_doc: str) -> dict | None:
    """Vuelve a leer el documento (por ejemplo, tras mejorar el lector)."""
    from . import lector

    doc = obtener(con, id_doc)
    propio = con.execute("SELECT valor FROM metadatos WHERE clave = 'nif'").fetchone()
    lectura = lector.leer(archivo_de(raiz, doc), propio[0] if propio else None)
    with transaccion(con):
        con.execute("UPDATE documentos_recibidos SET lectura = ?, modificado = ? WHERE id = ?",
                    (json.dumps(lectura, ensure_ascii=False) if lectura else None, ahora(), id_doc))
    return lectura


def leer_con_claude(con, raiz: Path | str, id_doc: str) -> dict:
    """Lee el documento con Claude (lo pide un socio: el documento sale del ordenador)."""
    from . import lector_claude

    doc = obtener(con, id_doc)
    if doc["estado"] != "pendiente":
        raise DatoInvalido("El documento ya está revisado.")
    propio = con.execute("SELECT valor FROM metadatos WHERE clave = 'nif'").fetchone()
    lectura = lector_claude.leer(con, archivo_de(raiz, doc), id_doc, propio[0] if propio else None)
    with transaccion(con):
        con.execute("UPDATE documentos_recibidos SET lectura = ?, modificado = ? WHERE id = ?",
                    (json.dumps(lectura, ensure_ascii=False), ahora(), id_doc))
    return lectura


def descartar(con, id_doc: str, motivo: str = "") -> None:
    doc = obtener(con, id_doc)
    if doc["estado"] != "pendiente":
        raise DatoInvalido("Solo se descarta un documento pendiente.")
    with transaccion(con):
        con.execute("UPDATE documentos_recibidos SET estado = 'descartado', notas = ?, modificado = ? WHERE id = ?",
                    ((motivo or "").strip() or None, ahora(), id_doc))


def recuperar(con, id_doc: str) -> None:
    with transaccion(con):
        con.execute("UPDATE documentos_recibidos SET estado = 'pendiente', modificado = ? WHERE id = ?"
                    " AND estado = 'descartado'", (ahora(), id_doc))


def al_deshacer(con, id_op: str) -> None:
    """El gasto se ha deshecho: su documento vuelve a estar pendiente de validar."""
    con.execute("UPDATE documentos_recibidos SET estado = 'pendiente', operacion_id = NULL, validado_por = NULL,"
                " validado_en = NULL, modificado = ? WHERE operacion_id = ?", (ahora(), id_op))


# --- Vivienda en la que trabaja un socio ---------------------------------------------------------

def _cent(x: Decimal) -> int:
    return int(x.quantize(Decimal(1), rounding=ROUND_HALF_UP))


def afectar_vivienda(con, socio: str, m2_total, m2_afectos, desde: str, notas: str | None = None) -> str:
    try:
        total, afectos = Decimal(str(m2_total).replace(",", ".")), Decimal(str(m2_afectos).replace(",", "."))
        date.fromisoformat(desde)
    except Exception as exc:
        raise DatoInvalido("Escribe los metros (total y del despacho) y la fecha de afectación.") from exc
    if not 0 < afectos <= total:
        raise DatoInvalido("Los metros del despacho deben ser más que cero y no más que los de la vivienda.")
    op._bolsa(con, socio)
    with transaccion(con):
        # La afectación anterior de ese socio termina el día antes.
        con.execute("UPDATE viviendas_afectas SET hasta = date(?, '-1 day') WHERE socio = ? AND hasta IS NULL",
                    (desde, socio))
        id_v = nuevo_id()
        con.execute("INSERT INTO viviendas_afectas (id, socio, m2_total, m2_afectos, desde, notas, creado)"
                    " VALUES (?,?,?,?,?,?,?)", (id_v, socio, float(total), float(afectos), desde, notas, ahora()))
    return id_v


def afectacion(con, socio: str, fecha: str):
    return con.execute("SELECT * FROM viviendas_afectas WHERE socio = ? AND desde <= ? AND (hasta IS NULL OR hasta >= ?)"
                       " ORDER BY desde DESC LIMIT 1", (socio, fecha, fecha)).fetchone()


def parte_deducible(con, socio: str, fecha: str, clase: str, importe_cent: int) -> int:
    """Suministros: 30 % de la parte afecta. Gastos del inmueble (IBI, comunidad, seguro...): la parte afecta."""
    a = afectacion(con, socio, fecha)
    if a is None:
        raise DatoInvalido("Ese socio no tiene vivienda afecta en esa fecha: dala de alta antes.")
    pct = Decimal(str(a["m2_afectos"])) / Decimal(str(a["m2_total"]))
    if clase == "suministro":
        pct *= Decimal("0.30")
    elif clase != "inmueble":
        raise DatoInvalido("Elige si es un suministro o un gasto del inmueble.")
    return _cent(Decimal(importe_cent) * pct)


def anotar_gasto_vivienda(con, socio: str, fecha: str, concepto: str, clase: str, importe_cent: int,
                          id_doc: str | None = None) -> str:
    if not (concepto or "").strip():
        raise DatoInvalido("Escribe el concepto (luz, agua, IBI...).")
    if importe_cent <= 0:
        raise DatoInvalido("El importe debe ser mayor que cero.")
    deducible = parte_deducible(con, socio, fecha, clase, importe_cent)
    id_g = nuevo_id()
    with transaccion(con):
        con.execute("INSERT INTO gastos_vivienda (id, socio, fecha, concepto, clase, importe_cent, deducible_cent,"
                    " documento_id, creado) VALUES (?,?,?,?,?,?,?,?,?)",
                    (id_g, socio, fecha, concepto.strip(), clase, importe_cent, deducible, id_doc, ahora()))
        if id_doc:
            con.execute("UPDATE documentos_recibidos SET estado = 'validado', gasto_vivienda_id = ?, validado_en = ?,"
                        " modificado = ? WHERE id = ?", (id_g, ahora(), ahora(), id_doc))
    return id_g


def anular_gasto_vivienda(con, id_g: str) -> None:
    with transaccion(con):
        con.execute("UPDATE gastos_vivienda SET estado = 'anulado' WHERE id = ?", (id_g,))
        con.execute("UPDATE documentos_recibidos SET estado = 'pendiente', gasto_vivienda_id = NULL, modificado = ?"
                    " WHERE gasto_vivienda_id = ?", (ahora(), id_g))


def resumen_vivienda(con, anio: int) -> list[dict]:
    """Por socio: lo gastado y lo deducible en su IRPF (no es gasto de CEREN)."""
    filas = con.execute(
        """SELECT socio, clase, SUM(importe_cent) AS importe, SUM(deducible_cent) AS deducible, count(*) AS n
           FROM gastos_vivienda WHERE estado = 'activo' AND substr(fecha, 1, 4) = ? GROUP BY socio, clase""",
        (str(anio),)).fetchall()
    por_socio: dict[str, dict] = {}
    for f in filas:
        s = por_socio.setdefault(f["socio"], {"socio": f["socio"], "suministro": 0, "inmueble": 0, "deducible": 0, "n": 0})
        s[f["clase"]] += f["importe"]
        s["deducible"] += f["deducible"]
        s["n"] += f["n"]
    return list(por_socio.values())
