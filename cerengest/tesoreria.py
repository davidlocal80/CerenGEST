"""Previsión de tesorería e impuestos (P11, tareas 1, 2 y 5).

Todo es una estimación, y así se dice en pantalla. Parte del saldo de los bancos de hoy y suma, cada una en su fecha
esperada:
- entradas: facturas por cobrar según su vencimiento (las vencidas, en la semana actual y marcadas como dudosas) y los
  cobros esperados de los hitos (`hitos.cobros_esperados`, la misma función del resumen);
- salidas: gastos pendientes de pago según su vencimiento, las facturas periódicas que se esperan
  (`recurrentes.previstas`), las retiradas habituales de los socios (media de los últimos 6 meses o la cifra escrita)
  y los impuestos (303 y 111 del trimestre anterior sin presentar y del actual, calculados a hoy).
La provisión del 20 % de cada socio (acuerdo entre socios) es solo información: no genera asientos.
"""

from __future__ import annotations

import calendar
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal

from . import operaciones as op
from .bd import ahora, transaccion
from .contabilidad import a_centimos
from .terceros import DatoInvalido

D = Decimal
COLCHON_CENT = 300000            # 3.000 € (a confirmar con David)
SEMANAS, MESES = 12, 6
AVISO_IMPUESTO_DIAS = 15
PROVISION_SOCIOS = D("0.20")


# --- Ajustes ----------------------------------------------------------------------------------------------------------

def ajuste(con, clave: str) -> int | None:
    fila = con.execute("SELECT valor FROM tesoreria_ajustes WHERE clave = ?", (clave,)).fetchone()
    return fila["valor"] if fila else None


def guardar_ajustes(con, colchon: str | None, retiradas_mes: str | None) -> None:
    """Colchón mínimo y retiradas de los socios al mes (vacío = las de CerenGEST: 3.000 € y la media de 6 meses)."""
    valores = {}
    for clave, texto, campo in (("colchon_cent", colchon, "colchon"), ("retiradas_mes_cent", retiradas_mes, "retiradas")):
        texto = (texto or "").strip()
        try:
            valores[clave] = a_centimos(texto) if texto else None
        except DatoInvalido as exc:
            raise DatoInvalido(str(exc), campo=campo) from exc
        if valores[clave] is not None and valores[clave] < 0:
            raise DatoInvalido("No puede ser negativo.", campo=campo)
    with transaccion(con):
        for clave, valor in valores.items():
            con.execute("INSERT INTO tesoreria_ajustes (clave, valor, modificado) VALUES (?,?,?) ON CONFLICT (clave)"
                        " DO UPDATE SET valor = excluded.valor, modificado = excluded.modificado",
                        (clave, valor, ahora()))


def colchon(con) -> int:
    v = ajuste(con, "colchon_cent")
    return COLCHON_CENT if v is None else v


def retiradas_media(con, hoy: date) -> int:
    """Lo que se llevan los socios al mes (repartos y retiradas, no préstamos), de media en los últimos 6 meses."""
    desde = _sumar_meses(date(hoy.year, hoy.month, 1), -6)
    total = con.execute(
        """SELECT COALESCE(SUM(importe_cent), 0) FROM operaciones WHERE tipo = 'socio_retira' AND estado = 'activa'
           AND fecha >= ? AND fecha < ? AND COALESCE(json_extract(datos, '$.corriente'), '') = ''""",
        (desde.isoformat(), date(hoy.year, hoy.month, 1).isoformat())).fetchone()[0]
    return int((D(total) / 6).quantize(D(1), rounding=ROUND_HALF_UP))


def retiradas_mes(con, hoy: date) -> int:
    v = ajuste(con, "retiradas_mes_cent")
    return retiradas_media(con, hoy) if v is None else v


