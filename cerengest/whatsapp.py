"""Chats de WhatsApp exportados al cliente o al proveedor y, si se elige, a su expediente (P8, añadido por David el
19/11/2026; P27).

WhatsApp no deja que otro programa lea los chats de un teléfono. Lo que sí funciona es «Exportar chat» en el móvil
(⋮ → Más → Exportar chat, con o sin archivos), que da un `.zip` (o un `.txt`) con el texto y los archivos. Se deja en
`<recibidos>/Entrada/WhatsApp` (desde el menú de compartir del móvil, con Dropbox) o se sube desde la pantalla.

- Se reconoce al cliente por el teléfono (si no está en la agenda del móvil, el chat lleva el número) o por el nombre,
  comparándolos con clientes, proveedores y contactos de expedientes; se propone su expediente abierto si es uno.
- Se guarda en `<expediente>/Correos/WhatsApp/<nombre del chat>/chat.txt`, ordenado por fecha. Las fotos van a la
  carpeta de fotos del expediente (con su fecha, como las demás) y el resto de archivos permitidos, junto al chat.
- P27: sin expediente, en `<expedientes>/_Clientes y proveedores/<nombre>/Correos/WhatsApp/<nombre del chat>/`, con
  todos sus archivos (también las fotos) junto al chat.
- **Una nueva exportación del mismo chat solo añade los mensajes nuevos**: cada mensaje se reconoce por su fecha y
  hora, quien lo escribe y su texto.
- El archivo exportado se mueve a `Entrada/WhatsApp/Importados` (no se borra).
"""

from __future__ import annotations

import hashlib
import re
import shutil
import unicodedata
import zipfile
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from . import archivo, correo, fotos, rutas
from .bd import ahora, nuevo_id, transaccion
from .terceros import DatoInvalido

CARPETA_ENTRADA = "WhatsApp"
EXTENSIONES_EXPORTACION = frozenset({".zip", ".txt"})
ADJUNTOS = (correo.ADJUNTOS_PERMITIDOS | fotos.EXTENSIONES | {".opus", ".ogg", ".vcf", ".3gp", ".webm"}) - {".msg", ".eml"}
MAX_ZIP = 1024 * 1024 * 1024        # 1 GB descomprimido como mucho (evita «bombas» de compresión)

_ANDROID = re.compile(r"^‎?(\d{1,2})/(\d{1,2})/(\d{2,4}),? (\d{1,2}):(\d{2})(?::\d{2})?\s?(?:([ap])\.?\s?m\.?)?"
                      r" - (.*)$", re.I)
_IOS = re.compile(r"^‎?\[(\d{1,2})/(\d{1,2})/(\d{2,4}),? (\d{1,2}):(\d{2})(?::\d{2})?\s?(?:([ap])\.?\s?m\.?)?\] (.*)$",
                  re.I)
_PROPIO = re.compile(r"^(\d{4}-\d{2}-\d{2} \d{2}:\d{2}) · (.*)$")      # el formato de nuestro chat.txt
_GUARDADO = re.compile(r" \[guardado como [^\]\n]+\]$")
_ADJUNTO = [re.compile(r"^‎?(.+?\.\w{2,5}) \((?:archivo adjunto|file attached)\)", re.I),
            re.compile(r"^‎?<(?:adjunto|attached): (.+?\.\w{2,5})>", re.I)]
_NOMBRE_CHAT = [re.compile(r"^Chat de WhatsApp con (.+)$", re.I), re.compile(r"^WhatsApp Chat (?:with|-) (.+)$", re.I),
                re.compile(r"^Conversación de WhatsApp con (.+)$", re.I)]


@dataclass
class Linea:
    momento: str                   # AAAA-MM-DD HH:MM
    autor: str                     # vacío: aviso del sistema («Se cifran de extremo a extremo…»)
    texto: str
    adjunto: str | None = None

    def huella(self) -> str:
        return hashlib.sha256(f"{self.momento}|{self.autor}|{self.texto}".encode()).hexdigest()[:20]

    def a_texto(self, adjunto_final: str | None = None) -> str:
        """La línea de nuestro chat.txt. El texto queda como venía (así la huella no cambia al volver a importar);
        si el archivo se ha guardado con otro nombre, se dice al final."""
        guardado = f" [guardado como {adjunto_final}]" if adjunto_final and adjunto_final != self.adjunto else ""
        return f"{self.momento} · {self.autor + ': ' if self.autor else ''}{self.texto}{guardado}"


