"""Economía personal de una persona física (P15): categorías, presupuesto y panel anual.

Lo personal no toca los gastos ni los ingresos de la actividad: cada movimiento personal es una operación con ámbito
«personal» que pasa por la cuenta del titular (550), así que no llega a ningún modelo de impuestos. Aquí está lo que
se ve de ello: en qué se va el dinero de casa (gastos fijos, variables, compartidos y ocasionales), lo que entra
fuera de la actividad, el presupuesto y el ahorro, con la media mensual y la estimación del año.

Los traspasos entre cuentas propias (un banco a otro, el efectivo que se ingresa) son la operación «Traspaso entre
bancos» de siempre: no son ingreso ni gasto y aquí no cuentan.
"""

from __future__ import annotations

import json
from datetime import date

from . import economia_fiscal
from . import operaciones as op
from .bd import ahora, id_fijo, nuevo_id, transaccion
from .terceros import DatoInvalido

CLASES = {"fijo": "Gastos fijos", "variable": "Gastos variables", "compartido": "Gastos compartidos",
          "ocasional": "Gastos ocasionales", "ingreso": "Ingresos personales"}
CLASES_GASTO = ("fijo", "variable", "compartido", "ocasional")
MESES = ("ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic")

# clave estable, nombre, clase, tratamiento en la renta (solo los ingresos)
CATEGORIAS_INICIALES = [
    ("vivienda", "Vivienda: alquiler o hipoteca", "fijo", "ninguno"),
    ("suministros", "Suministros de casa", "fijo", "ninguno"),
    ("seguros", "Seguros", "fijo", "ninguno"),
    ("telefono", "Teléfono e internet", "fijo", "ninguno"),
    ("cuotas", "Colegios, cuotas y suscripciones", "fijo", "ninguno"),
    ("alimentacion", "Alimentación", "variable", "ninguno"),
    ("transporte", "Transporte", "variable", "ninguno"),
    ("salud", "Salud", "variable", "ninguno"),
    ("ropa", "Ropa", "variable", "ninguno"),
    ("ocio", "Ocio", "variable", "ninguno"),
    ("casa_compartida", "Gastos compartidos de casa", "compartido", "ninguno"),
    ("vacaciones", "Vacaciones", "ocasional", "ninguno"),
    ("compras", "Compras grandes", "ocasional", "ninguno"),
    ("imprevistos", "Imprevistos", "ocasional", "ninguno"),
    ("de_la_comunidad", "De la comunidad, a cuenta del beneficio", "ingreso", "ninguno"),
    ("dividendos", "Dividendos e intereses", "ingreso", "capital_mobiliario"),
    ("juego", "Ganancias del juego", "ingreso", "juego"),
    ("ventas", "Venta de objetos", "ingreso", "venta_objeto"),
    ("donaciones", "Donaciones recibidas", "ingreso", "donacion"),
    ("propinas", "Propinas", "ingreso", "propina"),
    ("otros_ingresos", "Otros ingresos", "ingreso", "ninguno"),
]


# --- Categorías ---------------------------------------------------------------------------------------------------------

def sembrar(con) -> None:
    """Las categorías de partida, con identificador fijo (dos equipos no las duplican). No pisa las cambiadas."""
    with transaccion(con):
        con.executemany(
            "INSERT OR IGNORE INTO categorias_personales (id, nombre, sentido, clase, tratamiento, orden)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            [(id_fijo("categoria_personal", clave), nombre, "ingreso" if clase == "ingreso" else "gasto", clase,
              tratamiento, (n + 1) * 10) for n, (clave, nombre, clase, tratamiento) in enumerate(CATEGORIAS_INICIALES)])


def categorias(con, sentido: str | None = None, *, todas: bool = False) -> list:
    sql, params = "SELECT * FROM categorias_personales WHERE 1 = 1", []
    if sentido:
        sql += " AND sentido = ?"
        params.append(sentido)
    if not todas:
        sql += " AND activa = 1"
    return con.execute(sql + " ORDER BY orden, nombre", params).fetchall()


def categoria(con, id_c: str | None, sentido: str):
    """La categoría de un apunte: tiene que existir y ser de ese sentido (gasto o ingreso)."""
    fila = con.execute("SELECT * FROM categorias_personales WHERE id = ?", (id_c or "",)).fetchone()
    if fila is None or fila["sentido"] != sentido:
        raise DatoInvalido("Elige la categoría.", campo="categoria")
    return fila


def _clase(clase: str) -> str:
    if clase not in CLASES:
        raise DatoInvalido("Elige de qué clase es la categoría.", campo="clase")
    return clase


