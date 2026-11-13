"""Utilidades comunes de base de datos."""

from __future__ import annotations

import uuid
from contextlib import contextmanager
from datetime import datetime, timezone


def nuevo_id() -> str:
    """Identificador único ordenado por tiempo (UUIDv7).

    Permite que varios equipos creen registros sin conexión sin chocar.
    """
    return str(uuid.uuid7())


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