@dataclass
class Exportacion:
    nombre_chat: str
    lineas: list[Linea]
    archivos: dict[str, bytes] = field(default_factory=dict)      # nombre → contenido (solo los permitidos)
    no_guardados: list[str] = field(default_factory=list)


# --- Leer la exportación ------------------------------------------------------------------------------------------

def _momento(d, m, a, h, mi, ampm) -> str | None:
    anio = int(a) + (2000 if len(a) == 2 else 0)
    hora = int(h)
    if ampm:
        hora = hora % 12 + (12 if ampm.lower() == "p" else 0)
    try:
        return datetime(anio, int(m), int(d), hora, int(mi)).strftime("%Y-%m-%d %H:%M")
    except ValueError:
        return None


def leer_texto(texto: str) -> list[Linea]:
    """Mensajes de un .txt de WhatsApp (Android o iPhone, en español o inglés; día antes que mes)."""
    lineas: list[Linea] = []
    for bruta in texto.replace("\r\n", "\n").split("\n"):
        m = _ANDROID.match(bruta) or _IOS.match(bruta)
        momento = _momento(*m.groups()[:6]) if m else None
        if momento is None:
            if lineas and bruta.strip():               # continuación de un mensaje de varias líneas
                lineas[-1].texto += "\n" + bruta
            continue
        resto = m.group(7)
        autor, texto_m = (resto.split(": ", 1) if ": " in resto else ("", resto))
        autor = autor.strip("‎ ").strip()
        adjunto = None
        for patron in _ADJUNTO:
            a = patron.match(texto_m.strip())
            if a:
                adjunto = Path(a.group(1).strip()).name
                break
        lineas.append(Linea(momento, autor, texto_m.strip("‎"), adjunto))
    return lineas


def _nombre_chat(nombre_archivo: str) -> str:
    base = re.sub(r"\s*\(\d+\)$", "", Path(nombre_archivo).stem).strip()
    for patron in _NOMBRE_CHAT:
        m = patron.match(base)
        if m:
            return m.group(1).strip()
    return base


def leer(nombre_archivo: str, contenido: bytes) -> Exportacion:
    """Lee un .zip o .txt exportado. En el .zip solo se aceptan el texto y los archivos de la lista."""
    ext = Path(nombre_archivo).suffix.lower()
    if ext not in EXTENSIONES_EXPORTACION:
        raise DatoInvalido(f"«{nombre_archivo}» no es una exportación de WhatsApp (.zip o .txt).")
    nombre_chat = _nombre_chat(nombre_archivo)
    if ext == ".txt":
        return Exportacion(nombre_chat, leer_texto(contenido.decode("utf-8-sig", errors="replace")))
    import io

    try:
        z = zipfile.ZipFile(io.BytesIO(contenido))
    except zipfile.BadZipFile as ex:
        raise DatoInvalido(f"«{nombre_archivo}» no es un .zip válido.") from ex
    with z:
        miembros = [i for i in z.infolist() if not i.is_dir()]
        if sum(i.file_size for i in miembros) > MAX_ZIP:
            raise DatoInvalido(f"«{nombre_archivo}» es demasiado grande descomprimido.")
        textos = [i for i in miembros if i.filename.lower().endswith(".txt")
                  and (Path(i.filename).name == "_chat.txt" or "whatsapp" in i.filename.lower())] or \
                 [i for i in miembros if i.filename.lower().endswith(".txt")]
        if not textos:
            raise DatoInvalido(f"En «{nombre_archivo}» no está el texto del chat.")
        principal = textos[0]
        exp = Exportacion(nombre_chat, leer_texto(z.read(principal).decode("utf-8-sig", errors="replace")))
        if Path(principal.filename).name != "_chat.txt" and nombre_chat == Path(nombre_archivo).stem:
            exp.nombre_chat = _nombre_chat(Path(principal.filename).name)
        for i in miembros:
            if i is principal:
                continue
            nombre = Path(i.filename).name
            if Path(nombre).suffix.lower() in ADJUNTOS and nombre not in (".", ".."):
                exp.archivos[nombre] = z.read(i)
            else:
                exp.no_guardados.append(nombre)
    return exp


