"""Arranque: python -m cerengest.web [--entidad ceren] [--puerto 8765] [--sin-navegador]

Sin --entidad abre la última entidad usada en este equipo; si no hay ninguna, la pantalla de entidades (desde la
que se abre, crea o importa una, o se abre la demo). Una entidad cada vez; «Cambiar de entidad» vuelve a esa
pantalla sin cerrar el programa.

Instalado (P16) es `CerenGEST.exe`, sin consola: lo que aquí se imprime no se ve, los errores de arranque salen
en una ventana y el programa se cierra con «Cerrar CerenGEST» (o con Ctrl+C si hay consola). Además:
    --comprobar [ARCHIVO]   comprueba, una a una, las piezas que necesita el programa en este equipo
    --desinstalar           quita el programa de este equipo (los datos no se tocan)
    --claude [--puerto N]   el puente que arranca Claude para hablar con el CerenGEST abierto (P22); no abre nada
"""

from __future__ import annotations

import argparse
import sys
import threading
import webbrowser

from .. import entidad, equipo
from . import sesion
from .lanzador import Lanzador

TITULO = "CerenGEST"


def sin_consola() -> bool:
    """El programa instalado no tiene consola: no hay dónde imprimir."""
    return sys.stdout is None or sys.stderr is None


def decir(texto: str, *, error: bool = False) -> None:
    """Un mensaje a la persona: impreso si hay consola; si no, en una ventana."""
    if not sin_consola():
        print(texto)
        return
    try:
        import ctypes

        ctypes.windll.user32.MessageBoxW(None, texto, TITULO, 0x10 if error else 0x40)
    except (AttributeError, OSError):
        pass


def _apagar_en_un_momento() -> None:
    """Para el servidor desde una petición: como un Ctrl+C, medio segundo después (para que salga la respuesta)."""
    import _thread

    threading.Timer(0.5, _thread.interrupt_main).start()


def main(argumentos: list[str] | None = None) -> int:
    if "--claude" in (sys.argv[1:] if argumentos is None else argumentos):
        # P22: no es el programa, sino el puente que Claude arranca para hablar con el CerenGEST ya abierto. Va
        # antes que nada: no abre la base ni el navegador, y por su salida estándar solo sale el protocolo.
        from .. import claude_puente

        return claude_puente.principal(argumentos)
    p = argparse.ArgumentParser(description="CerenGEST — interfaz local")
    p.add_argument("--puerto", type=int, default=8765)
    p.add_argument("--sin-navegador", action="store_true")
    p.add_argument("--entidad", default=None,
                   help="identificador de la entidad que se abre (por defecto, la última usada en este equipo)")
    p.add_argument("--comprobar", nargs="?", const="", default=None, metavar="ARCHIVO",
                   help="comprueba las piezas del programa en este equipo y sale (con ARCHIVO, deja ahí el informe)")
    p.add_argument("--con-word", action="store_true", help="con --comprobar: prueba también a abrir Word")
    p.add_argument("--desinstalar", action="store_true", help="quita el programa de este equipo (no los datos)")
    args = p.parse_args(argumentos)

    if args.comprobar is not None:
        from .. import comprobacion

        return comprobacion.principal(args.comprobar or None, con_word=args.con_word, decir=decir)
    if args.desinstalar:
        from .. import instalacion

        return instalacion.desinstalar_preguntando()

    try:
        return _arrancar(args)
    except KeyboardInterrupt:
        return 0
    except OSError as exc:
        if getattr(exc, "winerror", None) == 10048 or getattr(exc, "errno", None) in (98, 10048):
            decir(f"CerenGEST no puede arrancar: el puerto {args.puerto} lo está usando otro programa de este "
                  "equipo. Ciérralo o reinicia el ordenador.", error=True)
            return 1
        return _fallo(exc)
    except Exception as exc:                      # sin consola no habría forma de enterarse
        return _fallo(exc)


def _fallo(exc: BaseException) -> int:
    from .. import registro

    if not sin_consola() and not getattr(sys, "frozen", False):
        raise exc                                 # en desarrollo, la traza de siempre en la consola
    hora = registro.anotar_error("ARRANQUE", "", exc)
    decir(f"CerenGEST no ha podido arrancar ({hora}).\n\nEl detalle técnico está en:\n{registro.ruta_archivo()}",
          error=True)
    return 1


def _arrancar(args) -> int:
    # ¿Ya hay un CerenGEST en este puerto? Entonces no se levanta otro: se le pide un código de entrada.
    instancia = f"puerto-{args.puerto}"
    viva = sesion.pedir_codigo_a_instancia_viva(instancia)
    if viva:
        puerto, codigo = viva
        url = f"http://127.0.0.1:{puerto}/entrar?c={codigo}"
        print(f"CerenGEST ya estaba abierto en el puerto {puerto}.")
        if args.sin_navegador:
            print(f"Entrada: {url}")
        else:
            webbrowser.open(url)
        return 0

    equipo.anotar_raiz_desarrollo()   # para que una instalación posterior encuentre los datos de aquí (P16)
    rutas = equipo.leer()     # Configuración → Este equipo; sin configurar, las de partida
    from ..mantenimiento import ErrorMantenimiento, copia_codigo_si_toca

    try:
        copia_codigo = copia_codigo_si_toca(rutas["copias"])
    except ErrorMantenimiento as exc:
        print(f"Aviso: {exc}")
    else:
        if copia_codigo:
            print(f"Copia semanal del código: {copia_codigo.ruta}")
            if copia_codigo.aviso:
                print(f"Aviso: {copia_codigo.aviso}")

    lanzador = Lanzador(rutas)
    lanzador.al_apagar = _apagar_en_un_momento
    elegida = args.entidad or equipo.ultima_entidad()
    if elegida:
        try:
            lanzador.abrir(elegida)
        except (entidad.ErrorEntidad, ValueError) as exc:
            if args.entidad:
                decir(str(exc), error=True)
                return 2
            print(f"No se ha podido abrir «{elegida}»: {exc}")   # se queda en la pantalla de entidades

    url = f"http://127.0.0.1:{args.puerto}/entrar?c={lanzador.codigo_entrada()}"
    if args.sin_navegador:
        print(f"Entrada (un solo uso): {url}")
    else:
        threading.Timer(1.0, lambda: webbrowser.open(url)).start()
    print(f"CerenGEST en http://127.0.0.1:{args.puerto}/  (Ctrl+C para cerrar)")
    sesion.escribir_instancia(instancia, args.puerto, lanzador.puerta.clave_reentrada)
    try:
        servir(lanzador, args.puerto)
    finally:
        sesion.borrar_instancia(instancia)
        lanzador.cerrar()
    return 0


def servir(aplicacion, puerto: int) -> None:
    """Servidor waitress con un solo hilo: la conexión a la base no se comparte entre hilos."""
    from waitress import serve

    serve(aplicacion, host="127.0.0.1", port=puerto, threads=1, ident="CerenGEST")


if __name__ == "__main__":
    raise SystemExit(main())
