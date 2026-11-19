"""Correos al expediente (P8, tarea 2): qué expediente proponer, qué avisos dar y cómo archivar.

Esta parte no depende de Outlook: trabaja con `Mensaje` (lo que se lee de Outlook, o de un .msg en una prueba). La
lectura de Outlook clásico está en `outlook.py`.

Defensas contra el correo basura y la suplantación (petición de David, 19/11/2026):

- Solo se leen la bandeja de entrada y los enviados (lo que Outlook manda a «correo no deseado» no aparece).
- Nada se archiva solo: una persona pulsa «Archivar».
- **Remitente conocido**: su dirección exacta es la de un cliente, proveedor o contacto de un expediente (o el correo
  lo hemos enviado nosotros). Solo entonces se propone expediente; un desconocido con un código en el asunto sale
  marcado y sin propuesta.
- **Firma del servidor de origen** (SPF, DKIM y DMARC, en la cabecera `Authentication-Results` que pone el servidor
  que lo recibe): si falla, aviso «puede ser suplantado» y no se ofrece llevar adjuntos a la bandeja de recibidos.
- **Dominios parecidos** a uno conocido sin ser el mismo (`ceren-arquitectura.com` frente a `cerenarquitectura.com`).
- **Nombre visible engañoso**: el nombre trae una dirección distinta de la real.
- **Adjuntos con lista cerrada**: nunca se guardan ejecutables, accesos directos, HTML, documentos con macros ni
  comprimidos.
- El cuerpo se enseña como texto plano: no se abre HTML, no se cargan imágenes remotas ni se sigue ningún enlace.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from . import archivo, rutas
from .bd import ahora, nuevo_id, transaccion
from .terceros import DatoInvalido

# Adjuntos que se guardan con el correo. El resto se anota como «no guardado».
ADJUNTOS_PERMITIDOS = frozenset({
    ".pdf", ".xml", ".jpg", ".jpeg", ".png", ".gif", ".webp", ".heic", ".tif", ".tiff", ".bmp",
    ".doc", ".docx", ".odt", ".rtf", ".txt", ".xls", ".xlsx", ".ods", ".csv", ".ppt", ".pptx",
    ".dwg", ".dxf", ".dwf", ".ifc", ".bc3", ".pzh", ".msg", ".eml", ".kml", ".kmz", ".mp3", ".m4a", ".mp4", ".mov",
})
# Lo que puede ser una factura: se ofrece llevarlo a la bandeja de recibidos.
ADJUNTOS_FACTURA = frozenset({".pdf", ".xml"})

_CODIGO = re.compile(r"\bE(\d{2})[_\-\s]?(\d{3})\b", re.I)
_DIRECCION = re.compile(r"[\w.+'-]+@[\w-]+(?:\.[\w-]+)+")


@dataclass
class Mensaje:
    id_outlook: str                  # identificador estable del mensaje (Message-ID de internet o, si no, EntryID)
    fecha: str                       # ISO, AAAA-MM-DDTHH:MM
    de_nombre: str
    de_direccion: str
    para: str
    asunto: str
    cuerpo: str = ""
    adjuntos: list[str] = field(default_factory=list)
    cabeceras: str = ""
    carpeta: str = "entrada"         # entrada | enviados
    entry_id: str = ""               # para volver a pedirlo a Outlook al archivar


# --- Análisis -----------------------------------------------------------------------------------------------------

def _dominio(direccion: str) -> str:
    return direccion.rsplit("@", 1)[-1].lower().strip() if "@" in (direccion or "") else ""


def _normal(texto: str) -> str:
    return unicodedata.normalize("NFKD", texto or "").encode("ascii", "ignore").decode().lower()


def _distancia(a: str, b: str) -> int:
    """Distancia de edición (Levenshtein) entre dos textos cortos."""
    previa = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        actual = [i]
        for j, cb in enumerate(b, 1):
            actual.append(min(previa[j] + 1, actual[j - 1] + 1, previa[j - 1] + (ca != cb)))
        previa = actual
    return previa[-1]


def _sin_separadores(dominio: str) -> str:
    return re.sub(r"[-_.]", "", dominio.rsplit(".", 1)[0]).replace("0", "o").replace("1", "l")


def direcciones_conocidas(con) -> dict[str, dict]:
    """dirección (minúsculas) → {tercero_id, nombre, es_cliente, es_proveedor, expediente_id}."""
    conocidas: dict[str, dict] = {}
    for t in con.execute("SELECT id, nombre, email, es_cliente, es_proveedor FROM terceros WHERE email IS NOT NULL"):
        for d in _DIRECCION.findall(t["email"] or ""):
            conocidas[d.lower()] = {"tercero_id": t["id"], "nombre": t["nombre"], "es_cliente": t["es_cliente"],
                                    "es_proveedor": t["es_proveedor"], "expediente_id": None}
    for c in con.execute("SELECT expediente_id, nombre, email FROM expediente_contactos WHERE email IS NOT NULL"):
        for d in _DIRECCION.findall(c["email"] or ""):
            conocidas.setdefault(d.lower(), {"tercero_id": None, "nombre": c["nombre"], "es_cliente": 0,
                                             "es_proveedor": 0, "expediente_id": c["expediente_id"]})
    return conocidas


def _propias(con) -> set[str]:
    fila = con.execute("SELECT valor FROM metadatos WHERE clave = 'email'").fetchone()
    return {d.lower() for d in _DIRECCION.findall(fila[0] if fila and fila[0] else "")}


_DOMINIOS_PUBLICOS = {"gmail.com", "hotmail.com", "hotmail.es", "outlook.com", "outlook.es", "yahoo.com", "yahoo.es",
                      "icloud.com", "live.com", "msn.com", "telefonica.net", "movistar.es", "orange.es", "proton.me"}


def autenticacion(cabeceras: str) -> dict[str, str]:
    """Resultados de SPF, DKIM y DMARC de la cabecera Authentication-Results (o Received-SPF)."""
    resultados: dict[str, str] = {}
    texto = re.sub(r"\r?\n[ \t]+", " ", cabeceras or "")      # cabeceras partidas en varias líneas
    for linea in texto.splitlines():
        nombre = linea.split(":", 1)[0].strip().lower()
        if nombre in ("authentication-results", "arc-authentication-results"):
            for clave, valor in re.findall(r"\b(spf|dkim|dmarc)\s*=\s*([a-z]+)", linea, re.I):
                resultados.setdefault(clave.lower(), valor.lower())
        elif nombre == "received-spf" and "spf" not in resultados:
            m = re.match(r"\s*([a-z]+)", linea.split(":", 1)[1] if ":" in linea else "", re.I)
            if m:
                resultados["spf"] = m.group(1).lower()
    return resultados


def analizar(con, m: Mensaje, usuario: str | None = None) -> dict:
    """Propuesta y avisos de un mensaje. No escribe nada."""
    from . import usuarios as us

    conocidas = direcciones_conocidas(con)
    propias = _propias(con)
    direccion = (m.de_direccion or "").lower().strip()
    enviado = m.carpeta == "enviados" or direccion in propias
    remitente = conocidas.get(direccion)
    avisos: list[str] = []
    peligro = False

    # Firma del servidor de origen.
    if not enviado:
        auth = autenticacion(m.cabeceras)
        fallos = [k.upper() for k, v in auth.items() if v in ("fail", "softfail", "permerror")]
        if fallos:
            avisos.append(f"La comprobación del servidor de origen falla ({', '.join(fallos)}): puede ser un correo "
                          "suplantado. No te fíes de enlaces, cuentas bancarias ni adjuntos.")
            peligro = True
    # Nombre visible con otra dirección dentro.
    en_nombre = [d.lower() for d in _DIRECCION.findall(m.de_nombre or "")]
    if en_nombre and any(d != direccion for d in en_nombre):
        avisos.append(f"El nombre del remitente muestra «{en_nombre[0]}», pero la dirección real es «{direccion}».")
        peligro = True
    # Dominio parecido a uno conocido.
    dom = _dominio(direccion)
    if dom and not remitente and not enviado:
        conocidos = {_dominio(d) for d in list(conocidas) + list(propias)} - _DOMINIOS_PUBLICOS - {""}
        for otro in sorted(conocidos):
            if otro != dom and (_distancia(dom, otro) <= 2 and len(otro) > 6
                                or _sin_separadores(dom) == _sin_separadores(otro)):
                avisos.append(f"El dominio «{dom}» se parece mucho a «{otro}», que es de un contacto conocido, pero no "
                              "es el mismo: puede ser una suplantación.")
                peligro = True
                break
    if not remitente and not enviado:
        avisos.append("Remitente desconocido: no es la dirección de ningún cliente, proveedor ni contacto.")

    # Expedientes que el usuario puede ver.
    filtro, params = us.filtro_expedientes(con, usuario) if usuario else ("", [])
    visibles = {f["id"]: f for f in con.execute(
        f"SELECT e.id, e.codigo, e.titulo, e.estado, e.cliente_id FROM expedientes e WHERE 1 = 1{filtro}", params)}
    por_codigo = {f["codigo"].upper(): i for i, f in visibles.items()}
    propuesto, motivo = None, None
    if remitente or enviado:
        texto = f"{m.asunto}\n{m.cuerpo[:5000]}"
        for a, b in _CODIGO.findall(texto):
            codigo = f"E{a}_{b}".upper()
            if codigo in por_codigo:
                propuesto, motivo = por_codigo[codigo], f"el código {codigo} va en el asunto o en el texto"
                break
        if propuesto is None and remitente:
            if remitente["expediente_id"] in visibles:
                propuesto, motivo = remitente["expediente_id"], "es un contacto de ese expediente"
            elif remitente["tercero_id"]:
                abiertos = [i for i, f in visibles.items() if f["cliente_id"] == remitente["tercero_id"]
                            and f["estado"] in ("presupuesto", "encargo")]
                if len(abiertos) == 1:
                    propuesto, motivo = abiertos[0], "es el cliente de un único expediente abierto"
    archivado = con.execute("SELECT expediente_id FROM correos WHERE id_outlook = ?", (m.id_outlook,)).fetchone()
    adjuntos = [{"nombre": a, "se_guarda": Path(a).suffix.lower() in ADJUNTOS_PERMITIDOS} for a in m.adjuntos]
    if any(not a["se_guarda"] for a in adjuntos):
        avisos.append("Lleva adjuntos que no se guardan (programas, macros, comprimidos o páginas web): "
                      + ", ".join(a["nombre"] for a in adjuntos if not a["se_guarda"]) + ".")
    return {"remitente": remitente, "enviado": enviado, "propuesto": propuesto, "motivo": motivo, "avisos": avisos,
            "peligro": peligro, "archivado": archivado[0] if archivado else None, "adjuntos": adjuntos}


# --- Archivar -------------------------------------------------------------------------------------------------------

def _asunto_corto(asunto: str) -> str:
    a = re.sub(r"^\s*((re|rv|fw|fwd|reenviar|resp)\s*:\s*)+", "", asunto or "", flags=re.I)
    return re.sub(r"_+", "_", archivo.nombre_seguro(a, 50).replace(" ", "_")).strip("_") or "sin_asunto"


def archivar(con, m: Mensaje, id_expediente: str, carpeta_expedientes: Path | str | None, guardar) -> str:
    """Guarda el mensaje y sus adjuntos permitidos en `<expediente>/Correos/AAAAMMDD_<asunto>/` y lo anota.

    `guardar(carpeta, nombres_de_adjuntos)` escribe `mensaje.msg` y los adjuntos elegidos y devuelve los nombres con
    que ha guardado los adjuntos (en Outlook, `outlook.archivar_desde_outlook`). No se archiva dos veces el mismo mensaje. Si algo falla, no queda nada a medias.
    """
    if not carpeta_expedientes:
        raise DatoInvalido("No hay carpeta de expedientes configurada en este equipo.")
    if not con.execute("SELECT 1 FROM expedientes WHERE id = ?", (id_expediente,)).fetchone():
        raise DatoInvalido("Elige el expediente.", campo="expediente")
    previo = con.execute("SELECT e.codigo FROM correos c JOIN expedientes e ON e.id = c.expediente_id"
                         " WHERE c.id_outlook = ?", (m.id_outlook,)).fetchone()
    if previo:
        raise DatoInvalido(f"Ese correo ya está archivado en {previo[0]}.")
    base = rutas.dentro_de(archivo.carpeta_de(con, id_expediente, carpeta_expedientes), archivo.CORREOS)
    nombre = f"{m.fecha[:10].replace('-', '')}_{_asunto_corto(m.asunto)}"
    destino, n = base / nombre, 1
    while destino.exists():
        n += 1
        destino = base / f"{nombre}_{n}"
    permitidos = [a for a in m.adjuntos if Path(a).suffix.lower() in ADJUNTOS_PERMITIDOS]
    destino.mkdir(parents=True)
    try:
        guardados = guardar(destino, permitidos)
        id_c = nuevo_id()
        with transaccion(con):
            con.execute(
                """INSERT INTO correos (id, expediente_id, fecha, de, para, asunto, carpeta, id_outlook, sentido,
                       adjuntos, creado) VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
                (id_c, id_expediente, m.fecha, f"{m.de_nombre} <{m.de_direccion}>".strip(), m.para, m.asunto,
                 destino.relative_to(base).as_posix(), m.id_outlook,
                 "enviado" if m.carpeta == "enviados" else "recibido", "\n".join(guardados), ahora()))
    except Exception:
        for f in destino.glob("*"):
            f.unlink(missing_ok=True)
        destino.rmdir()
        raise
    return id_c


