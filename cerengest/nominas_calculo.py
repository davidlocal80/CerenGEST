"""Cálculo de la nómina del mes (P13B): devengos según el convenio, bases y cuotas de la Seguridad Social, retención
de IRPF con el algoritmo de la AEAT y líquido. Es una propuesta: un socio la revisa y la apunta como «Nómina del mes»
(P13), que lleva el asiento, el 111 y el 190.

Reglas que sigue (las cifras, de las tablas del año; ver `nominas_tablas`):

- Días: un mes entero cuenta 30 días; un alta o una baja a mitad de mes, los días naturales en alta. Los días sin
  sueldo (permiso no retribuido) se restan.
- Tiempo parcial: coeficiente = horas semanales de la ficha ÷ horas de la jornada completa del convenio.
- Devengos: salario base (al mes, o al día por día natural), plus de convenio, pluses fijos y por día trabajado, el
  complemento de la ficha, el complemento hasta el salario mínimo si la tabla queda por debajo, las pagas extra
  (prorrateadas cada mes o en sus meses, proporcionales a lo trabajado en su periodo de devengo) y lo que se añada
  ese mes: por cantidades (horas extra, kilómetros, días de dieta y de teletrabajo, con los precios del convenio;
  P26, `nominas_cantidades`) y en euros (complemento salarial y atrasos).
- Base de contingencias comunes: lo cotizable del mes sin horas extra ni pagas, más la prorrata de las pagas, entre
  la base mínima del grupo y el tope. Base de AT y EP (también desempleo, FOGASA y FP): la anterior más las horas
  extra. Cuota de solidaridad sobre lo que pasa del tope.
- Becarios: prácticas no remuneradas, solo la cotización por día (con la reducción); remuneradas, como un trabajador
  pero sin desempleo, FOGASA, FP, MEI ni solidaridad.
- IRPF: retribuciones del año = lo ya cobrado + este mes + lo previsible hasta diciembre (o la baja). Si el tipo cambia
  respecto al del mes anterior, se regulariza (lo que falta de la cuota entre lo que falta por cobrar).

Fuera: incapacidad temporal, finiquito con vacaciones no disfrutadas, antigüedad automática (se escriben como
complemento) y embargos.
"""

from __future__ import annotations

import calendar
import json
import re
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal

from . import irpf_retencion as irpf
from . import formato
from . import fechas
from . import nominas_tablas as nt
from .personal import obtener
from .terceros import DatoInvalido

D = Decimal
CERO = D(0)

# Lo que se añade en euros en un mes: (etiqueta, cotiza a la SS, tributa en IRPF, clave CRA, I/E). Desde P26, horas
# extra, kilometraje, dietas y teletrabajo van por cantidades (`nominas_cantidades`).
EXTRAS = {
    "complemento": ("Complemento salarial", True, True, "0001", "I"),
    "atrasos": ("Atrasos del convenio", True, True, "0009", "I"),
}


def cent(x: Decimal) -> int:
    return int((x * 100).quantize(D(1), rounding=ROUND_HALF_UP))


def eur(c: int | None) -> Decimal:
    return D(c or 0) / 100


def _r(x: Decimal) -> Decimal:
    return x.quantize(D("0.01"), rounding=ROUND_HALF_UP)


def _mes(mes: str) -> tuple[date, date]:
    if not re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", mes or ""):
        raise DatoInvalido("Mes no válido (AAAA-MM).", campo="mes")
    return fechas.dias_del_mes(mes)


def _solape(a: date, b: date, desde: date, hasta: date | None) -> int:
    ini, fin = max(a, desde), min(b, hasta or b)
    return max((fin - ini).days + 1, 0)


def _laborables(a: date, b: date) -> int:
    n, d = 0, a
    while d <= b:
        n += d.weekday() < 5
        d += timedelta(days=1)
    return n


def datos_145(e) -> dict:
    try:
        return json.loads(e["datos_145"] or "{}")
    except (TypeError, ValueError):
        return {}


