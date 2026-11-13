"""Calculadora de honorarios por horas (reproduce HONORARIOS_2026_2.xlsx).

Cálculo, igual que la hoja CALCULADORA:
- Cada tarea de la plantilla del tipo: (horas fijas + horas/unidad × cantidad) × factor,
  donde la cantidad depende de la unidad (M2 = m²/100, HA = m²/10.000, UD = unidades,
  VISITA = visitas de obra, FIJO = 1) y el factor = (1 + Σ complejidad) × (1 + Σ rendimiento).
- Cada tarea se puede quitar o ajustar a mano; se pueden añadir líneas manuales.
- Viajes = los indicados o (viajes por defecto del tipo + visitas de obra).
  Horas de viaje = viajes × km ida × 2 / velocidad. Se cobran a tarifa × % de viaje.
- Honorarios = (h técnicas + h imprevistos) × tarifa + importe de viajes.
- + RC (% s/ honorarios) + kilometraje + externalizado × (1 + % gestión) − descuento.
- Base imponible = redondeo hacia arriba al múltiplo configurado. IVA sobre la base.
  Los suplidos van aparte, sin IVA.

Todo con Decimal para que coincida céntimo a céntimo con Excel.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from decimal import ROUND_CEILING, ROUND_HALF_UP, Decimal

from .bd import nuevo_id, transaccion
from .terceros import DatoInvalido

D = Decimal
CERO = D(0)
UNIDADES = ("FIJO", "UD", "M2", "HA", "VISITA")
BLOQUES = ("TECNICO", "IMPREVISTO")

# Parámetros anuales y su valor si no se han configurado.
PARAMETROS = {
    "tarifa_modo": ("MANUAL", "MANUAL = tarifa manual; COSTE = tarifa sugerida por el coste hora"),
    "tarifa_manual": ("50", "Tarifa horaria manual (€/h)"),
    "impuestos": ("0.20", "Impuestos sobre beneficio (tanto por uno)"),
    "eur_km": ("0.30", "Kilometraje (€/km)"),
    "velocidad": ("80", "Velocidad media para el tiempo de viaje (km/h)"),
    "viaje_pct": ("1", "Parte de la tarifa que se cobra por el tiempo de viaje"),
    "prima_rc": ("2500", "Prima anual del seguro de RC (€)"),
    "facturacion_anual": ("60000", "Facturación anual aproximada (€)"),
    "franquicia": ("0.03", "Reserva para franquicia (s/ honorarios)"),
    "cese": ("0.02", "Cobertura tras el cese, 10 años (s/ honorarios)"),
    "iva": ("0.21", "IVA"),
    "redondeo": ("10", "Redondeo de la oferta hacia arriba (€)"),
    "beneficio_coste": ("0.15", "Beneficio sobre el coste para la tarifa sugerida"),
    "semanas_anio": ("46", "Semanas de trabajo al año"),
    "externalizado_pct": ("0.10", "Recargo de gestión sobre trabajos externalizados"),
    "pem_distribuida": ("1700", "PEM: módulo de superficie distribuida (€/m²)"),
    "pem_no_distribuida": ("1100", "PEM: módulo de superficie no distribuida (€/m²)"),
    "pem_rehabilitacion": ("1100", "PEM: módulo de rehabilitación (€/m²)"),
    "pem_demolicion": ("100", "PEM: módulo de demolición (€/m²)"),
    "arq_a": ("3.64243385", "ArquiCOSTES: constante a (superficie)"),
    "arq_b": ("4.20245448", "ArquiCOSTES: constante b (PEM en miles)"),
    "arq_c": ("29.26160007", "ArquiCOSTES: constante c (fija)"),
    "arq_e": ("0.88", "ArquiCOSTES: exponente"),
}


# --- Configuración ----------------------------------------------------------------

@dataclass
class Tarea:
    orden: int
    bloque: str
    tarea: str
    horas_fijas: Decimal
    horas_unidad: Decimal
    unidad: str
    nota: str | None = None
    fase_arq: str | None = None


@dataclass
class TipoEncargo:
    codigo: str
    descripcion: str
    viajes_defecto: Decimal
    unidades: str | None
    grupo_fases: str
    contraste: str | None
    tareas: list[Tarea] = field(default_factory=list)


@dataclass
class Config:
    anio: int
    p: dict[str, Decimal | str]
    tipos: dict[str, TipoEncargo]
    fases: dict[str, list[tuple[str, Decimal]]]          # grupo → [(nombre, pct)]
    factores: dict[str, dict[str, Decimal]]              # factor → {nivel: incremento}
    grupo_factor: dict[str, str]                         # factor → complejidad/rendimiento
    orden_factores: list[str]
    subusos: dict[str, Decimal]
    arq_fases: list[tuple[str, Decimal, bool, str]]
    arq_distancias: list[tuple[Decimal, Decimal]]
    coste_personal: list[dict]
    coste_indirecto: list[dict]

    # Coste hora del despacho (hoja COSTE HORA)
    @property
    def horas_produccion(self) -> Decimal:
        return sum((D(str(c["jornada_h"])) * D(str(c["pct_facturable"])) * D(str(c["personas"]))
                    for c in self.coste_personal), CERO)

    @property
    def coste_directo_hora(self) -> Decimal:
        h = self.horas_produccion
        total = sum((D(str(c["coste_anual"])) * D(str(c["personas"])) for c in self.coste_personal), CERO)
        return total / h if h else CERO

    @property
    def coste_indirecto_hora(self) -> Decimal:
        h = self.horas_produccion
        veces = {"mensual": 12, "trimestral": 4, "anual": 1}
        total = sum((D(str(c["importe"])) * veces[c["periodicidad"]] for c in self.coste_indirecto), CERO)
        return total / h if h else CERO

    @property
    def coste_hora(self) -> Decimal:
        return self.coste_directo_hora + self.coste_indirecto_hora

    @property
    def tarifa_sugerida(self) -> Decimal:
        return self.coste_hora * (1 + self.p["beneficio_coste"])

    @property
    def horas_semana(self) -> Decimal:
        s = self.p["semanas_anio"]
        return self.horas_produccion / s if s else CERO

    @property
    def tarifa(self) -> Decimal:
        return self.tarifa_sugerida if self.p["tarifa_modo"] == "COSTE" else self.p["tarifa_manual"]

    @property
    def pct_rc(self) -> Decimal:
        fact = self.p["facturacion_anual"]
        return (self.p["prima_rc"] / fact if fact else CERO) + self.p["franquicia"] + self.p["cese"]


def cargar_config(con, anio: int) -> Config:
    filas = dict(con.execute("SELECT clave, valor FROM calc_parametros WHERE anio = ?", (anio,)).fetchall())
    p: dict = {}
    for clave, (defecto, _) in PARAMETROS.items():
        valor = filas.get(clave, defecto)
        p[clave] = valor if clave == "tarifa_modo" else D(valor)

    tipos = {
        t["codigo"]: TipoEncargo(t["codigo"], t["descripcion"], D(str(t["viajes_defecto"])), t["unidades"],
                                 t["grupo_fases"], t["contraste"])
        for t in con.execute("SELECT * FROM tipos_encargo WHERE activo = 1 ORDER BY codigo")
    }
    for f in con.execute("SELECT * FROM plantillas_tareas ORDER BY tipo, orden"):
        if f["tipo"] in tipos:
            tipos[f["tipo"]].tareas.append(Tarea(
                f["orden"], f["bloque"], f["tarea"], D(str(f["horas_fijas"])), D(str(f["horas_unidad"])),
                f["unidad"], f["nota"], f["fase_arq"]))

    fases: dict = {}
    for f in con.execute("SELECT * FROM fases_facturacion ORDER BY grupo, orden"):
        fases.setdefault(f["grupo"], []).append((f["nombre"], D(str(f["pct"]))))

    factores, grupo_factor, orden_factores = {}, {}, []
    for f in con.execute("SELECT * FROM calc_factores ORDER BY grupo, orden, incremento"):
        if f["factor"] not in factores:
            orden_factores.append(f["factor"])
        factores.setdefault(f["factor"], {})[f["nivel"]] = D(str(f["incremento"]))
        grupo_factor[f["factor"]] = f["grupo"]

    return Config(
        anio=anio, p=p, tipos=tipos, fases=fases, factores=factores, grupo_factor=grupo_factor,
        orden_factores=orden_factores,
        subusos={f["subuso"]: D(str(f["k"])) for f in con.execute("SELECT * FROM arq_subusos")},
        arq_fases=[(f["nombre"], D(str(f["pct"])), bool(f["incluir"]), f["grupo"])
                   for f in con.execute("SELECT * FROM arq_fases ORDER BY orden")],
        arq_distancias=[(D(str(f["desde_km"])), D(str(f["incremento"])))
                        for f in con.execute("SELECT * FROM arq_distancias ORDER BY desde_km")],
        coste_personal=[dict(f) for f in con.execute("SELECT * FROM calc_coste_personal WHERE anio = ?", (anio,))],
        coste_indirecto=[dict(f) for f in con.execute("SELECT * FROM calc_coste_indirecto WHERE anio = ?", (anio,))],
    )


# --- Entrada y resultado -------------------------------------------------------------

@dataclass
class Entrada:
    tipo: str
    superficie: Decimal = CERO          # m² construidos o del ámbito
    unidades: Decimal = CERO
    visitas: Decimal = CERO             # visitas de obra
    km_ida: Decimal = CERO
    viajes: Decimal | None = None       # None = por defecto
    pem: Decimal | None = None          # para el contraste ArquiCOSTES
    suplidos: Decimal = CERO
    externalizado: Decimal = CERO       # coste de trabajos externalizados
    descuento_pct: Decimal = CERO       # tanto por uno
    plazo_semanas: Decimal | None = None
    niveles: dict[str, str] = field(default_factory=dict)   # factor → nivel (vacío = el más bajo)
    subuso: str | None = None
    ajustes: dict[int, dict] = field(default_factory=dict)  # orden → {"incluir": bool, "horas": Decimal|None}
    manuales: list[dict] = field(default_factory=list)      # [{"bloque", "tarea", "horas"}]
    # Modos de presupuesto: «superficie» (horas de referencia CASA / ArquiCOSTES), «horas»
    # (horas de documentación y dirección de obra escritas a mano) o «plantilla» (tareas, el
    # método antiguo, que conservan los presupuestos hechos con él).
    modo: str = "plantilla"
    usos: list[dict] = field(default_factory=list)          # [{"superficie", "uso", "tipologia", "intervencion"}]
    factores_casa: dict[str, str] = field(default_factory=dict)
    fases_casa: dict[str, Decimal] | None = None            # None = las de CASA por defecto
    fuente_horas: str = "casa"                              # casa / arquicostes / media / propias
    horas_propias: Decimal | None = None
    horas_doc: Decimal = CERO                               # modo «horas»
    horas_do: Decimal = CERO
    importe_definitivo: Decimal | None = None               # base imponible elegida por el estudio

    def a_json(self) -> str:
        def conv(v):
            if isinstance(v, Decimal):
                return str(v)
            if isinstance(v, dict):
                return {str(k): conv(x) for k, x in v.items()}
            if isinstance(v, list):
                return [conv(x) for x in v]
            return v
        return json.dumps(conv(asdict(self)), ensure_ascii=False)

    @classmethod
    def desde_json(cls, texto: str) -> "Entrada":
        d = json.loads(texto)
        num = lambda v: None if v is None else D(v)  # noqa: E731
        return cls(
            tipo=d["tipo"], superficie=D(d["superficie"]), unidades=D(d["unidades"]), visitas=D(d["visitas"]),
            km_ida=D(d["km_ida"]), viajes=num(d["viajes"]), pem=num(d["pem"]), suplidos=D(d["suplidos"]),
            externalizado=D(d["externalizado"]), descuento_pct=D(d["descuento_pct"]),
            plazo_semanas=num(d["plazo_semanas"]), niveles=d["niveles"], subuso=d["subuso"],
            ajustes={int(k): {"incluir": v.get("incluir", True), "horas": num(v.get("horas"))}
                     for k, v in d["ajustes"].items()},
            manuales=[{**m, "horas": D(m["horas"])} for m in d["manuales"]],
            modo=d.get("modo", "plantilla"),
            usos=[{**u, "superficie": D(u["superficie"])} for u in d.get("usos", [])],
            factores_casa=d.get("factores_casa", {}),
            fases_casa={k: D(v) for k, v in d["fases_casa"].items()} if d.get("fases_casa") else None,
            fuente_horas=d.get("fuente_horas", "casa"), horas_propias=num(d.get("horas_propias")),
            horas_doc=D(d.get("horas_doc", "0")), horas_do=D(d.get("horas_do", "0")),
            importe_definitivo=num(d.get("importe_definitivo")),
        )


@dataclass
class Linea:
    orden: int | str
    bloque: str
    tarea: str
    unidad: str
    horas_fijas: Decimal
    horas_unidad: Decimal
    cantidad: Decimal
    horas_calculadas: Decimal
    incluir: bool
    horas_ajustadas: Decimal | None
    horas_finales: Decimal
    importe: Decimal
    fase_arq: str | None = None
    nota: str | None = None


@dataclass
class Resultado:
    tipo: str
    descripcion_tipo: str
    tarifa: Decimal
    factor: Decimal
    lineas: list[Linea]
    viajes: Decimal
    horas_tecnicas: Decimal
    horas_imprevistos: Decimal
    horas_viaje: Decimal
    total_horas: Decimal
    pct_imprevistos: Decimal
    importe_viajes: Decimal
    honorarios: Decimal
    pct_rc: Decimal
    rc: Decimal
    kilometraje: Decimal
    externalizado: Decimal
    descuento: Decimal
    base: Decimal
    iva: Decimal
    suplidos: Decimal
    total: Decimal
    euros_hora_efectivos: Decimal
    semanas_dedicacion: Decimal
    dedicacion_plazo: Decimal | None
    rentabilidad: dict[str, Decimal]
    fases: list[dict]
    arquicostes: dict | None
    modo: str = "plantilla"
    referencias: dict | None = None       # horas según CASA / ArquiCOSTES / media
    fuente_horas: str | None = None
    casa: dict | None = None              # detalle del cálculo CASA
    base_calculada: Decimal | None = None # base antes de fijar el importe definitivo
    ajuste: Decimal = CERO                # importe definitivo − base calculada

    def a_dict(self) -> dict:
        def conv(v):
            if isinstance(v, Decimal):
                return str(v)
            if isinstance(v, list):
                return [conv(x) for x in v]
            if isinstance(v, dict):
                return {k: conv(x) for k, x in v.items()}
            if hasattr(v, "__dataclass_fields__"):
                return conv(asdict(v))
            return v
        return conv(asdict(self))


def _cantidad(unidad: str, e: Entrada) -> Decimal:
    return {
        "M2": e.superficie / 100,
        "HA": e.superficie / 10000,
        "UD": e.unidades,
        "VISITA": e.visitas,
    }.get(unidad, D(1))


def _redondeo_arriba(valor: Decimal, multiplo: Decimal) -> Decimal:
    if multiplo <= 0:
        return valor
    return (valor / multiplo).to_integral_value(rounding=ROUND_CEILING) * multiplo


def factor_total(cfg: Config, niveles: dict[str, str]) -> tuple[Decimal, Decimal, Decimal]:
    """(factor sobre las horas, Σ complejidad, Σ rendimiento)."""
    sumas = {"complejidad": CERO, "rendimiento": CERO}
    for factor, opciones in cfg.factores.items():
        nivel = niveles.get(factor)
        if nivel is None:
            continue  # sin elegir = nivel básico (incremento 0)
        if nivel not in opciones:
            raise DatoInvalido(f"Nivel «{nivel}» no válido para el factor {factor}.")
        sumas[cfg.grupo_factor[factor]] += opciones[nivel]
    return (1 + sumas["complejidad"]) * (1 + sumas["rendimiento"]), sumas["complejidad"], sumas["rendimiento"]


def calcular(cfg: Config, e: Entrada) -> Resultado:
    if e.tipo not in cfg.tipos:
        raise DatoInvalido(f"Tipo de encargo desconocido: {e.tipo}.")
    tipo = cfg.tipos[e.tipo]
    tarifa = cfg.tarifa
    p = cfg.p
    factor, f_comp, f_rend = factor_total(cfg, e.niveles)

    lineas: list[Linea] = []
    referencias = casa_det = None
    if e.modo in ("superficie", "horas"):
        lineas, referencias, casa_det = _lineas_por_horas(cfg, e, f_comp, f_rend, tarifa)
    for t in (tipo.tareas if e.modo == "plantilla" else []):
        cantidad = _cantidad(t.unidad, e)
        calculadas = (t.horas_fijas + t.horas_unidad * cantidad) * factor
        ajuste = e.ajustes.get(t.orden, {})
        incluir = ajuste.get("incluir", True)
        ajustadas = ajuste.get("horas")
        finales = CERO if not incluir else (ajustadas if ajustadas is not None else calculadas)
        lineas.append(Linea(t.orden, t.bloque, t.tarea, t.unidad, t.horas_fijas, t.horas_unidad, cantidad,
                            calculadas, incluir, ajustadas, finales, finales * tarifa, t.fase_arq, t.nota))
    for i, m in enumerate(e.manuales, start=1):
        if m.get("bloque") not in BLOQUES:
            raise DatoInvalido("Cada línea manual necesita bloque TÉCNICO o IMPREVISTO.")
        horas = D(m["horas"])
        lineas.append(Linea(f"M{i}", m["bloque"], m.get("tarea") or "Línea manual", "FIJO", CERO, CERO, D(1),
                            CERO, True, horas, horas, horas * tarifa, m.get("fase_arq")))

    h_tec = sum((l.horas_finales for l in lineas if l.bloque == "TECNICO"), CERO)
    h_imp = sum((l.horas_finales for l in lineas if l.bloque == "IMPREVISTO"), CERO)
    viajes = e.viajes if e.viajes is not None else tipo.viajes_defecto + e.visitas
    h_viaje = viajes * e.km_ida * 2 / p["velocidad"] if p["velocidad"] else CERO
    importe_viajes = h_viaje * tarifa * p["viaje_pct"]
    total_h = h_tec + h_imp + h_viaje

    honorarios = (h_tec + h_imp) * tarifa + importe_viajes
    rc = honorarios * cfg.pct_rc
    km = viajes * e.km_ida * 2 * p["eur_km"]
    ext = e.externalizado * (1 + p["externalizado_pct"])
    descuento = -(honorarios + rc + km + ext) * e.descuento_pct
    base_calculada = _redondeo_arriba(honorarios + rc + km + ext + descuento, p["redondeo"])
    base = base_calculada
    if e.importe_definitivo is not None:
        if e.importe_definitivo <= 0:
            raise DatoInvalido("El importe definitivo debe ser mayor que cero.")
        base = e.importe_definitivo
    iva = base * p["iva"]
    total = base + iva + e.suplidos

    # Rentabilidad (columnas O-P de la calculadora)
    estructura = total_h * cfg.coste_indirecto_hora
    beneficio = base - km - e.externalizado - rc - estructura
    impuestos = max(CERO, beneficio) * p["impuestos"]
    neto = beneficio - impuestos
    rentabilidad = {
        "estructura": estructura, "beneficio_antes_impuestos": beneficio, "impuestos": impuestos,
        "ingreso_neto": neto, "neto_por_hora": neto / total_h if total_h else CERO,
        "margen_coste_completo": base - km - e.externalizado - rc - total_h * cfg.coste_hora,
        **horas_rentables(cfg, base - km - e.externalizado - rc),
    }

    fases = [{"nombre": n, "pct": pct, "importe": base * pct} for n, pct in cfg.fases.get(tipo.grupo_fases, [])]

    hs = cfg.horas_semana
    semanas = total_h / hs if hs else CERO
    dedicacion = (total_h / (e.plazo_semanas * hs)) if (e.plazo_semanas and hs) else None

    return Resultado(
        tipo=tipo.codigo, descripcion_tipo=tipo.descripcion, tarifa=tarifa, factor=factor, lineas=lineas,
        viajes=viajes, horas_tecnicas=h_tec, horas_imprevistos=h_imp, horas_viaje=h_viaje, total_horas=total_h,
        pct_imprevistos=(h_imp / (h_tec + h_imp)) if (h_tec + h_imp) else CERO,
        importe_viajes=importe_viajes, honorarios=honorarios, pct_rc=cfg.pct_rc, rc=rc, kilometraje=km,
        externalizado=ext, descuento=descuento, base=base, iva=iva, suplidos=e.suplidos, total=total,
        euros_hora_efectivos=base / total_h if total_h else CERO,
        semanas_dedicacion=semanas, dedicacion_plazo=dedicacion, rentabilidad=rentabilidad, fases=fases,
        arquicostes=_arquicostes(cfg, e, lineas, f_comp, f_rend, tarifa),
        modo=e.modo, referencias=referencias, fuente_horas=e.fuente_horas if e.modo == "superficie" else None,
        casa=casa_det, base_calculada=base_calculada, ajuste=base - base_calculada,
    )


FUENTES_HORAS = {"casa": "CASA", "arquicostes": "ArquiCOSTES", "media": "Media de CASA y ArquiCOSTES",
                 "propias": "Horas propias"}


def _superficie_total(e: Entrada) -> Decimal:
    if e.modo == "superficie" and e.usos:
        return sum((D(u["superficie"]) for u in e.usos), CERO)
    return e.superficie


def _lineas_por_horas(cfg: Config, e: Entrada, f_comp, f_rend, tarifa):
    """Líneas de documentación y dirección de obra en los modos «superficie» y «horas»."""
    from . import casa

    if e.modo == "horas":
        if e.horas_doc < 0 or e.horas_do < 0 or not (e.horas_doc + e.horas_do):
            raise DatoInvalido("Indica las horas de documentación y/o de dirección de obra.")
        doc, direc, referencias, casa_det = e.horas_doc, e.horas_do, None, None
    else:
        casa_det = None
        if e.usos:
            try:
                rc = casa.calcular(casa.EntradaCasa(
                    [casa.Uso(D(u["superficie"]), u["uso"], u["tipologia"], u.get("intervencion", "Nueva planta"))
                     for u in e.usos],
                    factores={k: v for k, v in e.factores_casa.items() if v and v != "Medio"},
                    fases=e.fases_casa or dict(casa.FASES_DEFECTO)))
            except ValueError as exc:
                raise DatoInvalido(str(exc)) from exc
            casa_det = {"superficie_total": rc.superficie_total, "horas_m2_base": rc.horas_m2_base,
                        "factor_complejidad": rc.factor_complejidad, "factor_rendimiento": rc.factor_rendimiento,
                        "horas_documentacion": rc.horas_documentacion, "horas_direccion": rc.horas_direccion,
                        "total": rc.horas_total}
        arq = _arquicostes(cfg, e, [], f_comp, f_rend, tarifa)
        referencias = {}
        if casa_det:
            referencias["casa"] = casa_det["total"]
        if arq:
            referencias["arquicostes"] = arq["total"]
        if len(referencias) == 2:
            referencias["media"] = (referencias["casa"] + referencias["arquicostes"]) / 2
        if e.fuente_horas == "propias":
            if not e.horas_propias or e.horas_propias <= 0:
                raise DatoInvalido("Escribe tus horas o elige una de las referencias.")
            total = e.horas_propias
        elif e.fuente_horas in referencias:
            total = referencias[e.fuente_horas]
        elif referencias:
            total = referencias.get("casa", next(iter(referencias.values())))
        else:
            raise DatoInvalido("Añade al menos un uso con superficie (CASA) o el PEM y el subuso (ArquiCOSTES).")
        # Reparto entre documentación y dirección de obra según las fases.
        if casa_det and casa_det["total"]:
            parte_doc = casa_det["horas_documentacion"] / casa_det["total"]
        elif arq and arq["total"]:
            g = arq["por_grupo"]
            parte_doc = 1 - (g["DO"]["arquicostes"] + g["LIQ"]["arquicostes"]) / arq["total"]
        else:
            parte_doc = D("0.7")
        doc, direc = total * parte_doc, total * (1 - parte_doc)
    lineas = []
    for orden, nombre, horas in (("DOC", "Documentación", doc), ("DO", "Dirección de obra", direc)):
        if horas:
            lineas.append(Linea(orden, "TECNICO", nombre, "FIJO", CERO, CERO, D(1), horas, True, None, horas,
                                horas * tarifa))
    return lineas, referencias, casa_det


def _arquicostes(cfg: Config, e: Entrada, lineas, f_comp, f_rend, tarifa) -> dict | None:
    """Contraste con ArquiCOSTES (solo PROYECTO_DO con PEM y subuso)."""
    if not (e.tipo == "PROYECTO_DO" or e.modo == "superficie"):
        return None
    if not e.pem or not e.subuso or e.subuso not in cfg.subusos:
        return None
    p = cfg.p
    k = cfg.subusos[e.subuso]
    ex = float(p["arq_e"])
    sup = _superficie_total(e)
    base = k * (p["arq_a"] * D(float(sup) ** ex) + p["arq_b"] * D(float(e.pem / 1000) ** ex) + p["arq_c"])
    dist = CERO
    for desde, inc in cfg.arq_distancias:
        if e.km_ida >= desde:
            dist = inc
    h100 = base * (1 + f_comp) * (1 + f_rend + dist)
    fases = []
    for nombre, pct, incluir, grupo in cfg.arq_fases:
        horas = max(D(4), h100 * pct) if incluir else CERO
        fases.append({"nombre": nombre, "pct": pct, "incluir": incluir, "grupo": grupo, "horas": horas})
    total = sum((f["horas"] for f in fases), CERO)
    por_grupo = {}
    for g in ("EP_AP", "BASICO", "EJECUCION", "DO", "LIQ", "IMPREVISTOS"):
        por_grupo[g] = {
            "plantilla": sum((l.horas_finales for l in lineas if l.fase_arq == g), CERO),
            "arquicostes": sum((f["horas"] for f in fases if f["grupo"] == g), CERO),
        }
    return {"k": k, "horas_base": base, "incremento_distancia": dist, "horas_100": h100,
            "fases": fases, "total": total, "precio": total * tarifa, "por_grupo": por_grupo}


def horas_rentables(cfg: Config, disponible: Decimal) -> dict[str, Decimal | None]:
    """Cuántas horas se pueden dedicar al encargo para que salga rentable.

    `disponible` = lo que queda de la base imponible tras pagar kilometraje,
    externalizados y RC. Con el coste hora del despacho (personal + estructura):
    - horas de equilibrio: se cubren todos los costes, incluido tu sueldo objetivo;
    - horas con beneficio: además queda el beneficio sobre coste configurado.
    """
    ch = cfg.coste_hora
    if not ch:
        return {"horas_equilibrio": None, "horas_con_beneficio": None}
    return {"horas_equilibrio": disponible / ch,
            "horas_con_beneficio": disponible / (ch * (1 + cfg.p["beneficio_coste"]))}


def centimos(valor: Decimal) -> int:
    return int((valor * 100).quantize(D(1), rounding=ROUND_HALF_UP))


# --- Configuración inicial y edición ----------------------------------------------------

def guardar_parametro(con, anio: int, clave: str, valor) -> None:
    if clave not in PARAMETROS:
        raise DatoInvalido(f"Parámetro desconocido: {clave}.")
    if clave == "tarifa_modo":
        if valor not in ("MANUAL", "COSTE"):
            raise DatoInvalido("El origen de la tarifa debe ser MANUAL o COSTE.")
        texto = valor
    else:
        from .expedientes import leer_numero

        try:
            texto = str(leer_numero(str(valor)))
        except Exception as exc:
            raise DatoInvalido(f"{PARAMETROS[clave][1]}: «{valor}» no es un número.") from exc
    with transaccion(con):
        con.execute(
            "INSERT INTO calc_parametros (anio, clave, valor) VALUES (?, ?, ?)"
            " ON CONFLICT (anio, clave) DO UPDATE SET valor = excluded.valor",
            (anio, clave, texto),
        )


def cargar_configuracion(con, datos: dict, anio: int) -> None:
    """Carga una configuración completa (tipos, plantillas, fases, factores...) desde un dict.

    Usado por la demo y por la importación desde el Excel de honorarios.
    Sustituye lo que hubiera de cada tabla de configuración.
    """
    with transaccion(con):
        for tabla in ("plantillas_tareas", "fases_facturacion", "calc_factores", "arq_subusos",
                      "arq_fases", "arq_distancias"):
            con.execute(f"DELETE FROM {tabla}")
        con.execute("DELETE FROM calc_coste_personal WHERE anio = ?", (anio,))
        con.execute("DELETE FROM calc_coste_indirecto WHERE anio = ?", (anio,))
        for clave, valor in datos.get("parametros", {}).items():
            guardar_parametro(con, anio, clave, valor)
        for t in datos.get("tipos", []):
            con.execute(
                "INSERT INTO tipos_encargo (codigo, descripcion, viajes_defecto, unidades, grupo_fases, contraste)"
                " VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT (codigo) DO UPDATE SET descripcion = excluded.descripcion,"
                " viajes_defecto = excluded.viajes_defecto, unidades = excluded.unidades,"
                " grupo_fases = excluded.grupo_fases, contraste = excluded.contraste, activo = 1",
                (t["codigo"], t["descripcion"], t.get("viajes_defecto", 0), t.get("unidades"),
                 t.get("grupo_fases", "TRABAJO"), t.get("contraste")),
            )
        ordenes: dict[str, int] = {}
        for pt in datos.get("plantillas", []):
            if pt["unidad"] not in UNIDADES or pt["bloque"] not in BLOQUES:
                raise DatoInvalido(f"Plantilla de {pt['tipo']}: unidad o bloque no válidos en «{pt['tarea']}».")
            ordenes[pt["tipo"]] = ordenes.get(pt["tipo"], 0) + 1
            con.execute(
                "INSERT INTO plantillas_tareas (id, tipo, orden, bloque, tarea, horas_fijas, horas_unidad,"
                " unidad, nota, fase_arq) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (nuevo_id(), pt["tipo"], ordenes[pt["tipo"]], pt["bloque"], pt["tarea"], pt.get("horas_fijas", 0),
                 pt.get("horas_unidad", 0), pt["unidad"], pt.get("nota"), pt.get("fase_arq")),
            )
        for grupo, lista in datos.get("fases", {}).items():
            for i, (nombre, pct) in enumerate(lista, start=1):
                con.execute("INSERT INTO fases_facturacion VALUES (?, ?, ?, ?)", (grupo, i, nombre, pct))
        for grupo, factores in datos.get("factores", {}).items():
            for i, (factor, niveles) in enumerate(factores.items(), start=1):
                for nivel, inc in niveles.items():
                    con.execute("INSERT INTO calc_factores VALUES (?, ?, ?, ?, ?)", (factor, nivel, grupo, i, inc))
        con.executemany("INSERT INTO arq_subusos VALUES (?, ?)", list(datos.get("subusos", {}).items()))
        for i, (nombre, pct, incluir, grupo) in enumerate(datos.get("arq_fases", []), start=1):
            con.execute("INSERT INTO arq_fases VALUES (?, ?, ?, ?, ?)", (i, nombre, pct, int(incluir), grupo))
        con.executemany("INSERT INTO arq_distancias VALUES (?, ?, ?)", datos.get("arq_distancias", []))
        for c in datos.get("coste_personal", []):
            con.execute("INSERT INTO calc_coste_personal VALUES (?, ?, ?, ?, ?, ?, ?)",
                        (nuevo_id(), anio, c["grupo"], c["coste_anual"], c["jornada_h"], c["pct_facturable"],
                         c.get("personas", 1)))
        for c in datos.get("coste_indirecto", []):
            con.execute("INSERT INTO calc_coste_indirecto VALUES (?, ?, ?, ?, ?)",
                        (nuevo_id(), anio, c["concepto"], c["importe"], c["periodicidad"]))


# Factores de ArquiCOSTES (públicos, de la herramienta de ASEMAS).
FACTORES_ARQ = {
    "complejidad": {
        "Formal": {"Básica": 0, "Media": 0.016202, "Alta": 0.03456},
        "Funcional": {"Básica": 0, "Media": 0.016202, "Alta": 0.048605},
        "Topográfica": {"Plana": 0, "Desniveles mínimos": 0.0054, "Desniveles acusados": 0.01404,
                        "Accidentada": 0.02268, "Muy accidentada": 0.04212},
        "Constructiva": {"Básica": 0, "Media": 0.02592, "Alta": 0.07776, "Singular": 0.108},
        "Estructural": {"Básica": 0, "Media": 0.016202, "Alta": 0.06156, "Singular": 0.108},
        "Instalaciones": {"Básica": 0, "Media": 0.016202, "Alta": 0.07884},
    },
    "rendimiento": {
        "Índice documental": {"Básico": 0, "Exhaustivo": 0.032},
        "Especificación técnica": {"Básico": 0, "Exhaustivo": 0.052},
        "Control de obra": {"Según normativa": 0, "Exhaustivo": 0.05},
    },
}


# --- Edición de tipos y plantillas desde la interfaz -------------------------------------

def guardar_tipo(con, codigo: str, descripcion: str, viajes_defecto=0, unidades: str | None = None,
                 grupo_fases: str = "TRABAJO") -> None:
    import re

    codigo = (codigo or "").strip().upper()
    if not re.fullmatch(r"[A-Z0-9_]{2,40}", codigo):
        raise DatoInvalido("El código del tipo va en mayúsculas, sin espacios (p. ej. CEE_PISO).")
    if not (descripcion or "").strip():
        raise DatoInvalido("La descripción del tipo es obligatoria.")
    from .expedientes import leer_numero

    with transaccion(con):
        con.execute(
            "INSERT INTO tipos_encargo (codigo, descripcion, viajes_defecto, unidades, grupo_fases)"
            " VALUES (?, ?, ?, ?, ?) ON CONFLICT (codigo) DO UPDATE SET descripcion = excluded.descripcion,"
            " viajes_defecto = excluded.viajes_defecto, unidades = excluded.unidades,"
            " grupo_fases = excluded.grupo_fases",
            (codigo, descripcion.strip(), float(leer_numero(str(viajes_defecto or 0))), unidades or None,
             grupo_fases or "TRABAJO"),
        )


def _datos_tarea(bloque, tarea, horas_fijas, horas_unidad, unidad, nota, fase_arq):
    from .expedientes import leer_numero

    if bloque not in BLOQUES:
        raise DatoInvalido("El bloque debe ser TÉCNICO o IMPREVISTO.")
    if unidad not in UNIDADES:
        raise DatoInvalido(f"La unidad debe ser una de {', '.join(UNIDADES)}.")
    if not (tarea or "").strip():
        raise DatoInvalido("La tarea necesita una descripción.")
    try:
        fijas, por_ud = float(leer_numero(str(horas_fijas or 0))), float(leer_numero(str(horas_unidad or 0)))
    except Exception as exc:
        raise DatoInvalido("Las horas deben ser números.") from exc
    return (bloque, tarea.strip(), fijas, por_ud, unidad, nota or None, fase_arq or None)


def nueva_tarea(con, tipo: str, bloque, tarea, horas_fijas, horas_unidad, unidad, nota=None, fase_arq=None) -> str:
    datos = _datos_tarea(bloque, tarea, horas_fijas, horas_unidad, unidad, nota, fase_arq)
    id_t = nuevo_id()
    with transaccion(con):
        orden = con.execute("SELECT COALESCE(MAX(orden), 0) + 1 FROM plantillas_tareas WHERE tipo = ?",
                            (tipo,)).fetchone()[0]
        con.execute("INSERT INTO plantillas_tareas (id, tipo, orden, bloque, tarea, horas_fijas, horas_unidad,"
                    " unidad, nota, fase_arq) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", (id_t, tipo, orden, *datos))
    return id_t


def modificar_tarea(con, id_tarea: str, bloque, tarea, horas_fijas, horas_unidad, unidad, nota=None,
                    fase_arq=None) -> None:
    datos = _datos_tarea(bloque, tarea, horas_fijas, horas_unidad, unidad, nota, fase_arq)
    with transaccion(con):
        con.execute("UPDATE plantillas_tareas SET bloque = ?, tarea = ?, horas_fijas = ?, horas_unidad = ?,"
                    " unidad = ?, nota = ?, fase_arq = ? WHERE id = ?", (*datos, id_tarea))


def borrar_tarea(con, id_tarea: str) -> None:
    """Quita la tarea de la plantilla. Los presupuestos ya hechos no cambian (guardan su cálculo)."""
    with transaccion(con):
        con.execute("DELETE FROM plantillas_tareas WHERE id = ?", (id_tarea,))
