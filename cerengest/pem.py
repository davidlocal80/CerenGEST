"""Estimación del presupuesto de ejecución material (PEM) y comparación con los
costes de referencia de los colegios.

- La ESTIMACIÓN es la del estudio: partidas de superficie × módulo (€/m²):
  distribuida, no distribuida (garaje, porches ya al 50 %), rehabilitación,
  demolición u otras. Los módulos propios del estudio (los de partida y los configurados) están en
  euros de 2025 y se multiplican por el factor de actualización del año (el de la calculadora).
- Los costes de referencia de los colegios NO entran en la estimación: se calculan
  aparte y solo se muestran para comparar (desviación en %).
  · COACYLE (Ávila, Burgos, Segovia, Soria, Valladolid) — CRC 2022:
        PR = M × Ct × Ci, con M = módulo de construcción (MBC) del Catastro del municipio
        (se usa la resolución de valores de referencia de 2026).
  · COAL (León, Palencia, Salamanca, Zamora) — Cuadro de estimación de costes:
        Pu = Pb × z × a × b (viviendas), Pb = 820 €/m² desde el 01/01/2026; espacios sin
        distribuir al 50 %; reformas × 0,6; criterio de visado: ±10 % sin más comprobaciones.
"""

from __future__ import annotations

import csv
import unicodedata
from dataclasses import dataclass, field
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from functools import lru_cache
from pathlib import Path

D = Decimal
CSV_CATASTRO = Path(__file__).parent / "referencias" / "catastro_modulos_2026.csv"

TIPOS_PARTIDA = {
    "distribuida": "Superficie distribuida",
    "no_distribuida": "Superficie no distribuida (garaje, porches al 50 %…)",
    "rehabilitacion": "Rehabilitación",
    "demolicion": "Demolición",
    "otro": "Otros (urbanización, piscina…)",
}
MODULOS_DEFECTO = {"distribuida": D(1700), "no_distribuida": D(1100), "rehabilitacion": D(1100),
                   "demolicion": D(100), "otro": D(0)}

# Tipología del edificio → coeficientes de cada colegio.
#   ct / ct_no_dist: coeficiente tipológico COACYLE de la parte principal y de garajes/porches.
#   coal: "vivienda" (Pb·z·a·b), "oficina" (0,9·Pb·z·a·b) o un coeficiente fijo sobre Pb.
TIPOLOGIAS = {
    "unifamiliar_aislada": {"etiqueta": "Vivienda unifamiliar aislada", "ct": D("1.25"), "ct_no_dist": D("0.65"),
                            "coal": "vivienda", "aislada": True},
    "unifamiliar_pareada": {"etiqueta": "Vivienda unifamiliar pareada", "ct": D("1.25"), "ct_no_dist": D("0.65"),
                            "coal": "vivienda", "aislada": False},
    "unifamiliar_hilera": {"etiqueta": "Vivienda unifamiliar en hilera o entre medianeras", "ct": D("1.15"),
                           "ct_no_dist": D("0.65"), "coal": "vivienda", "aislada": False},
    "colectiva_abierta": {"etiqueta": "Viviendas colectivas en edificación abierta", "ct": D("1.05"),
                          "ct_no_dist": D("0.53"), "coal": "vivienda", "aislada": True},
    "colectiva_manzana": {"etiqueta": "Viviendas colectivas en manzana cerrada", "ct": D("1.00"),
                          "ct_no_dist": D("0.53"), "coal": "vivienda", "aislada": False},
    "oficinas": {"etiqueta": "Oficinas en edificio exclusivo", "ct": D("1.50"), "ct_no_dist": D("0.53"),
                 "coal": "oficina", "aislada": False},
    "comercial_local": {"etiqueta": "Local comercial en edificio mixto", "ct": D("1.20"), "ct_no_dist": D("0.53"),
                        "coal": "oficina", "aislada": False},
    "nave_almacen": {"etiqueta": "Nave de almacenamiento", "ct": D("0.50"), "ct_no_dist": D("0.50"),
                     "coal": D("0.285"), "aislada": False},   # 0,5·(0,35 + 1,1·0,20 cerrada por 3+ lados)
    "nave_fabricacion": {"etiqueta": "Nave de fabricación en una planta", "ct": D("0.60"), "ct_no_dist": D("0.60"),
                         "coal": D("0.285"), "aislada": False},
    "garaje": {"etiqueta": "Garaje / aparcamiento", "ct": D("0.70"), "ct_no_dist": D("0.70"),
               "coal": D("0.70"), "aislada": False},
}
# COACYLE: coeficiente de intervención para las partidas de rehabilitación.
INTERVENCION_COACYLE = {
    "completa": ("Rehabilitación completa (no estructural)", D("0.92")),
    "instalaciones_acabados": ("Rehabilitación de instalaciones y acabados interiores", D("0.39")),
    "acabados": ("Rehabilitación de acabados interiores", D("0.23")),
    "energetica": ("Rehabilitación energética", D("0.15")),
}
COLEGIO_POR_PROVINCIA = {
    "AVILA": "COACYLE", "BURGOS": "COACYLE", "SEGOVIA": "COACYLE", "SORIA": "COACYLE", "VALLADOLID": "COACYLE",
    "LEON": "COAL", "PALENCIA": "COAL", "SALAMANCA": "COAL", "ZAMORA": "COAL",
}
# Precio base estimado del COAL (Pb, €/m²) por fecha de entrada en vigor.
PB_COAL = [(date(2026, 1, 1), D(820)), (date(2025, 1, 1), D(800)), (date(2023, 1, 1), D(760)),
           (date(2020, 9, 24), D(679)), (date(2020, 1, 1), D(646))]
