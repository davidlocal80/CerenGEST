"""Plan de cuentas por bloques (P7, tarea 3): bancos y caja, socios y el resto de cuentas en uso por grupos.

Las subcuentas cuelgan de una cuenta de tres cifras del cuadro de cuentas del PGC de pymes (Real Decreto
1515/2007), que está en `referencias/pgc_pymes.csv`. El nombre de una cuenta se puede cambiar siempre; solo se
desactiva una cuenta sin movimientos (y una desactivada no admite asientos).

Una comunidad de bienes en estimación directa simplificada no está obligada a llevar el PGC: se sigue por
decisión propia y porque es lo que espera la asesoría.
"""

from __future__ import annotations

import csv
from functools import cache
from pathlib import Path

from .bd import transaccion
from .terceros import DatoInvalido

CSV_PGC = Path(__file__).parent / "referencias" / "pgc_pymes.csv"
GRUPOS = {"1": "Financiación básica", "2": "Activo no corriente", "3": "Existencias",
          "4": "Acreedores y deudores", "5": "Cuentas financieras", "6": "Compras y gastos",
          "7": "Ventas e ingresos"}
# Cuentas de los bloques propios (bancos y socios): no se repiten en «el resto».
PREFIJOS_BANCOS = ("570", "571", "572", "573", "574", "575")
PREFIJOS_SOCIOS = ("551", "557", "118")


@cache
def pgc() -> dict[str, dict]:
    """Cuadro de cuentas de tres cifras: código → {nombre, tipo}."""
    with CSV_PGC.open(encoding="utf-8", newline="") as f:
        return {fila["codigo"]: {"nombre": fila["nombre"], "tipo": fila["tipo"]}
                for fila in csv.DictReader(f, delimiter=";")}


def _movimientos(con) -> dict[str, tuple[int, int]]:
    return {f["cuenta"]: (f["n"], f["saldo"]) for f in con.execute(
        "SELECT cuenta, COUNT(*) AS n, SUM(debe_cent - haber_cent) AS saldo FROM apuntes GROUP BY cuenta")}


def cuentas_por_grupos(con) -> list[dict]:
    """El resto de cuentas (sin bancos ni socios), por grupos del 1 al 7, con sus movimientos y saldo."""
    mov = _movimientos(con)
    grupos = {g: {"grupo": g, "nombre": n, "cuentas": []} for g, n in GRUPOS.items()}
    for c in con.execute("SELECT codigo, nombre, tipo, activa FROM cuentas ORDER BY codigo"):
        codigo = c["codigo"]
        if codigo[0] not in grupos or codigo.startswith(PREFIJOS_BANCOS + PREFIJOS_SOCIOS):
            continue
        n, saldo = mov.get(codigo, (0, 0))
        grupos[codigo[0]]["cuentas"].append({**dict(c), "movimientos": n, "saldo": saldo,
                                             "pgc": pgc().get(codigo[:3], {}).get("nombre")})
    return [g for g in grupos.values() if g["cuentas"]]


def alta_subcuenta(con, padre: str, nombre: str) -> str:
    """Nueva subcuenta de una cuenta de tres cifras del PGC: la primera libre de cuatro cifras (y luego de cinco)."""
    padre = (padre or "").strip()
    nombre = (nombre or "").strip()
    if padre not in pgc():
        raise DatoInvalido("Elige una cuenta de tres cifras del plan de pymes.", campo="padre")
    if not nombre:
        raise DatoInvalido("Escribe el nombre de la subcuenta.", campo="nombre_subcuenta")
    usadas = {f[0] for f in con.execute("SELECT codigo FROM cuentas WHERE codigo LIKE ?", (padre + "%",))}
    # el tipo: el de la cuenta ya existente con ese código (CerenGEST ya lo usa así) o el del cuadro
    existente = con.execute("SELECT tipo FROM cuentas WHERE codigo = ?", (padre,)).fetchone()
    tipo = existente["tipo"] if existente else pgc()[padre]["tipo"]
    for sufijo in [str(n) for n in range(1, 10)] + [f"{n:02d}" for n in range(10, 100)]:
        codigo = padre + sufijo
        if codigo not in usadas and not any(u.startswith(codigo) for u in usadas):
            with transaccion(con):
                con.execute("INSERT INTO cuentas (codigo, nombre, tipo) VALUES (?, ?, ?)", (codigo, nombre, tipo))
            return codigo
    raise DatoInvalido(f"No caben más subcuentas de la {padre}.")


def renombrar(con, codigo: str, nombre: str) -> None:
    nombre = (nombre or "").strip()
    if not nombre:
        raise DatoInvalido(f"La cuenta {codigo} necesita un nombre.")
    with transaccion(con):
        if con.execute("UPDATE cuentas SET nombre = ? WHERE codigo = ?", (nombre, codigo)).rowcount == 0:
            raise DatoInvalido(f"La cuenta {codigo} no existe.")


def activar(con, codigo: str, activa: bool) -> None:
    """Desactivar solo se puede si la cuenta no tiene movimientos; activar, siempre."""
    fila = con.execute("SELECT activa FROM cuentas WHERE codigo = ?", (codigo,)).fetchone()
    if fila is None:
        raise DatoInvalido(f"La cuenta {codigo} no existe.")
    if bool(fila["activa"]) == bool(activa):
        return
    if not activa and con.execute("SELECT 1 FROM apuntes WHERE cuenta = ? LIMIT 1", (codigo,)).fetchone():
        raise DatoInvalido(f"La cuenta {codigo} tiene movimientos: no se puede desactivar.")
    with transaccion(con):
        con.execute("UPDATE cuentas SET activa = ? WHERE codigo = ?", (int(bool(activa)), codigo))


def guardar(con, cambios: dict[str, tuple[str, bool]]) -> None:
    """Nombres y «en uso» de varias cuentas a la vez: {código: (nombre, activa)}. Se para en el primer error."""
    actuales = {c["codigo"]: c for c in con.execute("SELECT codigo, nombre, activa FROM cuentas")}
    with transaccion(con):
        for codigo, (nombre, activa) in cambios.items():
            c = actuales.get(codigo)
            if c is None:
                raise DatoInvalido(f"La cuenta {codigo} no existe.")
            if nombre.strip() != c["nombre"]:
                renombrar(con, codigo, nombre)
            activar(con, codigo, activa)
