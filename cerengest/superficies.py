"""Superficies y usos del expediente con una clasificación única (P3C, tareas 1 y 2).

Las superficies se escriben **una vez, en el expediente** (`expediente_superficies`). Cada fila tiene:

- **tipología** (`tipologias_edificio`, editable): vivienda unifamiliar aislada, adosada, plurifamiliar…;
- **clase de superficie** (fija), que es lo que fija el €/m²: distribuida, no distribuida, porches, garaje, piscina,
  urbanización de la parcela;
- **intervención**: obra nueva, ampliación, reforma, rehabilitación (con grado) o demolición;
- **m²** (los porches con su superficie real: el 50 % lo aplica el cálculo, salvo si están cerrados por tres lados).

De ahí salen, sin volver a pedir nada:

- las filas de la **estimación baja** (uso · tipología · intervención de su lista);
- la tipología de la **estimación alta** (según la tipología principal y el nº de viviendas);
- las partidas de la **comparación con el colegio** (`pem.py`);
- la **estimación del PEM** del estudio: m² × módulo de la clase (euros de 2025 × factor del año) × coeficiente de
  la tipología (solo en distribuida, no distribuida y porches) × intervención × calidad.

Ningún nombre de herramienta: «estimación baja», «estimación alta».
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

from .bd import nuevo_id, transaccion
from .terceros import DatoInvalido

D = Decimal
CERO = D(0)

CLASES = {
    "distribuida": "Superficie distribuida",
    "no_distribuida": "No distribuida (trasteros, instalaciones, bajo cubierta…)",
    "porches": "Porches y terrazas cubiertas",
    "garaje": "Garaje",
    "piscina": "Piscina (m² de lámina)",
    "urbanizacion": "Urbanización de la parcela",
}
# Clases que cuentan como superficie construida y a las que se aplica el coeficiente de la tipología.
CONSTRUIDAS = ("distribuida", "no_distribuida", "porches", "garaje")
CON_COEFICIENTE = ("distribuida", "no_distribuida", "porches")

INTERVENCIONES = {"obra_nueva": "Obra nueva", "ampliacion": "Ampliación", "reforma": "Reforma",
                  "rehabilitacion": "Rehabilitación", "demolicion": "Demolición"}
GRADOS = {"completa": "Completa (no estructural)", "instalaciones_acabados": "Instalaciones y acabados",
          "acabados": "Acabados interiores", "energetica": "Energética"}
CALIDADES = {"basica": "Básica", "media": "Media", "alta": "Alta"}

# Tipologías de partida: código fijo → (nombre, coeficiente sobre la unifamiliar aislada, orden).
# Coeficientes deducidos de las fuentes (CYPE, Emedos, COA Granada y Cádiz 2026; ver docs/decisiones.md, P3C):
# se enseñan a David y se editan en Configuración → Calculadora.
TIPOLOGIAS_INICIALES = {
    "VIV_UNI_AISLADA": ("Vivienda unifamiliar aislada", D("1.00"), 10),
    "VIV_UNI_ADOSADA": ("Vivienda unifamiliar pareada o en hilera", D("0.85"), 20),
    "VIV_PLURI_ABIERTA": ("Vivienda plurifamiliar (bloque abierto)", D("0.75"), 30),
    "VIV_PLURI_MANZANA": ("Vivienda plurifamiliar (manzana cerrada)", D("0.72"), 40),
    "RES_PUBLICO": ("Residencial público (hotel, residencia, albergue)", D("1.05"), 50),
    "LOCAL": ("Local comercial", D("0.80"), 60),
    "OFICINAS": ("Oficinas", D("0.90"), 70),
    "NAVE": ("Nave o almacén", D("0.35"), 80),
    "EQUIPAMIENTO": ("Equipamiento (docente, sanitario, deportivo, cultural)", D("1.15"), 90),
    "OTRO": ("Otro", D("1.00"), 100),
}

# Módulos de partida por clase, en euros de 2025 (aceptados por David el 17/11/2026) y demolición.
MODULOS_INICIALES = {"distribuida": D(1700), "no_distribuida": D(1100), "porches": D(1100), "garaje": D(850),
                     "piscina": D(800), "urbanizacion": D(150), "demolicion": D(100)}
# Intervención sobre el módulo (obra nueva = 1). Reforma × 0,6 (cuadro COAL); rehabilitación según el grado
# (coeficientes de intervención del CRC del COACYLE). Pendiente de que David los confirme.
FACTOR_INTERVENCION = {"obra_nueva": D(1), "ampliacion": D(1), "reforma": D("0.60")}
FACTOR_GRADO = {"completa": D("0.92"), "instalaciones_acabados": D("0.39"), "acabados": D("0.23"),
                "energetica": D("0.15")}
# Calidad sobre el módulo (media = 1). Pendiente de que David la confirme.
FACTOR_CALIDAD = {"basica": D("0.85"), "media": D(1), "alta": D("1.25")}


@dataclass
class Fila:
    tipologia: str
    clase: str
    intervencion: str
    m2: Decimal
    grado: str | None = None
    concepto: str = ""
    cerrado_tres_lados: bool = False
    id: str | None = None

    @property
    def m2_computables(self) -> Decimal:
        """Los porches cuentan al 50 % salvo cerrados por tres lados (criterio de los colegios)."""
        if self.clase == "porches" and not self.cerrado_tres_lados:
            return self.m2 / 2
        return self.m2


def _d(x) -> Decimal:
    try:
        return D(str(x))
    except Exception as exc:
        raise DatoInvalido(f"«{x}» no es un número.") from exc


# --- Lectura y escritura de las filas del expediente -------------------------------------------

def tipologias(con, todas: bool = False):
    sql = "SELECT * FROM tipologias_edificio" + ("" if todas else " WHERE activa = 1")
    return con.execute(sql + " ORDER BY orden, nombre").fetchall()


def filas(con, id_expediente: str) -> list[Fila]:
    return [Fila(f["tipologia"], f["clase"], f["intervencion"], _d(f["m2"]), f["grado"], f["concepto"] or "",
                 bool(f["cerrado_tres_lados"]), f["id"])
            for f in con.execute("SELECT * FROM expediente_superficies WHERE expediente_id = ? ORDER BY orden",
                                 (id_expediente,))]


def validar(con, fila: Fila) -> Fila:
    if not con.execute("SELECT 1 FROM tipologias_edificio WHERE codigo = ?", (fila.tipologia,)).fetchone():
        raise DatoInvalido("Elige la tipología.", campo="tipologia")
    if fila.clase not in CLASES:
        raise DatoInvalido("Elige la clase de superficie.", campo="clase")
    if fila.intervencion not in INTERVENCIONES:
        raise DatoInvalido("Elige la intervención.", campo="intervencion")
    if fila.m2 <= 0:
        raise DatoInvalido("Los m² tienen que ser más de cero.", campo="m2")
    if fila.intervencion == "rehabilitacion":
        fila.grado = fila.grado if fila.grado in GRADOS else "completa"
    else:
        fila.grado = None
    if fila.clase != "porches":
        fila.cerrado_tres_lados = False
    return fila


def guardar_filas(con, id_expediente: str, nuevas: list[Fila]) -> None:
    """Sustituye las filas del expediente por estas (las calculadoras escriben aquí: es el mismo dato)."""
    if not con.execute("SELECT 1 FROM expedientes WHERE id = ?", (id_expediente,)).fetchone():
        raise DatoInvalido("Ese expediente no existe.")
    validas = [validar(con, f) for f in nuevas]
    with transaccion(con):
        con.execute("DELETE FROM expediente_superficies WHERE expediente_id = ?", (id_expediente,))
        for i, f in enumerate(validas, start=1):
            con.execute("""INSERT INTO expediente_superficies (id, expediente_id, orden, tipologia, clase, intervencion,
                           grado, m2, concepto, cerrado_tres_lados, revisar) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0)""",
                        (f.id or nuevo_id(), id_expediente, i, f.tipologia, f.clase, f.intervencion, f.grado,
                         float(f.m2), f.concepto.strip() or None, int(f.cerrado_tres_lados)))
        _actualizar_ficha(con, id_expediente, validas)


def _actualizar_ficha(con, id_expediente: str, lista: list[Fila]) -> None:
    """Uso y superficie construida de la ficha salen de las filas (ya no se escriben a mano)."""
    from . import expedientes as exp

    construida = sum((f.m2 for f in lista if f.clase in CONSTRUIDAS), CERO)
    exp.fijar_dato(con, id_expediente, "obra.sup_construida", str(construida) if construida else "")
    principal = tipologia_principal(lista)
    uso = {"VIV_UNI_AISLADA": "residencial", "VIV_UNI_ADOSADA": "residencial", "VIV_PLURI_ABIERTA": "residencial",
           "VIV_PLURI_MANZANA": "residencial", "RES_PUBLICO": "residencial", "LOCAL": "comercial",
           "OFICINAS": "oficinas", "NAVE": "industrial", "EQUIPAMIENTO": "dotacional"}.get(principal or "", "otro")
    exp.fijar_dato(con, id_expediente, "obra.uso", uso if lista else "")


def tipologia_principal(lista: list[Fila]) -> str | None:
    """La tipología con más m² habitables (distribuida, no distribuida, porches); si no hay, con más construidos."""
    for clases in (CON_COEFICIENTE, CONSTRUIDAS):
        suma: dict[str, Decimal] = {}
        for f in lista:
            if f.clase in clases:
                suma[f.tipologia] = suma.get(f.tipologia, CERO) + f.m2
        if suma:
            return max(suma, key=suma.get)
    return None


def superficie_construida(lista: list[Fila]) -> Decimal:
    return sum((f.m2 for f in lista if f.clase in CONSTRUIDAS), CERO)


# --- Correspondencias con las estimaciones y el colegio ----------------------------------------

_BAJA_DE_TIPOLOGIA = {
    "VIV_UNI_AISLADA": ("Residencial", "Unifamiliar"), "VIV_UNI_ADOSADA": ("Residencial", "Unifamiliar"),
    "VIV_PLURI_ABIERTA": ("Residencial", "Plurifamiliar"), "VIV_PLURI_MANZANA": ("Residencial", "Plurifamiliar"),
    "RES_PUBLICO": ("Hostelería", "Hotel 2* / 3*"), "LOCAL": ("Comercial", "Local terminado"),
    "OFICINAS": ("Oficina", "Oficina en otro edificio"), "NAVE": ("Naves", "Naves industriales"),
    "EQUIPAMIENTO": ("Docente", "Colegio / instituto / centro FP"), "OTRO": ("Residencial", "Unifamiliar"),
}
_BAJA_DE_CLASE = {"garaje": ("Aparcamiento", "Bajo rasante"), "piscina": ("Deportivo", "Piscina descubierta"),
                  "urbanizacion": ("Urbanización", "Ajardinamiento")}


def _intervencion_baja(f: Fila) -> str:
    if f.intervencion in ("obra_nueva", "ampliacion"):
        return "Nueva planta"
    if f.intervencion == "reforma":
        return "Reforma general"
    if f.intervencion == "rehabilitacion":
        return "Rehabilitación parcial" if f.grado in ("acabados", "energetica") else "Rehabilitación general"
    return "Reforma menor"          # demolición


def usos_baja(lista: list[Fila]) -> list[dict]:
    """Filas de la estimación baja: [{superficie, uso, tipologia, intervencion}]."""
    usos = []
    for f in lista:
        uso, tip = _BAJA_DE_CLASE.get(f.clase) or _BAJA_DE_TIPOLOGIA.get(f.tipologia, _BAJA_DE_TIPOLOGIA["OTRO"])
        usos.append({"superficie": f.m2_computables, "uso": uso, "tipologia": tip,
                     "intervencion": _intervencion_baja(f)})
    return usos


def tipologia_alta(lista: list[Fila], viviendas: int | None = None) -> str | None:
    """Tipología de la estimación alta según la tipología principal (None si no tiene equivalente)."""
    principal = tipologia_principal(lista)
    n = viviendas or 1
    if principal == "VIV_UNI_AISLADA":
        return "Unifamiliar aislada"
    if principal == "VIV_UNI_ADOSADA":
        return ("Unifamiliar en hilera < 10 viviendas" if n < 10 else
                "Unifamiliar en hilera 10-25 viviendas" if n <= 25 else "Unifamiliar en hilera > 25 viviendas")
    if principal in ("VIV_PLURI_ABIERTA", "VIV_PLURI_MANZANA"):
        forma = "bloque aislado" if principal == "VIV_PLURI_ABIERTA" else "manzana cerrada"
        tramo = "< 16 viviendas" if n < 16 else "16-40 viviendas" if n <= 40 else "> 40 viviendas"
        return f"Plurifamiliar {forma} {tramo}"
    if principal == "OFICINAS":
        return "Oficinas sin decoración ni instalaciones"
    if principal == "LOCAL":
        return "Locales diáfanos en estructura, sin acabados"
    return None


_PEM_DE_TIPOLOGIA = {
    "VIV_UNI_AISLADA": "unifamiliar_aislada", "VIV_UNI_ADOSADA": "unifamiliar_hilera",
    "VIV_PLURI_ABIERTA": "colectiva_abierta", "VIV_PLURI_MANZANA": "colectiva_manzana", "RES_PUBLICO": "oficinas",
    "LOCAL": "comercial_local", "OFICINAS": "oficinas", "NAVE": "nave_almacen", "EQUIPAMIENTO": "oficinas",
    "OTRO": "unifamiliar_aislada",
}


def entrada_colegio(lista: list[Fila], calidad: str = "media", plantas: int = 2, codigo_ine: str | None = None):
    """Partidas para la comparación con el colegio (`pem.EntradaPEM`)."""
    from . import pem

    partidas = []
    for f in lista:
        if f.intervencion == "demolicion":
            tipo = "demolicion"
        elif f.clase in ("piscina", "urbanizacion"):
            tipo = "otro"
        elif f.intervencion in ("reforma", "rehabilitacion"):
            tipo = "rehabilitacion"
        elif f.clase == "distribuida":
            tipo = "distribuida"
        else:
            tipo = "no_distribuida"
        partidas.append(pem.Partida(tipo, f.m2_computables if f.clase == "porches" else f.m2, None,
                                    f.concepto or CLASES[f.clase], f.grado or "completa"))
    tipologia = _PEM_DE_TIPOLOGIA.get(tipologia_principal(lista) or "OTRO", "unifamiliar_aislada")
    return pem.EntradaPEM(partidas, tipologia, plantas, codigo_ine, calidad if calidad in CALIDADES else "media")


# --- Módulos por año y estimación del PEM ------------------------------------------------------

def modulos(con, anio: int) -> dict[str, Decimal]:
    """Módulo de cada clase (euros de 2025) que vale para `anio`: el del año o el del último anterior."""
    resultado = dict(MODULOS_INICIALES)
    a = anio_modulos(con, anio)
    if a is not None:
        for clase, cent in con.execute("SELECT clase, modulo_cent FROM pem_modulos WHERE anio = ?", (a,)):
            if clase in MODULOS_INICIALES:
                resultado[clase] = D(cent) / 100
    return resultado


def anio_modulos(con, anio: int) -> int | None:
    marcas = ", ".join("?" for _ in MODULOS_INICIALES)
    return con.execute(f"SELECT MAX(anio) FROM pem_modulos WHERE anio <= ? AND clase IN ({marcas})",
                       (anio, *MODULOS_INICIALES)).fetchone()[0]


def guardar_modulos(con, anio: int, valores: dict[str, str]) -> None:
    """Módulos de `anio` (euros de 2025). Se guardan todos a la vez, así el año no queda a medias."""
    from .contabilidad import a_centimos

    actuales = modulos(con, anio)
    filas_ = {}
    for clase in MODULOS_INICIALES:
        texto = (valores.get(clase) or "").strip()
        try:
            cent = a_centimos(texto) if texto else int(actuales[clase] * 100)
        except Exception as exc:
            raise DatoInvalido(f"Módulo de {CLASES.get(clase, clase).lower()}: «{texto}» no es un importe.",
                               campo=f"modulo:{clase}") from exc
        if cent < 0:
            raise DatoInvalido("Los módulos no pueden ser negativos.", campo=f"modulo:{clase}")
        filas_[clase] = cent
    with transaccion(con):
        for clase, cent in filas_.items():
            con.execute("INSERT INTO pem_modulos (anio, clase, modulo_cent) VALUES (?, ?, ?)"
                        " ON CONFLICT(anio, clase) DO UPDATE SET modulo_cent = excluded.modulo_cent",
                        (int(anio), clase, cent))


def guardar_coeficiente(con, codigo: str, coeficiente, nombre: str | None = None, activa: bool | None = None) -> None:
    c = _d(str(coeficiente).replace(",", "."))
    if c <= 0:
        raise DatoInvalido("El coeficiente tiene que ser más de cero.", campo=f"coef:{codigo}")
    with transaccion(con):
        con.execute("UPDATE tipologias_edificio SET coeficiente = ? WHERE codigo = ?", (float(c), codigo))
        if nombre is not None and nombre.strip():
            con.execute("UPDATE tipologias_edificio SET nombre = ? WHERE codigo = ?", (nombre.strip(), codigo))
        if activa is not None:
            con.execute("UPDATE tipologias_edificio SET activa = ? WHERE codigo = ?", (int(activa), codigo))


def _r2(x: Decimal) -> Decimal:
    return x.quantize(D("0.01"), rounding=ROUND_HALF_UP)


def _es(x: Decimal) -> str:
    """Número para leer: «1.700», «0,85», «1,02»."""
    t = f"{_r2(D(x)):,.2f}".replace(",", " ").replace(".", ",").replace(" ", ".")
    return t[:-3] if t.endswith(",00") else t


@dataclass
class EstimacionPEM:
    lineas: list[dict]
    pem: Decimal
    superficie: Decimal
    pem_m2: Decimal


def estimar_pem(con, lista: list[Fila], anio: int, calidad: str = "media",
                modulos_escritos: dict[int, Decimal] | None = None) -> EstimacionPEM:
    """PEM del estudio: por fila, m² × módulo × coeficiente × intervención × calidad × factor del año.

    `modulos_escritos`: {nº de fila (0…): €/m² ya actualizado} para un presupuesto concreto (manda sobre la tabla)."""
    from . import calculadora as calc

    if not lista:
        raise DatoInvalido("Escribe al menos una superficie en «Superficies y usos».")
    factor = calc.cargar_config(con, anio).factor
    base = modulos(con, anio)
    coef = {t["codigo"]: _d(t["coeficiente"]) for t in tipologias(con, todas=True)}
    f_cal = FACTOR_CALIDAD.get(calidad, D(1))
    lineas, total = [], CERO
    for i, f in enumerate(lista):
        if f.intervencion == "demolicion":
            modulo, nota = base["demolicion"] * factor, f"demolición {_es(base['demolicion'])}"
        else:
            modulo = base[f.clase] * factor
            partes = [f"{CLASES[f.clase].split(' (')[0].lower()} {_es(base[f.clase])}"]
            if factor != 1:
                partes.append(f"factor del año {_es(factor)}")
            if f.clase in CON_COEFICIENTE and coef.get(f.tipologia, D(1)) != 1:
                modulo *= coef[f.tipologia]
                partes.append(f"tipología {_es(coef[f.tipologia])}")
            if f.intervencion == "rehabilitacion":
                modulo *= FACTOR_GRADO.get(f.grado or "completa", D(1))
                partes.append(f"rehabilitación {_es(FACTOR_GRADO.get(f.grado or 'completa'))}")
            elif f.intervencion in FACTOR_INTERVENCION and FACTOR_INTERVENCION[f.intervencion] != 1:
                modulo *= FACTOR_INTERVENCION[f.intervencion]
                partes.append(f"reforma {_es(FACTOR_INTERVENCION[f.intervencion])}")
            if f.clase in CON_COEFICIENTE and f_cal != 1:
                modulo *= f_cal
                partes.append(f"calidad {_es(f_cal)}")
            nota = " × ".join(partes)
        escrito = (modulos_escritos or {}).get(i)
        if escrito is not None:
            modulo, nota = escrito, "módulo escrito para este presupuesto"
        importe = _r2(f.m2_computables * modulo)
        total += importe
        lineas.append({"fila": i, "concepto": f.concepto or CLASES[f.clase], "clase": f.clase, "m2": f.m2,
                       "m2_computables": f.m2_computables, "modulo": _r2(modulo), "importe": importe, "nota": nota,
                       "escrito": escrito is not None})
    sup = superficie_construida(lista)
    return EstimacionPEM(lineas, _r2(total), sup, _r2(total / sup) if sup else CERO)


# --- Migración (M35) ----------------------------------------------------------------------------

_DE_PEM_TIPOLOGIA = {"unifamiliar_aislada": "VIV_UNI_AISLADA", "unifamiliar_pareada": "VIV_UNI_ADOSADA",
                     "unifamiliar_hilera": "VIV_UNI_ADOSADA", "colectiva_abierta": "VIV_PLURI_ABIERTA",
                     "colectiva_manzana": "VIV_PLURI_MANZANA", "oficinas": "OFICINAS", "comercial_local": "LOCAL",
                     "nave_almacen": "NAVE", "nave_fabricacion": "NAVE", "garaje": "OTRO"}
_DE_BAJA_USO = {"Residencial": None, "Comercial": "LOCAL", "Naves": "NAVE", "Oficina": "OFICINAS",
                "Pública concurrencia": "EQUIPAMIENTO", "Docente": "EQUIPAMIENTO", "Deportivo": "EQUIPAMIENTO",
                "Sanitario": "EQUIPAMIENTO", "Religioso": "EQUIPAMIENTO", "Transporte": "EQUIPAMIENTO"}
_DE_FICHA_USO = {"residencial": "VIV_UNI_AISLADA", "comercial": "LOCAL", "oficinas": "OFICINAS",
                 "industrial": "NAVE", "dotacional": "EQUIPAMIENTO"}


def _clase_por_texto(texto: str) -> str | None:
    t = (texto or "").lower()
    for clave, clase in (("piscina", "piscina"), ("garaje", "garaje"), ("aparcamiento", "garaje"),
                         ("porche", "porches"), ("terraza", "porches"), ("urbaniz", "urbanizacion"),
                         ("jard", "urbanizacion"), ("paviment", "urbanizacion")):
        if clave in t:
            return clase
    return None


def _desde_pem(entrada) -> list[tuple]:
    tip = _DE_PEM_TIPOLOGIA.get(entrada.tipologia, "OTRO")
    filas_ = []
    for p in entrada.partidas:
        clase, interv, grado, revisar = "distribuida", "obra_nueva", None, 0
        if p.tipo == "no_distribuida":
            clase = _clase_por_texto(p.concepto) or "no_distribuida"
            if clase == "porches":                      # en la estimación antigua ya iban medidos al 50 %
                filas_.append((tip, clase, interv, None, p.superficie * 2, p.concepto, 0))
                continue
        elif p.tipo == "rehabilitacion":
            interv, grado = "rehabilitacion", p.grado_rehabilitacion
        elif p.tipo == "demolicion":
            interv = "demolicion"
        elif p.tipo == "otro":
            clase = _clase_por_texto(p.concepto)
            revisar = 0 if clase else 1
            clase = clase or "urbanizacion"
        filas_.append((tip, clase, interv, grado, p.superficie, p.concepto, revisar))
    return filas_


def _desde_baja(usos: list[dict]) -> list[tuple]:
    filas_ = []
    for u in usos:
        uso, tip_baja = u.get("uso"), u.get("tipologia", "")
        interv_baja = u.get("intervencion", "Nueva planta")
        interv = ("obra_nueva" if interv_baja == "Nueva planta" else
                  "rehabilitacion" if interv_baja.startswith("Rehabilitación") else "reforma")
        grado = ("completa" if interv_baja == "Rehabilitación general" else "acabados") if interv == "rehabilitacion" else None
        clase, tip, revisar = "distribuida", None, 0
        if uso == "Residencial":
            tip = "VIV_UNI_AISLADA" if tip_baja == "Unifamiliar" else "VIV_PLURI_ABIERTA"
        elif uso == "Aparcamiento":
            clase, tip = "garaje", "OTRO"
        elif uso == "Urbanización":
            clase, tip = "urbanizacion", "OTRO"
        elif uso == "Deportivo" and "descubierta" in tip_baja:
            clase, tip = "piscina", "OTRO"
        elif uso == "Hostelería":
            tip = "RES_PUBLICO" if tip_baja.startswith(("Hotel", "Pensión")) else "LOCAL"
        else:
            tip = _DE_BAJA_USO.get(uso)
            if tip is None:
                tip, revisar = "OTRO", 1
        filas_.append((tip, clase, interv, grado, D(str(u["superficie"])), f"{uso} · {tip_baja}", revisar))
    return filas_


def migrar(con) -> None:
    """M35: crea las filas de cada expediente desde su última estimación de PEM, su último presupuesto por
    superficies o, si no, el uso y la superficie construida de la ficha. Los presupuestos guardados no cambian."""
    import json

    from . import pem

    for codigo, (nombre, coef, orden) in TIPOLOGIAS_INICIALES.items():
        con.execute("INSERT OR IGNORE INTO tipologias_edificio (codigo, nombre, coeficiente, orden, activa)"
                    " VALUES (?, ?, ?, ?, 1)", (codigo, nombre, float(coef), orden))
    for (id_e,) in con.execute("SELECT id FROM expedientes ORDER BY codigo").fetchall():
        if con.execute("SELECT 1 FROM expediente_superficies WHERE expediente_id = ?", (id_e,)).fetchone():
            continue
        origen: list[tuple] = []
        est = con.execute("SELECT entrada FROM pem_estimaciones WHERE expediente_id = ? ORDER BY creado DESC LIMIT 1",
                          (id_e,)).fetchone()
        if est:
            origen = _desde_pem(pem.entrada_desde_json(est[0]))
        if not origen:
            for (entrada,) in con.execute("SELECT entrada FROM presupuestos WHERE expediente_id = ?"
                                          " ORDER BY version DESC", (id_e,)):
                usos = json.loads(entrada).get("usos") or []
                if usos:
                    origen = _desde_baja(usos)
                    break
        if not origen:
            datos = dict(con.execute("SELECT campo, valor FROM expediente_datos WHERE expediente_id = ? AND fase = ''"
                                     " AND campo IN ('obra.uso', 'obra.sup_construida')", (id_e,)).fetchall())
            if datos.get("obra.sup_construida"):
                tip = _DE_FICHA_USO.get(datos.get("obra.uso") or "", "OTRO")
                origen = [(tip, "distribuida", "obra_nueva", None, D(datos["obra.sup_construida"]), "", 0)]
        for i, (tip, clase, interv, grado, m2, concepto, revisar) in enumerate(origen, start=1):
            if m2 is None or D(str(m2)) <= 0:
                continue
            con.execute("""INSERT INTO expediente_superficies (id, expediente_id, orden, tipologia, clase, intervencion,
                           grado, m2, concepto, cerrado_tres_lados, revisar) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?)""",
                        (nuevo_id(), id_e, i, tip, clase, interv, grado, float(m2), concepto or None, revisar))


def para_revisar(con):
    """Filas que la migración no supo clasificar: se enseñan en el expediente hasta que se guarden."""
    return con.execute("""SELECT s.*, e.codigo FROM expediente_superficies s JOIN expedientes e ON e.id = s.expediente_id
                          WHERE s.revisar = 1 ORDER BY e.codigo, s.orden""").fetchall()


# --- En el presupuesto (P3C, tarea 3) -------------------------------------------------------------

def a_dicts(lista: list[Fila]) -> list[dict]:
    """Copia de las filas que guarda el presupuesto (no cambia aunque luego cambien las del expediente)."""
    return [{"tipologia": f.tipologia, "clase": f.clase, "intervencion": f.intervencion, "grado": f.grado,
             "m2": str(f.m2), "concepto": f.concepto, "cerrado_tres_lados": f.cerrado_tres_lados} for f in lista]


def de_dicts(filas_: list[dict]) -> list[Fila]:
    return [Fila(d["tipologia"], d["clase"], d["intervencion"], D(str(d["m2"])), d.get("grado"),
                 d.get("concepto") or "", bool(d.get("cerrado_tres_lados"))) for d in filas_]


# Módulos de los colegios por año (`pem_modulos` con estas claves): el Pb del COAL y la M del COACYLE.
COLEGIOS = {"coal_pb": "COAL: precio base Pb (€/m²)",
            "coacyle_m": "COACYLE: módulo M (€/m²; vacío = el del Catastro del municipio)"}


def modulos_colegio(con, anio: int) -> dict[str, Decimal | None]:
    """Pb del COAL y M del COACYLE que valen para `anio` (el del año o el del último anterior). Sin escribir: el Pb
    publicado por el COAL para esa fecha y, en el COACYLE, el módulo del Catastro del municipio de la obra (None)."""
    from datetime import date

    from . import pem

    resultado: dict[str, Decimal | None] = {"coal_pb": pem.pb_coal(date(anio, 12, 31)), "coacyle_m": None}
    for clave in COLEGIOS:
        fila = con.execute("SELECT modulo_cent FROM pem_modulos WHERE clase = ? AND anio <= ? ORDER BY anio DESC"
                           " LIMIT 1", (clave, anio)).fetchone()
        if fila is not None:
            resultado[clave] = D(fila[0]) / 100
    return resultado


def guardar_modulos_colegio(con, anio: int, valores: dict[str, str]) -> None:
    from .contabilidad import a_centimos

    with transaccion(con):
        for clave in COLEGIOS:
            texto = (valores.get(clave) or "").strip()
            if not texto:
                con.execute("DELETE FROM pem_modulos WHERE anio = ? AND clase = ?", (int(anio), clave))
                continue
            try:
                cent = a_centimos(texto)
            except Exception as exc:
                raise DatoInvalido(f"{COLEGIOS[clave]}: «{texto}» no es un importe.", campo=f"colegio:{clave}") from exc
            if cent <= 0:
                raise DatoInvalido("El módulo del colegio tiene que ser más de cero.", campo=f"colegio:{clave}")
            con.execute("INSERT INTO pem_modulos (anio, clase, modulo_cent) VALUES (?, ?, ?)"
                        " ON CONFLICT(anio, clase) DO UPDATE SET modulo_cent = excluded.modulo_cent",
                        (int(anio), clave, cent))


_TIPO_REFERENCIA = {"distribuida": "distribuida", "no_distribuida": "no_distribuida", "porches": "no_distribuida",
                    "garaje": "garaje", "piscina": "piscina", "urbanizacion": "urbanizacion"}
NOMBRE_REFERENCIA = {"distribuida": "Superficie distribuida", "no_distribuida": "No distribuida y porches",
                     "garaje": "Garaje", "piscina": "Piscina", "urbanizacion": "Urbanización de la parcela",
                     "rehabilitacion": "Reforma y rehabilitación", "demolicion": "Demolición"}


def tipo_referencia(f: Fila) -> str:
    if f.intervencion == "demolicion":
        return "demolicion"
    if f.intervencion in ("reforma", "rehabilitacion") and f.clase == "distribuida":
        return "rehabilitacion"
    return _TIPO_REFERENCIA[f.clase]


def referencias(lista: list[Fila], calidad: str = "media", obras: list[dict] | None = None) -> dict[str, dict]:
    """€/m² de referencia de las fuentes (mediana, horquilla y cada fuente con su enlace) para cada clase que
    aparece, con la tipología principal y la calidad. Solo informan: el módulo es el del estudio."""
    from . import costes

    tipologia = _PEM_DE_TIPOLOGIA.get(tipologia_principal(lista) or "OTRO", "unifamiliar_aislada")
    resultado = {}
    for tipo in dict.fromkeys(tipo_referencia(f) for f in lista):
        c = costes.partida(tipo, tipologia, calidad if calidad in CALIDADES else "media", obras=obras)
        if c.fuentes:
            resultado[tipo] = {"nombre": NOMBRE_REFERENCIA[tipo], "valor": c.valor, "p25": c.p25, "p75": c.p75,
                               "minimo": c.minimo, "maximo": c.maximo, "fuentes": c.fuentes}
    return resultado


def comparar_colegio(lista: list[Fila], pem_estudio: Decimal, calidad: str, municipio: str | None,
                     provincia: str | None, plantas: int, fecha, modulos_col: dict | None = None) -> list[dict]:
    """Costes de referencia del COACYLE y del COAL (solo para comparar) y desviación del PEM del estudio.

    Se calculan los dos; el del colegio de la obra va primero. El COACYLE necesita el módulo M: el escrito para el
    año o el del Catastro del municipio de la obra."""
    from . import pem

    modulos_col = modulos_col or {}
    m = pem.buscar_municipio(municipio or "", provincia) if municipio else None
    del_obra = pem.colegio_de(m) if m else (pem.COLEGIO_POR_PROVINCIA.get(pem.normalizar(provincia or "")) or None)
    e = entrada_colegio(lista, calidad, plantas, m["codigo_ine"] if m else None)
    refs = []
    if modulos_col.get("coacyle_m") is not None or m:
        refs.append(pem.referencia_coacyle(e, m, modulos_col.get("coacyle_m")))
    else:
        falta = (f"No encuentro «{municipio}» en los módulos del Catastro: escribe el nombre oficial del municipio en "
                 "la ficha o el módulo M del año en la configuración de la calculadora." if municipio else
                 "Falta el módulo M: escribe el municipio de la obra en la ficha o el módulo del año en la configuración "
                 "de la calculadora.")
        refs.append({"colegio": "COACYLE", "metodo": falta, "total": CERO, "lineas": [],
                     "tolerancia": None, "sin_modulo": True})
    refs.append(pem.referencia_coal(e, fecha, modulos_col.get("coal_pb")))
    sup = superficie_construida(lista)
    for ref in refs:
        ref["del_obra"] = ref["colegio"] == del_obra
        ref["por_m2"] = _r2(ref["total"] / sup) if sup and ref["total"] else CERO
        ref["desviacion"] = ((pem_estudio / ref["total"]) - 1) if ref["total"] else None
        if ref["tolerancia"] is not None and ref["desviacion"] is not None:
            ref["dentro_tolerancia"] = abs(ref["desviacion"]) <= ref["tolerancia"]
    refs.sort(key=lambda r: not r["del_obra"])
    return refs


# --- PEM «virtual» (el que se declara para la licencia y el visado) ------------------------------------
# Como en los cuadros de autopromoción del estudio: superficie distribuida × «módulo para presupuesto» y la no
# distribuida (con garaje y porches ya medidos) al 50 %. Los dos valores se cambian por año en la calculadora.
VIRTUAL = {"virtual_modulo": ("Módulo para presupuesto (€/m²)", D(1000)),
           "virtual_no_dist_pct": ("La no distribuida, el garaje y los porches cuentan al (%)", D(50))}


def modulos_virtual(con, anio: int) -> dict[str, Decimal]:
    resultado = {k: v for k, (_, v) in VIRTUAL.items()}
    for clave in VIRTUAL:
        fila = con.execute("SELECT modulo_cent FROM pem_modulos WHERE clase = ? AND anio <= ? ORDER BY anio DESC"
                           " LIMIT 1", (clave, anio)).fetchone()
        if fila is not None:
            resultado[clave] = D(fila[0]) / 100
    return resultado


def guardar_modulos_virtual(con, anio: int, valores: dict[str, str]) -> None:
    from .contabilidad import a_centimos

    with transaccion(con):
        for clave, (etiqueta, _) in VIRTUAL.items():
            texto = (valores.get(clave) or "").strip()
            if not texto:
                con.execute("DELETE FROM pem_modulos WHERE anio = ? AND clase = ?", (int(anio), clave))
                continue
            try:
                cent = a_centimos(texto.replace("%", ""))
            except Exception as exc:
                raise DatoInvalido(f"{etiqueta}: «{texto}» no es un número.", campo=f"virtual:{clave}") from exc
            if cent < 0 or (clave == "virtual_no_dist_pct" and cent > 10000):
                raise DatoInvalido(f"{etiqueta}: valor fuera de rango.", campo=f"virtual:{clave}")
            con.execute("INSERT INTO pem_modulos (anio, clase, modulo_cent) VALUES (?, ?, ?)"
                        " ON CONFLICT(anio, clase) DO UPDATE SET modulo_cent = excluded.modulo_cent",
                        (int(anio), clave, cent))


def superficies_virtual(lista: list[Fila]) -> tuple[Decimal, Decimal]:
    """(distribuida, no distribuida + garaje + porches medidos) de las filas, sin piscina ni urbanización."""
    distribuida = sum((f.m2 for f in lista if f.clase == "distribuida" and f.intervencion != "demolicion"), CERO)
    resto = sum((f.m2_computables for f in lista if f.clase in ("no_distribuida", "porches", "garaje")
                 and f.intervencion != "demolicion"), CERO)
    return distribuida, resto


def pem_virtual(con, lista: list[Fila], anio: int) -> dict:
    """PEM «virtual»: distribuida × módulo + resto × módulo × % (los dos del año)."""
    m = modulos_virtual(con, anio)
    distribuida, resto = superficies_virtual(lista)
    importe = _r2((distribuida + resto * m["virtual_no_dist_pct"] / 100) * m["virtual_modulo"])
    return {"importe": importe, "distribuida": distribuida, "resto": resto, "modulo": m["virtual_modulo"],
            "pct_resto": m["virtual_no_dist_pct"]}


def calculos_pem(con, id_expediente: str, anio: int) -> dict[str, dict]:
    """Los PEM que da la calculadora para el expediente, para elegir uno como base (cuadro de autopromoción):
    el estimado del estudio, los costes de referencia del COACYLE y del COAL y el de «módulo para presupuesto».
    Cada uno: {"nombre", "importe" (o None si no se puede calcular), "nota", "del_obra"}."""
    from datetime import date

    from . import expedientes as exp

    lista = filas(con, id_expediente)
    resultado: dict[str, dict] = {}
    if not lista:
        return resultado
    ficha = exp.ficha(con, id_expediente)
    calidad = ficha.get("obra.calidad") or "media"
    try:
        est = estimar_pem(con, lista, anio, calidad)
        resultado["estudio"] = {"nombre": "PEM estimado del estudio", "importe": est.pem,
                                "nota": f"{_es(est.pem_m2)} €/m² con los módulos del estudio", "del_obra": False}
    except DatoInvalido:
        est = None
    try:
        plantas = int(D(ficha.get("obra.plantas_sobre_rasante") or "2"))
    except Exception:
        plantas = 2
    hoy = date.today()
    fecha = hoy if anio == hoy.year else date(anio, 12, 31)
    for ref in comparar_colegio(lista, est.pem if est else CERO, calidad, ficha.get("emplazamiento.municipio"),
                                ficha.get("emplazamiento.provincia"), plantas, fecha, modulos_colegio(con, anio)):
        clave = ref["colegio"].lower()
        resultado[clave] = {"nombre": f"Coste de referencia {ref['colegio']}",
                            "importe": ref["total"] if ref.get("total") else None,
                            "nota": ref["metodo"], "del_obra": ref.get("del_obra", False)}
    v = pem_virtual(con, lista, anio)
    resultado["modulo"] = {"nombre": "Módulo para presupuesto", "importe": v["importe"],
                           "nota": f"(distribuida + {_es(v['pct_resto'])} % del resto) × {_es(v['modulo'])} €/m²",
                           "del_obra": False}
    return resultado

