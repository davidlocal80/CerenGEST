"""Currículum de proyectos (P19, tarea 3).

- En cada expediente, lo que sale en el currículum (`curriculum_proyectos`): incluirlo o no, título público,
  descripción corta, año, emplazamiento (municipio y provincia, nunca la dirección), uso, superficie, PEM, trabajo del
  estudio y premios. **Un dato vacío es el propuesto desde la ficha** (año del final o del encargo, emplazamiento,
  uso, superficie construida, PEM y el tipo de encargo como trabajo del estudio), así que corregir la ficha lo cambia.
- Hasta seis fotos elegidas entre las de la carpeta de fotos y del diario de obra del expediente, con su orden
  (`curriculum_fotos`, ruta relativa a la carpeta del expediente).
- **Nombre del cliente:** solo si es una persona jurídica o una administración, o si tiene anotado el consentimiento
  de imágenes o de publicación; si no, «Promotor privado».
- La pantalla filtra, ordena y elige; genera Word (y PDF con Word) con la plantilla `curriculum.docx`, en la carpeta
  de exportaciones (`Curriculum/`). Selecciones guardadas con nombre (`curriculum_selecciones`).
"""

from __future__ import annotations

import json
import re
import tempfile
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path

from . import archivo, rutas
from .bd import ahora, id_fijo, nuevo_id, transaccion
from .terceros import DatoInvalido

MAX_FOTOS = 6
FOTOS_EN_DOCUMENTO = frozenset({".jpg", ".jpeg", ".png"})       # las que Word admite sin convertir
LADO_FOTO = 1600                                                # px: las fotos se reducen antes de ir al Word
PROMOTOR_PRIVADO = "Promotor privado"
CONSENTIMIENTOS_PUBLICAR = ("imagenes", "publicacion")
TIPOS_CLIENTE = {"particular": "Particular", "empresa": "Empresa", "administracion": "Administración"}
ORDENES = {"anio": "Año (más reciente primero)", "pem": "PEM (mayor primero)",
           "superficie": "Superficie (mayor primero)", "titulo": "Título"}
FORMATOS = {"fichas": "Una ficha por proyecto, con fotos", "tabla": "Listado en tabla"}
CAMPOS = ("titulo", "descripcion", "anio", "municipio", "provincia", "uso", "superficie", "pem", "papel", "premios")
CARPETA = "Curriculum"


def _id(id_expediente: str) -> str:
    return id_fijo("curriculum", id_expediente)


# --- Lo propuesto desde la ficha y lo guardado -------------------------------------------------------------------

def _decimal(texto) -> Decimal | None:
    """«1.234,5» (como se escribe aquí) o «186.40» (como lo guarda la ficha) → Decimal. Vacío o raro → None."""
    texto = str(texto or "").strip()
    if "," in texto:
        texto = texto.replace(".", "").replace(",", ".")
    if not texto:
        return None
    try:
        return Decimal(texto)
    except InvalidOperation:
        return None


def propuesta(con, id_expediente: str) -> dict:
    """Lo que sale de la ficha y del expediente, sin escribir nada."""
    from . import expedientes as exp
    from . import superficies as sup

    e = con.execute("""SELECT e.*, t.descripcion AS tipo_nombre FROM expedientes e
                       LEFT JOIN tipos_encargo t ON t.codigo = e.tipo_encargo WHERE e.id = ?""",
                    (id_expediente,)).fetchone()
    if e is None:
        raise DatoInvalido("No existe ese expediente.")
    f = exp.ficha(con, id_expediente)
    superficie = _decimal(f.get("obra.sup_construida"))
    if superficie is None:
        construida = sup.superficie_construida(sup.filas(con, id_expediente))
        superficie = Decimal(str(construida)) if construida else None
    pem = _decimal(f.get("obra.pem"))
    fecha = e["fecha_fin"] or e["fecha_encargo"] or e["fecha_alta"]
    # la descripción del tipo de encargo lleva a veces una nota interna entre paréntesis («los viajes… se suman»)
    papel = re.sub(r"\s*\(.*\)\s*$", "", e["tipo_nombre"] or "") or None
    return {"titulo": e["titulo"], "descripcion": None, "anio": int(fecha[:4]) if fecha else None,
            "municipio": f.get("emplazamiento.municipio") or None, "provincia": f.get("emplazamiento.provincia") or None,
            "uso": (f.get("obra.uso") or "").replace("_", " ") or None,
            "superficie": superficie.normalize() if superficie is not None else None,
            "pem": int(pem * 100) if pem is not None else None, "papel": papel, "premios": None}


