"""P22: la entrada para Claude.

Una persona le pide algo a Claude con sus palabras («apunta la visita de hoy a la obra de…») y CerenGEST lo recibe
como una **propuesta** que esa persona revisa y confirma en pantalla. Claude prepara; la persona decide.

Reglas (las de `docs/plan/P22_entrada_claude.md`):

- Todo lo que escribe Claude va a `claude_propuestas` y no cambia nada del estudio. Confirmar es cosa de una persona,
  en pantalla, con la función de siempre y con sus permisos: aquí no hay ninguna herramienta que confirme.
- La entrada es de este equipo y está **apagada de partida**. La enciende un socio en «Este equipo»; lo que proponga
  Claude consta como pedido por él. La clave con la que llama el puente está en el almacén de credenciales de
  Windows (nunca en la base ni en la configuración de Claude); en la base solo queda su huella.
- Lo que Claude puede leer es poco y está tasado, y cada lectura queda anotada en `claude_lecturas`.
- La lista de herramientas es cerrada (`claude_herramientas.HERRAMIENTAS`): nada de facturas, contabilidad,
  impuestos, usuarios, claves, copias, sincronización, configuración ni borrados.
"""

from __future__ import annotations

import hashlib
import json
import secrets

from . import usuarios as us
from .bd import ahora, transaccion
from .terceros import DatoInvalido

SERVICIO_CLAVE = "CerenGEST"            # almacén de credenciales de Windows
# Con «:» para que no coincidan nunca con el identificador de una entidad (las claves de las entidades van por id).
NOMBRE_CLAVE = "claude:entrada"         # la clave con la que el puente llama al programa
NOMBRE_EQUIPO = "claude:equipo"         # identificador de este equipo (no es secreto, pero no viaja con la base)
META = "claude_entrada"                 # en metadatos; es de este equipo: no se sincroniza
CABECERA = "X-CerenGEST-Clave"

AVISO = ("Al encenderla, Claude (la aplicación de escritorio o Claude Code de este ordenador) podrá leer el código, "
         "el título y el nombre del cliente de tus expedientes abiertos, los tipos de trabajo de las horas y los "
         "hitos por facturar del expediente que le nombres, y dejar propuestas que tú confirmas en pantalla. "
         "Lo que le dictes y lo que lea sale de este ordenador: va al servicio de Claude. No puede confirmar nada "
         "ni tocar facturas, contabilidad, impuestos, usuarios, claves, copias ni configuración. Lo que proponga "
         "constará como pedido por ti.")


class EntradaApagada(Exception):
    """La entrada no está encendida en este equipo (o quien la encendió ya no puede usarla)."""


class HerramientaDesconocida(Exception):
    """Se ha pedido algo que no está en la lista cerrada de herramientas."""


# --- La clave y el identificador de este equipo (almacén de credenciales de Windows) -----------------------------------

def _leer(nombre: str) -> str | None:
    import keyring

    return keyring.get_password(SERVICIO_CLAVE, nombre)


def _guardar(nombre: str, valor: str) -> None:
    import keyring

    keyring.set_password(SERVICIO_CLAVE, nombre, valor)


def clave_del_equipo() -> str | None:
    """La clave de la entrada en este equipo. La lee también el puente (`claude_puente`)."""
    return _leer(NOMBRE_CLAVE)


def id_equipo() -> str | None:
    return _leer(NOMBRE_EQUIPO)


def _huella(clave: str) -> str:
    return hashlib.sha256(clave.encode("utf-8")).hexdigest()


# --- Encendida o apagada ------------------------------------------------------------------------------------------------

def _meta(con) -> dict:
    fila = con.execute("SELECT valor FROM metadatos WHERE clave = ?", (META,)).fetchone()
    try:
        datos = json.loads(fila[0]) if fila else {}
    except ValueError:
        return {}
    return datos if isinstance(datos, dict) else {}


