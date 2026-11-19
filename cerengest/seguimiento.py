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

from datetime import date, timedelta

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
    hoy_iso = (hoy or date.today()).isoformat()
    todos = pasos(con, id_expediente)
    plazo = con.execute("SELECT * FROM plazos WHERE expediente_id = ? AND estado = 'pendiente' ORDER BY fecha LIMIT 1",
                        (id_expediente,)).fetchone()
    tramite = con.execute("SELECT * FROM tramites WHERE expediente_id = ? AND estado IN ('preparando', 'presentado',"
                          " 'requerimiento') AND proxima_revision IS NOT NULL ORDER BY proxima_revision LIMIT 1",
                          (id_expediente,)).fetchone()
    visita = con.execute("SELECT fecha, proxima_visita FROM obra_diario WHERE expediente_id = ? AND clase = 'visita'"
                         " ORDER BY fecha DESC, creado DESC LIMIT 1", (id_expediente,)).fetchone()
    vencido = bool(plazo and plazo["fecha"] < hoy_iso or tramite and tramite["proxima_revision"] < hoy_iso
                   or visita and visita["proxima_visita"] and visita["proxima_visita"] < hoy_iso)
    return {"proximo_paso": proximo_paso(con, id_expediente), "hechos": sum(1 for p in todos if p["hecho"]),
            "total": len(todos), "plazo": plazo, "tramite": tramite, "visita": visita, "vencido": vencido,
            "orden": 0 if vencido else 1}


# --- Plazos ----------------------------------------------------------------------------------------------------------

CLASES_PLAZO = {"licencia": "Licencia", "visado": "Visado", "caducidad": "Caducidad", "entrega": "Entrega",
                "requerimiento": "Requerimiento", "otro": "Otro"}
ESTADOS_PLAZO = {"pendiente": "Pendiente", "cumplido": "Cumplido", "anulado": "Anulado"}


def _fecha(texto: str | None, campo: str, obligatoria: bool = True) -> str | None:
    texto = (texto or "").strip()
    if not texto:
        if obligatoria:
            raise DatoInvalido("Falta la fecha.", campo=campo)
        return None
    try:
        return date.fromisoformat(texto).isoformat()
    except ValueError as ex:
        raise DatoInvalido("Fecha no válida.", campo=campo) from ex


def _expediente(con, id_expediente: str) -> None:
    if not con.execute("SELECT 1 FROM expedientes WHERE id = ?", (id_expediente,)).fetchone():
        raise DatoInvalido("No existe ese expediente.")


def crear_plazo(con, id_expediente: str, clase: str, descripcion: str, fecha: str, aviso_dias=7,
                nota: str | None = None) -> str:
    _expediente(con, id_expediente)
    if clase not in CLASES_PLAZO:
        raise DatoInvalido("Elige la clase de plazo.", campo="clase")
    descripcion = (descripcion or "").strip()
    if not descripcion:
        raise DatoInvalido("Di de qué es el plazo.", campo="descripcion")
    try:
        aviso = int(str(aviso_dias).strip() or 0)
    except ValueError as ex:
        raise DatoInvalido("Los días de aviso son un número.", campo="aviso_dias") from ex
    if not 0 <= aviso <= 365:
        raise DatoInvalido("Los días de aviso van de 0 a 365.", campo="aviso_dias")
    id_p = nuevo_id()
    with transaccion(con):
        con.execute("INSERT INTO plazos (id, expediente_id, clase, descripcion, fecha, aviso_dias, estado, nota,"
                    " creado) VALUES (?, ?, ?, ?, ?, ?, 'pendiente', ?, ?)",
                    (id_p, id_expediente, clase, descripcion, _fecha(fecha, "fecha"), aviso,
                     (nota or "").strip() or None, ahora()))
    return id_p


def cambiar_plazo(con, id_plazo: str, estado: str) -> None:
    if estado not in ESTADOS_PLAZO:
        raise DatoInvalido("Estado de plazo desconocido.")
    if not con.execute("SELECT 1 FROM plazos WHERE id = ?", (id_plazo,)).fetchone():
        raise DatoInvalido("No existe ese plazo.")
    with transaccion(con):
        con.execute("UPDATE plazos SET estado = ?, modificado = ? WHERE id = ?", (estado, ahora(), id_plazo))


def plazos(con, id_expediente: str):
    return con.execute("SELECT * FROM plazos WHERE expediente_id = ? AND estado <> 'anulado'"
                       " ORDER BY estado = 'cumplido', fecha", (id_expediente,)).fetchall()


# --- Trámites --------------------------------------------------------------------------------------------------------

