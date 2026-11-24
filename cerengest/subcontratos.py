"""Subcontratos y pedidos (P18): lo que el estudio encarga a un colaborador o proveedor dentro de un expediente.

Cada subcontrato tiene proveedor, concepto, importe (base, sin IVA), fecha y estado (propuesto, contratado, terminado
o anulado). Las facturas de ese proveedor apuntadas al expediente se ligan al subcontrato: al apuntar un gasto con
factura de ese proveedor y expediente se liga solo si hay un único subcontrato vivo (y se dice), y si no, desde el
expediente. Lo facturado es la base de esas facturas (cuentas de gasto, sin IVA); lo que queda, lo contratado menos lo
facturado. Si una factura hace pasar de lo contratado, se avisa (no se impide).

En el expediente se compara con el «externalizado» del presupuesto aceptado y se enseña qué parte de los honorarios
está subcontratada. Módulo `honorarios`, por expediente. Importes en céntimos.
"""

from __future__ import annotations

import json
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from .bd import ahora, id_fijo, nuevo_id, transaccion, usuario_actual
from .terceros import DatoInvalido

ESTADOS = {"propuesto": "Propuesto", "contratado": "Contratado", "terminado": "Terminado", "anulado": "Anulado"}
VIVOS = ("propuesto", "contratado")
CONTRATADOS = ("contratado", "terminado")
FORMAS_PAGO = ("A la entrega del trabajo", "50 % al encargo y 50 % a la entrega", "Por certificaciones mensuales",
               "Otra (ver nota)")
TIPOS_GASTO = ("gasto_factura",)


def _cent(x: Decimal) -> int:
    return int(x.quantize(Decimal(1), rounding=ROUND_HALF_UP))


def _importe(texto) -> int:
    from .contabilidad import a_centimos

    texto = str(texto or "").strip()
    if not texto:
        raise DatoInvalido("Escribe el importe (sin IVA).", campo="importe")
    try:
        cent = a_centimos(texto)
    except DatoInvalido as ex:
        raise DatoInvalido(str(ex), campo="importe") from ex
    if cent <= 0:
        raise DatoInvalido("El importe tiene que ser mayor que cero.", campo="importe")
    return cent


def _fecha(texto) -> str:
    texto = str(texto or "").strip() or date.today().isoformat()
    try:
        return date.fromisoformat(texto).isoformat()
    except ValueError as ex:
        raise DatoInvalido("Fecha no válida (AAAA-MM-DD).", campo="fecha") from ex


def obtener(con, id_sub: str):
    fila = con.execute("""SELECT s.*, t.nombre AS proveedor, t.nif AS proveedor_nif, e.codigo FROM subcontratos s
                          JOIN terceros t ON t.id = s.tercero_id JOIN expedientes e ON e.id = s.expediente_id
                          WHERE s.id = ?""", (id_sub or "",)).fetchone()
    if fila is None:
        raise DatoInvalido("Ese subcontrato no existe.")
    return fila


def _comprobar(con, id_expediente: str, tercero_id: str, concepto: str) -> str:
    if not con.execute("SELECT 1 FROM expedientes WHERE id = ?", (id_expediente or "",)).fetchone():
        raise DatoInvalido("No existe ese expediente.")
    if not con.execute("SELECT 1 FROM terceros WHERE id = ?", (tercero_id or "",)).fetchone():
        raise DatoInvalido("Elige el colaborador o proveedor.", campo="tercero_id")
    concepto = (concepto or "").strip()
    if not concepto:
        raise DatoInvalido("Escribe qué se le encarga.", campo="concepto")
    return concepto