def guardado(con, id_expediente: str):
    return con.execute("SELECT * FROM curriculum_proyectos WHERE id = ?", (_id(id_expediente),)).fetchone()


def datos(con, id_expediente: str) -> dict:
    """Lo que sale en el currículum: lo guardado y, donde está vacío, lo propuesto. `escrito`: qué campos se han
    corregido a mano."""
    p = propuesta(con, id_expediente)
    g = guardado(con, id_expediente)
    escrito = {}
    if g is not None:
        for campo in CAMPOS:
            valor = g["pem_cent"] if campo == "pem" else g[campo]
            if valor not in (None, ""):
                escrito[campo] = Decimal(valor) if campo == "superficie" else valor
    return {**p, **escrito, "incluir": bool(g and g["incluir"]), "escrito": set(escrito), "propuesta": p,
            "expediente_id": id_expediente}


def guardar(con, id_expediente: str, valores: dict, incluir: bool, fotos: list[str] | None = None,
            carpeta_expedientes=None) -> None:
    """Guarda lo escrito (vacío = lo de la ficha) y, si se da `fotos` (rutas relativas, en orden), las fotos."""
    if not con.execute("SELECT 1 FROM expedientes WHERE id = ?", (id_expediente,)).fetchone():
        raise DatoInvalido("No existe ese expediente.")
    limpio = {}
    for campo in CAMPOS:
        texto = " ".join(str(valores.get(campo) or "").split()) if campo != "descripcion" else \
            str(valores.get(campo) or "").strip()
        limpio[campo] = texto or None
    if limpio["anio"] is not None:
        if not limpio["anio"].isdigit() or not 1900 <= int(limpio["anio"]) <= 2100:
            raise DatoInvalido("El año es un número de cuatro cifras.", campo="anio")
        limpio["anio"] = int(limpio["anio"])
    if limpio["superficie"] is not None:
        sup = _numero(limpio["superficie"].replace("m²", "").replace("m2", ""))
        if sup is None or sup <= 0:
            raise DatoInvalido("La superficie es un número de metros cuadrados.", campo="superficie")
        limpio["superficie"] = str(sup.normalize())
    pem = None
    if limpio.pop("pem") is not None:
        from .contabilidad import a_centimos

        try:
            pem = a_centimos(str(valores.get("pem")))
        except DatoInvalido as exc:
            raise DatoInvalido("El PEM es un importe en euros.", campo="pem") from exc
    if limpio["descripcion"] and len(limpio["descripcion"]) > 1200:
        raise DatoInvalido("La descripción es corta: como mucho 1.200 caracteres.", campo="descripcion")
    if fotos is not None:
        fotos = [f for f in fotos if f]
        if len(fotos) > MAX_FOTOS:
            raise DatoInvalido(f"Como mucho {MAX_FOTOS} fotos.", campo="fotos")
        validas = {f["ruta"] for f in fotos_disponibles(con, id_expediente, carpeta_expedientes)}
        if any(f not in validas for f in fotos):
            raise DatoInvalido("Esa foto no está en la carpeta del expediente.", campo="fotos")
    with transaccion(con):
        con.execute(
            """INSERT INTO curriculum_proyectos (id, expediente_id, incluir, titulo, descripcion, anio, municipio,
                   provincia, uso, superficie, pem_cent, papel, premios, modificado)
               VALUES (:id, :e, :incluir, :titulo, :descripcion, :anio, :municipio, :provincia, :uso, :superficie,
                   :pem, :papel, :premios, :ahora)
               ON CONFLICT (id) DO UPDATE SET incluir = excluded.incluir, titulo = excluded.titulo,
                   descripcion = excluded.descripcion, anio = excluded.anio, municipio = excluded.municipio,
                   provincia = excluded.provincia, uso = excluded.uso, superficie = excluded.superficie,
                   pem_cent = excluded.pem_cent, papel = excluded.papel, premios = excluded.premios,
                   modificado = excluded.modificado""",
            dict(id=_id(id_expediente), e=id_expediente, incluir=int(incluir), pem=pem, ahora=ahora(), **limpio))
        if fotos is not None:
            con.execute("DELETE FROM curriculum_fotos WHERE expediente_id = ?", (id_expediente,))
            for orden, ruta in enumerate(fotos, start=1):
                con.execute("INSERT INTO curriculum_fotos (id, expediente_id, ruta, orden, creado) VALUES (?,?,?,?,?)",
                            (nuevo_id(), id_expediente, ruta, orden, ahora()))


