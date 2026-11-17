"""Registro de errores inesperados: %APPDATA%\\CerenGEST\\registro\\cerengest.log.

La variable de entorno CERENGEST_REGISTRO sustituye la ruta del archivo (pruebas). Se rota en 5 archivos de 1 MB.

Qué se anota y qué no: solo la ruta (sin la parte de después de «?»), el método, el tipo de error y la traza
(archivos, líneas y código del programa). **Nunca** el mensaje del error, los formularios, claves, NIF ni importes:
el mensaje de una excepción puede llevar datos de la base, por eso se omite.
"""

from __future__ import annotations

import logging
import os
import traceback
from datetime import datetime
from logging.handlers import RotatingFileHandler
from pathlib import Path

NOMBRE = "cerengest"
TAMANO_MAXIMO = 1024 * 1024
ARCHIVOS = 5  # el actual y 4 anteriores

_registro = logging.getLogger(NOMBRE)
_registro.propagate = False


def ruta_archivo() -> Path:
    if os.environ.get("CERENGEST_REGISTRO"):
        return Path(os.environ["CERENGEST_REGISTRO"])
    base = Path(os.environ.get("APPDATA") or Path.home())
    return base / "CerenGEST" / "registro" / "cerengest.log"


def registro() -> logging.Logger:
    """El registro de CerenGEST, escribiendo en la ruta vigente (se reajusta si cambia la variable de entorno)."""
    ruta = ruta_archivo()
    actual = next((m for m in _registro.handlers if isinstance(m, RotatingFileHandler)), None)
    if actual is None or Path(actual.baseFilename) != ruta.resolve():
        if actual is not None:
            _registro.removeHandler(actual)
            actual.close()
        ruta.parent.mkdir(parents=True, exist_ok=True)
        manejador = RotatingFileHandler(ruta, maxBytes=TAMANO_MAXIMO, backupCount=ARCHIVOS - 1,
                                        encoding="utf-8", delay=True)
        manejador.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
        _registro.addHandler(manejador)
        _registro.setLevel(logging.INFO)
    return _registro


def traza_sin_datos(exc: BaseException) -> str:
    """Traza de la excepción (y de sus causas) con el tipo de cada error pero sin su mensaje."""
    partes, vistas = [], set()
    while exc is not None and id(exc) not in vistas:
        vistas.add(id(exc))
        pila = "".join(traceback.format_list(traceback.extract_tb(exc.__traceback__)))
        partes.append(f"{type(exc).__module__}.{type(exc).__qualname__}\n{pila}")
        exc = exc.__cause__ or exc.__context__
    return "--- causado por ---\n".join(partes)


def anotar_error(metodo: str, ruta: str, exc: BaseException) -> str:
    """Anota un error inesperado de la web. Devuelve la hora local (para enseñarla en pantalla)."""
    hora = datetime.now().strftime("%d/%m/%Y %H:%M:%S")
    ruta = ruta.split("?", 1)[0]
    registro().error("Error inesperado en %s %s: %s\n%s", metodo, ruta, type(exc).__name__, traza_sin_datos(exc))
    return hora
