"""Libros e informes para la asesoría (P7, tarea 7): diario con número de asiento, mayor, sumas y saldos y
exportación a Excel (diario, mayor, sumas y saldos, libros registro de IVA, bienes y amortizaciones), más el
resumen de bolsas en un archivo de nombre fijo para enlazarlo desde otros Excel.

El número de asiento es correlativo por ejercicio y se calcula al mostrar (por fecha y hora de creación): no se
guarda, porque con varios equipos sin conexión no puede ser un contador.
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from pathlib import Path

from . import operaciones as op

D = Decimal


def numeros_asiento(con, anio: int) -> dict[str, int]:
    """Asiento → número correlativo dentro de su ejercicio."""
    filas = con.execute("SELECT id FROM asientos WHERE substr(fecha, 1, 4) = ? ORDER BY fecha, creado, id",
                        (str(anio),)).fetchall()
    return {f["id"]: n for n, f in enumerate(filas, start=1)}


def diario(con, desde: str, hasta: str) -> list[dict]:
    """Asientos entre dos fechas con su número y sus líneas."""
    numeros: dict[str, int] = {}
    for anio in range(int(desde[:4]), int(hasta[:4]) + 1):
        numeros.update(numeros_asiento(con, anio))
    asientos = con.execute("SELECT * FROM asientos WHERE fecha BETWEEN ? AND ? ORDER BY fecha, creado, id",
                           (desde, hasta)).fetchall()
    lineas: dict[str, list] = {}
    for ap in con.execute(
            """SELECT ap.*, c.nombre AS nombre_cuenta FROM apuntes ap JOIN cuentas c ON c.codigo = ap.cuenta
               JOIN asientos a ON a.id = ap.asiento_id WHERE a.fecha BETWEEN ? AND ? ORDER BY ap.linea""",
            (desde, hasta)):
        lineas.setdefault(ap["asiento_id"], []).append(dict(ap))
    return [{**dict(a), "numero": numeros.get(a["id"]), "lineas": lineas.get(a["id"], [])} for a in asientos]


def mayor(con, cuenta: str, desde: str, hasta: str) -> dict:
    """Movimientos de una cuenta (y sus subcuentas) con saldo acumulado línea a línea. Saldo deudor en positivo."""
    cuenta = (cuenta or "").strip()
    anterior = con.execute(
        """SELECT COALESCE(SUM(ap.debe_cent - ap.haber_cent), 0) FROM apuntes ap JOIN asientos a ON a.id = ap.asiento_id
           WHERE ap.cuenta LIKE ? AND a.fecha < ?""", (cuenta + "%", desde)).fetchone()[0]
    numeros: dict[str, int] = {}
    for anio in range(int(desde[:4]), int(hasta[:4]) + 1):
        numeros.update(numeros_asiento(con, anio))
    filas, saldo = [], anterior
    for f in con.execute(
            """SELECT ap.*, a.fecha, a.concepto AS concepto_asiento, a.creado, c.nombre AS nombre_cuenta
               FROM apuntes ap JOIN asientos a ON a.id = ap.asiento_id JOIN cuentas c ON c.codigo = ap.cuenta
               WHERE ap.cuenta LIKE ? AND a.fecha BETWEEN ? AND ? ORDER BY a.fecha, a.creado, a.id, ap.linea""",
            (cuenta + "%", desde, hasta)):
        saldo += f["debe_cent"] - f["haber_cent"]
        filas.append({**dict(f), "numero": numeros.get(f["asiento_id"]), "saldo": saldo})
    nombre = con.execute("SELECT nombre FROM cuentas WHERE codigo = ?", (cuenta,)).fetchone()
    return {"cuenta": cuenta, "nombre": nombre[0] if nombre else "", "desde": desde, "hasta": hasta,
            "anterior": anterior, "filas": filas, "debe": sum(f["debe_cent"] for f in filas),
            "haber": sum(f["haber_cent"] for f in filas), "saldo": saldo}


def sumas_y_saldos(con, desde: str, hasta: str) -> dict:
    """Por cuenta: sumas del debe y del haber del periodo y su saldo. Cuadra si debe = haber."""
    filas = [dict(f) for f in con.execute(
        """SELECT ap.cuenta, c.nombre, SUM(ap.debe_cent) AS debe, SUM(ap.haber_cent) AS haber
           FROM apuntes ap JOIN asientos a ON a.id = ap.asiento_id JOIN cuentas c ON c.codigo = ap.cuenta
           WHERE a.fecha BETWEEN ? AND ? GROUP BY ap.cuenta ORDER BY ap.cuenta""", (desde, hasta))]
    for f in filas:
        s = f["debe"] - f["haber"]
        f["deudor"], f["acreedor"] = (s, 0) if s >= 0 else (0, -s)
    debe, haber = sum(f["debe"] for f in filas), sum(f["haber"] for f in filas)
    return {"desde": desde, "hasta": hasta, "filas": filas, "debe": debe, "haber": haber,
            "deudor": sum(f["deudor"] for f in filas), "acreedor": sum(f["acreedor"] for f in filas),
            "cuadra": debe == haber}


# --- Excel -----------------------------------------------------------------------------------------------------------

def _e(cent: int | None):
    return None if cent is None else D(cent) / 100


def _hoja(libro, titulo: str, cabecera: list[str]):
    from .excel import anadir_fila

    h = libro.create_sheet(titulo)
    anadir_fila(h, cabecera)
    return h


def exportar(con, carpeta: Path | str, anio: int, ahora: datetime | None = None) -> Path:
    """Libros del año en un Excel: diario, mayor, sumas y saldos, libros registro de IVA y bienes."""
    from openpyxl import Workbook

    from .excel import anadir_fila

    desde, hasta = f"{anio}-01-01", f"{anio}-12-31"
    libro = Workbook()
    libro.remove(libro.active)

    h = _hoja(libro, "Diario", ["Nº", "Fecha", "Concepto", "Cuenta", "Nombre", "Debe", "Haber"])
    for a in diario(con, desde, hasta):
        for ln in a["lineas"]:
            anadir_fila(h, [a["numero"], a["fecha"], a["concepto"], ln["cuenta"], ln["nombre_cuenta"],
                            _e(ln["debe_cent"]) or None, _e(ln["haber_cent"]) or None])

    h = _hoja(libro, "Mayor", ["Cuenta", "Nombre", "Fecha", "Nº", "Concepto", "Debe", "Haber", "Saldo"])
    ss = sumas_y_saldos(con, desde, hasta)
    for c in ss["filas"]:
        m = mayor(con, c["cuenta"], desde, hasta)
        m["filas"] = [f for f in m["filas"] if f["cuenta"] == c["cuenta"]]   # sin las subcuentas (van aparte)
        anadir_fila(h, [c["cuenta"], c["nombre"], None, None, "Saldo anterior", None, None, _e(m["anterior"])])
        saldo = m["anterior"]
        for f in m["filas"]:
            saldo += f["debe_cent"] - f["haber_cent"]
            anadir_fila(h, [c["cuenta"], c["nombre"], f["fecha"], f["numero"], f["concepto"] or f["concepto_asiento"],
                            _e(f["debe_cent"]) or None, _e(f["haber_cent"]) or None, _e(saldo)])

    h = _hoja(libro, "Sumas y saldos", ["Cuenta", "Nombre", "Debe", "Haber", "Saldo deudor", "Saldo acreedor"])
    for f in ss["filas"]:
        anadir_fila(h, [f["cuenta"], f["nombre"], _e(f["debe"]), _e(f["haber"]), _e(f["deudor"]), _e(f["acreedor"])])
    anadir_fila(h, ["Total", None, _e(ss["debe"]), _e(ss["haber"]), _e(ss["deudor"]), _e(ss["acreedor"])])

    for lado, titulo in (("repercutido", "Facturas emitidas"), ("soportado", "Facturas recibidas")):
        h = _hoja(libro, titulo, ["Fecha", "Número", "Tercero", "NIF", "Concepto", "Base", "IVA %", "Cuota",
                                  "Deducible", "Bien de inversión"])
        for f in op.libro_registro(con, lado, desde, hasta):
            anadir_fila(h, [f["fecha"], f["referencia"], f["tercero"], f["nif"], f["concepto"], _e(f["base_cent"]),
                            f["pct"], _e(f["cuota_cent"]), "sí" if f["deducible"] else "no",
                            "sí" if f["inversion"] else ""])

    h = _hoja(libro, "Bienes y amortizaciones", ["Bien", "Clase", "Alta", "Baja", "Valor", "% anual",
                                                "Amortizado", "Queda", f"Cuota {anio}"])
    cuotas = {f["bien"]["id"]: f["cuota"] for f in op.plan_amortizacion(con, anio)["filas"]}
    for b in op.bienes(con):
        cuota = cuotas.get(b["id"])
        anadir_fila(h, [b["nombre"], b["clase"], b["fecha_alta"], b["fecha_baja"], _e(b["valor_cent"]), b["pct_anual"],
                        _e(b["amortizado"]), _e(b["queda"]), _e(cuota)])

    carpeta = Path(carpeta)
    carpeta.mkdir(parents=True, exist_ok=True)
    destino = carpeta / f"libros_{anio}_{(ahora or datetime.now()):%Y-%m-%d_%H%M%S}.xlsx"
    libro.save(destino)
    return destino


def exportar_bolsas(con, carpeta: Path | str, anio: int, id_entidad: str) -> Path:
    """Resumen de bolsas en `bolsas_<entidad>.xlsx` (nombre fijo: se rehace cada vez, para enlazarlo)."""
    from openpyxl import Workbook

    from .excel import anadir_fila

    libro = Workbook()
    h = libro.active
    h.title = "Bolsas"
    anadir_fila(h, ["Bolsa", "Clase", "Importe", "Qué es", f"A 31/12/{anio} (o del año en gastos e ingresos)"])
    for s in op.saldos(con, anio):
        anadir_fila(h, [s["nombre"], op.CLASES.get(s["clase"], s["clase"]), _e(s["importe"]), s["frase"], None])
    anadir_fila(h, ["Actualizado", None, None, f"{datetime.now():%d/%m/%Y %H:%M}", None])
    carpeta = Path(carpeta)
    carpeta.mkdir(parents=True, exist_ok=True)
    destino = carpeta / f"bolsas_{id_entidad}.xlsx"
    libro.save(destino)
    return destino
