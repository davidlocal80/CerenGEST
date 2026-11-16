"""Precio de visado de un encargo según la tarifa del colegio de la obra (sin IVA).

- COACYLE (Ávila, Burgos, Segovia, Soria, Valladolid), tarifa en vigor desde el 01/01/2025
  (impresos/tarifas_de_visado_pv-coacyle_01.01.2025.pdf):
      proyecto: Pv = Vs × Ct × Ci × F × D × M + T, mínimo 85 × D × M + T
      Vs = 85 (S < 50 m²) · −0,000101795735·S² + 1,10295735·S + 30,10662177 (50–5.000 m²)
           · 3.000 + 0,085·(S − 5.000) (más de 5.000 m²)
      M = 1,03 · T = 6 × M · D según la demarcación · tarifas fijas = k × M × D + T
- COAL (León, Palencia, Salamanca, Zamora), precios de 2018 (impresos/Precios_Visado_2018.pdf):
      proyecto: P = 47,50 + Cut × Ci × Cs × S, mínimo 70 € · Cs por tramos de superficie, con su
      «caso límite» (nunca menos que el tramo anterior completo) · tarifas fijas en euros.

Se usa como coste del presupuesto (con IVA en la factura del estudio).
"""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal

D = Decimal
CERO = D(0)

PROVINCIAS = {"Ávila": "COACYLE", "Burgos": "COACYLE", "Segovia": "COACYLE", "Soria": "COACYLE",
              "Valladolid": "COACYLE", "León": "COAL", "Palencia": "COAL", "Salamanca": "COAL", "Zamora": "COAL"}

# --- COACYLE 2025 ---------------------------------------------------------------------------
_M = D("1.03")
_T = 6 * _M
_DEMARCACION = {"Ávila": D("0.90"), "Burgos": D("1.00"), "Segovia": D("0.90"), "Soria": D("1.20"),
                "Valladolid": D("0.90")}

# --- COAL 2018 ------------------------------------------------------------------------------
_PGA = D("47.50")
_TRAMOS_COAL = [(D(100), D("1.2")), (D(300), D("1.1")), (D(500), D("1.0")), (D(800), D("0.9")),
                (D(1500), D("0.8")), (D(3000), D("0.7")), (D(8000), D("0.6")), (D(20000), D("0.5")),
                (D(50000), D("0.4")), (None, D("0.3"))]

# Clase de trabajo de cada tipo de encargo (los que no aparecen, «informe»)
CLASE_TIPO = {
    "PROYECTO_DO": "proyecto_cfo", "PROYECTO_BASICO_EJECUCION": "proyecto", "LEGALIZACION": "proyecto",
    "PROYECTO_BASICO": "basico", "DIRECCION_OBRA": "cfo", "DERRIBO": "derribo",
    "CEE_PISO": "certificado", "CEE_UNIFAM": "certificado", "CEE_LOCAL": "certificado",
    "CEE_EDIFICIO": "certificado", "IEE_ITE": "certificado", "LEVANTAMIENTO": "certificado",
    "LICENCIA_DR": "informe", "INFORME": "informe", "TASACION": "informe", "URB_PARCELACION": "informe",
    "URB_PLAN_GENERAL": "planeamiento_general", "URB_PLAN_INTERMUNICIPAL": "planeamiento_general",
    "URB_PLAN_BASICO": "planeamiento_general", "URB_PLAN_ORDENACION_URBANA": "planeamiento_general",
    "URB_MODIFICACION": "planeamiento_menor", "URB_ESTUDIO_DETALLE": "planeamiento_menor",
    "URB_CATALOGO": "planeamiento_menor",
    "URB_PROYECTO_URBANIZACION": "urbanizacion", "URB_OBRAS_ORDINARIAS": "urbanizacion",
}


def clase_de(tipo: str, categoria: str | None) -> str:
    if tipo in CLASE_TIPO:
        return CLASE_TIPO[tipo]
    if categoria == "URBANISMO":
        return "planeamiento_desarrollo"
    if categoria == "EDIFICACION":
        return "proyecto"
    return "informe"


def _uso_coacyle(uso: str, tipologia: str) -> Decimal:
    if uso == "Residencial":
        return D("1.10") if tipologia == "Plurifamiliar" else D("1.00")
    if uso == "Naves":
        return D("0.25")
    if uso == "Aparcamiento" or uso == "Deportivo":
        return D("0.80")
    if uso == "Urbanización":
        return D("0.12")
    return D("1.20")


def _uso_coal(uso: str, tipologia: str) -> Decimal:
    if uso == "Residencial":
        return D("1.5") if tipologia == "Plurifamiliar" else D("1.2")
    if uso == "Naves":
        return D("0.6") if tipologia == "Naves industriales" else D("0.3")
    if uso == "Aparcamiento":
        return D("1") if tipologia != "Edificio de aparcamientos" else D("0.8")
    if uso in ("Hostelería",) and tipologia in ("Hotel 4*", "Hotel 5*"):
        return D("2")
    if uso in ("Sanitario", "Transporte"):
        return D("2")
    return D("1.5")