ESTADOS_TRAMITE = {"preparando": "Preparando", "presentado": "Presentado", "requerimiento": "Con requerimiento",
                   "resuelto": "Resuelto", "archivado": "Archivado"}
ABIERTOS = ("preparando", "presentado", "requerimiento")


def crear_tramite(con, id_expediente: str, organismo: str, asunto: str, *, estado: str = "preparando",
                  fecha_presentacion: str | None = None, numero_registro: str | None = None,
                  proxima_revision: str | None = None, nota: str | None = None) -> str:
    _expediente(con, id_expediente)
    organismo, asunto = (organismo or "").strip(), (asunto or "").strip()
    if not organismo:
        raise DatoInvalido("¿Ante qué organismo? (Ayuntamiento de…, colegio, Junta…)", campo="organismo")
    if not asunto:
        raise DatoInvalido("Di qué se tramita.", campo="asunto")
    if estado not in ESTADOS_TRAMITE:
        raise DatoInvalido("Estado de trámite desconocido.", campo="estado")
    id_t = nuevo_id()
    with transaccion(con):
        con.execute("INSERT INTO tramites (id, expediente_id, organismo, asunto, estado, fecha_presentacion,"
                    " numero_registro, proxima_revision, nota, creado) VALUES (?,?,?,?,?,?,?,?,?,?)",
                    (id_t, id_expediente, organismo, asunto, estado,
                     _fecha(fecha_presentacion, "fecha_presentacion", False), (numero_registro or "").strip() or None,
                     _fecha(proxima_revision, "proxima_revision", False), (nota or "").strip() or None, ahora()))
    return id_t


def actualizar_tramite(con, id_tramite: str, *, estado: str, fecha_presentacion: str | None = None,
                       numero_registro: str | None = None, proxima_revision: str | None = None,
                       nota: str | None = None) -> None:
    if not con.execute("SELECT 1 FROM tramites WHERE id = ?", (id_tramite,)).fetchone():
        raise DatoInvalido("No existe ese trámite.")
    if estado not in ESTADOS_TRAMITE:
        raise DatoInvalido("Estado de trámite desconocido.", campo="estado")
    revision = _fecha(proxima_revision, "proxima_revision", False)
    with transaccion(con):
        con.execute("UPDATE tramites SET estado = ?, fecha_presentacion = ?, numero_registro = ?,"
                    " proxima_revision = ?, nota = ?, modificado = ? WHERE id = ?",
                    (estado, _fecha(fecha_presentacion, "fecha_presentacion", False),
                     (numero_registro or "").strip() or None, revision if estado in ABIERTOS else None,
                     (nota or "").strip() or None, ahora(), id_tramite))


def tramites(con, id_expediente: str):
    return con.execute("SELECT * FROM tramites WHERE expediente_id = ?"
                       " ORDER BY estado NOT IN ('preparando', 'presentado', 'requerimiento'), proxima_revision, creado",
                       (id_expediente,)).fetchall()


# --- Pendientes de todos los encargos (pantalla «Plazos y trámites») -------------------------------------------------

def plazos_pendientes(con, filtro: str = "", params=(), hasta: date | None = None):
    hasta = hasta or date.today() + timedelta(days=90)
    return con.execute(
        f"""SELECT p.*, e.codigo, e.titulo FROM plazos p JOIN expedientes e ON e.id = p.expediente_id
            WHERE p.estado = 'pendiente' AND p.fecha <= ?{filtro} ORDER BY p.fecha""",
        [hasta.isoformat(), *params]).fetchall()


def tramites_abiertos(con, filtro: str = "", params=()):
    return con.execute(
        f"""SELECT t.*, e.codigo, e.titulo FROM tramites t JOIN expedientes e ON e.id = t.expediente_id
            WHERE t.estado IN ('preparando', 'presentado', 'requerimiento'){filtro}
            ORDER BY t.proxima_revision IS NULL, t.proxima_revision, e.codigo""", list(params)).fetchall()


# --- Facturación por hitos ligados a pasos (tarea 7) -------------------------------------------------------------------

def ligar_hito(con, id_hito: str, id_paso: str | None) -> None:
    """Liga un hito de facturación a un paso: al marcar el paso sale «Toca facturar el hito». Nada se crea solo."""
    h = con.execute("SELECT expediente_id FROM hitos_facturacion WHERE id = ?", (id_hito,)).fetchone()
    if h is None:
        raise DatoInvalido("No existe ese hito.")
    if id_paso:
        p = con.execute("SELECT expediente_id FROM expediente_pasos WHERE id = ?", (id_paso,)).fetchone()
        if p is None or p[0] != h[0]:
            raise DatoInvalido("Ese paso no es de este expediente.", campo="paso")
    with transaccion(con):
        con.execute("UPDATE hitos_facturacion SET paso_id = ? WHERE id = ?", (id_paso or None, id_hito))


