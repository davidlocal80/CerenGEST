"""Coste hora del despacho editable por año (P3, C5).

- **Costes directos:** los de cada persona del estudio (`personas_coste`). Si ningún año hasta el pedido tiene
  costes por persona, se usan las filas de partida de la calculadora (`calc_coste_personal`), como antes de P3.
- **Costes indirectos:** `calc_coste_indirecto` (concepto, importe, periodicidad).
- Un año sin datos usa los del último año anterior que los tenga (igual que los precios). Se editan igual: al
  guardar el primer cambio de un año que hereda, se copian antes todas las filas del año de origen (P3B), así nunca
  queda un año con solo una parte de las filas.
- «Proponer desde la contabilidad»: suma lo gastado en el año por tipo de cuenta y lo enseña junto a lo actual.
  Solo se cambia lo que se acepta, línea a línea.
"""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal

from .bd import nuevo_id, transaccion
from .terceros import DatoInvalido

PERIODICIDADES = {"mensual": 12, "trimestral": 4, "anual": 1}

# Conceptos de la propuesta: clave → (nombre para un concepto nuevo, palabras que lo reconocen en uno existente,
# prefijos de cuenta del PGC).
CONCEPTOS = {
    "cuotas": ("Cuotas de autónomos / Seguridad Social", ("autónomo", "autonomo", "seguridad social", "reta"),
               ("642", "644")),
    "alquiler": ("Alquiler o coworking", ("alquiler", "coworking"), ("621",)),
    "suministros": ("Suministros", ("suministro",), ("628",)),
    "seguros": ("Seguros (sin RC)", ("seguro",), ("625",)),
    "software": ("Software", ("software",), ("629", "206")),
    "asesoria": ("Asesoría", ("asesor",), ()),        # 623: se elige aparte, proveedor a proveedor
    "colegio": ("Colegio", ("colegio",), ()),
    "financieros": ("Financieros", ("financier",), ("626", "662", "669")),
    "otros": ("Otros", ("otros",), ()),
}
# Profesionales (623) y trabajos de otras empresas (607): se enseñan aparte, por proveedor, para elegir cuáles son
# asesoría (estructura) y cuáles colaboradores que trabajan en encargos (coste de cada encargo, no de estructura).
CUENTAS_APARTE = ("623", "607")
# Cuentas que nunca son coste de estructura: personal (va en directos), amortizaciones de inmovilizado propio,
# tributos sobre beneficio, compras y variación de existencias.
_FUERA = ("600", "601", "602", "606", "607", "608", "609", "61", "623", "630", "640", "641", "649", "68", "69")


def _d(x) -> Decimal:
    return Decimal(str(x))


def _cent(euros: Decimal) -> int:
    return int((euros * 100).quantize(Decimal(1), rounding=ROUND_HALF_UP))


# --- Lectura ---------------------------------------------------------------------------------

def _ultimo_anio(con, tabla: str, anio: int) -> int | None:
    return con.execute(f"SELECT MAX(anio) FROM {tabla} WHERE anio <= ?", (anio,)).fetchone()[0]


def origen_directos(con, anio: int) -> tuple[str, int] | None:
    """De dónde salen los costes directos de `anio`: ('personas', año) o ('calculadora', año)."""
    a = _ultimo_anio(con, "personas_coste", anio)
    if a is not None:
        return "personas", a
    a = _ultimo_anio(con, "calc_coste_personal", anio)
    return ("calculadora", a) if a is not None else None


def coste_personal(con, anio: int) -> list[dict]:
    """Filas de coste directo para `calculadora.Config` (coste anual en euros, jornada, % facturable, personas)."""
    origen = origen_directos(con, anio)
    if origen is None:
        return []
    fuente, a = origen
    if fuente == "calculadora":
        return [dict(f) for f in con.execute("SELECT * FROM calc_coste_personal WHERE anio = ?", (a,))]
    return [{"grupo": f["nombre"], "coste_anual": str(_d(f["coste_anual_cent"]) / 100), "jornada_h": f["jornada_h"],
             "pct_facturable": f["pct_facturable"], "personas": 1}
            for f in con.execute("""SELECT c.*, p.nombre FROM personas_coste c
                                    JOIN personas_equipo p ON p.id = c.persona_id WHERE c.anio = ?
                                    ORDER BY p.nombre COLLATE NOCASE""", (a,))]