# --- Fotos -----------------------------------------------------------------------------------------------------------

def fotos_elegidas(con, id_expediente: str) -> list[str]:
    return [r for (r,) in con.execute("SELECT ruta FROM curriculum_fotos WHERE expediente_id = ? ORDER BY orden",
                                      (id_expediente,))]


def fotos_disponibles(con, id_expediente: str, carpeta_expedientes, limite: int = 120) -> list[dict]:
    """Fotos JPG o PNG de la carpeta de fotos y del diario de obra del expediente, de la más reciente a la más
    antigua (por nombre, que lleva la fecha). Ruta relativa a la carpeta del expediente."""
    from . import obra

    if not carpeta_expedientes:
        return []
    try:
        raiz = archivo.carpeta_de(con, id_expediente, carpeta_expedientes)
    except DatoInvalido:
        return []
    encontradas: dict[str, Path] = {}
    for sub in (archivo.carpeta_fotos(con, id_expediente), f"{obra.carpeta_obra(con, id_expediente)}/Diario"):
        try:
            carpeta = rutas.dentro_de(raiz, sub)
        except DatoInvalido:
            continue
        if carpeta.is_dir():
            for f in carpeta.rglob("*"):
                if f.is_file() and f.suffix.lower() in FOTOS_EN_DOCUMENTO:
                    encontradas[f.relative_to(raiz).as_posix()] = f
    lista = sorted(encontradas, key=lambda r: (Path(r).name, r), reverse=True)[:limite]
    return [{"ruta": r, "nombre": Path(r).name} for r in lista]


def ruta_foto(con, id_expediente: str, relativa: str, carpeta_expedientes) -> Path:
    """La ruta de una foto del expediente, sin salirse de su carpeta y solo con extensión de foto."""
    if not carpeta_expedientes or Path(relativa).suffix.lower() not in FOTOS_EN_DOCUMENTO:
        raise DatoInvalido("Esa foto no se puede abrir.")
    return rutas.dentro_de(archivo.carpeta_de(con, id_expediente, carpeta_expedientes), relativa)


# --- Nombre del cliente --------------------------------------------------------------------------------------------

def tipo_cliente(t) -> str | None:
    if t is None:
        return None
    if t["es_administracion"]:
        return "administracion"
    return "empresa" if t["tipo_persona"] == "juridica" else "particular"