def _intervencion_coacyle(intervencion: str) -> Decimal:
    if intervencion in ("Nueva planta", "Rehabilitación general"):
        return D(1)
    if intervencion == "Reforma menor":
        return D("0.50")
    return D("0.75")


def _intervencion_coal(intervencion: str) -> Decimal:
    if intervencion in ("Nueva planta",):
        return D(1)
    if intervencion in ("Reforma menor", "Reforma parcial"):
        return D("0.5")
    return D("0.8")


def _vs(s: Decimal) -> Decimal:
    if s < 50:
        return D(85)
    if s <= 5000:
        return D("-0.000101795735") * s * s + D("1.10295735") * s + D("30.10662177")
    return 3000 + D("0.085") * (s - 5000)


def _cs_por_superficie(s: Decimal) -> Decimal:
    """Cs × S del COAL, sin bajar del tramo anterior completo («caso límite»)."""
    anterior = CERO
    limite_anterior = None
    for limite, cs in _TRAMOS_COAL:
        if limite is None or s <= limite:
            return max(cs * s, anterior)
        anterior = cs * limite
        limite_anterior = limite
    return anterior  # no se llega


def _r(x: Decimal) -> Decimal:
    return x.quantize(D("0.01"), ROUND_HALF_UP)


def precio(provincia: str | None, tipo: str, categoria: str | None, usos: list[dict] | None = None,
           superficie: Decimal = CERO, pem: Decimal | None = None, ha: Decimal = CERO) -> Decimal:
    """Precio de visado (sin IVA) de un encargo; 0 si no se indica provincia o no se conoce su colegio.

    `usos`: filas [{superficie, uso, tipologia, intervencion}]; sin ellas, `superficie` como vivienda
    unifamiliar de nueva planta.
    """
    colegio = PROVINCIAS.get(provincia or "")
    if not colegio:
        return CERO
    clase = clase_de(tipo, categoria)
    filas = usos or ([{"superficie": superficie, "uso": "Residencial", "tipologia": "Unifamiliar",
                       "intervencion": "Nueva planta"}] if superficie else [])
    total_s = sum((D(u["superficie"]) for u in filas), CERO)

    if colegio == "COACYLE":
        d = _DEMARCACION[provincia]
        fijo = lambda k: _r(D(k) * _M * d + _T)  # noqa: E731
        if clase in ("proyecto", "proyecto_cfo", "basico"):
            if not total_s:
                return CERO
            vs = _vs(total_s)
            # varios usos: Vs de la superficie total repartido por la parte de cada fila
            pv = sum((vs * D(u["superficie"]) / total_s * _uso_coacyle(u["uso"], u["tipologia"])
                      * _intervencion_coacyle(u.get("intervencion", "Nueva planta")) for u in filas), CERO)
            f = D("0.30") if clase == "basico" else D(1)
            minimo = (D(30) if clase == "basico" else D(85)) * d * _M + _T
            valor = max(_r(pv * f * d * _M + _T), _r(minimo))
            return valor + (fijo(40) if clase == "proyecto_cfo" else CERO)
        if clase == "cfo":
            return fijo(40)
        if clase == "derribo":
            return fijo(70)
        if clase == "certificado":
            return fijo(10)
        if clase == "planeamiento_general":
            return fijo(40)
        if clase == "planeamiento_desarrollo":
            k = 50 if ha <= 2 else 60 if ha <= 10 else 70 if ha <= 25 else 80
            return fijo(k)
        if clase == "planeamiento_menor":
            return fijo(30)
        if clase == "urbanizacion":
            return max(_r(_vs(total_s) * D("0.12") * d * _M + _T), fijo(30)) if total_s else fijo(30)
        return fijo(30)                                   # informes, tasaciones, licencias…

    # COAL 2018
    if clase in ("proyecto", "proyecto_cfo", "basico"):
        if not total_s:
            return CERO
        cs_s = _cs_por_superficie(total_s)
        pv = _PGA + sum((cs_s * D(u["superficie"]) / total_s * _uso_coal(u["uso"], u["tipologia"])
                         * _intervencion_coal(u.get("intervencion", "Nueva planta")) for u in filas), CERO)
        pv = max(pv, D(70))
        if clase == "basico":
            pv = max(pv * D("0.25"), D(38))
        cfo = max(D(60) + (total_s - 200) / 10, D(60)) if clase == "proyecto_cfo" else CERO
        return _r(pv + cfo)
    if clase == "cfo":
        return _r(max(D(60) + (total_s - 200) / 10, D(60)))
    if clase == "derribo":
        return _r(max(_PGA + D("0.1") * _cs_por_superficie(total_s), D(70))) if total_s else D(70)
    if clase == "urbanizacion":
        return _r(D(38) + (pem or CERO) / 1000 * D("0.7"))
    if clase in ("certificado", "informe"):
        return D(28)
    return D(38)                                          # planeamiento y otros documentos
