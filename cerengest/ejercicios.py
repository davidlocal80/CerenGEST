"""Cierre y reapertura del ejercicio.

Todos los años viven en la misma base: no se empieza un archivo nuevo cada año.
Bancos, clientes, proveedores, Hacienda y socios arrastran su saldo solos; los
gastos y los ingresos se cuentan por año.

El cierre es siempre manual (nunca automático el 31/12: en enero aún llegan
facturas de diciembre, amortizaciones y ajustes del asesor):
  1. comprueba lo que suele olvidarse (amortizaciones, IVA, 303),
  2. apunta la regularización a 31/12: gastos e ingresos del año pasan a la 129
     «Resultado del ejercicio»,
  3. si hay socios, reparte el resultado según su participación (129 → cuenta
     corriente de cada socio, 551x),
  4. bloquea el año: ya no admite asientos con fecha de ese año ni anteriores.

Reabrir exige un motivo, se hace del último año cerrado hacia atrás y deshace
los asientos del cierre (con su asiento inverso: nada se borra). Cierres y
reaperturas quedan en el historial.
"""

from __future__ import annotations

from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from . import operaciones as op
from .bd import ahora, nuevo_id, transaccion, usuario_actual
from .contabilidad import Linea
from .terceros import DatoInvalido


def _hoy(hoy: date | None) -> date:
    return hoy or date.today()


def estado(con, anio: int) -> str:
    fila = con.execute("SELECT estado FROM ejercicios WHERE anio = ?", (anio,)).fetchone()
    return fila["estado"] if fila else "abierto"


def _saldos_resultado(con, anio: int, *, con_regularizacion: bool = False) -> dict[str, int]:
    """Debe − haber de cada cuenta de gastos (6) e ingresos (7) en el año."""
    filtro = "" if con_regularizacion else " AND " + op.SIN_REGULARIZACION
    filas = con.execute(
        f"""SELECT ap.cuenta, SUM(ap.debe_cent - ap.haber_cent) AS saldo
            FROM apuntes ap JOIN asientos a ON a.id = ap.asiento_id
            WHERE (ap.cuenta LIKE '6%' OR ap.cuenta LIKE '7%') AND substr(a.fecha, 1, 4) = ?{filtro}
            GROUP BY ap.cuenta ORDER BY ap.cuenta""", (str(anio),)).fetchall()
    return {f["cuenta"]: f["saldo"] for f in filas if f["saldo"]}


def resultado(con, anio: int) -> int:
    """Ingresos − gastos del año, en céntimos (positivo = beneficio)."""
    return -sum(_saldos_resultado(con, anio).values())


def _anios_con_movimientos(con) -> list[int]:
    return [int(f[0]) for f in con.execute("SELECT DISTINCT substr(fecha, 1, 4) FROM asientos ORDER BY 1")]


def _cierre_activo(con, anio: int, tipo: str):
    return con.execute("SELECT * FROM operaciones WHERE tipo = ? AND referencia = ? AND estado = 'activa'",
                       (tipo, str(anio))).fetchone()


def anios(con, hoy: date | None = None) -> list[dict]:
    """Los años con movimientos (y el actual), del más reciente al más antiguo, con su estado y resultado."""
    hoy = _hoy(hoy)
    conjunto = set(_anios_con_movimientos(con)) | {hoy.year}
    conjunto |= {f[0] for f in con.execute("SELECT anio FROM ejercicios")}
    salida = []
    for a in sorted(conjunto, reverse=True):
        e = estado(con, a)
        # Cerrado y con gastos o ingresos sin regularizar: llegaron apuntes de otro equipo
        # (sin conexión) después del cierre, o se cerró dos veces a la vez.
        descuadre = e == "cerrado" and _cierre_activo(con, a, "regularizacion") is not None and \
            bool(_saldos_resultado(con, a, con_regularizacion=True))
        salida.append({"anio": a, "estado": e, "resultado": resultado(con, a), "descuadre": descuadre})
    return salida


def gastos_imputados(con, anio: int) -> dict[str, int]:
    """Gastos de un socio pagados por CEREN en el año (lo que restan en el resultado), por socio."""
    filas = con.execute(
        """SELECT json_extract(o.datos, '$.socio_imputado') AS socio, SUM(ap.debe_cent - ap.haber_cent) AS coste
           FROM operaciones o JOIN apuntes ap ON ap.asiento_id = o.asiento_id
           WHERE o.estado = 'activa' AND substr(o.fecha, 1, 4) = ? AND ap.cuenta LIKE '6%'
             AND COALESCE(json_extract(o.datos, '$.socio_imputado'), '') <> ''
           GROUP BY 1""", (str(anio),)).fetchall()
    return {f["socio"]: f["coste"] for f in filas}