class _Contexto:
    """Lo que hace falta para calcular un mes: ficha, convenio, nivel y tablas del año."""

    def __init__(self, con, e, mes: str):
        self.con, self.e, self.mes = con, e, mes
        self.ini, self.fin = _mes(mes)
        self.anio = self.ini.year
        self.alta = date.fromisoformat(e["fecha_alta"])
        self.baja = date.fromisoformat(e["fecha_baja"]) if e["fecha_baja"] else None
        if self.alta > self.fin or (self.baja and self.baja < self.ini):
            raise DatoInvalido(f"{e['nombre']} no estaba de alta en {mes}.", campo="mes")
        self.becario = e["clase"] == "becario"
        self.no_remunerado = self.becario and not e["practicas_remuneradas"]
        self.avisos: list[str] = []
        self.n = lambda clave: nt.numero(con, self.anio, clave)
        if self.no_remunerado:
            return
        if not e["convenio_id"] or not e["nivel"]:
            raise DatoInvalido("Falta el convenio y el nivel en la ficha de personal.", campo="convenio_id")
        if not e["grupo_cotizacion"]:
            raise DatoInvalido("Falta el grupo de cotización en la ficha de personal.", campo="grupo_cotizacion")
        self.convenio = nt.convenio(con, e["convenio_id"])
        self.nivel = nt.nivel(con, e["convenio_id"], self.anio, e["nivel"])
        for cosa, fila in (("El convenio", self.convenio), (f"La tabla de {self.anio} de este nivel", self.nivel)):
            if fila["estado"] == "revisar":
                self.avisos.append(f"{cosa} está {'marcado' if cosa == 'El convenio' else 'marcada'} «a revisar»: comprueba "
                                   "las cifras con el boletín.")
        horas = D(str(e["jornada_horas_semana"] or self.convenio["horas_semana"]))
        self.coef = min(horas / D(str(self.convenio["horas_semana"])), D(1))
        self.por_dias = bool(e["por_dias"] and self.nivel["base_dia_cent"]) or not self.nivel["base_mes_cent"]
        self.meses_pagas = [int(x) for x in self.convenio["meses_pagas"].split(",")]

    # --- importes de un mes entero a jornada completa ---
    def mes_completo(self) -> dict:
        """Salario mensual de referencia (sin pagas): para la paga extra si la tabla no la da y para el SMI."""
        niv, conv = self.nivel, self.convenio
        base = eur(niv["base_dia_cent"]) * 30 if self.por_dias else eur(niv["base_mes_cent"])
        plus_conv = eur(niv["plus_anual_cent"]) / 12
        if conv["plus_convenio_pct"]:
            plus_conv += base * (12 + len(self.meses_pagas)) * D(str(conv["plus_convenio_pct"])) / 100 / 12
        return {"base": base, "plus_convenio": plus_conv}

    def paga(self) -> Decimal:
        """Importe de cada paga extra a jornada completa (más el complemento hasta el SMI, si lo hay)."""
        p = eur(self.nivel["paga_extra_cent"]) if self.nivel["paga_extra_cent"] else self.mes_completo()["base"]
        return p + self.complemento_smi()

    def complemento_smi(self) -> Decimal:
        """Si lo del convenio al año queda por debajo del salario mínimo (14 pagas), lo que falta, por paga."""
        try:
            smi = self.n("smi_mes")
        except DatoInvalido:
            return CERO
        m = self.mes_completo()
        pagas = eur(self.nivel["paga_extra_cent"]) if self.nivel["paga_extra_cent"] else m["base"]
        anual = (m["base"] + m["plus_convenio"] + eur(self.nivel["plus_mes_cent"])) * 12 + pagas * len(self.meses_pagas)
        falta = smi * 14 - anual
        return _r(falta / 14) if falta > 0 else CERO

    def fraccion_paga(self, mes_paga: int, hasta: date | None = None) -> Decimal:
        """Parte devengada de la paga de ese mes: días en alta dentro de su periodo de devengo (el semestre natural,
        o los doce meses anteriores) entre los días del periodo."""
        anio = self.anio
        if self.convenio["devengo_pagas"] == "anual":
            fin = date(anio, mes_paga, calendar.monthrange(anio, mes_paga)[1])
            ini = date(anio - 1, mes_paga, 1) + timedelta(days=calendar.monthrange(anio - 1, mes_paga)[1])
        elif mes_paga <= 7 and mes_paga != 12:
            ini, fin = date(anio, 1, 1), date(anio, 6, 30)
        else:
            ini, fin = date(anio, 7, 1), date(anio, 12, 31)
        tope = min(self.baja or fin, hasta or fin)
        dias = _solape(ini, fin, self.alta, tope)
        return D(dias) / D((fin - ini).days + 1)


