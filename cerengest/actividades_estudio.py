"""Varios epígrafes del IAE y códigos CNAE del estudio (P4, tarea 7).

Uno de cada clase es el **principal**. `metadatos.iae` sigue existiendo y vale siempre el IAE principal (lo usan los
modelos de la AEAT): se actualiza al cambiarlo.
"""

from __future__ import annotations

import uuid

from .bd import transaccion
from .terceros import DatoInvalido

CLASES = {"iae": "Epígrafe del IAE", "cnae": "Código CNAE"}
_ESPACIO = uuid.UUID("6f1d3c2a-6a51-4c39-9a7e-ce4e0a1b0c11")


def _id(clase: str, codigo: str) -> str:
    """Identificador fijo por clase y código (el mismo en todos los equipos)."""
    return str(uuid.uuid5(_ESPACIO, f"{clase}:{codigo}"))


def lista(con, clase: str | None = None):
    sql, params = "SELECT * FROM actividades_estudio", []
    if clase:
        sql += " WHERE clase = ?"
        params.append(clase)
    return con.execute(sql + " ORDER BY clase DESC, principal DESC, codigo", params).fetchall()


def _sincronizar_iae(con) -> None:
    fila = con.execute("SELECT codigo FROM actividades_estudio WHERE clase = 'iae' AND principal = 1").fetchone()
    con.execute("INSERT INTO metadatos (clave, valor) VALUES ('iae', ?)"
                " ON CONFLICT (clave) DO UPDATE SET valor = excluded.valor", (fila[0] if fila else "",))


def anadir(con, clase: str, codigo: str, descripcion: str | None = None, principal: bool = False) -> str:
    if clase not in CLASES:
        raise DatoInvalido("Clase de actividad no válida.")
    codigo = (codigo or "").strip()
    if not codigo:
        raise DatoInvalido("Escribe el código.", campo="codigo")
    id_a = _id(clase, codigo)
    with transaccion(con):
        if con.execute("SELECT 1 FROM actividades_estudio WHERE id = ?", (id_a,)).fetchone():
            raise DatoInvalido(f"Ya está el {CLASES[clase].lower()} {codigo}.", campo="codigo")
        sin_principal = not con.execute("SELECT 1 FROM actividades_estudio WHERE clase = ? AND principal = 1",
                                        (clase,)).fetchone()
        con.execute("INSERT INTO actividades_estudio (id, clase, codigo, descripcion, principal) VALUES (?, ?, ?, ?, 0)",
                    (id_a, clase, codigo, (descripcion or "").strip() or None))
        if principal or sin_principal:
            hacer_principal(con, id_a)
    return id_a


def hacer_principal(con, id_actividad: str) -> None:
    fila = con.execute("SELECT clase FROM actividades_estudio WHERE id = ?", (id_actividad,)).fetchone()
    if fila is None:
        raise DatoInvalido("Esa actividad no existe.")
    with transaccion(con):
        con.execute("UPDATE actividades_estudio SET principal = CASE WHEN id = ? THEN 1 ELSE 0 END WHERE clase = ?",
                    (id_actividad, fila[0]))
        if fila[0] == "iae":
            _sincronizar_iae(con)


def cambiar_descripcion(con, id_actividad: str, descripcion: str | None) -> None:
    with transaccion(con):
        con.execute("UPDATE actividades_estudio SET descripcion = ? WHERE id = ?",
                    ((descripcion or "").strip() or None, id_actividad))


def quitar(con, id_actividad: str) -> None:
    """Quita una actividad. Si era la principal, pasa a serlo otra de su clase (si queda alguna)."""
    fila = con.execute("SELECT * FROM actividades_estudio WHERE id = ?", (id_actividad,)).fetchone()
    if fila is None:
        return
    with transaccion(con):
        con.execute("DELETE FROM actividades_estudio WHERE id = ?", (id_actividad,))
        if fila["principal"]:
            otra = con.execute("SELECT id FROM actividades_estudio WHERE clase = ? ORDER BY codigo LIMIT 1",
                               (fila["clase"],)).fetchone()
            if otra:
                hacer_principal(con, otra[0])
            elif fila["clase"] == "iae":
                _sincronizar_iae(con)


def migrar(con) -> None:
    """M37: el IAE que ya hubiera en los datos del estudio pasa a ser el principal de la lista."""
    fila = con.execute("SELECT valor FROM metadatos WHERE clave = 'iae'").fetchone()
    if fila and (fila[0] or "").strip():
        codigo = fila[0].strip()
        con.execute("INSERT OR IGNORE INTO actividades_estudio (id, clase, codigo, descripcion, principal)"
                    " VALUES (?, 'iae', ?, NULL, 1)", (_id("iae", codigo), codigo))
