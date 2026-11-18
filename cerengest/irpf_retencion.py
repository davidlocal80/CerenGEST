"""Tipo de retención de IRPF de los rendimientos del trabajo (P13B), según el «Algoritmo de cálculo de retenciones»
que publica la AEAT cada año (el de 2026, versión de 10/09/2026). Solo lo que aplica a un trabajador en activo del
estudio: sin Ceuta, Melilla ni La Palma, sin pensionistas ni desempleados y sin rendimientos irregulares.

Las cifras (escala, mínimos, límites…) no están aquí: vienen de las tablas de nóminas del año (`nominas_tablas`).
Las variables llevan el nombre del algoritmo (RETRIB, COTIZACIONES, RNT, MINPERFA…) para poder seguirlo con el
documento al lado.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import ROUND_DOWN, ROUND_HALF_UP, Decimal

D = Decimal
CERO = D(0)


def redondear(x: Decimal) -> Decimal:
    """REDONDEAR1 del algoritmo: al céntimo, 0,005 sube."""
    return x.quantize(D("0.01"), rounding=ROUND_HALF_UP)


def truncar(x: Decimal) -> Decimal:
    """TRUNCAR del algoritmo: al segundo decimal, sin redondear."""
    return x.quantize(D("0.01"), rounding=ROUND_DOWN)


@dataclass
class Descendiente:
    anio: int                      # año de nacimiento
    adopcion: int | None = None    # año de adopción o acogimiento
    entero: bool = True            # computado por entero (no lo comparte con el otro progenitor)
    discapacidad: int = 0          # 0 no; 1 del 33 % al 65 %; 2 ídem con ayuda de terceros o movilidad reducida; 3 65 % o más


@dataclass
class Ascendiente:
    anio: int
    convivencia: int = 1           # descendientes con los que convive (el mínimo se reparte entre ellos)
    discapacidad: int = 0


@dataclass
class Datos:
    """Los datos del perceptor (los del modelo 145) y las retribuciones del año."""
    anio: int                      # ejercicio
    anio_nacimiento: int
    situacion: int                 # 1, 2 o 3 (modelo 145)
    retrib: Decimal                # retribuciones íntegras anuales (RETRIB)
    cotizaciones: Decimal          # cotizaciones del trabajador a la Seguridad Social en el año (COTIZACIONES)
    contrato_menos_anio: bool = False
    discapacidad: int = 0          # del perceptor, como en Descendiente
    movilidad_geografica: bool = False
    prestamo_vivienda: bool = False
    pension_compensatoria: Decimal = CERO
    anualidades: Decimal = CERO
    descendientes: list[Descendiente] = field(default_factory=list)
    ascendientes: list[Ascendiente] = field(default_factory=list)


@dataclass
class Tablas:
    escala: list[tuple[Decimal, Decimal]]                # (desde, porcentaje)
    gastos_generales: Decimal
    gastos_movilidad: Decimal
    gastos_discapacidad: Decimal
    gastos_discapacidad_alta: Decimal
    red20: tuple                                          # (l1, imp1, l2, imp2, l3, coef1, coef2)
    minimo_personal: Decimal
    minimo_65: Decimal
    minimo_75: Decimal
    descendientes: list[Decimal]
    descendiente_menor_3: Decimal
    ascendiente_65: Decimal
    ascendiente_75: Decimal
    discapacidad: tuple[Decimal, Decimal, Decimal]        # 33-65, 65+, asistencia
    reduccion_hijos: Decimal
    exentos: dict[int, tuple[Decimal | None, Decimal, Decimal]]
    limite_pct: Decimal
    limite_retrib: Decimal
    vivienda: tuple[Decimal, Decimal]                     # (límite de retribuciones, %)
    anualidades: Decimal
    tipo_minimo_menos_anio: Decimal
    tipo_maximo: Decimal


def tablas_desde(numero, valor, anio: int) -> Tablas:
    """Lee las tablas del año con las funciones de `nominas_tablas` (numero(clave), valor(clave))."""
    def lista(clave):
        return [D(x) for x in valor(clave).split(";")]

    escala = []
    for tramo in valor("irpf_escala").split(";"):
        desde, pct = tramo.split(":")
        escala.append((D(desde), D(pct)))
    r = valor("irpf_red20").split(";")
    l1, i1 = (D(x) for x in r[0].split(":"))
    l2, i2 = (D(x) for x in r[1].split(":"))
    l3 = D(r[2].split(":")[0])
    exentos = {}
    for fila in valor("irpf_exentos").split(";"):
        s, a, b, c = fila.split(":")
        exentos[int(s)] = (D(a) or None, D(b), D(c))
    viv = valor("irpf_vivienda").split(":")
    disc = lista("irpf_discapacidad")
    return Tablas(escala, numero("irpf_gastos_generales"), numero("irpf_gastos_movilidad"),
                  numero("irpf_gastos_discapacidad"), numero("irpf_gastos_discapacidad_alta"),
                  (l1, i1, l2, i2, l3, D(r[3]), D(r[4])), numero("irpf_minimo_personal"), numero("irpf_minimo_65"),
                  numero("irpf_minimo_75"), lista("irpf_descendientes"), numero("irpf_descendiente_menor_3"),
                  numero("irpf_ascendiente_65"), numero("irpf_ascendiente_75"), (disc[0], disc[1], disc[2]),
                  numero("irpf_reduccion_hijos"), exentos, numero("irpf_limite_pct"), numero("irpf_limite_retrib"),
                  (D(viv[0]), D(viv[1])), numero("irpf_anualidades"), numero("irpf_tipo_minimo_menos_anio"),
                  numero("irpf_tipo_maximo"))


def escala(t: Tablas, base: Decimal) -> Decimal:
    """Función ESCALA: la tabla 2 aplicada a una base."""
    cuota = CERO
    for i, (desde, pct) in enumerate(t.escala):
        hasta = t.escala[i + 1][0] if i + 1 < len(t.escala) else None
        if base <= desde:
            break
        tramo = (min(base, hasta) if hasta is not None else base) - desde
        cuota += tramo * pct / 100
    return redondear(cuota)


def _alta(d: int) -> bool:
    """Discapacidad del 65 % o más, o del 33 % con ayuda de terceros o movilidad reducida."""
    return d in (2, 3)


def calcular(t: Tablas, d: Datos) -> dict:
    """Tipo de retención y cuota anual. Devuelve también los pasos, para enseñarlos."""
    anio = d.anio
    # Descendientes que dan derecho al mínimo: menores de 25 años o con discapacidad, ordenados de mayor a menor edad
    des = sorted((x for x in d.descendientes if anio - x.anio < 25 or x.discapacidad), key=lambda x: x.anio)
    numdes = len(des)
    asc = [x for x in d.ascendientes if anio - x.anio >= 65 or x.discapacidad]

    # Gastos deducibles
    otros = t.gastos_generales + (t.gastos_movilidad if d.movilidad_geografica else CERO)
    if _alta(d.discapacidad):
        otros += t.gastos_discapacidad_alta
    elif d.discapacidad == 1:
        otros += t.gastos_discapacidad
    neto = d.retrib - d.cotizaciones
    otros = CERO if neto < 0 else min(otros, neto)
    gastos = d.cotizaciones + otros
    # Rendimiento neto y reducción del art. 20
    rnt = max(d.retrib - d.cotizaciones, CERO)
    l1, i1, l2, i2, l3, c1, c2 = t.red20
    if rnt <= l1:
        red20 = i1
    elif rnt <= l2:
        red20 = i1 - c1 * (rnt - l1)
    elif rnt < l3:
        red20 = i2 - c2 * (rnt - l2)
    else:
        red20 = CERO
    red20 = redondear(red20)
    rntredu = max(rnt - otros - red20, CERO)
    hijos = t.reduccion_hijos if numdes > 2 else CERO
    redu = hijos + d.pension_compensatoria
    base = rntredu - redu if rntredu > redu else CERO

    # Mínimo personal y familiar
    edad = anio - d.anio_nacimiento
    mincon = t.minimo_personal + (t.minimo_65 if edad > 64 else CERO) + (t.minimo_75 if edad > 74 else CERO)
    mindesg = CERO
    for i, x in enumerate(des):
        importe = t.descendientes[min(i, len(t.descendientes) - 1)]
        mindesg += importe * (1 if x.entero else D("0.5"))
    mindesg = redondear(mindesg)
    mindes3 = CERO
    for x in des:
        if x.anio > anio - 3 or (x.adopcion and x.adopcion >= x.anio and x.adopcion > anio - 3):
            mindes3 += t.descendiente_menor_3 * (1 if x.entero else D("0.5"))
    mindes = mindesg + redondear(mindes3)
    as65 = redondear(sum((t.ascendiente_65 / x.convivencia for x in asc), CERO))
    as75 = redondear(sum((t.ascendiente_75 / x.convivencia for x in asc if anio - x.anio >= 75), CERO))
    minas = as65 + as75
    d33, d65, asis = t.discapacidad
    mindisc = (d65 if d.discapacidad == 3 else d33 if d.discapacidad in (1, 2) else CERO) + (asis if _alta(d.discapacidad)
                                                                                             else CERO)
    disdes = redondear(sum(((d65 if x.discapacidad == 3 else d33) * (1 if x.entero else D("0.5"))
                            for x in des if x.discapacidad), CERO))
    disas = redondear(sum(((d65 if x.discapacidad == 3 else d33) / x.convivencia for x in asc if x.discapacidad), CERO))
    asisdes = redondear(sum((asis * (1 if x.entero else D("0.5")) for x in des if _alta(x.discapacidad)), CERO))
    asisas = redondear(sum((asis / x.convivencia for x in asc if _alta(x.discapacidad)), CERO))
    minperfa = mincon + mindes + minas + mindisc + disdes + disas + asisdes + asisas

    pasos = {"RETRIB": d.retrib, "COTIZACIONES": d.cotizaciones, "OTROSGASTOS": otros, "GASTOS": gastos, "RNT": rnt,
             "RED20": red20, "RNTREDU": rntredu, "REDU": redu, "BASE": base, "MINPERFA": minperfa, "NUMDES": numdes}

    # Límite excluyente de retención (tabla 1)
    fila = t.exentos[d.situacion]
    limite_exento = fila[min(numdes, 2)]
    if limite_exento is not None and d.retrib <= limite_exento:
        return {"tipo": CERO, "cuota": CERO, "importe": CERO, "exento": True, "pasos": pasos, "minopago": CERO}

    if d.anualidades > 0 and base - d.anualidades > 0:
        cuota1 = escala(t, base - d.anualidades) + escala(t, d.anualidades)
        cuota2 = escala(t, minperfa + t.anualidades)
    else:
        cuota1 = escala(t, base)
        cuota2 = escala(t, minperfa)
    cuota = cuota1 - cuota2 if cuota1 > cuota2 else CERO
    if d.retrib <= t.limite_retrib and limite_exento is not None:
        limite = (d.retrib - limite_exento) * t.limite_pct / 100
        if cuota > limite:
            cuota = limite
    cuota = redondear(cuota)
    lim_viv, pct_viv = t.vivienda
    minopago = truncar(d.retrib * pct_viv / 100) if (d.prestamo_vivienda and d.retrib < lim_viv) else CERO
    diferencia = max(cuota - minopago, CERO)
    tipo = truncar(diferencia / d.retrib * 100) if d.retrib > 0 else CERO
    if d.contrato_menos_anio and tipo < t.tipo_minimo_menos_anio:
        tipo = t.tipo_minimo_menos_anio
    importe = redondear(d.retrib * tipo / 100)
    pasos.update({"CUOTA1": cuota1, "CUOTA2": cuota2, "CUOTA": cuota, "MINOPAGO": minopago})
    return {"tipo": tipo, "cuota": cuota, "importe": importe, "exento": False, "pasos": pasos, "minopago": minopago}


def regularizar(t: Tablas, d: Datos, resultado: dict, percibido: Decimal, retenido: Decimal) -> Decimal:
    """Tipo tras una regularización (art. 87 RIRPF): lo que falta de la cuota del año entre lo que falta por cobrar.
    TIPOREG = (IMPORTEREG − RETENIDO − MINOPAGO) / (RETRIB − PERCIBIDO) × 100, con el máximo del 47 % y el mínimo
    de los contratos de menos de un año."""
    if resultado["exento"]:
        return CERO
    pendiente = d.retrib - percibido
    if pendiente <= 0:
        return CERO
    tiporeg = (resultado["cuota"] - retenido - resultado["minopago"]) / pendiente * 100
    tiporeg = truncar(max(tiporeg, CERO))
    if tiporeg > t.tipo_maximo:
        tiporeg = t.tipo_maximo
    if d.contrato_menos_anio and tiporeg < t.tipo_minimo_menos_anio:
        tiporeg = t.tipo_minimo_menos_anio
    return tiporeg
