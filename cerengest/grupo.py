"""Pareja, familia o grupo (P25): una entidad sin NIF para organizarse.

Sirve para llevar las cuentas comunes de una pareja o de una familia, su presupuesto y sus proyectos (un viaje, una
reforma, una inversión), sin actividad económica ni obligaciones fiscales: aquí no sale ningún modelo de impuestos.

- **Miembros:** son bolsas de la clase «socio», con su porcentaje y su cuenta corriente (lo que ha puesto cada uno
  y lo que se le debe). Se dan de alta en Configuración → Plan de cuentas, como los socios de una comunidad.
- **Lo común:** los gastos e ingresos del grupo pasan por la cuenta 550, como lo personal en la entidad de una
  persona (`economia`). Un gasto lo puede pagar el banco común o un miembro de su bolsillo.
- **Sin NIF:** para vincular el grupo con la entidad de cada miembro hace falta algo que haga de NIF en la clave del
  vínculo: el **identificador del grupo**, que se crea al hacer la entidad y viaja con ella.
"""

from __future__ import annotations

import secrets

from . import operaciones as op
from .bd import transaccion

TIPO = op.TIPO_GRUPO
IDENTIFICADOR = "identificador_grupo"      # en `metadatos`, sincronizado
PREFIJO = "G-"
_ALFABETO = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"      # sin 0/O ni 1/I: se lee y se teclea
CUENTA_COMUN = "550"
BOLSA_COMUN = "personal"


def es_grupo(con) -> bool:
    return op.es_grupo(con)


def identificador(con) -> str | None:
    fila = con.execute("SELECT valor FROM metadatos WHERE clave = ?", (IDENTIFICADOR,)).fetchone()
    return fila[0] if fila else None


def es_identificador(texto: str | None) -> bool:
    """¿Es un identificador de grupo («G-» y diez letras y números), y no un NIF?"""
    t = (texto or "").strip().upper()
    return t.startswith(PREFIJO) and len(t) == len(PREFIJO) + 10 and not set(t[len(PREFIJO):]) - set(_ALFABETO)


def preparar(con) -> None:
    """Cuentas, bolsas y categorías de partida de un grupo, y su identificador. Se puede repetir: no duplica nada ni
    pisa un nombre cambiado ni el identificador."""
    with transaccion(con):
        con.execute("INSERT OR IGNORE INTO cuentas (codigo, nombre, tipo) VALUES (?, ?, ?)",
                    (CUENTA_COMUN, "Lo común: gastos e ingresos del grupo", "patrimonio"))
        con.execute("INSERT OR IGNORE INTO bolsas (codigo, nombre, clase, cuentas, orden) VALUES (?, ?, ?, ?, ?)",
                    (BOLSA_COMUN, "Lo común", "titular", CUENTA_COMUN, 55))
        con.execute("UPDATE bolsas SET nombre = 'Patrimonio común' WHERE codigo = 'fondo'"
                    " AND nombre = 'Fondo de la comunidad y resultados'")
        if identificador(con) is None:
            codigo = "".join(secrets.choice(_ALFABETO) for _ in range(10))
            con.execute("INSERT INTO metadatos (clave, valor) VALUES (?, ?)", (IDENTIFICADOR, PREFIJO + codigo))
    from . import economia, inversiones

    economia.sembrar(con)
    inversiones.preparar(con)