def crear(con, id_expediente: str, tercero_id: str, concepto: str, importe, *, fecha=None, estado="propuesto",
          forma_pago: str | None = None, nota: str | None = None) -> str:
    concepto = _comprobar(con, id_expediente, tercero_id, concepto)
    if estado not in ESTADOS or estado == "anulado":
        raise DatoInvalido("Estado no válido.", campo="estado")
    id_s = nuevo_id()
    marca = ahora()
    with transaccion(con):
        con.execute("""INSERT INTO subcontratos (id, expediente_id, tercero_id, concepto, importe_cent, fecha, estado,
                           forma_pago, nota, usuario_id, creado, modificado)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    (id_s, id_expediente, tercero_id, concepto, _importe(importe), _fecha(fecha), estado,
                     (forma_pago or "").strip() or None, (nota or "").strip() or None, usuario_actual.get(), marca,
                     marca))
    return id_s


def guardar(con, id_sub: str, *, tercero_id: str, concepto: str, importe, fecha=None, forma_pago=None,
            nota=None) -> None:
    s = obtener(con, id_sub)
    if s["estado"] == "anulado":
        raise DatoInvalido("Ese subcontrato está anulado.")
    concepto = _comprobar(con, s["expediente_id"], tercero_id, concepto)
    if tercero_id != s["tercero_id"] and con.execute("SELECT 1 FROM subcontrato_gastos WHERE subcontrato_id = ?",
                                                     (id_sub,)).fetchone():
        raise DatoInvalido("Ya tiene facturas ligadas: no se cambia de proveedor.", campo="tercero_id")
    with transaccion(con):
        con.execute("""UPDATE subcontratos SET tercero_id = ?, concepto = ?, importe_cent = ?, fecha = ?, forma_pago = ?,
                           nota = ?, modificado = ? WHERE id = ?""",
                    (tercero_id, concepto, _importe(importe), _fecha(fecha), (forma_pago or "").strip() or None,
                     (nota or "").strip() or None, ahora(), id_sub))


def cambiar_estado(con, id_sub: str, estado: str) -> None:
    if estado not in ESTADOS:
        raise DatoInvalido("Estado no válido.")
    s = obtener(con, id_sub)
    if s["estado"] == "anulado" and estado != "propuesto":
        raise DatoInvalido("Un subcontrato anulado solo se puede recuperar como propuesto.")
    if estado == "anulado" and con.execute("SELECT 1 FROM subcontrato_gastos WHERE subcontrato_id = ?",
                                           (id_sub,)).fetchone():
        raise DatoInvalido("Tiene facturas ligadas: desliga antes las facturas para anularlo.")
    with transaccion(con):
        con.execute("UPDATE subcontratos SET estado = ?, modificado = ? WHERE id = ? AND estado <> ?",
                    (estado, ahora(), id_sub, estado))


# --- Facturas del proveedor ---------------------------------------------------------------------------------------------

def _base_gasto(con, id_op: str) -> int:
    """Base del gasto: lo que va a las cuentas de gasto (6), sin el IVA."""
    return con.execute("""SELECT COALESCE(SUM(ap.debe_cent - ap.haber_cent), 0) FROM apuntes ap
                          JOIN operaciones o ON o.asiento_id = ap.asiento_id
                          WHERE o.id = ? AND ap.cuenta LIKE '6%'""", (id_op,)).fetchone()[0]


def facturas(con, id_sub: str) -> list[dict]:
    return [{**dict(f), "base": _base_gasto(con, f["operacion_id"])} for f in con.execute(
        """SELECT g.id AS ligado, g.operacion_id, o.fecha, o.referencia, o.concepto, o.importe_cent
           FROM subcontrato_gastos g JOIN operaciones o ON o.id = g.operacion_id
           WHERE g.subcontrato_id = ? AND o.estado = 'activa' ORDER BY o.fecha""", (id_sub,))]


def facturado(con, id_sub: str) -> int:
    return sum(f["base"] for f in facturas(con, id_sub))


def candidatas(con, id_sub: str):
    """Gastos con factura de ese proveedor y expediente que aún no están ligados a ningún subcontrato."""
    s = obtener(con, id_sub)
    return con.execute(f"""SELECT o.id, o.fecha, o.referencia, o.concepto, o.importe_cent FROM operaciones o
                           WHERE o.tipo IN ({', '.join('?' for _ in TIPOS_GASTO)}) AND o.estado = 'activa'
                             AND o.tercero_id = ? AND o.expediente_id = ?
                             AND o.id NOT IN (SELECT operacion_id FROM subcontrato_gastos) ORDER BY o.fecha""",
                       [*TIPOS_GASTO, s["tercero_id"], s["expediente_id"]]).fetchall()


def ligar(con, id_sub: str, id_op: str) -> list[str]:
    """Liga una factura del proveedor al subcontrato. Devuelve el aviso si con ella se pasa de lo contratado."""
    s = obtener(con, id_sub)
    if s["estado"] == "anulado":
        raise DatoInvalido("Ese subcontrato está anulado.")
    o = con.execute("SELECT * FROM operaciones WHERE id = ?", (id_op or "",)).fetchone()
    if o is None or o["estado"] != "activa" or o["tipo"] not in TIPOS_GASTO:
        raise DatoInvalido("Esa factura no existe o está deshecha.")
    if o["tercero_id"] != s["tercero_id"] or o["expediente_id"] != s["expediente_id"]:
        raise DatoInvalido("Esa factura es de otro proveedor o de otro expediente.")
    if con.execute("SELECT 1 FROM subcontrato_gastos WHERE operacion_id = ?", (id_op,)).fetchone():
        raise DatoInvalido("Esa factura ya está ligada a un subcontrato.")
    with transaccion(con):
        # Id fijo por factura (una factura va, como mucho, a un subcontrato): si dos equipos la ligan sin conexión,
        # al sincronizar queda una sola fila (gana la última) en vez de dos que chocan con la restricción.
        con.execute("INSERT INTO subcontrato_gastos (id, subcontrato_id, operacion_id, usuario_id, creado)"
                    " VALUES (?, ?, ?, ?, ?)", (id_fijo("subcontrato_gasto", id_op), id_sub, id_op,
                                                usuario_actual.get(), ahora()))
    return avisos(con, id_sub)


def desligar(con, id_ligado: str) -> None:
    with transaccion(con):
        con.execute("DELETE FROM subcontrato_gastos WHERE id = ?", (id_ligado,))


def avisos(con, id_sub: str) -> list[str]:
    s = obtener(con, id_sub)
    total = facturado(con, id_sub)
    if s["estado"] in CONTRATADOS and total > s["importe_cent"]:
        from .documentos import euros

        return [f"Las facturas de {s['proveedor']} en «{s['concepto']}» suman {euros(Decimal(total) / 100)} (base), "
                f"más de lo contratado ({euros(Decimal(s['importe_cent']) / 100)})."]
    return []


def al_apuntar(con, id_op: str) -> list[str]:
    """Tras apuntar un gasto: si es una factura de un proveedor con un único subcontrato vivo en ese expediente, se
    liga sola y se dice; con varios, se recuerda que se puede ligar desde el expediente. Devuelve los mensajes."""
    o = con.execute("SELECT tipo, tercero_id, expediente_id FROM operaciones WHERE id = ?", (id_op or "",)).fetchone()
    if o is None or o["tipo"] not in TIPOS_GASTO or not o["tercero_id"] or not o["expediente_id"]:
        return []
    vivos = con.execute(f"""SELECT id, concepto FROM subcontratos WHERE tercero_id = ? AND expediente_id = ?
                            AND estado IN ('propuesto', 'contratado', 'terminado')""",
                        (o["tercero_id"], o["expediente_id"])).fetchall()
    if not vivos:
        return []
    if len(vivos) > 1:
        return ["Este proveedor tiene varios subcontratos en el expediente: liga la factura al suyo desde el "
                "expediente («Presupuestos y facturación»)."]
    mensajes = [f"Factura ligada al subcontrato «{vivos[0]['concepto']}» (se desliga desde el expediente)."]
    return mensajes + ligar(con, vivos[0]["id"], id_op)


# --- Por expediente -----------------------------------------------------------------------------------------------------

def de_expediente(con, id_expediente: str) -> dict:
    """Subcontratos del expediente con lo contratado, lo facturado y lo que queda, y la comparación con el
    presupuesto aceptado (externalizado y % de los honorarios)."""
    filas = []
    for s in con.execute("""SELECT s.*, t.nombre AS proveedor FROM subcontratos s JOIN terceros t ON t.id = s.tercero_id
                            WHERE s.expediente_id = ? ORDER BY s.estado = 'anulado', s.fecha, s.creado""",
                         (id_expediente,)):
        fact = facturado(con, s["id"])
        filas.append({"s": s, "facturado": fact, "queda": s["importe_cent"] - fact if s["estado"] in CONTRATADOS else None,
                      "pasado": s["estado"] in CONTRATADOS and fact > s["importe_cent"], "facturas": facturas(con, s["id"]),
                      "candidatas": candidatas(con, s["id"]) if s["estado"] != "anulado" else []})
    contratado = sum(f["s"]["importe_cent"] for f in filas if f["s"]["estado"] in CONTRATADOS)
    externalizado, honorarios = None, None
    p = con.execute("SELECT entrada, resultado FROM presupuestos WHERE expediente_id = ? AND estado = 'aceptado'"
                    " ORDER BY version DESC LIMIT 1", (id_expediente,)).fetchone()
    if p is not None:
        entrada, resultado = json.loads(p["entrada"]), json.loads(p["resultado"])
        if entrada.get("externalizado") not in (None, "", 0, "0"):
            externalizado = _cent(Decimal(str(entrada["externalizado"])) * 100)
        if resultado.get("base"):
            honorarios = _cent(Decimal(str(resultado["base"])) * 100)
    pct = None
    if honorarios:
        pct = (Decimal(contratado) * 100 / Decimal(honorarios)).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)
    return {"filas": filas, "contratado": contratado, "facturado": sum(f["facturado"] for f in filas),
            "externalizado": externalizado, "honorarios": honorarios, "pct_honorarios": pct}


def fijar_documento(con, id_sub: str, id_documento: str | None) -> None:
    """La última hoja de pedido generada para el subcontrato."""
    with transaccion(con):
        con.execute("UPDATE subcontratos SET documento_id = ?, modificado = ? WHERE id = ?",
                    (id_documento, ahora(), id_sub))


def datos_plantilla(s) -> dict:
    """Huecos de la hoja de pedido («pedido.*» en la plantilla Word)."""
    from .documentos import euros

    return {"concepto": s["concepto"], "importe": euros(Decimal(s["importe_cent"]) / 100),
            "fecha": date.fromisoformat(s["fecha"]).strftime("%d/%m/%Y"), "forma_pago": s["forma_pago"] or "",
            "nota": s["nota"] or "", "estado": ESTADOS[s["estado"]],
            "colaborador": {"nombre": s["proveedor"], "nif": s["proveedor_nif"] or ""}}
