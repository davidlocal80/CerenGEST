"""Lo expedido por CerenGEST (P23): listas, ficha, comprobación de la cadena, avisos y libro registro.

Aquí solo se lee. Expedir, rectificar y anular están en `expedicion.py`.
"""

from __future__ import annotations

import json
from pathlib import Path

from .terceros import DatoInvalido

ESTADOS = {"vigente": "Vigente", "rectificada": "Rectificada", "anulada": "Anulada"}


def _estado(con, f) -> str:
    from . import expedicion as ex

    if ex.anulada(con, f["id"]):
        return "anulada"
    vivas = con.execute(
        "SELECT 1 FROM facturas_expedidas r WHERE r.rectifica_id = ? AND NOT EXISTS (SELECT 1 FROM"
        " registros_facturacion a WHERE a.factura_id = r.id AND a.tipo = 'anulacion')", (f["id"],)).fetchone()
    return "rectificada" if vivas else "vigente"


def lista(con, anio: int | None = None) -> list[dict]:
    """Las facturas y rectificativas expedidas (del año, si se da), con su estado, si se entregaron y si tienen su
    documento original."""
    sql = "SELECT * FROM facturas_expedidas" + (" WHERE substr(fecha, 1, 4) = ?" if anio else "") + \
          " ORDER BY fecha DESC, serie DESC, numero DESC, creado DESC"
    salida = []
    for f in con.execute(sql, (str(anio),) if anio else ()).fetchall():
        datos = json.loads(f["datos"])
        salida.append({**dict(f), "cliente": datos["destinatario"].get("nombre", ""),
                       "expediente": (datos.get("expediente") or {}).get("codigo", ""),
                       "estado": _estado(con, f),
                       "entregada": con.execute("SELECT 1 FROM facturas_entregas WHERE factura_id = ?",
                                                (f["id"],)).fetchone() is not None,
                       "original": con.execute("SELECT 1 FROM facturas_documentos WHERE factura_id = ? AND clase ="
                                               " 'original'", (f["id"],)).fetchone() is not None})
    return salida


def de_operacion(con, id_operacion: str):
    """La factura expedida cuyo apunte es esa operación (o None)."""
    return con.execute("SELECT * FROM facturas_expedidas WHERE operacion_id = ?", (id_operacion,)).fetchone()


def ficha(con, id_factura: str) -> dict:
    from . import expedicion as ex

    f = con.execute("SELECT * FROM facturas_expedidas WHERE id = ?", (id_factura,)).fetchone()
    if f is None:
        raise DatoInvalido("No existe esa factura.")
    rectificativas = [dict(r) | {"estado": _estado(con, r)} for r in con.execute(
        "SELECT * FROM facturas_expedidas WHERE rectifica_id = ? ORDER BY numero", (id_factura,))]
    rectificada = con.execute("SELECT * FROM facturas_expedidas WHERE id = ?",
                              (f["rectifica_id"] or "",)).fetchone()
    nombres = dict(con.execute("SELECT id, nombre FROM usuarios").fetchall())
    return {
        "f": dict(f), "datos": json.loads(f["datos"]), "estado": _estado(con, f),
        "registros": [dict(r) for r in con.execute("SELECT * FROM registros_facturacion WHERE factura_id = ?"
                                                   " ORDER BY momento", (id_factura,))],
        "documentos": [dict(d) for d in con.execute("SELECT * FROM facturas_documentos WHERE factura_id = ?"
                                                    " ORDER BY creado", (id_factura,))],
        "entregas": [dict(e) for e in con.execute("SELECT * FROM facturas_entregas WHERE factura_id = ?"
                                                  " ORDER BY creado", (id_factura,))],
        "rectificativas": rectificativas, "rectificada": dict(rectificada) if rectificada else None,
        "quien": nombres.get(f["usuario_id"], f["usuario_id"] or ""),
        "no_se_anula": ex.por_que_no_se_anula(con, id_factura),
        "repetida": con.execute("SELECT count(*) FROM facturas_expedidas WHERE referencia = ?",
                                (f["referencia"],)).fetchone()[0] > 1,
    }


