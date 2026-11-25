r"""Hace el instalador de CerenGEST (P16):  .venv\Scripts\python.exe empaquetado\construir.py

1. `CerenGEST.exe` y su carpeta `_internal` (Python y todas las librerías dentro), con PyInstaller, en
   `build/empaquetado/dist/CerenGEST/`. Sin consola.
2. Ese programa, comprimido, dentro de `dist/CerenGEST-instalar-<versión>.exe`: el único archivo que hay que
   llevar a otro equipo.

Antes de construir, cambia el número de versión en `cerengest/__init__.py` y pasa la suite completa. PyInstaller
se instala solo en el entorno de desarrollo: `pip install -e .[empaquetar]`.
"""

from __future__ import annotations

import shutil
import sys
import zipfile
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
OBRA = RAIZ / "build" / "empaquetado"
SALIDA = RAIZ / "dist"

# Lo que el instalador no usa aunque `cerengest.instalacion` lo nombre: así no arrastra la base ni la web.
FUERA_DEL_INSTALADOR = ["cerengest.terceros", "cerengest.esquema", "cerengest.web", "cerengest.comprobacion",
                        "cerengest.bd", "cerengest.entidad"]
FUERA_SIEMPRE = ["pytest", "_pytest", "tkinter", "pip", "setuptools",
                 "cerengest.verifactu"]      # prototipo de P21: QR y envío a la AEAT (P23: no se usan)


def _pyinstaller(argumentos: list[str]) -> None:
    import PyInstaller.__main__

    PyInstaller.__main__.run(["--noconfirm", "--clean", "--noupx", "--log-level", "WARN",
                              "--workpath", str(OBRA / "obra"), "--specpath", str(OBRA), *argumentos])


def programa() -> Path:
    """La carpeta del programa: `CerenGEST.exe` + `_internal`."""
    sys.path.insert(0, str(RAIZ))
    from cerengest import __version__

    separador = ";"     # Windows
    _pyinstaller([
        "--windowed", "--onedir", "--name", "CerenGEST", "--distpath", str(OBRA / "dist"), "--paths", str(RAIZ),
        "--collect-data", "cerengest", "--collect-submodules", "cerengest",
        "--add-data", f"{RAIZ / 'extras' / 'cajetin.lsp'}{separador}extras",
        "--add-data", f"{RAIZ / 'extension_chrome'}{separador}extension_chrome",
        "--hidden-import", "win32timezone",
        *[x for modulo in FUERA_SIEMPRE for x in ("--exclude-module", modulo)],
        str(RAIZ / "empaquetado" / "arranque.py"),
    ])
    carpeta = OBRA / "dist" / "CerenGEST"
    shutil.rmtree(carpeta / "_internal" / "cerengest" / "verifactu", ignore_errors=True)   # sus datos
    (carpeta / "version.txt").write_text(__version__ + "\n", encoding="utf-8")
    return carpeta


def comprimir(carpeta: Path) -> Path:
    paquete = OBRA / "CerenGEST.zip"
    paquete.unlink(missing_ok=True)
    with zipfile.ZipFile(paquete, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        for archivo in sorted(carpeta.rglob("*")):
            if archivo.is_file():
                z.write(archivo, archivo.relative_to(carpeta).as_posix())
    return paquete


def instalador(paquete: Path) -> Path:
    from cerengest import __version__

    nombre = f"CerenGEST-instalar-{__version__}"
    _pyinstaller([
        "--windowed", "--onefile", "--name", nombre, "--distpath", str(SALIDA), "--paths", str(RAIZ),
        "--add-data", f"{paquete};.",
        *[x for modulo in FUERA_SIEMPRE + FUERA_DEL_INSTALADOR for x in ("--exclude-module", modulo)],
        str(RAIZ / "empaquetado" / "instalador.py"),
    ])
    return SALIDA / f"{nombre}.exe"


def main() -> int:
    if sys.platform != "win32":
        print("El instalador solo se hace en Windows.")
        return 2
    shutil.rmtree(OBRA, ignore_errors=True)
    carpeta = programa()
    print(f"Programa: {carpeta}")
    paquete = comprimir(carpeta)
    print(f"Comprimido: {paquete} ({paquete.stat().st_size / 1e6:.0f} MB)")
    final = instalador(paquete)
    print(f"Instalador: {final} ({final.stat().st_size / 1e6:.0f} MB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
