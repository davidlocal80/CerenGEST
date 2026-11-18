"""Códigos repetidos tras sincronizar y cambios cruzados (P6 · A5.4–A5.5).

- **Códigos repetidos**: dos equipos sin conexión pueden crear el mismo expediente (E26_042), el mismo código de
  cliente o la misma proforma. No se pierde ninguno: se enseñan los dos registros y una persona renumera uno con el
  siguiente código libre.
- **Cambios cruzados**: dos personas cambiaron el mismo campo sin verse; gana el más reciente y este equipo guarda
  aviso del valor que tenía (`sync_avisos`, clase «cruzado»). Desde la pantalla se puede reponer, que es un cambio
  nuevo como cualquier otro.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass

from . import sync_mapa as mapa
from .bd import ahora, transaccion
from .terceros import DatoInvalido


@dataclass(frozen=True)
class Clase:
    tabla: str
    columna: str           # la del código
    texto: str             # la que lo describe
    nombre: str            # para la pantalla


CLASES = {
    "expedientes": Clase("expedientes", "codigo", "titulo", "Expedientes"),
    "terceros": Clase("terceros", "codigo", "nombre", "Clientes y proveedores"),
    "proformas": Clase("proformas", "numero", "concepto", "Proformas"),
}


def repetidos(con) -> list[dict]:
    """Cada código repetido con sus registros: [{clase, codigo, filas: [{id, codigo, texto, creado}]}]."""
    resultado = []
    for clave, c in CLASES.items():
        for (codigo,) in con.execute(f"SELECT {c.columna} FROM {c.tabla} WHERE {c.columna} IS NOT NULL"
                                     f" GROUP BY {c.columna} HAVING count(*) > 1 ORDER BY {c.columna}").fetchall():
            filas = con.execute(f"SELECT id, {c.columna} AS codigo, {c.texto} AS texto, creado FROM {c.tabla}"
                                f" WHERE {c.columna} = ? ORDER BY creado, id", (codigo,)).fetchall()
            resultado.append({"clase": clave, "nombre": c.nombre, "codigo": codigo, "filas": [dict(f) for f in filas]})
    return resultado


def _siguiente(con, c: Clase, codigo: str) -> str:
    """El siguiente código libre con el mismo prefijo (E26_043, C_0128, P26_007…)."""
    m = re.fullmatch(r"(.*?)(\d+)", codigo)
    if not m:
        n = 2
        while con.execute(f"SELECT 1 FROM {c.tabla} WHERE {c.columna} = ?", (f"{codigo}_{n}",)).fetchone():
            n += 1
        return f"{codigo}_{n}"
    prefijo, cifras = m[1], len(m[2])
    valores = [str(v) for (v,) in con.execute(f"SELECT {c.columna} FROM {c.tabla} WHERE {c.columna} IS NOT NULL")]
    numeros = [int(v[len(prefijo):]) for v in valores if v.startswith(prefijo) and v[len(prefijo):].isdigit()]
    return f"{prefijo}{max(numeros, default=0) + 1:0{cifras}d}"


def renumerar(con, clase: str, id_fila: str) -> str:
    """Da al registro el siguiente código libre. Solo si su código está repetido. Devuelve el nuevo."""
    c = CLASES.get(clase)
    if c is None:
        raise DatoInvalido("Clase de código desconocida.")
    fila = con.execute(f"SELECT {c.columna} FROM {c.tabla} WHERE id = ?", (id_fila,)).fetchone()
    if not fila:
        raise DatoInvalido("No existe ese registro.")
    codigo = fila[0]
    if con.execute(f"SELECT count(*) FROM {c.tabla} WHERE {c.columna} = ?", (codigo,)).fetchone()[0] < 2:
        raise DatoInvalido(f"El código {codigo} ya no está repetido.")
    nuevo = _siguiente(con, c, codigo)
    columnas = {f[1] for f in con.execute(f"PRAGMA table_info({c.tabla})")}
    extra = ", modificado = ?" if "modificado" in columnas else ""
    with transaccion(con):
        con.execute(f"UPDATE {c.tabla} SET {c.columna} = ?{extra} WHERE id = ?",
                    (nuevo, *([ahora()] if extra else []), id_fila))
    return nuevo


# --- Cambios cruzados ---------------------------------------------------------------------------------

# No se repone desde aquí lo contable: se corrige con una operación (lo que se apunta no se pisa).
_SIN_REPONER = ("contabilidad", "impuestos")


def se_puede_reponer(aviso) -> bool:
    try:
        return mapa.sitio(aviso["tabla"]).modulo not in _SIN_REPONER
    except mapa.SinCompartimento:
        return False


def reponer(con, id_aviso: int) -> None:
    """Vuelve a poner el valor que tenía este equipo (es un cambio nuevo: se sincroniza y gana) y da el aviso por
    revisado."""
    aviso = con.execute("SELECT * FROM sync_avisos WHERE id = ? AND clase = 'cruzado' AND revisado IS NULL",
                        (id_aviso,)).fetchone()
    if not aviso:
        raise DatoInvalido("Ese aviso ya no está pendiente.")
    if not se_puede_reponer(aviso):
        raise DatoInvalido("Esto es de la contabilidad: corrígelo con una operación, no reponiendo el valor.")
    tabla, campo = aviso["tabla"], aviso["campo"]
    columnas = {f[1] for f in con.execute(f"PRAGMA table_info({tabla})")}
    pk = json.loads(aviso["pk"])
    if campo not in columnas or not set(pk) <= columnas:
        raise DatoInvalido("Ese registro ya no se puede cambiar desde aquí.")
    where = " AND ".join(f"{c} = ?" for c in pk)
    with transaccion(con):
        cur = con.execute(f"UPDATE {tabla} SET {campo} = ? WHERE {where}",
                          (json.loads(aviso["valor_aqui"]), *pk.values()))
        if not cur.rowcount:
            raise DatoInvalido("Ese registro ya no existe (otro equipo lo ha borrado).")
        con.execute("UPDATE sync_avisos SET revisado = ? WHERE id = ?", (ahora(), id_aviso))
