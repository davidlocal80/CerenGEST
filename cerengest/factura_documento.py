"""El documento de una factura expedida (P23): el PDF original, las copias, el correo y las entregas.

El primer documento que se saca de una factura es su **original**; los siguientes, **copias**, marcadas como tales en
el propio documento. De cada uno queda anotado su SHA-256 (`facturas_documentos`). Todo sale de la foto guardada al
expedir, no de las fichas de hoy: volver a sacarlo da lo mismo que se expidió.

El correo es un borrador (.eml) que Outlook abre como mensaje nuevo, con el PDF original adjunto: nunca se envía solo.
Prepararlo anota la entrega; también se puede anotar a mano («entregada en mano»). Una factura entregada ya no se
anula: se rectifica.
"""

from __future__ import annotations

import hashlib
import json
from datetime import date
from decimal import Decimal
from email.message import EmailMessage
from email.utils import formatdate
from pathlib import Path

from .bd import ahora, nuevo_id, transaccion, usuario_actual
from .terceros import DatoInvalido

PLANTILLA = "factura.docx"
SUBCARPETA_EXPEDIENTE = "Facturas"              # la misma que usa Facturae (P14)
SUBCARPETA_EXPORTACIONES = "Facturas expedidas"  # si la factura no tiene expediente
MEDIOS = {"correo": "Por correo (borrador preparado en CerenGEST)", "otro": "En mano o por otro medio"}


def _factura(con, id_factura: str):
    f = con.execute("SELECT * FROM facturas_expedidas WHERE id = ?", (id_factura,)).fetchone()
    if f is None:
        raise DatoInvalido("No existe esa factura.")
    return f


def carpeta_de(con, f, carpeta_expedientes, carpeta_exportaciones) -> Path:
    from . import archivo

    if f["expediente_id"] and carpeta_expedientes:
        return archivo.carpeta_de(con, f["expediente_id"], carpeta_expedientes) / SUBCARPETA_EXPEDIENTE
    if not carpeta_exportaciones:
        raise DatoInvalido("Este equipo no tiene carpeta de exportaciones (Configuración → Este equipo).")
    return Path(carpeta_exportaciones) / SUBCARPETA_EXPORTACIONES


def _e(cent: int) -> str:
    from .documentos import euros

    return euros(Decimal(cent) / 100)


def _f(iso: str | None) -> str:
    return f"{iso[8:10]}/{iso[5:7]}/{iso[:4]}" if iso else ""


def datos_plantilla(con, f, *, copia: bool) -> dict:
    """Los huecos de `factura.docx` (y el estudio tal como era al expedir)."""
    from .documentos import fecha_larga

    d = json.loads(f["datos"])
    alta = con.execute("SELECT huella FROM registros_facturacion WHERE factura_id = ? AND tipo = 'alta'",
                       (f["id"],)).fetchone()
    desglose = d.get("desglose") or []
    exenta = bool(desglose) and all(x.get("exenta") for x in desglose)
    tipo = desglose[0]["tipo"] if desglose else "0"
    rectifica = ""
    diferencia = None
    lineas = [{"descripcion": l["descripcion"], "importe": _e(l["base_cent"])} for l in d.get("lineas") or []]
    if f["clase"] == "rectificativa":
        r = d["rectificada"]
        forma = ("por sustitución: estos son los importes tal como quedan" if d["forma"] == "S"
                 else "por diferencias: estos importes son lo que cambia")
        rectifica = (f"Rectifica la factura {r['referencia']} del {_f(r['fecha'])}. Causa: {d['causa']}. "
                     f"Motivo: {d['motivo']}. Rectificación {forma}.")
        if d["forma"] == "S":
            dif = d["diferencia"]
            diferencia = {"base": _e(dif["base_cent"]), "iva": _e(dif["cuota_cent"]),
                          "retencion": _e(-dif["retencion_cent"]) if dif["retencion_cent"] else "",
                          "total": _e(dif["total_cent"])}
        lineas = [{"descripcion": d["concepto"], "importe": _e(f["base_cent"])}]
    return {
        "titulo": "FACTURA RECTIFICATIVA" if f["clase"] == "rectificativa" else "FACTURA",
        "copia": copia, "numero": f["referencia"], "fecha": _f(f["fecha"]),
        "fecha_larga": fecha_larga(date.fromisoformat(f["fecha"])),
        "fecha_operacion": _f(d.get("fecha_operacion")),
        "expediente": (d.get("expediente") or {}).get("codigo", ""),
        "cliente": d["destinatario"], "concepto": d["concepto"], "desglose": len(lineas) > 1, "lineas": lineas,
        "rectifica": rectifica, "diferencia": diferencia,
        "base": _e(f["base_cent"]),
        "iva_texto": "IVA: operación exenta" if exenta else f"IVA {Decimal(tipo):g} %",
        "iva": _e(f["cuota_cent"]),
        "exenta": "Operación exenta del IVA (artículo 20 de la Ley 37/1992)." if exenta else "",
        "total_factura": _e(f["total_factura_cent"]),
        "retencion_pct": f"{Decimal(d.get('ret_pct') or 0):g} %", "retencion": _e(-f["retencion_cent"])
        if f["retencion_cent"] else "",
        "suplidos": _e(f["suplidos_cent"]) if f["suplidos_cent"] else "",
        # Una rectificativa que abona dice a favor de quién queda (en positivo), no «a pagar» en negativo.
        "total_pagar_texto": "TOTAL A FAVOR DEL CLIENTE" if f["total_pagar_cent"] < 0 else "TOTAL A PAGAR",
        "total_pagar": _e(abs(f["total_pagar_cent"])),
        "pagado": [{"fecha": _f(a["fecha"]), "importe": _e(-a["importe_cent"])} for a in d.get("anticipos") or []],
        "pendiente": _e(d.get("pendiente_cent") or 0),
        "vencimiento": _f(d.get("vencimiento")), "iban": d["emisor"].get("iban", "") if f["clase"] == "factura" else "",
        "notas": d.get("notas") or "", "huella": alta[0] if alta else "",
    }


