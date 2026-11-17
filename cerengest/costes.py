"""Consolidación de fuentes de coste de construcción (PEM €/m²).

Cada fuente de referencias/costes_referencia.json se normaliza a PEM €/m² de hoy:
  valor_pem = valor / factor_pem (contrata → PEM) × IPC(hoy) / IPC(fecha de la fuente)
El módulo recomendado es la MEDIANA de las fuentes disponibles (un dato extremo no lo
arrastra) y se acompaña del mínimo, el máximo y el detalle de cada fuente.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from functools import lru_cache
from pathlib import Path
from statistics import median, quantiles

D = Decimal
ARCHIVO = Path(__file__).parent / "referencias" / "costes_referencia.json"
CALIDADES = {"basica": "Básica", "media": "Media", "alta": "Alta"}

# Tipología del estimador de PEM → clave de las fuentes
CLAVE_FUENTE = {
    "unifamiliar_aislada": "unifamiliar_aislada", "unifamiliar_pareada": "unifamiliar_hilera",
    "unifamiliar_hilera": "unifamiliar_hilera", "colectiva_abierta": "colectiva", "colectiva_manzana": "colectiva",
    "oficinas": "oficinas", "comercial_local": "oficinas", "nave_almacen": "nave", "nave_fabricacion": "nave",
    "garaje": "garaje",
}


@lru_cache(maxsize=1)
def datos() -> dict:
    return json.loads(ARCHIVO.read_text(encoding="utf-8"))


def _mes(m: str) -> int:
    a, mm = m.split("-")
    return int(a) * 12 + int(mm) - 1


def indice_ipc(mes: str) -> Decimal:
    """IPC interpolado linealmente entre los puntos conocidos (fuera de rango: el extremo)."""
    puntos = sorted((_mes(k), D(str(v))) for k, v in datos()["ipc"].items() if not k.startswith("_"))
    x = _mes(mes)
    if x <= puntos[0][0]:
        return puntos[0][1]
    if x >= puntos[-1][0]:
        return puntos[-1][1]
    for (x0, y0), (x1, y1) in zip(puntos, puntos[1:]):
        if x0 <= x <= x1:
            return y0 + (y1 - y0) * (x - x0) / (x1 - x0)
    return puntos[-1][1]


def factor_ipc(desde: str, hasta: str) -> Decimal:
    return indice_ipc(hasta) / indice_ipc(desde)


@dataclass
class Consolidado:
    valor: Decimal | None          # mediana
    minimo: Decimal | None
    maximo: Decimal | None
    fuentes: list[dict]
    p25: Decimal | None = None     # horquilla razonable: del primer al tercer cuartil
    p75: Decimal | None = None

    @property
    def n(self) -> int:
        return len(self.fuentes)


def _r(x) -> Decimal:
    return D(str(x)).quantize(D(1), rounding=ROUND_HALF_UP)


def _resumen(fuentes: list[dict]) -> Consolidado:
    if not fuentes:
        return Consolidado(None, None, None, [])
    vals = [f["pem"] for f in fuentes]
    if len(vals) >= 2:
        q1, _, q3 = quantiles(vals, n=4, method="inclusive")
    else:
        q1 = q3 = vals[0]
    return Consolidado(_r(median(vals)), _r(min(vals)), _r(max(vals)), sorted(fuentes, key=lambda f: f["pem"]),
                       _r(q1), _r(q3))


def principal(tipologia: str, calidad: str, hoy: date | None = None, obras: list[dict] | None = None) -> Consolidado:
    """€/m² de PEM de la parte principal (superficie distribuida) de una tipología.

    `obras`: costes reales de obras del estudio (obras_como_fuentes); cada obra de la misma
    tipología y calidad cuenta como una fuente más.
    """
    clave = CLAVE_FUENTE.get(tipologia, tipologia)
    hasta = (hoy or date.today()).strftime("%Y-%m")
    fuentes = [o for o in (obras or [])
               if CLAVE_FUENTE.get(o["tipologia"], o["tipologia"]) == clave and o["calidad"] == calidad]
    fuentes = [{**o, "actualizacion": factor_ipc(o["fecha"], hasta),
                "pem": _r(o["pem_base"] * factor_ipc(o["fecha"], hasta))} for o in fuentes]
    for f in datos()["fuentes"]:
        v = f["valores"].get(clave, {}).get(calidad)
        if v is None:
            continue
        pem = D(str(v)) / D(str(f["factor_pem"]))
        act = factor_ipc(f["fecha"], hasta) if f["actualizar_ipc"] else D(1)
        fuentes.append({"id": f["id"], "nombre": f["nombre"], "ambito": f["ambito"], "original": D(str(v)),
                        "tipo": f["tipo"], "actualizacion": act, "pem": _r(pem * act), "nota": f.get("nota", ""),
                        "url": f.get("url")})
    est = datos()["estudio"]["valores"].get(clave)
    if est is not None and calidad == "media":
        fuentes.append({"id": "estudio", "nombre": "Módulo que venía usando el estudio", "ambito": "PBE del estudio",
                        "original": D(est), "tipo": "PEM", "actualizacion": D(1), "pem": _r(est), "nota": "", "url": None})
    return _resumen(fuentes)


def partida(tipo: str, tipologia: str, calidad: str, hoy: date | None = None,
            obras: list[dict] | None = None) -> Consolidado:
    """€/m² recomendado para una partida del estimador (distribuida, no distribuida, rehabilitación...)."""
    if tipo == "distribuida":
        return principal(tipologia, calidad, hoy, obras)
    base = principal(tipologia, calidad, hoy, obras)
    fuentes = []
    if tipo == "no_distribuida":
        for f in datos()["fuentes"]:
            v = f["valores"].get("no_distribuida", {}).get(calidad)
            if v is not None:
                fuentes.append({"id": f["id"], "nombre": f["nombre"] + " (garaje en vivienda)", "ambito": f["ambito"],
                                "original": D(str(v)), "tipo": "PEM", "actualizacion": D(1), "pem": _r(v),
                                "nota": f.get("nota", ""), "url": f.get("url")})
    for p in datos()["proporciones"].get(tipo, []):
        if base.valor:
            fuentes.append({"id": p["id"], "nombre": p["nombre"], "ambito": "proporción sobre la parte principal",
                            "original": D(str(p["factor"])), "tipo": "proporción", "actualizacion": D(1),
                            "pem": _r(base.valor * D(str(p["factor"]))), "nota": "", "url": p.get("url")})
    if tipo == "garaje":
        fuentes += principal("garaje", calidad, hoy, obras).fuentes
    est = datos()["estudio"]["valores"].get(tipo)
    if est is not None and (calidad == "media" or tipo == "demolicion"):
        fuentes.append({"id": "estudio", "nombre": "Módulo que venía usando el estudio", "ambito": "PBE del estudio",
                        "original": D(est), "tipo": "PEM", "actualizacion": D(1), "pem": _r(est), "nota": "", "url": None})
    return _resumen(fuentes)


# --- Costes reales de obras del estudio --------------------------------------------------------

TIPOS_IMPORTE = {"PEM": "PEM (ejecución material)", "PEC": "Contrata sin IVA (PEM + GG + BI)",
                 "PEC_IVA": "Contrata con IVA"}
GG_BI = D("1.19")


def importe_a_pem(importe: Decimal, tipo_importe: str, iva_pct: Decimal = D(10)) -> Decimal:
    if tipo_importe == "PEM":
        return importe
    if tipo_importe == "PEC":
        return importe / GG_BI
    if tipo_importe == "PEC_IVA":
        return importe / (1 + iva_pct / 100) / GG_BI
    raise ValueError(f"Tipo de importe desconocido: {tipo_importe}.")


def registrar_obra(con, *, fecha: str, tipologia: str, calidad: str, superficie, importe, tipo_importe: str = "PEC",
                   iva_pct=10, expediente_id: str | None = None, codigo_ine: str | None = None,
                   origen: str | None = None, notas: str | None = None) -> str:
    """Apunta el coste real de una obra (se puede hacer en cualquier momento, también a posteriori)."""
    from .bd import ahora, nuevo_id, transaccion
    from .pem import TIPOLOGIAS
    from .terceros import DatoInvalido

    try:
        anio, mes = (int(x) for x in fecha[:7].split("-"))
        assert 1990 <= anio <= 2100 and 1 <= mes <= 12
    except Exception as exc:
        raise DatoInvalido("La fecha del precio debe ser AAAA-MM.") from exc
    if tipologia not in TIPOLOGIAS:
        raise DatoInvalido("Tipología desconocida.")
    if calidad not in CALIDADES:
        raise DatoInvalido("Calidad desconocida.")
    if tipo_importe not in TIPOS_IMPORTE:
        raise DatoInvalido("Tipo de importe desconocido.")
    sup, imp = D(str(superficie)), D(str(importe))
    if sup <= 0 or imp <= 0:
        raise DatoInvalido("La superficie y el importe deben ser mayores que cero.")
    importe_cent = int((imp * 100).quantize(D(1), rounding=ROUND_HALF_UP))
    id_o = nuevo_id()
    with transaccion(con):
        con.execute(
            "INSERT INTO obras_coste (id, expediente_id, fecha, codigo_ine, tipologia, calidad, superficie,"
            " importe_cent, tipo_importe, iva_pct, origen, notas, creado) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (id_o, expediente_id, f"{anio:04d}-{mes:02d}", codigo_ine, tipologia, calidad, float(sup),
             importe_cent, tipo_importe, str(D(str(iva_pct))), origen, notas, ahora()))
    return id_o


def borrar_obra(con, id_obra: str) -> None:
    from .bd import transaccion

    with transaccion(con):
        con.execute("DELETE FROM obras_coste WHERE id = ?", (id_obra,))


def obras(con):
    return con.execute(
        """SELECT o.*, e.codigo AS expediente FROM obras_coste o LEFT JOIN expedientes e ON e.id = o.expediente_id
           ORDER BY o.fecha DESC, o.creado DESC""").fetchall()


def obras_como_fuentes(con) -> list[dict]:
    """Cada obra registrada como fuente: PEM €/m² en su fecha (luego se actualiza con el IPC)."""
    from .pem import municipios

    lista = []
    for o in obras(con):
        pem_m2 = importe_a_pem(D(o["importe_cent"]) / 100, o["tipo_importe"], D(str(o["iva_pct"]))) / D(str(o["superficie"]))
        muni = municipios().get(o["codigo_ine"]) if o["codigo_ine"] else None
        lugar = muni["municipio"].title() if muni else "Castilla y León"
        lista.append({"id": f"obra_{o['id']}", "nombre": f"Obra del estudio {o['expediente'] or ''} ({o['fecha']})".replace("  ", " "),
                      "ambito": lugar, "original": D(o["importe_cent"]) / 100, "tipo": o["tipo_importe"],
                      "actualizacion": D(1), "pem_base": pem_m2, "fecha": o["fecha"], "tipologia": o["tipologia"],
                      "calidad": o["calidad"], "nota": f"{o['superficie']:g} m² · {TIPOS_IMPORTE[o['tipo_importe']]}"
                      + (f" · {o['notas']}" if o["notas"] else ""), "url": None, "obra": True})
    return lista


def tabla_recomendada(hoy: date | None = None) -> dict:
    """Módulos recomendados de todas las tipologías y calidades (para consulta)."""
    from .pem import TIPOLOGIAS

    return {t: {c: principal(t, c, hoy) for c in CALIDADES} for t in TIPOLOGIAS}