# --- Reconocer al cliente ------------------------------------------------------------------------------------------

def _digitos(texto: str | None) -> str:
    d = re.sub(r"\D", "", texto or "")
    if d.startswith("0034"):
        d = d[4:]
    elif d.startswith("34") and len(d) == 11:
        d = d[2:]
    return d[-9:] if len(d) >= 9 else ""


def _normal(texto: str | None) -> str:
    t = unicodedata.normalize("NFKD", texto or "").encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", " ", t).strip()


def reconocer(con, exp: Exportacion, visibles: set[str] | None = None) -> dict:
    """Contacto reconocido y expediente propuesto (sin escribir nada)."""
    nombres = {exp.nombre_chat} | {li.autor for li in exp.lineas if li.autor}
    telefonos = {_digitos(n) for n in nombres} - {""}
    normales = {_normal(n) for n in nombres} - {""}
    encontrados = []
    for t in con.execute("SELECT id, nombre, telefono FROM terceros"):
        if (_digitos(t["telefono"]) and _digitos(t["telefono"]) in telefonos) or _normal(t["nombre"]) in normales:
            encontrados.append({"tercero_id": t["id"], "expediente_id": None, "nombre": t["nombre"]})
    for c in con.execute("SELECT expediente_id, nombre, telefono FROM expediente_contactos"):
        if (_digitos(c["telefono"]) and _digitos(c["telefono"]) in telefonos) or _normal(c["nombre"]) in normales:
            encontrados.append({"tercero_id": None, "expediente_id": c["expediente_id"], "nombre": c["nombre"]})
    propuesto = None
    for e in encontrados:
        if e["expediente_id"] and (visibles is None or e["expediente_id"] in visibles):
            propuesto = e["expediente_id"]
            break
    if propuesto is None:
        abiertos = {f[0] for t in encontrados if t["tercero_id"] for f in con.execute(
            "SELECT id FROM expedientes WHERE cliente_id = ? AND estado IN ('presupuesto', 'encargo')",
            (t["tercero_id"],))}
        if visibles is not None:
            abiertos &= visibles
        if len(abiertos) == 1:
            propuesto = abiertos.pop()
    previo = con.execute("SELECT tercero_id, expediente_id FROM whatsapp_chats WHERE nombre = ? ORDER BY importado DESC",
                         (exp.nombre_chat,)).fetchone()
    if propuesto is None and previo and previo["expediente_id"] and (visibles is None or previo["expediente_id"] in visibles):
        propuesto = previo["expediente_id"]
    # P27: el cliente o el proveedor reconocido; si no, el del chat de antes o el cliente del expediente propuesto
    tercero = next((e["tercero_id"] for e in encontrados if e["tercero_id"]), None)
    if tercero is None and previo and previo["tercero_id"]:
        tercero = previo["tercero_id"]
    if tercero is None and propuesto:
        fila = con.execute("SELECT cliente_id FROM expedientes WHERE id = ?", (propuesto,)).fetchone()
        tercero = fila[0] if fila else None
    fechas = [li.momento for li in exp.lineas]
    return {"contactos": encontrados, "propuesto": propuesto, "tercero": tercero, "mensajes": len(exp.lineas),
            "desde": min(fechas) if fechas else None, "hasta": max(fechas) if fechas else None}


# --- Archivar -------------------------------------------------------------------------------------------------------

