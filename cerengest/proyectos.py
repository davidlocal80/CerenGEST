"""Proyectos (P25): un viaje, una reforma, una inversión… de una persona o de una pareja o familia.

No son expedientes: los expedientes son encargos de arquitectura (honorarios, visado, tipos de encargo, códigos
E26_…) y los leen muchas pantallas del estudio. Un proyecto tiene su propia tabla y lo justo:

- **Presupuesto por partidas** (alojamiento, transporte, materiales…) y **gastado frente a previsto**: lo gastado son
  los gastos e ingresos de casa (`gasto_personal`, `ingreso_personal`) que llevan el proyecto, y su partida si la
  tienen. En la entidad de una persona cuenta su parte de un gasto compartido.
- **Quién paga qué** (en una pareja o familia): lo pagado por el banco común y por cada miembro de su bolsillo, y lo
  que le toca a cada uno por los porcentajes del proyecto (si tiene los suyos) o por los de los miembros.
- **Tareas** con fecha, que salen en la agenda junto con las fechas del proyecto, y **documentos** (fotos, PDF) en la
  carpeta de documentos de la entidad, en `Proyectos/<código>/`.

Una reforma lleva sus propias partidas; si la hace el estudio, su expediente sigue en el estudio (ronda de definición,
pregunta 3). El módulo es «proyectos»; solo existe en la entidad de una persona y en una pareja o familia.
"""

from __future__ import annotations

import json
from datetime import date
from decimal import Decimal
from pathlib import Path

from . import contabilidad as cont
from . import operaciones as op
from . import rutas
from .bd import ahora, nuevo_id, transaccion, usuario_actual
from .terceros import DatoInvalido

TIPOS = {"viaje": "Viaje", "reforma": "Reforma", "inversion": "Inversión", "otro": "Otro"}
ESTADOS = {"abierto": "Abierto", "terminado": "Terminado", "anulado": "Anulado"}
CARPETA = "Proyectos"
EXTENSIONES = {".jpg", ".jpeg", ".png", ".webp", ".heic", ".pdf", ".docx", ".xlsx", ".txt"}
SE_VEN_EN_LINEA = {".jpg", ".jpeg", ".png", ".webp", ".pdf"}
MAX_BYTES = 40 * 1024 * 1024
TIPOS_DE_GASTO = ("gasto_personal", "ingreso_personal")


def existe_en(con) -> bool:
    """Los proyectos existen en la entidad de una persona y en una pareja o familia, no en la comunidad."""
    return op.es_persona(con) or op.es_grupo(con)


# --- Proyectos -----------------------------------------------------------------------------------------------------

def siguiente_codigo(con, anio: int | None = None) -> str:
    """PR26_001, PR26_002…"""
    anio = anio or date.today().year
    prefijo = f"PR{anio % 100:02d}_"
    numeros = [int(f[0][len(prefijo):]) for f in con.execute("SELECT codigo FROM proyectos WHERE codigo LIKE ?",
                                                             (prefijo + "%",)) if f[0][len(prefijo):].isdigit()]
    return f"{prefijo}{max(numeros, default=0) + 1:03d}"


def _fecha(texto: str | None, campo: str) -> str | None:
    from . import fechas

    return fechas.leer(texto, campo) if (texto or "").strip() else None


def _datos(nombre: str, tipo: str, desde, hasta, notas) -> dict:
    nombre = (nombre or "").strip()
    if not nombre:
        raise DatoInvalido("Escribe el nombre del proyecto.", campo="nombre")
    if tipo not in TIPOS:
        raise DatoInvalido("Elige el tipo de proyecto.", campo="tipo")
    desde, hasta = _fecha(desde, "desde"), _fecha(hasta, "hasta")
    if desde and hasta and hasta < desde:
        raise DatoInvalido("El final no puede ser antes del principio.", campo="hasta")
    return {"nombre": nombre, "tipo": tipo, "desde": desde, "hasta": hasta, "notas": (notas or "").strip() or None}


