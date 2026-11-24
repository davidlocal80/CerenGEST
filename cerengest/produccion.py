"""Producción del mes (P18): cuánto se ha hecho de verdad de cada encargo, frente a lo facturado y lo cobrado.

Cada mes se anota el avance de cada hito del estudio (los hitos del presupuesto aceptado que dependen del estudio)
en tanto por ciento, acumulado. Lo producido en el mes es:

    honorarios del hito × (avance del mes − avance anterior)

La propuesta de partida para un hito es horas apuntadas hasta el final del mes ÷ horas previstas del hito, con tope
del 100 %, repartiendo las horas del expediente entre sus hitos por orden (como la planificación). **Nunca se guarda
sola:** la escribe una persona.

Con lo producido y lo facturado acumulados de cada expediente sale la **obra en curso** (producido y aún no facturado)
o lo **facturado por adelantado** (facturado y aún no producido). Es información de gestión: no genera asientos. Al
cierre del ejercicio se enseña como dato para la asesoría. Importes en céntimos y porcentajes con `Decimal`.
"""

from __future__ import annotations

import calendar
from datetime import date
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

from .bd import ahora, id_fijo, transaccion, usuario_actual
from .terceros import DatoInvalido

CERO = Decimal(0)
CIEN = Decimal(100)


def _d(x) -> Decimal:
    return Decimal(str(x or 0))


def _limpio(x: Decimal) -> Decimal:
    """Sin ceros de sobra y sin notación científica: 70.00 → 70, 35.50 → 35.5 (no «7E+1»)."""
    return Decimal(format(x.normalize(), "f"))


def _cent(x: Decimal) -> int:
    return int(x.quantize(Decimal(1), rounding=ROUND_HALF_UP))


def _mes(texto: str) -> str:
    try:
        anio, mes = (int(x) for x in (texto or "").split("-"))
        date(anio, mes, 1)
    except ValueError as ex:
        raise DatoInvalido("Mes no válido (AAAA-MM).", campo="mes") from ex
    return f"{anio:04d}-{mes:02d}"


def fin_de_mes(mes: str) -> str:
    anio, m = (int(x) for x in mes.split("-"))
    return date(anio, m, calendar.monthrange(anio, m)[1]).isoformat()


def mes_anterior(mes: str) -> str:
    anio, m = (int(x) for x in mes.split("-"))
    return f"{anio - 1:04d}-12" if m == 1 else f"{anio:04d}-{m - 1:02d}"


def meses(desde: str, hasta: str) -> list[str]:
    lista, m = [], _mes(desde)
    hasta = _mes(hasta)
    while m <= hasta:
        lista.append(m)
        anio, n = (int(x) for x in m.split("-"))
        m = f"{anio + 1:04d}-01" if n == 12 else f"{anio:04d}-{n + 1:02d}"
    return lista


