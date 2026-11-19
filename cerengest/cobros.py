"""Vencimientos, deuda de clientes por antigüedad, reclamaciones de cobro y lo que queda por facturar (P10).

- Cada factura emitida guarda su vencimiento (`datos.vencimiento`): el escrito o la fecha más los días de pago del
  cliente (30 si no tiene). Las apuntadas antes de P10 vencen a los 30 días.
- La deuda por antigüedad sale de lo pendiente de cada factura y se compara con el saldo de la cuenta de clientes
  (430): lo que no viene de una factura (saldos iniciales, asientos manuales) se enseña aparte.
- Una reclamación se prepara como un borrador de correo (.eml, que Outlook abre como mensaje nuevo): nunca se envía
  sola. Cuando exista P8 se podrá crear el borrador directamente en Outlook.
"""

from __future__ import annotations

import json
from datetime import date, timedelta
from email.message import EmailMessage
from email.utils import formatdate

from . import operaciones as op
from .bd import ahora, nuevo_id, transaccion, usuario_actual
from .terceros import DatoInvalido

DIAS_PAGO = 30
TRAMOS = [("sin_vencer", "Sin vencer"), ("1_30", "1 a 30 días"), ("31_60", "31 a 60 días"),
          ("61_90", "61 a 90 días"), ("mas_90", "Más de 90 días")]
NIVELES = {1: "Primera reclamación", 2: "Segunda reclamación", 3: "Tercera reclamación"}
PLANTILLAS = {
    1: ("Factura {factura} pendiente de pago",
        "Buenos días:\n\nLes recordamos que la factura {factura}, de {fecha_factura}, por {importe} €, venció el "
        "{vencimiento} y aún figura como pendiente de pago.\n\nSi ya la han pagado, les rogamos que nos envíen el "
        "justificante y disculpen este aviso. Si no, pueden hacer la transferencia a la cuenta {iban}.\n\n"
        "Un saludo,\n{estudio}"),
    2: ("Segundo aviso: factura {factura} pendiente de pago",
        "Buenos días:\n\nNo nos consta el pago de la factura {factura}, de {fecha_factura}, por {importe} €, vencida "
        "hace {dias} días. Les agradeceríamos que la abonaran a la mayor brevedad en la cuenta {iban} o que se "
        "pusieran en contacto con nosotros si hay alguna incidencia.\n\nUn saludo,\n{estudio}"),
    3: ("Último aviso: factura {factura} pendiente de pago",
        "Buenos días:\n\nA pesar de nuestros avisos anteriores, la factura {factura}, de {fecha_factura}, por "
        "{importe} €, sigue pendiente de pago {dias} días después de su vencimiento. Les rogamos que la abonen en un "
        "plazo de diez días en la cuenta {iban}; en otro caso, nos veremos obligados a iniciar las acciones "
        "oportunas para su cobro.\n\nUn saludo,\n{estudio}"),
}
HUECOS = ("cliente", "factura", "fecha_factura", "vencimiento", "importe", "dias", "estudio", "iban")


# --- Vencimientos -----------------------------------------------------------------------------------------------------

def dias_pago(con, id_tercero: str | None) -> int:
    fila = con.execute("SELECT dias_pago FROM terceros WHERE id = ?", (id_tercero or "",)).fetchone()
    return fila["dias_pago"] if fila and fila["dias_pago"] is not None else DIAS_PAGO


def vencimiento_por_defecto(con, fecha: str, id_tercero: str | None) -> str:
    return (date.fromisoformat(fecha) + timedelta(days=dias_pago(con, id_tercero))).isoformat()


def vencimiento(fila) -> str:
    """Vencimiento de una factura emitida (las de antes de P10: a los 30 días)."""
    datos = json.loads(fila["datos"] or "{}")
    return datos.get("vencimiento") or (date.fromisoformat(fila["fecha"]) + timedelta(days=DIAS_PAGO)).isoformat()


def _tramo(dias_vencida: int) -> str:
    if dias_vencida <= 0:
        return "sin_vencer"
    if dias_vencida <= 30:
        return "1_30"
    if dias_vencida <= 60:
        return "31_60"
    return "61_90" if dias_vencida <= 90 else "mas_90"