def _ya_archivados(ruta_chat: Path) -> set[str]:
    if not ruta_chat.exists():
        return set()
    huellas = set()
    actual: Linea | None = None
    def cerrar(li: Linea | None) -> None:
        if li is not None:
            li.texto = _GUARDADO.sub("", li.texto)
            huellas.add(li.huella())

    for bruta in ruta_chat.read_text(encoding="utf-8").split("\n"):
        m = _PROPIO.match(bruta)
        if m:
            cerrar(actual)
            resto = m.group(2)
            autor, texto = (resto.split(": ", 1) if ": " in resto else ("", resto))
            actual = Linea(m.group(1), autor, texto)
        elif actual is not None and bruta:
            actual.texto += "\n" + bruta
    cerrar(actual)
    return huellas


def archivar(con, exp: Exportacion, id_expediente: str | None, carpeta_expedientes, id_tercero: str | None = None,
             usuario: str | None = None) -> dict:
    """Añade al chat del cliente o del proveedor (y, si se elige, de su expediente) los mensajes nuevos y sus archivos.
    Devuelve cuántos y dónde."""
    if not carpeta_expedientes:
        raise DatoInvalido("No hay carpeta de expedientes configurada en este equipo.")
    id_tercero, id_expediente = correo.destino_de(con, id_tercero, id_expediente)
    correo.exigir_expediente_si_limitado(con, usuario, id_expediente)
    if not exp.lineas:
        raise DatoInvalido("No se ha encontrado ningún mensaje en la exportación.")
    nombre = archivo.nombre_seguro(exp.nombre_chat, 60) or "chat"
    if id_expediente:
        relativa = f"{archivo.WHATSAPP}/{nombre}"
        carpeta = rutas.dentro_de(archivo.carpeta_de(con, id_expediente, carpeta_expedientes), relativa)
    else:                       # P27: solo en el cliente o el proveedor
        relativa = f"{archivo.relativa_tercero(con, id_tercero, archivo.WHATSAPP)}/{nombre}"
        carpeta = rutas.dentro_de(archivo.carpeta_terceros(carpeta_expedientes), relativa)
    carpeta.mkdir(parents=True, exist_ok=True)
    ruta_chat = carpeta / "chat.txt"
    vistos = _ya_archivados(ruta_chat)
    nuevas = [li for li in exp.lineas if li.huella() not in vistos]
    # Los repetidos dentro de la misma exportación (dos mensajes iguales en el mismo minuto) se guardan una vez.
    unicas, huellas = [], set()
    for li in nuevas:
        if li.huella() not in huellas:
            huellas.add(li.huella())
            unicas.append(li)
    texto, fotos_guardadas, otros = [], 0, 0
    for li in unicas:
        final = None
        if li.adjunto and li.adjunto in exp.archivos:
            if id_expediente and Path(li.adjunto).suffix.lower() in fotos.EXTENSIONES:
                ruta = fotos.guardar(con, id_expediente, carpeta_expedientes, li.adjunto, exp.archivos[li.adjunto],
                                     fecha=li.momento[:10])
                final = f"{ruta.name} (en la carpeta de fotos)"
                fotos_guardadas += 1
            else:
                destino = carpeta / archivo.nombre_seguro(li.adjunto, 120)
                if not destino.exists():
                    destino.write_bytes(exp.archivos[li.adjunto])
                    otros += 1
                final = destino.name
        texto.append(li.a_texto(final))
    if texto:
        existentes = ruta_chat.read_text(encoding="utf-8").rstrip("\n").split("\n") if ruta_chat.exists() else []
        ruta_chat.write_text(_ordenar(existentes, texto), encoding="utf-8", newline="\n")
    fechas = [li.momento for li in exp.lineas]
    with transaccion(con):
        if id_expediente:
            fila = con.execute("SELECT id, mensajes FROM whatsapp_chats WHERE expediente_id = ? AND carpeta = ?",
                               (id_expediente, relativa)).fetchone()
        else:
            fila = con.execute("SELECT id, mensajes FROM whatsapp_chats WHERE tercero_id = ? AND expediente_id IS NULL"
                               " AND carpeta = ?", (id_tercero, relativa)).fetchone()
        if fila:
            con.execute("UPDATE whatsapp_chats SET mensajes = mensajes + ?, primero = MIN(COALESCE(primero, ?), ?),"
                        " ultimo = MAX(COALESCE(ultimo, ''), ?), importado = ?, tercero_id = COALESCE(tercero_id, ?)"
                        " WHERE id = ?",
                        (len(unicas), min(fechas), min(fechas), max(fechas), ahora(), id_tercero, fila["id"]))
        else:
            con.execute("INSERT INTO whatsapp_chats (id, tercero_id, expediente_id, nombre, carpeta, mensajes, primero,"
                        " ultimo, importado) VALUES (?,?,?,?,?,?,?,?,?)",
                        (nuevo_id(), id_tercero, id_expediente, exp.nombre_chat, relativa, len(unicas), min(fechas),
                         max(fechas), ahora()))
    return {"nuevos": len(unicas), "repetidos": len(exp.lineas) - len(unicas), "fotos": fotos_guardadas,
            "archivos": otros, "carpeta": carpeta, "no_guardados": exp.no_guardados}