def leer_pct(texto) -> Decimal:
    """«35», «35,5» o «35.5» → Decimal entre 0 y 100."""
    try:
        valor = Decimal(str(texto).strip().replace("%", "").replace(",", "."))
    except (InvalidOperation, ValueError) as ex:
        raise DatoInvalido("Escribe el avance como un número entre 0 y 100.", campo="pct") from ex
    if not CERO <= valor <= CIEN:
        raise DatoInvalido("El avance va de 0 a 100.", campo="pct")
    return _limpio(valor.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


# --- Hitos y avances ----------------------------------------------------------------------------------------------------

def hitos(con, filtro: str = "", params=(), *, expediente: str | None = None):
    """Hitos del estudio de los encargos en curso (o de un expediente): los que se producen."""
    sql = """SELECT h.*, e.codigo, e.titulo FROM hitos_facturacion h JOIN expedientes e ON e.id = h.expediente_id
             JOIN presupuestos p ON p.id = h.presupuesto_id
             WHERE h.estado <> 'anulado' AND h.depende_estudio = 1 AND p.estado = 'aceptado'"""
    valores: list = []
    if expediente:
        sql += " AND h.expediente_id = ?"
        valores.append(expediente)
    else:
        sql += " AND e.estado = 'encargo'"
    return con.execute(sql + filtro + " ORDER BY e.codigo DESC, h.orden", [*valores, *params]).fetchall()


def avance(con, id_hito: str, mes: str) -> Decimal:
    """Avance acumulado del hito al final de `mes` (el último anotado hasta ese mes; 0 si ninguno)."""
    fila = con.execute("SELECT pct_avance FROM produccion WHERE hito_id = ? AND mes <= ? ORDER BY mes DESC LIMIT 1",
                       (id_hito, mes)).fetchone()
    return Decimal(fila[0]) if fila else CERO


def anotado(con, id_hito: str, mes: str):
    return con.execute("SELECT * FROM produccion WHERE hito_id = ? AND mes = ?", (id_hito, mes)).fetchone()


def propuesta(con, id_expediente: str, mes: str) -> dict[str, Decimal]:
    """{hito: % propuesto} con las horas apuntadas hasta el final del mes repartidas entre los hitos con horas, por
    orden. Los hitos sin horas previstas no tienen propuesta."""
    apuntadas = _d(con.execute("SELECT COALESCE(SUM(horas), 0) FROM partes_horas WHERE expediente_id = ? AND fecha <= ?",
                               (id_expediente, fin_de_mes(mes))).fetchone()[0])
    salida = {}
    for h in con.execute("SELECT id, horas, depende_estudio FROM hitos_facturacion WHERE expediente_id = ?"
                         " AND estado <> 'anulado' ORDER BY orden", (id_expediente,)):
        previstas = _d(h["horas"])
        if not previstas:
            continue
        gastadas = min(previstas, apuntadas)
        apuntadas -= gastadas
        if h["depende_estudio"]:
            salida[h["id"]] = _limpio((gastadas * CIEN / previstas).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))
    return salida


def anotar(con, id_hito: str, mes: str, pct, nota: str | None = None) -> None:
    """Guarda el avance acumulado del hito al final del mes. Una fila por hito y mes (id fijo: dos equipos que anoten
    el mismo mes no la duplican; gana la última)."""
    mes = _mes(mes)
    h = con.execute("SELECT expediente_id, depende_estudio, estado FROM hitos_facturacion WHERE id = ?",
                    (id_hito or "",)).fetchone()
    if h is None or h["estado"] == "anulado" or not h["depende_estudio"]:
        raise DatoInvalido("Ese hito no es del estudio.")
    valor = leer_pct(pct)
    previo = avance(con, id_hito, mes_anterior(mes))
    if valor < previo:
        raise DatoInvalido(f"El avance es acumulado: no puede bajar del {previo} % del mes anterior.", campo="pct")
    # Tampoco puede pasar del que ya tenga anotado un mes posterior: ese mes quedaría con producción negativa.
    siguiente = con.execute("SELECT mes, pct_avance FROM produccion WHERE hito_id = ? AND mes > ? ORDER BY mes LIMIT 1",
                            (id_hito, mes)).fetchone()
    if siguiente is not None and valor > Decimal(siguiente["pct_avance"]):
        raise DatoInvalido(f"El avance es acumulado: no puede pasar del {siguiente['pct_avance']} % que ya tiene "
                           f"anotado {siguiente['mes']}.", campo="pct")
    id_p = id_fijo("produccion", id_hito, mes)
    with transaccion(con):
        con.execute("""INSERT INTO produccion (id, expediente_id, hito_id, mes, pct_avance, nota, usuario_id, creado)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                       ON CONFLICT(id) DO UPDATE SET pct_avance = excluded.pct_avance, nota = excluded.nota,
                           usuario_id = excluded.usuario_id, creado = excluded.creado
                       WHERE pct_avance <> excluded.pct_avance OR COALESCE(nota, '') <> COALESCE(excluded.nota, '')""",
                    (id_p, h["expediente_id"], id_hito, mes, str(valor), (nota or "").strip() or None,
                     usuario_actual.get(), ahora()))