def nombre_publico(con, id_expediente: str) -> str:
    """El nombre del cliente si se puede publicar; si no, «Promotor privado». Sin cliente, vacío."""
    t = con.execute("""SELECT t.* FROM expedientes e JOIN terceros t ON t.id = e.cliente_id WHERE e.id = ?""",
                    (id_expediente,)).fetchone()
    if t is None:
        return ""
    if t["anonimizado"]:
        return PROMOTOR_PRIVADO
    if tipo_cliente(t) in ("empresa", "administracion"):
        return t["nombre"]
    marcas = ", ".join("?" for _ in CONSENTIMIENTOS_PUBLICAR)
    if con.execute(f"SELECT 1 FROM consentimientos WHERE tercero_id = ? AND clase IN ({marcas})",
                   (t["id"], *CONSENTIMIENTOS_PUBLICAR)).fetchone():
        return t["nombre"]
    return PROMOTOR_PRIVADO


# --- La lista de la pantalla ---------------------------------------------------------------------------------------

FILTROS = ("categoria", "uso", "desde", "hasta", "sup_min", "sup_max", "pem_min", "pem_max", "provincia",
           "tipo_cliente")


def _numero(texto) -> Decimal | None:
    """Un número escrito por una persona: «1.000.000» y «1.000» son miles; «12,5» o «12.5», decimales."""
    texto = str(texto or "").strip().replace(" ", "")
    if re.fullmatch(r"\d{1,3}(\.\d{3})+", texto):
        texto = texto.replace(".", "")
    return _decimal(texto)


def proyectos(con, filtros: dict | None = None, filtro: str = "", params=(), *, orden: str = "anio") -> list[dict]:
    """Los expedientes marcados para el currículum que cumplen los filtros, con sus datos ya resueltos."""
    filtros = filtros or {}
    filas = con.execute(
        """SELECT e.id, e.codigo, e.categoria, k.nombre AS categoria_nombre, t.tipo_persona, t.es_administracion
           FROM curriculum_proyectos c JOIN expedientes e ON e.id = c.expediente_id
           LEFT JOIN categorias_encargo k ON k.codigo = e.categoria
           LEFT JOIN terceros t ON t.id = e.cliente_id
           WHERE c.incluir = 1""" + filtro, list(params)).fetchall()
    salida = []
    for f in filas:
        d = datos(con, f["id"])
        d.update(codigo=f["codigo"], categoria=f["categoria"], categoria_nombre=f["categoria_nombre"],
                 tipo_cliente=tipo_cliente(f) if f["tipo_persona"] else None,
                 cliente=nombre_publico(con, f["id"]), fotos=fotos_elegidas(con, f["id"]))
        if _cumple(d, filtros):
            salida.append(d)
    claves = {"anio": lambda d: (-(d["anio"] or 0), d["codigo"]),
              "pem": lambda d: (-(d["pem"] or 0), d["codigo"]),
              "superficie": lambda d: (-(d["superficie"] or 0), d["codigo"]),
              "titulo": lambda d: ((d["titulo"] or "").lower(), d["codigo"])}
    return sorted(salida, key=claves.get(orden, claves["anio"]))


def _cumple(d: dict, f: dict) -> bool:
    def entre(valor, minimo, maximo) -> bool:
        lo, hi = _numero(minimo), _numero(maximo)
        if lo is None and hi is None:
            return True
        if valor is None:
            return False
        return (lo is None or valor >= lo) and (hi is None or valor <= hi)

    if f.get("categoria") and d["categoria"] != f["categoria"]:
        return False
    if f.get("uso") and (f["uso"].lower() not in (d["uso"] or "").lower()):
        return False
    if f.get("provincia") and f["provincia"].lower() != (d["provincia"] or "").lower():
        return False
    if f.get("tipo_cliente") and d["tipo_cliente"] != f["tipo_cliente"]:
        return False
    pem_euros = Decimal(d["pem"]) / 100 if d["pem"] is not None else None
    return (entre(d["anio"], f.get("desde"), f.get("hasta")) and entre(d["superficie"], f.get("sup_min"), f.get("sup_max"))
            and entre(pem_euros, f.get("pem_min"), f.get("pem_max")))