def salario_convenio(con, id_c: str, nivel: str, anio: int, horas=None, por_dias: bool = False) -> dict:
    """Lo que paga el convenio en un año a ese nivel y con esa jornada (horas a la semana; vacío = la completa).

    Sale de las mismas piezas que la nómina del mes (`_Contexto`): salario base, plus de convenio, pluses fijos, el
    complemento hasta el salario mínimo y las pagas extra. Los pluses por día trabajado se cuentan con los días
    laborables del año (de lunes a viernes), así que en los convenios por días el total es aproximado."""
    e = {"nombre": "", "fecha_alta": f"{int(anio)}-01-01", "fecha_baja": None, "clase": "empleado",
         "practicas_remuneradas": 0, "convenio_id": id_c, "nivel": nivel, "grupo_cotizacion": 1,
         "jornada_horas_semana": horas or None, "por_dias": 1 if por_dias else 0}
    ctx = _Contexto(con, e, f"{int(anio)}-01")
    niv, coef = ctx.nivel, ctx.coef
    ref = ctx.mes_completo()
    smi = ctx.complemento_smi()
    paga = ctx.paga()
    n_pagas = len(ctx.meses_pagas)
    ini, fin = date(int(anio), 1, 1), date(int(anio), 12, 31)
    base_anual = eur(niv["base_dia_cent"]) * ((fin - ini).days + 1) if ctx.por_dias else ref["base"] * 12
    pluses_mes = pluses_dia = CERO
    if niv["plus_mes_cent"] and not ctx.por_dias:
        pluses_mes = eur(niv["plus_mes_cent"])
    elif niv["plus_dia_cent"]:
        pluses_dia = eur(niv["plus_dia_cent"]) * _laborables(ini, fin)
    escalable = base_anual + (ref["plus_convenio"] + pluses_mes + smi) * 12 + paga * n_pagas
    anual = _r(escalable * coef + pluses_dia)
    revisar = ctx.convenio["estado"] == "revisar" or niv["estado"] == "revisar"
    return {"anio": int(anio), "convenio": ctx.convenio["nombre"], "nivel": niv["nivel"],
            "descripcion": niv["descripcion"], "horas_convenio": D(str(ctx.convenio["horas_semana"])),
            "coef": coef, "parcial": coef < 1, "por_dias": ctx.por_dias,
            "base_mes": _r(ref["base"] * coef), "plus_mes": _r((ref["plus_convenio"] + pluses_mes) * coef),
            "smi_mes": _r(smi * coef), "paga": _r(paga * coef), "pagas": n_pagas, "pluses_dia": _r(pluses_dia),
            "anual": anual, "anual_cent": cent(anual), "escalable_cent": cent(escalable),
            "pluses_dia_cent": cent(pluses_dia), "revisar": revisar,
            "grupo": niv["grupo_cotizacion"], "categorias": nt.categorias_de(niv)}


def mejora_sobre_convenio(con, e, anio: int) -> dict | None:
    """Con un salario anual pactado en la ficha: lo que falta para llegar a él desde el convenio del año y el
    complemento fijo, repartido en los doce meses (la «mejora voluntaria»). None sin salario pactado o sin convenio.

    El pactado es el total fijo del año: el complemento fijo cuenta dentro de él (decisión de David, 24/11/2026). Si
    un año sube la tabla y el convenio pasa del pactado, se paga el convenio y se avisa."""
    if not e["salario_anual_cent"] or not e["convenio_id"] or not e["nivel"]:
        return None
    if e["clase"] == "becario" and not e["practicas_remuneradas"]:
        return None
    conv = salario_convenio(con, e["convenio_id"], e["nivel"], anio, e["jornada_horas_semana"], bool(e["por_dias"]))
    pactado = eur(e["salario_anual_cent"])
    complemento = eur(e["complemento_mes_cent"]) * 12
    falta = pactado - conv["anual"] - complemento
    return {"convenio": conv, "pactado": pactado, "complemento_anual": complemento,
            "mes": _r(falta / 12) if falta > 0 else CERO, "por_debajo": pactado < conv["anual"]}


