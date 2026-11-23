"""Presentación y consultas: entra / sale, saldos de las bolsas y movimientos."""

from __future__ import annotations

from datetime import date
from ..contabilidad import Linea
from .bolsas import PALABRAS, _bolsa, bolsa_de_cuenta, bolsas, cuenta_resultado, frases_otras
from .comun import _movimiento, trimestre_fechas
from .tipos import OTROS_TIPOS, SIN_REGULARIZACION, TIPOS, TIPOS_CIERRE, TIPOS_CON_OPCIONES, TIPOS_GASTO


# --- Presentación: entra / sale ---------------------------------------------------------------------

def _nombres_cuentas(con) -> dict[str, str]:
    return dict(con.execute("SELECT codigo, nombre FROM cuentas").fetchall())


def asi_queda(con, lineas: list[Linea]) -> list[dict]:
    """Cada línea del asiento contada con las palabras de su bolsa."""
    lista, nombres = bolsas(con, todas=True), _nombres_cuentas(con)
    filas = []
    for ln in lineas:
        b = bolsa_de_cuenta(ln.cuenta, lista)
        clase = b["clase"] if b else "otros"
        al_debe = ln.debe_cent > 0
        palabras = PALABRAS[clase]
        detalle = ""
        if clase in ("gastos", "ingresos", "hacienda", "otros"):
            detalle = TIPOS_GASTO.get(ln.cuenta) or nombres.get(ln.cuenta, ln.cuenta)
        filas.append({"bolsa": b["nombre"] if b else ln.cuenta, "detalle": detalle, "clase": clase,
                      "palabra": palabras[0] if al_debe else palabras[1],
                      "importe": ln.debe_cent or ln.haber_cent, "entra": al_debe})
    return filas


def saldos(con, anio: int | None = None) -> list[dict]:
    """Saldo de cada bolsa. Gastos e ingresos: los del año; el resto: acumulado hasta el 31/12 de ese año."""
    anio = anio or date.today().year
    lista = bolsas(con, todas=True)
    por_cuenta = con.execute(
        """SELECT ap.cuenta, SUM(ap.debe_cent - ap.haber_cent) AS total,
                  SUM(CASE WHEN substr(a.fecha, 1, 4) = ? AND """ + SIN_REGULARIZACION + """
                           THEN ap.debe_cent - ap.haber_cent ELSE 0 END) AS del_anio
           FROM apuntes ap JOIN asientos a ON a.id = ap.asiento_id WHERE a.fecha <= ?
           GROUP BY ap.cuenta""", (str(anio), f"{anio}-12-31")).fetchall()
    acumulado: dict[str, int] = {}
    resultado_socio: dict[str, int] = {}    # socios: su cuenta de retribución y resultado, aparte
    for f in por_cuenta:
        if f["cuenta"].startswith("118"):
            continue        # aportaciones de los socios: quedan en la contabilidad, no en el resumen (decidido)
        b = bolsa_de_cuenta(f["cuenta"], lista)
        if b is None:
            continue
        valor = f["del_anio"] if b["clase"] in ("gastos", "ingresos") else f["total"]
        if b["clase"] == "socio" and "|" in b["cuentas"] and f["cuenta"].startswith(cuenta_resultado(b)):
            resultado_socio[b["codigo"]] = resultado_socio.get(b["codigo"], 0) + valor
            continue
        acumulado[b["codigo"]] = acumulado.get(b["codigo"], 0) + valor
    salida = []
    frases = frases_otras(con)
    for b in lista:
        s = acumulado.get(b["codigo"], 0)
        r = resultado_socio.get(b["codigo"], 0)
        if not b["activa"] and not s and not r:
            continue
        if b["clase"] == "otros" and not s:
            continue
        p = PALABRAS[b["clase"]]
        if b["clase"] == "socio":
            salida.append({"codigo": b["codigo"], "nombre": f"{b['nombre']} · cuenta corriente", "clase": "socio",
                           "saldo": s, "frase": ("nos debe" if s > 0 else "le debemos") if s else "en paz",
                           "importe": abs(s)})
            salida.append({"codigo": b["codigo"], "nombre": f"{b['nombre']} · retribución y resultado",
                           "clase": "socio", "saldo": r, "importe": abs(r),
                           "cobrado": cobrado_socio(con, b["codigo"], anio),
                           "frase": ("repartido a cuenta del beneficio" if r > 0 else "beneficio pendiente de cobrar")
                           if r else "en paz"})
            continue
        frase = p[2] if s >= 0 else p[3]
        if b["codigo"] in frases:
            frase = frases[b["codigo"]][0 if s >= 0 else 1]
        salida.append({"codigo": b["codigo"], "nombre": b["nombre"], "clase": b["clase"], "saldo": s,
                       "frase": frase, "importe": abs(s)})
    return salida