def crear(con, nombre: str, tipo: str, desde: str | None = None, hasta: str | None = None,
          notas: str | None = None) -> str:
    if not existe_en(con):
        raise DatoInvalido("Los proyectos son de la entidad de una persona o de una pareja o familia.")
    d = _datos(nombre, tipo, desde, hasta, notas)
    id_p = nuevo_id()
    with transaccion(con):
        codigo = siguiente_codigo(con, int((d["desde"] or date.today().isoformat())[:4]))
        con.execute("INSERT INTO proyectos (id, codigo, nombre, tipo, desde, hasta, notas, creado, modificado)"
                    " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (id_p, codigo, d["nombre"], d["tipo"], d["desde"], d["hasta"], d["notas"], ahora(), ahora()))
    return id_p


def cambiar(con, id_p: str, nombre: str, tipo: str, desde: str | None, hasta: str | None, notas: str | None,
            estado: str) -> None:
    obtener(con, id_p)
    d = _datos(nombre, tipo, desde, hasta, notas)
    if estado not in ESTADOS:
        raise DatoInvalido("Estado no válido.", campo="estado")
    with transaccion(con):
        con.execute("UPDATE proyectos SET nombre = ?, tipo = ?, desde = ?, hasta = ?, notas = ?, estado = ?,"
                    " modificado = ? WHERE id = ?",
                    (d["nombre"], d["tipo"], d["desde"], d["hasta"], d["notas"], estado, ahora(), id_p))


def obtener(con, id_p: str):
    p = con.execute("SELECT * FROM proyectos WHERE id = ?", (id_p,)).fetchone()
    if p is None:
        raise DatoInvalido("Ese proyecto no existe.")
    return p


def lista(con, *, todos: bool = False) -> list[dict]:
    sql = "SELECT * FROM proyectos" + ("" if todos else " WHERE estado <> 'anulado'")
    return [{**dict(p), **_cuentas(con, p["id"])} for p in con.execute(sql + " ORDER BY COALESCE(desde, creado) DESC")]


def abiertos(con) -> list:
    return con.execute("SELECT id, codigo, nombre FROM proyectos WHERE estado = 'abierto' ORDER BY codigo").fetchall()


# --- Partidas del presupuesto -------------------------------------------------------------------------------------

def partidas(con, id_p: str) -> list:
    return con.execute("SELECT * FROM proyecto_partidas WHERE proyecto_id = ? ORDER BY orden, nombre",
                       (id_p,)).fetchall()


def anadir_partida(con, id_p: str, nombre: str, previsto: str | None) -> str:
    obtener(con, id_p)
    nombre = (nombre or "").strip()
    if not nombre:
        raise DatoInvalido("Escribe el nombre de la partida.", campo="partida")
    previsto_cent = cont.a_centimos(previsto) if (previsto or "").strip() else 0
    if previsto_cent < 0:
        raise DatoInvalido("Lo previsto no puede ser negativo.", campo="previsto")
    id_x = nuevo_id()
    with transaccion(con):
        if con.execute("SELECT 1 FROM proyecto_partidas WHERE proyecto_id = ? AND lower(nombre) = lower(?)",
                       (id_p, nombre)).fetchone():
            raise DatoInvalido(f"Ya hay una partida «{nombre}».", campo="partida")
        orden = con.execute("SELECT COALESCE(MAX(orden), 0) + 1 FROM proyecto_partidas WHERE proyecto_id = ?",
                            (id_p,)).fetchone()[0]
        con.execute("INSERT INTO proyecto_partidas (id, proyecto_id, nombre, previsto_cent, orden, creado)"
                    " VALUES (?, ?, ?, ?, ?, ?)", (id_x, id_p, nombre, previsto_cent, orden, ahora()))
    return id_x


def cambiar_previsto(con, id_x: str, previsto: str | None) -> None:
    previsto_cent = cont.a_centimos(previsto) if (previsto or "").strip() else 0
    if previsto_cent < 0:
        raise DatoInvalido("Lo previsto no puede ser negativo.", campo="previsto")
    with transaccion(con):
        con.execute("UPDATE proyecto_partidas SET previsto_cent = ? WHERE id = ?", (previsto_cent, id_x))


# --- Lo gastado ----------------------------------------------------------------------------------------------------

def opciones(con) -> dict[str, str]:
    """Para el desplegable de un gasto o un ingreso: cada proyecto abierto y cada una de sus partidas."""
    salida = {}
    for p in abiertos(con):
        salida[p["id"]] = f"{p['codigo']} · {p['nombre']}"
        for x in partidas(con, p["id"]):
            salida[f"{p['id']}|{x['id']}"] = f"{p['codigo']} · {p['nombre']} › {x['nombre']}"
    return salida


def leer_destino(con, valor: str | None) -> dict:
    """«proyecto» o «proyecto|partida» del formulario → {"proyecto", "partida"} (vacío si no lleva)."""
    valor = (valor or "").strip()
    if not valor:
        return {}
    id_p, _, id_x = valor.partition("|")
    p = con.execute("SELECT id, estado FROM proyectos WHERE id = ?", (id_p,)).fetchone()
    if p is None:
        raise DatoInvalido("Ese proyecto no existe.", campo="proyecto")
    if p["estado"] == "anulado":
        raise DatoInvalido("Ese proyecto está anulado.", campo="proyecto")
    if id_x and not con.execute("SELECT 1 FROM proyecto_partidas WHERE id = ? AND proyecto_id = ?",
                                (id_x, id_p)).fetchone():
        raise DatoInvalido("Esa partida no es de ese proyecto.", campo="proyecto")
    return {"proyecto": id_p, "partida": id_x or None}


def movimientos(con, id_p: str) -> list[dict]:
    """Los gastos e ingresos del proyecto (los vigentes). `importe`: lo que cuenta (gasto en positivo, ingreso en
    negativo; en la entidad de una persona, su parte de un gasto compartido)."""
    salida = []
    for o in con.execute(
            f"""SELECT * FROM operaciones WHERE estado = 'activa' AND tipo IN ({",".join("?" * len(TIPOS_DE_GASTO))})
                AND json_extract(datos, '$.proyecto') = ? ORDER BY fecha DESC, creado DESC""",
            (*TIPOS_DE_GASTO, id_p)):
        d = json.loads(o["datos"])
        importe = int(d.get("mi_parte_cent") or o["importe_cent"]) if o["tipo"] == "gasto_personal" \
            else -int(o["importe_cent"])
        salida.append({"id": o["id"], "fecha": o["fecha"], "concepto": o["concepto"], "tipo": o["tipo"],
                       "importe": importe, "partida": d.get("partida"), "pagador": d.get("banco")})
    return salida


def _cuentas(con, id_p: str) -> dict:
    movs = movimientos(con, id_p)
    previsto = sum(x["previsto_cent"] for x in partidas(con, id_p))
    gastado = sum(m["importe"] for m in movs)
    return {"previsto": previsto, "gastado": gastado, "queda": previsto - gastado, "n_movimientos": len(movs)}


def resumen(con, id_p: str) -> dict:
    """Ficha del proyecto: por partida, lo previsto y lo gastado; y, en una pareja o familia, quién paga qué."""
    p = obtener(con, id_p)
    movs = movimientos(con, id_p)
    filas = []
    for x in partidas(con, id_p):
        gastado = sum(m["importe"] for m in movs if m["partida"] == x["id"])
        filas.append({"partida": x, "previsto": x["previsto_cent"], "gastado": gastado,
                      "queda": x["previsto_cent"] - gastado})
    sin_partida = sum(m["importe"] for m in movs if not m["partida"])
    salida = {"proyecto": p, "partidas": filas, "sin_partida": sin_partida, "movimientos": movs,
              "reparto_propio": reparto_propio(con, id_p), **_cuentas(con, id_p)}
    if op.es_grupo(con):
        salida["quien_paga"] = quien_paga(con, id_p, movs)
    return salida


# --- Quién paga qué (pareja o familia) -----------------------------------------------------------------------------

def reparto_propio(con, id_p: str) -> dict[str, Decimal] | None:
    fila = con.execute("SELECT reparto FROM proyectos WHERE id = ?", (id_p,)).fetchone()
    if not fila or not fila[0]:
        return None
    return {k: Decimal(v) for k, v in json.loads(fila[0]).items()}


def con_reparto_propio(con) -> set[str]:
    return {f[0] for f in con.execute("SELECT id FROM proyectos WHERE reparto IS NOT NULL AND reparto <> ''")}


def porcentajes(con, id_p: str) -> dict[str, Decimal]:
    """Los porcentajes del proyecto si tiene los suyos; si no, los de los miembros."""
    from . import grupo_reparto

    return reparto_propio(con, id_p) or grupo_reparto.porcentajes(con)


def fijar_reparto(con, id_p: str, valores: dict[str, str] | None) -> None:
    """Porcentajes propios del proyecto (código del miembro → %), o None para volver a los de los miembros."""
    from . import grupo_reparto

    obtener(con, id_p)
    if not op.es_grupo(con):
        raise DatoInvalido("El reparto por proyecto es de una pareja o familia.")
    guardado = None
    if valores:
        miembros = {m["codigo"] for m in grupo_reparto.miembros(con, todos=True)}
        limpio = {}
        for codigo, texto in valores.items():
            if codigo not in miembros:
                raise DatoInvalido("Ese miembro no existe.")
            pct = op._participacion(texto) if (texto or "").strip() not in ("", "0") else None
            if pct is not None:
                limpio[codigo] = pct
        if sum(Decimal(v) for v in limpio.values()) != 100:
            raise DatoInvalido("Los porcentajes del proyecto deben sumar el 100 %.", campo="reparto")
        guardado = json.dumps(limpio, sort_keys=True)
    with transaccion(con):
        con.execute("UPDATE proyectos SET reparto = ?, modificado = ? WHERE id = ?", (guardado, ahora(), id_p))


def quien_paga(con, id_p: str, movs: list[dict] | None = None) -> list[dict]:
    """Por miembro: lo que ha pagado de su bolsillo para el proyecto, lo que le toca y la diferencia. Lo pagado con el
    banco común lo han puesto todos (está en lo que cada uno ha aportado)."""
    from . import grupo_reparto

    movs = movimientos(con, id_p) if movs is None else movs
    pct = porcentajes(con, id_p)
    total = sum(m["importe"] for m in movs)
    toca = grupo_reparto.repartir(total, pct) if pct else {}
    salida = []
    for m in grupo_reparto.miembros(con, todos=True):
        pagado = sum(x["importe"] for x in movs if x["pagador"] == m["codigo"])
        if not pagado and m["codigo"] not in toca:
            continue
        salida.append({"miembro": m, "pct": pct.get(m["codigo"]), "pagado": pagado, "toca": toca.get(m["codigo"], 0)})
    comun = sum(x["importe"] for x in movs if not x["pagador"] or op._bolsa(con, x["pagador"])["clase"] != "socio")
    salida.append({"miembro": None, "pct": None, "pagado": comun, "toca": None})
    return salida


# --- Tareas --------------------------------------------------------------------------------------------------------

def tareas(con, id_p: str) -> list:
    return con.execute("SELECT * FROM proyecto_tareas WHERE proyecto_id = ? ORDER BY hecha IS NOT NULL,"
                       " COALESCE(fecha, '9999'), creado", (id_p,)).fetchall()


def anadir_tarea(con, id_p: str, texto: str, fecha: str | None = None) -> str:
    obtener(con, id_p)
    texto = (texto or "").strip()
    if not texto:
        raise DatoInvalido("Escribe la tarea.", campo="texto")
    id_t = nuevo_id()
    with transaccion(con):
        con.execute("INSERT INTO proyecto_tareas (id, proyecto_id, texto, fecha, creado) VALUES (?, ?, ?, ?, ?)",
                    (id_t, id_p, texto, _fecha(fecha, "fecha"), ahora()))
    return id_t


def marcar_tarea(con, id_t: str, hecha: bool) -> None:
    with transaccion(con):
        con.execute("UPDATE proyecto_tareas SET hecha = ? WHERE id = ?", (ahora() if hecha else None, id_t))


# --- Documentos ----------------------------------------------------------------------------------------------------

def documentos(con, id_p: str) -> list:
    return con.execute("SELECT * FROM proyecto_documentos WHERE proyecto_id = ? ORDER BY subido DESC",
                       (id_p,)).fetchall()


def carpeta_de(con, id_p: str, carpeta_documentos: Path | str | None) -> Path:
    from .notas import rutas_seguro

    if not carpeta_documentos:
        raise DatoInvalido("Este equipo no tiene carpeta de documentos: no se pueden guardar archivos.")
    return rutas.dentro_de(carpeta_documentos, Path(CARPETA) / rutas_seguro(obtener(con, id_p)["codigo"]))


def subir(con, id_p: str, nombre_original: str, contenido: bytes, carpeta_documentos) -> str:
    """Guarda un archivo del proyecto con un nombre que pone el programa (AAAAMMDD_<código>_NN.ext)."""
    from .notas import rutas_seguro

    ext = Path(nombre_original or "").suffix.lower()
    if ext not in EXTENSIONES:
        raise DatoInvalido("Solo fotos (jpg, png, webp, heic), PDF, Word, Excel o texto.", campo="archivo")
    if len(contenido) > MAX_BYTES:
        raise DatoInvalido("El archivo pasa de 40 MB.", campo="archivo")
    destino = carpeta_de(con, id_p, carpeta_documentos)
    destino.mkdir(parents=True, exist_ok=True)
    codigo = rutas_seguro(obtener(con, id_p)["codigo"])
    n = 1
    while True:
        nombre = f"{date.today():%Y%m%d}_{codigo}_{n:02d}{ext}"
        ruta = rutas.dentro_de(destino, nombre)
        if not ruta.exists():
            break
        n += 1
    ruta.write_bytes(contenido)
    id_d = nuevo_id()
    try:
        with transaccion(con):
            con.execute("INSERT INTO proyecto_documentos (id, proyecto_id, nombre, archivo, tamano, subido, subido_por)"
                        " VALUES (?, ?, ?, ?, ?, ?, ?)",
                        (id_d, id_p, Path(nombre_original).name[:200], nombre, len(contenido), ahora(),
                         usuario_actual.get()))
    except Exception:
        ruta.unlink(missing_ok=True)
        raise
    return id_d


def ruta_documento(con, id_d: str, carpeta_documentos) -> Path:
    d = con.execute("SELECT * FROM proyecto_documentos WHERE id = ?", (id_d,)).fetchone()
    if d is None:
        raise DatoInvalido("Ese documento no existe.")
    nombre = rutas.nombre_simple(d["archivo"], EXTENSIONES)
    return rutas.dentro_de(carpeta_de(con, d["proyecto_id"], carpeta_documentos), nombre)
