"""Posibles clientes y acciones comerciales (P19, tarea 2).

- **Estado comercial** de un cliente: «posible» (marcado a mano al darlo de alta sin expediente), «cliente» (con
  algún encargo en curso ese año, la regla de «clientes activos» de P7) o «antiguo» (con expedientes, pero ninguno en
  curso ese año). Al crear un expediente para un posible, pasa a cliente por la regla de siempre (`es_cliente`).
- **Acción comercial** = anotación de la agenda de clase llamada, reunión o visita ligada al cliente
  (`agenda_eventos.tercero_id`). En la ficha del cliente: las hechas y la próxima.
"""

from __future__ import annotations

from datetime import date

from . import terceros as ter
from .bd import ahora, transaccion
from .terceros import DatoInvalido

ESTADOS = {"posible": "Posible cliente", "cliente": "Cliente", "antiguo": "Antiguo cliente"}
CLASES_ACCION = ("llamada", "reunion", "visita")


def estado(con, id_tercero: str, anio: int | None = None) -> str | None:
    """«posible», «cliente», «antiguo» o None (no es un contacto comercial: un proveedor, por ejemplo)."""
    anio = anio or date.today().year
    t = con.execute("SELECT posible_cliente, es_cliente FROM terceros WHERE id = ?", (id_tercero,)).fetchone()
    if t is None:
        return None
    tiene = con.execute("SELECT 1 FROM expedientes WHERE cliente_id = ? LIMIT 1", (id_tercero,)).fetchone()
    if tiene:
        return "cliente" if id_tercero in {x["id"] for x in ter.clientes_activos(con, anio)} else "antiguo"
    if t["posible_cliente"]:
        return "posible"
    return "antiguo" if t["es_cliente"] else None


def posibles(con) -> list:
    """Los posibles clientes que aún no tienen ningún expediente."""
    return con.execute(
        """SELECT * FROM terceros t WHERE t.posible_cliente = 1 AND t.baja = 0
           AND NOT EXISTS (SELECT 1 FROM expedientes e WHERE e.cliente_id = t.id)
           ORDER BY t.nombre COLLATE NOCASE""").fetchall()


def marcar_posible(con, id_tercero: str, posible: bool) -> None:
    with transaccion(con):
        if con.execute("UPDATE terceros SET posible_cliente = ?, modificado = ? WHERE id = ?",
                       (int(posible), ahora(), id_tercero)).rowcount == 0:
            raise DatoInvalido("No existe ese cliente.")


def acciones(con, id_tercero: str, usuario: str | None, hoy: date | None = None) -> dict:
    """Llamadas, reuniones y visitas de la agenda ligadas al cliente, con lo que ve `usuario`: las hechas (o ya
    pasadas) de la más reciente a la más antigua y la próxima pendiente."""
    from . import agenda

    hoy = hoy or date.today()
    ctx = agenda.contexto(con, usuario, hoy)
    marcas = ", ".join("?" for _ in CLASES_ACCION)
    filas = [f for f in con.execute(
        f"""SELECT a.*, e.codigo FROM agenda_eventos a LEFT JOIN expedientes e ON e.id = a.expediente_id
            WHERE a.tercero_id = ? AND a.estado <> 'anulada' AND a.clase IN ({marcas})
            ORDER BY a.fecha DESC, a.hora_inicio DESC""", (id_tercero, *CLASES_ACCION)).fetchall()
        if agenda.puede_ver_anotacion(con, f, ctx)]
    hechas = [f for f in filas if f["estado"] == "hecha" or f["fecha"] < hoy.isoformat()]
    pendientes = sorted((f for f in filas if f not in hechas), key=lambda f: (f["fecha"], f["hora_inicio"] or ""))
    return {"hechas": hechas, "proxima": pendientes[0] if pendientes else None,
            "pendientes": pendientes}
