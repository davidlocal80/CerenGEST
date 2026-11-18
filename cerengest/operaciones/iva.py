"""IVA por tipos: 303, 390 y libros registro."""

from __future__ import annotations

import json
from decimal import Decimal
from ..bd import nuevo_id
from ..terceros import DatoInvalido
from .bienes import _insertar_bien
from .calculo import _linea_iva, _pct, _r
from .comun import trimestre_fechas
from .tipos import CLASES_BIEN

D = Decimal


# --- IVA por tipos: 303, 390 y libros registro ---------------------------------------------------

# Casillas del modelo 303 (régimen general) que salen de las líneas de IVA
CASILLAS_303 = {
    "01": "Base al 4 %", "03": "Cuota al 4 %", "04": "Base al 10 %", "06": "Cuota al 10 %",
    "07": "Base al 21 %", "09": "Cuota al 21 %",
    "10": "Adquisiciones intracomunitarias de bienes y servicios: base", "11": "… cuota",
    "12": "Otras operaciones con inversión del sujeto pasivo: base", "13": "… cuota",
    "14": "Modificación de bases y cuotas: base", "15": "… cuota",
    "27": "Total cuota devengada",
    "28": "Operaciones interiores corrientes: base", "29": "… cuota",
    "30": "Operaciones interiores con bienes de inversión: base", "31": "… cuota",
    "32": "Importaciones de bienes corrientes: base", "33": "… cuota",
    "34": "Importaciones de bienes de inversión: base", "35": "… cuota",
    "36": "Adquisiciones intracomunitarias de bienes y servicios corrientes: base", "37": "… cuota",
    "38": "Adquisiciones intracomunitarias de bienes de inversión: base", "39": "… cuota",
    "40": "Rectificación de deducciones: base", "41": "… cuota",
    "45": "Total a deducir", "46": "Resultado del régimen general",
}
_CASILLAS_DEVENGADO = {"4": ("01", "03"), "10": ("04", "06"), "21": ("07", "09")}
_CASILLAS_DEDUCIBLE = {("interior", False): ("28", "29"), ("interior", True): ("30", "31"),
                       ("importacion", False): ("32", "33"), ("importacion", True): ("34", "35"),
                       ("ue", False): ("36", "37"), ("ue", True): ("38", "39")}


def _orden_pct(p: str):
    return -D(p.replace(",", "."))


