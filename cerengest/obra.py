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


# --- Acta de visita (tarea 5) -------------------------------------------------------------------------------------------

INSTRUCCIONES_ACTA = (
    "Eres el arquitecto director de una obra en España. Con las notas de la visita que siguen, redacta el cuerpo del "
    "acta de visita: estado de la obra y lo tratado, en párrafos breves, en español, en tono profesional y sin "
    "inventar nada que no esté en las notas (si falta un dato, no lo supongas). No pongas encabezado, fecha, "
    "asistentes, firma ni lista de órdenes: eso ya va en el acta. Devuelve solo el texto.")


def _entrada_visita(con, id_entrada: str):
    d = con.execute("SELECT * FROM obra_diario WHERE id = ?", (id_entrada,)).fetchone()
    if d is None:
        raise DatoInvalido("No existe esa entrada del diario.")
    if d["clase"] not in ("visita", "reunion"):
        raise DatoInvalido("El acta se hace desde una visita (o una reunión) del diario.")
    return d


def acta(con, id_entrada: str):
    return con.execute("SELECT * FROM obra_actas WHERE entrada_id = ? ORDER BY creado DESC LIMIT 1",
                       (id_entrada,)).fetchone()


def guardar_borrador(con, id_entrada: str, cuerpo: str) -> str:
    d = _entrada_visita(con, id_entrada)
    cuerpo = (cuerpo or "").strip()
    if not cuerpo:
        raise DatoInvalido("El acta necesita un texto.", campo="cuerpo")
    previa = acta(con, id_entrada)
    with transaccion(con):
        if previa and not previa["archivo"]:
            con.execute("UPDATE obra_actas SET cuerpo = ?, modificado = ? WHERE id = ?", (cuerpo, ahora(), previa["id"]))
            return previa["id"]
        id_a = nuevo_id()
        con.execute("INSERT INTO obra_actas (id, expediente_id, entrada_id, cuerpo, usuario_id, creado, modificado)"
                    " VALUES (?,?,?,?,?,?,?)", (id_a, d["expediente_id"], id_entrada, cuerpo, usuario_actual.get(),
                                                ahora(), ahora()))
        return id_a


def _ordenes_del_dia(con, d) -> list[str]:
    return [o["texto"] for o in con.execute("SELECT texto FROM obra_diario WHERE expediente_id = ? AND fecha = ?"
                                            " AND clase = 'orden' ORDER BY creado", (d["expediente_id"], d["fecha"]))]


def texto_para_claude(con, id_entrada: str) -> str:
    """Lo único que sale hacia Claude: las notas de la visita, los asistentes y las órdenes de ese día."""
    d = _entrada_visita(con, id_entrada)
    ordenes = _ordenes_del_dia(con, d)
    partes = [f"Notas de la visita:\n{d['texto']}"]
    if d["asistentes"]:
        partes.append(f"Asistentes: {d['asistentes']}")
    if ordenes:
        partes.append("Órdenes dadas ese día:\n" + "\n".join(f"- {o}" for o in ordenes))
    return "\n\n".join(partes)


def proponer_acta(con, id_entrada: str) -> str:
    """Pide a Claude la redacción (a petición, con el aviso en la pantalla y el tope del lector) y la deja como
    borrador para revisar."""
    from . import lector_claude

    propuesta = lector_claude.redactar(con, INSTRUCCIONES_ACTA, texto_para_claude(con, id_entrada), id_entrada)
    if not propuesta:
        raise DatoInvalido("Claude no ha devuelto ningún texto.")
    guardar_borrador(con, id_entrada, propuesta)
    return propuesta


