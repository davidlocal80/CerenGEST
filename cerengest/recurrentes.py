"""Facturas recurrentes que faltan («falta la de Finetwork de octubre»).

Con el historial de gastos, CerenGEST detecta los proveedores que facturan cada mes o cada
trimestre y su día habitual. Si ha pasado ese día (más una semana de margen) y no está
apuntada la factura de un periodo, avisa. Así no se olvida descargar las de los portales.

Se agrupa por proveedor; los gastos sin proveedor (los migrados del Excel), por su concepto.
Un aviso se puede ignorar (no llegó porque se dio de baja, se factura de otra forma...).
"""

from __future__ import annotations

import re
import unicodedata
from collections import defaultdict
from datetime import date, timedelta
from statistics import median

from .bd import ahora, transaccion

MESES = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre",
         "noviembre", "diciembre"]
MARGEN_DIAS = 7
VENTANA_MESES = 15        # historial que se mira
AVISAR_MESES = 4          # solo se avisa de los periodos de los últimos meses
# Gastos que no se facturan periódicamente aunque se repitan: desplazamientos y gasolina, comidas, donaciones.
CUENTAS_NO_RECURRENTES = ("624", "6291", "6292", "678")
ESTABILIDAD = 0.30        # una factura periódica cambia poco de importe: ±30 % de la mediana


def _clave_concepto(concepto: str) -> str:
    t = unicodedata.normalize("NFKD", concepto or "").encode("ascii", "ignore").decode().lower()
    palabras = [p for p in re.findall(r"[a-z0-9]{2,}", t)
                if p not in {"factura", "pago", "cuota", "recibo", "gastos", "de", "del", "la", "el"}]
    return palabras[0] if palabras else ""      # «finetwork» y «finetwork david» son el mismo proveedor


def _mes(d: date) -> int:
    return d.year * 12 + d.month - 1


def _de_mes(n: int) -> tuple[int, int]:
    return n // 12, n % 12 + 1


def _historial(con, hoy: date):
    desde = date(hoy.year - 2, hoy.month, 1).isoformat()
    filas = con.execute(
        """SELECT o.fecha, o.concepto, o.importe_cent, o.tercero_id, t.nombre FROM operaciones o
           LEFT JOIN terceros t ON t.id = o.tercero_id
           WHERE o.tipo IN ('gasto_factura', 'gasto_sin_factura') AND o.estado = 'activa' AND o.fecha >= ?
             AND NOT EXISTS (SELECT 1 FROM apuntes ap WHERE ap.asiento_id = o.asiento_id AND ap.debe_cent > 0
                             AND ap.cuenta IN ('624', '6291', '6292', '678'))""",
        (desde,)).fetchall()
    grupos: dict[str, dict] = defaultdict(lambda: {"fechas": [], "importes": [], "nombre": ""})
    for f in filas:
        clave = f"t:{f['tercero_id']}" if f["tercero_id"] else f"c:{_clave_concepto(f['concepto'])}"
        if clave == "c:":
            continue
        g = grupos[clave]
        g["fechas"].append(date.fromisoformat(f["fecha"]))
        g["importes"].append(f["importe_cent"])
        g["nombre"] = f["nombre"] or g["nombre"] or clave[2:].capitalize()
    return grupos


def _periodicidad(meses: list[int]) -> int | None:
    """1 = mensual, 3 = trimestral, None = no recurrente. Mira los saltos entre meses con factura."""
    distintos = sorted(set(meses))
    if len(distintos) < 3:
        return None
    saltos = [b - a for a, b in zip(distintos, distintos[1:])]
    habitual = median(saltos)
    if habitual <= 1.5 and sum(1 for s in saltos if s == 1) >= len(saltos) * 0.6:
        return 1
    if 2.5 <= habitual <= 3.5 and sum(1 for s in saltos if 2 <= s <= 4) >= len(saltos) * 0.6:
        return 3
    return None


def _series(con, hoy: date):
    """Proveedores que facturan cada mes o trimestre: (clave, grupo, cada, día habitual, último mes, importe)."""
    for clave, g in _historial(con, hoy).items():
        recientes = [d for d in g["fechas"] if _mes(d) >= _mes(hoy) - VENTANA_MESES]
        cada = _periodicidad([_mes(d) for d in recientes])
        if cada is None:
            continue
        mediana = median(g["importes"])
        estables = sum(1 for i in g["importes"] if abs(i - mediana) <= mediana * ESTABILIDAD)
        if estables < len(g["importes"]) * 0.7:
            continue           # importes muy distintos (visados, compras...): no es una factura periódica
        dia = int(median(d.day for d in recientes))
        yield clave, g, cada, dia, max(_mes(d) for d in g["fechas"]), int(median(g["importes"]))


def previstas(con, hoy: date, hasta: date) -> list[dict]:
    """P11: las facturas periódicas que se esperan desde hoy hasta `hasta`, en su día habitual y por su importe
    habitual (para la previsión de tesorería)."""
    salida = []
    for clave, g, cada, dia, ultimo, importe in _series(con, hoy):
        n = ultimo + cada
        while True:
            anio, mes = _de_mes(n)
            fecha = date(anio, mes, min(dia, 28))
            if fecha > hasta:
                break
            if fecha >= hoy:
                salida.append({"clave": clave, "proveedor": g["nombre"], "fecha": fecha, "importe": importe,
                               "cada": "mensual" if cada == 1 else "trimestral"})
            n += cada
    return sorted(salida, key=lambda x: (x["fecha"], x["proveedor"]))


def faltan(con, hoy: date | None = None) -> list[dict]:
    """Facturas recurrentes que deberían haber llegado y no están apuntadas."""
    hoy = hoy or date.today()
    ignorados = {(f[0], f[1]) for f in con.execute("SELECT clave, periodo FROM avisos_ignorados")}
    avisos = []
    for clave, g, cada, dia, ultimo, importe in _series(con, hoy):
        # Periodos esperados después de la última factura, hasta hoy.
        n = ultimo + cada
        while n <= _mes(hoy):
            anio, mes = _de_mes(n)
            esperado = date(anio, mes, min(dia, 28)) + timedelta(days=MARGEN_DIAS)
            periodo = f"{anio}-{mes:02d}"
            if hoy > esperado and n >= _mes(hoy) - AVISAR_MESES and (clave, periodo) not in ignorados:
                avisos.append({"clave": clave, "periodo": periodo, "proveedor": g["nombre"],
                               "cada": "mensual" if cada == 1 else "trimestral",
                               "texto": f"{MESES[mes - 1]} de {anio}", "dia": dia, "importe": importe,
                               "tercero_id": clave[2:] if clave.startswith("t:") else None})
            n += cada
    return sorted(avisos, key=lambda a: (a["proveedor"].lower(), a["periodo"]))


def ignorar(con, clave: str, periodo: str) -> None:
    with transaccion(con):
        con.execute("INSERT OR IGNORE INTO avisos_ignorados (clave, periodo, creado) VALUES (?, ?, ?)",
                    (clave, periodo, ahora()))