def hitos_del_expediente(con, id_expediente: str):
    return con.execute("SELECT h.*, p.texto AS paso, p.hecho AS paso_hecho FROM hitos_facturacion h"
                       " LEFT JOIN expediente_pasos p ON p.id = h.paso_id"
                       " WHERE h.expediente_id = ? AND h.estado = 'pendiente' ORDER BY h.orden",
                       (id_expediente,)).fetchall()


def hitos_por_facturar(con, filtro: str = "", params=()) -> list[dict]:
    """Hitos pendientes cuyo paso ya está hecho: «Toca facturar el hito X (importe)», con su IVA."""
    from decimal import ROUND_HALF_UP, Decimal

    filas = con.execute(
        f"""SELECT h.id, h.nombre AS hito, h.importe_cent, h.expediente_id, e.codigo, e.titulo, t.nombre AS cliente,
                   p.texto AS paso, p.fecha, pr.base_cent AS p_base, pr.iva_cent AS p_iva
            FROM hitos_facturacion h JOIN expediente_pasos p ON p.id = h.paso_id
            JOIN expedientes e ON e.id = h.expediente_id LEFT JOIN terceros t ON t.id = e.cliente_id
            LEFT JOIN presupuestos pr ON pr.id = h.presupuesto_id
            WHERE h.estado = 'pendiente' AND p.hecho = 1 AND p.anulado = 0{filtro}
            ORDER BY p.fecha, e.codigo""", list(params)).fetchall()
    resultado = []
    for f in filas:
        tipo = Decimal(f["p_iva"]) / Decimal(f["p_base"]) if f["p_base"] else Decimal("0.21")
        iva = int((Decimal(f["importe_cent"]) * tipo).quantize(Decimal(1), rounding=ROUND_HALF_UP))
        resultado.append({**dict(f), "iva_cent": iva, "total_cent": f["importe_cent"] + iva})
    return resultado


# --- Obras para el seguro de RC (tarea 8) -------------------------------------------------------------------------------

def _texto_ficha(valor: str | None) -> str:
    return (valor or "").replace("_", " ").strip()


def propuesta_rc(con, id_expediente: str, anio: int) -> dict:
    """Lo que se sabe para la declaración: de la ficha (PEM, intervención, uso, superficie, municipio), del visado
    (plazo de visado cumplido o paso «Visado» hecho) y de las fechas de la obra."""
    from decimal import Decimal, InvalidOperation

    from . import ficha

    f = ficha.vigentes(con, id_expediente)
    o = con.execute("SELECT * FROM obras WHERE expediente_id = ?", (id_expediente,)).fetchone()
    visado = con.execute("SELECT fecha FROM plazos WHERE expediente_id = ? AND clase = 'visado' AND estado = 'cumplido'"
                         " ORDER BY fecha DESC LIMIT 1", (id_expediente,)).fetchone()
    if visado is None:
        visado = con.execute("SELECT fecha FROM expediente_pasos WHERE expediente_id = ? AND hecho = 1 AND anulado = 0"
                             " AND lower(texto) LIKE '%visado%' ORDER BY fecha DESC LIMIT 1",
                             (id_expediente,)).fetchone()
    try:
        pem = int(Decimal(str(f.get("obra.pem") or "")).scaleb(2)) if f.get("obra.pem") else None
    except InvalidOperation:
        pem = None
    return {"anio": anio, "pem_cent": pem, "fecha_visado": visado[0] if visado else None,
            "fecha_inicio": o["fecha_inicio"] if o else None, "fecha_fin": o["fecha_fin"] if o else None,
            "coautoria_pct": "100", "clase_intervencion": _texto_ficha(f.get("obra.tipo_intervencion")),
            "uso": _texto_ficha(f.get("obra.uso")), "superficie": f.get("obra.sup_construida") or "",
            "municipio": f.get("emplazamiento.municipio") or ""}