def _ordenar(existentes: list[str], nuevas: list[str]) -> str:
    """Junta los mensajes ya guardados y los nuevos en orden de fecha (cada mensaje con sus líneas de continuación)."""
    bloques: list[str] = []
    for linea in existentes:
        if _PROPIO.match(linea) or not bloques:
            bloques.append(linea)
        elif linea:
            bloques[-1] += "\n" + linea
    bloques += nuevas
    bloques.sort(key=lambda b: b[:16])
    return "\n".join(bloques) + "\n"


def de_expediente(con, id_expediente: str):
    return con.execute("SELECT * FROM whatsapp_chats WHERE expediente_id = ? ORDER BY ultimo DESC",
                       (id_expediente,)).fetchall()


def de_tercero(con, id_tercero: str, usuario: str | None = None):
    """P27: los chats de un cliente o un proveedor (con su expediente, si lo tienen). Quien solo ve sus expedientes
    asignados, solo los de esos expedientes."""
    from . import usuarios as us

    filtro, params = ("", [])
    if usuario and us.solo_asignados(con, usuario):
        visibles = sorted(us.expedientes_visibles(con, usuario) or ())
        filtro = f" AND w.expediente_id IN ({', '.join('?' for _ in visibles)})" if visibles else " AND 0"
        params = visibles
    return con.execute(f"""SELECT w.*, e.codigo AS expediente FROM whatsapp_chats w
                           LEFT JOIN expedientes e ON e.id = w.expediente_id
                           WHERE w.tercero_id = ?{filtro} ORDER BY w.ultimo DESC""", [id_tercero, *params]).fetchall()


# --- Entrada ------------------------------------------------------------------------------------------------------

def entrada(carpeta_recibidos) -> Path | None:
    return Path(carpeta_recibidos) / "Entrada" / CARPETA_ENTRADA if carpeta_recibidos else None


def pendientes(carpeta_recibidos) -> list[Path]:
    carpeta = entrada(carpeta_recibidos)
    if carpeta is None or not carpeta.is_dir():
        return []
    return sorted(p for p in carpeta.iterdir() if p.is_file() and p.suffix.lower() in EXTENSIONES_EXPORTACION)


def archivar_de_entrada(con, nombre: str, id_expediente: str | None, carpeta_expedientes, carpeta_recibidos,
                        id_tercero: str | None = None, usuario: str | None = None) -> dict:
    origen = entrada(carpeta_recibidos)
    if origen is None:
        raise DatoInvalido("No hay carpeta de recibidos configurada en este equipo.")
    ruta = rutas.dentro_de(origen, rutas.nombre_simple(nombre, EXTENSIONES_EXPORTACION))
    if not ruta.is_file():
        raise DatoInvalido("Esa exportación ya no está en la entrada.")
    resultado = archivar(con, leer(ruta.name, ruta.read_bytes()), id_expediente, carpeta_expedientes, id_tercero,
                         usuario)
    importados = origen / "Importados"
    importados.mkdir(exist_ok=True)
    destino, n = importados / ruta.name, 1
    while destino.exists():
        n += 1
        destino = importados / f"{ruta.stem}_{n}{ruta.suffix}"
    try:
        shutil.move(str(ruta), str(destino))
    except OSError:
        resultado["no_movido"] = True
    return resultado
