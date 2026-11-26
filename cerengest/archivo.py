"""Carpeta de cada expediente (P8): dónde está, con qué estructura y cuándo se crea.

- La **carpeta de expedientes** es propia de cada equipo (en el estudio, `1_ACTIVIDAD` de Dropbox). En la base solo
  se guarda la ruta **relativa** a ella (`expedientes.carpeta`), así cada equipo la resuelve con la suya.
- Mientras no hay encargo, el expediente usa una carpeta provisional `<código>` (lo de siempre): ahí van, por
  ejemplo, el PDF del presupuesto o las notas.
- **Al aceptar el presupuesto** se crea la carpeta definitiva `<raíz de su categoría>/<código>_<título>` con las
  subcarpetas de su categoría (tabla `estructuras_carpeta`, editable en «Datos del estudio»). Si había carpeta
  provisional, se **mueve** (se renombra) a su sitio. Si algo falla (un archivo abierto, Dropbox ocupado), no se
  cambia nada y se avisa. Nunca se borra una carpeta.
- En la raíz se admite `{anio}` (año del encargo) y un `*` para un número que va por delante, como en
  `104_CERTIFICACIONES/*_{anio}_CERTIS` → `1052_2026_CERTIS`: si ya existe la carpeta de ese año se usa; si no, se
  crea con el número siguiente al de la carpeta del año anterior.
"""

from __future__ import annotations

import re
import unicodedata
from datetime import date
from pathlib import Path

from . import rutas
from .bd import ahora, transaccion
from .terceros import DatoInvalido

# Carpetas que usa CerenGEST dentro de la del expediente (fijas; las fotos dependen de la categoría).
NOTAS = "Notas"
CORREOS = "Correos"
ENTREGAS = "Entregas"
WHATSAPP = "Correos/WhatsApp"
# P27: los correos y los chats archivados solo en un cliente o un proveedor (sin expediente) van a
# `<carpeta de expedientes>/_Clientes y proveedores/<nombre>/Correos`.
CLIENTES_Y_PROVEEDORES = "_Clientes y proveedores"

_PBE = """01_ESTUDIO PREVIO/01_DOCUMENTOS
01_ESTUDIO PREVIO/02_FOTOS
01_ESTUDIO PREVIO/03_NORMATIVA
01_ESTUDIO PREVIO/04_PROPUESTAS ANTIGUAS
02_PROYECTO/00_AUXILIAR
02_PROYECTO/01_MEM DESCRIPTIVA
02_PROYECTO/02_MEM DEMOLICIÓN
02_PROYECTO/03_MEM CONSTRUCTIVA
02_PROYECTO/04_CTE
02_PROYECTO/05_ANEJOS
02_PROYECTO/06_PLIEGO CONDICIONES
02_PROYECTO/07_MEDICIONES Y PRESUPUESTO
02_PROYECTO/08_PLANOS
02_PROYECTO/09_INSTALACIONES
02_PROYECTO/10_HE
02_PROYECTO/11_ESTRUCTURAS
02_PROYECTO/12_CONTROL DE CALIDAD
03_GESTIÓN
04_EJECUCIÓN DE OBRA/CFO
04_EJECUCIÓN DE OBRA/CONTROL DE CALIDAD
04_EJECUCIÓN DE OBRA/DOCUMENTOS
04_EJECUCIÓN DE OBRA/OFERTAS
05_OBRA/01_DOCUMENTOS
05_OBRA/02_FOTOS"""

_SENCILLA = "Encargo\nFotos\nGestion"