def pendientes_con_vencimiento(con, hoy: date | None = None) -> list[dict]:
    """Facturas pendientes de cobro con su vencimiento, días vencida, tramo y reclamaciones hechas."""
    hoy = hoy or date.today()
    lista = []
    for f, pendiente in op.pendientes(con, "factura_emitida"):
        vence = vencimiento(f)
        dias = (hoy - date.fromisoformat(vence)).days
        reclamaciones = con.execute("SELECT * FROM reclamaciones WHERE operacion_id = ? ORDER BY fecha, creado",
                                    (f["id"],)).fetchall()
        lista.append({"factura": f, "pendiente": pendiente, "vencimiento": vence, "dias": dias, "tramo": _tramo(dias),
                      "reclamaciones": reclamaciones, "siguiente_nivel": min(len(reclamaciones) + 1, 3)})
    return lista


def deuda(con, hoy: date | None = None) -> dict:
    """Lo pendiente de cobro por cliente y por antigüedad, y su cuadre con el saldo de la cuenta 430."""
    pendientes = pendientes_con_vencimiento(con, hoy)
    clientes: dict = {}
    totales = dict.fromkeys((k for k, _ in TRAMOS), 0)
    for p in pendientes:
        f = p["factura"]
        c = clientes.setdefault(f["tercero_id"], {"tercero_id": f["tercero_id"], "nombre": f["tercero"] or "Sin cliente",
                                                 "tramos": dict.fromkeys(totales, 0), "total": 0, "facturas": []})
        c["tramos"][p["tramo"]] += p["pendiente"]
        c["total"] += p["pendiente"]
        c["facturas"].append(p)
        totales[p["tramo"]] += p["pendiente"]
    total = sum(totales.values())
    a_favor = [dict(f) for f in con.execute(
        """SELECT ap.tercero_id, t.nombre, SUM(ap.debe_cent - ap.haber_cent) AS saldo FROM apuntes ap
           LEFT JOIN terceros t ON t.id = ap.tercero_id WHERE ap.cuenta LIKE '430%'
           GROUP BY ap.tercero_id HAVING saldo < 0 ORDER BY t.nombre""")]
    saldo_430 = con.execute("SELECT COALESCE(SUM(debe_cent - haber_cent), 0) FROM apuntes WHERE cuenta LIKE '430%'"
                            ).fetchone()[0]
    suma_a_favor = sum(x["saldo"] for x in a_favor)
    return {"clientes": sorted(clientes.values(), key=lambda c: -c["total"]), "tramos": totales, "total": total,
            "vencido": total - totales["sin_vencer"], "a_favor": a_favor, "saldo_430": saldo_430,
            "otros": saldo_430 - total - suma_a_favor}


# --- Reclamaciones ----------------------------------------------------------------------------------------------------

def plantilla(con, nivel: int) -> tuple[str, str]:
    fila = con.execute("SELECT asunto, cuerpo FROM reclamacion_plantillas WHERE nivel = ?", (str(nivel),)).fetchone()
    return (fila["asunto"], fila["cuerpo"]) if fila else PLANTILLAS[nivel]


def guardar_plantilla(con, nivel: int, asunto: str, cuerpo: str) -> None:
    nivel = int(nivel)
    if nivel not in NIVELES:
        raise DatoInvalido("Nivel de reclamación desconocido.")
    asunto, cuerpo = (asunto or "").strip(), (cuerpo or "").strip()
    if not asunto or not cuerpo:
        raise DatoInvalido("La plantilla necesita asunto y texto.")
    try:
        (asunto + cuerpo).format(**dict.fromkeys(HUECOS, ""))
    except (KeyError, IndexError, ValueError) as exc:
        raise DatoInvalido("La plantilla tiene un hueco desconocido o una llave suelta. Huecos: "
                           + ", ".join("{" + h + "}" for h in HUECOS) + ".") from exc
    with transaccion(con):
        con.execute("INSERT INTO reclamacion_plantillas (nivel, asunto, cuerpo, modificado) VALUES (?,?,?,?)"
                    " ON CONFLICT (nivel) DO UPDATE SET asunto = excluded.asunto, cuerpo = excluded.cuerpo,"
                    " modificado = excluded.modificado", (str(nivel), asunto, cuerpo, ahora()))