def de_expediente(con, id_expediente: str):
    return con.execute("SELECT * FROM correos WHERE expediente_id = ? ORDER BY fecha DESC", (id_expediente,)).fetchall()


def ruta_adjunto(con, id_correo: str, nombre: str, carpeta_expedientes: Path | str) -> Path:
    c = con.execute("SELECT * FROM correos WHERE id = ?", (id_correo,)).fetchone()
    if c is None:
        raise DatoInvalido("No existe ese correo.")
    if nombre not in (c["adjuntos"] or "").splitlines():
        raise DatoInvalido("Ese adjunto no es de este correo.")
    carpeta = rutas.dentro_de(rutas.dentro_de(archivo.carpeta_de(con, c["expediente_id"], carpeta_expedientes),
                                              archivo.CORREOS), c["carpeta"])
    return rutas.dentro_de(carpeta, rutas.nombre_simple(nombre, ADJUNTOS_PERMITIDOS))


def llevar_a_recibidos(con, id_correo: str, nombre: str, carpeta_expedientes, carpeta_recibidos,
                       confirmado: bool = False) -> str:
    """Copia un adjunto PDF o XML a la bandeja de recibidos (allí lo valida una persona, como siempre).

    Si el remitente no es un proveedor dado de alta, hace falta confirmarlo.
    """
    from . import recibidos

    if not carpeta_recibidos:
        raise DatoInvalido("No hay carpeta de recibidos configurada en este equipo.")
    if Path(nombre).suffix.lower() not in ADJUNTOS_FACTURA:
        raise DatoInvalido("Solo se llevan a la bandeja los PDF y los XML.")
    c = con.execute("SELECT de FROM correos WHERE id = ?", (id_correo,)).fetchone()
    if c is None:
        raise DatoInvalido("No existe ese correo.")
    direccion = (_DIRECCION.findall(c["de"] or "") or [""])[-1].lower()
    remitente = direcciones_conocidas(con).get(direccion)
    if not (remitente and remitente["es_proveedor"]) and not confirmado:
        raise DatoInvalido(f"«{direccion or c['de']}» no es un proveedor dado de alta. Si estás seguro de que la factura "
                           "es buena, marca «Lo he comprobado» y vuelve a pulsar.", campo="confirmado")
    ruta = ruta_adjunto(con, id_correo, nombre, carpeta_expedientes)
    return recibidos.anadir(con, carpeta_recibidos, nombre, ruta.read_bytes(), origen="correo")