def iva_por_tipos(con, desde: str, hasta: str) -> dict:
    """IVA de las operaciones activas entre dos fechas, como lo piden el 303 y el 390.

    Repercutido (devengado): por tipo. Soportado deducible: de gastos corrientes y de bienes
    de inversión (el 390 los separa así); aparte, el no deducible (actividad exenta).
    Facturas rectificativas (P7): las emitidas, en «modificación de bases y cuotas» (14-15); las recibidas, en
    «rectificación de deducciones» (40-41); con su signo (en negativo si reducen).
    """
    filas = con.execute(
        """SELECT l.lado, l.pct, l.deducible, l.inversion, l.regimen, l.rectificacion, SUM(l.base_cent) AS base,
                  SUM(l.cuota_cent) AS cuota, count(*) AS n
           FROM iva_lineas l JOIN operaciones o ON o.id = l.operacion_id
           WHERE o.estado = 'activa' AND l.fecha BETWEEN ? AND ?
           GROUP BY l.lado, l.pct, l.deducible, l.inversion, l.regimen, l.rectificacion""", (desde, hasta)).fetchall()
    repercutido: dict[str, dict] = {}
    soportado_tipo: dict[str, dict] = {}
    soportado = {k: {"base": 0, "cuota": 0} for k in ("corrientes", "inversion", "no_deducible")}
    casillas = {c: 0 for c in CASILLAS_303}
    otros_tipos = 0
    for f in filas:
        regimen = f["regimen"] or "interior"
        if f["lado"] == "repercutido" and f["rectificacion"]:
            casillas["14"] += f["base"]
            casillas["15"] += f["cuota"]
            destino = None
        elif f["lado"] == "repercutido":
            if regimen == "interior":
                destino = repercutido.setdefault(f["pct"], {"base": 0, "cuota": 0, "n": 0})
                par = _CASILLAS_DEVENGADO.get(f["pct"])
                if par:
                    casillas[par[0]] += f["base"]
                    casillas[par[1]] += f["cuota"]
                else:
                    otros_tipos += f["cuota"]
            else:
                b, c = ("10", "11") if regimen in ("ue_bienes", "ue_servicios") else ("12", "13")
                casillas[b] += f["base"]
                casillas[c] += f["cuota"]
                destino = None
        else:
            k = "no_deducible" if not f["deducible"] else ("inversion" if f["inversion"] else "corrientes")
            soportado[k]["base"] += f["base"]
            soportado[k]["cuota"] += f["cuota"]
            destino = soportado_tipo.setdefault(f["pct"], {"base": 0, "cuota": 0, "n": 0})
            if f["deducible"] and f["rectificacion"]:
                casillas["40"] += f["base"]
                casillas["41"] += f["cuota"]
            elif f["deducible"]:
                grupo = {"importacion": "importacion", "ue_bienes": "ue", "ue_servicios": "ue"}.get(regimen, "interior")
                b, c = _CASILLAS_DEDUCIBLE[(grupo, bool(f["inversion"]))]
                casillas[b] += f["base"]
                casillas[c] += f["cuota"]
        if destino is not None:
            destino["base"] += f["base"]
            destino["cuota"] += f["cuota"]
            destino["n"] += f["n"]
    total_rep = sum(r["cuota"] for r in repercutido.values()) + casillas["11"] + casillas["13"] + casillas["15"]
    deducible = soportado["corrientes"]["cuota"] + soportado["inversion"]["cuota"]
    casillas["27"] = total_rep
    casillas["45"] = sum(casillas[c] for c in ("29", "31", "33", "35", "37", "39", "41"))
    casillas["46"] = casillas["27"] - casillas["45"]
    # Las cuentas 477 y 472 (sin contar la liquidación del 303) incluyen los ajustes manuales del asesor:
    # si no coinciden con las facturas, se avisa.
    sin_liq = """SELECT COALESCE(SUM(ap.debe_cent - ap.haber_cent), 0) FROM apuntes ap
                 JOIN asientos a ON a.id = ap.asiento_id LEFT JOIN operaciones o ON o.asiento_id = a.id
                 LEFT JOIN asientos x ON x.id = a.anula_a LEFT JOIN operaciones ox ON ox.asiento_id = x.id
                 WHERE ap.cuenta = ? AND a.fecha BETWEEN ? AND ?
                   AND COALESCE(o.tipo, '') <> 'impuesto_303' AND COALESCE(ox.tipo, '') <> 'impuesto_303'"""
    cuentas_rep = -con.execute(sin_liq, ("477", desde, hasta)).fetchone()[0]
    cuentas_sop = con.execute(sin_liq, ("472", desde, hasta)).fetchone()[0]
    return {
        "repercutido": sorted(repercutido.items(), key=lambda kv: _orden_pct(kv[0])),
        "casillas": casillas, "otros_tipos": otros_tipos,
        "soportado": soportado,
        "soportado_por_tipo": sorted(soportado_tipo.items(), key=lambda kv: _orden_pct(kv[0])),
        "total_repercutido": total_rep, "total_deducible": deducible, "resultado": total_rep - deducible,
        "cuentas_repercutido": cuentas_rep, "cuentas_soportado": cuentas_sop,
        "descuadre": cuentas_rep != total_rep or cuentas_sop != deducible,
    }