def cobrado_socio(con, socio: str, anio: int) -> int:
    """Lo que se ha llevado un socio en el año a cuenta del beneficio: sueldos, repartos y pagos del IRPF."""
    return con.execute(
        """SELECT COALESCE(SUM(importe_cent), 0) FROM operaciones
           WHERE tipo = 'socio_retira' AND estado = 'activa' AND substr(fecha, 1, 4) = ?
             AND json_extract(datos, '$.socio') = ? AND COALESCE(json_extract(datos, '$.corriente'), '') = ''""",
        (str(anio), socio)).fetchone()[0]


def iva_trimestre(con, trimestre: str) -> dict:
    desde, hasta = trimestre_fechas(trimestre)
    rep = -_movimiento(con, ["477"], desde, hasta, sin_liquidaciones=True)
    sop = _movimiento(con, ["472"], desde, hasta, sin_liquidaciones=True)
    pagado = con.execute("SELECT 1 FROM operaciones WHERE tipo = 'impuesto_303' AND referencia = ? AND estado = 'activa'",
                         (trimestre,)).fetchone() is not None
    return {"trimestre": trimestre, "repercutido": rep, "soportado": sop, "resultado": rep - sop, "pagado": pagado}


def movimientos(con, *, bolsa: str | None = None, expediente_id: str | None = None, desde: str | None = None,
                hasta: str | None = None, limite: int = 300) -> list[dict]:
    """Movimientos en lenguaje llano. Con bolsa: lo que entra y sale de ella, con el saldo tras cada uno."""
    cond, params = ["1 = 1"], []
    if desde:
        cond.append("a.fecha >= ?")
        params.append(desde)
    if hasta:
        cond.append("a.fecha <= ?")
        params.append(hasta)
    if expediente_id:
        cond.append("EXISTS (SELECT 1 FROM apuntes x WHERE x.asiento_id = a.id AND x.expediente_id = ?)")
        params.append(expediente_id)
    asientos = con.execute(
        f"""SELECT a.id, a.fecha, a.concepto, a.anula_a, a.creado, o.id AS op_id, o.tipo, o.estado, o.importe_cent,
                   (SELECT 1 FROM asientos z WHERE z.anula_a = a.id) AS anulado
            FROM asientos a LEFT JOIN operaciones o ON o.asiento_id = a.id
            WHERE {' AND '.join(cond)} ORDER BY a.fecha, a.creado""", params).fetchall()
    filas = []
    if bolsa:
        b = _bolsa(con, bolsa)
        lista = bolsas(con, todas=True)
        palabras = PALABRAS[b["clase"]]
        saldo = 0
        for a in asientos:
            neto = sum(ap["debe_cent"] - ap["haber_cent"] for ap in con.execute(
                "SELECT cuenta, debe_cent, haber_cent FROM apuntes WHERE asiento_id = ?", (a["id"],))
                if (bb := bolsa_de_cuenta(ap["cuenta"], lista)) and bb["codigo"] == bolsa)
            if not neto:
                continue
            saldo += neto
            filas.append({**_fila(a), "palabra": palabras[0] if neto > 0 else palabras[1], "importe": abs(neto),
                          "entra": neto > 0, "saldo": saldo,
                          "frase_saldo": palabras[2] if saldo >= 0 else palabras[3]})
    else:
        for a in asientos:
            total = con.execute("SELECT SUM(debe_cent) FROM apuntes WHERE asiento_id = ?", (a["id"],)).fetchone()[0]
            filas.append({**_fila(a), "importe": a["importe_cent"] if a["importe_cent"] is not None else total})
    filas.reverse()
    return filas[:limite]


def _fila(a) -> dict:
    tipo = a["tipo"]
    if a["anula_a"]:
        que = "Deshecha (asiento inverso)"
    elif tipo:
        que = TIPOS[tipo]["nombre"] if tipo in TIPOS else OTROS_TIPOS.get(tipo, tipo)
    else:
        que = "Asiento manual"
    return {"asiento_id": a["id"], "fecha": a["fecha"], "concepto": a["concepto"], "que": que, "op_id": a["op_id"],
            "deshecha": bool(a["anulado"]) or a["estado"] == "deshecha", "es_anulacion": bool(a["anula_a"]),
            "cierre": tipo in TIPOS_CIERRE}


def abrir_mas_opciones(con, tipo: str, datos: dict) -> bool:
    """«Más opciones» se abre sola si algo de dentro está escrito, si el tipo de gasto lo pide (profesional,
    inversión, comidas, vehículo...) o si el proveedor ya nos facturó con retención."""
    campos = TIPOS.get(tipo, {}).get("campos", [])
    if any(c.mas and (datos.get(c.nombre) or "") not in ("", c.defecto) for c in campos):
        return True
    if (datos.get("tipo_gasto") or "") in TIPOS_CON_OPCIONES:
        return True
    proveedor = datos.get("tercero") or ""
    if proveedor and any(c.nombre == "ret_pct" for c in campos):
        return con.execute(
            """SELECT 1 FROM operaciones WHERE tercero_id = ? AND tipo = 'gasto_factura' AND estado = 'activa'
               AND REPLACE(COALESCE(json_extract(datos, '$.ret_pct'), '0'), ',', '.') + 0 <> 0 LIMIT 1""",
            (proveedor,)).fetchone() is not None
    return False