# --- Plantilla del seguimiento de presupuestos ------------------------------------------------------------------------

SEGUIMIENTO_ASUNTO = "Presupuesto {expediente}: {titulo}"
SEGUIMIENTO_CUERPO = """Hola, {cliente}:

Te escribo por el presupuesto que te enviamos el {fecha_envio} para «{titulo}» ({expediente}). ¿Has podido verlo?
Si tienes cualquier duda o quieres que cambiemos algo, dímelo y lo vemos.

Un saludo,
{estudio}"""
HUECOS_SEGUIMIENTO = ("cliente", "expediente", "titulo", "fecha_envio", "estudio")


def plantilla_seguimiento(con) -> tuple[str, str]:
    fila = con.execute("SELECT asunto, cuerpo FROM plantillas_correo WHERE clave = 'seguimiento_presupuesto'").fetchone()
    return (fila["asunto"], fila["cuerpo"]) if fila else (SEGUIMIENTO_ASUNTO, SEGUIMIENTO_CUERPO)


def guardar_plantilla_seguimiento(con, asunto: str, cuerpo: str) -> None:
    for campo, texto in (("asunto", asunto), ("cuerpo", cuerpo)):
        if not (texto or "").strip():
            raise DatoInvalido("No puede quedar vacío.", campo=campo)
        try:
            texto.format(**{h: "" for h in HUECOS_SEGUIMIENTO})
        except (KeyError, IndexError, ValueError) as ex:
            raise DatoInvalido(f"Hueco desconocido o mal cerrado: {ex}. Los que valen: "
                               + ", ".join("{" + h + "}" for h in HUECOS_SEGUIMIENTO), campo=campo) from ex
    with transaccion(con):
        con.execute("""INSERT INTO plantillas_correo (clave, asunto, cuerpo) VALUES ('seguimiento_presupuesto', ?, ?)
                       ON CONFLICT(clave) DO UPDATE SET asunto = excluded.asunto, cuerpo = excluded.cuerpo""",
                    (asunto.strip(), cuerpo.strip()))