def calcular(con, id_e: str, mes: str, entradas: dict | None = None) -> dict:
    """La nómina de un mes. `entradas`: dias_sin_sueldo, dias_trabajados (pluses por día), las cantidades del mes
    (`nominas_cantidades.CAMPOS`) y los conceptos de EXTRAS con su importe (texto)."""
    from . import nominas_cantidades as nq
    from .contabilidad import a_centimos

    entradas = entradas or {}
    e = obtener(con, id_e)
    ctx = _Contexto(con, e, mes)
    dias_alta = _solape(ctx.ini, ctx.fin, ctx.alta, ctx.baja)
    mes_entero = dias_alta == (ctx.fin - ctx.ini).days + 1
    try:
        sin_sueldo = int(entradas.get("dias_sin_sueldo") or 0)
    except ValueError as exc:
        raise DatoInvalido("Días sin sueldo: un número.", campo="dias_sin_sueldo") from exc
    if not 0 <= sin_sueldo <= dias_alta:
        raise DatoInvalido("Los días sin sueldo no pueden pasar de los días en alta.", campo="dias_sin_sueldo")
    dias = (30 if mes_entero else dias_alta) - sin_sueldo
    dias = max(dias, 0)
    if ctx.no_remunerado:
        return _practicas_no_remuneradas(ctx, dias_alta, sin_sueldo)

    fraccion = D(dias) / 30
    coef = ctx.coef
    devengos: list[dict] = []

    def devengo(concepto, importe: Decimal, clase="salarial", cotiza=True, tributa=True, cra="0001", ie="I"):
        importe = _r(importe)
        if importe:
            devengos.append({"concepto": concepto, "importe_cent": cent(importe), "clase": clase, "cotiza": cotiza,
                             "tributa": tributa, "cra": cra, "ie": ie})

    niv = ctx.nivel
    ref = ctx.mes_completo()
    alta_ini, alta_fin = max(ctx.ini, ctx.alta), min(ctx.fin, ctx.baja or ctx.fin)
    if ctx.por_dias:
        dias_naturales = max(dias_alta - sin_sueldo, 0)
        devengo(f"Salario base ({dias_naturales} días × {eur(niv['base_dia_cent'])} €)",
                eur(niv["base_dia_cent"]) * dias_naturales * coef)
    else:
        devengo("Salario base", eur(niv["base_mes_cent"]) * coef * fraccion)
    if ref["plus_convenio"]:
        devengo("Plus de convenio", ref["plus_convenio"] * coef * fraccion)
    texto_trab = str(entradas.get("dias_trabajados") or "").strip()
    try:
        dias_trab = int(texto_trab) if texto_trab else max(_laborables(alta_ini, alta_fin) - sin_sueldo, 0)
    except ValueError as exc:
        raise DatoInvalido("Días trabajados: un número.", campo="dias_trabajados") from exc
    if niv["plus_mes_cent"] and not ctx.por_dias:
        devengo("Pluses del convenio", eur(niv["plus_mes_cent"]) * coef * fraccion)
    elif niv["plus_dia_cent"]:
        devengo(f"Pluses por día trabajado ({dias_trab} días)", eur(niv["plus_dia_cent"]) * dias_trab, cra="0032")
    if e["complemento_mes_cent"]:
        devengo("Complemento personal", eur(e["complemento_mes_cent"]) * fraccion)
    mejora = mejora_sobre_convenio(con, e, ctx.anio)
    if mejora:
        if mejora["mes"]:
            devengo("Mejora voluntaria sobre convenio", mejora["mes"] * fraccion)
        if mejora["por_debajo"]:
            ctx.avisos.append(f"El salario pactado ({_eur(mejora['pactado'])} €) es menor que lo que paga el convenio "
                              f"en {ctx.anio} ({_eur(mejora['convenio']['anual'])} €): se paga el del convenio. "
                              "Corrígelo en la ficha.")
        elif not mejora["mes"] and mejora["complemento_anual"]:
            ctx.avisos.append("El salario pactado ya lo cubren el convenio y el complemento fijo: no lleva mejora.")
    smi = ctx.complemento_smi()
    if smi:
        devengo("Complemento hasta el salario mínimo", smi * coef * fraccion)
        ctx.avisos.append("La tabla del convenio queda por debajo del salario mínimo: se completa hasta él.")
    paga = ctx.paga()
    n_pagas = len(ctx.meses_pagas)
    prorrata_mes = _r(paga * n_pagas / 12 * coef * fraccion)
    if e["prorrata_pagas"]:
        devengo("Prorrata de las pagas extra", prorrata_mes, clase="prorrata", cra="0004")
    else:
        m = ctx.ini.month
        if m in ctx.meses_pagas:
            devengo(f"Paga extra de {_NOMBRE_MES[m]}", paga * coef *
                    ctx.fraccion_paga(m), clase="paga", cra="0004")
        if ctx.baja and ctx.ini <= ctx.baja <= ctx.fin:
            for mp in ctx.meses_pagas:
                if mp > m:
                    devengo(f"Parte de la paga de {_NOMBRE_MES[mp]} (baja)", paga * coef * ctx.fraccion_paga(mp, ctx.baja),
                            clase="paga", cra="0004")
    for clave, (etiqueta, cotiza, tributa, cra, ie) in EXTRAS.items():
        texto = (entradas.get(clave) or "").strip()
        if texto:
            importe = eur(a_centimos(texto))
            devengo(etiqueta, importe, clase="salarial", cotiza=cotiza, tributa=tributa, cra=cra, ie=ie)
    cantidades = nq.devengos(ctx, entradas)
    devengos.extend(cantidades["devengos"])
    ctx.avisos.extend(cantidades["avisos"])

    # --- Seguridad Social ---
    n = ctx.n
    remuneracion = sum((eur(d["importe_cent"]) for d in devengos
                        if d["cotiza"] and d["clase"] in ("salarial", "sujeto")), CERO)
    horas_extra = sum((eur(d["importe_cent"]) for d in devengos if d["clase"] == "horas_extra"), CERO)
    horas_fm = sum((eur(d["importe_cent"]) for d in devengos if d["clase"] == "horas_extra_fm"), CERO)
    base_sin_tope = remuneracion + prorrata_mes
    grupo = int(e["grupo_cotizacion"])
    dias_cot = dias if not ctx.por_dias else max(dias_alta - sin_sueldo, 0)
    if grupo <= 7:
        minima = _r(n(f"base_min_{grupo}") * D(dias_cot) / 30 * coef)
    else:
        minima = _r(n(f"base_min_dia_{grupo}") * dias_cot * coef)
    maxima = _r(n("tope_max_mes") * D(dias_cot) / 30) if dias_cot < 30 else n("tope_max_mes")
    base_cc = min(max(_r(base_sin_tope), minima), maxima)
    base_at = min(max(_r(base_sin_tope + horas_extra + horas_fm), minima), maxima)
    if base_sin_tope < minima:
        ctx.avisos.append(f"La retribución cotizable ({_eur(base_sin_tope)} €) queda por debajo de la base mínima "
                          f"del grupo {grupo}: se cotiza por la mínima ({_eur(minima)} €).")
    temporal = "temporal" if e["temporal"] else "indefinido"
    trab, emp = [], []

    def cuota(lista, concepto, base, tipo):
        importe = _r(base * tipo / 100)
        if importe:
            lista.append({"concepto": concepto, "base_cent": cent(base), "tipo": str(tipo), "importe_cent": cent(importe)})

    cuota(trab, "Contingencias comunes", base_cc, n("cc_trabajador"))
    cuota(emp, "Contingencias comunes", base_cc, n("cc_empresa"))
    cuota(emp, "Accidentes de trabajo y enfermedades profesionales", base_at, n("at_it") + n("at_ims"))
    if not ctx.becario:
        cuota(trab, "Desempleo", base_at, n(f"desempleo_{temporal}_trabajador"))
        cuota(trab, "Formación profesional", base_at, n("fp_trabajador"))
        cuota(trab, "Mecanismo de equidad intergeneracional", base_cc, n("mei_trabajador"))
        cuota(emp, "Desempleo", base_at, n(f"desempleo_{temporal}_empresa"))
        cuota(emp, "FOGASA", base_at, n("fogasa"))
        cuota(emp, "Formación profesional", base_at, n("fp_empresa"))
        cuota(emp, "Mecanismo de equidad intergeneracional", base_cc, n("mei_empresa"))
        exceso = _r(base_sin_tope) - maxima
        if exceso > 0:
            tramos = ((D("0.10"), 1), (D("0.40"), 2), (None, 3))
            resto = exceso
            for ancho, k in tramos:
                parte = resto if ancho is None else min(resto, _r(maxima * ancho))
                if parte <= 0:
                    break
                cuota(trab, f"Cuota de solidaridad (tramo {k})", parte, n(f"solidaridad_{k}_trabajador"))
                cuota(emp, f"Cuota de solidaridad (tramo {k})", parte, n(f"solidaridad_{k}_empresa"))
                resto -= parte
    else:
        ctx.avisos.append("Prácticas remuneradas: cotizan como contrato formativo en alternancia (sin desempleo, "
                          "FOGASA, FP ni MEI). Comprueba en SILTRA las cuotas que salen.")
    if horas_extra:
        cuota(trab, "Horas extraordinarias", horas_extra, n("horas_extra_trabajador"))
        cuota(emp, "Horas extraordinarias", horas_extra, n("horas_extra_empresa"))
    if horas_fm:
        cuota(trab, "Horas extraordinarias por fuerza mayor", horas_fm, n("horas_extra_fm_trabajador"))
        cuota(emp, "Horas extraordinarias por fuerza mayor", horas_fm, n("horas_extra_fm_empresa"))
    ss_trab = sum(c["importe_cent"] for c in trab)
    ss_emp = sum(c["importe_cent"] for c in emp)

    # --- IRPF ---
    bruto = sum(d["importe_cent"] for d in devengos)
    tributable = sum(d["importe_cent"] for d in devengos if d["tributa"])
    ret = _retencion(ctx, tributable, ss_trab, devengos, fraccion)
    irpf_cent = cent(_r(eur(tributable) * ret["tipo"] / 100))
    liquido = bruto - ss_trab - irpf_cent
    cra = {}
    for d in devengos:
        cra[(d["cra"], d["ie"])] = cra.get((d["cra"], d["ie"]), 0) + d["importe_cent"]
    if not e["prorrata_pagas"]:
        # la Seguridad Social pide la prorrata de las pagas cada mes (CRA 0004), no la paga cuando se cobra
        cra.pop(("0004", "I"), None)
        cra[("0004", "I")] = cent(prorrata_mes)
    return {
        "empleado": e["id"], "nombre": e["nombre"], "mes": mes, "dias": dias, "dias_alta": dias_alta,
        "coeficiente": str(coef), "convenio": ctx.convenio["nombre"], "nivel": niv["nivel"],
        "nivel_descripcion": niv["descripcion"], "grupo": grupo, "devengos": devengos,
        "bases": {"cc_cent": cent(base_cc), "at_cent": cent(base_at), "prorrata_cent": cent(prorrata_mes),
                  "horas_extra_cent": cent(horas_extra + horas_fm), "minima_cent": cent(minima),
                  "maxima_cent": cent(maxima)},
        "cuotas_trabajador": trab, "cuotas_empresa": emp, "bruto_cent": bruto, "tributable_cent": tributable,
        "ss_trabajador_cent": ss_trab, "ss_empresa_cent": ss_emp, "irpf": {**ret, "tipo": str(ret["tipo"]),
                                                                            "pasos": {k: str(v) for k, v in
                                                                                      ret["pasos"].items()}},
        "irpf_cent": irpf_cent, "liquido_cent": liquido, "coste_cent": bruto + ss_emp,
        "cra": [{"concepto": k[0], "ie": k[1], "importe_cent": v} for k, v in sorted(cra.items()) if v],
        "avisos": ctx.avisos, "horas_extra_anio": cantidades["horas_anio"],
        "entradas": {**{k: v for k, v in entradas.items() if v not in (None, "") and k not in nq.CAMPOS},
                     **cantidades["entradas"]},
    }


