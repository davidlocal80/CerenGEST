"""Datos del mes de la nómina por cantidades (P26): horas, kilómetros y días; el importe sale de los precios del
convenio (`nominas_precios`) y la nómina enseña la cuenta de cada uno («6 h × 18,40 €»).

- **Horas extra**, normales y por fuerza mayor: el precio del convenio (del nivel o de todo el convenio) o, si no lo
  fija, la hora ordinaria (salario del año entre la jornada anual del convenio) más el recargo del convenio. Nunca
  menos que la hora ordinaria (art. 35.1 del Estatuto de los Trabajadores). Las **compensadas con descanso** se
  anotan, no se pagan y no cuentan para el **tope de 80 horas al año** (art. 35.2), que tampoco cuenta la fuerza
  mayor. CerenGEST **propone** las horas de más del registro de jornada; el socio decide si las usa.
- **Kilometraje:** km × €/km del convenio (o el del estudio, en Datos del estudio). Exento hasta el límite del año
  por km; lo que pasa tributa y cotiza.
- **Dietas** (solo la comida: el hotel se paga con su factura): días × importe del convenio, por clase (media o
  completa, en España o en el extranjero). Exento hasta el límite del año de cada clase; lo que pasa tributa y cotiza.
- **Teletrabajo:** días × importe del convenio, con el máximo al mes si lo fija. CerenGEST propone los días
  apuntados como teletrabajo en las ausencias del mes.
- **Importe a mano:** cada concepto se puede cambiar a mano con un motivo, que queda en la nómina.

La parte que pasa del límite («que tributa») es clase «sujeto»: cotiza en la base de contingencias comunes y tributa,
pero no se cuenta como sueldo de cada mes para prever la retención. En el fichero CRA va con el mismo concepto que la
parte exenta, marcada «I» (incluida en la base).
"""

from __future__ import annotations

from datetime import date
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

from . import formato
from . import nominas_precios as np_
from .numeros import leer
from .terceros import DatoInvalido

D = Decimal
CERO = D(0)
TOPE_HORAS_EXTRA = 80          # Estatuto de los Trabajadores, art. 35.2 (no es un importe fiscal: no cambia con el año)
KM_ESTUDIO = "km_estudio_cent"  # en `metadatos`, sincronizado: €/km del estudio si el convenio no lo fija

# Cantidades del mes: clave → (etiqueta, unidad, admite decimales)
CANTIDADES = {
    "horas_extra_h": ("Horas extra", "h", True),
    "horas_extra_fm_h": ("Horas extra por fuerza mayor", "h", True),
    "horas_compensadas_h": ("Horas extra compensadas con descanso", "h", True),
    "km": ("Kilómetros", "km", True),
    "dietas_media": ("Medias dietas en España", "días", False),
    "dietas_completa": ("Dietas completas en España", "días", False),
    "dietas_media_ext": ("Medias dietas en el extranjero", "días", False),
    "dietas_completa_ext": ("Dietas completas en el extranjero", "días", False),
    "dias_teletrabajo": ("Días de teletrabajo", "días", False),
}
# Conceptos calculados que se pueden cambiar a mano (con motivo)
A_MANO = {"horas_extra": "Horas extra", "horas_extra_fm": "Horas extra por fuerza mayor",
          "kilometraje": "Kilometraje", "dietas": "Dietas", "teletrabajo": "Teletrabajo"}
CAMPOS = (*CANTIDADES, *(f"a_mano_{k}" for k in A_MANO), *(f"motivo_{k}" for k in A_MANO))

# Dietas: entrada → (clave del precio, etiqueta en la nómina, durmiendo fuera, en el extranjero)
_DIETAS = {
    "dietas_media": ("dieta_media", "Media dieta en España", False, False),
    "dietas_completa": ("dieta_completa", "Dieta completa en España", True, False),
    "dietas_media_ext": ("dieta_media_extranjero", "Media dieta en el extranjero", False, True),
    "dietas_completa_ext": ("dieta_completa_extranjero", "Dieta completa en el extranjero", True, True),
}