def _reparto(con, total: int, imputados: dict[str, int] | None = None) -> list[tuple[dict, int]]:
    """Resultado repartido entre los socios activos según su participación; el último se lleva el redondeo.

    Los gastos imputados a un socio se le cargan enteros: se reparte el resultado como si no
    existieran y a cada socio se le resta lo suyo.
    """
    imputados = imputados or {}
    socios = [s for s in op.bolsas(con, "socio") if s["participacion"]]
    base = total + sum(imputados.values())
    reparto, repartido = [], 0
    for i, s in enumerate(socios):
        if i == len(socios) - 1:
            parte = total - repartido
        else:
            parte = int((Decimal(base) * Decimal(s["participacion"]) / 100).quantize(Decimal(1), ROUND_HALF_UP))                 - imputados.get(s["codigo"], 0)
        repartido += parte
        reparto.append((s, parte))
    return reparto


def preparar_cierre(con, anio: int, hoy: date | None = None) -> dict:
    """Lo que haría el cierre: bloqueos (impiden cerrar), avisos (a revisar) y los asientos."""
    hoy = _hoy(hoy)
    bloqueos, avisos = [], []
    if estado(con, anio) == "cerrado":
        bloqueos.append(f"El ejercicio {anio} ya está cerrado.")
    if anio >= hoy.year:
        bloqueos.append(f"El año {anio} aún no ha terminado: se cierra a partir del 1 de enero de {anio + 1}.")
    abiertos = [a for a in _anios_con_movimientos(con) if a < anio and estado(con, a) != "cerrado"]
    if abiertos:
        bloqueos.append("Cierra antes " + ", ".join(map(str, abiertos)) + ": los ejercicios se cierran por orden.")

    res = resultado(con, anio)
    socios = op.bolsas(con, "socio")
    if socios and res:
        aviso_part = op.participaciones(con)["aviso"]
        if aviso_part:
            bloqueos.append(f"No se puede repartir el resultado entre los socios. {aviso_part} "
                            "Corrígelo en Configuración → Plan de cuentas.")

    # Lo que suele olvidarse antes de cerrar (no impide cerrar, pero hay que confirmarlo).
    amort = op.plan_amortizacion(con, anio)
    if amort["total"] and not amort["apuntada"]:
        avisos.append(f"Faltan las amortizaciones de {anio} ({op._eur(amort['total'])} €): apúntalas en "
                      "Bienes y amortizaciones.")
    if op.iva_por_tipos(con, f"{anio}-01-01", f"{anio}-12-31")["descuadre"]:
        avisos.append(f"El IVA de las cuentas no coincide con el de las facturas de {anio} (ajustes manuales): "
                      "revísalo en IVA por tipos y libros.")
    sin_303 = [t["trimestre"][-2:] for t in (op.iva_trimestre(con, f"{anio}-{n}T") for n in range(1, 5))
               if t["resultado"] and not t["pagado"]]
    if sin_303:
        avisos.append("No está apuntada la liquidación del IVA (303) de " + ", ".join(sin_303) + f" de {anio}.")
    sin_cobrar = [f for f, _ in op.pendientes(con, "factura_emitida") if f["fecha"][:4] <= str(anio)]
    if sin_cobrar:
        avisos.append(f"Hay {len(sin_cobrar)} factura(s) de {anio} o antes sin cobrar. Es normal: pasan al año "
                      "siguiente como lo que nos deben los clientes. Solo comprueba que de verdad no se han cobrado.")

    fecha = f"{anio}-12-31"
    saldos = _saldos_resultado(con, anio)
    regularizacion = [Linea(c, haber_cent=s) if s > 0 else Linea(c, debe_cent=-s) for c, s in saldos.items()]
    if res > 0:
        regularizacion.append(Linea("129", haber_cent=res))
    elif res < 0:
        regularizacion.append(Linea("129", debe_cent=-res))
    reparto, lineas_reparto = [], []
    imputados = {}       # decidido: el resultado se reparte solo por participación
    if socios and res and not bloqueos:
        reparto = _reparto(con, res)
        # 129 contra la cuenta de cada socio; cada parte con su signo (un socio puede llevarse pérdida).
        lineas_reparto = [Linea("129", debe_cent=res) if res > 0 else Linea("129", haber_cent=-res)] if res else []
        lineas_reparto += [Linea(op.cuenta_resultado(s), haber_cent=p) if p > 0 else Linea(op.cuenta_resultado(s), debe_cent=-p)
                           for s, p in reparto if p]
    return {
        "anio": anio, "fecha": fecha, "resultado": res, "bloqueos": bloqueos, "avisos": avisos,
        "ingresos": -sum(s for c, s in saldos.items() if c.startswith("7")),
        "gastos": sum(s for c, s in saldos.items() if c.startswith("6")),
        "regularizacion": regularizacion if len(regularizacion) >= 2 else [],
        "reparto": [{"socio": s["nombre"], "participacion": s["participacion"], "importe": p,
                     "imputado": imputados.get(s["codigo"], 0)} for s, p in reparto],
        "lineas_reparto": lineas_reparto,
    }


