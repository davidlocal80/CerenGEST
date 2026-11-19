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


# --- Fichaje de la jornada (tarea 2) ------------------------------------------------------------------------------------
# `jornada_<usuario>_AAAA-MM.txt`, una línea por día: `fecha; entrada; salida; pausa` (la pausa, en minutos). El
# registro de jornada no se cambia ni se borra: un día nuevo entra como «fichaje añadido después» y un día que ya
# tenía fichaje, como corrección (fila nueva que sustituye a la anterior, que queda en el historial), las dos con el
# motivo «Archivo del móvil». Como en el PC, lo confirma un socio (lo comprueba la ruta).

MOTIVO_ARCHIVO = "Archivo del móvil"


def persona_que_ficha(con, usuario: str):
    p = persona_de(con, usuario)
    if not p["ficha_jornada"]:
        raise DatoInvalido(f"{p['nombre']} no ficha la jornada (se marca en su ficha de personal; los socios no "
                           "fichan).")
    return p


def crear_archivo_jornada(con, recibidos, usuario: str, mes: str) -> Path:
    ruta = ruta_archivo(recibidos, "jornada", usuario, mes)
    p = persona_que_ficha(con, usuario)
    return _crear(ruta, [
        f"# Registro de jornada de {p['nombre']} · {_titulo_mes(mes)}",
        "# Una línea por día:   fecha; entrada; salida; pausa en minutos",
        f"# Ejemplo:   {mes}-03; 09:00; 17:30; 30",
        f"# La fecha vale también como 03/{mes[5:]} o solo el día (3). La pausa se puede dejar sin poner.",
        "# Lo que empieza por # no se lee. Si cambias un día ya recogido, entra como corrección y la versión",
        "# anterior queda en el historial. Lo confirma un socio en el PC.",
        "#", ""])


def _hora(texto: str, que: str) -> str:
    m = re.fullmatch(r"(\d{1,2})[:.h](\d{2})", texto.strip().lower())
    if not m or int(m[1]) > 23 or int(m[2]) > 59:
        raise DatoInvalido(f"la {que} «{texto.strip()}» no es una hora (por ejemplo 09:00)")
    return f"{int(m[1]):02d}:{m[2]}"


def _minutos_entre(entrada: str, salida: str) -> int:
    (h1, m1), (h2, m2) = (map(int, x.split(":")) for x in (entrada, salida))
    return (h2 * 60 + m2) - (h1 * 60 + m1)


def _texto_fichaje(j) -> str:
    return f"{j['entrada']}–{j['salida'] or '…'}" + (f", pausa {j['pausa_min']} min" if j["pausa_min"] else "")


def leer_jornada(con, recibidos, usuario: str, mes: str, hoy: date | None = None) -> dict:
    """La propuesta de fichajes del archivo: días nuevos, correcciones, lo ya recogido y los errores. No escribe."""
    from . import jornada

    hoy = hoy or date.today()
    ruta = ruta_archivo(recibidos, "jornada", usuario, mes)
    p = persona_que_ficha(con, usuario)
    if not ruta.is_file():
        return _resumen(ruta.name, False, [])
    textos, huella_archivo = _leer_texto(ruta)
    importadas = _importadas(con, "jornada", p["id"])
    del_dia: dict[str, list] = {}
    for j in jornada.vigentes(con, p["id"], f"{mes}-01", f"{mes}-31"):
        del_dia.setdefault(j["fecha"], []).append(j)
    vistos: dict[str, int] = {}
    lineas = []
    for numero, texto in enumerate(textos, start=1):
        limpio = texto.strip()
        if not limpio or limpio.startswith("#"):
            continue
        try:
            partes = [x.strip() for x in limpio.split(";")]
            if len(partes) < 2 or len(partes) > 4 or not all(partes[:2]):
                raise DatoInvalido("no se entiende (fecha; entrada; salida; pausa en minutos)")
            dia = _fecha(partes[0], mes, hoy).isoformat()
            if p["ficha_hasta"] and dia > p["ficha_hasta"]:
                raise DatoInvalido(f"{p['nombre']} dejó de fichar el "
                                   f"{date.fromisoformat(p['ficha_hasta']).strftime('%d/%m/%Y')}")
            entrada = _hora(partes[1], "entrada")
            salida = _hora(partes[2], "salida") if len(partes) > 2 and partes[2] else None
            pausa_txt = (partes[3] if len(partes) > 3 else "").lower().removesuffix("min").strip() or "0"
            if not pausa_txt.isdigit():
                raise DatoInvalido(f"la pausa «{partes[3]}» va en minutos (por ejemplo 30)")
            pausa = int(pausa_txt)
            if salida and salida < entrada:
                raise DatoInvalido("la salida es anterior a la entrada")
            if salida and pausa and pausa >= _minutos_entre(entrada, salida):
                raise DatoInvalido("la pausa es tan larga como la jornada")
            if dia in vistos:
                raise DatoInvalido(f"ya hay otra línea del {date.fromisoformat(dia).strftime('%d/%m/%Y')} (la "
                                   f"{vistos[dia]}): va una línea por día, con la pausa en minutos")
            vistos[dia] = numero
            huella = _huella(p["id"], dia, entrada, salida or "", pausa)
            datos = {"fecha": dia, "entrada": entrada, "salida": salida, "pausa_min": pausa, "corrige": None}
            fichados = del_dia.get(dia, [])
            igual = any((j["entrada"], j["salida"], j["pausa_min"] or 0) == (entrada, salida, pausa) for j in fichados)
            if huella in importadas or igual:
                lineas.append(Linea(numero, limpio, "importada", "", datos, huella))
            elif not fichados:
                lineas.append(Linea(numero, limpio, "nueva", "Día sin fichar: se añade.", datos, huella))
            elif len(fichados) == 1:
                datos["corrige"] = fichados[0]["id"]
                lineas.append(Linea(numero, limpio, "nueva", f"Corrige lo fichado ({_texto_fichaje(fichados[0])}); "
                                    "lo anterior queda en el historial.", datos, huella))
            else:
                raise DatoInvalido("ese día tiene varios fichajes: se corrige a mano en Registro de jornada")
        except DatoInvalido as exc:
            lineas.append(Linea(numero, limpio, "error", f"Línea {numero}: {exc}."))
    return _resumen(ruta.name, True, lineas, huella_archivo)


def apuntar_jornada(con, recibidos, usuario: str, mes: str, huella_vista: str, hoy: date | None = None) -> dict:
    """Pasa al registro de jornada las líneas nuevas de la propuesta vista. Nunca cambia ni borra un fichaje: añade
    filas (las correcciones sustituyen a la anterior, que se queda en el historial)."""
    from . import jornada

    propuesta = leer_jornada(con, recibidos, usuario, mes, hoy)
    nuevas = _comprobar_vista(propuesta, huella_vista)
    p = persona_que_ficha(con, usuario)
    anadidos = corregidos = 0
    with transaccion(con):
        for x in nuevas:
            d = x.datos
            if d["corrige"]:
                id_j = jornada.corregir(con, d["corrige"], d["entrada"], d["salida"], d["pausa_min"], MOTIVO_ARCHIVO)
                corregidos += 1
            else:
                id_j = jornada.anadir(con, p["id"], d["fecha"], d["entrada"], d["salida"], d["pausa_min"],
                                      MOTIVO_ARCHIVO)
                anadidos += 1
            _anotar_importada(con, "jornada", p["id"], propuesta["archivo"], x, id_j)
    return {"anadidos": anadidos, "corregidos": corregidos, "errores": propuesta["error"]}