def _r(x: Decimal) -> Decimal:
    return x.quantize(D("0.01"), rounding=ROUND_HALF_UP)


def _cent(x: Decimal) -> int:
    return int((x * 100).quantize(D(1), rounding=ROUND_HALF_UP))


def _eur(c: int | None) -> Decimal:
    return D(c or 0) / 100


def _e(x: Decimal) -> str:
    """«18,40 €»."""
    return formato.euros(_cent(x))


def _n(x: Decimal) -> str:
    return formato.numero(x)


def leer_cantidad(entradas: dict, clave: str) -> Decimal:
    """La cantidad escrita (vacía = 0). Horas y kilómetros con hasta dos decimales; días, enteros."""
    etiqueta, _, decimales = CANTIDADES[clave]
    texto = str(entradas.get(clave) or "").strip()
    if not texto:
        return CERO
    try:
        valor = leer(texto)
    except InvalidOperation:
        raise DatoInvalido(f"{etiqueta}: escribe un número.", campo=clave) from None
    if not valor.is_finite() or valor < 0:
        raise DatoInvalido(f"{etiqueta}: un número de 0 en adelante.", campo=clave)
    if not decimales and valor != valor.to_integral_value():
        raise DatoInvalido(f"{etiqueta}: un número entero de días.", campo=clave)
    if valor != valor.quantize(D("0.01")):
        raise DatoInvalido(f"{etiqueta}: como mucho dos decimales.", campo=clave)
    if not decimales and valor > 31:
        raise DatoInvalido(f"{etiqueta}: no puede pasar de 31.", campo=clave)
    return valor


def _a_mano(entradas: dict, concepto: str) -> tuple[Decimal | None, str]:
    """(importe escrito a mano, motivo) de un concepto; el importe pide motivo."""
    from .contabilidad import a_centimos

    texto = str(entradas.get(f"a_mano_{concepto}") or "").strip()
    motivo = " ".join(str(entradas.get(f"motivo_{concepto}") or "").split())
    if not texto:
        return None, ""
    cent = a_centimos(texto)
    if cent < 0:
        raise DatoInvalido(f"{A_MANO[concepto]}: el importe no puede ser negativo.", campo=f"a_mano_{concepto}")
    if not motivo:
        raise DatoInvalido(f"{A_MANO[concepto]}: escribe por qué se cambia el importe a mano.",
                           campo=f"motivo_{concepto}")
    return _eur(cent), motivo


# --- Precio de la hora extra ----------------------------------------------------------------------------------------

def hora_ordinaria(ctx) -> dict:
    """La hora ordinaria de la persona: su salario del año (el pactado o, si no hay, el del convenio con el complemento
    fijo) entre la jornada anual del convenio a su jornada. Para el precio de la hora extra."""
    from .nominas_calculo import mejora_sobre_convenio, salario_convenio

    e, conv = ctx.e, ctx.convenio
    if not conv["jornada_anual"]:
        raise DatoInvalido(f"Falta la jornada anual del {conv['nombre']} (Personal → Tablas de nóminas): sin ella no "
                           "se puede calcular la hora ordinaria para pagar las horas extra.", campo="horas_extra_h")
    mejora = mejora_sobre_convenio(ctx.con, e, ctx.anio)
    if mejora and not mejora["por_debajo"]:
        anual, origen = mejora["pactado"], "salario pactado"
    else:
        c = salario_convenio(ctx.con, e["convenio_id"], e["nivel"], ctx.anio, e["jornada_horas_semana"],
                             bool(e["por_dias"]))
        anual = c["anual"] + _eur(e["complemento_mes_cent"]) * 12
        origen = "salario del convenio" + (" y complemento" if e["complemento_mes_cent"] else "")
    horas = D(str(conv["jornada_anual"])) * ctx.coef
    precio = _r(anual / horas)
    return {"precio": precio, "anual": anual, "horas": horas,
            "cuenta": f"{origen} {_e(anual)} ÷ {_n(_r(horas))} h al año = {_e(precio)}"}