def anio_indirectos(con, anio: int) -> int | None:
    return _ultimo_anio(con, "calc_coste_indirecto", anio)


def indirectos(con, anio: int):
    """Filas de costes indirectos que valen para `anio` (las suyas o las del último año anterior)."""
    a = anio_indirectos(con, anio)
    if a is None:
        return []
    return con.execute("SELECT * FROM calc_coste_indirecto WHERE anio = ? ORDER BY rowid", (a,)).fetchall()


def anual(fila) -> Decimal:
    return _d(fila["importe"]) * PERIODICIDADES[fila["periodicidad"]]


# --- Escritura ---------------------------------------------------------------------------------

def copiar_del_anterior(con, anio: int) -> dict[str, int]:
    """Copia a `anio` los costes directos e indirectos del último año anterior, los que estén vacíos."""
    hechos = {"personas": 0, "calculadora": 0, "indirectos": 0}
    with transaccion(con):
        if not con.execute("SELECT 1 FROM personas_coste WHERE anio = ?", (anio,)).fetchone():
            origen = origen_directos(con, anio - 1)
            if origen and origen[0] == "personas":
                hechos["personas"] = con.execute(
                    """INSERT INTO personas_coste (persona_id, anio, coste_anual_cent, jornada_h, pct_facturable)
                       SELECT c.persona_id, ?, c.coste_anual_cent, c.jornada_h, c.pct_facturable
                       FROM personas_coste c JOIN personas_equipo p ON p.id = c.persona_id
                       WHERE c.anio = ? AND p.activo = 1""", (anio, origen[1])).rowcount
            elif origen and not con.execute("SELECT 1 FROM calc_coste_personal WHERE anio = ?", (anio,)).fetchone():
                for f in con.execute("SELECT * FROM calc_coste_personal WHERE anio = ?", (origen[1],)).fetchall():
                    con.execute("INSERT INTO calc_coste_personal VALUES (?, ?, ?, ?, ?, ?, ?)",
                                (nuevo_id(), anio, f["grupo"], f["coste_anual"], f["jornada_h"], f["pct_facturable"],
                                 f["personas"]))
                    hechos["calculadora"] += 1
        if not con.execute("SELECT 1 FROM calc_coste_indirecto WHERE anio = ?", (anio,)).fetchone():
            a = anio_indirectos(con, anio - 1)
            if a is not None:
                for f in con.execute("SELECT * FROM calc_coste_indirecto WHERE anio = ? ORDER BY rowid",
                                     (a,)).fetchall():
                    con.execute("INSERT INTO calc_coste_indirecto VALUES (?, ?, ?, ?, ?)",
                                (nuevo_id(), anio, f["concepto"], f["importe"], f["periodicidad"]))
                    hechos["indirectos"] += 1
    if not any(hechos.values()):
        raise DatoInvalido(f"No hay nada que copiar: {anio} ya tiene sus costes o no hay años anteriores.")
    return hechos


def hereda(con, tabla: str, anio: int) -> bool:
    return (not con.execute(f"SELECT 1 FROM {tabla} WHERE anio = ?", (anio,)).fetchone()
            and con.execute(f"SELECT 1 FROM {tabla} WHERE anio < ?", (anio,)).fetchone() is not None)


def _exigir_anio_propio(con, tabla: str, anio: int) -> bool:
    """Un año que hereda de otro se copia entero antes de cambiar nada (P3B). Devuelve si ha copiado."""
    if hereda(con, tabla, anio):
        copiar_del_anterior(con, anio)
        return True
    return False


def guardar_coste_persona(con, persona_id: str, anio: int, coste_anual, jornada_h, pct_facturable) -> None:
    from . import personas

    with transaccion(con):
        _exigir_anio_propio(con, "personas_coste", anio)
        personas.guardar_coste(con, persona_id, anio, coste_anual, jornada_h, pct_facturable)