def generar_acta(con, id_entrada: str, carpeta_plantillas, carpeta_expedientes, *, cuerpo: str | None = None,
                 fotos=(), pdf: bool = True, hoy: date | None = None) -> list[Path]:
    """Word (y PDF con Word) del acta en `<obra>/Actas/`. Las fotos elegidas van dentro del acta."""
    from docx.shared import Mm
    from docxtpl import DocxTemplate, InlineImage
    from jinja2 import ChainableUndefined, Environment

    from . import documentos as docs

    d = _entrada_visita(con, id_entrada)
    if not (carpeta_plantillas and carpeta_expedientes):
        raise DatoInvalido("Faltan la carpeta de plantillas o la de expedientes en este equipo.")
    plantilla = Path(carpeta_plantillas) / docs.PLANTILLA_ACTA
    if not plantilla.exists():
        raise DatoInvalido(f"No está la plantilla {docs.PLANTILLA_ACTA} en la carpeta de plantillas.")
    if cuerpo is not None and cuerpo.strip():
        guardar_borrador(con, id_entrada, cuerpo)
    borrador = acta(con, id_entrada)
    texto = (borrador["cuerpo"] if borrador and not borrador["archivo"] else "") or d["texto"]
    id_e = d["expediente_id"]
    datos_obra = datos(con, id_e)
    tpl = DocxTemplate(str(plantilla))
    imagenes = []
    for id_adj in fotos:
        a = con.execute("SELECT 1 FROM obra_adjuntos WHERE id = ? AND entrada_id = ? AND clase = 'foto'",
                        (id_adj, id_entrada)).fetchone()
        if a is None:
            raise DatoInvalido("Esa foto no es de esta visita.")
        ruta = ruta_adjunto(con, id_adj, carpeta_expedientes)
        if ruta.suffix.lower() in (".jpg", ".jpeg", ".png") and ruta.is_file():
            imagenes.append(InlineImage(tpl, str(ruta), width=Mm(80)))
    contexto = docs.datos(con, id_e, hoy=hoy)
    contexto["acta"] = {"fecha": docs.fecha_larga(date.fromisoformat(d["fecha"])), "asistentes": d["asistentes"] or "",
                        "parrafos": [p.strip() for p in texto.split("\n") if p.strip()],
                        "ordenes": _ordenes_del_dia(con, d), "fotos": imagenes,
                        "contratista": (datos_obra["contratista"] or "") if datos_obra else "",
                        "proxima_visita": docs.fecha_larga(date.fromisoformat(d["proxima_visita"]))
                        if d["proxima_visita"] else ""}
    try:
        tpl.render(contexto, jinja_env=Environment(undefined=ChainableUndefined, autoescape=True))
    except Exception as exc:
        raise DatoInvalido(f"La plantilla {docs.PLANTILLA_ACTA} tiene un hueco mal escrito: {exc}") from exc
    obra_dir = rutas.dentro_de(archivo.carpeta_de(con, id_e, carpeta_expedientes), carpeta_obra(con, id_e))
    carpeta = obra_dir / "Actas"
    carpeta.mkdir(parents=True, exist_ok=True)
    codigo = archivo.nombre_seguro(con.execute("SELECT codigo FROM expedientes WHERE id = ?", (id_e,)).fetchone()[0])
    base, n = f"{d['fecha'].replace('-', '')}_{codigo}_acta", 1
    while (carpeta / f"{base}.docx").exists():
        n += 1
        base = f"{d['fecha'].replace('-', '')}_{codigo}_acta_{n}"
    docx = carpeta / f"{base}.docx"
    tpl.save(str(docx))
    archivos = [docx]
    if pdf:
        archivos.append(docs.a_pdf(docx))
    rel = docx.relative_to(obra_dir).as_posix()
    with transaccion(con):
        if borrador and not borrador["archivo"]:
            con.execute("UPDATE obra_actas SET cuerpo = ?, archivo = ?, pdf = ?, modificado = ? WHERE id = ?",
                        (texto, rel, int(pdf), ahora(), borrador["id"]))
        else:
            con.execute("INSERT INTO obra_actas (id, expediente_id, entrada_id, cuerpo, archivo, pdf, usuario_id,"
                        " creado, modificado) VALUES (?,?,?,?,?,?,?,?,?)",
                        (nuevo_id(), id_e, id_entrada, texto, rel, int(pdf), usuario_actual.get(), ahora(), ahora()))
    return archivos


