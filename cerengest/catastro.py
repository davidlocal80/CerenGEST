"""«Traer del Catastro» (P4, tarea 5).

A petición de la persona, consulta el servicio web público de **datos no protegidos** de la Dirección General del
Catastro (`OVCCallejero.asmx/Consulta_DNPRC`, respuesta XML) con la referencia catastral y propone dirección, código
postal, municipio y provincia, que se aceptan campo a campo. Uso, superficie construida y año de construcción se
enseñan como información (en la ficha salen de «Superficies y usos»). Solo sale del ordenador la referencia catastral.
Comprobado contra el servicio real el 17/11/2026.
"""

from __future__ import annotations

import re
import urllib.parse
import urllib.request

from defusedxml import ElementTree as ET

from .lugares import _nombre_provincia, bonito
from .terceros import DatoInvalido

URL = "https://ovc.catastro.meh.es/ovcservweb/OVCSWLocalizacionRC/OVCCallejero.asmx/Consulta_DNPRC"
NS = {"c": "http://www.catastro.meh.es/"}
_RC = re.compile(r"^[0-9A-Z]{14}([0-9A-Z]{6})?$")
TIPOS_VIA = {"CL": "Calle", "AV": "Avenida", "PZ": "Plaza", "CM": "Camino", "CR": "Carretera", "PS": "Paseo",
             "TR": "Travesía", "UR": "Urbanización", "PG": "Polígono", "RD": "Ronda", "GL": "Glorieta"}


def normalizar(rc: str | None) -> str:
    rc = re.sub(r"[\s.-]", "", (rc or "").upper())
    if not _RC.match(rc):
        raise DatoInvalido("La referencia catastral tiene 14 o 20 letras y números.", campo="campo:emplazamiento.ref_catastral")
    return rc


def _pedir(rc: str) -> bytes:
    url = URL + "?" + urllib.parse.urlencode({"Provincia": "", "Municipio": "", "RC": rc})
    peticion = urllib.request.Request(url, headers={"User-Agent": "CerenGEST", "Accept": "application/xml"})
    with urllib.request.urlopen(peticion, timeout=20) as r:
        return r.read()


def _texto(nodo, ruta: str) -> str:
    el = nodo.find(ruta, NS) if nodo is not None else None
    return (el.text or "").strip() if el is not None and el.text else ""


def _bonito(texto: str) -> str:
    """«SANTA CRUZ DE MUDELA» → «Santa Cruz de Mudela»."""
    menores = {"de", "del", "la", "las", "los", "el", "y", "e"}
    palabras = texto.lower().split()
    return " ".join(p if i and p in menores else p.capitalize() for i, p in enumerate(palabras))


def leer(xml: bytes) -> dict:
    """Propuesta a partir de la respuesta del Catastro. Lanza DatoInvalido con el error del Catastro, si lo hay."""
    try:
        raiz = ET.fromstring(xml)
    except ET.ParseError as exc:
        raise DatoInvalido("El Catastro ha respondido algo que no se entiende. Inténtalo más tarde.") from exc
    err = raiz.find(".//c:lerr/c:err", NS)
    if err is not None:
        raise DatoInvalido(f"El Catastro dice: {_texto(err, 'c:des') or 'error'}.")
    inmuebles = raiz.findall(".//c:bico/c:bi", NS) or raiz.findall(".//c:lrcdnp/c:rcdnp", NS)
    if not inmuebles:
        raise DatoInvalido("El Catastro no tiene datos de esa referencia.")
    bi = inmuebles[0]
    dt = bi.find("c:dt", NS)
    dir_ = dt.find(".//c:locs/c:lous/c:lourb/c:dir", NS) if dt is not None else None
    via = " ".join(x for x in (TIPOS_VIA.get(_texto(dir_, "c:tv"), _texto(dir_, "c:tv").capitalize()),
                               _bonito(_texto(dir_, "c:nv")), _texto(dir_, "c:pnp")) if x)
    loint = dt.find(".//c:locs/c:lous/c:lourb/c:loint", NS) if dt is not None else None
    # «T», «OD», «OS» = todo el inmueble (sin escalera, planta ni puerta): no se ponen en la dirección.
    def parte(etiqueta, ruta):
        v = _texto(loint, ruta)
        return f"{etiqueta} {v}" if v and v not in ("T", "OD", "OS") else ""
    piso = " ".join(x for x in (parte("esc.", "c:es"), parte("planta", "c:pt"), parte("puerta", "c:pu")) if x)
    rural = _texto(dt, ".//c:locs/c:lors/c:lorus/c:npa") if dt is not None else ""
    superficie = _texto(bi, "c:debi/c:sfc")
    return {
        "inmuebles": int(_texto(raiz, "c:control/c:cudnp") or len(inmuebles)),
        "texto": _texto(bi, "c:ldt"),
        "campos": {
            "emplazamiento.direccion": (via + (f", {piso}" if piso and len(inmuebles) == 1 else "")) or rural,
            "emplazamiento.cp": _texto(dt, ".//c:locs/c:lous/c:lourb/c:dp"),
            "emplazamiento.municipio": bonito(_texto(dt, "c:nm")),
            "emplazamiento.provincia": _nombre_provincia(_texto(dt, "c:np")),
        },
        "informacion": {"Uso": _texto(bi, "c:debi/c:luso"),
                        "Superficie construida": f"{superficie} m²" if superficie else "",
                        "Año de construcción": _texto(bi, "c:debi/c:ant")},
    }


def consultar(rc: str, pedir=None) -> dict:
    """Consulta el Catastro (solo con la referencia) y devuelve la propuesta. Sin red, error en llano."""
    rc = normalizar(rc)
    try:
        xml = (pedir or _pedir)(rc)
    except DatoInvalido:
        raise
    except Exception as exc:
        raise DatoInvalido("No se ha podido consultar el Catastro (¿hay conexión a internet?). Inténtalo más tarde.") from exc
    return {"rc": rc, **leer(xml)}