TOLERANCIA_COAL = D("0.10")


def normalizar(texto: str) -> str:
    t = unicodedata.normalize("NFD", (texto or "").upper())
    t = "".join(c for c in t if unicodedata.category(c) != "Mn")
    return " ".join(t.replace("(", " ").replace(")", " ").split())


@lru_cache(maxsize=1)
def municipios() -> dict[str, dict]:
    """Módulos del Catastro 2026 por código INE de municipio."""
    with open(CSV_CATASTRO, encoding="utf-8") as f:
        return {fila["codigo_ine"]: {**fila, "mbc": D(fila["mbc"]), "mbr": D(fila["mbr"])}
                for fila in csv.DictReader(f, delimiter=";")}


def buscar_municipio(nombre: str, provincia: str | None = None) -> dict | None:
    """Busca por nombre (sin tildes, admite «Los Villares» / «Villares, Los»)."""
    objetivo = normalizar(nombre)
    if not objetivo:
        return None
    variantes = {objetivo}
    if "," in objetivo:
        nombre_, articulo = [p.strip() for p in objetivo.split(",", 1)]
        variantes.add(f"{articulo} {nombre_}")
    candidatos = [m for m in municipios().values() if normalizar(m["municipio"]) in variantes]
    if provincia:
        prov = normalizar(provincia)
        candidatos = [m for m in candidatos if normalizar(m["provincia"]) == prov] or candidatos
    return candidatos[0] if candidatos else None


def colegio_de(municipio: dict | None) -> str | None:
    return COLEGIO_POR_PROVINCIA.get(normalizar(municipio["provincia"])) if municipio else None


def pb_coal(fecha: date) -> Decimal:
    for desde, valor in PB_COAL:
        if fecha >= desde:
            return valor
    return PB_COAL[-1][1]


@dataclass
class Partida:
    tipo: str
    superficie: Decimal
    modulo: Decimal | None = None       # None = módulo por defecto del tipo
    concepto: str = ""
    grado_rehabilitacion: str = "completa"


@dataclass
class EntradaPEM:
    partidas: list[Partida]
    tipologia: str = "unifamiliar_aislada"
    plantas: int = 2                    # sobre rasante, para el COAL
    codigo_ine: str | None = None
    calidad: str = "media"              # básica / media / alta: elige el módulo recomendado


@dataclass
class ResultadoPEM:
    partidas: list[dict]
    pem: Decimal
    superficie: Decimal
    pem_m2: Decimal
    comparaciones: list[dict] = field(default_factory=list)
    referencias: dict = field(default_factory=dict)   # tipo de partida → módulo consolidado y sus fuentes
    horquilla: dict = field(default_factory=dict)     # PEM mínimo / bajo (P25) / central / alto (P75) / máximo


def _r2(x: Decimal) -> Decimal:
    return x.quantize(D("0.01"), rounding=ROUND_HALF_UP)


def referencia_coacyle(e: EntradaPEM, municipio: dict | None, m: Decimal | None = None) -> dict:
    """CRC del COACYLE. `m`: módulo escrito para el año (si no, el del Catastro del municipio)."""
    tip = TIPOLOGIAS[e.tipologia]
    m = m if m is not None else municipio["mbc"]
    lineas, total = [], D(0)
    for p in e.partidas:
        if p.tipo == "demolicion" or p.tipo == "otro":
            lineas.append({"concepto": p.concepto or TIPOS_PARTIDA[p.tipo], "superficie": p.superficie,
                           "pr": None, "importe": D(0), "nota": "sin coeficiente en el CRC"})
            continue
        ct = tip["ct_no_dist"] if p.tipo == "no_distribuida" else tip["ct"]
        ci = INTERVENCION_COACYLE[p.grado_rehabilitacion][1] if p.tipo == "rehabilitacion" else D(1)
        pr = m * ct * ci
        importe = pr * p.superficie
        total += importe
        lineas.append({"concepto": p.concepto or TIPOS_PARTIDA[p.tipo], "superficie": p.superficie,
                       "pr": _r2(pr), "importe": _r2(importe), "nota": f"M {m} × Ct {ct} × Ci {ci}"})
    origen = (f"módulo del Catastro 2026 de {municipio['municipio'].title()}" if municipio and m == municipio["mbc"]
              else "módulo escrito para el año")
    return {"colegio": "COACYLE", "metodo": f"CRC 2022 con {origen} (M = {m} €/m²)", "total": _r2(total),
            "lineas": lineas, "tolerancia": None}