def actas(con, id_expediente: str):
    return con.execute("SELECT a.*, d.fecha FROM obra_actas a JOIN obra_diario d ON d.id = a.entrada_id"
                       " WHERE a.expediente_id = ? AND a.archivo IS NOT NULL ORDER BY d.fecha DESC, a.creado DESC",
                       (id_expediente,)).fetchall()


def ruta_acta(con, id_acta: str, carpeta_expedientes, pdf: bool = False) -> Path:
    a = con.execute("SELECT * FROM obra_actas WHERE id = ? AND archivo IS NOT NULL", (id_acta,)).fetchone()
    if a is None:
        raise DatoInvalido("No existe esa acta.")
    base = rutas.dentro_de(archivo.carpeta_de(con, a["expediente_id"], carpeta_expedientes),
                           carpeta_obra(con, a["expediente_id"]))
    ruta = rutas.dentro_de(base, a["archivo"])
    return ruta.with_suffix(".pdf") if pdf else ruta


# --- Certificaciones (tarea 6; solo con «control económico») ----------------------------------------------------------

def anadir_certificacion(con, id_expediente: str, fecha: str, importe_cent: int | None, nota: str | None = None) -> str:
    o = datos(con, id_expediente)
    if o is None or not o["control_economico"]:
        raise DatoInvalido("Esta obra no lleva control económico: márcalo en los datos de la obra.")
    fecha = _fecha(fecha, "fecha", obligatoria=True)
    if importe_cent is None or importe_cent <= 0:
        raise DatoInvalido("El importe de la certificación es mayor que cero.", campo="importe")
    id_c = nuevo_id()
    with transaccion(con):
        numero = con.execute("SELECT COALESCE(MAX(numero), 0) + 1 FROM certificaciones WHERE expediente_id = ?",
                             (id_expediente,)).fetchone()[0]
        con.execute("INSERT INTO certificaciones (id, expediente_id, numero, fecha, importe_cent, nota, anulada, creado)"
                    " VALUES (?,?,?,?,?,?,0,?)", (id_c, id_expediente, numero, fecha, importe_cent,
                                                  (nota or "").strip() or None, ahora()))
    return id_c


def anular_certificacion(con, id_certificacion: str) -> None:
    if not con.execute("SELECT 1 FROM certificaciones WHERE id = ?", (id_certificacion,)).fetchone():
        raise DatoInvalido("No existe esa certificación.")
    with transaccion(con):
        con.execute("UPDATE certificaciones SET anulada = 1 WHERE id = ?", (id_certificacion,))


def _euros(cent: int) -> str:
    entero, dec = divmod(abs(int(cent)), 100)
    return ("-" if cent < 0 else "") + f"{entero:,}".replace(",", ".") + f",{dec:02d} €"


def certificaciones(con, id_expediente: str, hoy: date | None = None) -> dict:
    """Lista con el acumulado, el % ejecutado frente a la contrata y los avisos de importe y de plazo."""
    from decimal import ROUND_HALF_UP, Decimal

    o = datos(con, id_expediente)
    filas, acumulado = [], 0
    for c in con.execute("SELECT * FROM certificaciones WHERE expediente_id = ? AND anulada = 0"
                         " ORDER BY numero", (id_expediente,)):
        acumulado += c["importe_cent"]
        filas.append({**dict(c), "acumulado_cent": acumulado})
    contrata = o["importe_contrata_cent"] if o else None
    pct = (Decimal(acumulado * 100) / Decimal(contrata)).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP) \
        if contrata else None
    avisos = []
    if contrata and acumulado > contrata:
        avisos.append(f"Lo certificado supera el importe de contrata en {_euros(acumulado - contrata)}.")
    hoy = hoy or date.today()
    if o and o["fecha_fin_prevista"] and o["estado"] != "terminada" and o["fecha_fin_prevista"] < hoy.isoformat():
        avisos.append("La obra pasa del plazo: el fin previsto era el "
                      f"{date.fromisoformat(o['fecha_fin_prevista']):%d/%m/%Y}.")
    return {"filas": filas, "acumulado_cent": acumulado, "contrata_cent": contrata, "pct": pct, "avisos": avisos,
            "activo": bool(o and o["control_economico"])}
