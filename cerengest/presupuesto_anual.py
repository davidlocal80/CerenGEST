"""Presupuesto anual por tipo de gasto y de ingreso, comparado con lo real (P11, tarea 4).

Cada cuenta de gasto o de ingreso cuenta en el tipo con el prefijo más largo (una subcuenta 6293 creada en el plan de
cuentas, en «Software, cuotas y otros servicios», 629). La proyección a fin de año es lo real más la media mensual de
lo que va de año por los meses que faltan; la desviación, la proyección menos lo presupuestado.
"""

from __future__ import annotations

from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from . import operaciones as op
from .bd import ahora, transaccion
from .contabilidad import a_centimos
from .terceros import DatoInvalido

D = Decimal
INGRESOS = {"705": "Honorarios (prestaciones de servicios)", "759": "Otros ingresos de la actividad",
            "769": "Intereses y otros ingresos financieros", "771": "Venta de equipos (beneficio)"}


def tipos() -> dict[str, dict]:
    """Tipos de gasto (sin los bienes de inversión, que van por su amortización) y de ingreso."""
    gastos = {c: {"nombre": n, "clase": "gasto"} for c, n in op.TIPOS_GASTO.items() if not op.TRATAMIENTOS[c].inversion}
    gastos["681"] = {"nombre": "Amortizaciones", "clase": "gasto"}
    return {**gastos, **{c: {"nombre": n, "clase": "ingreso"} for c, n in INGRESOS.items()}}


def _tipo_de(cuenta: str, lista: dict) -> str | None:
    for largo in range(len(cuenta), 2, -1):
        if cuenta[:largo] in lista:
            return cuenta[:largo]
    return None


def real(con, anio: int, hasta: str | None = None) -> dict[str, int]:
    """Lo real del año por tipo (gastos al debe, ingresos al haber, sin la regularización del cierre)."""
    lista = tipos()
    salida = dict.fromkeys(lista, 0)
    salida["otros_gastos"] = salida["otros_ingresos"] = 0
    filas = con.execute(
        f"""SELECT ap.cuenta, SUM(ap.debe_cent - ap.haber_cent) AS saldo FROM apuntes ap
            JOIN asientos a ON a.id = ap.asiento_id
            WHERE (ap.cuenta LIKE '6%' OR ap.cuenta LIKE '7%') AND a.fecha BETWEEN ? AND ? AND {op.SIN_REGULARIZACION}
            GROUP BY ap.cuenta""", (f"{anio}-01-01", hasta or f"{anio}-12-31")).fetchall()
    for f in filas:
        t = _tipo_de(f["cuenta"], lista)
        gasto = f["cuenta"].startswith("6")
        importe = f["saldo"] if gasto else -f["saldo"]
        salida[t or ("otros_gastos" if gasto else "otros_ingresos")] += importe
    return salida


def presupuesto(con, anio: int) -> dict[str, int]:
    return {f["tipo"]: f["importe_cent"] for f in con.execute(
        "SELECT tipo, importe_cent FROM presupuesto_anual WHERE anio = ?", (anio,))}


def guardar(con, anio: int, importes: dict[str, str]) -> None:
    """Importes del presupuesto de un año por tipo (texto en euros; vacío lo quita)."""
    lista = tipos()
    valores = {}
    for tipo, texto in importes.items():
        if tipo not in lista:
            raise DatoInvalido(f"Tipo desconocido: {tipo}.")
        texto = (texto or "").strip()
        valores[tipo] = a_centimos(texto) if texto else None
        if valores[tipo] is not None and valores[tipo] < 0:
            raise DatoInvalido("Los importes del presupuesto van en positivo.", campo=f"importe:{tipo}")
    with transaccion(con):
        for tipo, valor in valores.items():
            if valor is None:
                con.execute("DELETE FROM presupuesto_anual WHERE anio = ? AND tipo = ?", (anio, tipo))
            else:
                con.execute("INSERT INTO presupuesto_anual (id, anio, tipo, importe_cent, modificado) VALUES (?,?,?,?,?)"
                            " ON CONFLICT (id) DO UPDATE SET importe_cent = excluded.importe_cent,"
                            " modificado = excluded.modificado", (f"{anio}:{tipo}", anio, tipo, valor, ahora()))


def proponer(con, anio: int) -> int:
    """Escribe como presupuesto lo real del año anterior (redondeado a euros). Devuelve cuántos tipos ha puesto."""
    anterior = real(con, anio - 1)
    importes = {t: f"{D(v) / 100:.0f}" for t, v in anterior.items() if t in tipos() and v > 0}
    guardar(con, anio, importes)
    return len(importes)


def _meses_pasados(anio: int, hoy: date) -> int:
    if anio < hoy.year:
        return 12
    return hoy.month if anio == hoy.year else 0


def informe(con, anio: int, hoy: date | None = None) -> dict:
    """Por tipo: presupuesto, real acumulado, proyección a fin de año y desviación; totales de gastos e ingresos."""
    hoy = hoy or date.today()
    pres, reales, lista = presupuesto(con, anio), real(con, anio, hoy.isoformat()), tipos()
    meses = _meses_pasados(anio, hoy)
    filas = {"gasto": [], "ingreso": []}
    nombres = {**{t: v["nombre"] for t, v in lista.items()}, "otros_gastos": "Otros gastos (asientos manuales)",
               "otros_ingresos": "Otros ingresos (asientos manuales)"}
    for tipo, r in reales.items():
        clase = lista[tipo]["clase"] if tipo in lista else ("gasto" if tipo == "otros_gastos" else "ingreso")
        p = pres.get(tipo, 0)
        if not (p or r):
            continue
        proyeccion = r + (int((D(r) / meses * (12 - meses)).quantize(D(1), rounding=ROUND_HALF_UP)) if meses else 0)
        filas[clase].append({"tipo": tipo, "nombre": nombres[tipo], "presupuesto": p, "real": r,
                             "proyeccion": proyeccion, "desviacion": proyeccion - p, "editable": tipo in lista})
    totales = {c: {k: sum(f[k] for f in filas[c]) for k in ("presupuesto", "real", "proyeccion", "desviacion")}
               for c in filas}
    resultado = {k: totales["ingreso"][k] - totales["gasto"][k] for k in ("presupuesto", "real", "proyeccion")}
    return {"anio": anio, "meses": meses, "gastos": filas["gasto"], "ingresos": filas["ingreso"],
            "totales": totales, "resultado": resultado, "sin_presupuesto": [
                {"tipo": t, "nombre": v["nombre"], "clase": v["clase"]} for t, v in lista.items()
                if t not in pres and not reales.get(t)]}