def referencia_coal(e: EntradaPEM, fecha: date, pb: Decimal | None = None) -> dict:
    """Cuadro de estimación de costes del COAL. `pb`: precio base escrito para el año (si no, el publicado)."""
    tip = TIPOLOGIAS[e.tipologia]
    pb = pb if pb is not None else pb_coal(fecha)
    regla = tip["coal"]
    if regla in ("vivienda", "oficina"):
        a = D("1.10") if e.plantas <= 1 else D(1)
        b = D("1.10") if tip["aislada"] else D(1)
        ab = D("1.10") if (a > 1 and b > 1) else a * b      # aislada de una planta: a·b = 1,10
        pu = pb * ab * (D("0.9") if regla == "oficina" else D(1))
        nota_pu = f"Pb {pb} × a·b {ab}" + (" × 0,9" if regla == "oficina" else "")
    else:
        pu = pb * regla
        nota_pu = f"Pb {pb} × {regla}"
    lineas, total = [], D(0)
    for p in e.partidas:
        if p.tipo in ("demolicion", "otro"):
            lineas.append({"concepto": p.concepto or TIPOS_PARTIDA[p.tipo], "superficie": p.superficie,
                           "pr": None, "importe": D(0), "nota": "no contemplado en el cuadro"})
            continue
        factor, nota = D(1), nota_pu
        if p.tipo == "no_distribuida":
            factor, nota = D("0.5"), nota_pu + " × 50 % (sin distribuir)"
        elif p.tipo == "rehabilitacion":
            factor, nota = D("0.6"), nota_pu + " × 0,6 (reforma)"
        pr = pu * factor
        importe = pr * p.superficie
        total += importe
        lineas.append({"concepto": p.concepto or TIPOS_PARTIDA[p.tipo], "superficie": p.superficie,
                       "pr": _r2(pr), "importe": _r2(importe), "nota": nota})
    return {"colegio": "COAL", "metodo": f"Cuadro de estimación de costes (Pb = {pb} €/m² en {fecha.year})",
            "total": _r2(total), "lineas": lineas, "tolerancia": TOLERANCIA_COAL}


