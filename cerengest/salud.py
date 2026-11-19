"""Comprobación de salud de una entidad (P5, tarea 9). Solo informa: no arregla nada.

- El archivo: `quick_check` y `foreign_key_check` (referencias rotas entre tablas).
- La contabilidad: todos los asientos cuadran (debe = haber) y ninguna operación activa ha perdido su asiento.
- Los archivos: documentos generados de los expedientes y documentos recibidos cuyo archivo ya no está.

Se ejecuta sola una vez por semana al abrir la entidad (y a mano con
`python -m cerengest.mantenimiento comprobar --entidad <id>`). Lo encontrado queda en `metadatos` de este equipo
(no se sincroniza) y sale como aviso en Inicio para los socios.
"""

from __future__ import annotations

import json
from datetime import date, timedelta
from pathlib import Path

from .bd import transaccion

DIAS_ENTRE_COMPROBACIONES = 7
CLAVE_FECHA, CLAVE_AVISOS = "salud_fecha", "salud_avisos"   # en `metadatos`, propias de este equipo


def comprobar(con, carpeta_documentos: Path | str | None = None,
              carpeta_recibidos: Path | str | None = None) -> list[str]:
    """Lista de problemas en lenguaje llano (vacía si todo está bien)."""
    from .rutas import dentro_de
    from .terceros import DatoInvalido

    problemas: list[str] = []
    resultado = con.execute("PRAGMA quick_check").fetchone()[0]
    if resultado != "ok":
        problemas.append(f"El archivo de la base no supera la comprobación: {resultado}. Restaura una copia.")
    rotas: dict[str, int] = {}
    for fila in con.execute("PRAGMA foreign_key_check").fetchall():
        rotas[fila[0]] = rotas.get(fila[0], 0) + 1
    for tabla, n in sorted(rotas.items()):
        problemas.append(f"{n} fila(s) de «{tabla}» apuntan a algo que ya no existe.")
    descuadrados = con.execute("""SELECT count(*) FROM (SELECT asiento_id FROM apuntes GROUP BY asiento_id
                                  HAVING sum(debe_cent) <> sum(haber_cent))""").fetchone()[0]
    if descuadrados:
        problemas.append(f"{descuadrados} asiento(s) no cuadran (el debe no es igual al haber).")
    sin_asiento = con.execute("""SELECT count(*) FROM operaciones o WHERE o.estado = 'activa'
                                 AND NOT EXISTS (SELECT 1 FROM asientos a WHERE a.id = o.asiento_id)""").fetchone()[0]
    if sin_asiento:
        problemas.append(f"{sin_asiento} operación(es) activa(s) sin su asiento.")
    if carpeta_documentos and Path(carpeta_documentos).is_dir():
        faltan = []
        for d in con.execute("""SELECT d.archivo, COALESCE(e.carpeta, e.codigo) AS codigo FROM documentos d
                                JOIN expedientes e ON e.id = d.expediente_id"""):
            try:
                existe = dentro_de(carpeta_documentos, Path(d["codigo"]) / d["archivo"]).exists()
            except DatoInvalido:
                existe = False
            if not existe:
                faltan.append(f"{d['codigo']}/{d['archivo']}")
        if faltan:
            problemas.append(f"{len(faltan)} documento(s) de expedientes anotados cuyo archivo no está en este "
                             f"equipo (por ejemplo, {faltan[0]}).")
    if carpeta_recibidos and Path(carpeta_recibidos).is_dir():
        faltan = []
        for d in con.execute("SELECT nombre, ruta FROM documentos_recibidos WHERE estado <> 'descartado'"):
            try:
                existe = dentro_de(carpeta_recibidos, d["ruta"] or "").exists()
            except DatoInvalido:
                existe = False
            if not existe:
                faltan.append(d["nombre"])
        if faltan:
            problemas.append(f"{len(faltan)} documento(s) recibido(s) cuyo archivo no está en este equipo "
                             f"(por ejemplo, {faltan[0]}).")
    return problemas


def _guardar(con, problemas: list[str], hoy: date) -> None:
    with transaccion(con):
        con.executemany("INSERT OR REPLACE INTO metadatos (clave, valor) VALUES (?, ?)",
                        [(CLAVE_FECHA, hoy.isoformat()), (CLAVE_AVISOS, json.dumps(problemas, ensure_ascii=False))])


def comprobar_y_anotar(con, carpeta_documentos=None, carpeta_recibidos=None, hoy: date | None = None) -> list[str]:
    problemas = comprobar(con, carpeta_documentos, carpeta_recibidos)
    _guardar(con, problemas, hoy or date.today())
    return problemas


def comprobar_si_toca(con, carpeta_documentos=None, carpeta_recibidos=None,
                      hoy: date | None = None) -> list[str] | None:
    """Una vez por semana. Devuelve los problemas si ha comprobado; None si no tocaba."""
    hoy = hoy or date.today()
    fila = con.execute("SELECT valor FROM metadatos WHERE clave = ?", (CLAVE_FECHA,)).fetchone()
    try:
        if fila and hoy - date.fromisoformat(fila[0]) < timedelta(days=DIAS_ENTRE_COMPROBACIONES):
            return None
    except ValueError:
        pass
    return comprobar_y_anotar(con, carpeta_documentos, carpeta_recibidos, hoy)


def avisos(con) -> list[str]:
    """Lo encontrado en la última comprobación."""
    fila = con.execute("SELECT valor FROM metadatos WHERE clave = ?", (CLAVE_AVISOS,)).fetchone()
    try:
        return list(json.loads(fila[0])) if fila else []
    except ValueError:
        return []
