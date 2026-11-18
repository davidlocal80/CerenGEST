"""Calculadora de honorarios.

Formas de cálculo de un presupuesto:
- «superficie» (edificación): horas de la estimación baja (por superficie, uso e intervención) y de la
  estimación alta (por superficie, PEM y tipología); se elige una, la media o unas horas propias.
- «urbanismo»: horas del documento de urbanismo (plan parcial, estudio de detalle…).
- «horas» (automático): las tareas que sugiere el tipo, con la cantidad que sale de los datos del encargo
  (superficie, unidades, visitas); se pueden escribir otras horas totales.
- «tareas» (manual): se eligen tareas del catálogo una a una; la cantidad sale igual de los datos del
  encargo y se puede cambiar; las horas se pueden corregir y se pueden añadir líneas libres.
- «precio»: precio cerrado del tipo (fijo + por unidad), o otro precio para ese encargo.
En las tareas, horas = horas fijas + horas por unidad × cantidad.

Después, igual en todos:
- Viajes = los indicados o (viajes por defecto del tipo + visitas).
  Horas de viaje = viajes × km ida × 2 / velocidad. Se cobran a tarifa × % de viaje.
- Honorarios = horas × tarifa + importe de viajes; + RC (% s/ honorarios) + kilometraje
  + externalizado × (1 + % gestión) − descuento. Base imponible redondeada hacia arriba.
  IVA sobre la base; los suplidos van aparte, sin IVA. El precio cerrado no lleva RC ni redondeo.
- Los importes de la configuración (tarifa, €/km, precios cerrados) están en euros de 2025 y se
  multiplican por el factor de actualización del año.

Todo con Decimal.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from decimal import ROUND_CEILING, ROUND_HALF_UP, Decimal

from . import estimacion_alta, estimacion_baja, urbanismo
from .bd import id_fijo, nuevo_id, transaccion
from .terceros import DatoInvalido

D = Decimal
CERO = D(0)

# Parámetros anuales y su valor si no se han configurado. Un año sin valor usa el del último año
# anterior que lo tenga.
PARAMETROS = {
    "factor_actualizacion": ("1", "Factor de actualización de precios (base 2025 = 1)"),
    "tarifa_modo": ("MANUAL", "MANUAL = tarifa manual; COSTE = tarifa sugerida por el coste hora"),
    "tarifa_manual": ("50", "Tarifa horaria (€/h de 2025)"),
    "eur_km": ("0.30", "Kilometraje (€/km de 2025)"),
    "impuestos": ("0.20", "Impuestos sobre beneficio (tanto por uno)"),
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
    # Impresión de un proyecto (euros de 2025, × factor): cada copia lleva las páginas A4 a doble cara,
    # los planos (los de 200 m², en proporción a la superficie), caja, encuadernación y pegatinas.
    "imp_copias": ("2", "Impresión: copias del proyecto"),
    "imp_paginas": ("500", "Impresión: páginas A4 por copia (a doble cara)"),
    "imp_hoja": ("0.05", "Impresión: € por hoja A4 a doble cara"),
    "imp_planos": ("25", "Impresión: planos por copia para 200 m²"),
    "imp_plano": ("3", "Impresión: € por plano"),
    "imp_caja": ("6", "Impresión: € por caja de proyecto"),
    "imp_espiral": ("3", "Impresión: € por encuadernación en espiral"),
    "imp_pegatinas": ("5", "Impresión: € por pegatinas de cada copia"),
}
URGENCIA_MIN, URGENCIA_MAX = D("0.10"), D("0.50")

# Forma de cálculo de cada tipo de encargo → modo con el que se abre la calculadora.
# Además, cualquier presupuesto se puede hacer por tareas o «por horas».
METODOS = {
    "superficie": ("Estimación por PEM y superficies", "superficie"),
    "urbanismo": ("Por documento de urbanismo (plan general, parcial, estudio de detalle, reparcelación…)",
                  "urbanismo"),
    "tareas": ("Por tareas del catálogo", "tareas"),
    "precio": ("Precio cerrado: fijo + importe por unidad", "precio"),
}
MODOS = ("superficie", "urbanismo", "tareas", "precio", "horas")


def cantidad_de(unidad: str, e: "Entrada") -> Decimal:
    """Cantidad de una tarea según su unidad y los datos del encargo.

    m² → superficie; ha → superficie / 10.000; visitas → visitas; fija → 1; cualquier otra unidad
    (viviendas, propietarios, planos…) → las unidades del encargo.
    """
    u = (unidad or "").strip().lower()
    if not u:
        return D(1)
    if u in ("m²", "m2", "metros cuadrados"):
        return e.superficie
    if u in ("ha", "hectáreas", "hectareas"):
        return e.superficie / 10000
    if u.startswith("visita"):
        return e.visitas
    return e.unidades
FUENTES_HORAS = {"baja": "Estimación baja", "alta": "Estimación alta", "media": "Media de las dos",
                 "propias": "Mis horas"}
# Grupos de fases de la estimación alta según las fases de la estimación baja que entran en el encargo
_GRUPOS_FASES = {"EP_AP": ("Estudio previo", "Anteproyecto"), "BASICO": ("Proyecto básico",),
                 "EJECUCION": ("Proyecto de ejecución",), "DO": ("Dirección de obra",),
                 "LIQ": ("Liquidación de obra",)}


def categoria_por_defecto(con, codigo: str) -> str | None:
    """Categoría del expediente a la que pertenece un tipo (deducida de su código)."""
    from . import categorias

    categoria = categorias.de_tipo(codigo)
    return categoria if categoria and categorias.existe(con, categoria) else None


def metodo_por_defecto(codigo: str, categoria: str | None) -> str:
    """Edificación → superficie; urbanismo con documento → urbanismo; CEE de piso y de unifamiliar →
    precio cerrado; resto → tareas."""
    from . import calculadora_inicial

    if urbanismo.documento_de(codigo):
        return "urbanismo"
    if codigo in calculadora_inicial.PRECIOS:
        return "precio"
    if categoria == "EDIFICACION":
        return "superficie"
    return "tareas"


# --- Configuración ----------------------------------------------------------------------------

@dataclass
class TareaCatalogo:
    id: str
    categoria: str | None        # None = común a todas
    nombre: str
    unidad: str                  # «» = tarea fija
    horas_fijas: Decimal
    horas_unidad: Decimal
    nota: str | None = None


@dataclass
class TipoEncargo:
    codigo: str
    descripcion: str
    viajes_defecto: Decimal
    unidades: str | None
    grupo_fases: str
    metodo: str = "tareas"
    categoria: str | None = None
    precio_fijo: Decimal = CERO          # precio cerrado (euros de 2025, sin IVA)
    precio_unidad: Decimal = CERO
    documento_urbanismo: str | None = None
    fases: dict[str, Decimal] | None = None        # fases de edificación que incluye (None = todas)
    sugeridas: list[str] = field(default_factory=list)   # ids de tareas del catálogo

    @property
    def modo(self) -> str:
        """Modo con el que se abre la calculadora para este tipo."""
        return METODOS.get(self.metodo, METODOS["tareas"])[1]


@dataclass
class Config:
    anio: int
    p: dict[str, Decimal | str]
    tipos: dict[str, TipoEncargo]
    fases: dict[str, list[tuple[str, Decimal]]]          # grupo → [(nombre, pct)]
    catalogo: dict[str, TareaCatalogo]
    coste_personal: list[dict]
    coste_indirecto: list[dict]

    @property
    def factor(self) -> Decimal:
        return self.p["factor_actualizacion"]

    # Coste hora del despacho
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
        """Tarifa del año: la manual (euros de 2025 × factor) o la sugerida por el coste hora."""
        return self.tarifa_sugerida if self.p["tarifa_modo"] == "COSTE" else self.p["tarifa_manual"] * self.factor

    @property
    def eur_km(self) -> Decimal:
        return self.p["eur_km"] * self.factor

    @property
    def pct_rc(self) -> Decimal:
        fact = self.p["facturacion_anual"]
        return (self.p["prima_rc"] / fact if fact else CERO) + self.p["franquicia"] + self.p["cese"]

    def precio_cerrado(self, tipo: TipoEncargo, unidades: Decimal) -> Decimal:
        return (tipo.precio_fijo + tipo.precio_unidad * unidades) * self.factor

    def tareas_de(self, *categorias: str | None) -> list[TareaCatalogo]:
        """Tareas del catálogo de esas categorías y las comunes."""
        return [t for t in self.catalogo.values() if t.categoria is None or t.categoria in categorias]


def _hasta_el_anio(filas, anio: int, clave) -> dict:
    """De filas ordenadas por año, la última de cada clave con año ≤ `anio`."""
    vistos: dict = {}
    for f in filas:
        if f["anio"] <= anio:
            vistos[clave(f)] = f
    return vistos


def cargar_config(con, anio: int) -> Config:
    valores = _hasta_el_anio(con.execute("SELECT * FROM calc_parametros ORDER BY anio").fetchall(), anio,
                             lambda f: f["clave"])
    p: dict = {}
    for clave, (defecto, _) in PARAMETROS.items():
        valor = valores[clave]["valor"] if clave in valores else defecto
        p[clave] = valor if clave == "tarifa_modo" else D(valor)

    tipos = {
        t["codigo"]: TipoEncargo(t["codigo"], t["descripcion"], D(str(t["viajes_defecto"])), t["unidades"],
                                 t["grupo_fases"], metodo=t["metodo"], categoria=t["categoria"],
                                 documento_urbanismo=t["documento_urbanismo"],
                                 fases={k: D(v) for k, v in json.loads(t["fases"]).items()} if t["fases"] else None)
        for t in con.execute("SELECT * FROM tipos_encargo WHERE activo = 1 ORDER BY codigo")
    }
    for f in _hasta_el_anio(con.execute("SELECT * FROM calc_precios ORDER BY anio").fetchall(), anio,
                            lambda f: f["tipo"]).values():
        if f["tipo"] in tipos:
            tipos[f["tipo"]].precio_fijo = D(str(f["fijo"]))
            tipos[f["tipo"]].precio_unidad = D(str(f["por_unidad"]))
    catalogo = {
        f["id"]: TareaCatalogo(f["id"], f["categoria"], f["nombre"], f["unidad"] or "", D(str(f["horas_fijas"])),
                               D(str(f["horas_unidad"])), f["nota"])
        for f in con.execute("SELECT * FROM catalogo_tareas WHERE activo = 1 ORDER BY categoria, orden, nombre")
    }
    for f in con.execute("SELECT s.tipo, s.tarea_id FROM tareas_sugeridas s JOIN catalogo_tareas c"
                         " ON c.id = s.tarea_id WHERE c.activo = 1 ORDER BY s.orden"):
        if f["tipo"] in tipos:
            tipos[f["tipo"]].sugeridas.append(f["tarea_id"])

    fases: dict = {}
    for f in con.execute("SELECT * FROM fases_facturacion ORDER BY grupo, orden"):
        fases.setdefault(f["grupo"], []).append((f["nombre"], D(str(f["pct"]))))

    # Coste hora: el del año o, si no se ha puesto, el del último año anterior que lo tenga (ver coste_hora.py)
    from . import coste_hora

    return Config(anio=anio, p=p, tipos=tipos, fases=fases, catalogo=catalogo,
                  coste_personal=coste_hora.coste_personal(con, anio),
                  coste_indirecto=[dict(f) for f in coste_hora.indirectos(con, anio)])


# --- Entrada y resultado -------------------------------------------------------------

@dataclass
class Entrada:
    tipo: str
    modo: str = "tareas"
    superficie: Decimal = CERO          # m² del encargo (cantidades de las tareas por m² o ha)
    visitas: Decimal = CERO
    km_ida: Decimal = CERO
    viajes: Decimal | None = None       # None = por defecto
    suplidos: Decimal = CERO
    externalizado: Decimal = CERO       # coste de trabajos externalizados
    descuento_pct: Decimal = CERO       # tanto por uno
    plazo_semanas: Decimal | None = None
    importe_definitivo: Decimal | None = None   # base imponible elegida por el estudio
    urgencia_pct: Decimal = CERO        # incremento por urgencia sobre los honorarios (0 o 10 %–50 %)
    visado_provincia: str | None = None # provincia de la obra: se suma el visado de su colegio
    impresion: bool = False             # se suma la impresión del proyecto
    hitos: list[dict] | None = None     # hitos de facturación [{nombre, pct}] (None = los del tipo)
    # Unidades del encargo (viviendas, propietarios…: tareas por unidad y precio cerrado) y, en el precio
    # cerrado, otro precio para este encargo (sin IVA)
    unidades: Decimal = CERO
    otro_precio: Decimal | None = None
    # Estimación por PEM y superficies (edificación): filas de uso, factores de complejidad y rendimiento
    # (Bajo / Medio / Alto, los mismos para las dos estimaciones), fases, PEM y tipología; horas elegidas.
    usos: list[dict] = field(default_factory=list)          # [{"superficie", "uso", "tipologia", "intervencion"}]
    factores: dict[str, str] = field(default_factory=dict)
    fases: dict[str, Decimal] | None = None                 # None = todas
    pem: Decimal | None = None
    tipologia_alta: str | None = None
    # P3C: copia de «Superficies y usos» del expediente que se usó (de ahí salen usos, tipología alta y PEM),
    # módulos de PEM escritos para este presupuesto (nº de fila → €/m²) y calidad.
    superficies: list[dict] = field(default_factory=list)
    pem_modulos: dict[str, Decimal] = field(default_factory=dict)
    calidad: str = "media"
    fuente_horas: str = "baja"                              # baja / alta / media / propias / urbanismo
    horas_propias: Decimal | None = None
    # Por horas (automático): horas totales escritas a mano (None = las de las tareas del tipo)
    horas_totales: Decimal | None = None
    # Tareas elegidas: [{"id" (del catálogo o None), "nombre", "unidad", "cantidad" (None = la de los
    # datos del encargo), "horas_fijas", "horas_unidad", "horas" (corregidas a mano o None)}]
    tareas: list[dict] = field(default_factory=list)
    # Urbanismo: magnitud principal, unidades del dato que suma horas, casilla que multiplica,
    # documentos opcionales, fases (None = las de partida) e innovación (1 = nueva redacción).
    urb_x: Decimal = CERO
    urb_unidades: Decimal = CERO
    urb_factor: bool = False
    urb_opcionales: list[str] = field(default_factory=list)
    urb_fases: dict[str, Decimal] | None = None
    urb_innovacion: Decimal = D(1)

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
        dec = lambda clave, defecto="0": D(d.get(clave, defecto))  # noqa: E731
        horas_totales = num(d.get("horas_totales"))
        if horas_totales is None and (D(d.get("horas_doc", "0")) or D(d.get("horas_do", "0"))):
            horas_totales = D(d.get("horas_doc", "0")) + D(d.get("horas_do", "0"))   # presupuestos antiguos
        return cls(
            tipo=d["tipo"], modo=d.get("modo", "tareas"), superficie=dec("superficie"), visitas=dec("visitas"),
            km_ida=dec("km_ida"),
            viajes=num(d.get("viajes")), suplidos=dec("suplidos"), externalizado=dec("externalizado"),
            descuento_pct=dec("descuento_pct"), plazo_semanas=num(d.get("plazo_semanas")),
            importe_definitivo=num(d.get("importe_definitivo")), unidades=dec("unidades"),
            urgencia_pct=dec("urgencia_pct"), visado_provincia=d.get("visado_provincia"),
            hitos=[{"nombre": h["nombre"], "pct": D(h["pct"]),
                    **({"semanas": D(h["semanas"])} if h.get("semanas") not in (None, "") else {}),
                    **({"estudio": bool(h["estudio"])} if "estudio" in h else {})}
                   for h in d["hitos"]] if d.get("hitos") else None,
            impresion=bool(d.get("impresion")),
            otro_precio=num(d.get("otro_precio")),
            usos=[{**u, "superficie": D(u["superficie"])} for u in d.get("usos", [])],
            factores=d.get("factores", d.get("factores_baja", {})),
            fases={k: D(v) for k, v in d["fases"].items()} if d.get("fases") else None,
            pem=num(d.get("pem")), tipologia_alta=d.get("tipologia_alta"),
            superficies=list(d.get("superficies", [])), calidad=d.get("calidad", "media"),
            pem_modulos={k: D(v) for k, v in (d.get("pem_modulos") or {}).items()},
            fuente_horas=d.get("fuente_horas", "baja"), horas_propias=num(d.get("horas_propias")),
            horas_totales=horas_totales,
            tareas=[{**t, "cantidad": num(t.get("cantidad")), "horas_fijas": D(t["horas_fijas"]),
                     "horas_unidad": D(t["horas_unidad"]), "horas": num(t.get("horas"))}
                    for t in d.get("tareas", [])],
            urb_x=dec("urb_x"), urb_unidades=dec("urb_unidades"), urb_factor=bool(d.get("urb_factor")),
            urb_opcionales=list(d.get("urb_opcionales", [])),
            urb_fases={k: D(v) for k, v in d["urb_fases"].items()} if d.get("urb_fases") else None,
            urb_innovacion=dec("urb_innovacion", "1"),
        )


@dataclass
class Linea:
    orden: int | str
    bloque: str                 # siempre «TECNICO» (se conserva para los documentos)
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
    nota: str | None = None


@dataclass
class Resultado:
    tipo: str
    descripcion_tipo: str
    tarifa: Decimal
    factor: Decimal             # factor de actualización del año
    lineas: list[Linea]
    viajes: Decimal
    horas_tecnicas: Decimal
    horas_imprevistos: Decimal  # siempre 0: los imprevistos son una tarea más
    horas_viaje: Decimal
    total_horas: Decimal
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
    modo: str = "tareas"
    referencias: dict | None = None       # horas de las estimaciones (baja, alta, media) o de urbanismo
    fuente_horas: str | None = None
    baja: dict | None = None              # detalle de la estimación baja
    alta: dict | None = None              # detalle de la estimación alta
    base_calculada: Decimal | None = None # base antes de fijar el importe definitivo
    ajuste: Decimal = CERO                # importe definitivo − base calculada
    precio: dict | None = None            # precio cerrado: fijo, por_unidad, unidades, importe, otro
    urgencia: Decimal = CERO              # importe del incremento por urgencia
    visado: Decimal = CERO                # precio de visado (coste, con IVA)
    impresion: Decimal = CERO             # impresión del proyecto (coste, con IVA)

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


def _redondeo_arriba(valor: Decimal, multiplo: Decimal) -> Decimal:
    if multiplo <= 0:
        return valor
    return (valor / multiplo).to_integral_value(rounding=ROUND_CEILING) * multiplo


def tarea_de_catalogo(t: TareaCatalogo, cantidad=None, horas: Decimal | None = None) -> dict:
    """Tarea del catálogo tal como se guarda en el presupuesto (copia: no cambia si el catálogo cambia).

    `cantidad` None = la que salga de los datos del encargo.
    """
    return {"id": t.id, "nombre": t.nombre, "unidad": t.unidad, "cantidad": None if cantidad is None else D(cantidad),
            "horas_fijas": t.horas_fijas, "horas_unidad": t.horas_unidad, "horas": horas}


def calcular(cfg: Config, e: Entrada) -> Resultado:
    if e.tipo not in cfg.tipos:
        raise DatoInvalido(f"Tipo de encargo desconocido: {e.tipo}.")
    if e.modo not in MODOS:
        raise DatoInvalido(f"Forma de cálculo desconocida: {e.modo}.")
    tipo = cfg.tipos[e.tipo]
    tarifa = cfg.tarifa
    p = cfg.p

    lineas: list[Linea] = []
    referencias = baja = alta = precio = None
    if e.modo == "superficie":
        lineas, referencias, baja, alta = _lineas_superficie(e, tarifa)
    elif e.modo == "horas":
        lineas, referencias = _lineas_automaticas(cfg, tipo, e, tarifa)
    elif e.modo == "urbanismo":
        lineas, referencias = _lineas_urbanismo(tipo, e, tarifa)
    elif e.modo == "precio":
        importe = cfg.precio_cerrado(tipo, e.unidades)
        if e.otro_precio is not None:
            if e.otro_precio <= 0:
                raise DatoInvalido("El otro precio debe ser mayor que cero.")
            precio = {"fijo": tipo.precio_fijo * cfg.factor, "por_unidad": tipo.precio_unidad * cfg.factor,
                      "unidades": e.unidades, "tarifa": importe, "otro": True, "importe": e.otro_precio}
        elif importe <= 0:
            raise DatoInvalido(f"El tipo {tipo.codigo} no tiene precio cerrado: ponlo en Configuración → "
                               "Calculadora y tarifas anuales, o escribe otro precio para este encargo.")
        else:
            precio = {"fijo": tipo.precio_fijo * cfg.factor, "por_unidad": tipo.precio_unidad * cfg.factor,
                      "unidades": e.unidades, "tarifa": importe, "otro": False, "importe": importe}
    elif e.modo == "tareas":
        lineas = lineas_de_tareas(e.tareas, e, tarifa)

    h_tec = sum((l.horas_finales for l in lineas), CERO)
    viajes = e.viajes if e.viajes is not None else tipo.viajes_defecto + e.visitas
    h_viaje = viajes * e.km_ida * 2 / p["velocidad"] if p["velocidad"] else CERO
    importe_viajes = h_viaje * tarifa * p["viaje_pct"]
    total_h = h_tec + h_viaje

    km = viajes * e.km_ida * 2 * cfg.eur_km
    ext = e.externalizado * (1 + p["externalizado_pct"])
    if e.urgencia_pct and not URGENCIA_MIN <= e.urgencia_pct <= URGENCIA_MAX:
        raise DatoInvalido("La urgencia va del 10 % al 50 % (o vacía, sin urgencia).", "urgencia")
    superficie_total = sum((D(u["superficie"]) for u in e.usos), CERO) or e.superficie
    visado_importe = _visado(tipo, e, superficie_total)
    impresion_importe = impresion(cfg, superficie_total) if e.impresion else CERO
    costes = visado_importe + impresion_importe
    if precio:
        # Precio cerrado: ya incluye el tiempo y el seguro; solo se suman kilometraje, externalizado,
        # urgencia, visado e impresión, y no se redondea (124,71 € se queda en 124,71 €).
        importe_viajes = h_viaje = total_h = CERO
        urgencia = precio["importe"] * e.urgencia_pct
        honorarios, rc = precio["importe"] + urgencia, CERO
        descuento = -(honorarios + km + ext) * e.descuento_pct
        base_calculada = (honorarios + km + ext + costes + descuento).quantize(D("0.01"), ROUND_HALF_UP)
    else:
        urgencia = (h_tec * tarifa + importe_viajes) * e.urgencia_pct
        honorarios = h_tec * tarifa + importe_viajes + urgencia
        rc = honorarios * cfg.pct_rc
        descuento = -(honorarios + rc + km + ext) * e.descuento_pct
        base_calculada = _redondeo_arriba(honorarios + rc + km + ext + costes + descuento, p["redondeo"])
    base = base_calculada
    if e.importe_definitivo is not None:
        if e.importe_definitivo <= 0:
            raise DatoInvalido("El importe definitivo debe ser mayor que cero.")
        base = e.importe_definitivo
    iva = base * p["iva"]
    total = base + iva + e.suplidos

    # Rentabilidad
    estructura = total_h * cfg.coste_indirecto_hora
    beneficio = base - km - e.externalizado - rc - costes - estructura
    impuestos = max(CERO, beneficio) * p["impuestos"]
    neto = beneficio - impuestos
    rentabilidad = {
        "estructura": estructura, "beneficio_antes_impuestos": beneficio, "impuestos": impuestos,
        "ingreso_neto": neto, "neto_por_hora": neto / total_h if total_h else CERO,
        "margen_coste_completo": base - km - e.externalizado - rc - costes - total_h * cfg.coste_hora,
        **horas_rentables(cfg, base - km - e.externalizado - rc - costes),
    }

    fases = [{"nombre": n, "pct": pct, "importe": base * pct} for n, pct in hitos_de(cfg, e)]

    hs = cfg.horas_semana
    semanas = total_h / hs if hs else CERO
    dedicacion = (total_h / (e.plazo_semanas * hs)) if (e.plazo_semanas and hs) else None

    return Resultado(
        tipo=tipo.codigo, descripcion_tipo=tipo.descripcion, tarifa=tarifa, factor=cfg.factor, lineas=lineas,
        viajes=viajes, horas_tecnicas=h_tec, horas_imprevistos=CERO, horas_viaje=h_viaje, total_horas=total_h,
        importe_viajes=importe_viajes, honorarios=honorarios, pct_rc=cfg.pct_rc, rc=rc, kilometraje=km,
        externalizado=ext, descuento=descuento, base=base, iva=iva, suplidos=e.suplidos, total=total,
        euros_hora_efectivos=base / total_h if total_h else CERO,
        semanas_dedicacion=semanas, dedicacion_plazo=dedicacion, rentabilidad=rentabilidad, fases=fases,
        modo=e.modo, referencias=referencias,
        fuente_horas=e.fuente_horas if e.modo in ("superficie", "urbanismo") else (
            "propias" if e.modo == "horas" and e.horas_totales is not None else None),
        baja=baja, alta=alta, base_calculada=base_calculada, ajuste=base - base_calculada, precio=precio,
        urgencia=urgencia, visado=visado_importe, impresion=impresion_importe,
    )


def hitos_de(cfg: Config, e: Entrada) -> list[tuple[str, Decimal]]:
    """Hitos de facturación del presupuesto: los elegidos (tienen que sumar el 100 %) o los del tipo."""
    if not e.hitos:
        tipo = cfg.tipos.get(e.tipo)
        return cfg.fases.get(tipo.grupo_fases, []) if tipo else []
    for h in e.hitos:
        if not h["nombre"].strip() or h["pct"] <= 0:
            raise DatoInvalido("Cada hito de facturación lleva un nombre y un porcentaje mayor que cero.", "hitos")
    suma = sum((h["pct"] for h in e.hitos), CERO)
    if abs(suma - 1) > D("0.0001"):
        raise DatoInvalido(f"Los hitos de facturación suman el {suma * 100:.2f} %; tienen que sumar el 100 %.",
                           "hitos")
    return [(h["nombre"].strip(), h["pct"]) for h in e.hitos]


def _visado(tipo: TipoEncargo, e: Entrada, superficie: Decimal) -> Decimal:
    from . import visado

    if not e.visado_provincia:
        return CERO
    if e.visado_provincia not in visado.PROVINCIAS:
        raise DatoInvalido(f"Provincia de visado desconocida: {e.visado_provincia}.", "visado_provincia")
    ha = e.urb_x if e.modo == "urbanismo" else superficie / 10000
    return visado.precio(e.visado_provincia, tipo.codigo, tipo.categoria, e.usos, superficie, e.pem, ha)


def impresion(cfg: Config, superficie: Decimal) -> Decimal:
    """Impresión de un proyecto: por cada copia, las páginas A4 a doble cara, los planos (los de 200 m²
    en proporción a la superficie, como mínimo uno), la caja, la encuadernación y las pegatinas."""
    p = cfg.p
    planos = max(D(1), (p["imp_planos"] * superficie / 200).to_integral_value(rounding=ROUND_CEILING))
    por_copia = (p["imp_paginas"] / 2 * p["imp_hoja"] + planos * p["imp_plano"] + p["imp_caja"]
                 + p["imp_espiral"] + p["imp_pegatinas"])
    return (p["imp_copias"] * por_copia * cfg.factor).quantize(D("0.01"), ROUND_HALF_UP)


def _partes_alta(fases: dict[str, Decimal] | None) -> dict[str, Decimal]:
    """Parte de cada grupo de fases de la estimación alta que entra según las fases del encargo."""
    elegidas = fases or estimacion_baja.FASES_DEFECTO
    partes = {}
    for grupo, nombres in _GRUPOS_FASES.items():
        defecto = sum((estimacion_baja.FASES_DEFECTO[n] for n in nombres), CERO)
        partes[grupo] = sum((elegidas.get(n, CERO) for n in nombres), CERO) / defecto
    return partes


def niveles_alta(factores: dict[str, str]) -> dict[str, str]:
    """Los factores únicos (Bajo / Medio / Alto) llevados a la estimación alta: cada factor de complejidad
    toma su primer, segundo o tercer nivel. La estimación alta no tiene esos factores de rendimiento (su
    rendimiento depende de la distancia a la obra)."""
    posicion = {"Bajo": 0, "Medio": 1, "Alto": 2}
    niveles = {}
    for factor, (grupo, opciones) in estimacion_alta.FACTORES.items():
        if grupo == "complejidad":
            nombres = list(opciones)
            niveles[factor] = nombres[min(posicion.get(factores.get(factor, "Medio"), 1), len(nombres) - 1)]
    return niveles


def estimar_alta(e: Entrada) -> dict | None:
    """Estimación alta del encargo, si hay superficie, PEM y tipología (superficie construida, sin piscina ni
    urbanización, cuando viene de «Superficies y usos»)."""
    superficie = (sum((D(s["m2"]) for s in e.superficies if s["clase"] in ("distribuida", "no_distribuida", "porches",
                                                                              "garaje")), CERO)
                  if e.superficies else sum((D(u["superficie"]) for u in e.usos), CERO))
    if not (superficie and e.pem and e.tipologia_alta):
        return None
    try:
        return estimacion_alta.calcular(superficie, e.pem, e.tipologia_alta, niveles_alta(e.factores), e.km_ida,
                                        _partes_alta(e.fases))
    except ValueError as exc:
        raise DatoInvalido(str(exc)) from exc


def lineas_de_tareas(tareas: list[dict], e: Entrada, tarifa) -> list[Linea]:
    """Líneas de las tareas: horas fijas + horas por unidad × cantidad (la escrita o la del encargo)."""
    lineas = []
    for i, t in enumerate(tareas, start=1):
        if not (t.get("nombre") or "").strip():
            raise DatoInvalido(f"La tarea {i} necesita un nombre.")
        cantidad = t["cantidad"] if t["cantidad"] is not None else cantidad_de(t.get("unidad") or "", e)
        if cantidad < 0 or (t["horas"] is not None and t["horas"] < 0):
            raise DatoInvalido(f"«{t['nombre']}»: la cantidad y las horas no pueden ser negativas.")
        calculadas = t["horas_fijas"] + t["horas_unidad"] * cantidad
        finales = t["horas"] if t["horas"] is not None else calculadas
        lineas.append(Linea(i, "TECNICO", t["nombre"], t.get("unidad") or "", t["horas_fijas"], t["horas_unidad"],
                            cantidad, calculadas, True, t["horas"], finales, finales * tarifa))
    return lineas


def _lineas_automaticas(cfg: Config, tipo: TipoEncargo, e: Entrada, tarifa):
    """Por horas: las tareas que sugiere el tipo con las cantidades del encargo, o las horas totales escritas."""
    tareas = [tarea_de_catalogo(cfg.catalogo[i]) for i in tipo.sugeridas if i in cfg.catalogo]
    lineas = lineas_de_tareas(tareas, e, tarifa)
    calculadas = sum((l.horas_finales for l in lineas), CERO)
    if e.horas_totales is not None:
        if e.horas_totales <= 0:
            raise DatoInvalido("Las horas totales deben ser más de cero.")
        lineas = [Linea("TOTAL", "TECNICO", "Horas del encargo", "", CERO, CERO, D(1), calculadas, True,
                        e.horas_totales, e.horas_totales, e.horas_totales * tarifa)]
    elif not tareas:
        raise DatoInvalido(f"El tipo {tipo.codigo} no sugiere tareas: escribe las horas totales o elígelas por tareas.")
    return lineas, {"tareas": calculadas}


def _lineas_superficie(e: Entrada, tarifa):
    """Líneas de documentación y dirección de obra del modo «superficie»."""
    baja = alta = None
    if e.usos:
        try:
            rb = estimacion_baja.calcular(estimacion_baja.EntradaBaja(
                [estimacion_baja.Uso(D(u["superficie"]), u["uso"], u["tipologia"],
                                     u.get("intervencion", "Nueva planta")) for u in e.usos],
                factores={k: v for k, v in e.factores.items() if v and v != "Medio"},
                fases=e.fases or dict(estimacion_baja.FASES_DEFECTO)))
        except ValueError as exc:
            raise DatoInvalido(str(exc)) from exc
        baja = {"superficie_total": rb.superficie_total, "horas_m2_base": rb.horas_m2_base,
                "factor_complejidad": rb.factor_complejidad, "factor_rendimiento": rb.factor_rendimiento,
                "horas_documentacion": rb.horas_documentacion, "horas_direccion": rb.horas_direccion,
                "total": rb.horas_total}
    alta = estimar_alta(e)
    referencias = {}
    if baja:
        referencias["baja"] = baja["total"]
    if alta:
        referencias["alta"] = alta["total"]
    if len(referencias) == 2:
        referencias["media"] = (referencias["baja"] + referencias["alta"]) / 2
    if e.fuente_horas == "propias":
        if not e.horas_propias or e.horas_propias <= 0:
            raise DatoInvalido("Escribe tus horas o elige una de las estimaciones.")
        total = e.horas_propias
    elif e.fuente_horas in referencias:
        total = referencias[e.fuente_horas]
    elif referencias:
        total = referencias.get("baja", next(iter(referencias.values())))
    else:
        raise DatoInvalido("Añade al menos un uso con su superficie (estimación baja) o el PEM y la "
                           "tipología (estimación alta).")
    # Reparto entre documentación y dirección de obra según las fases.
    if baja and baja["total"]:
        parte_doc = baja["horas_documentacion"] / baja["total"]
    elif alta and alta["total"]:
        g = alta["por_grupo"]
        parte_doc = 1 - (g["DO"] + g["LIQ"]) / alta["total"]
    else:
        parte_doc = D("0.7")
    doc, direc = total * parte_doc, total * (1 - parte_doc)
    lineas = []
    for orden, nombre, horas in (("DOC", "Documentación", doc), ("DO", "Dirección de obra", direc)):
        if horas:
            lineas.append(Linea(orden, "TECNICO", nombre, "", CERO, CERO, D(1), horas, True, None, horas,
                                horas * tarifa))
    return lineas, referencias, baja, alta


def _lineas_urbanismo(tipo: TipoEncargo, e: Entrada, tarifa):
    documento = tipo.documento_urbanismo or urbanismo.documento_de(tipo.codigo)
    if not documento:
        raise DatoInvalido(f"El tipo {tipo.codigo} no tiene documento de urbanismo: elígelo en "
                           "Configuración → Calculadora y tarifas anuales.")
    doc = urbanismo.DOCUMENTOS[documento]
    if e.urb_x <= 0:
        raise DatoInvalido(f"Indica {doc.magnitud[0].lower() + doc.magnitud[1:]}.")
    desconocidos = set(e.urb_opcionales) - set(doc.opcionales)
    if desconocidos:
        raise DatoInvalido(f"Documentación opcional que no corresponde a {doc.nombre.lower()}: "
                           f"{', '.join(sorted(desconocidos))}.")
    if not 0 < e.urb_innovacion <= 1:
        raise DatoInvalido("El porcentaje de innovación va de 1 a 100 %.")
    calculadas = urbanismo.horas(documento, e.urb_x, e.urb_unidades, len(e.urb_opcionales), e.urb_factor,
                                 e.urb_fases, e.urb_innovacion)
    if e.fuente_horas == "propias":
        if not e.horas_propias or e.horas_propias <= 0:
            raise DatoInvalido("Escribe tus horas o usa las de urbanismo.")
        horas = e.horas_propias
    else:
        horas = calculadas
    linea = Linea("URB", "TECNICO", doc.nombre, "", CERO, CERO, D(1), calculadas, True,
                  horas if horas != calculadas else None, horas, horas * tarifa)
    return [linea], {"urbanismo": calculadas}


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

def _numero(valor, que: str) -> Decimal:
    """Número escrito por el usuario (a la española) o ya numérico (del programa)."""
    from .expedientes import leer_numero

    if isinstance(valor, (int, float, Decimal)):
        return D(str(valor))
    try:
        return leer_numero(str(valor if valor not in (None, "") else 0))
    except Exception as exc:
        raise DatoInvalido(f"{que}: «{valor}» no es un número.") from exc


def guardar_parametro(con, anio: int, clave: str, valor) -> None:
    if clave not in PARAMETROS:
        raise DatoInvalido(f"Parámetro desconocido: {clave}.")
    if clave == "tarifa_modo":
        if valor not in ("MANUAL", "COSTE"):
            raise DatoInvalido("El origen de la tarifa debe ser MANUAL o COSTE.")
        texto = valor
    else:
        numero = _numero(valor, PARAMETROS[clave][1])
        if clave == "factor_actualizacion" and numero <= 0:
            raise DatoInvalido("El factor de actualización tiene que ser mayor que cero (2025 = 1).")
        texto = str(numero)
    with transaccion(con):
        con.execute(
            "INSERT INTO calc_parametros (anio, clave, valor) VALUES (?, ?, ?)"
            " ON CONFLICT (anio, clave) DO UPDATE SET valor = excluded.valor",
            (anio, clave, texto),
        )


# Ids fijos de la configuración inicial (iguales en todos los equipos; ver `bd.id_fijo`).
def id_tarea_inicial(categoria: str | None, nombre: str) -> str:
    return id_fijo("catalogo_tareas", categoria, nombre)


def id_coste_personal(anio: int, grupo: str) -> str:
    return id_fijo("calc_coste_personal", anio, grupo)


def id_coste_indirecto(anio: int, concepto: str) -> str:
    return id_fijo("calc_coste_indirecto", anio, concepto)


def cargar_configuracion_inicial(con, anio: int = 2025) -> dict[str, int]:
    """Pone la configuración inicial del programa en lo que falte (no toca lo ya configurado).

    Parámetros, precios y coste hora se guardan en `anio` (por defecto 2025, el año base) y valen para
    los años siguientes hasta que se cambien. Devuelve cuántos tipos y tareas se han añadido.
    """
    from . import calculadora_inicial as ini

    hechos = {"tipos": 0, "tareas": 0}
    with transaccion(con):
        if not con.execute("SELECT 1 FROM calc_parametros").fetchone():
            for clave, valor in ini.PARAMETROS.items():
                guardar_parametro(con, anio, clave, valor)
        if not con.execute("SELECT 1 FROM fases_facturacion").fetchone():
            for grupo, lista in ini.FASES_FACTURACION.items():
                for i, (nombre, pct) in enumerate(lista, start=1):
                    con.execute("INSERT INTO fases_facturacion VALUES (?, ?, ?, ?)", (grupo, i, nombre, pct))
        if not con.execute("SELECT 1 FROM calc_coste_personal").fetchone():
            for c in ini.COSTE_PERSONAL:
                con.execute("INSERT INTO calc_coste_personal VALUES (?, ?, ?, ?, ?, ?, ?)",
                            (id_coste_personal(anio, c["grupo"]), anio, c["grupo"], c["coste_anual"], c["jornada_h"],
                             c["pct_facturable"], c.get("personas", 1)))
        if not con.execute("SELECT 1 FROM calc_coste_indirecto").fetchone():
            for c in ini.COSTE_INDIRECTO:
                con.execute("INSERT INTO calc_coste_indirecto VALUES (?, ?, ?, ?, ?)",
                            (id_coste_indirecto(anio, c["concepto"]), anio, c["concepto"], c["importe"],
                             c["periodicidad"]))
        # Catálogo de tareas: solo si está vacío
        ids: dict[int, str] = {}
        if not con.execute("SELECT 1 FROM catalogo_tareas").fetchone():
            for i, (categoria, nombre, unidad, fijas, por_ud, nota) in enumerate(ini.TAREAS):
                ids[i] = guardar_tarea(con, None, categoria if _categoria_existe(con, categoria) else None,
                                       nombre, unidad, fijas, por_ud, nota, orden=i + 1,
                                       id_nuevo=id_tarea_inicial(categoria, nombre))
                hechos["tareas"] += 1
        # Tipos: los de la configuración, los de urbanismo y los que falten
        tipos = [(c, d, v, u, g) for c, d, v, u, g in ini.TIPOS]
        grupos = {g for g, in con.execute("SELECT DISTINCT grupo FROM fases_facturacion")}
        for codigo, doc in urbanismo.DOCUMENTOS.items():
            if codigo not in {t[0] for t in tipos}:
                grupo = "URB_PROY" if doc.grupo == urbanismo.EJECUCION else "URB_PLAN"
                tipos.append((codigo, doc.nombre, 2, doc.extra[0].lower() if doc.extra else None,
                              grupo if grupo in grupos else "TRABAJO"))
        for codigo, descripcion, viajes, unidades, grupo in tipos:
            if con.execute("SELECT 1 FROM tipos_encargo WHERE codigo = ?", (codigo,)).fetchone():
                continue
            categoria = ini.CATEGORIA_TIPO.get(codigo)
            guardar_tipo(con, codigo, descripcion, viajes, unidades, grupo, ini.METODO_TIPO.get(codigo),
                         categoria=categoria if _categoria_existe(con, categoria) else None,
                         fases=ini.FASES_TIPO.get(codigo),
                         sugeridas=[ids[i] for i in ini.SUGERIDAS.get(codigo, []) if i in ids])
            if codigo in ini.PRECIOS:
                guardar_precio(con, anio, codigo, *ini.PRECIOS[codigo])
            hechos["tipos"] += 1
    return hechos


def _categoria_existe(con, categoria: str | None) -> bool:
    from . import categorias

    return bool(categoria) and categorias.existe(con, categoria)


def guardar_tipo(con, codigo: str, descripcion: str, viajes_defecto=0, unidades: str | None = None,
                 grupo_fases: str = "TRABAJO", metodo: str | None = None, categoria: str | None = None,
                 documento_urbanismo: str | None = None, fases: dict | None = None,
                 sugeridas: list[str] | None = None) -> None:
    """Crea o cambia un tipo de encargo. Sin método ni categoría, se proponen a partir del código.

    `sugeridas`: ids de las tareas del catálogo que se proponen marcadas (None = no se tocan).
    """
    import re

    from . import categorias

    codigo = (codigo or "").strip().upper()
    if not re.fullmatch(r"[A-Z0-9_]{2,40}", codigo):
        raise DatoInvalido("El código del tipo va en mayúsculas, sin espacios (p. ej. CEE_PISO).")
    if not (descripcion or "").strip():
        raise DatoInvalido("La descripción del tipo es obligatoria.")
    categoria = categoria or categoria_por_defecto(con, codigo)
    if categoria and not categorias.existe(con, categoria):
        raise DatoInvalido(f"Categoría de encargo desconocida: {categoria}.")
    metodo = metodo or metodo_por_defecto(codigo, categoria)
    if metodo not in METODOS:
        raise DatoInvalido(f"Forma de cálculo desconocida: {metodo}.")
    documento_urbanismo = documento_urbanismo or urbanismo.documento_de(codigo)
    if documento_urbanismo and documento_urbanismo not in urbanismo.DOCUMENTOS:
        raise DatoInvalido(f"Documento de urbanismo desconocido: {documento_urbanismo}.")
    if metodo == "urbanismo" and not documento_urbanismo:
        raise DatoInvalido("Elige el documento de urbanismo con el que se calcula este tipo.")
    if fases:
        fases = {n: D(str(v)) for n, v in fases.items() if D(str(v))}
        if set(fases) - set(estimacion_baja.FASES_DEFECTO) or any(v < 0 for v in fases.values()):
            raise DatoInvalido("Fases de edificación no válidas.")
        if not fases or sum(fases.values()) > 1:
            raise DatoInvalido("Las fases del tipo tienen que sumar más de 0 y como mucho el 100 %.")
        if fases == dict(estimacion_baja.FASES_DEFECTO):
            fases = None
    fases_json = json.dumps({n: str(v) for n, v in fases.items()}) if fases else None
    viajes = float(_numero(viajes_defecto, "Viajes por defecto"))

    with transaccion(con):
        con.execute(
            "INSERT INTO tipos_encargo (codigo, descripcion, viajes_defecto, unidades, grupo_fases, metodo, categoria,"
            " documento_urbanismo, fases) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT (codigo) DO UPDATE SET"
            " descripcion = excluded.descripcion, viajes_defecto = excluded.viajes_defecto,"
            " unidades = excluded.unidades, grupo_fases = excluded.grupo_fases, metodo = excluded.metodo,"
            " categoria = excluded.categoria, documento_urbanismo = excluded.documento_urbanismo,"
            " fases = excluded.fases, activo = 1",
            (codigo, descripcion.strip(), viajes, unidades or None, grupo_fases or "TRABAJO", metodo, categoria,
             documento_urbanismo, fases_json),
        )
        if sugeridas is not None:
            fijar_sugeridas(con, codigo, sugeridas)


def guardar_precio(con, anio: int, tipo: str, fijo, por_unidad=0) -> None:
    """Precio cerrado de un tipo (euros de 2025, sin IVA): importe fijo + importe por unidad."""
    if not con.execute("SELECT 1 FROM tipos_encargo WHERE codigo = ?", (tipo,)).fetchone():
        raise DatoInvalido(f"Tipo de encargo desconocido: {tipo}.")
    fijo_d, unidad_d = _numero(fijo, "Precio fijo"), _numero(por_unidad, "Importe por unidad")
    if fijo_d < 0 or unidad_d < 0:
        raise DatoInvalido("El precio no puede ser negativo.")
    with transaccion(con):
        con.execute(
            "INSERT INTO calc_precios (anio, tipo, fijo, por_unidad) VALUES (?, ?, ?, ?)"
            " ON CONFLICT (anio, tipo) DO UPDATE SET fijo = excluded.fijo, por_unidad = excluded.por_unidad",
            (anio, tipo, str(fijo_d), str(unidad_d)),
        )


# --- Catálogo de tareas -----------------------------------------------------------------------

def guardar_tarea(con, id_tarea: str | None, categoria: str | None, nombre: str, unidad: str | None,
                  horas_fijas, horas_unidad, nota: str | None = None, orden: int | None = None,
                  id_nuevo: str | None = None) -> str:
    """Crea (sin id) o cambia una tarea del catálogo. Los presupuestos hechos no cambian.

    `id_nuevo`: id fijo para las tareas de la configuración inicial (si no, uno nuevo).
    """
    if not (nombre or "").strip():
        raise DatoInvalido("La tarea necesita un nombre.")
    if categoria and not _categoria_existe(con, categoria):
        raise DatoInvalido(f"Categoría de encargo desconocida: {categoria}.")
    fijas, por_ud = _numero(horas_fijas, "Horas fijas"), _numero(horas_unidad, "Horas por unidad")
    if fijas < 0 or por_ud < 0:
        raise DatoInvalido("Las horas no pueden ser negativas.")
    unidad = (unidad or "").strip()
    if por_ud and not unidad:
        raise DatoInvalido(f"«{nombre.strip()}»: con horas por unidad, di qué es la unidad (m², vivienda, visita…).")
    with transaccion(con):
        if id_tarea:
            cur = con.execute("UPDATE catalogo_tareas SET categoria = ?, nombre = ?, unidad = ?, horas_fijas = ?,"
                              " horas_unidad = ?, nota = ? WHERE id = ?",
                              (categoria or None, nombre.strip(), unidad, float(fijas), float(por_ud), nota or None,
                               id_tarea))
            if cur.rowcount == 0:
                raise DatoInvalido("No existe esa tarea.")
            return id_tarea
        id_tarea = id_nuevo or nuevo_id()
        if orden is None:
            orden = con.execute("SELECT COALESCE(MAX(orden), 0) + 1 FROM catalogo_tareas").fetchone()[0]
        con.execute("INSERT INTO catalogo_tareas (id, categoria, nombre, unidad, horas_fijas, horas_unidad, nota,"
                    " orden, activo) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 1)",
                    (id_tarea, categoria or None, nombre.strip(), unidad, float(fijas), float(por_ud), nota or None,
                     orden))
    return id_tarea


def quitar_tarea(con, id_tarea: str) -> None:
    """Quita una tarea del catálogo (y de las sugerencias). Los presupuestos hechos la conservan."""
    with transaccion(con):
        con.execute("UPDATE catalogo_tareas SET activo = 0 WHERE id = ?", (id_tarea,))
        con.execute("DELETE FROM tareas_sugeridas WHERE tarea_id = ?", (id_tarea,))


def fijar_sugeridas(con, tipo: str, ids: list[str]) -> None:
    """Tareas del catálogo que un tipo de encargo propone marcadas en sus presupuestos."""
    with transaccion(con):
        con.execute("DELETE FROM tareas_sugeridas WHERE tipo = ?", (tipo,))
        for i, id_tarea in enumerate(dict.fromkeys(ids), start=1):
            if not con.execute("SELECT 1 FROM catalogo_tareas WHERE id = ? AND activo = 1", (id_tarea,)).fetchone():
                raise DatoInvalido("Una de las tareas sugeridas no está en el catálogo.")
            con.execute("INSERT INTO tareas_sugeridas (tipo, tarea_id, orden) VALUES (?, ?, ?)", (tipo, id_tarea, i))
