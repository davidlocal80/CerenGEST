"""Bloc de notas del expediente (P4, tarea 2).

Notas fechadas (reunión, llamada, visita, correo o nota) con adjuntos: fotos, documentos y audio. Los archivos van a
`<carpeta del expediente>/Notas/` con un nombre que pone el programa: `AAAAMMDD_<código>_nota_NN.ext`.

Las notas se corrigen, no se borran: se marcan «anulada». El audio se guarda y se escucha; la transcripción queda
pendiente de decidir (ver P4, «Pendiente de confirmar») y, mientras, la nota tiene «Resumen de lo hablado» escrito a
mano.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path

from . import rutas
from .bd import ahora, nuevo_id, transaccion, usuario_actual
from .terceros import DatoInvalido

CLASES = {"reunion": "Reunión", "llamada": "Llamada", "visita": "Visita", "correo": "Correo", "nota": "Nota"}
EXTENSIONES = {".jpg": "imagen", ".jpeg": "imagen", ".png": "imagen", ".webp": "imagen", ".heic": "imagen",
               ".pdf": "documento", ".mp3": "audio", ".m4a": "audio", ".wav": "audio", ".ogg": "audio"}
CARPETA = "Notas"
MAX_BYTES = 40 * 1024 * 1024
# En el navegador se enseñan (o se escuchan) las imágenes comunes, los PDF y el audio; lo demás se descarga.
SE_VEN_EN_LINEA = {".jpg", ".jpeg", ".png", ".webp", ".pdf", ".mp3", ".m4a", ".wav", ".ogg"}


def _fecha(texto: str | None) -> str:
    try:
        return date.fromisoformat((texto or "").strip() or date.today().isoformat()).isoformat()
    except ValueError as exc:
        raise DatoInvalido("Escribe una fecha válida.", campo="fecha") from exc


def lista(con, id_expediente: str, con_anuladas: bool = True):
    sql = "SELECT * FROM notas_expediente WHERE expediente_id = ?" + ("" if con_anuladas else " AND anulada = 0")
    notas = [dict(n) for n in con.execute(sql + " ORDER BY fecha DESC, creado DESC", (id_expediente,))]
    for n in notas:
        n["adjuntos"] = con.execute("SELECT * FROM notas_adjuntos WHERE nota_id = ? ORDER BY creado",
                                    (n["id"],)).fetchall()
    return notas


def obtener(con, id_nota: str):
    n = con.execute("SELECT * FROM notas_expediente WHERE id = ?", (id_nota,)).fetchone()
    if n is None:
        raise DatoInvalido("Esa nota no existe.")
    return n


def _guardar_adjuntos(con, id_nota: str, id_expediente: str, fecha: str, adjuntos, carpeta_expediente,
                      escritas: list[Path]) -> None:
    """Guarda cada adjunto con su nombre del programa y anota en `escritas` lo escrito (para deshacer si falla)."""
    if not adjuntos:
        return
    if carpeta_expediente is None:
        raise DatoInvalido("No hay carpeta de expedientes configurada en este equipo: no se pueden guardar adjuntos.")
    codigo = con.execute("SELECT codigo FROM expedientes WHERE id = ?", (id_expediente,)).fetchone()[0]
    destino = rutas.dentro_de(carpeta_expediente, CARPETA)
    destino.mkdir(parents=True, exist_ok=True)
    for nombre_original, contenido in adjuntos:
        ext = Path(nombre_original or "").suffix.lower()
        if ext not in EXTENSIONES:
            raise DatoInvalido(f"«{nombre_original}»: solo fotos (jpg, png, webp, heic), PDF y audio (mp3, m4a, wav, "
                               "ogg).", campo="adjuntos")
        if len(contenido) > MAX_BYTES:
            raise DatoInvalido(f"«{nombre_original}» pasa de 40 MB.", campo="adjuntos")
        n = 1
        while True:
            nombre = f"{fecha.replace('-', '')}_{rutas_seguro(codigo)}_nota_{n:02d}{ext}"
            ruta = rutas.dentro_de(destino, nombre)
            if not ruta.exists():
                break
            n += 1
        ruta.write_bytes(contenido)
        escritas.append(ruta)
        con.execute("INSERT INTO notas_adjuntos (id, nota_id, archivo, clase, creado) VALUES (?, ?, ?, ?, ?)",
                    (nuevo_id(), id_nota, nombre, EXTENSIONES[ext], ahora()))


def rutas_seguro(codigo: str) -> str:
    """El código del expediente apto para un nombre de archivo."""
    return "".join(c if c.isalnum() or c in "-_" else "_" for c in codigo)


def crear(con, id_expediente: str, *, fecha: str | None = None, clase: str = "nota", texto: str = "",
          resumen: str | None = None, adjuntos: list[tuple[str, bytes]] | None = None,
          carpeta_expediente: Path | str | None = None) -> str:
    if not con.execute("SELECT 1 FROM expedientes WHERE id = ?", (id_expediente,)).fetchone():
        raise DatoInvalido("Ese expediente no existe.")
    if clase not in CLASES:
        raise DatoInvalido("Elige qué es: reunión, llamada, visita, correo o nota.", campo="clase")
    fecha = _fecha(fecha)
    texto, resumen = (texto or "").strip(), (resumen or "").strip() or None
    if not texto and not resumen and not adjuntos:
        raise DatoInvalido("Escribe algo o adjunta un archivo.", campo="texto")
    id_n = nuevo_id()
    escritas: list[Path] = []
    try:
        with transaccion(con):
            con.execute("""INSERT INTO notas_expediente (id, expediente_id, fecha, clase, texto, resumen, anulada,
                           usuario_id, creado, modificado) VALUES (?, ?, ?, ?, ?, ?, 0, ?, ?, ?)""",
                        (id_n, id_expediente, fecha, clase, texto, resumen, usuario_actual.get(), ahora(), ahora()))
            _guardar_adjuntos(con, id_n, id_expediente, fecha, adjuntos, carpeta_expediente, escritas)
    except BaseException:
        for r in escritas:                  # nada a medias: si la nota no se guarda, sus archivos tampoco
            r.unlink(missing_ok=True)
        raise
    return id_n


def corregir(con, id_nota: str, *, fecha: str | None = None, clase: str | None = None, texto: str | None = None,
             resumen: str | None = None, adjuntos: list[tuple[str, bytes]] | None = None,
             carpeta_expediente: Path | str | None = None) -> None:
    n = obtener(con, id_nota)
    if n["anulada"]:
        raise DatoInvalido("Esa nota está anulada.")
    if clase is not None and clase not in CLASES:
        raise DatoInvalido("Elige qué es: reunión, llamada, visita, correo o nota.", campo="clase")
    escritas: list[Path] = []
    try:
        with transaccion(con):
            con.execute("UPDATE notas_expediente SET fecha = ?, clase = ?, texto = ?, resumen = ?, modificado = ?"
                        " WHERE id = ?",
                        (_fecha(fecha) if fecha is not None else n["fecha"], clase or n["clase"],
                         (texto if texto is not None else n["texto"]).strip(),
                         ((resumen if resumen is not None else n["resumen"]) or "").strip() or None, ahora(), id_nota))
            _guardar_adjuntos(con, id_nota, n["expediente_id"], n["fecha"], adjuntos, carpeta_expediente, escritas)
    except BaseException:
        for r in escritas:
            r.unlink(missing_ok=True)
        raise


def anular(con, id_nota: str, anulada: bool = True) -> None:
    obtener(con, id_nota)
    with transaccion(con):
        con.execute("UPDATE notas_expediente SET anulada = ?, modificado = ? WHERE id = ?",
                    (int(anulada), ahora(), id_nota))


def adjunto(con, id_adjunto: str, carpeta_expediente: Path | str) -> tuple[Path, dict]:
    """Ruta segura del archivo de un adjunto (el nombre llega de la base, quizá de otro equipo)."""
    a = con.execute("SELECT * FROM notas_adjuntos WHERE id = ?", (id_adjunto,)).fetchone()
    if a is None:
        raise DatoInvalido("Ese adjunto no existe.")
    nombre = rutas.nombre_simple(a["archivo"], frozenset(EXTENSIONES))
    return rutas.dentro_de(rutas.dentro_de(carpeta_expediente, CARPETA), nombre), dict(a)
