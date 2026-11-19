"""Diario de obra (P9, tarea 4), actas de visita y certificaciones.

- `obras`: los datos de la obra en ejecución de un expediente (inicio, fin previsto, contratista, importe de contrata
  y si se lleva el control económico, que David activa solo en algunas).
- `obra_diario`: visitas, órdenes, asistencias, incidencias, reuniones y notas, con autor y fecha. **No se cambian
  ni se borran** (disparadores en la base, y la sincronización las trata como de solo añadir): se corrigen con una
  entrada nueva que cita a la anterior, como un libro de órdenes.
- `obra_adjuntos`: fotos, audios y documentos de cada entrada, en `<carpeta de obra>/Diario/AAAA-MM-DD/`.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path

from . import archivo, rutas
from .bd import ahora, nuevo_id, transaccion, usuario_actual
from .terceros import DatoInvalido

CLASES = {"visita": "Visita", "orden": "Orden", "asistencia": "Asistencia", "incidencia": "Incidencia",
          "reunion": "Reunión", "nota": "Nota"}
LIBRO = ("orden", "asistencia")                 # lo que va al «Libro de órdenes y asistencias»
ESTADOS = {"preparacion": "En preparación", "en_curso": "En curso", "parada": "Parada", "terminada": "Terminada"}
EXTENSIONES = {".jpg": "foto", ".jpeg": "foto", ".png": "foto", ".webp": "foto", ".heic": "foto",
               ".pdf": "documento", ".mp3": "audio", ".m4a": "audio", ".wav": "audio", ".ogg": "audio",
               ".opus": "audio"}
SE_VEN_EN_LINEA = {".jpg", ".jpeg", ".png", ".webp", ".pdf", ".mp3", ".m4a", ".wav", ".ogg"}
MAX_BYTES = 40 * 1024 * 1024


def _fecha(texto: str | None, campo: str, obligatoria: bool = False) -> str | None:
    texto = (texto or "").strip()
    if not texto:
        if obligatoria:
            raise DatoInvalido("Falta la fecha.", campo=campo)
        return None
    try:
        return date.fromisoformat(texto).isoformat()
    except ValueError as ex:
        raise DatoInvalido("Fecha no válida.", campo=campo) from ex


def carpeta_obra(con, id_expediente: str) -> str:
    """Subcarpeta de obra del expediente: la primera parte de la de fotos si la hay («05_OBRA»); si no, «Obra»."""
    fotos = archivo.carpeta_fotos(con, id_expediente)
    return fotos.split("/")[0] if "/" in fotos else "Obra"


# --- Datos de la obra -------------------------------------------------------------------------------------------------

def datos(con, id_expediente: str):
    return con.execute("SELECT * FROM obras WHERE expediente_id = ?", (id_expediente,)).fetchone()


def guardar_datos(con, id_expediente: str, *, fecha_inicio=None, fecha_fin_prevista=None, fecha_fin=None,
                  contratista=None, importe_contrata_cent: int | None = None, control_economico=False,
                  estado="en_curso") -> None:
    if not con.execute("SELECT 1 FROM expedientes WHERE id = ?", (id_expediente,)).fetchone():
        raise DatoInvalido("No existe ese expediente.")
    if estado not in ESTADOS:
        raise DatoInvalido("Estado de obra desconocido.", campo="estado")
    inicio = _fecha(fecha_inicio, "fecha_inicio")
    prevista = _fecha(fecha_fin_prevista, "fecha_fin_prevista")
    fin = _fecha(fecha_fin, "fecha_fin")
    if inicio and prevista and prevista < inicio:
        raise DatoInvalido("El fin previsto es anterior al inicio.", campo="fecha_fin_prevista")
    if importe_contrata_cent is not None and importe_contrata_cent < 0:
        raise DatoInvalido("El importe no puede ser negativo.", campo="importe_contrata")
    with transaccion(con):
        con.execute(
            """INSERT INTO obras (expediente_id, fecha_inicio, fecha_fin_prevista, fecha_fin, contratista,
                   importe_contrata_cent, control_economico, estado, modificado) VALUES (?,?,?,?,?,?,?,?,?)
               ON CONFLICT(expediente_id) DO UPDATE SET fecha_inicio = excluded.fecha_inicio,
                   fecha_fin_prevista = excluded.fecha_fin_prevista, fecha_fin = excluded.fecha_fin,
                   contratista = excluded.contratista, importe_contrata_cent = excluded.importe_contrata_cent,
                   control_economico = excluded.control_economico, estado = excluded.estado,
                   modificado = excluded.modificado""",
            (id_expediente, inicio, prevista, fin, (contratista or "").strip() or None, importe_contrata_cent,
             int(bool(control_economico)), estado, ahora()))


# --- Diario -----------------------------------------------------------------------------------------------------------

def anotar(con, id_expediente: str, *, clase: str, texto: str, fecha: str | None = None,
           asistentes: str | None = None, proxima_visita: str | None = None, corrige_a: str | None = None,
           adjuntos=(), carpeta_expedientes=None) -> str:
    """Nueva entrada del diario (con sus adjuntos). Si un adjunto falla, no queda nada a medias."""
    if not con.execute("SELECT 1 FROM expedientes WHERE id = ?", (id_expediente,)).fetchone():
        raise DatoInvalido("No existe ese expediente.")
    if clase not in CLASES:
        raise DatoInvalido("Elige qué es: visita, orden, asistencia…", campo="clase")
    texto = (texto or "").strip()
    if not texto:
        raise DatoInvalido("Escribe lo que ha pasado.", campo="texto")
    fecha = _fecha(fecha, "fecha") or date.today().isoformat()
    proxima = _fecha(proxima_visita, "proxima_visita")
    if corrige_a:
        previa = con.execute("SELECT expediente_id FROM obra_diario WHERE id = ?", (corrige_a,)).fetchone()
        if previa is None or previa[0] != id_expediente:
            raise DatoInvalido("La entrada que se corrige no es de esta obra.")
    adjuntos = [(n, c) for n, c in adjuntos if n]
    for nombre, contenido in adjuntos:
        if Path(nombre).suffix.lower() not in EXTENSIONES:
            raise DatoInvalido(f"«{nombre}»: solo fotos, PDF y audio.", campo="adjuntos")
        if not contenido or len(contenido) > MAX_BYTES:
            raise DatoInvalido(f"«{nombre}» está vacío o pasa de 40 MB.", campo="adjuntos")
    if adjuntos and not carpeta_expedientes:
        raise DatoInvalido("No hay carpeta de expedientes en este equipo: no se pueden guardar adjuntos.")
    id_d = nuevo_id()
    escritos: list[Path] = []
    try:
        with transaccion(con):
            con.execute("INSERT INTO obra_diario (id, expediente_id, fecha, clase, texto, asistentes, proxima_visita,"
                        " corrige_a, usuario_id, creado) VALUES (?,?,?,?,?,?,?,?,?,?)",
                        (id_d, id_expediente, fecha, clase, texto, (asistentes or "").strip() or None, proxima,
                         corrige_a, usuario_actual.get(), ahora()))
            if adjuntos:
                codigo = archivo.nombre_seguro(con.execute("SELECT codigo FROM expedientes WHERE id = ?",
                                                           (id_expediente,)).fetchone()[0])
                destino = rutas.dentro_de(archivo.carpeta_de(con, id_expediente, carpeta_expedientes),
                                          f"{carpeta_obra(con, id_expediente)}/Diario/{fecha}")
                destino.mkdir(parents=True, exist_ok=True)
                for nombre, contenido in adjuntos:
                    ext = Path(nombre).suffix.lower()
                    prefijo = f"{fecha.replace('-', '')}_{codigo}_{CLASES[clase].lower()}_"
                    n = 1
                    while list(destino.glob(f"{prefijo}{n:02d}.*")):    # la numeración no depende de la extensión
                        n += 1
                    ruta = destino / f"{prefijo}{n:02d}{ext}"
                    with open(ruta, "xb") as f:
                        f.write(contenido)
                    escritos.append(ruta)
                    con.execute("INSERT INTO obra_adjuntos (id, entrada_id, archivo, clase, creado) VALUES (?,?,?,?,?)",
                                (nuevo_id(), id_d, ruta.relative_to(destino.parent.parent).as_posix(),
                                 EXTENSIONES[ext], ahora()))
    except Exception:
        for ruta in escritos:
            ruta.unlink(missing_ok=True)
        raise
    return id_d


def diario(con, id_expediente: str, clase: str | None = None) -> list[dict]:
    """Del más reciente al más antiguo, con sus adjuntos y quién lo corrige."""
    sql = ("SELECT d.*, u.nombre AS autor FROM obra_diario d LEFT JOIN usuarios u ON u.id = d.usuario_id"
           " WHERE d.expediente_id = ?")
    params: list = [id_expediente]
    if clase:
        sql += " AND d.clase = ?"
        params.append(clase)
    entradas = [dict(f) for f in con.execute(sql + " ORDER BY d.fecha DESC, d.creado DESC", params)]
    corregidas = {f[0]: f[1] for f in con.execute(
        "SELECT corrige_a, fecha FROM obra_diario WHERE expediente_id = ? AND corrige_a IS NOT NULL", (id_expediente,))}
    for e in entradas:
        e["adjuntos"] = con.execute("SELECT * FROM obra_adjuntos WHERE entrada_id = ? ORDER BY creado",
                                    (e["id"],)).fetchall()
        e["corregida"] = corregidas.get(e["id"])
    return entradas


def libro(con, id_expediente: str) -> list[dict]:
    """Órdenes y asistencias numeradas por fecha (la primera es la 1)."""
    filas = con.execute("SELECT d.*, u.nombre AS autor FROM obra_diario d LEFT JOIN usuarios u ON u.id = d.usuario_id"
                        " WHERE d.expediente_id = ? AND d.clase IN ('orden', 'asistencia') ORDER BY d.fecha, d.creado",
                        (id_expediente,)).fetchall()
    return [{"numero": n, **dict(f)} for n, f in enumerate(filas, start=1)]


def ultima_visita(con, id_expediente: str):
    return con.execute("SELECT * FROM obra_diario WHERE expediente_id = ? AND clase = 'visita'"
                       " ORDER BY fecha DESC, creado DESC LIMIT 1", (id_expediente,)).fetchone()


def ruta_adjunto(con, id_adjunto: str, carpeta_expedientes) -> Path:
    a = con.execute("SELECT a.*, d.expediente_id FROM obra_adjuntos a JOIN obra_diario d ON d.id = a.entrada_id"
                    " WHERE a.id = ?", (id_adjunto,)).fetchone()
    if a is None:
        raise DatoInvalido("No existe ese adjunto.")
    base = rutas.dentro_de(archivo.carpeta_de(con, a["expediente_id"], carpeta_expedientes),
                           carpeta_obra(con, a["expediente_id"]))
    return rutas.dentro_de(base, a["archivo"])


def obras(con, filtro: str = "", params=()):
    """Encargos con obra (datos de obra o alguna entrada en el diario), para la lista «Diario de obra»."""
    return con.execute(
        f"""SELECT e.id, e.codigo, e.titulo, o.estado AS estado_obra, o.fecha_inicio, o.fecha_fin_prevista,
                   o.contratista, (SELECT max(fecha) FROM obra_diario d WHERE d.expediente_id = e.id) AS ultima,
                   (SELECT count(*) FROM obra_diario d WHERE d.expediente_id = e.id) AS entradas
            FROM expedientes e LEFT JOIN obras o ON o.expediente_id = e.id
            WHERE (o.expediente_id IS NOT NULL OR EXISTS (SELECT 1 FROM obra_diario d WHERE d.expediente_id = e.id))
              {filtro}
            ORDER BY o.estado = 'terminada', e.codigo DESC""", list(params)).fetchall()