def _sumar_meses(d: date, n: int) -> date:
    m = d.month - 1 + n
    return date(d.year + m // 12, m % 12 + 1, 1)


def _fin_de_mes(d: date) -> date:
    return date(d.year, d.month, calendar.monthrange(d.year, d.month)[1])


# --- Impuestos --------------------------------------------------------------------------------------------------------

def _trimestre(d: date) -> tuple[int, str]:
    return d.year, f"{(d.month - 1) // 3 + 1}T"


def _anterior(anio: int, per: str) -> tuple[int, str]:
    n = int(per[0])
    return (anio, f"{n - 1}T") if n > 1 else (anio - 1, "4T")


def impuestos(con, hoy: date | None = None) -> list[dict]:
    """303 y 111 que quedan por pagar (el trimestre anterior si no está presentado, y el actual calculado a hoy) y,
    en enero, los resúmenes anuales del año anterior (sin pago)."""
    from . import calendario_fiscal as cf
    from . import modelos as md

    hoy = hoy or date.today()
    actual = _trimestre(hoy)
    lista = []
    for anio, per in (_anterior(*actual), actual):
        fechas = {(m, p): f for m, p, f in cf.del_ejercicio(con, anio)}
        for modelo, casilla in (("303", "71"), ("111", "30")):
            if (modelo, per) not in fechas:
                continue
            v = md.vigente(con, modelo, anio, per)
            if v is not None and v["estado"] == "presentado":
                continue
            importe = max(md.borrador(con, modelo, anio, per).casillas.get(casilla, 0), 0)
            limite = date.fromisoformat(fechas[(modelo, per)])
            lista.append({"modelo": modelo, "ejercicio": anio, "periodo": per, "limite": limite,
                          "fecha": max(limite, hoy), "importe": importe, "vencido": limite < hoy,
                          "en_curso": (anio, per) == actual, "informativo": False,
                          "texto": f"Modelo {modelo} {per} {anio}" + (" (calculado a hoy)" if (anio, per) == actual
                                                                       else "")})
    if hoy.month == 1:
        for modelo, per, f in cf.del_ejercicio(con, hoy.year - 1):
            if per == "0A" and date.fromisoformat(f) >= hoy:
                v = md.vigente(con, modelo, hoy.year - 1, per)
                if v is None or v["estado"] != "presentado":
                    lista.append({"modelo": modelo, "ejercicio": hoy.year - 1, "periodo": per,
                                  "limite": date.fromisoformat(f), "fecha": date.fromisoformat(f), "importe": 0,
                                  "vencido": False, "en_curso": False, "informativo": True,
                                  "texto": f"Modelo {modelo} de {hoy.year - 1} (sin pago)"})
    return sorted(lista, key=lambda x: (x["fecha"], x["modelo"]))


def provision_socios(con, hoy: date | None = None) -> list[dict]:
    """Por socio: el 20 % de su rendimiento atribuido en lo que va de año, lo ya cobrado a cuenta y lo que falta.

    Es el acuerdo entre socios (CEREN les paga lo que pagaría una sociedad); solo información."""
    from . import modelos as md

    hoy = hoy or date.today()
    _, hasta = op.trimestre_fechas(f"{hoy.year}-{_trimestre(hoy)[1]}")
    lista = []
    for s in md.atribucion(con, f"{hoy.year}-01-01", hasta)["socios"]:
        provision = int((D(max(s["previo"], 0)) * PROVISION_SOCIOS).quantize(D(1), rounding=ROUND_HALF_UP))
        cobrado = op.cobrado_socio(con, s["socio"]["codigo"], hoy.year)
        lista.append({"socio": s["socio"]["nombre"], "rendimiento": s["previo"], "provision": provision,
                      "cobrado": cobrado, "falta": max(provision - cobrado, 0)})
    return lista


# --- Previsión --------------------------------------------------------------------------------------------------------

def lineas(con, hoy: date, hasta: date) -> list[dict]:
    """Entradas y salidas esperadas hasta `hasta`, cada una con su fecha (lo vencido, hoy) y de dónde sale."""
    from . import cobros, hitos, recurrentes, remesas

    salida = []

    def poner(fecha, clase, grupo, concepto, importe, dudosa=False):
        if importe and fecha <= hasta:
            salida.append({"fecha": max(fecha, hoy), "clase": clase, "grupo": grupo, "concepto": concepto,
                           "importe": importe, "dudosa": dudosa or fecha < hoy})

    for p in cobros.pendientes_con_vencimiento(con, hoy):
        f = p["factura"]
        poner(date.fromisoformat(p["vencimiento"]), "entrada", "Facturas por cobrar",
              f"{f['referencia']} · {f['tercero'] or ''}", p["pendiente"])
    esperados = hitos.cobros_esperados(con, hoy, meses=MESES + 1)
    for m in esperados["meses"]:
        for h in m["lineas"]:
            poner(date.fromisoformat(h["fecha"]), "entrada", "Hitos por facturar",
                  f"{h['codigo']} · {h['hito']}" + (" (fecha estimada)" if h["estimada"] else ""), h["total_cent"],
                  dudosa=h["estimada"])
    for p in remesas.pagables(con):
        g = p["gasto"]
        poner(date.fromisoformat(p["vencimiento"]), "salida", "Pagos a proveedores",
              f"{g['concepto']}" + (f" · {g['tercero']}" if g["tercero"] else ""), p["pendiente"])
    for r in con.execute("SELECT * FROM remesas WHERE clase = 'pago' AND estado = 'preparada'").fetchall():
        pendiente = sum(x["importe_cent"] for x in remesas.lineas_vivas(con, r["id"]) if x["viva"])
        poner(date.fromisoformat(r["fecha_cargo"]), "salida", "Pagos a proveedores",
              f"Remesa de transferencias ({r['n']} pagos)", pendiente)
    for r in recurrentes.previstas(con, hoy, hasta):
        poner(r["fecha"], "salida", "Facturas periódicas", f"{r['proveedor']} ({r['cada']}, importe habitual)",
              r["importe"], dudosa=True)
    mensual = retiradas_mes(con, hoy)
    mes = date(hoy.year, hoy.month, 1)
    while mes <= hasta:
        poner(_fin_de_mes(mes), "salida", "Retiradas de los socios", f"Habitual de {mes.month:02d}/{mes.year}",
              mensual, dudosa=True)
        mes = _sumar_meses(mes, 1)
    for i in impuestos(con, hoy):
        if not i["informativo"]:
            poner(i["fecha"], "salida", "Impuestos", i["texto"], i["importe"], dudosa=i["en_curso"])
    return sorted(salida, key=lambda x: (x["fecha"], x["clase"], x["concepto"]))


def _periodos(hoy: date) -> tuple[list[tuple[date, date]], list[tuple[date, date]]]:
    lunes = hoy - timedelta(days=hoy.weekday())
    semanas = [(lunes + timedelta(days=7 * i), lunes + timedelta(days=7 * i + 6)) for i in range(SEMANAS)]
    primero = date(hoy.year, hoy.month, 1)
    meses = [(_sumar_meses(primero, i), _fin_de_mes(_sumar_meses(primero, i))) for i in range(MESES)]
    return semanas, meses


def _tabla(periodos, todas, saldo):
    filas = []
    for desde, hasta in periodos:
        de = [x for x in todas if desde <= x["fecha"] <= hasta]
        entradas = sum(x["importe"] for x in de if x["clase"] == "entrada")
        salidas = sum(x["importe"] for x in de if x["clase"] == "salida")
        saldo += entradas - salidas
        filas.append({"desde": desde, "hasta": hasta, "entradas": entradas, "salidas": salidas, "saldo": saldo,
                      "lineas": de})
    return filas


def prevision(con, hoy: date | None = None) -> dict:
    """Saldo de partida y, por semanas (12) y meses (6), entradas, salidas y saldo previsto, con su detalle."""
    hoy = hoy or date.today()
    semanas, meses = _periodos(hoy)
    hasta = max(semanas[-1][1], meses[-1][1])
    todas = lineas(con, hoy, hasta)
    saldo = sum(op._movimiento(con, [op._cuenta_de(b)], "0000-01-01", hoy.isoformat())
                for b in op.bolsas(con, "banco"))
    por_semanas = _tabla(semanas, todas, saldo)
    por_meses = _tabla(meses, todas, saldo)
    minimo = min(por_semanas + por_meses, key=lambda f: f["saldo"])
    tope = colchon(con)
    return {"hoy": hoy, "saldo": saldo, "semanas": por_semanas, "meses": por_meses, "lineas": todas,
            "minimo": minimo["saldo"], "fecha_minimo": minimo["hasta"], "colchon": tope,
            "bajo_colchon": minimo["saldo"] < tope, "retiradas_mes": retiradas_mes(con, hoy),
            "retiradas_media": retiradas_media(con, hoy), "retiradas_escritas": ajuste(con, "retiradas_mes_cent") is not None}


def avisos(con, hoy: date | None = None) -> list[str]:
    """Para Inicio: saldo previsto bajo el colchón, impuesto a menos de 15 días y pagos vencidos."""
    from . import remesas

    hoy = hoy or date.today()
    salida = []
    p = prevision(con, hoy)
    if p["bajo_colchon"]:
        salida.append(f"El saldo previsto baja a {op._eur(p['minimo'])} € hacia el {p['fecha_minimo']:%d/%m/%Y}, "
                      f"por debajo del colchón de {op._eur(p['colchon'])} €.")
    for i in impuestos(con, hoy):
        if i["importe"] and not i["en_curso"] and (i["limite"] - hoy).days <= AVISO_IMPUESTO_DIAS:
            salida.append(f"{i['texto']}: {op._eur(i['importe'])} € hasta el {i['limite']:%d/%m/%Y}.")
    vencidos = [x for x in remesas.pagables(con) if x["vencimiento"] < hoy.isoformat()]
    if vencidos:
        salida.append(f"{len(vencidos)} pago{'s' if len(vencidos) > 1 else ''} a proveedores vencido"
                      f"{'s' if len(vencidos) > 1 else ''}: {op._eur(sum(x['pendiente'] for x in vencidos))} €.")
    return salida
