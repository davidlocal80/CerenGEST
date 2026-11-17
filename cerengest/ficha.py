"""Ficha de datos generales del expediente: una sola, con versiones (P3B, tarea 3).

Hasta P3B la ficha guardaba valores por fase (básico, ejecución, final de obra). Desde M33 solo hay valores
vigentes (`expediente_datos.fase = ''`) y, cuando se quiere conservar cómo estaba (el proyecto básico que se
presentó, el de ejecución…), se guarda una **versión**: una foto de todos los valores con un motivo.

También decide qué bloques de la ficha se pintan según la categoría del encargo (`con_obra`, `con_urbanismo`) y si
el expediente lleva promotores (`con_promotor`).
"""

from __future__ import annotations

import json
from datetime import date

from .bd import ahora, nuevo_id, transaccion
from .terceros import DatoInvalido

ORDEN_FASES = ("final_obra", "ejecucion", "basico")      # la más avanzada primero
NOMBRE_FASE = {"basico": "Proyecto básico", "ejecucion": "Proyecto de ejecución", "final_obra": "Final de obra"}
# Casillas de partida por categoría: (con_promotor, con_obra, con_urbanismo)
CASILLAS_DE_PARTIDA = {"EDIFICACION": (1, 1, 1), "LICENCIAS": (1, 1, 1), "URBANISMO": (1, 0, 1)}


def vigentes(con, id_expediente: str) -> dict[str, str]:
    return {f["campo"]: f["valor"] for f in con.execute(
        "SELECT campo, valor FROM expediente_datos WHERE expediente_id = ? AND fase = ''", (id_expediente,))}


def versiones(con, id_expediente: str):
    return con.execute("SELECT * FROM ficha_versiones WHERE expediente_id = ? ORDER BY version DESC",
                       (id_expediente,)).fetchall()


def version(con, id_version: str):
    return con.execute("SELECT * FROM ficha_versiones WHERE id = ?", (id_version,)).fetchone()


def _insertar_version(con, id_expediente: str, motivo: str, datos: dict, fecha: str | None = None) -> str:
    n = con.execute("SELECT COALESCE(MAX(version), 0) + 1 FROM ficha_versiones WHERE expediente_id = ?",
                    (id_expediente,)).fetchone()[0]
    id_v = nuevo_id()
    con.execute("INSERT INTO ficha_versiones (id, expediente_id, version, fecha, motivo, datos, creado)"
                " VALUES (?, ?, ?, ?, ?, ?, ?)",
                (id_v, id_expediente, n, fecha or date.today().isoformat(), motivo,
                 json.dumps(datos, ensure_ascii=False, sort_keys=True), ahora()))
    return id_v


def guardar_version(con, id_expediente: str, motivo: str) -> str:
    """Foto de los valores vigentes («Proyecto básico», «Proyecto de ejecución»…)."""
    motivo = (motivo or "").strip()
    if not motivo:
        raise DatoInvalido("Di qué versión es («Proyecto básico», «Proyecto de ejecución»…).", campo="motivo")
    if not con.execute("SELECT 1 FROM expedientes WHERE id = ?", (id_expediente,)).fetchone():
        raise DatoInvalido("Ese expediente no existe.")
    with transaccion(con):
        return _insertar_version(con, id_expediente, motivo, vigentes(con, id_expediente))


def diferencias(con, id_version: str) -> list[dict]:
    """Campos que cambian entre la versión y lo vigente: etiqueta, antes (versión) y ahora."""
    v = version(con, id_version)
    if v is None:
        raise DatoInvalido("Esa versión no existe.")
    antes, ahora_ = json.loads(v["datos"]), vigentes(con, v["expediente_id"])
    etiquetas = {f["campo"]: f["etiqueta"] for f in con.execute("SELECT campo, etiqueta FROM campos_ficha")}
    return [{"campo": c, "etiqueta": etiquetas.get(c, c), "antes": antes.get(c, ""), "ahora": ahora_.get(c, "")}
            for c in sorted(set(antes) | set(ahora_), key=lambda c: etiquetas.get(c, c))
            if antes.get(c, "") != ahora_.get(c, "")]


def casillas(con, categoria: str | None) -> dict[str, bool]:
    """Qué enseña un expediente de esa categoría. Sin categoría (o desconocida), todo."""
    fila = con.execute("SELECT con_promotor, con_obra, con_urbanismo FROM categorias_encargo WHERE codigo = ?",
                       (categoria or "",)).fetchone() if categoria else None
    if fila is None:
        return {"promotor": True, "obra": True, "urbanismo": True}
    return {"promotor": bool(fila[0]), "obra": bool(fila[1]), "urbanismo": bool(fila[2])}


def bloques_visibles(con, categoria: str | None) -> set[str]:
    c = casillas(con, categoria)
    visibles = {b for b, in con.execute("SELECT DISTINCT bloque FROM campos_ficha")}
    if not c["obra"]:
        visibles.discard("obra")
    if not c["urbanismo"]:
        visibles.discard("urbanismo")
    return visibles


def migrar_fases(con) -> None:
    """M33: los valores por fase pasan a versiones y el de la fase más avanzada queda vigente si no había uno."""
    for codigo, (p, o, u) in CASILLAS_DE_PARTIDA.items():
        con.execute("UPDATE categorias_encargo SET con_promotor = ?, con_obra = ?, con_urbanismo = ? WHERE codigo = ?",
                    (p, o, u, codigo))
    expedientes = [e for e, in con.execute(
        "SELECT DISTINCT expediente_id FROM expediente_datos WHERE fase <> '' ORDER BY expediente_id")]
    for id_e in expedientes:
        generales = vigentes(con, id_e)
        por_fase: dict[str, dict] = {}
        for f in con.execute("SELECT campo, fase, valor FROM expediente_datos WHERE expediente_id = ? AND fase <> ''",
                             (id_e,)):
            por_fase.setdefault(f["fase"], {})[f["campo"]] = f["valor"]
        # Una versión por fase con datos, de la menos a la más avanzada, con lo que valía en esa fase.
        for fase in reversed(ORDEN_FASES):
            if fase in por_fase:
                _insertar_version(con, id_e, f"{NOMBRE_FASE[fase]} (de la ficha por fases)",
                                  {**generales, **por_fase[fase]})
        for fase in ORDEN_FASES:
            for campo, valor in por_fase.get(fase, {}).items():
                con.execute("INSERT OR IGNORE INTO expediente_datos (expediente_id, campo, fase, valor, modificado)"
                            " VALUES (?, ?, '', ?, ?)", (id_e, campo, valor, ahora()))
        con.execute("DELETE FROM expediente_datos WHERE expediente_id = ? AND fase <> ''", (id_e,))
