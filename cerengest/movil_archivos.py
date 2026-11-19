"""P20, parte 1: partes de horas (y fichajes) que llegan desde el móvil en un archivo de texto.

En `<recibidos>/Entrada/Horas/` hay un archivo por persona y mes: `horas_<usuario>_AAAA-MM.txt`, con una línea por
parte (`fecha; expediente o actividad; horas; nota`). La persona lo va rellenando desde el móvil (con la aplicación
de Dropbox) y en el PC se recoge: cada línea se valida y se enseña como **propuesta**; no se apunta nada hasta que
alguien lo confirma. El archivo no se toca al recogerlo (se sigue rellenando todo el mes): para no apuntar dos veces
la misma línea se guarda su huella en `importaciones_movil` (persona, fecha, expediente o actividad, horas y nota).

Leer el archivo no escribe nada. El nombre del archivo lo pone siempre el programa (usuario y mes comprobados) y la
ruta pasa por `rutas.dentro_de`.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path

from . import horas, rutas
from . import usuarios as us
from .bd import ahora, nuevo_id, transaccion, usuario_actual
from .terceros import DatoInvalido

CARPETA = "Horas"                   # dentro de <recibidos>/Entrada
MAX_BYTES = 200_000                 # un mes de partes ocupa unos pocos KB
MESES = ("enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre",
         "noviembre", "diciembre")
_USUARIO = re.compile(r"[a-z0-9][a-z0-9_-]{0,63}")
_MES = re.compile(r"20\d\d-(0[1-9]|1[0-2])")
ESTADOS = {"nueva": "Se apuntará", "importada": "Ya apuntada", "repetida": "Repetida", "error": "No se entiende"}


@dataclass
class Linea:
    numero: int                     # número de línea en el archivo (la primera es la 1)
    texto: str
    estado: str                     # nueva, importada, repetida, error
    mensaje: str = ""
    datos: dict = field(default_factory=dict)
    huella: str = ""


def carpeta(recibidos) -> Path | None:
    return Path(recibidos) / "Entrada" / CARPETA if recibidos else None


def nombre_archivo(clase: str, usuario: str, mes: str) -> str:
    """`horas_<usuario>_AAAA-MM.txt`: lo genera el programa con el usuario y el mes ya comprobados."""
    if clase not in ("horas", "jornada"):
        raise DatoInvalido("Clase de archivo desconocida.")
    if not _USUARIO.fullmatch(usuario or ""):
        raise DatoInvalido("Usuario no válido.")
    if not _MES.fullmatch(mes or ""):
        raise DatoInvalido("El mes va como AAAA-MM (por ejemplo 2026-11).", campo="mes")
    return f"{clase}_{usuario}_{mes}.txt"


def ruta_archivo(recibidos, clase: str, usuario: str, mes: str) -> Path:
    base = carpeta(recibidos)
    if base is None:
        raise DatoInvalido("No hay carpeta de recibidos configurada en este equipo.")
    return rutas.dentro_de(base, nombre_archivo(clase, usuario, mes))


def persona_de(con, usuario: str):
    p = us.persona_de(con, usuario)
    if p is None:
        raise DatoInvalido("Ese usuario no está ligado a ninguna persona del estudio: no puede apuntar horas.")
    return p


def expedientes_abiertos(con, usuario: str) -> list:
    """Los expedientes abiertos que ese usuario puede ver (los mismos que le ofrece la pantalla de horas)."""
    sql, params = us.filtro_expedientes(con, usuario)
    return con.execute("SELECT e.id, e.codigo, e.titulo FROM expedientes e WHERE e.estado IN ('presupuesto', 'encargo')"
                       + sql + " ORDER BY e.codigo", params).fetchall()


def _actividades(con) -> list:
    return con.execute("SELECT codigo, descripcion AS nombre FROM actividades WHERE activo = 1 ORDER BY codigo").fetchall()


def _titulo_mes(mes: str) -> str:
    return f"{MESES[int(mes[5:]) - 1]} de {mes[:4]}"


def _crear(ruta: Path, lineas: list[str]) -> Path:
    ruta.parent.mkdir(parents=True, exist_ok=True)
    try:
        with open(ruta, "x", encoding="utf-8", newline="\r\n") as f:     # «x»: nunca pisa lo que ya haya escrito
            f.write("\n".join(lineas) + "\n")
    except FileExistsError as exc:
        raise DatoInvalido(f"Ya existe {ruta.name}: no se toca, puede tener líneas escritas.") from exc
    return ruta


def crear_archivo_horas(con, recibidos, usuario: str, mes: str) -> Path:
    """El archivo del mes de esa persona, vacío, con sus expedientes abiertos y las actividades como ayuda."""
    ruta = ruta_archivo(recibidos, "horas", usuario, mes)
    p = persona_de(con, usuario)
    lineas = [f"# Partes de horas de {p['nombre']} · {_titulo_mes(mes)}",
              "# Una línea por parte:   fecha; expediente o actividad; horas; nota",
              f"# Ejemplo:   {mes}-03; GESTION; 1,5; Correo y llamadas",
              f"# La fecha vale también como 03/{mes[5:]} o solo el día (3). Las horas, 2,5 o 2:30.",
              "# Lo que empieza por # no se lee. No borres las líneas ya apuntadas: no se apuntan dos veces.",
              "#", "# Tus expedientes abiertos:"]
    abiertos = expedientes_abiertos(con, usuario)
    lineas += [f"#   {e['codigo']}  {' '.join((e['titulo'] or '').split())}" for e in abiertos] or ["#   (ninguno)"]
    lineas += ["# Actividades que no son de un expediente:"]
    lineas += [f"#   {a['codigo']}  {' '.join((a['nombre'] or '').split())}" for a in _actividades(con)]
    lineas += ["#", ""]
    return _crear(ruta, lineas)


def _leer_texto(ruta: Path) -> tuple[list[str], str]:
    """(líneas, huella del contenido). El archivo puede venir en UTF-8 (con o sin marca) o en ANSI de Windows."""
    if ruta.stat().st_size > MAX_BYTES:
        raise DatoInvalido(f"{ruta.name} es demasiado grande para ser un archivo de este tipo.")
    crudo = ruta.read_bytes()
    try:
        texto = crudo.decode("utf-8-sig")
    except UnicodeDecodeError:
        texto = crudo.decode("cp1252", errors="replace")
    return texto.splitlines(), hashlib.sha256(crudo).hexdigest()


def _fecha(texto: str, mes: str, hoy: date) -> date:
    t = texto.strip()
    if re.fullmatch(r"\d{1,2}", t):
        t = f"{mes}-{int(t):02d}"
    elif m := re.fullmatch(r"(\d{1,2})/(\d{1,2})(?:/(\d{4}))?", t):
        t = f"{m[3] or mes[:4]}-{int(m[2]):02d}-{int(m[1]):02d}"
    try:
        dia = date.fromisoformat(t)
    except ValueError as exc:
        raise DatoInvalido(f"la fecha «{texto.strip()}» no vale (AAAA-MM-DD, DD/MM/AAAA o solo el día)") from exc
    if dia.isoformat()[:7] != mes:
        raise DatoInvalido(f"la fecha {dia.strftime('%d/%m/%Y')} no es del mes de este archivo ({mes})")
    if dia > hoy:
        raise DatoInvalido(f"el {dia.strftime('%d/%m/%Y')} todavía no ha llegado")
    return dia


def _horas(texto: str) -> Decimal:
    t = texto.strip().lower().removesuffix("horas").removesuffix("h").strip()
    try:
        if m := re.fullmatch(r"(\d{1,2}):([0-5]\d)", t):
            h = (Decimal(m[1]) + Decimal(m[2]) / Decimal(60)).quantize(Decimal("0.01"))
        else:
            h = Decimal(t.replace(",", "."))
    except InvalidOperation as exc:
        raise DatoInvalido(f"«{texto.strip()}» no son unas horas (por ejemplo 2,5 o 2:30)") from exc
    if not h.is_finite() or not 0 < h <= 24:
        raise DatoInvalido("las horas tienen que estar entre 0 y 24")
    return h


def _texto_horas(h: Decimal) -> str:
    return format(h.normalize(), "f")


def _huella(*partes) -> str:
    return hashlib.sha256("\x1f".join(str(p) for p in partes).encode("utf-8")).hexdigest()


def _importadas(con, clase: str, persona_id: str) -> set[str]:
    return {f[0] for f in con.execute("SELECT huella FROM importaciones_movil WHERE clase = ? AND persona_id = ?",
                                      (clase, persona_id))}


def _anotar_importada(con, clase: str, persona_id: str, archivo: str, linea: Linea, resultado: str) -> None:
    con.execute("INSERT INTO importaciones_movil (id, clase, persona_id, archivo, linea, huella, resultado,"
                " usuario_id, creado) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (nuevo_id(), clase, persona_id, archivo, linea.numero, linea.huella, resultado, usuario_actual.get(),
                 ahora()))


def _resumen(nombre: str, existe: bool, lineas: list[Linea], huella: str = "") -> dict:
    cuenta = {estado: sum(1 for x in lineas if x.estado == estado) for estado in ESTADOS}
    return {"archivo": nombre, "existe": existe, "lineas": lineas, "huella": huella, **cuenta}


def _comprobar_vista(propuesta: dict, huella_vista: str) -> list[Linea]:
    """Las líneas nuevas de una propuesta, si es la misma que vio la persona (si no, DatoInvalido)."""
    if not propuesta["existe"]:
        raise DatoInvalido(f"No está el archivo {propuesta['archivo']} en la carpeta de entrada.")
    if not huella_vista or huella_vista != propuesta["huella"]:
        raise DatoInvalido("El archivo ha cambiado desde que viste la propuesta: revísala otra vez.")
    nuevas = [x for x in propuesta["lineas"] if x.estado == "nueva"]
    if not nuevas:
        raise DatoInvalido("No hay nada nuevo que apuntar en ese archivo.")
    return nuevas


# --- Partes de horas ----------------------------------------------------------------------------------------------------

def leer_horas(con, recibidos, usuario: str, mes: str, hoy: date | None = None) -> dict:
    """La propuesta: cada línea del archivo con lo que se haría con ella. No escribe nada."""
    hoy = hoy or date.today()
    ruta = ruta_archivo(recibidos, "horas", usuario, mes)
    p = persona_de(con, usuario)
    if not ruta.is_file():
        return _resumen(ruta.name, False, [])
    textos, huella_archivo = _leer_texto(ruta)
    expedientes = {e["codigo"].upper(): e for e in expedientes_abiertos(con, usuario)}
    actividades = {a["codigo"].upper(): a for a in _actividades(con)}
    importadas = _importadas(con, "horas", p["id"])
    del_dia: dict[str, Decimal] = {}
    apuntados = set()                    # partes iguales que ya están (también los apuntados a mano en el PC)
    for f in con.execute("SELECT fecha, expediente_id, actividad, horas, nota FROM partes_horas WHERE persona_id = ?"
                         " AND substr(fecha, 1, 7) = ?", (p["id"], mes)):
        h = Decimal(str(f["horas"]))
        del_dia[f["fecha"]] = del_dia.get(f["fecha"], Decimal(0)) + h
        apuntados.add((f["fecha"], f["expediente_id"] or f["actividad"], _texto_horas(h), f["nota"] or ""))
    vistas: dict[str, int] = {}
    lineas = []
    for numero, texto in enumerate(textos, start=1):
        limpio = texto.strip()
        if not limpio or limpio.startswith("#"):
            continue
        try:
            partes = [x.strip() for x in limpio.split(";", 3)]
            if len(partes) < 3 or not all(partes[:3]):
                raise DatoInvalido("faltan datos (fecha; expediente o actividad; horas; nota)")
            dia = _fecha(partes[0], mes, hoy).isoformat()
            codigo = partes[1].upper()
            e, a = expedientes.get(codigo), actividades.get(codigo)
            if e is None and a is None:
                # El mismo mensaje exista o no el expediente: no se confirma lo que la persona no ve.
                raise DatoInvalido(f"«{partes[1]}» no es uno de tus expedientes abiertos ni una actividad")
            h = _horas(partes[2])
            nota = " ".join(partes[3].split()) if len(partes) > 3 else ""
            destino = e["id"] if e is not None else a["codigo"]
            huella = _huella(p["id"], dia, destino, _texto_horas(h), nota)
            datos = {"fecha": dia, "expediente_id": e["id"] if e is not None else None,
                     "actividad": None if e is not None else a["codigo"], "horas": _texto_horas(h), "nota": nota,
                     "destino": f"{e['codigo']} · {e['titulo']}" if e is not None else a["nombre"]}
            if huella in vistas:
                lineas.append(Linea(numero, limpio, "repetida",
                                    f"Línea {numero}: es igual que la línea {vistas[huella]}; no se apunta dos veces.",
                                    datos, huella))
                continue
            vistas[huella] = numero
            if huella in importadas or (dia, destino, _texto_horas(h), nota) in apuntados:
                lineas.append(Linea(numero, limpio, "importada", "", datos, huella))
                continue
            if del_dia.get(dia, Decimal(0)) + h > 24:
                raise DatoInvalido(f"con esta línea el {date.fromisoformat(dia).strftime('%d/%m/%Y')} pasaría de 24 "
                                   "horas")
            del_dia[dia] = del_dia.get(dia, Decimal(0)) + h
            lineas.append(Linea(numero, limpio, "nueva", "", datos, huella))
        except DatoInvalido as exc:
            lineas.append(Linea(numero, limpio, "error", f"Línea {numero}: {exc}."))
    return _resumen(ruta.name, True, lineas, huella_archivo)


def apuntar_horas(con, recibidos, usuario: str, mes: str, huella_vista: str, hoy: date | None = None) -> dict:
    """Apunta las líneas nuevas de la propuesta que la persona ha visto (`huella_vista` es la del archivo que se le
    enseñó: si ha cambiado desde entonces, no se apunta nada y se le pide revisarla otra vez)."""
    propuesta = leer_horas(con, recibidos, usuario, mes, hoy)
    nuevas = _comprobar_vista(propuesta, huella_vista)
    p = persona_de(con, usuario)
    with transaccion(con):                # todo o nada: si una línea falla al apuntarla, no queda ninguna
        for x in nuevas:
            d = x.datos
            id_parte = horas.registrar(con, d["fecha"], p["id"], d["horas"].replace(".", ","), expediente_id=d["expediente_id"],
                                       actividad=d["actividad"], nota=d["nota"] or None)
            _anotar_importada(con, "horas", p["id"], propuesta["archivo"], x, id_parte)
    return {"apuntadas": len(nuevas), "errores": propuesta["error"], "repetidas": propuesta["repetida"]}
