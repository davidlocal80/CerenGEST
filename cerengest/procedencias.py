"""Procedencia de los encargos como lista editable (P4, tarea 1).

`expedientes.procedencia` sigue siendo texto: guarda el **nombre** de la lista, así las estadísticas y los filtros
de presupuestos no cambian. La lista se edita en «Datos del estudio» (añadir, renombrar, dejar de ofrecer); al
renombrar, los expedientes que la tenían pasan al nombre nuevo.
"""

from __future__ import annotations

import re
import unicodedata

from .bd import ahora, transaccion
from .terceros import DatoInvalido

INICIALES = ["Cliente anterior", "Recomendación", "Web", "Colegio", "Otro estudio", "Administración", "Concurso",
             "Inmobiliaria", "Otro"]


def _plano(texto: str | None) -> str:
    t = unicodedata.normalize("NFKD", texto or "").encode("ascii", "ignore").decode()
    return " ".join(t.lower().split())


def codigo_de(nombre: str) -> str:
    """Código fijo a partir del nombre (el mismo en todos los equipos)."""
    return re.sub(r"[^A-Z0-9]+", "_", _plano(nombre).upper()).strip("_") or "OTRA"


def lista(con, todas: bool = False):
    sql = "SELECT * FROM procedencias" + ("" if todas else " WHERE activa = 1")
    return con.execute(sql + " ORDER BY orden, nombre").fetchall()


def buscar(con, nombre: str):
    """La procedencia con ese nombre, sin distinguir mayúsculas ni tildes."""
    objetivo = _plano(nombre)
    return next((p for p in lista(con, todas=True) if _plano(p["nombre"]) == objetivo), None)


def crear(con, nombre: str) -> str:
    """Añade una procedencia (o reactiva la que ya existe con ese nombre). Devuelve su nombre."""
    nombre = " ".join((nombre or "").split())
    if not nombre:
        raise DatoInvalido("Escribe la procedencia.", campo="procedencia")
    existente = buscar(con, nombre)
    with transaccion(con):
        if existente:
            con.execute("UPDATE procedencias SET activa = 1 WHERE codigo = ?", (existente["codigo"],))
            return existente["nombre"]
        orden = con.execute("SELECT COALESCE(MAX(orden), 0) + 10 FROM procedencias").fetchone()[0]
        codigo = codigo_de(nombre)
        while con.execute("SELECT 1 FROM procedencias WHERE codigo = ?", (codigo,)).fetchone():
            codigo += "_"
        con.execute("INSERT INTO procedencias (codigo, nombre, activa, orden) VALUES (?, ?, 1, ?)",
                    (codigo, nombre, orden))
    return nombre


def cambiar(con, codigo: str, *, nombre: str | None = None, activa: bool | None = None) -> None:
    fila = con.execute("SELECT * FROM procedencias WHERE codigo = ?", (codigo,)).fetchone()
    if fila is None:
        raise DatoInvalido("Esa procedencia no existe.")
    with transaccion(con):
        if nombre is not None:
            nombre = " ".join(nombre.split())
            if not nombre:
                raise DatoInvalido("El nombre no puede quedar vacío.", campo=f"proc_nombre:{codigo}")
            otra = buscar(con, nombre)
            if otra and otra["codigo"] != codigo:
                raise DatoInvalido(f"Ya existe la procedencia «{otra['nombre']}».", campo=f"proc_nombre:{codigo}")
            if nombre != fila["nombre"]:
                con.execute("UPDATE procedencias SET nombre = ? WHERE codigo = ?", (nombre, codigo))
                con.execute("UPDATE expedientes SET procedencia = ?, modificado = ? WHERE procedencia = ?",
                            (nombre, ahora(), fila["nombre"]))
        if activa is not None:
            con.execute("UPDATE procedencias SET activa = ? WHERE codigo = ?", (int(activa), codigo))


def resolver(con, elegida: str | None, otra: str | None) -> str | None:
    """Lo que llega del formulario: el desplegable o, si se escribe «Otra…», la nueva (que se añade a la lista)."""
    if (otra or "").strip():
        return crear(con, otra)
    if not (elegida or "").strip():
        return None
    p = buscar(con, elegida)
    if p is None:
        raise DatoInvalido("Elige la procedencia de la lista o escribe otra.", campo="procedencia")
    return p["nombre"]


def cambiar_de_expediente(con, id_expediente: str, elegida: str | None, otra: str | None = None) -> None:
    nombre = resolver(con, elegida, otra)
    with transaccion(con):
        con.execute("UPDATE expedientes SET procedencia = ?, modificado = ? WHERE id = ?",
                    (nombre, ahora(), id_expediente))


def migrar(con) -> None:
    """M37: lista de partida más los textos distintos que ya hubiera en los expedientes, sin duplicar por mayúsculas
    o tildes; cada expediente queda con el nombre de la lista."""
    for i, nombre in enumerate(INICIALES, start=1):
        con.execute("INSERT OR IGNORE INTO procedencias (codigo, nombre, activa, orden) VALUES (?, ?, 1, ?)",
                    (codigo_de(nombre), nombre, i * 10))
    por_plano = {_plano(n): n for (n,) in con.execute("SELECT nombre FROM procedencias")}
    orden = len(INICIALES) * 10
    for (texto,) in con.execute("SELECT DISTINCT procedencia FROM expedientes WHERE COALESCE(procedencia, '') <> ''"
                                " ORDER BY procedencia").fetchall():
        limpio = " ".join(texto.split())
        nombre = por_plano.get(_plano(limpio))
        if nombre is None:
            orden += 10
            nombre = limpio[:1].upper() + limpio[1:]
            con.execute("INSERT OR IGNORE INTO procedencias (codigo, nombre, activa, orden) VALUES (?, ?, 1, ?)",
                        (codigo_de(nombre), nombre, orden))
            por_plano[_plano(nombre)] = nombre
        if nombre != texto:
            con.execute("UPDATE expedientes SET procedencia = ? WHERE procedencia = ?", (nombre, texto))
