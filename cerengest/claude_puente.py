"""P22: el puente entre Claude y el CerenGEST abierto en este equipo.

Claude (la aplicación de escritorio o Claude Code) arranca este programa y le habla por la entrada y la salida
estándar con el protocolo MCP: mensajes JSON-RPC en UTF-8, uno por línea. El puente no abre la base ni sabe nada del
estudio. Enseña a Claude la lista cerrada de herramientas (`claude_herramientas`) y, por cada una que Claude usa,
llama al CerenGEST abierto en 127.0.0.1 con la clave de este equipo, que lee del almacén de credenciales de Windows
(no está en la configuración de Claude ni en ningún archivo), y le devuelve la respuesta.

    python -m cerengest.claude_puente [--puerto 8765]        instalado:  CerenGEST.exe --claude [--puerto 8765]

Sin librerías: del protocolo solo hace falta el saludo, la lista de herramientas y la llamada a una herramienta.
Por la salida estándar no sale nada que no sea un mensaje del protocolo.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.request

from . import __version__
from . import claude_herramientas as ch

# Versiones del protocolo que entiende. Se contesta con la que pide Claude si es una de estas; si no, con la primera.
VERSIONES = ("2025-06-18", "2025-03-26", "2024-11-05")
PUERTO = 8765                       # el de CerenGEST si no se arranca con otro
ESPERA = 30                         # segundos que se espera a CerenGEST

NO_ENCENDIDA = ("La entrada para Claude no está encendida en este equipo. La enciende un socio en CerenGEST: "
                "Configuración → Este equipo → Entrada para Claude.")
NO_ABIERTO = ("CerenGEST no está abierto en este equipo (se le busca en el puerto {puerto}). Hay que abrirlo y volver "
              "a pedirlo.")
APAGADA = ("CerenGEST está abierto, pero su entrada para Claude está apagada (o la entidad abierta no es la que la "
           "tiene encendida). Se enciende en Configuración → Este equipo → Entrada para Claude.")
CLAVE_MALA = ("CerenGEST no ha aceptado la clave de este equipo. Hay que apagar y volver a encender la entrada para "
              "Claude en Configuración → Este equipo.")


def orden(puerto: int = PUERTO) -> list[str]:
    """Con qué orden arranca Claude este puente en este equipo (la enseña la ayuda): el programa instalado con
    «--claude» o, en desarrollo, el módulo con el Python del entorno."""
    instalado = getattr(sys, "frozen", False)
    partes = [sys.executable, "--claude"] if instalado else [sys.executable, "-m", "cerengest.claude_puente"]
    return partes + (["--puerto", str(puerto)] if puerto != PUERTO else [])


def clave_del_equipo() -> str | None:
    import keyring

    return keyring.get_password(ch.SERVICIO_CLAVE, ch.NOMBRE_CLAVE)


def enviar_a_cerengest(herramienta: str, argumentos: dict, clave: str, puerto: int) -> tuple[int, bytes]:
    """Un POST a la entrada del CerenGEST de este equipo. Devuelve (código, cuerpo); 0 si no hay nadie escuchando."""
    peticion = urllib.request.Request(
        f"http://127.0.0.1:{puerto}/api/claude/{herramienta}", data=json.dumps(argumentos).encode("utf-8"),
        headers={"Content-Type": "application/json", ch.CABECERA: clave}, method="POST")
    # Sin intermediarios (los ajustes de proxy del equipo no valen para 127.0.0.1) y sin seguir redirecciones.
    abridor = urllib.request.build_opener(urllib.request.ProxyHandler({}), _SinRedirecciones)
    try:
        with abridor.open(peticion, timeout=ESPERA) as respuesta:
            return respuesta.status, respuesta.read()
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read()
    except (urllib.error.URLError, OSError):
        return 0, b""


class _SinRedirecciones(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *_args, **_kwargs):
        return None


class Puente:
    """Atiende los mensajes de Claude. `enviar` y `clave` se pueden sustituir (las pruebas no usan la red)."""

    def __init__(self, puerto: int = PUERTO, enviar=enviar_a_cerengest, clave=clave_del_equipo) -> None:
        self.puerto, self.enviar, self.clave = puerto, enviar, clave

    # --- Protocolo ---
    def atender(self, linea: bytes | str) -> dict | list | None:
        """La respuesta a una línea recibida, o None si no lleva respuesta (un aviso)."""
        try:
            mensaje = json.loads(linea)
        except ValueError:
            return _error(None, -32700, "No es un mensaje JSON.")
        if isinstance(mensaje, list):           # varios mensajes juntos (versiones antiguas del protocolo)
            respuestas = [r for r in (self._uno(m) for m in mensaje) if r is not None]
            return respuestas or None
        return self._uno(mensaje)

    def _uno(self, mensaje) -> dict | None:
        if not isinstance(mensaje, dict) or mensaje.get("jsonrpc") != "2.0" or not isinstance(mensaje.get("method"), str):
            if isinstance(mensaje, dict) and "method" not in mensaje and ("result" in mensaje or "error" in mensaje):
                return None                     # la respuesta a algo que este programa no ha preguntado
            return _error(mensaje.get("id") if isinstance(mensaje, dict) else None, -32600, "Mensaje no válido.")
        if "id" not in mensaje:
            return None                         # un aviso («notifications/initialized», «notifications/cancelled»…)
        id_, metodo, parametros = mensaje["id"], mensaje["method"], mensaje.get("params") or {}
        if not isinstance(parametros, dict):
            return _error(id_, -32602, "Parámetros no válidos.")
        if metodo == "initialize":
            pedida = parametros.get("protocolVersion")
            return _resultado(id_, {
                "protocolVersion": pedida if pedida in VERSIONES else VERSIONES[0],
                "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": {"name": "cerengest", "title": "CerenGEST", "version": __version__},
                "instructions": ch.INSTRUCCIONES})
        if metodo == "ping":
            return _resultado(id_, {})
        if metodo == "tools/list":
            return _resultado(id_, {"tools": ch.HERRAMIENTAS})
        if metodo == "tools/call":
            nombre, argumentos = parametros.get("name"), parametros.get("arguments") or {}
            if nombre not in ch.NOMBRES:
                return _error(id_, -32602, f"Herramienta desconocida: {nombre}")
            if not isinstance(argumentos, dict):
                return _error(id_, -32602, "Los argumentos tienen que ser un objeto.")
            texto, fallo = self.llamar(nombre, argumentos)
            return _resultado(id_, {"content": [{"type": "text", "text": texto}], "isError": fallo})
        return _error(id_, -32601, f"Este programa no atiende «{metodo}».")

    # --- La llamada a CerenGEST ---
    def llamar(self, herramienta: str, argumentos: dict) -> tuple[str, bool]:
        """(texto para Claude, si es un error)."""
        clave = self.clave()
        if not clave:
            return NO_ENCENDIDA, True
        codigo, cuerpo = self.enviar(herramienta, argumentos, clave, self.puerto)
        if codigo == 0:
            return NO_ABIERTO.format(puerto=self.puerto), True
        if codigo == 404:
            return APAGADA, True
        if codigo == 401:
            return CLAVE_MALA, True
        try:
            datos = json.loads(cuerpo)
        except ValueError:
            datos = None
        if codigo == 200 and isinstance(datos, dict):
            return json.dumps(datos, ensure_ascii=False, indent=1), False
        if isinstance(datos, dict) and isinstance(datos.get("error"), str):
            return datos["error"], True         # lo que CerenGEST no admite, dicho en llano
        return f"CerenGEST ha contestado algo que no se esperaba (código {codigo}).", True


def _resultado(id_, resultado: dict) -> dict:
    return {"jsonrpc": "2.0", "id": id_, "result": resultado}


def _error(id_, codigo: int, mensaje: str) -> dict:
    return {"jsonrpc": "2.0", "id": id_, "error": {"code": codigo, "message": mensaje}}


# --- Entrada y salida estándar ----------------------------------------------------------------------------------------

def _estandar(numero: int):
    """La entrada (0) o la salida (1) estándar en binario. El programa instalado no tiene consola y Python no le
    abre `sys.stdin` ni `sys.stdout`, aunque Claude sí le ha pasado los dos conductos: se abren a mano."""
    flujo = getattr(sys.stdin if numero == 0 else sys.stdout, "buffer", None)
    if flujo is not None:
        return flujo
    modo = "rb" if numero == 0 else "wb"
    try:
        return os.fdopen(numero, modo)
    except OSError:
        import ctypes
        import msvcrt

        manejador = ctypes.windll.kernel32.GetStdHandle(-10 - numero)      # STD_INPUT_HANDLE, STD_OUTPUT_HANDLE
        return os.fdopen(msvcrt.open_osfhandle(manejador, os.O_RDONLY if numero == 0 else 0), modo)


def servir(puente: Puente, entrada, salida) -> None:
    """Lee mensajes de `entrada` (uno por línea) hasta que se cierra y escribe las respuestas en `salida`."""
    for linea in iter(entrada.readline, b""):
        if not linea.strip():
            continue
        respuesta = puente.atender(linea)
        if respuesta is not None:
            # Una línea por mensaje: `json.dumps` no deja saltos de línea dentro.
            salida.write(json.dumps(respuesta, ensure_ascii=False, separators=(",", ":")).encode("utf-8") + b"\n")
            salida.flush()


def principal(argumentos: list[str] | None = None, entrada=None, salida=None) -> int:
    p = argparse.ArgumentParser(prog="python -m cerengest.claude_puente",
                                description="Puente entre Claude y el CerenGEST abierto en este equipo")
    p.add_argument("--claude", action="store_true", help=argparse.SUPPRESS)      # así lo llama CerenGEST.exe
    p.add_argument("--puerto", type=int, default=PUERTO, help="puerto de CerenGEST en este equipo")
    args = p.parse_args(argumentos)
    try:
        servir(Puente(args.puerto), entrada or _estandar(0), salida or _estandar(1))
    except (KeyboardInterrupt, BrokenPipeError):
        pass
    return 0


if __name__ == "__main__":
    sys.exit(principal())