def precio_hora_extra(ctx, fuerza_mayor: bool = False) -> dict:
    """Precio de la hora extra para la persona: el del convenio (nunca menos que la ordinaria) o la ordinaria con el
    recargo del convenio. Devuelve el precio, cómo sale y los avisos."""
    sufijo = "_fm" if fuerza_mayor else ""
    con, id_c, anio = ctx.con, ctx.e["convenio_id"], ctx.anio
    fila = np_.precio(con, id_c, anio, f"hora_extra{sufijo}", ctx.e["nivel"])
    avisos = []
    if fila is not None:
        precio = _eur(fila["importe_cent"])
        try:
            ordinaria = hora_ordinaria(ctx)
        except DatoInvalido:
            ordinaria = None
            avisos.append("Sin la jornada anual del convenio no se ha comprobado que el precio de la hora extra no "
                          "quede por debajo de la hora ordinaria.")
        if ordinaria and precio < ordinaria["precio"]:
            avisos.append(f"El precio del convenio ({_e(precio)}) queda por debajo de la hora ordinaria "
                          f"({ordinaria['cuenta']}): se paga la ordinaria.")
            return {"precio": ordinaria["precio"], "como": "hora ordinaria", "avisos": avisos}
        if fila["estado"] == "revisar":
            avisos.append("El precio de la hora extra del convenio está «a revisar»: compruébalo con el boletín.")
        return {"precio": precio, "como": "precio del convenio", "avisos": avisos}
    ordinaria = hora_ordinaria(ctx)
    recargo = np_.precio(con, id_c, anio, f"recargo_hora_extra{sufijo}_pct")
    if recargo is None:
        avisos.append(f"El convenio de {anio} no fija precio ni recargo de la hora extra: se paga la hora ordinaria "
                      "(lo mínimo). Si lo fija, escríbelo en Personal → Tablas de nóminas.")
        return {"precio": ordinaria["precio"], "como": ordinaria["cuenta"], "avisos": avisos}
    pct = D(recargo["pct"])
    precio = _r(ordinaria["precio"] * (100 + pct) / 100)
    if recargo["estado"] == "revisar":
        avisos.append("El recargo de la hora extra del convenio está «a revisar»: compruébalo con el boletín.")
    return {"precio": precio, "como": f"{ordinaria['cuenta']} + {_n(pct)} %", "avisos": avisos}


# --- Propuestas ------------------------------------------------------------------------------------------------------

def horas_de_mas(con, e, mes: str) -> dict | None:
    """Lo que el registro de jornada del mes pasa de la jornada pactada: horas fichadas menos las horas semanales de
    la ficha entre cinco por cada día laborable en alta (sin festivos del estudio ni ausencias que restan). None si
    la persona no ha fichado ese mes."""
    from . import ausencias, jornada
    from .fechas import dias_del_mes
    from .personas import QUE_RESTAN

    if not e["persona_id"]:
        return None
    ini, fin = dias_del_mes(mes)
    filas = jornada.vigentes(con, e["persona_id"], ini.isoformat(), fin.isoformat())
    if not filas:
        return None
    desde = max(ini, date.fromisoformat(e["fecha_alta"]))
    hasta = min(fin, date.fromisoformat(e["fecha_baja"])) if e["fecha_baja"] else fin
    laborables = ausencias.laborables(con, desde, hasta)
    for a in con.execute(f"SELECT desde, hasta FROM ausencias WHERE {QUE_RESTAN} AND persona_id = ?"
                         " AND hasta >= ? AND desde <= ?", (e["persona_id"], desde.isoformat(), hasta.isoformat())):
        laborables -= ausencias.laborables(con, max(desde, date.fromisoformat(a["desde"])),
                                           min(hasta, date.fromisoformat(a["hasta"])))
    horas_semana = e["jornada_horas_semana"]
    if not horas_semana and e["convenio_id"]:
        horas_semana = con.execute("SELECT horas_semana FROM convenios WHERE id = ?", (e["convenio_id"],)).fetchone()[0]
    pactado_min = D(str(horas_semana or 40)) * 60 / 5 * max(laborables, 0)
    fichado_min = sum(jornada.minutos(j) for j in filas)
    de_mas = _r(max(D(fichado_min) - pactado_min, CERO) / 60)
    return {"fichado_h": _r(D(fichado_min) / 60), "pactado_h": _r(pactado_min / 60), "laborables": laborables,
            "horas": de_mas}