def _tratamiento(tratamiento: str, clase: str) -> str:
    tratamiento = tratamiento or "ninguno"
    if tratamiento not in economia_fiscal.TRATAMIENTOS or (clase != "ingreso" and tratamiento != "ninguno"):
        raise DatoInvalido("Ese tratamiento solo vale para un ingreso.", campo="tratamiento")
    return tratamiento


def crear_categoria(con, nombre: str, clase: str, tratamiento: str = "ninguno") -> str:
    nombre = (nombre or "").strip()
    if not nombre:
        raise DatoInvalido("Escribe el nombre de la categoría.", campo="nombre")
    clase = _clase(clase)
    tratamiento = _tratamiento(tratamiento, clase)
    if con.execute("SELECT 1 FROM categorias_personales WHERE lower(nombre) = lower(?)", (nombre,)).fetchone():
        raise DatoInvalido(f"Ya existe la categoría «{nombre}».", campo="nombre")
    id_c = nuevo_id()
    with transaccion(con):
        orden = con.execute("SELECT COALESCE(MAX(orden), 0) + 10 FROM categorias_personales").fetchone()[0]
        con.execute("INSERT INTO categorias_personales (id, nombre, sentido, clase, tratamiento, orden)"
                    " VALUES (?, ?, ?, ?, ?, ?)",
                    (id_c, nombre, "ingreso" if clase == "ingreso" else "gasto", clase, tratamiento, orden))
    return id_c


def cambiar_categoria(con, id_c: str, *, nombre: str | None = None, clase: str | None = None,
                      tratamiento: str | None = None, activa: bool | None = None) -> None:
    """El nombre, la clase (entre las de gasto), el tratamiento (un ingreso) y si se sigue ofreciendo. Una categoría
    no cambia de gasto a ingreso ni se borra: lo apuntado con ella se conserva."""
    fila = con.execute("SELECT * FROM categorias_personales WHERE id = ?", (id_c,)).fetchone()
    if fila is None:
        raise DatoInvalido("Esa categoría no existe.")
    with transaccion(con):
        if nombre is not None:
            if not nombre.strip():
                raise DatoInvalido("El nombre no puede quedar vacío.", campo="nombre")
            con.execute("UPDATE categorias_personales SET nombre = ? WHERE id = ?", (nombre.strip(), id_c))
        if clase is not None and clase != fila["clase"]:
            if fila["sentido"] == "ingreso" or _clase(clase) == "ingreso":
                raise DatoInvalido("Una categoría no pasa de gasto a ingreso: crea otra.", campo="clase")
            con.execute("UPDATE categorias_personales SET clase = ? WHERE id = ?", (clase, id_c))
        if tratamiento is not None:
            con.execute("UPDATE categorias_personales SET tratamiento = ? WHERE id = ?",
                        (_tratamiento(tratamiento, fila["clase"]), id_c))
        if activa is not None:
            con.execute("UPDATE categorias_personales SET activa = ? WHERE id = ?", (int(bool(activa)), id_c))


# --- Presupuesto --------------------------------------------------------------------------------------------------------

def presupuesto(con, anio: int) -> dict[str, int]:
    """Lo previsto al mes por categoría en ese año (céntimos)."""
    return dict(con.execute("SELECT categoria_id, mes_cent FROM presupuesto_personal WHERE anio = ?", (int(anio),)))


def guardar_presupuesto(con, anio: int, valores: dict[str, int | None]) -> None:
    """`valores`: categoría → importe al mes (None o 0: sin presupuesto). Una fila por año y categoría, con id fijo."""
    conocidas = {c["id"] for c in categorias(con, todas=True)}
    if set(valores) - conocidas:
        raise DatoInvalido("Hay una categoría que no existe.")
    if any(v is not None and v < 0 for v in valores.values()):
        raise DatoInvalido("El presupuesto no puede ser negativo.")
    with transaccion(con):
        for id_c, cent in valores.items():
            id_p = id_fijo("presupuesto_personal", int(anio), id_c)
            if not cent:
                con.execute("DELETE FROM presupuesto_personal WHERE id = ?", (id_p,))
            else:
                con.execute("INSERT INTO presupuesto_personal (id, anio, categoria_id, mes_cent, modificado)"
                            " VALUES (?, ?, ?, ?, ?) ON CONFLICT(id) DO UPDATE SET mes_cent = excluded.mes_cent,"
                            " modificado = excluded.modificado WHERE mes_cent <> excluded.mes_cent",
                            (id_p, int(anio), id_c, int(cent), ahora()))


# --- Movimientos y panel ------------------------------------------------------------------------------------------------