def calcular(e: EntradaPEM, modulos: dict[str, Decimal] | None = None, fecha: date | None = None,
             colegios: list[str] | None = None, obras: list[dict] | None = None,
             factor: Decimal = D(1)) -> ResultadoPEM:
    """PEM del estudio y, aparte, la comparación con los colegios indicados (o el que toque).

    `factor`: factor de actualización del año, que multiplica los módulos propios del estudio
    (euros de 2025). Los costes de referencia ya vienen actualizados a la fecha.
    """
    if e.tipologia not in TIPOLOGIAS:
        raise ValueError(f"Tipología desconocida: {e.tipologia}.")
    if not e.partidas:
        raise ValueError("Añade al menos una partida con superficie.")
    from . import costes

    fecha = fecha or date.today()
    referencias = {}
    for tipo in {p.tipo for p in e.partidas} | {"distribuida"}:
        c = costes.partida(tipo, e.tipologia, e.calidad, fecha, obras)
        referencias[tipo] = c
    recomendados = {t: c.valor for t, c in referencias.items() if c.valor is not None}
    propios = {t: v * factor for t, v in {**MODULOS_DEFECTO, **(modulos or {})}.items()}
    modulos = {**propios, **recomendados, **{t: v * factor for t, v in (modulos or {}).items()}}
    filas, pem, sup = [], D(0), D(0)
    for p in e.partidas:
        if p.tipo not in TIPOS_PARTIDA:
            raise ValueError(f"Tipo de partida desconocido: {p.tipo}.")
        if p.superficie <= 0:
            raise ValueError("Las superficies deben ser mayores que cero.")
        modulo = p.modulo if p.modulo is not None else modulos[p.tipo]
        importe = p.superficie * modulo
        pem += importe
        if p.tipo != "demolicion":
            sup += p.superficie
        filas.append({"concepto": p.concepto or TIPOS_PARTIDA[p.tipo], "tipo": p.tipo, "superficie": p.superficie,
                      "modulo": modulo, "importe": _r2(importe)})
    pem = _r2(pem)
    # Horquilla: con el módulo escrito a mano la partida no varía; si no, se mueve según sus fuentes.
    extremos = {"minimo": D(0), "bajo": D(0), "alto": D(0), "maximo": D(0)}
    for p, fila in zip(e.partidas, filas):
        c = referencias.get(p.tipo)
        if p.modulo is not None or c is None or c.valor is None:
            for k in extremos:
                extremos[k] += fila["importe"]
            continue
        for k, v in (("minimo", c.minimo), ("bajo", c.p25), ("alto", c.p75), ("maximo", c.maximo)):
            extremos[k] += p.superficie * v
    horquilla = {k: _r2(v) for k, v in extremos.items()}
    horquilla["central"] = pem
    r = ResultadoPEM(filas, pem, sup, _r2(pem / sup) if sup else D(0),
                     referencias={t: {"valor": c.valor, "minimo": c.minimo, "maximo": c.maximo, "p25": c.p25,
                                      "p75": c.p75, "fuentes": c.fuentes} for t, c in referencias.items()},
                     horquilla=horquilla)

    municipio = municipios().get(e.codigo_ine) if e.codigo_ine else None
    if colegios is None:
        colegios = [c for c in [colegio_de(municipio)] if c]
    for c in colegios:
        if c == "COACYLE" and municipio:
            ref = referencia_coacyle(e, municipio)
        elif c == "COAL":
            ref = referencia_coal(e, fecha)
        else:
            continue
        ref["por_m2"] = _r2(ref["total"] / sup) if sup else D(0)
        ref["desviacion"] = ((pem / ref["total"]) - 1) if ref["total"] else None
        if ref["tolerancia"] is not None and ref["desviacion"] is not None:
            ref["dentro_tolerancia"] = abs(ref["desviacion"]) <= ref["tolerancia"]
        r.comparaciones.append(ref)
    return r


# --- Guardar y recuperar estimaciones -------------------------------------------------------

def _a_json(obj) -> str:
    import json
    from dataclasses import asdict, is_dataclass

    def conv(v):
        if isinstance(v, Decimal):
            return str(v)
        if is_dataclass(v):
            return conv(asdict(v))
        if isinstance(v, dict):
            return {k: conv(x) for k, x in v.items()}
        if isinstance(v, list):
            return [conv(x) for x in v]
        return v
    return json.dumps(conv(obj), ensure_ascii=False)


def entrada_desde_json(texto: str) -> EntradaPEM:
    import json

    d = json.loads(texto)
    return EntradaPEM(
        partidas=[Partida(p["tipo"], D(p["superficie"]), D(p["modulo"]) if p.get("modulo") is not None else None,
                          p.get("concepto", ""), p.get("grado_rehabilitacion", "completa")) for p in d["partidas"]],
        tipologia=d.get("tipologia", "unifamiliar_aislada"), plantas=int(d.get("plantas", 2)),
        codigo_ine=d.get("codigo_ine"), calidad=d.get("calidad", "media"))


def modulos_configurados(con, anio: int) -> dict[str, Decimal]:
    filas = dict(con.execute("SELECT clave, valor FROM calc_parametros WHERE anio = ? AND substr(clave, 1, 4) = 'pem_'",
                             (anio,)).fetchall())
    return {tipo: D(filas[f"pem_{tipo}"]) for tipo in MODULOS_DEFECTO if f"pem_{tipo}" in filas}


def guardar(con, id_expediente: str, e: EntradaPEM, fecha: date | None = None) -> tuple[str, ResultadoPEM]:
    from .bd import ahora, nuevo_id, transaccion

    fecha = fecha or date.today()
    from . import costes

    from . import calculadora

    r = calcular(e, modulos_configurados(con, fecha.year), fecha, obras=costes.obras_como_fuentes(con),
                 factor=calculadora.cargar_config(con, fecha.year).factor)
    id_e = nuevo_id()
    with transaccion(con):
        con.execute("INSERT INTO pem_estimaciones (id, expediente_id, fecha, entrada, resultado, pem_cent, creado)"
                    " VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (id_e, id_expediente, fecha.isoformat(), _a_json(e), _a_json(r), int(r.pem * 100), ahora()))
    return id_e, r


def ultima(con, id_expediente: str):
    return con.execute("SELECT * FROM pem_estimaciones WHERE expediente_id = ? ORDER BY creado DESC LIMIT 1",
                       (id_expediente,)).fetchone()