def dias_teletrabajo(con, e, mes: str) -> int:
    """Días laborables del mes apuntados como teletrabajo (aprobado) en las ausencias de la persona."""
    from . import ausencias
    from .fechas import dias_del_mes

    if not e["persona_id"]:
        return 0
    ini, fin = dias_del_mes(mes)
    n = 0
    for a in con.execute("SELECT desde, hasta FROM ausencias WHERE persona_id = ? AND motivo = 'teletrabajo'"
                         " AND estado = 'aprobada' AND hasta >= ? AND desde <= ?",
                         (e["persona_id"], ini.isoformat(), fin.isoformat())):
        n += ausencias.laborables(con, max(ini, date.fromisoformat(a["desde"])), min(fin, date.fromisoformat(a["hasta"])))
    return n


def horas_extra_del_anio(con, id_e: str, mes: str) -> dict:
    """Horas extra normales ya pagadas en las nóminas apuntadas del año antes de este mes (para el tope), y si alguna
    las tiene solo en euros (apuntadas antes de P26: no se sabe cuántas horas eran)."""
    from .personal import nominas

    horas, en_euros = CERO, 0
    for n in nominas(con, id_e, int(mes[:4])):
        if n["mes"] >= mes:
            continue
        entradas = (n.get("calculo") or {}).get("entradas") or {}
        if entradas.get("horas_extra_h"):
            horas += D(str(entradas["horas_extra_h"]).replace(",", "."))
        elif entradas.get("horas_extra"):
            en_euros += 1
    return {"horas": horas, "en_euros": en_euros}


def km_estudio(con) -> int | None:
    fila = con.execute("SELECT valor FROM metadatos WHERE clave = ?", (KM_ESTUDIO,)).fetchone()
    return int(fila[0]) if fila and str(fila[0]).strip().isdigit() else None


def guardar_km_estudio(con, texto) -> None:
    """€/km que paga el estudio cuando el convenio no lo fija (vacío: ninguno)."""
    from .bd import transaccion
    from .contabilidad import a_centimos

    texto = str(texto or "").strip()
    cent = a_centimos(texto) if texto else None
    if cent is not None and not 0 < cent < 1000:
        raise DatoInvalido("El precio del kilómetro, en euros (por ejemplo, 0,22).", campo="km_estudio")
    with transaccion(con):
        if cent is None:
            con.execute("DELETE FROM metadatos WHERE clave = ?", (KM_ESTUDIO,))
        else:
            con.execute("INSERT INTO metadatos (clave, valor) VALUES (?, ?) ON CONFLICT (clave) DO UPDATE"
                        " SET valor = excluded.valor WHERE valor <> excluded.valor", (KM_ESTUDIO, str(cent)))


# --- Devengos del mes ------------------------------------------------------------------------------------------------