def movimientos(con, anio: int, *, mes: int | None = None, categoria_id: str | None = None) -> list[dict]:
    """Los apuntes personales del año (los vigentes), lo más reciente primero. `importe`: lo que cuenta para la
    persona (en un gasto compartido, su parte)."""
    nombres = {c["id"]: c for c in categorias(con, todas=True)}
    filas = []
    for o in con.execute("SELECT id, tipo, fecha, concepto, importe_cent, datos FROM operaciones"
                         " WHERE ambito = 'personal' AND estado = 'activa' AND substr(fecha, 1, 4) = ?"
                         " ORDER BY fecha DESC, creado DESC", (str(int(anio)),)):
        d = json.loads(o["datos"])
        if mes and int(o["fecha"][5:7]) != mes:
            continue
        if categoria_id and d.get("categoria") != categoria_id:
            continue
        c = nombres.get(d.get("categoria") or "")
        importe = int(d.get("mi_parte_cent", o["importe_cent"])) if o["tipo"] == "gasto_personal" else o["importe_cent"]
        filas.append({"id": o["id"], "tipo": o["tipo"], "fecha": o["fecha"], "concepto": o["concepto"],
                      "total": o["importe_cent"], "importe": importe, "resto": int(d.get("resto_cent") or 0),
                      "categoria": c["nombre"] if c else "", "categoria_id": d.get("categoria"),
                      "clase": c["clase"] if c else "", "tratamiento": d.get("tratamiento") or ""})
    return filas


def _meses_transcurridos(anio: int, hoy: date) -> int:
    if anio < hoy.year:
        return 12
    return hoy.month if anio == hoy.year else 0


def panel(con, anio: int, hoy: date | None = None) -> dict:
    """Panel anual: por categoría, lo de cada mes, el total, la media mensual de los meses transcurridos, la
    estimación del año (media × 12) y el presupuesto. Y el ahorro: lo que entra menos lo que se gasta en casa."""
    from . import ejercicios

    hoy = hoy or date.today()
    anio = int(anio)
    meses = _meses_transcurridos(anio, hoy)
    previsto = presupuesto(con, anio)
    por: dict[str, list[int]] = {}
    for m in movimientos(con, anio):
        if m["tipo"] in ("gasto_personal", "ingreso_personal") and m["categoria_id"]:
            por.setdefault(m["categoria_id"], [0] * 12)[int(m["fecha"][5:7]) - 1] += m["importe"]

    def fila(nombre: str, por_mes: list[int], al_mes: int = 0, **extra) -> dict:
        total = sum(por_mes)
        media = op._r(op.D(total) / meses) if meses else 0
        return {"nombre": nombre, "meses": por_mes, "total": total, "media": media, "estimacion": media * 12,
                "presupuesto_mes": al_mes, "presupuesto": al_mes * 12, **extra}

    def suma(nombre: str, filas: list[dict]) -> dict:
        return fila(nombre, [sum(f["meses"][i] for f in filas) for i in range(12)],
                    sum(f["presupuesto_mes"] for f in filas))

    bloques = []
    for clase in (*CLASES_GASTO, "ingreso"):
        filas = [fila(c["nombre"], por.get(c["id"], [0] * 12), previsto.get(c["id"], 0), id=c["id"])
                 for c in categorias(con, todas=True) if c["clase"] == clase
                 and (c["activa"] or c["id"] in por or previsto.get(c["id"]))]
        bloques.append({"clase": clase, "nombre": CLASES[clase], "filas": filas, "total": suma(CLASES[clase], filas)})
    gastos = suma("Total de gastos personales", [b["total"] for b in bloques if b["clase"] != "ingreso"])
    ingresos = suma("Total de ingresos personales", [b["total"] for b in bloques if b["clase"] == "ingreso"])
    actividad = ejercicios.resultado(con, anio)
    return {"anio": anio, "meses_transcurridos": meses, "bloques": bloques, "gastos": gastos, "ingresos": ingresos,
            "actividad": actividad, "ahorro": ingresos["total"] + actividad - gastos["total"],
            "ahorro_meses": [ingresos["meses"][i] - gastos["meses"][i] for i in range(12)],
            "me_deben": _saldo_compartidos(con, anio)}


def _saldo_compartidos(con, anio: int) -> int:
    """Lo que me deben de gastos compartidos a 31 de diciembre de ese año (o a hoy). La 5521 y sus subcuentas (la
    cuenta con cada entidad vinculada, P24 y P25) empiezan también por 552, pero no son gastos compartidos."""
    from .imputaciones import CUENTA_BASE
    from .persona import CUENTA_COMPARTIDOS

    return con.execute(
        "SELECT COALESCE(SUM(ap.debe_cent - ap.haber_cent), 0) FROM apuntes ap JOIN asientos a ON a.id = ap.asiento_id"
        " WHERE ap.cuenta LIKE ? AND ap.cuenta NOT LIKE ? AND a.fecha <= ?",
        (CUENTA_COMPARTIDOS + "%", CUENTA_BASE + "%", f"{int(anio)}-12-31")).fetchone()[0]