def quitar_coste_persona(con, persona_id: str, anio: int) -> None:
    from . import personas

    with transaccion(con):
        _exigir_anio_propio(con, "personas_coste", anio)
        personas.quitar_coste(con, persona_id, anio)


def guardar_indirecto(con, id_fila: str | None, anio: int, concepto: str, importe, periodicidad: str) -> str:
    from .expedientes import leer_numero

    concepto = (concepto or "").strip()
    if not concepto:
        raise DatoInvalido("Escribe el concepto.", campo="concepto")
    if periodicidad not in PERIODICIDADES:
        raise DatoInvalido("Elige cada cuánto se paga.", campo="periodicidad")
    try:
        valor = leer_numero(str(importe or "0"))
    except Exception as exc:
        raise DatoInvalido(f"Importe: «{importe}» no es un número.", campo="importe") from exc
    if valor < 0:
        raise DatoInvalido("El importe no puede ser negativo.", campo="importe")
    valor = valor.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    with transaccion(con):
        if id_fila:
            fila = con.execute("SELECT * FROM calc_coste_indirecto WHERE id = ?", (id_fila,)).fetchone()
            if fila is None:
                raise DatoInvalido("Ese concepto ya no existe.")
            if fila["anio"] != anio:
                # Fila heredada: se copia el año entero y se cambia su copia.
                if fila["anio"] != anio_indirectos(con, anio) or not _exigir_anio_propio(con, "calc_coste_indirecto", anio):
                    raise DatoInvalido("Ese concepto no es de este año.")
                id_fila = _copia_de(con, fila, anio)
            con.execute("UPDATE calc_coste_indirecto SET concepto = ?, importe = ?, periodicidad = ? WHERE id = ?",
                        (concepto, float(valor), periodicidad, id_fila))
            return id_fila
        _exigir_anio_propio(con, "calc_coste_indirecto", anio)
        id_fila = nuevo_id()
        con.execute("INSERT INTO calc_coste_indirecto VALUES (?, ?, ?, ?, ?)",
                    (id_fila, anio, concepto, float(valor), periodicidad))
        return id_fila


def _copia_de(con, fila, anio: int) -> str:
    """La fila de `anio` que se copió de `fila` (mismo concepto, importe y periodicidad)."""
    copia = con.execute("SELECT id FROM calc_coste_indirecto WHERE anio = ? AND concepto = ? AND importe = ?"
                        " AND periodicidad = ? ORDER BY rowid LIMIT 1",
                        (anio, fila["concepto"], fila["importe"], fila["periodicidad"])).fetchone()
    if copia is None:
        raise DatoInvalido("No se ha encontrado la copia de ese concepto.")
    return copia[0]


def quitar_indirecto(con, id_fila: str, anio: int | None = None) -> None:
    """Quita un concepto. Si es de un año anterior que `anio` hereda, se copia el año y se quita de la copia."""
    with transaccion(con):
        fila = con.execute("SELECT * FROM calc_coste_indirecto WHERE id = ?", (id_fila,)).fetchone()
        if fila is None:
            return
        if anio is not None and fila["anio"] != anio:
            if fila["anio"] != anio_indirectos(con, anio) or not _exigir_anio_propio(con, "calc_coste_indirecto", anio):
                raise DatoInvalido("Ese concepto no es de este año.")
            id_fila = _copia_de(con, fila, anio)
        con.execute("DELETE FROM calc_coste_indirecto WHERE id = ?", (id_fila,))


# --- Propuesta desde la contabilidad ----------------------------------------------------------

def _clave_de_cuenta(cuenta: str) -> str | None:
    if cuenta.startswith(_FUERA):
        return None
    for clave, (_, _, prefijos) in CONCEPTOS.items():
        if prefijos and cuenta.startswith(prefijos):
            return clave
    if cuenta.startswith(("62", "63", "65", "66")):
        return "otros"
    return None


def _concepto_existente(filas, clave: str):
    palabras = CONCEPTOS[clave][1]
    for f in filas:
        texto = f["concepto"].lower()
        if any(p in texto for p in palabras):
            return f
    return None


def _rango(anio: int) -> tuple[str, str]:
    return f"{anio}-01-01", f"{anio}-12-31"