_NOMBRE_MES = {1: "enero", 2: "febrero", 3: "marzo", 4: "abril", 5: "mayo", 6: "junio", 7: "julio", 8: "agosto",
               9: "septiembre", 10: "octubre", 11: "noviembre", 12: "diciembre"}


def _eur(x: Decimal) -> str:
    return formato.importe(cent(x))


def _anteriores(con, id_e: str, mes: str) -> list[dict]:
    """Nóminas ya apuntadas del mismo año, antes de este mes."""
    from .personal import nominas

    return [n for n in nominas(con, id_e, int(mes[:4])) if n["mes"] < mes]


def _retencion(ctx: _Contexto, tributable_mes: int, ss_mes: int, devengos: list[dict], fraccion: Decimal) -> dict:
    """Tipo de retención del mes: el del año con lo previsible y, si cambia respecto al anterior, regularizado."""
    e, con, anio = ctx.e, ctx.con, ctx.anio
    if not e["anio_nacimiento"]:
        raise DatoInvalido("Falta el año de nacimiento en la ficha (lo pide el cálculo de la retención).",
                           campo="anio_nacimiento")
    previas = _anteriores(con, e["id"], ctx.mes)
    percibido = sum(int(n.get("tributable_cent") or n["bruto_cent"]) for n in previas)
    retenido = sum(int(n.get("irpf_cent") or 0) for n in previas)
    cot_previas = sum(int(n.get("ss_trabajador_cent") or 0) for n in previas)
    # lo previsible: meses que faltan hasta diciembre o hasta la baja, con el mes ordinario y las pagas que faltan
    fin_anio = date(anio, 12, 31)
    ultimo = min(fin_anio, ctx.baja) if ctx.baja else fin_anio
    meses_restantes = max((ultimo.year - anio) * 12 + ultimo.month - ctx.ini.month, 0)
    ordinario = sum(d["importe_cent"] for d in devengos if d["tributa"] and d["clase"] in ("salarial", "prorrata")
                    and not d["concepto"].startswith(("Atrasos", "Complemento salarial")))
    ss_ordinario = ss_mes
    if fraccion and fraccion < 1:
        # mes incompleto (alta o días sin sueldo): los meses siguientes serán enteros
        ordinario, ss_ordinario = cent(eur(ordinario) / fraccion), cent(eur(ss_mes) / fraccion)
    pagas_futuras = CERO
    if not e["prorrata_pagas"]:
        for mp in ctx.meses_pagas:
            if mp > ctx.ini.month and mp <= ultimo.month:
                pagas_futuras += ctx.paga() * ctx.coef * ctx.fraccion_paga(mp)
    # meses de este año ya trabajados sin nómina en CerenGEST (empezó a usarse con el año avanzado): se cuentan como
    # el mes ordinario, y sus pagas, para que la retención sea la del año entero
    con_nomina = {n["mes"] for n in previas}
    primero = max(ctx.alta, date(anio, 1, 1))
    sin_nomina = [m for m in range(primero.month, ctx.ini.month) if f"{anio}-{m:02d}" not in con_nomina] \
        if primero.year == anio else list(range(1, ctx.ini.month))
    pagas_pasadas = CERO
    if sin_nomina:
        ctx.avisos.append(f"Faltan en CerenGEST las nóminas de {len(sin_nomina)} mes(es) de {anio} en que ya estaba "
                          "de alta: para la retención se cuentan como el mes ordinario. Para que sea exacta, apúntalas.")
        if not e["prorrata_pagas"]:
            for mp in ctx.meses_pagas:
                if mp in sin_nomina:
                    pagas_pasadas += ctx.paga() * ctx.coef * ctx.fraccion_paga(mp)
    retrib = (eur(percibido + tributable_mes) + eur(ordinario) * (meses_restantes + len(sin_nomina))
              + _r(pagas_futuras + pagas_pasadas))
    cotizaciones = eur(cot_previas + ss_mes) + eur(ss_ordinario) * (meses_restantes + len(sin_nomina))
    d145 = datos_145(e)
    datos = irpf.Datos(
        anio=anio, anio_nacimiento=int(e["anio_nacimiento"]), situacion=int(e["situacion_familiar"] or 3),
        retrib=_r(retrib), cotizaciones=_r(cotizaciones), contrato_menos_anio=e["contrato"] == 2,
        discapacidad=int(d145.get("discapacidad") or 0), movilidad_geografica=bool(d145.get("movilidad")),
        prestamo_vivienda=bool(d145.get("vivienda")),
        pension_compensatoria=D(str(d145.get("pension_compensatoria") or 0)),
        anualidades=D(str(d145.get("anualidades") or 0)),
        descendientes=[irpf.Descendiente(int(x["anio"]), int(x["adopcion"]) if x.get("adopcion") else None,
                                         bool(x.get("entero", True)), int(x.get("discapacidad") or 0))
                       for x in d145.get("descendientes") or []],
        ascendientes=[irpf.Ascendiente(int(x["anio"]), max(int(x.get("convivencia") or 1), 1),
                                       int(x.get("discapacidad") or 0)) for x in d145.get("ascendientes") or []])
    if datos.situacion == 1 and not [x for x in datos.descendientes if anio - x.anio < 25 or x.discapacidad]:
        raise DatoInvalido("La situación familiar 1 exige al menos un descendiente con derecho al mínimo.",
                           campo="situacion_familiar")
    t = irpf.tablas_desde(lambda c: ctx.n(c), lambda c: nt.valor(con, anio, c), anio)
    r = irpf.calcular(t, datos)
    tipo = r["tipo"]
    anterior = previas[-1].get("calculo", {}).get("irpf", {}).get("tipo") if previas else None
    if anterior is None and previas:
        anterior = str(_r(D(int(previas[-1].get("irpf_cent") or 0)) / max(int(previas[-1]["bruto_cent"]), 1) * 100))
    regularizado = False
    if previas and anterior is not None and D(anterior) != tipo:
        tipo = irpf.regularizar(t, datos, r, eur(percibido), eur(retenido))
        regularizado = True
    return {"tipo": tipo, "tipo_anual": str(r["tipo"]), "regularizado": regularizado, "retrib_cent": cent(datos.retrib),
            "cotizaciones_cent": cent(datos.cotizaciones), "percibido_cent": percibido, "retenido_cent": retenido,
            "cuota_cent": cent(r["cuota"]), "exento": r["exento"], "pasos": r["pasos"]}