def quitar(con, id_hito: str, mes: str) -> None:
    """Quita lo anotado ese mes (vuelve a valer el del mes anterior)."""
    with transaccion(con):
        con.execute("DELETE FROM produccion WHERE hito_id = ? AND mes = ?", (id_hito, _mes(mes)))


def del_mes(con, mes: str, filtro: str = "", params=()) -> list[dict]:
    """La pantalla: por cada hito del estudio en curso, el avance anterior, lo anotado este mes y la propuesta."""
    mes = _mes(mes)
    filas, propuestas = [], {}
    for h in hitos(con, filtro, params):
        if h["expediente_id"] not in propuestas:
            propuestas[h["expediente_id"]] = propuesta(con, h["expediente_id"], mes)
        anterior = avance(con, h["id"], mes_anterior(mes))
        fila = anotado(con, h["id"], mes)
        actual = Decimal(fila["pct_avance"]) if fila else None
        filas.append({"hito": h, "anterior": anterior, "actual": actual, "nota": fila["nota"] if fila else "",
                      "propuesta": propuestas[h["expediente_id"]].get(h["id"]),
                      "producido": _cent(_d(h["importe_cent"]) * ((actual if actual is not None else anterior)
                                                                  - anterior) / CIEN)})
    return filas


# --- Informe ------------------------------------------------------------------------------------------------------------

def producido(con, id_expediente: str, desde: str, hasta: str) -> int:
    """Céntimos producidos en el expediente entre esos meses (ambos incluidos)."""
    total = CERO
    for h in con.execute("SELECT id, importe_cent FROM hitos_facturacion WHERE expediente_id = ?"
                         " AND depende_estudio = 1 AND estado <> 'anulado'", (id_expediente,)):
        total += _d(h["importe_cent"]) * (avance(con, h["id"], hasta) - avance(con, h["id"], mes_anterior(desde))) / CIEN
    return _cent(total)


def _facturado(con, id_expediente: str, hasta_dia: str, desde_dia: str = "0000-00-00") -> int:
    """Base facturada (cuenta 705) al expediente entre esos días: lo mismo que la rentabilidad y su ficha."""
    return con.execute("""SELECT COALESCE(SUM(ap.haber_cent - ap.debe_cent), 0) FROM apuntes ap
                          JOIN asientos a ON a.id = ap.asiento_id
                          WHERE ap.expediente_id = ? AND ap.cuenta LIKE '705%' AND a.fecha BETWEEN ? AND ?""",
                       (id_expediente, desde_dia, hasta_dia)).fetchone()[0]


def _cobrado(con, id_expediente: str, desde_dia: str, hasta_dia: str) -> int:
    """Lo cobrado (con IVA) de las facturas emitidas del expediente entre esos días."""
    return con.execute("""SELECT COALESCE(SUM(c.importe_cent), 0) FROM operaciones c
                          JOIN operaciones f ON f.id = c.vinculo_id
                          WHERE c.tipo = 'cobro' AND c.estado = 'activa' AND f.estado = 'activa'
                            AND f.expediente_id = ? AND c.fecha BETWEEN ? AND ?""",
                       (id_expediente, desde_dia, hasta_dia)).fetchone()[0]


def _coste_horas(con, id_expediente: str, desde_dia: str, hasta_dia: str, costes) -> tuple[int, bool]:
    total, sin_coste = 0, False
    for p in con.execute("""SELECT persona_id, CAST(substr(fecha, 1, 4) AS INTEGER) AS anio, SUM(horas) AS horas
                            FROM partes_horas WHERE expediente_id = ? AND fecha BETWEEN ? AND ?
                            GROUP BY persona_id, anio""", (id_expediente, desde_dia, hasta_dia)):
        coste = costes.persona(p["persona_id"], p["anio"])
        if coste is None:
            sin_coste = True
        else:
            total += _cent(_d(p["horas"]) * coste)
    return total, sin_coste


