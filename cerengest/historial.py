"""Historial de cambios: quién cambió qué, cuándo y de qué valor a cuál (P2).

Lo escriben los disparadores de la sincronización (cambios hechos en este equipo) y la recepción de cambios de
otros equipos, en `sync_historial`, que no se puede modificar ni borrar. Es local: cada equipo lo rehace desde los
diarios. No guarda las contraseñas.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field

ETIQUETAS_OP = {"alta": "Alta", "cambio": "Cambio", "baja": "Baja"}
# Tablas que cuelgan de un expediente y se enseñan en su historial.
TABLAS_DEL_EXPEDIENTE = ("expediente_datos", "expediente_personas", "expediente_tecnicos", "usuario_expedientes")
# Columnas técnicas que no se enseñan como «campo cambiado».
_OCULTAS = {"id", "creado", "modificado"}


@dataclass
class Cambio:
    seq: int
    momento: str
    usuario: str | None
    nombre_usuario: str | None
    dispositivo: str | None
    tabla: str
    pk: str
    op: str
    campos: list[tuple[str, object, object]] = field(default_factory=list)   # (campo, antes, después)

    @property
    def hora_local(self) -> str:
        """«dd/mm/aaaa hh:mm» en la hora de este equipo (se guarda en UTC)."""
        from datetime import datetime

        try:
            return datetime.fromisoformat(self.momento).astimezone().strftime("%d/%m/%Y %H:%M")
        except ValueError:
            return self.momento


def _campos(op: str, antes: dict | None, despues: dict | None) -> list[tuple[str, object, object]]:
    antes, despues = antes or {}, despues or {}
    claves = list(dict.fromkeys([*antes, *despues]))
    salida = []
    for c in claves:
        if c in _OCULTAS:
            continue
        a, d = antes.get(c), despues.get(c)
        if op == "cambio" and a == d:
            continue
        if op != "cambio" and (a if op == "baja" else d) in (None, ""):
            continue
        salida.append((c, a, d))
    return salida


def _desde_filas(filas) -> list[Cambio]:
    cambios = []
    for f in filas:
        antes = json.loads(f["antes"]) if f["antes"] else None
        despues = json.loads(f["despues"]) if f["despues"] else None
        cambios.append(Cambio(f["seq"], f["momento"], f["usuario"], f["nombre_usuario"], f["dispositivo"],
                              f["tabla"], f["pk"], f["op"], _campos(f["op"], antes, despues)))
    return cambios


_SELECT = """SELECT h.*, u.nombre AS nombre_usuario FROM sync_historial h LEFT JOIN usuarios u ON u.id = h.usuario"""


def _pk(**valores) -> str:
    return json.dumps(dict(sorted(valores.items())), ensure_ascii=False, separators=(",", ":"))


def de_fila(con, tabla: str, id_fila: str, limite: int = 200) -> list[Cambio]:
    """Historial de una fila con clave `id` (cliente, presupuesto, operación…), lo más reciente primero."""
    return _desde_filas(con.execute(_SELECT + " WHERE h.tabla = ? AND h.pk = ? ORDER BY h.seq DESC LIMIT ?",
                                    (tabla, _pk(id=id_fila), limite)).fetchall())


def de_expediente(con, id_expediente: str, limite: int = 300) -> list[Cambio]:
    """El expediente y lo que cuelga de él (ficha de datos, promotores, técnicos, accesos)."""
    marcas = ", ".join("?" for _ in TABLAS_DEL_EXPEDIENTE)
    return _desde_filas(con.execute(
        _SELECT + f""" WHERE (h.tabla = 'expedientes' AND h.pk = ?)
                       OR (h.tabla IN ({marcas})
                           AND json_extract(coalesce(h.despues, h.antes), '$.expediente_id') = ?)
                       ORDER BY h.seq DESC LIMIT ?""",
        (_pk(id=id_expediente), *TABLAS_DEL_EXPEDIENTE, id_expediente, limite)).fetchall())


def actividad(con, *, usuario: str | None = None, desde: str | None = None, hasta: str | None = None,
              tabla: str | None = None, limite: int = 500) -> list[Cambio]:
    """Todos los cambios con filtros (fechas AAAA-MM-DD, ambas incluidas)."""
    sql, params = _SELECT + " WHERE 1 = 1", []
    if usuario:
        sql += " AND h.usuario = ?"
        params.append(usuario)
    if desde:
        sql += " AND h.momento >= ?"
        params.append(desde)
    if hasta:
        sql += " AND h.momento < date(?, '+1 day')"
        params.append(hasta)
    if tabla:
        sql += " AND h.tabla = ?"
        params.append(tabla)
    return _desde_filas(con.execute(sql + " ORDER BY h.seq DESC LIMIT ?", (*params, limite)).fetchall())


def tablas_con_cambios(con) -> list[str]:
    return [f[0] for f in con.execute("SELECT DISTINCT tabla FROM sync_historial ORDER BY tabla")]