def opciones(con) -> dict:
    """Valores de los desplegables de los filtros (de lo que hay en el currículum)."""
    usos, provincias = set(), set()
    for (id_e,) in con.execute("SELECT expediente_id FROM curriculum_proyectos WHERE incluir = 1"):
        d = datos(con, id_e)
        if d["uso"]:
            usos.add(d["uso"])
        if d["provincia"]:
            provincias.add(d["provincia"])
    return {"usos": sorted(usos), "provincias": sorted(provincias)}


# --- Selecciones guardadas ----------------------------------------------------------------------------------------

def selecciones(con) -> list:
    return con.execute("SELECT * FROM curriculum_selecciones ORDER BY nombre COLLATE NOCASE").fetchall()


def seleccion(con, id_seleccion: str):
    return con.execute("SELECT * FROM curriculum_selecciones WHERE id = ?", (id_seleccion,)).fetchone()


def guardar_seleccion(con, nombre: str, filtros: dict, expedientes: list[str], formato: str, presentacion: str,
                      usuario: str | None = None) -> str:
    """Guarda (o sustituye, si ya hay una con ese nombre) una selección."""
    nombre = " ".join((nombre or "").split())
    if not nombre:
        raise DatoInvalido("Ponle un nombre a la selección.", campo="nombre_seleccion")
    if formato not in FORMATOS:
        raise DatoInvalido("Elige el formato.", campo="formato")
    filtros = {k: v for k, v in (filtros or {}).items() if k in FILTROS + ("orden",) and v}
    existente = next((s for s in selecciones(con) if s["nombre"].lower() == nombre.lower()), None)
    with transaccion(con):
        if existente:
            con.execute("""UPDATE curriculum_selecciones SET filtros = ?, expedientes = ?, formato = ?, presentacion = ?,
                           modificado = ? WHERE id = ?""",
                        (json.dumps(filtros, ensure_ascii=False), json.dumps(expedientes), formato,
                         (presentacion or "").strip() or None, ahora(), existente["id"]))
            return existente["id"]
        id_s = nuevo_id()
        con.execute("""INSERT INTO curriculum_selecciones (id, nombre, filtros, expedientes, formato, presentacion,
                       usuario_id, creado, modificado) VALUES (?,?,?,?,?,?,?,?,?)""",
                    (id_s, nombre, json.dumps(filtros, ensure_ascii=False), json.dumps(expedientes), formato,
                     (presentacion or "").strip() or None, usuario, ahora(), ahora()))
    return id_s


def borrar_seleccion(con, id_seleccion: str) -> None:
    with transaccion(con):
        con.execute("DELETE FROM curriculum_selecciones WHERE id = ?", (id_seleccion,))


def presentacion_de_partida(con) -> str:
    from .documentos import datos_estudio

    e = datos_estudio(con)
    return (f"{e.get('nombre') or 'El estudio'} es un estudio de arquitectura"
            f"{' con sede en ' + e['municipio'] if e.get('municipio') else ''}. Estos son algunos de sus proyectos.")


# --- El documento --------------------------------------------------------------------------------------------------

def _euros(cent: int | None) -> str:
    from .documentos import euros

    return euros(Decimal(cent) / 100) if cent is not None else ""


def _m2(valor: Decimal | None) -> str:
    if valor is None:
        return ""
    from .documentos import numero

    return f"{numero(valor)} m²"


def _reducida(origen: Path, carpeta: Path) -> Path:
    """Copia reducida (lado mayor `LADO_FOTO`) en JPEG, para que el Word no pese lo que pesan las fotos del móvil."""
    from PIL import Image, ImageOps

    destino = carpeta / f"{nuevo_id()}.jpg"
    with Image.open(origen) as img:
        img = ImageOps.exif_transpose(img).convert("RGB")
        img.thumbnail((LADO_FOTO, LADO_FOTO))
        img.save(destino, "JPEG", quality=85)
    return destino