def informe(con, desde: str, hasta: str, filtro: str = "", params=()) -> dict:
    """Por expediente con hitos del estudio: producido, facturado, cobrado y coste de las horas entre `desde` y
    `hasta` (meses), y al final de `hasta` la obra en curso o lo facturado por adelantado (acumulado desde el
    principio). Además, lo mismo mes a mes para todo el estudio."""
    from .personas import CostesHora

    desde, hasta = _mes(desde), _mes(hasta)
    if hasta < desde:
        raise DatoInvalido("El mes final es anterior al inicial.", campo="hasta")
    costes = CostesHora(con)
    primer_dia, ultimo_dia = f"{desde}-01", fin_de_mes(hasta)
    expedientes = con.execute(
        f"""SELECT DISTINCT e.id, e.codigo, e.titulo, e.estado FROM expedientes e
            JOIN hitos_facturacion h ON h.expediente_id = e.id AND h.depende_estudio = 1 AND h.estado <> 'anulado'
            WHERE e.id IN (SELECT expediente_id FROM produccion){filtro} ORDER BY e.codigo DESC""", list(params)).fetchall()
    filas = []
    for e in expedientes:
        coste, sin_coste = _coste_horas(con, e["id"], primer_dia, ultimo_dia, costes)
        acumulado_prod = producido(con, e["id"], "0000-01", hasta)
        acumulado_fact = _facturado(con, e["id"], ultimo_dia)
        diferencia = acumulado_prod - acumulado_fact
        filas.append({"id": e["id"], "codigo": e["codigo"], "titulo": e["titulo"],
                      "producido": producido(con, e["id"], desde, hasta),
                      "facturado": _facturado(con, e["id"], ultimo_dia, primer_dia),
                      "cobrado": _cobrado(con, e["id"], primer_dia, ultimo_dia), "coste_horas": coste,
                      "sin_coste": sin_coste, "producido_acumulado": acumulado_prod,
                      "facturado_acumulado": acumulado_fact,
                      "obra_en_curso": max(diferencia, 0), "por_adelantado": max(-diferencia, 0)})
    por_mes = []
    for m in meses(desde, hasta):
        a, b = f"{m}-01", fin_de_mes(m)
        por_mes.append({"mes": m,
                        "producido": sum(producido(con, e["id"], m, m) for e in expedientes),
                        "facturado": sum(_facturado(con, e["id"], b, a) for e in expedientes),
                        "cobrado": sum(_cobrado(con, e["id"], a, b) for e in expedientes),
                        "coste_horas": sum(_coste_horas(con, e["id"], a, b, costes)[0] for e in expedientes)})
    campos = ("producido", "facturado", "cobrado", "coste_horas", "obra_en_curso", "por_adelantado")
    total = {c: sum(f[c] for f in filas) for c in campos}
    return {"desde": desde, "hasta": hasta, "filas": filas, "por_mes": por_mes, "total": total,
            "sin_coste": any(f["sin_coste"] for f in filas)}


def obra_en_curso_al(con, dia: date, filtro: str = "", params=()) -> dict:
    """Para el cierre del ejercicio y el panel: obra en curso y facturado por adelantado al final del mes de `dia`."""
    mes = f"{dia.year:04d}-{dia.month:02d}"
    datos = informe(con, mes, mes, filtro, params)
    return {"mes": mes, "obra_en_curso": datos["total"]["obra_en_curso"],
            "por_adelantado": datos["total"]["por_adelantado"],
            "expedientes": [f for f in datos["filas"] if f["obra_en_curso"] or f["por_adelantado"]]}