def ultima(con) -> dict | None:
    """La última factura expedida (para la pantalla de confirmación): quién y cuándo."""
    f = con.execute("""SELECT f.* FROM facturas_expedidas f JOIN registros_facturacion r ON r.factura_id = f.id
                           AND r.tipo = 'alta' ORDER BY r.momento DESC, f.creado DESC LIMIT 1""").fetchone()
    if f is None:
        return None
    nombre = con.execute("SELECT nombre FROM usuarios WHERE id = ?", (f["usuario_id"] or "",)).fetchone()
    equipo = con.execute("SELECT nombre FROM dispositivos WHERE id = ?", (f["dispositivo"] or "",)).fetchone()
    return {**dict(f), "quien": nombre[0] if nombre else (f["usuario_id"] or ""),
            "equipo": equipo[0] if equipo else ""}


# --- La cadena ------------------------------------------------------------------------------------------------------

def _texto(xml, ruta: str) -> str | None:
    from .registros_aeat.registro import NS_SF

    return xml.findtext(ruta, namespaces={"sf": NS_SF})


def _importe(cent: int) -> str:
    from .registros_aeat.registro import importe

    return importe(cent)


def comprobar_cadena(con) -> dict:
    """Recalcula la huella de cada registro desde su XML y revisa que cada uno enlaza con su anterior y dice lo mismo
    que la factura guardada. Devuelve `fallos` (algo se ha alterado o falta) y `ramas` (la cadena se abrió en dos: dos
    equipos expidieron sin conexión; no es una alteración, pero se avisa)."""
    from lxml import etree

    from .registros_aeat import huella as hu

    registros = {r["id"]: r for r in con.execute("SELECT * FROM registros_facturacion ORDER BY momento, id")}
    facturas = {f["id"]: f for f in con.execute("SELECT * FROM facturas_expedidas")}
    fallos: list[str] = []
    hijos: dict[str | None, list[str]] = {}
    for r in registros.values():
        f = facturas.get(r["factura_id"])
        nombre = f"Registro de {'anulación' if r['tipo'] == 'anulacion' else 'alta'} de la " \
                 f"{f['referencia'] if f else '(factura que falta)'}"
        hijos.setdefault(r["anterior_id"], []).append(r["id"])
        try:
            xml = etree.fromstring(r["xml"].encode("utf-8"),
                                   parser=etree.XMLParser(resolve_entities=False, no_network=True))
        except etree.XMLSyntaxError:
            fallos.append(f"{nombre}: su registro no se puede leer.")
            continue
        if hu.de_registro(xml) != r["huella"] or _texto(xml, "sf:Huella") != r["huella"]:
            fallos.append(f"{nombre}: la huella no corresponde a sus datos (alterado).")
        if f is None:
            fallos.append(f"{nombre}: falta la factura del registro.")
            continue
        sufijo = "" if r["tipo"] == "alta" else "Anulada"
        fecha = f"{f['fecha'][8:10]}-{f['fecha'][5:7]}-{f['fecha'][:4]}"
        if (_texto(xml, f"sf:IDFactura/sf:NumSerieFactura{sufijo}"),
                _texto(xml, f"sf:IDFactura/sf:FechaExpedicionFactura{sufijo}")) != (f["referencia"], fecha):
            fallos.append(f"{nombre}: el número o la fecha de la factura guardada no son los del registro (alterado).")
        if r["tipo"] == "alta" and (_texto(xml, "sf:CuotaTotal"), _texto(xml, "sf:ImporteTotal")) != (
                _importe(f["cuota_cent"]), _importe(f["total_factura_cent"])):
            fallos.append(f"{nombre}: los importes de la factura guardada no son los del registro (alterado).")
        if r["anterior_id"] is None:
            if _texto(xml, "sf:Encadenamiento/sf:PrimerRegistro") != "S":
                fallos.append(f"{nombre}: no dice cuál es su registro anterior.")
            continue
        anterior = registros.get(r["anterior_id"])
        if anterior is None:
            fallos.append(f"{nombre}: falta su registro anterior (se ha borrado o no ha llegado de otro equipo).")
            continue
        if r["huella_anterior"] != anterior["huella"] or \
                _texto(xml, "sf:Encadenamiento/sf:RegistroAnterior/sf:Huella") != anterior["huella"]:
            fallos.append(f"{nombre}: no enlaza con la huella de su registro anterior (alterado).")
    for f in facturas.values():
        if not any(r["factura_id"] == f["id"] and r["tipo"] == "alta" for r in registros.values()):
            fallos.append(f"La {f['referencia']} no tiene su registro de alta.")
    ramas = []
    for anterior, siguientes in hijos.items():
        if len(siguientes) > 1:
            refs = sorted(facturas[registros[s]["factura_id"]]["referencia"]
                          for s in siguientes if registros[s]["factura_id"] in facturas)
            desde = facturas.get(registros[anterior]["factura_id"])["referencia"] if anterior in registros else None
            ramas.append({"desde": desde or "el principio", "registros": refs})
    return {"registros": len(registros), "facturas": len(facturas), "fallos": fallos, "ramas": ramas,
            "bien": not fallos}