def cerrar(con, anio: int, usuario_id: str | None = None, hoy: date | None = None) -> dict:
    """Apunta la regularización y el reparto a 31/12 y bloquea el año."""
    p = preparar_cierre(con, anio, hoy)
    if p["bloqueos"]:
        raise DatoInvalido(" ".join(p["bloqueos"]))
    with transaccion(con):
        if p["regularizacion"]:
            op._guardar(con, op.Plan("regularizacion", p["fecha"], f"Cierre {anio}: gastos e ingresos al resultado",
                                     abs(p["resultado"]), p["regularizacion"], referencia=str(anio),
                                     datos_extra={"anio": anio, "resultado_cent": p["resultado"]}), {}, usuario_id)
        if p["lineas_reparto"]:
            op._guardar(con, op.Plan("reparto_resultado", p["fecha"], f"Cierre {anio}: resultado a los socios",
                                     abs(p["resultado"]), p["lineas_reparto"], referencia=str(anio),
                                     datos_extra={"anio": anio, "reparto": p["reparto"]}), {}, usuario_id)
        con.execute("INSERT INTO ejercicios (anio, estado, modificado) VALUES (?, 'cerrado', ?)"
                    " ON CONFLICT(anio) DO UPDATE SET estado = 'cerrado', modificado = excluded.modificado",
                    (anio, ahora()))
        _anotar(con, anio, "cierre", None, p["resultado"], usuario_id)
    return p


def reabrir(con, anio: int, motivo: str, usuario_id: str | None = None) -> None:
    """Desbloquea el año y deshace sus asientos de cierre. Se reabre del último cerrado hacia atrás."""
    motivo = (motivo or "").strip()
    if not motivo:
        raise DatoInvalido("Escribe por qué se reabre el ejercicio: queda en el historial.")
    if estado(con, anio) != "cerrado":
        raise DatoInvalido(f"El ejercicio {anio} no está cerrado.")
    posteriores = [f[0] for f in con.execute(
        "SELECT anio FROM ejercicios WHERE estado = 'cerrado' AND anio > ? ORDER BY anio", (anio,))]
    if posteriores:
        raise DatoInvalido("Reabre antes " + ", ".join(map(str, reversed(posteriores))) +
                           ": se reabre del último ejercicio cerrado hacia atrás.")
    with transaccion(con):
        con.execute("UPDATE ejercicios SET estado = 'abierto', modificado = ? WHERE anio = ?", (ahora(), anio))
        for tipo in ("reparto_resultado", "regularizacion"):
            hecho = _cierre_activo(con, anio, tipo)
            if hecho:
                op.deshacer(con, hecho["id"], f"Reapertura del ejercicio {anio}: {motivo}", usuario_id,
                            _reapertura=True)
        _anotar(con, anio, "reapertura", motivo, None, usuario_id)


def resumen_cierre(con, anio: int) -> dict:
    """Lo que se apuntó al cerrar un año: resultado y reparto entre los socios."""
    import json

    rep = _cierre_activo(con, anio, "reparto_resultado")
    return {"resultado": resultado(con, anio), "reparto": json.loads(rep["datos"]).get("reparto", []) if rep else [],
            "fecha": f"{anio}-12-31"}


def _anotar(con, anio, accion, motivo, resultado_cent, usuario_id) -> None:
    con.execute("INSERT INTO ejercicios_historial (id, anio, accion, motivo, resultado_cent, usuario_id, momento)"
                " VALUES (?, ?, ?, ?, ?, ?, ?)", (nuevo_id(), anio, accion, motivo, resultado_cent, usuario_id or usuario_actual.get(), ahora()))


def historial(con, anio: int | None = None):
    sql, params = "SELECT * FROM ejercicios_historial", []
    if anio is not None:
        sql += " WHERE anio = ?"
        params.append(anio)
    return con.execute(sql + " ORDER BY momento DESC, id DESC", params).fetchall()