def generar(con, ids: list[str], *, carpeta_plantillas, carpeta_salida, carpeta_expedientes=None,
            formato: str = "fichas", titulo: str = "", presentacion: str = "", pdf: bool = True,
            hoy: date | None = None) -> list[Path]:
    """Word (y PDF con Word) con los proyectos `ids`, en ese orden, en `<carpeta_salida>/Curriculum/`. Solo
    expedientes marcados para el currículum; las fotos que falten en este equipo se saltan."""
    from docx.shared import Mm
    from docxtpl import DocxTemplate, InlineImage
    from jinja2 import ChainableUndefined, Environment

    from . import documentos as docs
    from . import plantillas_ejemplo

    if formato not in FORMATOS:
        raise DatoInvalido("Elige el formato.", campo="formato")
    if not ids:
        raise DatoInvalido("Elige al menos un proyecto.")
    if not (carpeta_plantillas and carpeta_salida):
        raise DatoInvalido("Faltan la carpeta de plantillas o la de exportaciones en este equipo (Este equipo).")
    plantilla = Path(carpeta_plantillas) / docs.PLANTILLA_CURRICULUM
    if not plantilla.exists():
        plantillas_ejemplo.crear_si_faltan(carpeta_plantillas)
    hoy = hoy or date.today()
    tpl = DocxTemplate(str(plantilla))
    lista = []
    with tempfile.TemporaryDirectory(prefix="cerengest_cv_") as tmp:
        for id_e in ids:
            g = guardado(con, id_e)
            if g is None or not g["incluir"]:
                raise DatoInvalido("Hay un proyecto elegido que no está marcado para el currículum.")
            d = datos(con, id_e)
            imagenes = []
            if formato == "fichas":
                for rel in fotos_elegidas(con, id_e):
                    try:
                        ruta = ruta_foto(con, id_e, rel, carpeta_expedientes)
                    except DatoInvalido:
                        continue
                    if ruta.is_file():
                        imagenes.append(InlineImage(tpl, str(_reducida(ruta, Path(tmp))), width=Mm(72)))
            emplazamiento = ", ".join(x for x in (d["municipio"], d["provincia"]) if x)
            datos_linea = " · ".join(x for x in (
                f"Uso: {d['uso']}" if d["uso"] else "", f"Superficie: {_m2(d['superficie'])}" if d["superficie"] else "",
                f"PEM: {_euros(d['pem'])}" if d["pem"] is not None else "") if x)
            lista.append({"titulo": d["titulo"] or "", "anio": d["anio"] or "", "emplazamiento": emplazamiento,
                          "uso": d["uso"] or "", "superficie_texto": _m2(d["superficie"]),
                          "pem_texto": _euros(d["pem"]), "cliente": nombre_publico(con, id_e), "papel": d["papel"] or "",
                          "descripcion": d["descripcion"] or "", "premios": d["premios"] or "", "datos": datos_linea,
                          "fotos": imagenes})
        contexto = {"estudio": docs.datos_estudio(con), "fecha": docs.fecha_larga(hoy),
                    "cv": {"fecha": docs.fecha_larga(hoy), "titulo": (titulo or "").strip(), "formato": formato,
                           "presentacion": [p.strip() for p in (presentacion or "").split("\n") if p.strip()],
                           "proyectos": lista}}
        try:
            tpl.render(contexto, jinja_env=Environment(undefined=ChainableUndefined, autoescape=True))
        except Exception as exc:
            raise DatoInvalido(f"La plantilla {docs.PLANTILLA_CURRICULUM} tiene un hueco mal escrito: {exc}") from exc
        carpeta = Path(carpeta_salida) / CARPETA
        carpeta.mkdir(parents=True, exist_ok=True)
        base = f"curriculum_{datetime.now():%Y-%m-%d_%H%M%S}"
        if titulo.strip():
            base += "_" + archivo.nombre_seguro(titulo.strip(), 40)
        docx = carpeta / f"{base}.docx"
        tpl.save(str(docx))
    archivos = [docx]
    if pdf:
        archivos.append(docs.a_pdf(docx))
    return archivos
