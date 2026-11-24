"""Llevar la vivienda afecta de un socio de la comunidad a su propia entidad (P15).

Los gastos de la vivienda de un socio no son de la comunidad: los deduce él. Mientras no tenía entidad se anotaban
en la de la comunidad; ahora pasan a la suya, una sola vez, con el mismo archivo cifrado del vínculo entre las dos
(`imputaciones.cifrar`). Desde ese día la comunidad ya no admite recibos de ese socio; lo anotado se conserva allí
para consulta.

En la entidad del socio lo traído entra como «todo para la comunidad» (era lo que se anotaba allí); el reparto con su
actividad propia lo fija él con una afectación nueva.
"""

from __future__ import annotations

import re
from datetime import date
from pathlib import Path

from . import imputaciones as imp
from . import operaciones as op
from .bd import transaccion
from .terceros import DatoInvalido

TITULAR = "titular"      # en la entidad de una persona, de quién es la vivienda (no hay socios)


def traspasada(con, socio: str) -> str | None:
    """Día en que la vivienda de ese socio pasó a su entidad (None: se sigue llevando en la comunidad)."""
    fila = con.execute("SELECT MAX(vivienda_traspasada) FROM vinculos_entidad WHERE papel = 'comunidad' AND socio = ?",
                       (socio,)).fetchone()
    return fila[0] if fila else None


def nombre_archivo(socio: str) -> str:
    quien = re.sub(r"[^a-z0-9_]", "", socio.removeprefix("socio_")) or "socio"
    return f"vivienda_{quien}{imp.EXTENSION}"


def exportar(con, socio: str, carpeta: Path | str | None, hoy: date | None = None) -> dict:
    """En la comunidad: escribe el archivo con la vivienda afecta y los recibos de ese socio para su entidad y deja
    de admitir los suyos aquí. Se puede repetir (rehace el archivo). Devuelve {"ruta", "afectaciones", "gastos"}."""
    if op.es_persona(con):
        raise DatoInvalido("Esto se hace en la comunidad: en tu entidad, tráela.")
    vinculo = imp.vinculo_de_socio(con, socio)
    if vinculo is None:
        raise DatoInvalido("Antes hay que vincular la entidad de ese socio (Modelos de impuestos → Imputación).")
    if not carpeta:
        raise DatoInvalido("Este equipo no tiene carpeta de exportaciones.")
    afectaciones = [dict(f) for f in con.execute(
        "SELECT id, m2_total, m2_afectos, desde, hasta, notas, creado FROM viviendas_afectas WHERE socio = ?"
        " ORDER BY desde", (socio,))]
    gastos = [dict(f) for f in con.execute(
        "SELECT id, fecha, concepto, clase, importe_cent, deducible_cent, creado FROM gastos_vivienda"
        " WHERE socio = ? AND estado = 'activo' ORDER BY fecha", (socio,))]
    if not afectaciones and not gastos:
        raise DatoInvalido("Ese socio no tiene vivienda afecta ni recibos anotados aquí: no hay nada que llevar.")
    destino = Path(carpeta) / imp.SUBCARPETA
    destino.mkdir(parents=True, exist_ok=True)
    ruta = destino / nombre_archivo(socio)
    ruta.write_bytes(imp.cifrar(vinculo, {"clase": "vivienda", "afectaciones": afectaciones, "gastos": gastos}))
    with transaccion(con):
        con.execute("UPDATE vinculos_entidad SET vivienda_traspasada = ? WHERE id = ? AND vivienda_traspasada IS NULL",
                    ((hoy or date.today()).isoformat(), vinculo["id"]))
    return {"ruta": ruta, "afectaciones": len(afectaciones), "gastos": len(gastos)}


def importar(con, crudo: bytes) -> dict:
    """En la entidad del socio: trae su vivienda y sus recibos de la comunidad. Lo ya traído no se duplica."""
    if not op.es_persona(con):
        raise DatoInvalido("La vivienda se trae en la entidad del socio.")
    _, contenido = imp.descifrar(con, crudo, "socio")
    if contenido.get("clase") != "vivienda":
        raise DatoInvalido("Ese archivo no es el de la vivienda.")
    nuevas = {"afectaciones": 0, "gastos": 0}
    with transaccion(con):
        for a in contenido["afectaciones"]:
            nuevas["afectaciones"] += con.execute(
                "INSERT OR IGNORE INTO viviendas_afectas (id, socio, m2_total, m2_afectos, desde, hasta, notas, creado,"
                " pct_comunidad) VALUES (?, ?, ?, ?, ?, ?, ?, ?, '100')",
                (a["id"], TITULAR, a["m2_total"], a["m2_afectos"], a["desde"], a["hasta"], a["notas"],
                 a["creado"])).rowcount
        for g in contenido["gastos"]:
            nuevas["gastos"] += con.execute(
                "INSERT OR IGNORE INTO gastos_vivienda (id, socio, fecha, concepto, clase, importe_cent, deducible_cent,"
                " deducible_comunidad_cent, creado) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (g["id"], TITULAR, g["fecha"], g["concepto"], g["clase"], g["importe_cent"], g["deducible_cent"],
                 g["deducible_cent"], g["creado"])).rowcount
    return nuevas


def en_carpeta(con, carpeta: Path | str | None) -> list[dict]:
    """Archivos de vivienda de la carpeta de exportaciones que son para esta entidad. Solo lee."""
    if not carpeta or not (Path(carpeta) / imp.SUBCARPETA).is_dir():
        return []
    salida = []
    for ruta in sorted((Path(carpeta) / imp.SUBCARPETA).glob(f"vivienda_*{imp.EXTENSION}")):
        try:
            vinculo, contenido = imp.descifrar(con, ruta.read_bytes(), "socio")
        except (DatoInvalido, OSError):
            continue
        if contenido.get("clase") != "vivienda":
            continue
        ids = [g["id"] for g in contenido["gastos"]] + [a["id"] for a in contenido["afectaciones"]]
        huecos = ", ".join("?" for _ in ids)
        ya = con.execute(f"SELECT (SELECT count(*) FROM gastos_vivienda WHERE id IN ({huecos}))"
                         f" + (SELECT count(*) FROM viviendas_afectas WHERE id IN ({huecos}))", ids + ids).fetchone()[0]
        salida.append({"archivo": ruta.name, "comunidad": vinculo["nombre"], "gastos": len(contenido["gastos"]),
                       "afectaciones": len(contenido["afectaciones"]), "traida": ya >= len(ids)})
    return salida


def importar_de_carpeta(con, carpeta: Path | str | None, archivo: str) -> dict:
    from . import rutas

    if not carpeta:
        raise DatoInvalido("Este equipo no tiene carpeta de exportaciones.")
    ruta = rutas.dentro_de(Path(carpeta) / imp.SUBCARPETA, rutas.nombre_simple(archivo, {imp.EXTENSION}))
    if not ruta.is_file():
        raise DatoInvalido("Ese archivo ya no está en la carpeta de exportaciones.")
    return importar(con, ruta.read_bytes())