def devengos(ctx, entradas: dict) -> dict:
    """Los devengos de las cantidades del mes, con la cuenta de cada uno. Devuelve {"devengos", "avisos",
    "entradas" (las usadas, con lo propuesto), "horas_anio"}."""
    from . import limites

    con, e, anio = ctx.con, ctx.e, ctx.anio
    lim = limites.del_anio(anio)
    salida: list[dict] = []
    avisos: list[str] = []
    usadas = {k: str(entradas.get(k) or "").strip() for k in CAMPOS}

    def devengo(concepto, importe, clase, cotiza, tributa, cra, ie, motivo=""):
        importe = _r(importe)
        if importe:
            d = {"concepto": concepto, "importe_cent": _cent(importe), "clase": clase, "cotiza": cotiza,
                 "tributa": tributa, "cra": cra, "ie": ie}
            if motivo:
                d["a_mano"] = motivo
            salida.append(d)

    def exento_y_sujeto(nombre, total, exento, cuenta_exento, cuenta_sujeto, cra, motivo):
        """Parte exenta (no cotiza ni tributa) y lo que pasa del límite (cotiza y tributa)."""
        exento = min(_r(exento), _r(total))
        sujeto = _r(total) - exento
        if not sujeto:
            devengo(f"{nombre} ({cuenta_exento})", exento, "exento", False, False, cra, "E", motivo)
            return
        devengo(f"{nombre} exento ({cuenta_exento})", exento, "exento", False, False, cra, "E", motivo)
        devengo(f"{nombre} que tributa ({cuenta_sujeto})", sujeto, "sujeto", True, True, cra, "I", motivo)

    # Horas extra
    for fm, clave in ((False, "horas_extra_h"), (True, "horas_extra_fm_h")):
        horas = leer_cantidad(entradas, clave)
        concepto = "horas_extra_fm" if fm else "horas_extra"
        a_mano, motivo = _a_mano(entradas, concepto)
        if not horas and a_mano is None:
            continue
        nombre = "Horas extraordinarias por fuerza mayor" if fm else "Horas extraordinarias"
        if a_mano is not None:
            devengo(f"{nombre} ({_n(horas)} h, importe a mano: {motivo})", a_mano, concepto, True, True,
                    "0003" if fm else "0002", "I", motivo)
            continue
        p = precio_hora_extra(ctx, fm)
        avisos += p["avisos"]
        devengo(f"{nombre} ({_n(horas)} h × {_e(p['precio'])}; {p['como']})", horas * p["precio"], concepto, True,
                True, "0003" if fm else "0002", "I")
    normales = leer_cantidad(entradas, "horas_extra_h")
    if normales and ctx.coef < 1:
        avisos.append("A tiempo parcial no se pueden hacer horas extra, salvo por fuerza mayor (art. 12.4.c del "
                      "Estatuto): las de más son horas complementarias.")
    compensadas = leer_cantidad(entradas, "horas_compensadas_h")
    if compensadas:
        avisos.append(f"{_n(compensadas)} h extra compensadas con descanso: no se pagan ni cuentan para el tope de "
                      f"{TOPE_HORAS_EXTRA} horas; quedan anotadas en esta nómina.")
    previas = horas_extra_del_anio(con, e["id"], ctx.mes)
    horas_anio = previas["horas"] + normales
    if horas_anio > TOPE_HORAS_EXTRA:
        avisos.append(f"Con este mes van {_n(horas_anio)} horas extra en {anio}: pasan del tope de {TOPE_HORAS_EXTRA} "
                      "al año (art. 35.2 del Estatuto; sin contar fuerza mayor ni compensadas con descanso).")
    if previas["en_euros"] and normales:
        avisos.append(f"{previas['en_euros']} nómina(s) de {anio} llevan horas extra apuntadas solo en euros: no se "
                      "sabe cuántas horas eran y no entran en la cuenta del tope.")

    # Kilometraje
    km = leer_cantidad(entradas, "km")
    a_mano, motivo = _a_mano(entradas, "kilometraje")
    if km or a_mano is not None:
        fila = np_.precio(con, e["convenio_id"], anio, "km")
        precio = _eur(fila["importe_cent"]) if fila else None
        if precio is None and km_estudio(con):
            precio, de_donde = _eur(km_estudio(con)), "precio del estudio"
        else:
            de_donde = "precio del convenio"
        if precio is None and a_mano is None:
            raise DatoInvalido("Falta el precio del kilómetro: el del convenio (Personal → Tablas de nóminas) o el del "
                               "estudio (Datos del estudio → Listas y textos).", campo="km")
        limite = _eur(lim.kilometraje_exento_km_cent)
        if a_mano is not None:
            exento_y_sujeto("Kilometraje", a_mano, km * limite, f"{_n(km)} km, importe a mano: {motivo}",
                            f"lo que pasa de {_n(km)} km × {_e(limite)}", "0050", motivo)
        else:
            exento_y_sujeto("Kilometraje", km * precio, km * min(precio, limite),
                            f"{_n(km)} km × {_e(min(precio, limite))}; {de_donde}",
                            f"{_n(km)} km × {_e(precio - limite)}", "0050", "")
            if fila is not None and fila["estado"] == "revisar":
                avisos.append("El precio del kilómetro del convenio está «a revisar»: compruébalo con el boletín.")

    # Dietas (solo la comida: el hotel, con su factura, fuera de la nómina)
    a_mano, motivo = _a_mano(entradas, "dietas")
    clases = [(k, leer_cantidad(entradas, k)) for k in _DIETAS]
    if a_mano is not None:
        limite_total = sum((dias * _eur(lim.manutencion(_DIETAS[k][2], _DIETAS[k][3])) for k, dias in clases), CERO)
        dias_total = sum(d for _, d in clases)
        exento_y_sujeto("Dietas", a_mano, limite_total, f"{_n(dias_total)} días, importe a mano: {motivo}",
                        "lo que pasa de los límites del año", "0045", motivo)
    else:
        for k, dias in clases:
            if not dias:
                continue
            clave_precio, nombre, pernocta, extranjero = _DIETAS[k]
            fila = np_.precio(con, e["convenio_id"], anio, clave_precio)
            if fila is None:
                raise DatoInvalido(f"Falta el importe de «{np_.CLAVES[clave_precio][0]}» del convenio en {anio} "
                                   "(Personal → Tablas de nóminas), o escribe el importe de las dietas a mano.",
                                   campo=k)
            precio, limite = _eur(fila["importe_cent"]), _eur(lim.manutencion(pernocta, extranjero))
            exento_y_sujeto(nombre, dias * precio, dias * min(precio, limite),
                            f"{_n(dias)} días × {_e(min(precio, limite))}", f"{_n(dias)} días × {_e(precio - limite)}",
                            "0045", "")
            if fila["estado"] == "revisar":
                avisos.append(f"El importe de «{np_.CLAVES[clave_precio][0]}» está «a revisar»: compruébalo con el "
                              "boletín.")
        if any(d for _, d in clases):
            avisos.append("Las dietas están exentas solo en desplazamientos a otro municipio, fuera del centro de "
                          "trabajo y de la residencia; el hotel se paga con su factura, aparte.")

    # Teletrabajo (propuesta: los días apuntados como teletrabajo)
    if not usadas["dias_teletrabajo"]:
        propuestos = dias_teletrabajo(con, e, ctx.mes)
        if propuestos:
            usadas["dias_teletrabajo"] = str(propuestos)
    dias = leer_cantidad(usadas, "dias_teletrabajo")
    a_mano, motivo = _a_mano(entradas, "teletrabajo")
    if a_mano is not None:
        devengo(f"Gastos de teletrabajo ({_n(dias)} días, importe a mano: {motivo})", a_mano, "exento", False, True,
                "0062", "E", motivo)
    elif dias:
        por_dia = np_.precio(con, e["convenio_id"], anio, "teletrabajo_dia")
        al_mes = np_.precio(con, e["convenio_id"], anio, "teletrabajo_mes")
        if por_dia is not None:
            total = dias * _eur(por_dia["importe_cent"])
            cuenta = f"{_n(dias)} días × {_e(_eur(por_dia['importe_cent']))}"
            if al_mes is not None and total > _eur(al_mes["importe_cent"]):
                total = _eur(al_mes["importe_cent"])
                cuenta += f", con el máximo del mes de {_e(total)}"
            devengo(f"Gastos de teletrabajo ({cuenta})", total, "exento", False, True, "0062", "E")
        elif al_mes is not None:
            total = _eur(al_mes["importe_cent"])
            devengo(f"Gastos de teletrabajo ({_n(dias)} días; el máximo del mes del convenio)", total, "exento", False,
                    True, "0062", "E")
            avisos.append(f"El convenio fija el teletrabajo como un máximo al mes ({_e(total)}): si se paga menos, "
                          "cambia el importe a mano.")
        else:
            avisos.append(f"{_n(dias)} días de teletrabajo, pero el convenio de {anio} no fija importe: no se paga "
                          "nada. Si se paga, escribe el importe a mano.")
    return {"devengos": salida, "avisos": avisos, "entradas": {k: v for k, v in usadas.items() if v},
            "horas_anio": str(horas_anio)}
