"""Panel del estudio (P12): cómo va el estudio de un vistazo. Solo lee.

Cada bloque sale de la misma función que su pantalla de detalle (previsión de tesorería, cobros pendientes,
planificación…), así sus cifras coinciden con ella, y **solo se calcula si quien mira tiene el módulo del que salen
sus datos** (`niveles`: módulo → nivel). Sin `cifras`, además, no se calcula ningún bloque con dinero: es lo que usa
el modo pantalla de partida.

Bloques y módulo: tesorería, cobros, IVA, resultado y socios → `contabilidad`; presupuestos → `honorarios`; carga de
trabajo → `horas`; obras y plazos → `obra`.
"""

from __future__ import annotations

from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal

from . import graficos

SEMANAS_CARGA = 8
MESES_TESORERIA = 3
DIAS_PLAZOS = 30
DIAS_SIN_RESPUESTA = 15
MESES = ("ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic")
BLOQUES_ECONOMICOS = ("tesoreria", "cobros", "iva", "resultado", "socios")


def _eur(cent: int) -> str:
    """Céntimos (entero) → «1.234,56 €». Sin `float`."""
    entero, dec = divmod(abs(int(cent)), 100)
    return ("-" if cent < 0 else "") + f"{entero:,}".replace(",", ".") + f",{dec:02d} €"


def _pct(parte: int, total: int) -> Decimal | None:
    """Porcentaje con un decimal, o None si no hay sobre qué calcularlo."""
    if not total:
        return None
    return (Decimal(parte) * 100 / Decimal(total)).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)


# --- Bloques con dinero (módulo contabilidad) --------------------------------------------------------------------------

def tesoreria(con, hoy: date) -> dict:
    """Saldo en bancos y saldo previsto al final de cada uno de los tres próximos meses."""
    from . import tesoreria as tes

    p = tes.prevision(con, hoy)
    meses = [{"etiqueta": f"{MESES[m['desde'].month - 1]} {m['desde'].year % 100:02d}", "entradas": m["entradas"],
              "salidas": m["salidas"], "saldo": m["saldo"]} for m in p["meses"][:MESES_TESORERIA]]
    puntos = [("hoy", p["saldo"], _eur(p["saldo"]))] + [
        (f"{s['hasta'].day}/{s['hasta'].month}", s["saldo"], _eur(s["saldo"])) for s in p["semanas"]]
    return {"saldo": p["saldo"], "meses": meses, "colchon": p["colchon"], "minimo": p["minimo"],
            "fecha_minimo": p["fecha_minimo"], "bajo_colchon": p["bajo_colchon"],
            "grafico": graficos.linea(puntos, referencia=p["colchon"] or None,
                                      texto_referencia=f"Colchón: {_eur(p['colchon'])}", cada=2)}


def cobros(con, hoy: date) -> dict:
    """Lo pendiente de cobro por antigüedad."""
    from . import cobros as cob

    d = cob.deuda(con, hoy)
    tramos = [{"clave": k, "etiqueta": etiqueta, "importe": d["tramos"][k]} for k, etiqueta in cob.TRAMOS]
    return {"total": d["total"], "vencido": d["vencido"], "tramos": tramos, "clientes": len(d["clientes"]),
            "grafico": graficos.barras([(t["etiqueta"], t["importe"], _eur(t["importe"]),
                                         "" if t["clave"] == "sin_vencer" else "mal") for t in tramos])}


def iva(con, hoy: date) -> list[dict]:
    """IVA del trimestre en curso y del anterior, como en el resumen de la contabilidad."""
    from . import operaciones as op

    return [op.iva_trimestre(con, t) for t in op.trimestres_recientes(hoy, 2)]


def resultado(con, hoy: date) -> dict:
    """Resultado del año hasta hoy frente al del año anterior en los mismos meses."""
    from . import informes_contables as inf

    r = inf.resultado_mensual(con, hoy.year, hoy)
    pasados = [{**m, "etiqueta": MESES[m["mes"] - 1]} for m in r["meses"] if not m["futuro"]]
    anterior_a_hoy = r["meses"][hoy.month - 1]["anterior_acumulado"]
    grupos = [(MESES[m["mes"] - 1], [None if m["futuro"] else m["resultado"], m["anterior"]],
               ["" if m["futuro"] else _eur(m["resultado"]), _eur(m["anterior"])]) for m in r["meses"]]
    return {"anio": hoy.year, "ingresos": r["ingresos"], "gastos": r["gastos"], "resultado": r["resultado"],
            "anterior_a_hoy": anterior_a_hoy, "anterior_anio": r["anterior"],
            "diferencia": r["resultado"] - anterior_a_hoy, "meses": pasados,
            "grafico": graficos.columnas(grupos, [(str(hoy.year), ""), (str(hoy.year - 1), "b")])}


