"""Arranque: python -m cerengest.web [--entidad ceren] [--puerto 8765] [--sin-navegador]

Sin --entidad abre la última entidad usada en este equipo; si no hay ninguna, la pantalla de entidades (desde la
que se abre, crea o importa una, o se abre la demo). Una entidad cada vez; «Cambiar de entidad» vuelve a esa
pantalla sin cerrar el programa.
"""

from __future__ import annotations

import argparse
import threading
import webbrowser

from .. import entidad, equipo
from . import sesion
from .lanzador import Lanzador


def main() -> None:
    p = argparse.ArgumentParser(description="CerenGEST — interfaz local")
    p.add_argument("--puerto", type=int, default=8765)
    p.add_argument("--sin-navegador", action="store_true")
    p.add_argument("--entidad", default=None,
                   help="identificador de la entidad que se abre (por defecto, la última usada en este equipo)")
    args = p.parse_args()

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
        return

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
    elegida = args.entidad or equipo.ultima_entidad()
    if elegida:
        try:
            lanzador.abrir(elegida)
        except (entidad.ErrorEntidad, ValueError) as exc:
            if args.entidad:
                raise SystemExit(str(exc))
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


def servir(aplicacion, puerto: int) -> None:
    """Servidor waitress con un solo hilo: la conexión a la base no se comparte entre hilos."""
    from waitress import serve

    serve(aplicacion, host="127.0.0.1", port=puerto, threads=1, ident="CerenGEST")


if __name__ == "__main__":
    main()