# categoría → (raíz, subcarpetas, carpeta de fotos). Sacado del árbol real de `1_ACTIVIDAD` (19/11/2026).
ESTRUCTURAS_INICIALES = {
    "EDIFICACION": ("102_EDIFICACIÓN", _PBE, "05_OBRA/02_FOTOS"),
    "CEE": ("104_CERTIFICACIONES/*_{anio}_CERTIS", "FOTOS", "FOTOS"),
    "ITE_IEE": ("107_ITE_IEE", _SENCILLA, "Fotos"),
    "LICENCIAS": ("106_LICENCIAS", _SENCILLA, "Fotos"),
    "URBANISMO": ("113_URBANISMO", _SENCILLA, "Fotos"),
    "INFORMES": ("105_INFORMES", _SENCILLA, "Fotos"),
    "DOCENCIA": ("101_DOCENCIA", _SENCILLA, "Fotos"),
    "CONCURSOS": ("103_CONCURSOS", _SENCILLA, "Fotos"),
    "BREEAM": ("108_OTROS", _SENCILLA, "Fotos"),
    "OTROS": ("108_OTROS", _SENCILLA, "Fotos"),
}

_PROHIBIDOS = re.compile(r'[<>:"/\\|?*\x00-\x1f]')


def sembrar(con) -> None:
    con.executemany(
        "INSERT OR IGNORE INTO estructuras_carpeta (categoria, raiz, subcarpetas, carpeta_fotos) VALUES (?, ?, ?, ?)",
        [(c, r, s, f) for c, (r, s, f) in ESTRUCTURAS_INICIALES.items()])


# --- Nombres y rutas relativas --------------------------------------------------------------------------------------

def nombre_seguro(texto: str, largo: int = 90) -> str:
    """Un nombre de carpeta válido en Windows: sin caracteres prohibidos, sin punto ni espacio al final."""
    t = unicodedata.normalize("NFC", texto or "")
    t = _PROHIBIDOS.sub("_", t)
    t = re.sub(r"\s+", " ", t).strip()
    t = t[:largo].rstrip(" .")
    return t


def _relativa_valida(texto: str, campo: str) -> str:
    """Comprueba una ruta relativa escrita por la persona («a/b»): sin «..», sin unidad, sin caracteres prohibidos."""
    partes = [p.strip() for p in texto.replace("\\", "/").split("/") if p.strip()]
    if not partes:
        raise DatoInvalido("Falta la carpeta.", campo=campo)
    for p in partes:
        if p in (".", "..") or _PROHIBIDOS.sub("", p.replace("*", "")) != p.replace("*", "") or p != p.rstrip(" ."):
            raise DatoInvalido(f"«{p}» no vale como nombre de carpeta.", campo=campo)
    return "/".join(partes)


def nombre_carpeta(con, id_expediente: str) -> str:
    e = con.execute("SELECT codigo, titulo FROM expedientes WHERE id = ?", (id_expediente,)).fetchone()
    if e is None:
        raise DatoInvalido("No existe ese expediente.")
    titulo = nombre_seguro(e["titulo"] or "")
    codigo = nombre_seguro(e["codigo"])
    return f"{codigo}_{titulo}" if titulo else codigo


def estructura(con, categoria: str | None):
    """La estructura de una categoría (la de «Otros» si no tiene)."""
    fila = con.execute("SELECT * FROM estructuras_carpeta WHERE categoria = ?", (categoria or "OTROS",)).fetchone()
    if fila is None:
        fila = con.execute("SELECT * FROM estructuras_carpeta WHERE categoria = 'OTROS'").fetchone()
    return fila


def subcarpetas(fila) -> list[str]:
    return [s for s in (linea.strip().replace("\\", "/") for linea in (fila["subcarpetas"] or "").splitlines()) if s]


def _resolver_raiz(carpeta_expedientes: Path, raiz: str, anio: int) -> str:
    """Raíz relativa con `{anio}` y `*` resueltos contra lo que haya en el disco."""
    partes = []
    base = Path(carpeta_expedientes)
    for parte in raiz.replace("{anio}", str(anio)).split("/"):
        if "*" in parte:
            patron = re.compile("^" + re.escape(parte).replace(r"\*", r"(\d+)") + "$")
            existentes = [p.name for p in base.iterdir() if p.is_dir() and patron.match(p.name)] \
                if base.is_dir() else []
            if existentes:
                parte = sorted(existentes)[-1]
            else:
                # El número siguiente al de la carpeta de cualquier otro año (1051_2025_CERTIS → 1052).
                otro = re.compile("^" + re.escape(parte.replace(str(anio), "\x00")).replace(r"\*", r"(\d+)")
                                  .replace("\x00", r"\d{4}") + "$")
                numeros = [(m.group(1)) for p in (base.iterdir() if base.is_dir() else [])
                           if p.is_dir() and (m := otro.match(p.name))]
                if numeros:
                    mayor = max(numeros, key=int)
                    parte = parte.replace("*", str(int(mayor) + 1).zfill(len(mayor)))
                else:
                    parte = parte.replace("*_", "").replace("*", "")
        partes.append(parte)
        base = base / parte
    return "/".join(partes)