def resumen_anual_iva(con, anio: int) -> dict:
    """Lo que hace falta para el 390: el año entero y cada trimestre."""
    return {"anio": anio, "total": iva_por_tipos(con, f"{anio}-01-01", f"{anio}-12-31"),
            "trimestres": [(t, iva_por_tipos(con, *trimestre_fechas(t))) for t in (f"{anio}-{n}T" for n in range(1, 5))]}


def libro_registro(con, lado: str, desde: str, hasta: str):
    """Libro registro de facturas emitidas (repercutido) o recibidas (soportado): una fila por tipo de IVA.

    Las compras con inversión del sujeto pasivo van solo en el de recibidas, con la cuota devengada
    (la que nos aplicamos) junto a la deducible. Las importaciones, con el DUA como documento.
    """
    return con.execute(
        """SELECT o.id AS op_id, o.tipo, o.fecha, o.referencia, o.concepto, t.nombre AS tercero, t.nif, t.pais,
                  l.base_cent, l.pct, l.cuota_cent, l.deducible, l.inversion, l.regimen, o.importe_cent,
                  (SELECT SUM(r.cuota_cent) FROM iva_lineas r WHERE r.operacion_id = l.operacion_id
                     AND r.lado = 'repercutido' AND r.pct = l.pct AND r.regimen = l.regimen
                     AND l.lado = 'soportado') AS cuota_devengada
           FROM iva_lineas l JOIN operaciones o ON o.id = l.operacion_id LEFT JOIN terceros t ON t.id = o.tercero_id
           WHERE o.estado = 'activa' AND l.lado = ? AND l.fecha BETWEEN ? AND ?
             AND (l.lado = 'soportado' OR l.regimen = 'interior')
           ORDER BY o.fecha, o.referencia""", (lado, desde, hasta)).fetchall()

def rellenar_iva_lineas(con) -> int:
    """Crea las líneas de IVA (y los bienes de inversión) de operaciones apuntadas antes de existir esas tablas."""
    n = 0
    ops = con.execute(
        """SELECT o.* FROM operaciones o WHERE o.tipo IN ('factura_emitida', 'gasto_factura') AND o.estado = 'activa'
           AND NOT EXISTS (SELECT 1 FROM iva_lineas l WHERE l.operacion_id = o.id)""").fetchall()
    for o in ops:
        d = json.loads(o["datos"] or "{}")
        apuntes = con.execute("SELECT cuenta, debe_cent, haber_cent FROM apuntes WHERE asiento_id = ?",
                              (o["asiento_id"],)).fetchall()

        def suma(cuenta, lado):
            return sum(a[lado] for a in apuntes if a["cuenta"] == cuenta)

        try:
            pct = _pct(d.get("iva_pct"), "IVA")
        except DatoInvalido:
            pct = D(0)
        if o["tipo"] == "factura_emitida":
            linea = _linea_iva("repercutido", suma("705", "haber_cent"), pct, suma("477", "haber_cent"))
        else:
            tipo_gasto = d.get("tipo_gasto") or ""
            coste, cuota = suma(tipo_gasto, "debe_cent"), suma("472", "debe_cent")
            deducible = o["grupo"] != "exenta"
            base = coste if deducible else _r(D(coste) / (1 + pct))
            if not deducible:
                cuota = coste - base
            inversion = tipo_gasto in CLASES_BIEN
            linea = _linea_iva("soportado", base, pct, cuota, deducible, inversion)
            if inversion and not con.execute("SELECT 1 FROM bienes WHERE operacion_id = ?", (o["id"],)).fetchone():
                _insertar_bien(con, o["id"], o["concepto"], tipo_gasto, o["fecha"], coste)
        con.execute("INSERT INTO iva_lineas (id, operacion_id, lado, fecha, base_cent, pct, cuota_cent, deducible,"
                    " inversion) VALUES (?,?,?,?,?,?,?,?,?)",
                    (nuevo_id(), o["id"], linea["lado"], o["fecha"], linea["base_cent"], linea["pct"],
                     linea["cuota_cent"], linea["deducible"], linea["inversion"]))
        n += 1
    return n