def repetidas(con) -> list[dict]:
    """Números que salen en más de una factura (dos equipos sin conexión): se conservan todas y se avisa."""
    salida = []
    for (ref,) in con.execute("SELECT referencia FROM facturas_expedidas GROUP BY referencia HAVING count(*) > 1"
                              " ORDER BY referencia"):
        filas = [dict(f) for f in con.execute("SELECT * FROM facturas_expedidas WHERE referencia = ? ORDER BY creado",
                                              (ref,))]
        for f in filas:
            datos = json.loads(f["datos"])
            f["cliente"] = datos["destinatario"].get("nombre", "")
            f["estado"] = _estado(con, f)
        salida.append({"referencia": ref, "facturas": filas})
    return salida


def avisos(con) -> list[str]:
    """Lo que hay que mirar de lo expedido (para Inicio y la pantalla de la cadena)."""
    from . import expedicion as ex

    textos = []
    for r in repetidas(con):
        pendientes = [f for f in r["facturas"] if f["estado"] != "anulada"]
        if len(pendientes) > 1:
            textos.append(f"La {r['referencia']} está expedida {len(pendientes)} veces (dos equipos sin conexión): "
                          "anula la que no se haya entregado y vuelve a expedirla.")
    for a in ex.atrasos(con):
        textos.append(f"En este equipo se expidió hasta la {ex.referencia(a['serie'], a['en_equipo'])} y esta base no "
                      f"la tiene: faltan {', '.join(a['faltan'])}. Sincroniza; si no vuelven, revísalo en el Registro "
                      "de facturación.")
    n = con.execute("SELECT count(*) FROM sync_avisos WHERE clase = 'inalterable' AND revisado IS NULL").fetchone()[0]
    if n:
        textos.append(f"Otro equipo ha intentado cambiar o borrar algo de lo expedido ({n} vez/veces): no se ha "
                      "aplicado. Míralo en Sincronización.")
    return textos


# --- Libro registro de facturas expedidas (Excel) ------------------------------------------------------------------

def libro_excel(con, anio: int, carpeta: Path | str) -> Path:
    from . import excel

    libro = excel.libro_nuevo()
    hoja = excel.hoja(libro, f"Expedidas {anio}", [
        "Número", "Fecha", "Clase", "Tipo", "Forma", "Rectifica", "Cliente", "NIF", "Expediente", "Base", "IVA",
        "Retención", "Suplidos", "Total factura", "Total a pagar", "Estado", "Huella", "Expidió"])
    for f in sorted(lista(con, anio), key=lambda x: (x["serie"], x["numero"], x["creado"])):
        datos = json.loads(f["datos"])
        rect = (datos.get("rectificada") or {}).get("referencia", "")
        alta = con.execute("SELECT huella FROM registros_facturacion WHERE factura_id = ? AND tipo = 'alta'",
                           (f["id"],)).fetchone()
        excel.anadir_fila(hoja, [
            f["referencia"], f["fecha"], "Rectificativa" if f["clase"] == "rectificativa" else "Factura",
            f["tipo_factura"], {"I": "Por diferencias", "S": "Por sustitución"}.get(f["tipo_rectificativa"] or "", ""),
            rect, f["cliente"], datos["destinatario"].get("nif", ""), f["expediente"], excel.euros(f["base_cent"]),
            excel.euros(f["cuota_cent"]), excel.euros(f["retencion_cent"]), excel.euros(f["suplidos_cent"]),
            excel.euros(f["total_factura_cent"]), excel.euros(f["total_pagar_cent"]), ESTADOS[f["estado"]],
            alta[0] if alta else "", f["usuario_id"] or ""])
    destino = Path(carpeta) / f"libro_facturas_expedidas_{anio}.xlsx"
    destino.parent.mkdir(parents=True, exist_ok=True)
    libro.save(destino)
    return destino
