"""Impresos de colegios y ayuntamientos rellenados desde la ficha (P8, tarea 5).

- Los PDF están en la carpeta `Impresos` de las plantillas de cada equipo (los modelos que da cada colegio; no se
  versionan, como `impresos/` del proyecto).
- Para cada PDF, un archivo de correspondencias `<nombre>.campos.json`: campo del PDF → dato de la ficha. Los de
  partida van con el programa (`referencias/impresos/`); uno con el mismo nombre en la carpeta `Impresos` manda
  sobre él (así se puede corregir sin tocar el programa).
- CerenGEST rellena una **copia** con `pypdf` y la deja en la carpeta del expediente, anotada en sus documentos. El
  original no se toca. Los campos que no salen de la ficha (constructor, licencia, fechas de la obra…) se dejan
  vacíos y se rellenan a mano en el PDF: la correspondencia los lista en «a_mano».
- Un PDF sin campos rellenables se anota como tal y no se fuerza.

Valores de la correspondencia: texto con huecos `{dato}`. Dentro del hueco:
`{a|b}` = el primero que no esté vacío; `{si:a:b}` = b solo si a tiene valor; `{no:a:b}` = b solo si a está vacío.
Las casillas se marcan si el valor no queda vacío. Datos: los de la ficha y las plantillas Word (`promotor.nombre`,
`director_obra.num_colegiado`, `estudio.municipio`…), `fecha` (larga), `fecha_corta` y `hoy.dia`, `hoy.mes`, `hoy.anio`.
"""

from __future__ import annotations

import json
import re
from datetime import date
from pathlib import Path

from . import documentos as docs
from .bd import ahora, nuevo_id, transaccion, usuario_actual
from .terceros import DatoInvalido

CARPETA = "Impresos"                       # dentro de la carpeta de plantillas de este equipo
REFERENCIAS = Path(__file__).parent / "referencias" / "impresos"
_HUECO = re.compile(r"\{([^{}]+)\}")


# --- Correspondencias ------------------------------------------------------------------------------------------------

def _mapa(nombre_pdf: str, carpeta: Path | None) -> dict | None:
    nombre = Path(nombre_pdf).stem + ".campos.json"
    for origen in ([carpeta / nombre] if carpeta else []) + [REFERENCIAS / nombre]:
        if origen.is_file():
            try:
                return json.loads(origen.read_text(encoding="utf-8"))
            except (OSError, ValueError) as ex:
                raise DatoInvalido(f"El archivo de correspondencias {origen.name} está mal escrito: {ex}") from ex
    return None


def campos_del_pdf(ruta: Path) -> dict[str, dict]:
    """Campos rellenables del PDF: nombre → {tipo: texto|casilla, estados}."""
    from pypdf import PdfReader

    campos = PdfReader(str(ruta)).get_fields() or {}
    resultado = {}
    for nombre, c in campos.items():
        tipo = c.get("/FT")
        if tipo == "/Tx":
            resultado[nombre] = {"tipo": "texto"}
        elif tipo == "/Btn":
            resultado[nombre] = {"tipo": "casilla", "estados": [str(e) for e in c.get("/_States_", [])
                                                               if str(e) != "/Off"]}
    return resultado


def catalogo(carpeta_plantillas: Path | str | None) -> list[dict]:
    """Los impresos de la carpeta, con su correspondencia (o por qué no se pueden rellenar)."""
    if not carpeta_plantillas:
        return []
    carpeta = Path(carpeta_plantillas) / CARPETA
    if not carpeta.is_dir():
        return []
    resultado = []
    for pdf in sorted(carpeta.glob("*.pdf"), key=lambda p: p.name.lower()):
        try:
            mapa = _mapa(pdf.name, carpeta)
        except DatoInvalido as ex:
            resultado.append({"pdf": pdf.name, "titulo": pdf.stem, "estado": "error", "motivo": str(ex)})
            continue
        try:
            campos = campos_del_pdf(pdf)
        except Exception:
            campos = {}
        if not campos:
            estado, motivo = "sin_campos", "El PDF no tiene campos rellenables: se rellena a mano."
        elif mapa is None:
            estado, motivo = "sin_mapa", "Tiene campos, pero aún no hay correspondencias con la ficha."
        else:
            estado, motivo = "listo", ""
        resultado.append({"pdf": pdf.name, "titulo": (mapa or {}).get("titulo") or pdf.stem, "estado": estado,
                          "motivo": motivo, "momento": (mapa or {}).get("momento", ""),
                          "categorias": (mapa or {}).get("categorias", []), "a_mano": (mapa or {}).get("a_mano", []),
                          "nota": (mapa or {}).get("nota", "")})
    return resultado


def para_categoria(carpeta_plantillas, categoria: str | None) -> list[dict]:
    """Los impresos que se pueden rellenar para un expediente de esa categoría (lista vacía = todas)."""
    return [i for i in catalogo(carpeta_plantillas)
            if i["estado"] == "listo" and (not i["categorias"] or (categoria or "OTROS") in i["categorias"])]