def profesionales(con, anio_contable: int) -> list[dict]:
    """Gasto del año en profesionales (623) y trabajos de otras empresas (607), por proveedor.

    `en_encargos` dice si se apuntó a expedientes (señal de que es un colaborador, no asesoría)."""
    filas = con.execute(
        """SELECT COALESCE(ap.tercero_id, '') AS tercero_id, COALESCE(t.nombre, 'Sin proveedor') AS nombre,
                  SUM(ap.debe_cent - ap.haber_cent) AS importe,
                  SUM(CASE WHEN ap.expediente_id IS NOT NULL THEN ap.debe_cent - ap.haber_cent ELSE 0 END) AS en_exp
           FROM apuntes ap JOIN asientos a ON a.id = ap.asiento_id LEFT JOIN terceros t ON t.id = ap.tercero_id
           WHERE a.fecha BETWEEN ? AND ? AND (ap.cuenta LIKE '623%' OR ap.cuenta LIKE '607%')
           GROUP BY 1, 2 HAVING SUM(ap.debe_cent - ap.haber_cent) <> 0 ORDER BY 3 DESC""", _rango(anio_contable))
    return [{"tercero_id": f["tercero_id"], "nombre": f["nombre"], "importe_cent": f["importe"],
             "en_encargos": f["en_exp"] > 0} for f in filas]


def propuesta(con, anio_contable: int, anio_destino: int) -> list[dict]:
    """Lo gastado en `anio_contable` por concepto, al lado de lo que hay en `anio_destino` (importes anuales).

    Cada línea: clave, concepto (el existente o uno nuevo), id de la fila existente, actual_cent, propuesto_cent.
    La asesoría no se propone sola: sale de los profesionales que se marquen (ver `profesionales`)."""
    gastado: dict[str, int] = {}
    for cuenta, importe in con.execute(
            """SELECT ap.cuenta, SUM(ap.debe_cent - ap.haber_cent) FROM apuntes ap
               JOIN asientos a ON a.id = ap.asiento_id
               WHERE a.fecha BETWEEN ? AND ? AND (ap.cuenta LIKE '6%' OR ap.cuenta LIKE '206%')
               GROUP BY ap.cuenta""", _rango(anio_contable)):
        clave = _clave_de_cuenta(cuenta)
        if clave:
            gastado[clave] = gastado.get(clave, 0) + importe
    filas = indirectos(con, anio_destino)
    lineas = []
    for clave, (nombre, _, _) in CONCEPTOS.items():
        f = _concepto_existente(filas, clave)
        if not gastado.get(clave) and f is None:
            continue
        lineas.append({"clave": clave, "concepto": f["concepto"] if f else nombre, "id": f["id"] if f else None,
                       "actual_cent": _cent(anual(f)) if f else 0, "propuesto_cent": max(gastado.get(clave, 0), 0)})
    return lineas


def aceptar_linea(con, anio: int, clave: str, importe_cent: int) -> str:
    """Aplica una línea de la propuesta: pone el importe anual en el concepto existente o crea uno nuevo."""
    if clave not in CONCEPTOS:
        raise DatoInvalido("Concepto desconocido.")
    _exigir_anio_propio(con, "calc_coste_indirecto", anio)
    filas = con.execute("SELECT * FROM calc_coste_indirecto WHERE anio = ?", (anio,)).fetchall()
    f = _concepto_existente(filas, clave)
    importe = str(_d(importe_cent) / 100)
    if f is not None:
        return guardar_indirecto(con, f["id"], anio, f["concepto"], importe, "anual")
    return guardar_indirecto(con, None, anio, CONCEPTOS[clave][0], importe, "anual")


def aceptar_asesoria(con, anio: int, anio_contable: int, terceros: list[str]) -> str:
    """Pone como asesoría la suma de lo gastado en `anio_contable` con los profesionales marcados."""
    if not terceros:
        raise DatoInvalido("Marca al menos un proveedor.")
    elegidos = set(terceros)
    total = sum(p["importe_cent"] for p in profesionales(con, anio_contable) if p["tercero_id"] in elegidos)
    return aceptar_linea(con, anio, "asesoria", max(total, 0))
