"""Seguimiento de encargos (P9): pasos por tipo de encargo, plazos y trámites.

Todo cuelga de un expediente y es del módulo `obra` («Seguimiento de encargos»), así que un colaborador con el
expediente asignado lo ve y lo lleva en su propio equipo.

- **Pasos:** cada categoría tiene una lista de partida (`pasos_plantilla`, editable en Datos del estudio). Cuando el
  expediente pasa a encargo se copia a `expediente_pasos`; ahí se marcan y se añaden pasos propios.
- **Plazos:** licencia, visado, caducidad, entrega, requerimiento u otro, con aviso unos días antes (Inicio, ficha y
  agenda, y por ella Google Calendar).
- **Trámites:** organismo, asunto, estado y próxima revisión.
"""

from __future__ import annotations

from datetime import date

from .bd import ahora, id_fijo, nuevo_id, transaccion, usuario_actual
from .terceros import DatoInvalido

# Listas de partida (propuesta aprobada por David el 19/11/2026; se cambian en Datos del estudio).
PASOS_INICIALES = {
    "EDIFICACION": ["Toma de datos y visita", "Estado actual", "Consulta urbanística", "Anteproyecto aprobado",
                    "Proyecto básico entregado", "Licencia solicitada", "Licencia concedida",
                    "Proyecto de ejecución entregado", "Visado", "Acta de replanteo",
                    "Comunicaciones de dirección de obra y de coordinación", "Fin de obra",
                    "Certificado final de obra y documentación final", "Libro del edificio"],
    "CEE": ["Visita y toma de datos", "Cálculo", "Certificado firmado", "Registro en la Junta", "Etiqueta entregada"],
    "ITE_IEE": ["Visita de inspección", "Informe", "Registro en el Ayuntamiento", "Entrega al cliente"],
    "LICENCIAS": ["Documentación técnica", "Presentación", "Requerimientos", "Licencia o comunicación aceptada"],
}
_GENERICOS = ["Documentación previa", "Borrador", "Revisión con el cliente", "Entrega"]
for _c in ("URBANISMO", "INFORMES", "DOCENCIA", "CONCURSOS", "BREEAM", "OTROS"):
    PASOS_INICIALES[_c] = _GENERICOS


def sembrar(con) -> None:
    for categoria, pasos in PASOS_INICIALES.items():
        for orden, texto in enumerate(pasos, start=1):
            con.execute("INSERT OR IGNORE INTO pasos_plantilla (id, categoria, orden, texto) VALUES (?, ?, ?, ?)",
                        (id_fijo("paso", categoria, str(orden)), categoria, orden * 10, texto))


# --- Plantillas de pasos ------------------------------------------------------------------------------------------

def plantilla(con, categoria: str | None) -> list[str]:
    filas = con.execute("SELECT texto FROM pasos_plantilla WHERE categoria = ? AND activo = 1 ORDER BY orden",
                        (categoria or "OTROS",)).fetchall()
    if not filas and categoria:
        filas = con.execute("SELECT texto FROM pasos_plantilla WHERE categoria = 'OTROS' AND activo = 1"
                            " ORDER BY orden").fetchall()
    return [f[0] for f in filas]


def guardar_plantilla(con, categoria: str, texto: str) -> None:
    """La lista entera de una categoría, un paso por línea. Los que se quitan dejan de ofrecerse (no se borran:
    pueden venir de otro equipo)."""
    if not con.execute("SELECT 1 FROM categorias_encargo WHERE codigo = ?", (categoria,)).fetchone():
        raise DatoInvalido("No existe esa categoría.")
    lineas = [l.strip() for l in (texto or "").splitlines() if l.strip()]
    if any(len(l) > 200 for l in lineas):
        raise DatoInvalido("Cada paso en una línea de menos de 200 letras.", campo="pasos")
    with transaccion(con):
        con.execute("UPDATE pasos_plantilla SET activo = 0 WHERE categoria = ?", (categoria,))
        for orden, linea in enumerate(lineas, start=1):
            id_p = id_fijo("paso", categoria, str(orden))
            con.execute("""INSERT INTO pasos_plantilla (id, categoria, orden, texto, activo) VALUES (?, ?, ?, ?, 1)
                           ON CONFLICT(id) DO UPDATE SET texto = excluded.texto, orden = excluded.orden, activo = 1""",
                        (id_p, categoria, orden * 10, linea))


