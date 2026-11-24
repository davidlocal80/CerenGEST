"""Panel del estudio (P12): cómo va el estudio de un vistazo. Solo lee.

Cada bloque sale de la misma función que su pantalla de detalle (previsión de tesorería, cobros pendientes,
planificación…), así sus cifras coinciden con ella, y **solo se calcula si quien mira tiene el módulo del que salen
sus datos** (`niveles`: módulo → nivel). Sin `cifras`, además, no se calcula ningún bloque con dinero: es lo que usa
el modo pantalla de partida.

Bloques y módulo: tesorería, cobros, IVA, resultado y socios → `contabilidad`; presupuestos → `honorarios`; carga de
trabajo → `horas`; obras y plazos → `obra`. P18: producción frente a lo facturado → `honorarios` y `contabilidad`;
tareas abiertas y vencidas por persona → `obra`.
"""

from __future__ import annotations

from datetime import date, timedelta

from . import graficos

SEMANAS_CARGA = 8
MESES_TESORERIA = 3
DIAS_PLAZOS = 30
DIAS_SIN_RESPUESTA = 15
MESES = ("ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic")
BLOQUES_ECONOMICOS = ("tesoreria", "cobros", "iva", "resultado", "socios", "produccion")
MESES_PRODUCCION = 6


def _eur(cent: int) -> str:
    """Céntimos (entero) → «1.234,56 €». Sin `float`."""
    entero, dec = divmod(abs(int(cent)), 100)
    return ("-" if cent < 0 else "") + f"{entero:,}".replace(",", ".") + f",{dec:02d} €"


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

def presupuestos(con, hoy: date, filtro: str = "", params=(), *, cifras: bool = True) -> dict:
    """Presupuestos en curso (enviados sin respuesta y borradores) y tasa de aceptación del año, que es la fila
    de ese año en «Estadísticas comerciales»."""
    from . import comercial
    from . import registro_presupuestos as reg

    enviados = reg.filas(con, {"estado": "enviado"}, filtro, list(params), hoy=hoy)
    borradores = reg.filas(con, {"estado": "borrador"}, filtro, list(params), hoy=hoy)
    sin_respuesta = [f for f in enviados if (f["dias_sin_respuesta"] or 0) >= DIAS_SIN_RESPUESTA]
    return {"enviados": len(enviados), "borradores": len(borradores), "sin_respuesta": len(sin_respuesta),
            "base_enviados": reg.totales(enviados)["base_cent"] if cifras else None,
            "aceptacion": comercial.aceptacion(con, hoy.year, filtro, list(params))}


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


def produccion(con, hoy: date, filtro: str = "", params=()) -> dict:
    """P18: lo producido frente a lo facturado en los seis últimos meses y la obra en curso a final de este mes. Sale
    del mismo informe que «Producción del mes»."""
    from . import produccion as prod

    hasta = f"{hoy.year:04d}-{hoy.month:02d}"
    desde = hasta
    for _ in range(MESES_PRODUCCION - 1):
        desde = prod.mes_anterior(desde)
    d = prod.informe(con, desde, hasta, filtro, params)
    grupos = [(f"{MESES[int(m['mes'][5:]) - 1]} {m['mes'][2:4]}", [m["producido"], m["facturado"]],
               [_eur(m["producido"]), _eur(m["facturado"])]) for m in d["por_mes"]]
    return {"desde": desde, "hasta": hasta, "meses": d["por_mes"], "obra_en_curso": d["total"]["obra_en_curso"],
            "por_adelantado": d["total"]["por_adelantado"], "hay": bool(d["filas"]),
            "grafico": graficos.columnas(grupos, [("Producido", ""), ("Facturado", "b")]) if d["filas"] else None}


def tareas(con, hoy: date, filtro: str = "", params=()) -> dict:
    """P18: por persona, tareas abiertas y vencidas (las del tablero, con el alcance de quien mira)."""
    from . import tareas as tar

    sql = filtro.replace("e.id", "t.expediente_id")
    if sql:                    # quien solo ve lo asignado no ve las tareas sin expediente
        sql += " AND t.expediente_id IS NOT NULL"
    por_persona: dict[str, dict] = {}
    for t in tar.lista(con, sql, params, estados=tar.ABIERTAS):
        p = por_persona.setdefault(t["persona"] or "Sin asignar", {"nombre": t["persona"] or "Sin asignar",
                                                                   "abiertas": 0, "vencidas": 0})
        p["abiertas"] += 1
        p["vencidas"] += int(tar.vencida(t, hoy))
    personas = sorted(por_persona.values(), key=lambda p: (-p["vencidas"], p["nombre"]))
    return {"personas": personas, "vencidas": sum(p["vencidas"] for p in personas),
            "abiertas": sum(p["abiertas"] for p in personas)}


def oportunidades(con, hoy: date, filtro: str = "", params=(), *, cifras: bool = True,
                  usuario: str | None = None) -> dict:
    """P19: oportunidades por etapa y su importe ponderado (el mismo resumen que la pantalla «Oportunidades»). Sin
    `cifras`, solo cuántas hay."""
    from . import oportunidades as opo

    r = opo.resumen(opo.lista(con, filtro, params, hoy=hoy, usuario=usuario), hoy)
    etapas = [{"nombre": e["nombre"], "n": e["n"], "ponderado": e["ponderado"] if cifras else None}
              for e in r["por_etapa"]]
    return {"n": r["n"], "sin_accion": r["sin_accion"], "sin_contacto": r["sin_contacto"], "etapas": etapas,
            "importe": r["importe"] if cifras else None, "ponderado": r["ponderado"] if cifras else None,
            "por_mes": r["por_mes"] if cifras else [], "sin_fecha": r["sin_fecha"] if cifras else None,
            "grafico": graficos.barras([(e["nombre"], e["ponderado"] if cifras else e["n"],
                                         _eur(e["ponderado"]) if cifras else str(e["n"]), "") for e in etapas])
            if r["n"] else None}


# --- El panel entero -------------------------------------------------------------------------------------------------------

def datos(con, niveles: dict[str, int], *, filtro: str = "", params=(), hoy: date | None = None,
          cifras: bool = True, usuario: str | None = None) -> dict:
    """Los bloques que le tocan a quien tiene esos `niveles`. Un bloque que no le toca vale None.

    `filtro` y `params`: el alcance por expediente del usuario (`usuarios.filtro_expedientes`). `usuario`: para lo
    que se lee de su agenda (la próxima acción de las oportunidades); sin él, toda."""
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
        "oportunidades": oportunidades(con, hoy, filtro, params, cifras=cifras, usuario=usuario)
        if ve("honorarios") else None,
        "carga": carga(con, hoy, filtro, params) if ve("horas") else None,
        "obras": obras(con, hoy, filtro, params) if ve("obra") else None,
        "tareas": tareas(con, hoy, filtro, params) if ve("obra") else None,
        # lleva lo facturado y lo cobrado: como todo el dinero del panel, exige además la contabilidad
        "produccion": produccion(con, hoy, filtro, params) if dinero and ve("honorarios") else None,
    }
