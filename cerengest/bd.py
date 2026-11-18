"""Utilidades comunes de base de datos."""

from __future__ import annotations

import uuid
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime, timezone

# Quién está trabajando ahora: lo fija la web en cada petición y los guiones de línea de órdenes («sistema»).
# Las funciones que anotan autoría usan `usuario_id or usuario_actual.get()`.
usuario_actual: ContextVar[str | None] = ContextVar("usuario_actual", default=None)


def fijar_usuario(con, usuario: str | None) -> None:
    """Fija el usuario actual y el que anotará el historial de cambios (`sync_control.usuario`)."""
    usuario_actual.set(usuario)
    try:
        actual = con.execute("SELECT usuario FROM sync_control WHERE id = 1").fetchone()
    except Exception:       # base anterior a M31
        return
    if actual is not None and actual[0] != usuario:
        con.execute("UPDATE sync_control SET usuario = ? WHERE id = 1", (usuario,))


@contextmanager
def trabajando_como(con, usuario: str | None):
    """Bloque de trabajo de un usuario (guiones, migraciones). Al salir, deja el anterior."""
    anterior = usuario_actual.get()
    fijar_usuario(con, usuario)
    try:
        yield
    finally:
        fijar_usuario(con, anterior)


def nuevo_id() -> str:
    """Identificador único ordenado por tiempo (UUIDv7).

    Permite que varios equipos creen registros sin conexión sin chocar.
    """
    return str(uuid.uuid7())


# Espacio de nombres propio de los identificadores fijos (no cambiar nunca: cambiaría todos los ids).
_ESPACIO_IDS = uuid.UUID("6c1f3e4a-9b2d-5e7f-8a10-c3e9b5d2a7f4")


def id_fijo(*partes) -> str:
    """Identificador determinista para los datos iniciales (migraciones y configuración inicial).

    Todos los equipos crean las mismas filas con el mismo id: al sincronizar no se duplican.
    """
    return str(uuid.uuid5(_ESPACIO_IDS, "\x1f".join("" if p is None else str(p) for p in partes)))


def ahora() -> str:
    """Fecha y hora actual en UTC, formato ISO."""
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@contextmanager
def transaccion(con):
    """Agrupa varias escrituras: o se guardan todas o ninguna.

    Las conexiones se abren en modo autocommit (isolation_level=None) para que
    las transacciones sean siempre explícitas. Admite anidar: solo la más
    externa confirma o deshace.
    """
    if con.in_transaction:
        yield con
        return
    con.execute("BEGIN IMMEDIATE")
    try:
        yield con
    except BaseException:
        con.execute("ROLLBACK")
        raise
    else:
        con.execute("COMMIT")