def plantillas(con) -> list[dict]:
    return [{"codigo": c["codigo"], "nombre": c["nombre"], "pasos": plantilla(con, c["codigo"])}
            for c in con.execute("SELECT codigo, nombre FROM categorias_encargo ORDER BY orden, nombre")]


# --- Pasos del expediente ------------------------------------------------------------------------------------------

def copiar_pasos(con, id_expediente: str) -> int:
    """Copia la lista de su categoría si el expediente aún no tiene pasos. Devuelve cuántos ha copiado."""
    e = con.execute("SELECT categoria FROM expedientes WHERE id = ?", (id_expediente,)).fetchone()
    if e is None:
        raise DatoInvalido("No existe ese expediente.")
    with transaccion(con):
        if con.execute("SELECT 1 FROM expediente_pasos WHERE expediente_id = ?", (id_expediente,)).fetchone():
            return 0
        lista = plantilla(con, e["categoria"])
        for orden, texto in enumerate(lista, start=1):
            con.execute("INSERT INTO expediente_pasos (id, expediente_id, orden, texto, hecho, creado)"
                        " VALUES (?, ?, ?, ?, 0, ?)", (nuevo_id(), id_expediente, orden * 10, texto, ahora()))
    return len(lista)


def pasos(con, id_expediente: str):
    return con.execute("SELECT * FROM expediente_pasos WHERE expediente_id = ? AND anulado = 0 ORDER BY orden, creado",
                       (id_expediente,)).fetchall()


def anadir_paso(con, id_expediente: str, texto: str) -> str:
    texto = (texto or "").strip()
    if not texto:
        raise DatoInvalido("Escribe el paso.", campo="texto")
    if not con.execute("SELECT 1 FROM expedientes WHERE id = ?", (id_expediente,)).fetchone():
        raise DatoInvalido("No existe ese expediente.")
    id_p = nuevo_id()
    with transaccion(con):
        orden = con.execute("SELECT COALESCE(MAX(orden), 0) + 10 FROM expediente_pasos WHERE expediente_id = ?",
                            (id_expediente,)).fetchone()[0]
        con.execute("INSERT INTO expediente_pasos (id, expediente_id, orden, texto, hecho, creado)"
                    " VALUES (?, ?, ?, ?, 0, ?)", (id_p, id_expediente, orden, texto, ahora()))
    return id_p


def _paso(con, id_paso: str):
    p = con.execute("SELECT * FROM expediente_pasos WHERE id = ?", (id_paso,)).fetchone()
    if p is None:
        raise DatoInvalido("No existe ese paso.")
    return p


def marcar_paso(con, id_paso: str, hecho: bool, fecha: str | None = None, nota: str | None = None) -> None:
    _paso(con, id_paso)
    fecha = (fecha or date.today().isoformat()) if hecho else None
    if fecha:
        try:
            date.fromisoformat(fecha)
        except ValueError as ex:
            raise DatoInvalido("Fecha no válida.", campo="fecha") from ex
    with transaccion(con):
        con.execute("UPDATE expediente_pasos SET hecho = ?, fecha = ?, usuario_id = ?, nota = COALESCE(?, nota),"
                    " modificado = ? WHERE id = ?",
                    (int(hecho), fecha, usuario_actual.get() if hecho else None, (nota or "").strip() or None,
                     ahora(), id_paso))


def quitar_paso(con, id_paso: str) -> None:
    """Un paso que no aplica a este encargo: deja de verse (no se borra)."""
    _paso(con, id_paso)
    with transaccion(con):
        con.execute("UPDATE expediente_pasos SET anulado = 1, modificado = ? WHERE id = ?", (ahora(), id_paso))


def proximo_paso(con, id_expediente: str):
    return con.execute("SELECT * FROM expediente_pasos WHERE expediente_id = ? AND anulado = 0 AND hecho = 0"
                       " ORDER BY orden, creado LIMIT 1", (id_expediente,)).fetchone()


# --- Resumen para «Control de encargos» -----------------------------------------------------------------------------

def resumen(con, id_expediente: str, hoy: date | None = None) -> dict:
    """Próxima acción del encargo. `orden` pone arriba lo que tiene algo vencido."""
    hoy = hoy or date.today()
    todos = pasos(con, id_expediente)
    return {"proximo_paso": proximo_paso(con, id_expediente), "hechos": sum(1 for p in todos if p["hecho"]),
            "total": len(todos), "orden": 1}