def seguimiento_presupuesto(con, id_presupuesto: str) -> tuple[str, str, str]:
    """(para, asunto, cuerpo) del correo de seguimiento de un presupuesto enviado sin respuesta."""
    p = con.execute(
        """SELECT p.estado, p.fecha_envio, e.codigo, e.titulo, t.nombre AS cliente, t.email
           FROM presupuestos p JOIN expedientes e ON e.id = p.expediente_id
           LEFT JOIN terceros t ON t.id = e.cliente_id WHERE p.id = ?""", (id_presupuesto,)).fetchone()
    if p is None:
        raise DatoInvalido("No existe ese presupuesto.")
    if p["estado"] != "enviado":
        raise DatoInvalido("Solo se hace seguimiento de un presupuesto enviado y sin respuesta.")
    estudio = con.execute("SELECT valor FROM metadatos WHERE clave = 'nombre'").fetchone()
    valores = {"cliente": p["cliente"] or "", "expediente": p["codigo"], "titulo": p["titulo"] or "",
               "fecha_envio": datetime.fromisoformat(p["fecha_envio"]).strftime("%d/%m/%Y") if p["fecha_envio"] else "",
               "estudio": estudio[0] if estudio else ""}
    asunto, cuerpo = plantilla_seguimiento(con)
    return p["email"] or "", asunto.format(**valores), cuerpo.format(**valores)


# --- Borradores ----------------------------------------------------------------------------------------------------

def borrador(para: str, asunto: str, cuerpo: str, adjuntos=()) -> None:
    """Deja un borrador en Outlook clásico (carpeta Borradores) y lo abre para revisarlo. **Nunca envía.**

    Lo usan el seguimiento de presupuestos y las reclamaciones de cobro (P10).
    """
    from . import outlook

    outlook.borrador(para, asunto, cuerpo, [Path(a) for a in adjuntos])
