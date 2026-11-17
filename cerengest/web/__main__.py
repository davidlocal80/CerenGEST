"""Arranque: python -m cerengest.web [--entidad demo] [--puerto 8765] [--sin-navegador]

Sin --entidad abre la de demostración (datos inventados) en datos/demo.cgdb.
"""

from __future__ import annotations

import argparse
import threading
import webbrowser
from pathlib import Path

from .. import claves, copias, entidad, equipo
from ..demo import ID_DEMO, completar_demo_fase2, crear_demo
from . import crear_app

# Rutas de este equipo (Configuración → Este equipo); sin configurar, las de siempre.
RUTAS = equipo.leer()
CARPETA_DATOS = RUTAS["datos"]
CARPETA_COPIAS = RUTAS["copias"]
CARPETA_EXPORTACIONES = RUTAS["exportaciones"]
CARPETA_PLANTILLAS = RUTAS["plantillas"]
CARPETA_DOCUMENTOS = RUTAS["expedientes"]
CARPETA_RECIBIDOS = RUTAS["recibidos"]


def main() -> None:
    p = argparse.ArgumentParser(description="CerenGEST — interfaz local")
    p.add_argument("--puerto", type=int, default=8765)
    p.add_argument("--sin-navegador", action="store_true")
    p.add_argument("--entidad", default=ID_DEMO, help="identificador de la entidad (por defecto, la demo)")
    args = p.parse_args()

    ruta = entidad.ruta_entidad(CARPETA_DATOS, args.entidad)
    recuperacion = None
    if ruta.exists():
        con = entidad.abrir_entidad(ruta)
    elif args.entidad == ID_DEMO:
        con, recuperacion = crear_demo(CARPETA_DATOS)
    else:
        raise SystemExit(f"No existe la entidad «{args.entidad}» en {CARPETA_DATOS}.")

    if args.entidad == ID_DEMO and not con.execute("SELECT 1 FROM tipos_encargo").fetchone():
        completar_demo_fase2(con)  # demo creada antes de la fase 2

    clave = claves.leer_de_almacen(args.entidad)
    copia = copias.copia_si_toca(con, CARPETA_COPIAS, clave)
    if copia:
        print(f"Copia de seguridad del día: {copia.ruta}")
    from ..mantenimiento import ErrorMantenimiento, copia_codigo_si_toca

    try:
        copia_codigo = copia_codigo_si_toca(CARPETA_COPIAS)
    except ErrorMantenimiento as exc:
        print(f"Aviso: {exc}")
    else:
        if copia_codigo:
            print(f"Copia semanal del código: {copia_codigo.ruta}")
            if copia_codigo.aviso:
                print(f"Aviso: {copia_codigo.aviso}")

    from ..plantillas_ejemplo import crear_si_faltan

    crear_si_faltan(CARPETA_PLANTILLAS)
    app = crear_app(con, recuperacion, clave=clave, carpeta_copias=CARPETA_COPIAS,
                    carpeta_exportaciones=CARPETA_EXPORTACIONES, carpeta_plantillas=CARPETA_PLANTILLAS,
                    carpeta_documentos=CARPETA_DOCUMENTOS, carpeta_recibidos=CARPETA_RECIBIDOS)
    url = f"http://127.0.0.1:{args.puerto}/"
    if not args.sin_navegador:
        threading.Timer(1.0, lambda: webbrowser.open(url)).start()
    print(f"CerenGEST en {url}  (Ctrl+C para cerrar)")
    # Un solo hilo: la conexión a la base no se comparte entre hilos.
    app.run(host="127.0.0.1", port=args.puerto, threaded=False, debug=False)


if __name__ == "__main__":
    main()
