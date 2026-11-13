"""Arranque: python -m cerengest.web [--demo] [--puerto 8765] [--sin-navegador]

De momento abre la entidad de demostración (datos inventados) en datos/demo.cgdb.
"""

from __future__ import annotations

import argparse
import threading
import webbrowser
from pathlib import Path

from .. import claves, copias, entidad
from ..demo import ID_DEMO, crear_demo
from . import crear_app

RAIZ = Path(__file__).resolve().parents[2]
CARPETA_DATOS = RAIZ / "datos"
CARPETA_COPIAS = RAIZ / "copias"
CARPETA_EXPORTACIONES = RAIZ / "exportaciones"


def main() -> None:
    p = argparse.ArgumentParser(description="CerenGEST — interfaz local")
    p.add_argument("--puerto", type=int, default=8765)
    p.add_argument("--sin-navegador", action="store_true")
    args = p.parse_args()

    ruta = entidad.ruta_entidad(CARPETA_DATOS, ID_DEMO)
    recuperacion = None
    if ruta.exists():
        con = entidad.abrir_entidad(ruta)
    else:
        con, recuperacion = crear_demo(CARPETA_DATOS)

    clave = claves.leer_de_almacen(ID_DEMO)
    copia = copias.copia_si_toca(con, CARPETA_COPIAS, clave)
    if copia:
        print(f"Copia de seguridad del día: {copia.ruta}")

    app = crear_app(con, recuperacion, clave=clave, carpeta_copias=CARPETA_COPIAS,
                    carpeta_exportaciones=CARPETA_EXPORTACIONES)
    url = f"http://127.0.0.1:{args.puerto}/"
    if not args.sin_navegador:
        threading.Timer(1.0, lambda: webbrowser.open(url)).start()
    print(f"CerenGEST en {url}  (Ctrl+C para cerrar)")
    # Un solo hilo: la conexión a la base no se comparte entre hilos.
    app.run(host="127.0.0.1", port=args.puerto, threaded=False, debug=False)


if __name__ == "__main__":
    main()