def estado(con) -> dict:
    """Cómo está la entrada en este equipo. Solo lee.

    Está encendida si un socio la encendió aquí (la huella guardada es la de la clave de este equipo: una base
    copiada a otro ordenador llega apagada) y ese socio sigue pudiendo usarla."""
    datos = _meta(con)
    usuario, huella = datos.get("usuario"), datos.get("huella")
    clave = clave_del_equipo() if huella else None
    encendida = bool(usuario and clave and secrets.compare_digest(_huella(clave), huella) and id_equipo()
                     and puede_usarla(con, usuario))
    fila = us.obtener(con, usuario) if usuario else None
    return {"encendida": encendida, "usuario": usuario if encendida else None,
            "nombre": fila["nombre"] if fila and encendida else None, "desde": datos.get("desde") if encendida else None,
            # Encendida en su día, pero ya no vale: otra clave en este equipo, base traída de otro o socio de baja.
            "caducada": bool(usuario) and not encendida}


def puede_usarla(con, usuario: str | None) -> bool:
    """Primera versión (decisión de David, 23/11/2026): solo socios, con el módulo «Claude» en edición."""
    return us.es_socio(con, usuario) and us.puede(con, usuario, "claude", 2)


def encender(con, usuario: str | None) -> None:
    """La enciende `usuario` en este equipo: desde ahora, lo que proponga Claude consta como pedido por él."""
    if not puede_usarla(con, usuario):
        raise DatoInvalido("La entrada para Claude solo la puede encender un socio.")
    clave = clave_del_equipo()
    if not clave:
        clave = secrets.token_urlsafe(32)
        _guardar(NOMBRE_CLAVE, clave)
    if not id_equipo():
        _guardar(NOMBRE_EQUIPO, secrets.token_hex(8))
    _fijar(con, {"usuario": usuario, "desde": ahora(), "huella": _huella(clave)})


def apagar(con) -> None:
    with transaccion(con):
        con.execute("DELETE FROM metadatos WHERE clave = ?", (META,))


def cambiar_clave(con, usuario: str | None) -> None:
    """Clave nueva para este equipo (la anterior deja de valer al momento). El puente la lee solo del almacén."""
    if not estado(con)["encendida"]:
        raise DatoInvalido("La entrada para Claude está apagada: no hay clave que cambiar.")
    if not puede_usarla(con, usuario):
        raise DatoInvalido("La clave de la entrada para Claude solo la puede cambiar un socio.")
    clave = secrets.token_urlsafe(32)
    _guardar(NOMBRE_CLAVE, clave)
    _fijar(con, {**_meta(con), "huella": _huella(clave)})


def _fijar(con, datos: dict) -> None:
    with transaccion(con):
        con.execute("INSERT INTO metadatos (clave, valor) VALUES (?, ?)"
                    " ON CONFLICT(clave) DO UPDATE SET valor = excluded.valor",
                    (META, json.dumps(datos, ensure_ascii=False)))


def clave_valida(con, recibida: str | None) -> bool:
    """La clave que trae una llamada es la de este equipo (y la entrada está encendida)."""
    clave = clave_del_equipo()
    return bool(recibida and clave and estado(con)["encendida"]
                and secrets.compare_digest(clave.encode("utf-8"), recibida.encode("utf-8")))


# --- Llamadas -----------------------------------------------------------------------------------------------------------

def llamar(con, herramienta: str, argumentos: dict | None, **entorno) -> dict:
    """Atiende una llamada del puente: una de las herramientas de la lista cerrada, a nombre de quien encendió la
    entrada. Lanza `EntradaApagada`, `HerramientaDesconocida` o `DatoInvalido` (con un mensaje para Claude)."""
    e = estado(con)
    if not e["encendida"]:
        raise EntradaApagada()
    funcion = _HERRAMIENTAS.get(herramienta)
    if funcion is None:
        raise HerramientaDesconocida(herramienta)
    if not isinstance(argumentos, dict):
        raise DatoInvalido("Los datos de la llamada no se entienden.")
    return funcion(con, e["usuario"], argumentos, **entorno)


# nombre de la herramienta → función(con, usuario, argumentos, **entorno) → dict. Se rellena más abajo.
_HERRAMIENTAS: dict = {}