def guardar_rc(con, id_expediente: str, datos: dict, id_rc: str | None = None) -> str:
    """Crea o corrige la fila de una obra en la declaración del año."""
    from decimal import Decimal, InvalidOperation

    if not con.execute("SELECT 1 FROM expedientes WHERE id = ?", (id_expediente,)).fetchone():
        raise DatoInvalido("No existe ese expediente.")
    try:
        anio = int(datos.get("anio") or 0)
    except (TypeError, ValueError) as ex:
        raise DatoInvalido("Año no válido.", campo="anio") from ex
    if not 2000 <= anio <= 2100:
        raise DatoInvalido("Año no válido.", campo="anio")
    try:
        pct = Decimal(str(datos.get("coautoria_pct") or "100").replace(",", "."))
    except InvalidOperation as ex:
        raise DatoInvalido("El % de coautoría es un número.", campo="coautoria_pct") from ex
    if not 0 < pct <= 100:
        raise DatoInvalido("El % de coautoría va de 0 a 100.", campo="coautoria_pct")
    valores = {"anio": anio, "pem_cent": datos.get("pem_cent"), "coautoria_pct": format(pct.normalize(), "f"),
               **{c: _fecha(datos.get(c), c, False) for c in ("fecha_visado", "fecha_inicio", "fecha_fin")},
               **{c: (str(datos.get(c) or "")).strip() or None
                  for c in ("clase_intervencion", "uso", "superficie", "municipio", "nota")}}
    with transaccion(con):
        if id_rc:
            if not con.execute("SELECT 1 FROM obras_rc WHERE id = ? AND expediente_id = ?",
                               (id_rc, id_expediente)).fetchone():
                raise DatoInvalido("No existe esa obra en la declaración.")
            con.execute(f"UPDATE obras_rc SET {', '.join(f'{c} = ?' for c in valores)}, modificado = ? WHERE id = ?",
                        [*valores.values(), ahora(), id_rc])
            return id_rc
        if con.execute("SELECT 1 FROM obras_rc WHERE expediente_id = ? AND anio = ?", (id_expediente, anio)).fetchone():
            raise DatoInvalido(f"Esta obra ya está en la declaración de {anio}: corrígela allí.")
        id_rc = nuevo_id()
        con.execute(f"INSERT INTO obras_rc (id, expediente_id, {', '.join(valores)}, creado)"
                    f" VALUES (?, ?, {', '.join('?' for _ in valores)}, ?)",
                    [id_rc, id_expediente, *valores.values(), ahora()])
        return id_rc


def quitar_rc(con, id_rc: str) -> None:
    with transaccion(con):
        con.execute("DELETE FROM obras_rc WHERE id = ?", (id_rc,))


def obras_rc(con, anio: int, filtro: str = "", params=()):
    return con.execute(f"""SELECT r.*, e.codigo, e.titulo FROM obras_rc r JOIN expedientes e ON e.id = r.expediente_id
                           WHERE r.anio = ?{filtro} ORDER BY e.codigo""", [anio, *params]).fetchall()


def candidatas_rc(con, anio: int, filtro: str = "", params=()):
    """Obras con actividad ese año (inicio, fin o visado) que aún no están en su declaración."""
    a = str(anio)
    return con.execute(
        f"""SELECT e.id, e.codigo, e.titulo FROM expedientes e LEFT JOIN obras o ON o.expediente_id = e.id
            WHERE NOT EXISTS (SELECT 1 FROM obras_rc r WHERE r.expediente_id = e.id AND r.anio = ?)
              AND (substr(o.fecha_inicio, 1, 4) <= ? AND (o.fecha_fin IS NULL OR substr(o.fecha_fin, 1, 4) >= ?)
                   OR EXISTS (SELECT 1 FROM plazos z WHERE z.expediente_id = e.id AND z.clase = 'visado'
                              AND z.estado = 'cumplido' AND substr(z.fecha, 1, 4) = ?)){filtro}
            ORDER BY e.codigo""", [anio, a, a, a, *params]).fetchall()


COLUMNAS_RC = ("Expediente", "Obra", "Municipio", "Tipo de intervención", "Uso", "Superficie (m²)", "PEM (€)",
               "Visado", "Inicio", "Fin", "% coautoría", "Nota")


def excel_rc(con, anio: int, filtro: str = "", params=()) -> bytes:
    """Listado del año para el seguro, en Excel (en memoria: no se escribe nada en el disco)."""
    import io

    from openpyxl import Workbook

    from . import excel

    libro = Workbook()
    hoja = libro.active
    hoja.title = f"Obras {anio}"
    excel.anadir_fila(hoja, COLUMNAS_RC)
    for r in obras_rc(con, anio, filtro, params):
        excel.anadir_fila(hoja, [r["codigo"], r["titulo"], r["municipio"] or "", r["clase_intervencion"] or "",
                                 r["uso"] or "", r["superficie"] or "",
                                 r["pem_cent"] / 100 if r["pem_cent"] is not None else "",
                                 r["fecha_visado"] or "", r["fecha_inicio"] or "", r["fecha_fin"] or "",
                                 r["coautoria_pct"], r["nota"] or ""])
    salida = io.BytesIO()
    libro.save(salida)
    return salida.getvalue()