# --- Carpeta del expediente -----------------------------------------------------------------------------------------

def relativa(con, id_expediente: str) -> str:
    """Ruta relativa de la carpeta del expediente: la definitiva si ya se creó; si no, la provisional `<código>`."""
    e = con.execute("SELECT codigo, carpeta FROM expedientes WHERE id = ?", (id_expediente,)).fetchone()
    if e is None:
        raise DatoInvalido("No existe ese expediente.")
    return e["carpeta"] or e["codigo"]


def carpeta_de(con, id_expediente: str, carpeta_expedientes: Path | str) -> Path:
    """Ruta absoluta de la carpeta del expediente en este equipo. Lo que viene de la base no sale de su sitio."""
    return rutas.dentro_de(carpeta_expedientes, relativa(con, id_expediente))


# --- Carpeta de un cliente o un proveedor (P27) -------------------------------------------------------------------------

def carpeta_terceros(carpeta_expedientes: Path | str) -> Path:
    """`<carpeta de expedientes>/_Clientes y proveedores`: de ahí cuelgan los correos y los chats sin expediente. En la
    base se guarda la ruta relativa a ella (así no cambia si el cliente cambia de nombre)."""
    return rutas.dentro_de(carpeta_expedientes, CLIENTES_Y_PROVEEDORES)


def relativa_tercero(con, id_tercero: str, subcarpeta: str = CORREOS) -> str:
    """`<nombre del cliente o proveedor>/<subcarpeta>`, relativa a `carpeta_terceros`."""
    t = con.execute("SELECT nombre FROM terceros WHERE id = ?", (id_tercero,)).fetchone()
    if t is None:
        raise DatoInvalido("No existe ese cliente o proveedor.")
    return f"{nombre_seguro(t['nombre'], 60) or 'sin_nombre'}/{subcarpeta}"


def carpeta_fotos(con, id_expediente: str) -> str:
    """Subcarpeta de fotos (relativa a la del expediente) según su categoría."""
    cat = con.execute("SELECT categoria FROM expedientes WHERE id = ?", (id_expediente,)).fetchone()
    return (estructura(con, cat["categoria"] if cat else None)["carpeta_fotos"] or "Fotos").replace("\\", "/")


def propuesta(con, id_expediente: str, carpeta_expedientes: Path | str, anio: int | None = None) -> str:
    """Dónde iría la carpeta definitiva (ruta relativa), sin crear nada."""
    e = con.execute("SELECT categoria, fecha_encargo FROM expedientes WHERE id = ?", (id_expediente,)).fetchone()
    if e is None:
        raise DatoInvalido("No existe ese expediente.")
    anio = anio or int((e["fecha_encargo"] or date.today().isoformat())[:4])
    raiz = _resolver_raiz(Path(carpeta_expedientes), estructura(con, e["categoria"])["raiz"], anio)
    return f"{raiz}/{nombre_carpeta(con, id_expediente)}"


