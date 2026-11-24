"""Facturas y tickets recibidos: bandeja de documentos, validación y gastos de la vivienda de los socios.

Los documentos (PDF, fotos, XML) llegan de tres maneras: se suben desde la pantalla, se
dejan en la carpeta «Entrada» de la carpeta de recibidos (en Dropbox, también desde el
móvil) o, más adelante, desde el correo. CerenGEST guarda una copia en la carpeta de
recibidos, en una subcarpeta por trimestre de la factura (FR_2026_1T, FR_2026_2T...), y la
anota aquí, sin duplicados (por el hash del archivo).

Cada documento pasa de «pendiente» a «validado» (un socio revisa los datos y se apunta el
gasto, enlazado al documento) o a «descartado». Si el gasto se deshace, el documento vuelve
a estar pendiente.

Los recibos de la vivienda en la que trabaja un socio no son gasto de CEREN: se anotan en
gastos_vivienda con la parte deducible (suministros: un porcentaje de la parte afecta; gastos del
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

from . import limites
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


def carpeta_trimestre(fecha: str | date) -> str:
    """Subcarpeta del trimestre de una fecha: FR_2026_1T, FR_2026_2T..."""
    f = fecha if isinstance(fecha, date) else date.fromisoformat(str(fecha)[:10])
    return f"FR_{f.year}_{(f.month - 1) // 3 + 1}T"


def _fecha_valida(texto) -> date | None:
    try:
        return date.fromisoformat(str(texto)[:10]) if texto else None
    except ValueError:
        return None


def archivar(con, raiz: Path | str, id_doc: str, fecha: str | date) -> bool:
    """Lleva el archivo a la subcarpeta del trimestre de la fecha (la de la factura) y actualiza su ruta.

    Si el archivo aún no está en este equipo (Dropbox no lo ha bajado), se deja como está y devuelve False.
    """
    raiz = Path(raiz)
    doc = obtener(con, id_doc)
    actual = archivo_de(raiz, doc)
    relativa = Path(carpeta_trimestre(fecha)) / actual.name
    if relativa.as_posix() == doc["ruta"]:
        return True
    if not actual.exists():
        return False
    destino = raiz / relativa
    if destino.exists():            # mismo nombre ya ocupado (no debería: el nombre lleva el hash)
        return False
    destino.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(str(actual), str(destino))
    try:
        with transaccion(con):
            con.execute("UPDATE documentos_recibidos SET ruta = ?, modificado = ? WHERE id = ?",
                        (relativa.as_posix(), ahora(), id_doc))
    except Exception:
        shutil.move(str(destino), str(actual))
        raise
    return True


def fecha_del_documento(con, doc) -> date:
    """La fecha que decide su trimestre: la del gasto apuntado; si no, la leída; si no, la de llegada."""
    if doc["operacion_id"]:
        f = con.execute("SELECT fecha FROM operaciones WHERE id = ?", (doc["operacion_id"],)).fetchone()
        if f and (d := _fecha_valida(f[0])):
            return d
    if doc["gasto_vivienda_id"]:
        f = con.execute("SELECT fecha FROM gastos_vivienda WHERE id = ?", (doc["gasto_vivienda_id"],)).fetchone()
        if f and (d := _fecha_valida(f[0])):
            return d
    lectura = json.loads(doc["lectura"]) if doc["lectura"] else {}
    return _fecha_valida(lectura.get("fecha")) or _fecha_valida(doc["recibido"]) or date.today()


def ordenar_por_trimestre(con, raiz: Path | str) -> int:
    """Pasa a FR_AAAA_nT los documentos que aún estén en otra carpeta (los archivados por años antes)."""
    movidos = 0
    for doc in con.execute("SELECT * FROM documentos_recibidos").fetchall():
        if doc["ruta"].startswith(carpeta_trimestre(fecha_del_documento(con, doc)) + "/"):
            continue
        try:
            movidos += archivar(con, raiz, doc["id"], fecha_del_documento(con, doc))
        except (OSError, DatoInvalido):
            continue
    return movidos


def anadir(con, raiz: Path | str, nombre: str, contenido: bytes, origen: str = "subido",
           tipo: str = "factura", hoy: date | None = None) -> str:
    """Archiva el documento en <raiz>/FR_AAAA_nT/ y lo anota como pendiente. Rechaza los repetidos.

    El trimestre es el de la fecha leída de la factura; si no se lee, el del día de llegada. Al
    validar, el archivo pasa al trimestre de la fecha con la que se apunta el gasto.
    """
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
    relativa = Path(carpeta_trimestre(hoy)) / f"{hoy:%Y-%m-%d}_{h[:8]}_{_seguro(Path(nombre).stem)}{ext}"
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
    leida = _fecha_valida((lectura or {}).get("fecha"))
    if leida and carpeta_trimestre(leida) != carpeta_trimestre(hoy):
        try:
            archivar(con, raiz, id_d, leida)
        except OSError:
            pass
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
    from .rutas import dentro_de

    return dentro_de(raiz, doc["ruta"] or "")


def lista(con, estado: str | None = "pendiente"):
    sql = """SELECT d.*, o.referencia, o.importe_cent, t.nombre AS proveedor, b.nombre AS nombre_socio
             FROM documentos_recibidos d
             LEFT JOIN operaciones o ON o.id = d.operacion_id LEFT JOIN terceros t ON t.id = o.tercero_id
             LEFT JOIN bolsas b ON b.codigo = d.socio"""
    params = []
    if estado:
        sql += " WHERE d.estado = ?"
        params.append(estado)
    return con.execute(sql + " ORDER BY d.recibido DESC", params).fetchall()


def cambiar_tipo(con, id_doc: str, tipo: str, socio: str | None = None) -> None:
    """Factura, ticket o recibo de la vivienda de un socio (P7: eligiendo de qué socio; no es gasto de CEREN)."""
    if tipo not in TIPOS:
        raise DatoInvalido("Tipo de documento desconocido.")
    socio = (socio or None) if tipo == "vivienda" else None
    if socio:
        _de_quien_es_la_vivienda(con, socio)
    with transaccion(con):
        con.execute("UPDATE documentos_recibidos SET tipo = ?, socio = ?, modificado = ? WHERE id = ?"
                    " AND estado = 'pendiente'", (tipo, socio, ahora(), id_doc))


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
    datos["_avisos"] = list(lectura.get("avisos", []))
    aviso = aviso_cuenta(con, tercero_id, lectura.get("ibanes") or [])
    if aviso:
        datos["_avisos"].append(aviso)
    datos["_verifactu"] = lectura.get("verifactu", "")
    return datos


def aviso_cuenta(con, tercero_id: str | None, ibanes: list[str]) -> str | None:
    """P8: el fraude más corriente en facturas es cambiar la cuenta de pago. Si la factura trae un IBAN y ninguno es
    el anotado del proveedor (ni uno nuestro), se avisa."""
    if not tercero_id or not ibanes:
        return None
    fila = con.execute("SELECT iban FROM terceros WHERE id = ?", (tercero_id,)).fetchone()
    anotado = re.sub(r"\s", "", (fila["iban"] if fila else "") or "").upper()
    if not anotado:
        return None
    propio = con.execute("SELECT valor FROM metadatos WHERE clave = 'iban'").fetchone()
    propios = {re.sub(r"\s", "", propio[0]).upper()} if propio and propio[0] else set()
    ajenos = [i for i in ibanes if i not in propios]
    if not ajenos or anotado in ajenos:
        return None
    return (f"La cuenta de esta factura (…{ajenos[0][-4:]}) no es la que tenemos anotada del proveedor "
            f"(…{anotado[-4:]}). Puede ser un intento de fraude: confírmalo por teléfono con el proveedor antes de "
            "pagar.")


def es_extranjero(con, datos: dict) -> bool:
    """El proveedor propuesto (o el NIF leído) es de otro país: su factura va a operaciones internacionales."""
    from . import nif as nifmod

    if datos.get("tercero"):
        t = con.execute("SELECT nif, pais FROM terceros WHERE id = ?", (datos["tercero"],)).fetchone()
        if t:
            return (t["pais"] or "ES") != "ES" or bool(nifmod.prefijo_ue(t["nif"]))
    nuevo = datos.get("_proveedor_nuevo") or {}
    return bool(nifmod.prefijo_ue(nuevo.get("nif")))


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


def _archivar_tras_validar(con, raiz, id_doc: str) -> None:
    if raiz is None:
        return
    try:
        archivar(con, raiz, id_doc, fecha_del_documento(con, obtener(con, id_doc)))
    except OSError:
        pass        # el gasto ya está apuntado; el archivo se ordena la próxima vez que se abra la bandeja


def validar(con, id_doc: str, datos: dict, usuario: str | None = None, raiz: Path | str | None = None) -> str:
    """Apunta el gasto del documento (factura o ticket) y lo enlaza. Devuelve la operación.

    Con la carpeta de recibidos, el archivo pasa a la subcarpeta del trimestre de la factura.
    """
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
    _archivar_tras_validar(con, raiz, id_doc)
    return id_op


def validar_como(con, id_doc: str, tipo: str, datos: dict, usuario: str | None = None,
                 raiz: Path | str | None = None) -> str:
    """Apunta el documento como otra operación (una compra a la UE, una importación, su DUA...)."""
    doc = obtener(con, id_doc)
    if doc["estado"] != "pendiente":
        raise DatoInvalido("Ese documento ya está validado o descartado.")
    if tipo not in op.TIPOS_INTERNACIONALES:
        raise DatoInvalido("Desde la bandeja solo se llevan a otra pantalla las operaciones internacionales.")
    with transaccion(con):
        id_op = op.apuntar(con, tipo, {**datos, "documento": id_doc}, usuario)
        con.execute("UPDATE documentos_recibidos SET estado = 'validado', operacion_id = ?, validado_por = ?,"
                    " validado_en = ?, modificado = ? WHERE id = ?", (id_op, usuario, ahora(), ahora(), id_doc))
    _archivar_tras_validar(con, raiz, id_doc)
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


def _de_quien_es_la_vivienda(con, socio: str) -> None:
    """Comprueba de quién es la vivienda. En la comunidad, un socio cuya vivienda no se haya llevado ya a su
    entidad; en la entidad de una persona (P15), ella misma."""
    from .vivienda_traspaso import TITULAR, traspasada

    if op.es_persona(con):
        if socio != TITULAR:
            raise DatoInvalido("En la entidad de una persona, la vivienda es la suya.")
        return
    bolsa = op._banco(con, socio, "Socio", ("socio",))
    dia = traspasada(con, socio)
    if dia:
        raise DatoInvalido(f"La vivienda de {bolsa['nombre']} se lleva en su propia entidad desde el "
                           f"{dia[8:10]}/{dia[5:7]}/{dia[:4]}: anótalo allí.")


def afectar_vivienda(con, socio: str, m2_total, m2_afectos, desde: str, notas: str | None = None,
                     pct_comunidad=None) -> str:
    """`pct_comunidad` (solo en la entidad de una persona, P15): qué parte del despacho es para la comunidad; el
    resto es para su actividad propia. La misma superficie no se deduce dos veces."""
    try:
        total, afectos = Decimal(str(m2_total).replace(",", ".")), Decimal(str(m2_afectos).replace(",", "."))
        date.fromisoformat(desde)
    except Exception as exc:
        raise DatoInvalido("Escribe los metros (total y del despacho) y la fecha de afectación.") from exc
    if not 0 < afectos <= total:
        raise DatoInvalido("Los metros del despacho deben ser más que cero y no más que los de la vivienda.")
    _de_quien_es_la_vivienda(con, socio)
    reparto = None
    if op.es_persona(con):
        try:
            reparto = Decimal(str(pct_comunidad if pct_comunidad not in (None, "") else "0").replace(",", "."))
        except Exception as exc:
            raise DatoInvalido("Escribe qué parte del despacho es para la comunidad (de 0 a 100).",
                               campo="pct_comunidad") from exc
        if not 0 <= reparto <= 100:
            raise DatoInvalido("La parte del despacho para la comunidad va de 0 a 100 %.", campo="pct_comunidad")
        reparto = format(reparto.normalize(), "f")
    with transaccion(con):
        # La afectación anterior de ese socio termina el día antes.
        con.execute("UPDATE viviendas_afectas SET hasta = date(?, '-1 day') WHERE socio = ? AND hasta IS NULL",
                    (desde, socio))
        id_v = nuevo_id()
        con.execute("INSERT INTO viviendas_afectas (id, socio, m2_total, m2_afectos, desde, notas, creado,"
                    " pct_comunidad) VALUES (?,?,?,?,?,?,?,?)",
                    (id_v, socio, str(total), str(afectos), desde, notas, ahora(), reparto))
    return id_v


def afectacion(con, socio: str, fecha: str):
    return con.execute("SELECT * FROM viviendas_afectas WHERE socio = ? AND desde <= ? AND (hasta IS NULL OR hasta >= ?)"
                       " ORDER BY desde DESC LIMIT 1", (socio, fecha, fecha)).fetchone()


def parte_deducible(con, socio: str, fecha: str, clase: str, importe_cent: int) -> int:
    """Suministros: el porcentaje del archivo de límites del año sobre la parte afecta. Gastos del inmueble
    (IBI, comunidad, seguro...): la parte afecta."""
    a = afectacion(con, socio, fecha)
    if a is None:
        raise DatoInvalido("Ese socio no tiene vivienda afecta en esa fecha: dala de alta antes.")
    pct = Decimal(str(a["m2_afectos"])) / Decimal(str(a["m2_total"]))
    if clase == "suministro":
        pct *= limites.de_fecha(fecha).suministros_vivienda_pct / 100
    elif clase != "inmueble":
        raise DatoInvalido("Elige si es un suministro o un gasto del inmueble.")
    return _cent(Decimal(importe_cent) * pct)


def anotar_gasto_vivienda(con, socio: str, fecha: str, concepto: str, clase: str, importe_cent: int,
                          id_doc: str | None = None, raiz: Path | str | None = None) -> str:
    if not (concepto or "").strip():
        raise DatoInvalido("Escribe el concepto (luz, agua, IBI...).")
    if importe_cent <= 0:
        raise DatoInvalido("El importe debe ser mayor que cero.")
    _de_quien_es_la_vivienda(con, socio)
    deducible = parte_deducible(con, socio, fecha, clase, importe_cent)
    # P15, entidad de una persona: de lo deducible, lo que toca a la comunidad (el resto, a su actividad propia)
    reparto = afectacion(con, socio, fecha)["pct_comunidad"]
    de_la_comunidad = _cent(Decimal(deducible) * Decimal(reparto) / 100) if reparto else 0
    id_g = nuevo_id()
    with transaccion(con):
        con.execute("INSERT INTO gastos_vivienda (id, socio, fecha, concepto, clase, importe_cent, deducible_cent,"
                    " documento_id, creado, deducible_comunidad_cent) VALUES (?,?,?,?,?,?,?,?,?,?)",
                    (id_g, socio, fecha, concepto.strip(), clase, importe_cent, deducible, id_doc, ahora(),
                     de_la_comunidad))
        if id_doc:
            con.execute("UPDATE documentos_recibidos SET estado = 'validado', tipo = 'vivienda', socio = ?,"
                        " gasto_vivienda_id = ?, validado_en = ?, modificado = ? WHERE id = ?",
                        (socio, id_g, ahora(), ahora(), id_doc))
    if id_doc:
        _archivar_tras_validar(con, raiz, id_doc)
    return id_g


def anular_gasto_vivienda(con, id_g: str) -> None:
    with transaccion(con):
        con.execute("UPDATE gastos_vivienda SET estado = 'anulado' WHERE id = ?", (id_g,))
        con.execute("UPDATE documentos_recibidos SET estado = 'pendiente', gasto_vivienda_id = NULL, modificado = ?"
                    " WHERE gasto_vivienda_id = ?", (ahora(), id_g))


def resumen_vivienda(con, anio: int) -> list[dict]:
    """Por socio: lo gastado y lo deducible en su IRPF (no es gasto de CEREN)."""
    filas = con.execute(
        """SELECT socio, clase, SUM(importe_cent) AS importe, SUM(deducible_cent) AS deducible, count(*) AS n,
                  SUM(deducible_comunidad_cent) AS comunidad
           FROM gastos_vivienda WHERE estado = 'activo' AND substr(fecha, 1, 4) = ? GROUP BY socio, clase""",
        (str(anio),)).fetchall()
    por_socio: dict[str, dict] = {}
    for f in filas:
        s = por_socio.setdefault(f["socio"], {"socio": f["socio"], "suministro": 0, "inmueble": 0, "deducible": 0,
                                              "comunidad": 0, "n": 0})
        s[f["clase"]] += f["importe"]
        s["deducible"] += f["deducible"]
        s["comunidad"] += f["comunidad"]      # P15: la parte de lo deducible que es para la comunidad
        s["n"] += f["n"]
    return list(por_socio.values())