def _contexto(con, f, copia: bool) -> dict:
    from .documentos import datos_estudio

    d = json.loads(f["datos"])
    estudio = {**datos_estudio(con), **{k: v for k, v in d["emisor"].items() if v}}
    return {"estudio": estudio, "factura": datos_plantilla(con, f, copia=copia)}


def documentos(con, id_factura: str) -> list:
    return con.execute("SELECT * FROM facturas_documentos WHERE factura_id = ? ORDER BY creado",
                       (id_factura,)).fetchall()


def original(con, id_factura: str):
    return con.execute("SELECT * FROM facturas_documentos WHERE factura_id = ? AND clase = 'original'",
                       (id_factura,)).fetchone()


def sacar(con, id_factura: str, carpeta_plantillas, carpeta_expedientes, carpeta_exportaciones, *, pdf: bool = True,
          usuario: str | None = None) -> Path:
    """Saca el documento de la factura: el original la primera vez; después, una copia marcada como tal. Lo anota
    con su SHA-256. Sin Word (pruebas), `pdf=False` deja el Word."""
    from . import documentos as docs
    from . import plantillas_ejemplo

    f = _factura(con, id_factura)
    if carpeta_plantillas is None:
        raise DatoInvalido("Este equipo no tiene carpeta de plantillas (Configuración → Este equipo).")
    plantilla = Path(carpeta_plantillas) / PLANTILLA
    if not plantilla.exists():
        plantillas_ejemplo.crear_si_faltan(carpeta_plantillas)
    copia = original(con, id_factura) is not None
    carpeta = carpeta_de(con, f, carpeta_expedientes, carpeta_exportaciones)
    nombre = f["referencia"] if not copia else f"{f['referencia']}_copia_{len(documentos(con, id_factura))}"
    if (carpeta / f"{nombre}.docx").exists() or (carpeta / f"{nombre}.pdf").exists():
        nombre += f"_{nuevo_id()[-6:]}"          # nunca se pisa un documento que ya está
    docx = docs.rellenar(plantilla, _contexto(con, f, copia), carpeta / f"{nombre}.docx")
    archivo = docs.a_pdf(docx) if pdf else docx
    huella = hashlib.sha256(archivo.read_bytes()).hexdigest()
    with transaccion(con):
        con.execute("INSERT INTO facturas_documentos (id, factura_id, clase, archivo, sha256, usuario_id, creado)"
                    " VALUES (?,?,?,?,?,?,?)", (nuevo_id(), id_factura, "copia" if copia else "original",
                                                archivo.name, huella, usuario or usuario_actual.get(), ahora()))
    return archivo