def crear_carpeta(con, id_expediente: str, carpeta_expedientes: Path | str | None) -> tuple[Path, list[str]]:
    """Crea (o completa) la carpeta definitiva del expediente con su estructura. Devuelve la ruta y los avisos.

    - Si ya tiene carpeta definitiva: solo añade las subcarpetas que falten.
    - Si no: la crea en su raíz; si había carpeta provisional `<código>`, la mueve allí entera. Si el destino ya
      existe (hecho a mano), se adopta y la provisional se deja donde está, con un aviso.
    """
    if not carpeta_expedientes:
        raise DatoInvalido("No hay carpeta de expedientes configurada en este equipo.")
    base = Path(carpeta_expedientes)
    if not base.is_dir():
        raise DatoInvalido(f"No se encuentra la carpeta de expedientes ({base}).")
    e = con.execute("SELECT codigo, carpeta, categoria FROM expedientes WHERE id = ?", (id_expediente,)).fetchone()
    if e is None:
        raise DatoInvalido("No existe ese expediente.")
    avisos: list[str] = []
    if e["carpeta"]:
        destino = rutas.dentro_de(base, e["carpeta"])
        relativa_nueva = None
    else:
        relativa_nueva = propuesta(con, id_expediente, base)
        destino = rutas.dentro_de(base, relativa_nueva)
        provisional = rutas.dentro_de(base, e["codigo"])
        if provisional.is_dir() and provisional != destino:
            if destino.exists():
                avisos.append(f"La carpeta {relativa_nueva} ya existía: se usa esa. Lo que había en "
                              f"{e['codigo']} sigue allí; muévelo a mano cuando puedas.")
            else:
                destino.parent.mkdir(parents=True, exist_ok=True)
                try:
                    provisional.rename(destino)
                except OSError as ex:
                    raise DatoInvalido(
                        f"No se ha podido mover la carpeta {e['codigo']} a {relativa_nueva} (¿algún archivo abierto o "
                        f"Dropbox sincronizando?). No se ha cambiado nada; vuelve a intentarlo con «Crear la carpeta»."
                        f" Detalle: {ex.strerror or ex}") from ex
    creadas = 0
    try:
        destino.mkdir(parents=True, exist_ok=True)
        for sub in subcarpetas(estructura(con, e["categoria"])):
            ruta = rutas.dentro_de(destino, sub)
            if not ruta.exists():
                ruta.mkdir(parents=True, exist_ok=True)
                creadas += 1
    except OSError as ex:
        avisos.append(f"No se han podido crear todas las subcarpetas: {ex.strerror or ex}")
    if relativa_nueva:
        with transaccion(con):
            con.execute("UPDATE expedientes SET carpeta = ?, modificado = ? WHERE id = ?",
                        (relativa_nueva, ahora(), id_expediente))
    return destino, avisos


# --- Configuración ----------------------------------------------------------------------------------------------------

def lista_estructuras(con):
    return con.execute(
        """SELECT c.codigo, c.nombre, c.activa, s.raiz, s.subcarpetas, s.carpeta_fotos
           FROM categorias_encargo c LEFT JOIN estructuras_carpeta s ON s.categoria = c.codigo
           ORDER BY c.orden, c.nombre""").fetchall()


def guardar_estructura(con, categoria: str, raiz: str, subcarpetas_texto: str, fotos: str) -> None:
    if not con.execute("SELECT 1 FROM categorias_encargo WHERE codigo = ?", (categoria,)).fetchone():
        raise DatoInvalido("No existe esa categoría.")
    raiz = _relativa_valida(raiz or "", "raiz")
    if raiz.count("*") > 1:
        raise DatoInvalido("La raíz admite un solo «*».", campo="raiz")
    subs = [_relativa_valida(s, "subcarpetas") for s in (subcarpetas_texto or "").splitlines() if s.strip()]
    if any("*" in s for s in subs):
        raise DatoInvalido("Las subcarpetas no admiten «*».", campo="subcarpetas")
    fotos = _relativa_valida(fotos or "Fotos", "carpeta_fotos")
    with transaccion(con):
        con.execute(
            """INSERT INTO estructuras_carpeta (categoria, raiz, subcarpetas, carpeta_fotos) VALUES (?, ?, ?, ?)
               ON CONFLICT(categoria) DO UPDATE SET raiz = excluded.raiz, subcarpetas = excluded.subcarpetas,
                   carpeta_fotos = excluded.carpeta_fotos""",
            (categoria, raiz, "\n".join(subs), fotos))