def socios(con, hoy: date) -> list[dict]:
    """Por socio: su parte del beneficio de lo que va de año, lo cobrado a cuenta y su cuenta corriente."""
    from . import operaciones as op
    from . import tesoreria as tes

    corriente = {s["nombre"].rsplit(" · ", 1)[0]: s for s in op.saldos(con, hoy.year)
                 if s["clase"] == "socio" and s["nombre"].endswith("cuenta corriente")}
    lista = []
    for s in tes.provision_socios(con, hoy):
        c = corriente.get(s["socio"], {})
        lista.append({"socio": s["socio"], "beneficio": s["rendimiento"], "cobrado": s["cobrado"],
                      "corriente": c.get("importe", 0), "frase": c.get("frase", "en paz")})
    return lista


# --- Bloques de trabajo ----------------------------------------------------------------------------------------------------

def aceptacion(con, anio: int) -> dict:
    """Presupuestos decididos en el año (aceptados o rechazados; el último de cada expediente) y los aceptados."""
    from . import presupuestos as pres

    filas = pres.estadisticas(con, desde=f"{anio}-01-01")["procedencia"]
    decididos, aceptados = sum(f["presupuestos"] for f in filas), sum(f["aceptados"] for f in filas)
    return {"anio": anio, "decididos": decididos, "aceptados": aceptados, "pct": _pct(aceptados, decididos)}


def presupuestos(con, hoy: date, filtro: str = "", params=(), *, cifras: bool = True) -> dict:
    """Presupuestos en curso (enviados sin respuesta y borradores) y tasa de aceptación del año."""
    from . import registro_presupuestos as reg

    enviados = reg.filas(con, {"estado": "enviado"}, filtro, list(params), hoy=hoy)
    borradores = reg.filas(con, {"estado": "borrador"}, filtro, list(params), hoy=hoy)
    sin_respuesta = [f for f in enviados if (f["dias_sin_respuesta"] or 0) >= DIAS_SIN_RESPUESTA]
    return {"enviados": len(enviados), "borradores": len(borradores), "sin_respuesta": len(sin_respuesta),
            "base_enviados": reg.totales(enviados)["base_cent"] if cifras else None,
            "aceptacion": aceptacion(con, hoy.year)}


def carga(con, hoy: date, filtro: str = "", params=()) -> dict:
    """Carga de cada persona en las próximas ocho semanas (% de su capacidad) y encargos que no llegan a su fecha."""
    from . import carga_trabajo as ct
    from . import planificacion as pl

    plan = ct.plan(con, hoy, sql_alcance=filtro, params=list(params))
    semanas = pl.columnas(plan, "semanas")[:SEMANAS_CARGA]
    personas = [{"nombre": p.nombre, "carga": [pl.porcentaje(pl.carga_en(plan, p.id, c)) for c in semanas]}
                for p in plan.personas]
    grupos = [(c.etiqueta, [p["carga"][i] for p in personas],
               ["sin capacidad" if p["carga"][i] is None else f"{p['carga'][i]} %" for p in personas])
              for i, c in enumerate(semanas)]
    series = [(p["nombre"], ("", "b", "c", "d")[i % 4]) for i, p in enumerate(personas)]
    return {"semanas": [c.etiqueta for c in semanas], "personas": personas,
            "retrasos": [{"id": e.exp_id, "codigo": e.codigo, "titulo": e.titulo, "etiqueta": e.etiqueta}
                         for e in plan.encargos if e.aviso == "retraso"],
            "sin_responsable": len(plan.sin_responsable()),
            "grafico": graficos.columnas(grupos, series) if personas else None}


def obras(con, hoy: date, filtro: str = "", params=()) -> dict:
    """Obras en marcha y plazos pendientes de los próximos treinta días (y los ya vencidos)."""
    from . import obra, seguimiento

    en_marcha = [o for o in obra.obras(con, filtro, params) if o["estado_obra"] != "terminada"]
    plazos = seguimiento.plazos_pendientes(con, filtro, params, hasta=hoy + timedelta(days=DIAS_PLAZOS))
    return {"obras": en_marcha, "plazos": plazos,
            "vencidos": sum(1 for p in plazos if p["fecha"] < hoy.isoformat())}


# --- El panel entero -------------------------------------------------------------------------------------------------------

def datos(con, niveles: dict[str, int], *, filtro: str = "", params=(), hoy: date | None = None,
          cifras: bool = True) -> dict:
    """Los bloques que le tocan a quien tiene esos `niveles`. Un bloque que no le toca vale None.

    `filtro` y `params`: el alcance por expediente del usuario (`usuarios.filtro_expedientes`)."""
    hoy = hoy or date.today()

    def ve(modulo: str) -> bool:
        return niveles.get(modulo, 0) >= 1

    dinero = cifras and ve("contabilidad")
    return {
        "hoy": hoy, "cifras": cifras,
        "tesoreria": tesoreria(con, hoy) if dinero else None,
        "cobros": cobros(con, hoy) if dinero else None,
        "iva": iva(con, hoy) if dinero else None,
        "resultado": resultado(con, hoy) if dinero else None,
        "socios": socios(con, hoy) if dinero else None,
        "presupuestos": presupuestos(con, hoy, filtro, params, cifras=cifras) if ve("honorarios") else None,
        "carga": carga(con, hoy, filtro, params) if ve("horas") else None,
        "obras": obras(con, hoy, filtro, params) if ve("obra") else None,
    }