def _fecha_es(iso: str) -> str:
    return f"{iso[8:10]}/{iso[5:7]}/{iso[:4]}"


def preparar_reclamacion(con, id_factura: str, nivel: int | None = None, nota: str | None = None,
                         hoy: date | None = None) -> tuple[str, str, bytes]:
    """Anota la reclamación y devuelve (id, nombre del archivo, borrador .eml). No envía nada."""
    hoy = hoy or date.today()
    p = next((x for x in pendientes_con_vencimiento(con, hoy) if x["factura"]["id"] == id_factura), None)
    if p is None:
        raise DatoInvalido("Esa factura no está pendiente de cobro.")
    if p["dias"] <= 0:
        raise DatoInvalido("Esa factura aún no ha vencido.")
    nivel = int(nivel or p["siguiente_nivel"])
    if nivel not in NIVELES:
        raise DatoInvalido("Nivel de reclamación desconocido.")
    f = p["factura"]
    t = con.execute("SELECT * FROM terceros WHERE id = ?", (f["tercero_id"] or "",)).fetchone()
    meta = dict(con.execute("SELECT clave, valor FROM metadatos").fetchall())
    valores = {"cliente": t["nombre"] if t else "", "factura": f["referencia"], "fecha_factura": _fecha_es(f["fecha"]),
               "vencimiento": _fecha_es(p["vencimiento"]), "importe": op._eur(p["pendiente"]), "dias": str(p["dias"]),
               "estudio": meta.get("nombre") or "", "iban": meta.get("iban") or ""}
    asunto, cuerpo = plantilla(con, nivel)
    correo = EmailMessage()
    correo["Subject"] = asunto.format(**valores)
    correo["To"] = (t["email"] if t and t["email"] else "")
    if meta.get("email"):
        correo["From"] = meta["email"]
    correo["Date"] = formatdate(localtime=True)
    correo["X-Unsent"] = "1"                 # Outlook lo abre como mensaje nuevo, sin enviar
    correo.set_content(cuerpo.format(**valores))
    id_r = nuevo_id()
    with transaccion(con):
        con.execute("INSERT INTO reclamaciones (id, operacion_id, fecha, nivel, nota, usuario_id, creado)"
                    " VALUES (?,?,?,?,?,?,?)", (id_r, f["id"], hoy.isoformat(), nivel, (nota or "").strip() or None,
                                                usuario_actual.get(), ahora()))
    return id_r, f"reclamacion_{f['referencia']}_{nivel}.eml", bytes(correo)


def historial(con, id_tercero: str) -> list:
    return con.execute(
        """SELECT r.*, o.referencia, o.importe_cent FROM reclamaciones r JOIN operaciones o ON o.id = r.operacion_id
           WHERE o.tercero_id = ? ORDER BY r.fecha DESC, r.creado DESC, r.nivel DESC""", (id_tercero,)).fetchall()


# --- Por facturar -----------------------------------------------------------------------------------------------------

def por_facturar(con, hoy: date | None = None) -> dict:
    """Hitos cuya fecha prevista ya ha llegado, proformas emitidas sin factura y anticipos cobrados sin factura.

    Desde P9, también los hitos ligados a un paso del encargo que ya está hecho."""
    from . import facturas, hitos, proformas, seguimiento

    hoy = hoy or date.today()
    esperados = hitos.cobros_esperados(con, hoy)
    llegados = [linea for m in esperados["meses"] for linea in m["lineas"]
                if linea["fecha"] and linea["fecha"] <= hoy.isoformat() and not linea["estimada"]]
    pend_proformas = proformas.pendientes(con)
    anticipos = facturas.anticipos_sin_proforma(con)
    por_paso = [h for h in seguimiento.hitos_por_facturar(con) if h["id"] not in {x["id"] for x in llegados}]
    return {"hitos": llegados, "hitos_paso": por_paso, "proformas": pend_proformas, "anticipos": anticipos,
            "n": len(llegados) + len(por_paso) + len(pend_proformas) + len(anticipos)}