# --- Datos y valores ------------------------------------------------------------------------------------------------

def _aplanar(d: dict, prefijo: str = "") -> dict[str, str]:
    plano: dict[str, str] = {}
    for k, v in d.items():
        clave = f"{prefijo}{k}"
        if isinstance(v, dict):
            plano.update(_aplanar(v, clave + "."))
        elif isinstance(v, (str, int)) and not isinstance(v, bool):
            plano[clave] = str(v)
    return plano


def datos(con, id_expediente: str, hoy: date | None = None) -> dict[str, str]:
    hoy = hoy or date.today()
    plano = _aplanar(docs.datos(con, id_expediente, hoy=hoy))
    plano.update({"hoy.dia": str(hoy.day), "hoy.mes": docs.MESES[hoy.month - 1], "hoy.anio": str(hoy.year)})
    return plano


def _hueco(expr: str, d: dict[str, str]) -> str:
    expr = expr.strip()
    for prefijo, quiere in (("si:", True), ("no:", False)):
        if expr.startswith(prefijo):
            condicion, _, nombre = expr[len(prefijo):].partition(":")
            return d.get(nombre.strip(), "") if bool(d.get(condicion.strip(), "").strip()) == quiere else ""
    return next((d[a.strip()] for a in expr.split("|") if d.get(a.strip(), "").strip()), "")


def valor(plantilla: str, d: dict[str, str]) -> str:
    """El texto de la correspondencia con los huecos rellenos; sin restos si un dato falta («Salamanca ()»)."""
    texto = _HUECO.sub(lambda m: _hueco(m.group(1), d), plantilla)
    texto = re.sub(r"\s*\(\s*\)", "", texto)
    texto = re.sub(r"\s+,", ",", texto)
    return re.sub(r"\s{2,}", " ", texto).strip(" ,·-")


# --- Rellenar ---------------------------------------------------------------------------------------------------------

def rellenar(con, id_expediente: str, nombre_pdf: str, carpeta_plantillas, carpeta_salida: Path | str,
             hoy: date | None = None) -> tuple[Path, list[str]]:
    """Rellena una copia del impreso y la deja en la carpeta del expediente. Devuelve la ruta y lo que queda vacío."""
    from pypdf import PdfReader, PdfWriter

    from . import rutas

    if not carpeta_plantillas:
        raise DatoInvalido("No hay carpeta de plantillas configurada en este equipo.")
    carpeta = Path(carpeta_plantillas) / CARPETA
    origen = rutas.dentro_de(carpeta, rutas.nombre_simple(nombre_pdf, frozenset({".pdf"})))
    if not origen.is_file():
        raise DatoInvalido(f"No está el impreso {nombre_pdf} en {carpeta}.")
    campos = campos_del_pdf(origen)
    if not campos:
        raise DatoInvalido(f"{nombre_pdf} no tiene campos rellenables: se rellena a mano.")
    mapa = _mapa(nombre_pdf, carpeta)
    if mapa is None:
        raise DatoInvalido(f"{nombre_pdf} aún no tiene correspondencias con la ficha.")
    e = con.execute("SELECT codigo, categoria FROM expedientes WHERE id = ?", (id_expediente,)).fetchone()
    if e is None:
        raise DatoInvalido("No existe ese expediente.")
    hoy = hoy or date.today()
    d = datos(con, id_expediente, hoy)
    valores, vacios = {}, []
    for campo, plantilla in mapa.get("campos", {}).items():
        if campo not in campos:
            continue                     # el colegio cambió el impreso: ese campo ya no está
        texto = valor(plantilla, d)
        if campos[campo]["tipo"] == "casilla":
            if texto and campos[campo]["estados"]:
                valores[campo] = campos[campo]["estados"][0]
        elif texto:
            valores[campo] = texto
        else:
            vacios.append(campo)
    escritor = PdfWriter(clone_from=PdfReader(str(origen)))
    for pagina in escritor.pages:
        escritor.update_page_form_field_values(pagina, valores, auto_regenerate=False)
    escritor.set_need_appearances_writer(True)     # el visor dibuja los textos con la letra del impreso
    salida = Path(carpeta_salida)
    salida.mkdir(parents=True, exist_ok=True)
    base = f"{docs._nombre_seguro(e['codigo'])}_{docs._nombre_seguro(Path(nombre_pdf).stem)}_{hoy:%Y-%m-%d}"
    destino, n = salida / f"{base}.pdf", 1
    while destino.exists():
        n += 1
        destino = salida / f"{base}_{n}.pdf"
    with open(destino, "xb") as f:
        escritor.write(f)
    with transaccion(con):
        con.execute("INSERT INTO documentos (id, expediente_id, presupuesto_id, plantilla, archivo, generado,"
                    " usuario_id) VALUES (?, ?, NULL, ?, ?, ?, ?)",
                    (nuevo_id(), id_expediente, nombre_pdf, destino.name, ahora(), usuario_actual.get()))
    return destino, vacios
