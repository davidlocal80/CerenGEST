"""Rutas de este equipo.

Cada ordenador tiene su propia estructura de carpetas (dónde está Dropbox, dónde guarda cada
uno los expedientes...). Las rutas se guardan en un archivo de este equipo, fuera de la base
de datos y sin sincronizar: %APPDATA%\\CerenGEST\\equipo.json (o la ruta de la variable de
entorno CERENGEST_EQUIPO, para pruebas).

Si una ruta no está configurada se usa la de siempre, dentro de la carpeta del programa.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]


@dataclass(frozen=True)
class Ruta:
    clave: str
    nombre: str
    ayuda: str
    defecto: Path | None     # None: opcional (vacía, no se usa)


RUTAS = [
    Ruta("datos", "Datos (bases cifradas de las entidades)",
         "Carpeta local con las bases de CEREN y de las demás entidades. No debe estar dentro de Dropbox: "
         "por Dropbox solo viajan los diarios de cambios.", RAIZ / "datos"),
    Ruta("sincronizacion", "Sincronización (Dropbox)",
         "Carpeta de Dropbox donde cada equipo deja sus diarios de cambios cifrados.", RAIZ / "sincronizacion"),
    Ruta("recibidos", "Facturas y tickets recibidos (Dropbox)",
         "Carpeta de Dropbox para los documentos recibidos. Dentro, «Entrada» es donde se dejan los PDF y las fotos "
         "(también desde el móvil); CerenGEST los recoge y los archiva por años.", RAIZ / "recibidos"),
    Ruta("expedientes", "Carpetas de los expedientes",
         "Carpeta raíz donde están (o se crearán) las carpetas de cada expediente, con sus documentos.",
         RAIZ / "exportaciones" / "documentos"),
    Ruta("plantillas", "Plantillas Word",
         "Plantillas del estudio para presupuestos, hojas de encargo y proformas.", RAIZ / "plantillas"),
    Ruta("copias", "Copias de seguridad",
         "Copias cifradas diarias, semanales y mensuales. Mejor en un disco distinto o en la nube.", RAIZ / "copias"),
    Ruta("copias2", "Segunda carpeta de copias (opcional)",
         "Cada copia diaria se duplica aquí: un disco externo o una segunda nube. Si no está disponible (disco "
         "desenchufado), se avisa y se sigue. Vacía: sin segunda carpeta.", None),
    Ruta("exportaciones", "Exportaciones e informes",
         "Libros en Excel, informes de migración, exportaciones en abierto.", RAIZ / "exportaciones"),
    Ruta("personal", "Documentos de personal",
         "Contratos y convenios de prácticas (P13). Aparte de las carpetas de los expedientes; mejor fuera de las "
         "carpetas compartidas.", RAIZ / "personal"),
]
CLAVES = [r.clave for r in RUTAS]


def archivo() -> Path:
    if os.environ.get("CERENGEST_EQUIPO"):
        return Path(os.environ["CERENGEST_EQUIPO"])
    base = Path(os.environ.get("APPDATA") or Path.home())
    return base / "CerenGEST" / "equipo.json"


def configurado() -> bool:
    return archivo().exists()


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
    """Rutas de este equipo (las no configuradas, con su valor de siempre; las opcionales sin configurar, None)."""
    guardadas = _todo().get("rutas", {})
    return {r.clave: Path(guardadas[r.clave]) if guardadas.get(r.clave) else r.defecto for r in RUTAS}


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
            if r.defecto is None:   # opcional (disco externo): se guarda aunque ahora no esté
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