def _practicas_no_remuneradas(ctx: _Contexto, dias_alta: int, sin_sueldo: int) -> dict:
    """Prácticas no remuneradas: solo la cotización de la empresa por cada día de prácticas (con la reducción)."""
    n = ctx.n
    fila = ctx.con.execute("SELECT dias FROM practicas_dias WHERE id = ?", (f"{ctx.e['id']}:{ctx.mes}",)).fetchone()
    if fila is None:
        raise DatoInvalido(f"Apunta antes los días de prácticas de {ctx.mes} (en la ficha del becario).", campo="mes")
    dias = int(fila["dias"])
    cc = min(n("practicas_cc_dia") * dias, n("practicas_cc_tope_mes"))
    cc_red = _r(cc * (100 - n("practicas_reduccion_cc")) / 100)
    at = _r(min(n("practicas_at_dia") * dias, n("practicas_at_tope_mes")))
    emp = [c for c in ({"concepto": f"Contingencias comunes ({dias} días, con la reducción del "
                                    f"{n('practicas_reduccion_cc')} %)", "base_cent": cent(cc), "tipo": "",
                        "importe_cent": cent(cc_red)},
                       {"concepto": f"Accidentes de trabajo ({dias} días)", "base_cent": 0, "tipo": "",
                        "importe_cent": cent(at)}) if c["importe_cent"]]
    ss_emp = sum(c["importe_cent"] for c in emp)
    return {"empleado": ctx.e["id"], "nombre": ctx.e["nombre"], "mes": ctx.mes, "dias": dias, "dias_alta": dias_alta,
            "coeficiente": "1", "convenio": "Prácticas no remuneradas", "nivel": "", "nivel_descripcion": "",
            "grupo": None, "devengos": [], "bases": {}, "cuotas_trabajador": [], "cuotas_empresa": emp,
            "bruto_cent": 0, "tributable_cent": 0, "ss_trabajador_cent": 0, "ss_empresa_cent": ss_emp,
            "irpf": None, "irpf_cent": 0, "liquido_cent": 0, "coste_cent": ss_emp, "cra": [],
            "avisos": ["Prácticas no remuneradas: no hay nómina, solo la cotización de la empresa."],
            "entradas": {}}
