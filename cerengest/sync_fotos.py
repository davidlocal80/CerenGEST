"""Fotos consolidadas de la entidad en la carpeta de sincronización (P6 · A4).

Una foto es una copia completa de la base, cifrada con la clave maestra, en
``<carpeta>/<entidad>/g<generación>/_fotos/<AAAA-MM>_<dispositivo>.cgfoto``. Dentro lleva hasta dónde había leído
cada diario (`sync_lecturas`, incluido el del propio equipo que la hizo) y las versiones de cada campo
(`sync_versiones`), así que un equipo que se une parte de la foto y solo aplica lo posterior.

La escribe un equipo de socio la primera vez que sincroniza cada mes (y, por tanto, al vincular la entidad). Se
conservan las 3 más recientes de cada equipo. Los diarios no se recortan nunca.
"""

from __future__ import annotations

import os
import re
from datetime import date
from pathlib import Path

import sqlcipher3

from . import sincronizacion as sync

EXTENSION = ".cgfoto"
CONSERVAR = 3
_NOMBRE = re.compile(r"^(?P<mes>\d{4}-\d{2})_(?P<disp>[a-z0-9][a-z0-9_-]{0,63})\.cgfoto$")
_GENERACION = re.compile(r"^g([1-9][0-9]{0,5})$")
# De `metadatos`, lo propio de un equipo no va en la foto salvo esto (el resto es de quien la hizo).
_LOCALES_EN_LA_FOTO = ("version_esquema", "huella_maestra")


def _clave_sql(clave: bytes) -> str:
    return f"\"x'{clave.hex()}'\""


def carpeta(carpeta_generacion: Path) -> Path:
    return carpeta_generacion / "_fotos"


def generacion_actual(carpeta_entidad: Path) -> int:
    """La generación más alta que hay en la carpeta de la entidad (1 si no hay ninguna)."""
    numeros = [int(m[1]) for d in carpeta_entidad.iterdir() if d.is_dir() and (m := _GENERACION.match(d.name))] \
        if carpeta_entidad.is_dir() else []
    return max(numeros, default=1)


def _fotos(carpeta_generacion: Path) -> list[tuple[str, str, Path]]:
    """(mes, dispositivo, ruta) de las fotos válidas."""
    destino = carpeta(carpeta_generacion)
    if not destino.is_dir():
        return []
    return [(m["mes"], m["disp"], r) for r in destino.iterdir() if (m := _NOMBRE.match(r.name))]


def toca(cfg: sync.Config, hoy: date | None = None) -> bool:
    """¿Falta la foto de este mes de este equipo?"""
    mes = f"{(hoy or date.today()):%Y-%m}"
    return not (carpeta(cfg.carpeta_generacion) / f"{mes}_{cfg.dispositivo}{EXTENSION}").exists()


def hacer(con, cfg: sync.Config, maestra: bytes, hoy: date | None = None) -> Path:
    """Escribe la foto de este mes de este equipo. Llamar justo después de sincronizar (con lo propio enviado)."""
    destino = carpeta(cfg.carpeta_generacion)
    destino.mkdir(parents=True, exist_ok=True)
    final = destino / f"{(hoy or date.today()):%Y-%m}_{cfg.dispositivo}{EXTENSION}"
    temporal = final.with_name(final.name + ".tmp")
    temporal.unlink(missing_ok=True)
    seq = int(sync._meta(con, "sync_seq") or 0)
    propio = (f"{cfg.usuario}/{cfg.dispositivo}{sync.EXTENSION_DIARIO}",
              cfg.diario_propio.stat().st_size if seq else 0, seq, sync._meta(con, "sync_hash"))
    copia = sqlcipher3.connect(str(temporal), isolation_level=None)
    try:
        copia.execute(f"PRAGMA key = {_clave_sql(maestra)}")
        con.backup(copia)               # copia coherente aunque la base esté en uso
        copia.execute("BEGIN")
        copia.execute("UPDATE sync_control SET aplicando = 1")
        conservar = ", ".join(f"'{c}'" for c in (*sync.METADATOS_SINCRONIZADOS, *_LOCALES_EN_LA_FOTO))
        copia.execute(f"DELETE FROM metadatos WHERE clave NOT IN ({conservar})")
        for tabla in ("sync_cambios", "sync_avisos"):
            copia.execute(f"DELETE FROM {tabla}")
        # el diario de quien hace la foto, leído hasta donde está escrito
        copia.execute("INSERT INTO sync_lecturas (archivo, posicion, seq, hash) VALUES (?, ?, ?, ?)"
                      " ON CONFLICT(archivo) DO UPDATE SET posicion = excluded.posicion, seq = excluded.seq,"
                      " hash = excluded.hash", propio)
        copia.execute("UPDATE sync_control SET aplicando = 0")
        copia.execute("COMMIT")
        if copia.execute("PRAGMA quick_check").fetchone()[0] != "ok":
            raise sync.ErrorSincronizacion("La foto de la entidad no supera la verificación.")
    except BaseException:
        copia.close()
        temporal.unlink(missing_ok=True)
        raise
    copia.close()
    os.replace(temporal, final)
    podar(cfg.carpeta_generacion)
    return final


def podar(carpeta_generacion: Path) -> list[Path]:
    """Deja las `CONSERVAR` fotos más recientes de cada equipo."""
    por_equipo: dict[str, list[tuple[str, Path]]] = {}
    for mes, disp, ruta in _fotos(carpeta_generacion):
        por_equipo.setdefault(disp, []).append((mes, ruta))
    quitadas = []
    for lista in por_equipo.values():
        for _, ruta in sorted(lista, reverse=True)[CONSERVAR:]:
            ruta.unlink(missing_ok=True)
            quitadas.append(ruta)
    return quitadas


def mas_recientes(carpeta_generacion: Path) -> list[Path]:
    """Las fotos, de la más reciente a la más antigua (por mes y, dentro del mes, por fecha del archivo)."""
    return [r for _, _, r in sorted(_fotos(carpeta_generacion), key=lambda f: (f[0], f[2].stat().st_mtime),
                                    reverse=True)]
