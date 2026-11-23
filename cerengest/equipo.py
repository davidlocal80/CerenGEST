"""Rutas de este equipo.

Cada ordenador tiene su propia estructura de carpetas (dónde está Dropbox, dónde guarda cada
uno los expedientes...). Las rutas se guardan en un archivo de este equipo, fuera de la base
de datos y sin sincronizar: %APPDATA%\\CerenGEST\\equipo.json (o la ruta de la variable de
entorno CERENGEST_EQUIPO, para pruebas).

Si una ruta no está configurada se usa la de partida (P16):
- en desarrollo (hay `pyproject.toml` junto al paquete), dentro de la carpeta del programa, como siempre;
- en una instalación, fuera del programa: datos y copias en %LOCALAPPDATA%\\CerenGEST y lo demás en
  Documentos\\CerenGEST. Lo que se guarda en abierto (exportaciones, personal) no va a «Documentos» si esa
  carpeta está dentro de OneDrive: subiría sola a la nube.
Nada se mueve solo: si este equipo trabajaba antes desde la carpeta del código y allí hay datos, se siguen
usando y se avisa.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
NOMBRE = "CerenGEST"


@dataclass(frozen=True)
class Ruta:
    clave: str
    nombre: str
    ayuda: str
    en_programa: str | None    # subcarpeta dentro de la carpeta del programa (desarrollo). None: opcional
    sitio: str = "documentos"  # en una instalación: «local», «documentos» o «privado» (en abierto: nunca a la nube)

    @property
    def opcional(self) -> bool:
        return self.en_programa is None


RUTAS = [
    Ruta("datos", "Datos (bases cifradas de las entidades)",
         "Carpeta local con las bases de CEREN y de las demás entidades. No debe estar dentro de Dropbox: "
         "por Dropbox solo viajan los diarios de cambios.", "datos", "local"),
    Ruta("sincronizacion", "Sincronización (Dropbox)",
         "Carpeta de Dropbox donde cada equipo deja sus diarios de cambios cifrados.", "sincronizacion"),
    Ruta("recibidos", "Facturas y tickets recibidos (Dropbox)",
         "Carpeta de Dropbox para los documentos recibidos. Dentro, «Entrada» es donde se dejan los PDF y las fotos "
         "(también desde el móvil); CerenGEST los recoge y los archiva por años.", "recibidos"),
    Ruta("expedientes", "Carpetas de los expedientes",
         "Carpeta raíz donde están (o se crearán) las carpetas de cada expediente, con sus documentos.",
         "exportaciones/documentos"),
    Ruta("plantillas", "Plantillas Word",
         "Plantillas del estudio para presupuestos, hojas de encargo y proformas.", "plantillas"),
    Ruta("copias", "Copias de seguridad",
         "Copias cifradas diarias, semanales y mensuales. Mejor en un disco distinto o en la nube.", "copias", "local"),
    Ruta("copias2", "Segunda carpeta de copias (opcional)",
         "Cada copia diaria se duplica aquí: un disco externo o una segunda nube. Si no está disponible (disco "
         "desenchufado), se avisa y se sigue. Vacía: sin segunda carpeta.", None),
    Ruta("exportaciones", "Exportaciones e informes",
         "Libros en Excel, informes de migración, exportaciones en abierto.", "exportaciones", "privado"),
    Ruta("personal", "Documentos de personal",
         "Contratos y convenios de prácticas (P13). Aparte de las carpetas de los expedientes; mejor fuera de las "
         "carpetas compartidas.", "personal", "privado"),
]
CLAVES = [r.clave for r in RUTAS]
# En una instalación, la carpeta de los expedientes no cuelga de la de exportaciones.
_EN_INSTALACION = {"expedientes": "expedientes"}


def en_desarrollo() -> bool:
    """Se trabaja sobre el código (hay `pyproject.toml` junto al paquete). Si no, es una instalación."""
    return (RAIZ / "pyproject.toml").exists()


def carpeta_local() -> Path:
    """%LOCALAPPDATA%\\CerenGEST: lo que es solo de este equipo y nunca viaja (bases, copias)."""
    base = os.environ.get("LOCALAPPDATA")
    return (Path(base) if base else Path.home() / "AppData" / "Local") / NOMBRE


def carpeta_conocida(guid: str) -> Path | None:
    """Una carpeta del usuario por su identificador de Windows, esté donde esté (None si no se puede saber)."""
    try:
        import ctypes
        from ctypes import wintypes
        from uuid import UUID

        class _GUID(ctypes.Structure):
            _fields_ = [("d1", wintypes.DWORD), ("d2", wintypes.WORD), ("d3", wintypes.WORD), ("d4", ctypes.c_byte * 8)]

        u = UUID(guid)
        estructura = _GUID(u.time_low, u.time_mid, u.time_hi_version, (ctypes.c_byte * 8).from_buffer_copy(u.bytes[8:]))
        puntero = ctypes.c_wchar_p()
        if ctypes.windll.shell32.SHGetKnownFolderPath(ctypes.byref(estructura), 0, None, ctypes.byref(puntero)) == 0:
            ruta = puntero.value
            ctypes.windll.ole32.CoTaskMemFree(puntero)
            if ruta:
                return Path(ruta)
    except (AttributeError, OSError, ValueError):   # no es Windows o la carpeta no existe
        pass
    return None


def _documentos_de_windows() -> Path:
    """La carpeta «Documentos» del usuario (Windows la puede tener dentro de OneDrive)."""
    return carpeta_conocida("{FDD39AD0-238F-46AF-ADB4-6C85480369C7}") or Path.home() / "Documents"


def carpeta_documentos() -> Path:
    return _documentos_de_windows() / NOMBRE


def dentro_de_onedrive(ruta: Path | str) -> bool:
    """Si lo que se guarde en `ruta` sube solo a OneDrive."""
    ruta = Path(ruta)
    for variable in ("OneDrive", "OneDriveConsumer", "OneDriveCommercial"):
        raiz = os.environ.get(variable)
        if raiz and ruta.is_relative_to(Path(raiz)):
            return True
    return any(parte.lower().startswith("onedrive") for parte in ruta.parts)


def _de_partida(r: Ruta, desarrollo: bool) -> Path | None:
    if r.opcional:
        return None
    if desarrollo:
        return RAIZ / r.en_programa
    documentos = carpeta_documentos()
    if r.sitio == "local" or (r.sitio == "privado" and dentro_de_onedrive(documentos)):
        return carpeta_local() / _EN_INSTALACION.get(r.clave, r.en_programa)
    return documentos / _EN_INSTALACION.get(r.clave, r.en_programa)


def por_defecto() -> dict[str, Path | None]:
    """La ruta de partida de cada carpeta en este equipo (None: opcional, sin usar)."""
    desarrollo = en_desarrollo()
    return {r.clave: _de_partida(r, desarrollo) for r in RUTAS}


def _con_contenido(carpeta: Path) -> bool:
    try:
        return carpeta.is_dir() and any(carpeta.iterdir())
    except OSError:
        return False


def raiz_anterior() -> Path | None:
    """En una instalación, la carpeta del código desde la que este equipo trabajaba antes (si la hubo)."""
    if en_desarrollo():
        return None
    anotada = leer_seccion("programa").get("raiz_desarrollo")
    return Path(anotada) if anotada else None


def anotar_raiz_desarrollo() -> None:
    """Al arrancar desde el código: deja dicho dónde está, para que una instalación posterior en este equipo
    encuentre los datos que hubiera en sus carpetas de siempre. No mueve nada."""
    if not en_desarrollo():
        return
    datos = leer_seccion("programa")
    if datos.get("raiz_desarrollo") != str(RAIZ):
        guardar_seccion("programa", {**datos, "raiz_desarrollo": str(RAIZ)})


def en_ubicacion_anterior() -> dict[str, Path]:
    """Carpetas sin configurar que siguen en la carpeta del código de antes porque allí hay datos."""
    anterior = raiz_anterior()
    if anterior is None:
        return {}
    guardadas = _todo().get("rutas", {})
    return {r.clave: anterior / r.en_programa for r in RUTAS
            if not r.opcional and not guardadas.get(r.clave) and _con_contenido(anterior / r.en_programa)}


def avisos() -> list[str]:
    """Lo que conviene saber de las carpetas de este equipo (se enseña en «Este equipo»)."""
    nombres = {r.clave: r.nombre for r in RUTAS}
    rutas = leer()
    lista = [f"«{nombres[clave]}» sigue en la ubicación anterior ({ruta}) porque allí hay datos. No se ha movido "
             "nada. Para cambiarla: cierra CerenGEST, mueve la carpeta y escribe aquí la ruta nueva."
             for clave, ruta in en_ubicacion_anterior().items()]
    for clave in ("datos", "exportaciones", "personal"):
        if rutas[clave] and dentro_de_onedrive(rutas[clave]):
            lista.append(f"«{nombres[clave]}» está dentro de OneDrive ({rutas[clave]}): lo que se guarde ahí sube "
                         "solo a la nube de Microsoft. Mejor una carpeta que no se sincronice.")
    if not en_desarrollo() and dentro_de_onedrive(carpeta_documentos()):
        lista.append("La carpeta «Documentos» de este equipo está dentro de OneDrive. Por eso las exportaciones y "
                     f"los documentos de personal se guardan, si no dices otra cosa, en {carpeta_local()}.")
    return lista


def archivo() -> Path:
    if os.environ.get("CERENGEST_EQUIPO"):
        return Path(os.environ["CERENGEST_EQUIPO"])
    base = Path(os.environ.get("APPDATA") or Path.home())
    return base / NOMBRE / "equipo.json"


def configurado() -> bool:
    """Si alguien ha guardado ya las carpetas de este equipo en «Este equipo»."""
    return "rutas" in _todo()


def _todo() -> dict:
    return json.loads(archivo().read_text(encoding="utf-8")) if archivo().exists() else {}


def _escribir(todo: dict) -> None:
    destino = archivo()
    destino.parent.mkdir(parents=True, exist_ok=True)
    destino.write_text(json.dumps(todo, ensure_ascii=False, indent=2), encoding="utf-8")


def leer_seccion(nombre: str) -> dict:
    """Otros ajustes de este equipo (por ejemplo, «lector»: cómo leer con Claude)."""
    return _todo().get(nombre, {})


def guardar_seccion(nombre: str, valores: dict) -> None:
    todo = _todo()
    todo[nombre] = valores
    _escribir(todo)


def leer() -> dict[str, Path | None]:
    """Rutas de este equipo (las no configuradas, con su valor de partida; las opcionales sin configurar, None)."""
    guardadas = _todo().get("rutas", {})
    partida = {**por_defecto(), **en_ubicacion_anterior()}
    return {r.clave: Path(guardadas[r.clave]) if guardadas.get(r.clave) else partida[r.clave] for r in RUTAS}


def guardar(rutas: dict[str, str]) -> dict[str, Path]:
    """Guarda las rutas de este equipo y crea las carpetas que falten."""
    from .terceros import DatoInvalido

    limpias = {}
    for r in RUTAS:
        texto = (rutas.get(r.clave) or "").strip().strip('"')
        if not texto:
            continue
        ruta = Path(texto).expanduser()
        if not ruta.is_absolute():
            raise DatoInvalido(f"{r.nombre}: escribe la ruta completa (por ejemplo D:\\Dropbox\\CerenGEST).")
        try:
            ruta.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            if r.opcional:   # disco externo: se guarda aunque ahora no esté
                limpias[r.clave] = str(ruta)
                continue
            raise DatoInvalido(f"{r.nombre}: no se puede usar «{ruta}» ({exc}).") from exc
        limpias[r.clave] = str(ruta)
    todo = _todo()
    todo["rutas"] = limpias
    _escribir(todo)
    return leer()


def carpeta_entrada() -> Path:
    """Donde se dejan los documentos recibidos (también desde el móvil)."""
    return leer()["recibidos"] / "Entrada"


def ultima_entidad() -> str | None:
    """La última entidad abierta en este equipo (P5)."""
    return leer_seccion("entidades").get("ultima_entidad")


def anotar_uso(id_entidad: str, momento: str) -> None:
    datos = leer_seccion("entidades")
    usos = dict(datos.get("usos", {}))
    usos[id_entidad] = momento
    guardar_seccion("entidades", {**datos, "ultima_entidad": id_entidad, "usos": usos})


def usos_entidades() -> dict[str, str]:
    return dict(leer_seccion("entidades").get("usos", {}))