def ruta_documento(con, id_documento: str, carpeta_expedientes, carpeta_exportaciones) -> Path:
    """Dónde está un documento anotado, comprobado (nombre y carpeta, por si viene de otro equipo)."""
    from . import rutas

    d = con.execute("SELECT * FROM facturas_documentos WHERE id = ?", (id_documento,)).fetchone()
    if d is None:
        raise DatoInvalido("No existe ese documento.")
    f = _factura(con, d["factura_id"])
    carpeta = carpeta_de(con, f, carpeta_expedientes, carpeta_exportaciones)
    return rutas.dentro_de(carpeta, rutas.nombre_simple(d["archivo"], {".pdf", ".docx"}))


def sigue_igual(con, id_documento: str, carpeta_expedientes, carpeta_exportaciones) -> bool | None:
    """¿El archivo es el que se sacó? None si no está en este equipo."""
    d = con.execute("SELECT sha256 FROM facturas_documentos WHERE id = ?", (id_documento,)).fetchone()
    ruta = ruta_documento(con, id_documento, carpeta_expedientes, carpeta_exportaciones)
    if not ruta.exists():
        return None
    return hashlib.sha256(ruta.read_bytes()).hexdigest() == d["sha256"]


def marcar_entregada(con, id_factura: str, medio: str = "otro", nota: str | None = None,
                     usuario: str | None = None) -> None:
    _factura(con, id_factura)
    if medio not in MEDIOS:
        raise DatoInvalido("Medio de entrega desconocido.")
    from . import expedicion as ex

    if ex.anulada(con, id_factura):
        raise DatoInvalido("Esa factura está anulada.")
    with transaccion(con):
        con.execute("INSERT INTO facturas_entregas (id, factura_id, medio, nota, usuario_id, creado)"
                    " VALUES (?,?,?,?,?,?)", (nuevo_id(), id_factura, medio, (nota or "").strip() or None,
                                              usuario or usuario_actual.get(), ahora()))


def correo(con, id_factura: str, carpeta_expedientes, carpeta_exportaciones,
           usuario: str | None = None) -> tuple[str, bytes]:
    """Borrador de correo (.eml) con el PDF original adjunto; anota la entrega. No envía nada."""
    f = _factura(con, id_factura)
    o = original(con, id_factura)
    if o is None:
        raise DatoInvalido("Saca antes el documento de la factura: se adjunta el original.")
    ruta = ruta_documento(con, o["id"], carpeta_expedientes, carpeta_exportaciones)
    if not ruta.exists():
        raise DatoInvalido(f"El documento original ({o['archivo']}) no está en este equipo.")
    if hashlib.sha256(ruta.read_bytes()).hexdigest() != o["sha256"]:
        raise DatoInvalido(f"El documento {o['archivo']} no es el que se sacó al expedir (lo han cambiado): no se "
                           "adjunta. Saca una copia.")
    d = json.loads(f["datos"])
    meta = dict(con.execute("SELECT clave, valor FROM metadatos").fetchall())
    mensaje = EmailMessage()
    que = "Factura rectificativa" if f["clase"] == "rectificativa" else "Factura"
    mensaje["Subject"] = f"{que} {f['referencia']} · {d['emisor'].get('nombre', '')}"
    mensaje["To"] = d["destinatario"].get("email") or ""
    if meta.get("email"):
        mensaje["From"] = meta["email"]
    mensaje["Date"] = formatdate(localtime=True)
    mensaje["X-Unsent"] = "1"                 # Outlook lo abre como mensaje nuevo, sin enviar
    total = _e(f["total_pagar_cent"])
    mensaje.set_content(
        f"Buenos días:\n\nLe adjuntamos la {que.lower()} {f['referencia']} del {_f(f['fecha'])}, por un total a pagar "
        f"de {total}.\n\nUn saludo,\n{d['emisor'].get('nombre', '')}\n")
    tipo = "pdf" if ruta.suffix.lower() == ".pdf" else "vnd.openxmlformats-officedocument.wordprocessingml.document"
    mensaje.add_attachment(ruta.read_bytes(), maintype="application", subtype=tipo, filename=ruta.name)
    marcar_entregada(con, id_factura, "correo", None, usuario)
    return f"factura_{f['referencia']}.eml", bytes(mensaje)
