"""Instalar, actualizar y quitar CerenGEST en un equipo (P16), sin permisos de administrador.

El instalador (`CerenGEST-instalar-<versión>.exe`, hecho con `empaquetado/construir.py`) trae dentro el
programa en un zip y hace esto, todo en la cuenta del usuario:

1. pide al CerenGEST que esté abierto que se cierre (con su última sincronización);
2. deja el programa en `%LOCALAPPDATA%\\Programs\\CerenGEST` (lo descomprime al lado y lo cambia de una vez: si
   algo falla, lo instalado sigue como estaba);
3. crea los accesos directos (menú Inicio y Escritorio) y la entrada de «Aplicaciones instaladas» del usuario.

Actualizar es instalar encima. Los datos, las copias y la configuración del equipo están fuera de la carpeta del
programa (P16, tarea 1): ni instalar ni quitar el programa los toca. CerenGEST no se descarga ni se actualiza solo.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import time
import urllib.request
import zipfile
from pathlib import Path

from . import __version__, equipo

NOMBRE = "CerenGEST"
EJECUTABLE = "CerenGEST.exe"
ARCHIVO_VERSION = "version.txt"
CABECERA_REENTRADA = "X-CerenGEST-Reentrada"          # la misma que web/sesion.py (aquí no se carga la web)
CLAVE_DESINSTALAR = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\CerenGEST"
_MENU_INICIO = "{A77F5D77-2E2B-44C3-A6A2-ABA601054A51}"
_ESCRITORIO = "{B4BFCC3A-DB2C-424C-B029-7FE99A87C641}"
ESPERA_CIERRE = 30.0        # segundos que se espera a que el CerenGEST abierto suelte sus archivos


class ErrorInstalacion(Exception):
    pass


# --- Dónde -----------------------------------------------------------------------------------------------------

def carpeta_por_defecto() -> Path:
    base = os.environ.get("LOCALAPPDATA")
    return (Path(base) if base else Path.home() / "AppData" / "Local") / "Programs" / NOMBRE


def carpetas_de_accesos() -> list[Path]:
    """Donde van los accesos directos: el menú Inicio y el Escritorio del usuario."""
    return [c for c in (equipo.carpeta_conocida(_MENU_INICIO), equipo.carpeta_conocida(_ESCRITORIO)) if c]


def es_instalacion(carpeta: Path) -> bool:
    return (carpeta / EJECUTABLE).is_file() and (carpeta / ARCHIVO_VERSION).is_file()


def version_instalada(carpeta: Path) -> str | None:
    try:
        return (carpeta / ARCHIVO_VERSION).read_text(encoding="utf-8").strip() or None
    except OSError:
        return None


# --- Cerrar el CerenGEST abierto --------------------------------------------------------------------------------

def pedir_cierre() -> int:
    """Pide que se cierre a cada CerenGEST abierto por este usuario (los conoce por su archivo de instancia).
    Devuelve a cuántos se lo ha pedido."""
    pedidos = 0
    for archivo in sorted(equipo.archivo().parent.glob("instancia-*.json")):
        try:
            datos = json.loads(archivo.read_text(encoding="utf-8"))
            peticion = urllib.request.Request(
                f"http://127.0.0.1:{int(datos['puerto'])}/entidades/apagar", method="POST", data=b"",
                headers={CABECERA_REENTRADA: datos["clave_reentrada"]})
            with urllib.request.urlopen(peticion, timeout=60):     # cierra la base y sincroniza por última vez
                pedidos += 1
        except Exception:                                          # archivo huérfano o instancia que no responde
            continue
    return pedidos


# --- Instalar ---------------------------------------------------------------------------------------------------

def _mover_esperando(origen: Path, destino: Path, espera: float) -> None:
    """Cambia de nombre una carpeta; si hay archivos en uso (el programa se está cerrando), insiste un rato."""
    limite = time.monotonic() + espera
    while True:
        try:
            origen.rename(destino)
            return
        except OSError:
            if time.monotonic() >= limite:
                raise
            time.sleep(0.5)


def _borrar_esperando(carpeta: Path, espera: float) -> None:
    """Borra la versión anterior. El programa que se acaba de cerrar puede tardar un momento en soltar sus
    archivos; si al final queda algo, no estorba: lo quita la siguiente instalación."""
    limite = time.monotonic() + espera
    while carpeta.exists():
        shutil.rmtree(carpeta, ignore_errors=True)
        if not carpeta.exists() or time.monotonic() >= limite:
            return
        time.sleep(0.5)


def instalar(paquete: Path | str, destino: Path | str, *, accesos: bool = True, registro: bool = True,
             espera: float = ESPERA_CIERRE) -> Path:
    """Deja en `destino` el programa que trae el zip `paquete`. Devuelve la ruta del ejecutable.

    Si ya había una versión, la sustituye entera (actualizar es instalar encima). No toca nada fuera de
    `destino`, salvo los accesos directos y la entrada de «Aplicaciones instaladas» si se piden."""
    paquete, destino = Path(paquete), Path(destino)
    if not destino.is_absolute():
        raise ErrorInstalacion("La carpeta de instalación tiene que ser una ruta completa.")
    if destino.exists() and not es_instalacion(destino) and (not destino.is_dir() or any(destino.iterdir())):
        raise ErrorInstalacion(f"{destino} no está vacía y no es una instalación de CerenGEST: no se toca. "
                               "Elige otra carpeta.")
    nueva = destino.with_name(destino.name + ".nuevo")
    anterior = destino.with_name(destino.name + ".anterior")
    for resto in (nueva, anterior):
        shutil.rmtree(resto, ignore_errors=True)
    destino.parent.mkdir(parents=True, exist_ok=True)
    try:
        with zipfile.ZipFile(paquete) as z:
            z.extractall(nueva)
    except (OSError, zipfile.BadZipFile) as exc:
        shutil.rmtree(nueva, ignore_errors=True)
        raise ErrorInstalacion(f"No se ha podido descomprimir el programa en {nueva}: {exc}") from exc
    if not es_instalacion(nueva):
        shutil.rmtree(nueva, ignore_errors=True)
        raise ErrorInstalacion("El instalador está incompleto: no trae el programa. Vuelve a copiarlo.")

    habia = destino.exists()
    if habia:
        try:
            _mover_esperando(destino, anterior, espera)
        except OSError as exc:
            shutil.rmtree(nueva, ignore_errors=True)
            raise ErrorInstalacion("CerenGEST sigue abierto en este equipo (o hay algún archivo suyo en uso). "
                                   "Ciérralo con «Cerrar CerenGEST» y vuelve a ejecutar el instalador. "
                                   "No se ha cambiado nada.") from exc
    try:
        nueva.rename(destino)
    except OSError as exc:
        if habia:
            anterior.rename(destino)        # se queda lo que había
        raise ErrorInstalacion(f"No se ha podido dejar el programa en {destino}: {exc}") from exc
    _borrar_esperando(anterior, min(espera, 15.0))

    ejecutable = destino / EJECUTABLE
    if accesos:
        for carpeta in carpetas_de_accesos():
            crear_acceso_directo(carpeta / f"{NOMBRE}.lnk", ejecutable)
    if registro:
        anotar_desinstalacion(destino, version_instalada(destino) or __version__)
    return ejecutable


def crear_acceso_directo(acceso: Path, ejecutable: Path) -> None:
    import pythoncom
    from win32com.shell import shell

    pythoncom.CoInitialize()
    try:
        enlace = pythoncom.CoCreateInstance(shell.CLSID_ShellLink, None, pythoncom.CLSCTX_INPROC_SERVER,
                                            shell.IID_IShellLink)
        enlace.SetPath(str(ejecutable))
        enlace.SetWorkingDirectory(str(ejecutable.parent))
        enlace.SetDescription("CerenGEST: gestión, contabilidad e impuestos del estudio")
        enlace.SetIconLocation(str(ejecutable), 0)
        acceso.parent.mkdir(parents=True, exist_ok=True)
        enlace.QueryInterface(pythoncom.IID_IPersistFile).Save(str(acceso), 0)
    finally:
        pythoncom.CoUninitialize()


def destino_de_acceso(acceso: Path) -> Path | None:
    """A qué programa apunta un acceso directo (None si no se puede leer)."""
    import pythoncom
    from win32com.shell import shell

    pythoncom.CoInitialize()
    try:
        enlace = pythoncom.CoCreateInstance(shell.CLSID_ShellLink, None, pythoncom.CLSCTX_INPROC_SERVER,
                                            shell.IID_IShellLink)
        enlace.QueryInterface(pythoncom.IID_IPersistFile).Load(str(acceso))
        ruta = enlace.GetPath(shell.SLGP_RAWPATH)[0]
        return Path(ruta) if ruta else None
    except pythoncom.com_error:
        return None
    finally:
        pythoncom.CoUninitialize()


def anotar_desinstalacion(destino: Path, version: str) -> None:
    """Entrada de «Aplicaciones instaladas» del usuario (no de todo el equipo: no pide administrador)."""
    import winreg

    ejecutable = destino / EJECUTABLE
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, CLAVE_DESINSTALAR) as clave:
        for nombre, valor in (("DisplayName", NOMBRE), ("DisplayVersion", version),
                              ("Publisher", "CEREN Arquitectura C.B."), ("InstallLocation", str(destino)),
                              ("DisplayIcon", str(ejecutable)),
                              ("UninstallString", f'"{ejecutable}" --desinstalar')):
            winreg.SetValueEx(clave, nombre, 0, winreg.REG_SZ, valor)
        for nombre in ("NoModify", "NoRepair"):
            winreg.SetValueEx(clave, nombre, 0, winreg.REG_DWORD, 1)


def borrar_desinstalacion() -> None:
    import winreg

    try:
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, CLAVE_DESINSTALAR)
    except OSError:
        pass


# --- Quitar -----------------------------------------------------------------------------------------------------

def quitar_accesos(destino: Path) -> list[Path]:
    """Borra los accesos directos de CerenGEST que apuntan a `destino` (no los de otra instalación)."""
    quitados = []
    for carpeta in carpetas_de_accesos():
        acceso = carpeta / f"{NOMBRE}.lnk"
        if acceso.is_file() and destino_de_acceso(acceso) == destino / EJECUTABLE:
            acceso.unlink()
            quitados.append(acceso)
    return quitados


def desinstalar(destino: Path | str, *, accesos: bool = True, registro: bool = True, ahora: bool = True) -> None:
    """Quita el programa de `destino`. Los datos, las copias y la configuración del equipo no se tocan.

    `ahora=False`: lo está pidiendo el propio programa instalado, que no puede borrarse mientras se ejecuta; la
    carpeta se borra unos segundos después de que termine."""
    destino = Path(destino)
    if not es_instalacion(destino):
        raise ErrorInstalacion(f"{destino} no es una instalación de CerenGEST: no se borra nada.")
    if accesos:
        quitar_accesos(destino)
    if registro:
        borrar_desinstalacion()
    if ahora:
        shutil.rmtree(destino)
    else:
        # Una sola cadena: `cmd /c "…"` quita las comillas de fuera y deja las de la ruta.
        orden = f'cmd.exe /c "ping -n 4 127.0.0.1 >nul & rmdir /s /q "{destino}""'
        subprocess.Popen(orden, cwd=str(destino.parent), close_fds=True, creationflags=subprocess.CREATE_NO_WINDOW)


# --- Con la persona delante (ventanas de Windows) -------------------------------------------------------------

def _ventana(texto: str, botones: int = 0, icono: int = 0x40) -> int:
    """Ventana de mensaje de Windows. Botones: 0 Aceptar, 1 Aceptar/Cancelar, 4 Sí/No. Devuelve 1 Aceptar, 6 Sí."""
    import ctypes

    return ctypes.windll.user32.MessageBoxW(None, texto, NOMBRE, botones | icono)


def desinstalar_preguntando(ventana=_ventana) -> int:
    """`CerenGEST.exe --desinstalar` (lo llama «Aplicaciones instaladas» de Windows)."""
    if not getattr(sys, "frozen", False):
        print("Esto solo vale para el programa instalado.")
        return 2
    destino = Path(sys.executable).resolve().parent
    rutas = equipo.leer()
    if ventana(f"¿Quitar CerenGEST de este equipo?\n\nSe borra el programa ({destino}) y sus accesos directos.\n\n"
               f"Tus datos NO se borran: siguen en\n{rutas['datos']}\ny las copias en\n{rutas['copias']}",
               4, 0x20) != 6:
        return 1
    pedir_cierre()
    try:
        desinstalar(destino, ahora=False)
    except (ErrorInstalacion, OSError) as exc:
        ventana(f"No se ha podido quitar CerenGEST: {exc}", 0, 0x10)
        return 1
    return 0        # sin más ventanas: la carpeta se borra en cuanto este programa termina


def principal_instalador(paquete: Path, argumentos: list[str], ventana=_ventana) -> int:
    """Lo que hace `CerenGEST-instalar-<versión>.exe`."""
    import argparse

    from . import version as versiones

    p = argparse.ArgumentParser(prog="CerenGEST-instalar", description=f"Instala CerenGEST {__version__}")
    p.add_argument("--destino", help="carpeta del programa (por defecto, %%LOCALAPPDATA%%\\Programs\\CerenGEST)")
    p.add_argument("--silencioso", action="store_true", help="sin ventanas ni preguntas, y sin abrir el programa")
    p.add_argument("--sin-accesos", action="store_true",
                   help="no crea accesos directos ni la entrada de «Aplicaciones instaladas»")
    args = p.parse_args(argumentos)
    destino = Path(args.destino).expanduser() if args.destino else carpeta_por_defecto()
    habia = version_instalada(destino) if es_instalacion(destino) else None

    if not args.silencioso:
        if habia is None:
            texto = f"Se va a instalar CerenGEST {__version__} en este equipo, para tu usuario de Windows:\n\n{destino}"
        elif versiones.orden(habia) > versiones.orden(__version__):
            texto = (f"En este equipo hay una versión MÁS NUEVA de CerenGEST ({habia}) que la de este instalador "
                     f"({__version__}).\n\nSi sigues, se instala la antigua y puede que no abra tus datos. "
                     "¿Seguir de todos modos?")
        else:
            texto = (f"Se va a actualizar CerenGEST de la versión {habia} a la {__version__}.\n\nSi está abierto, "
                     "se cierra antes. Tus datos, tus copias y tus carpetas no se tocan.")
        if ventana(texto, 1, 0x40) != 1:
            return 1
    try:
        pedir_cierre()
        ejecutable = instalar(paquete, destino, accesos=not args.sin_accesos, registro=not args.sin_accesos)
    except (ErrorInstalacion, OSError) as exc:
        if args.silencioso:
            print(exc, file=sys.stderr if sys.stderr else None)
        else:
            ventana(str(exc), 0, 0x10)
        return 1
    if not args.silencioso:
        hecho = "actualizado" if habia else "instalado"
        donde = "" if args.sin_accesos else " Tienes el acceso directo en el Escritorio y en el menú Inicio."
        if ventana(f"CerenGEST {__version__} está {hecho}.{donde}\n\n¿Abrirlo ahora?", 4, 0x40) == 6:
            subprocess.Popen([str(ejecutable)], cwd=str(ejecutable.parent), close_fds=True)
    return 0
