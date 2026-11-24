"""Común a los modelos: formato de los ficheros de la AEAT, el borrador y el escritor genérico por diseño."""

from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from dataclasses import dataclass, field
from ..terceros import DatoInvalido


PERIODOS = ("1T", "2T", "3T", "4T")
VERSION_PROGRAMA = "CG08"          # identificador de la versión del programa (cabecera <AUX>)


# --- Formato de los ficheros ----------------------------------------------------------------------

def texto_aeat(v) -> str:
    """Mayúsculas, sin tildes ni signos: solo letras (Ñ y Ç incluidas), números y blancos."""
    t = str(v or "").upper().replace("Ñ", "\0").replace("Ç", "\1")
    t = unicodedata.normalize("NFKD", t).encode("ascii", "ignore").decode().replace("\0", "Ñ").replace("\1", "Ç")
    return re.sub(r"\s+", " ", re.sub(r"[^A-Z0-9ÑÇ ]", " ", t)).strip()


def an(v, n: int) -> str:
    return texto_aeat(v)[:n].ljust(n)


def num(cent: int, n: int) -> str:
    """Número sin signo, ceros a la izquierda (importes en céntimos: 15 enteros + 2 decimales)."""
    if cent < 0:
        raise DatoInvalido(f"Importe negativo en un campo sin signo ({cent / 100:.2f}).")
    s = str(int(cent))
    if len(s) > n:
        raise DatoInvalido(f"El importe {cent / 100:.2f} no cabe en el campo ({n} posiciones).")
    return s.zfill(n)


def sn(cent: int, n: int) -> str:
    """Número con signo: los negativos llevan una N en la primera posición."""
    return "N" + num(-cent, n - 1) if cent < 0 else num(cent, n)


def nif9(nif) -> str:
    """NIF ajustado a la derecha y con ceros a la izquierda (declaraciones informativas)."""
    return re.sub(r"[^0-9A-Z]", "", str(nif or "").upper())[-9:].rjust(9, "0")


def _comprobar_largo(texto: str, largo: int, que: str) -> str:
    if len(texto) != largo:
        raise RuntimeError(f"{que}: el registro mide {len(texto)} posiciones y deben ser {largo}.")
    return texto


def _cabecera(modelo: str, ejercicio: int, periodo: str, nif_desarrollo: str) -> str:
    c = (f"<T{modelo}0{ejercicio}{periodo}0000><AUX>" + " " * 70 + VERSION_PROGRAMA + " " * 4
         + an(nif_desarrollo, 9) + " " * 213 + "</AUX>")
    return _comprobar_largo(c, 328, f"Cabecera {modelo}")


def _cierre(modelo: str, ejercicio: int, periodo: str) -> str:
    return f"</T{modelo}0{ejercicio}{periodo}0000>"


# --- Borrador ---------------------------------------------------------------------------------------

@dataclass
class Borrador:
    modelo: str
    ejercicio: int
    periodo: str
    titulo: str
    desde: str
    hasta: str
    cuentas: str                                            # se bloquean al presentar
    identificacion: dict = field(default_factory=dict)
    casillas: dict = field(default_factory=dict)            # «01» → céntimos
    secciones: list = field(default_factory=list)          # para enseñarlo como el impreso
    registros: list = field(default_factory=list)          # declaraciones informativas
    comprobaciones: list = field(default_factory=list)     # {"texto", "nivel": error | aviso | ok}
    tipos_declaracion: list = field(default_factory=list)  # [(clave, texto)]
    operaciones: list = field(default_factory=list)        # ids de las operaciones que lo forman
    presentacion: str = ""                                  # cómo se presenta en la sede
    rectificativa: dict = field(default_factory=dict)      # la presentación a la que corrige, si la hay

    def huella(self) -> str:
        datos = {"casillas": self.casillas, "registros": self.registros, "identificacion": self.identificacion,
                 "rectificativa": self.rectificativa}
        return hashlib.sha256(json.dumps(datos, sort_keys=True, ensure_ascii=False).encode()).hexdigest()

    def errores(self) -> list[str]:
        return [c["texto"] for c in self.comprobaciones if c["nivel"] == "error"]

    def _c(self, nivel: str, texto: str) -> None:
        self.comprobaciones.append({"nivel": nivel, "texto": texto})


def _meta(con) -> dict:
    return dict(con.execute("SELECT clave, valor FROM metadatos").fetchall())


def _identificacion(con, b: Borrador) -> None:
    m = _meta(con)
    b.identificacion = {"nif": (m.get("nif") or "").upper(), "nombre": texto_aeat(m.get("nombre") or ""),
                        "telefono": re.sub(r"\D", "", m.get("telefono") or "")[-9:],
                        "contacto": texto_aeat(m.get("contacto_fiscal") or "")}
    if not b.identificacion["nif"]:
        b._c("error", "Falta el NIF de quien declara: ponlo en Configuración → Datos del estudio.")


def _avisos_trimestre(con, b: Borrador) -> None:
    """Lo que puede faltar por apuntar en el periodo."""
    n = con.execute("SELECT count(*) FROM movimientos_banco WHERE estado = 'pendiente' AND fecha BETWEEN ? AND ?",
                    (b.desde, b.hasta)).fetchone()[0]
    if n:
        b._c("aviso", f"Hay {n} movimiento(s) del banco del periodo sin apuntar.")
    docs = [d for d in con.execute("SELECT lectura, recibido FROM documentos_recibidos WHERE estado = 'pendiente'")
            if b.desde <= ((json.loads(d["lectura"]) if d["lectura"] else {}).get("fecha") or d["recibido"][:10]) <= b.hasta]
    if docs:
        b._c("aviso", f"Hay {len(docs)} factura(s) o ticket(s) del periodo en la bandeja de recibidos sin validar.")


def _dentro(cent_desde: str, cent_hasta: str, fecha: str) -> bool:
    return cent_desde <= fecha <= cent_hasta


# --- Escritor genérico con el diseño extraído de la AEAT --------------------------------------------

def diseno(modelo: str) -> dict:
    """Diseño de registro extraído del archivo oficial de la AEAT (cerengest/disenos/aeat_<modelo>.json)."""
    from pathlib import Path

    ruta = Path(__file__).parent.parent / "disenos" / f"aeat_{modelo}.json"
    return json.loads(ruta.read_text(encoding="utf-8"))


def pagina(p: dict, valores: dict, especiales: dict | None = None) -> str:
    """Una página del diseño: constantes, casillas (céntimos) y campos especiales por número de campo.

    Lo que no tiene valor va a ceros (numéricos) o a blancos (texto), como piden los diseños.
    """
    especiales = especiales or {}
    salida = ""
    for c in p["campos"]:
        lon, tipo = c["lon"], c["tipo"]
        if c["n"] in especiales:
            v = especiales[c["n"]]
            trozo = (an(v, lon) if tipo in ("An", "A") else (sn if tipo == "N" else num)(int(v), lon))
        elif c["constante"] is not None and len(c["constante"]) == lon:
            trozo = c["constante"]
        elif c["casilla"] is not None and c["casilla"] in valores:
            v = valores[c["casilla"]]
            trozo = an(v, lon) if tipo in ("An", "A") else (sn if tipo == "N" else num)(int(v), lon)
        else:
            trozo = "0" * lon if tipo in ("N", "Num") else " " * lon
        if len(trozo) != lon:
            raise RuntimeError(f"Campo {c['n']} de {p['hoja']}: {len(trozo)} posiciones en lugar de {lon}.")
        salida += trozo
    return salida




def vigente(con, modelo: str, ejercicio, periodo: str):
    """La presentación autorizada o presentada de ese modelo y periodo (la última), si la hay."""
    return con.execute("SELECT * FROM presentaciones WHERE modelo = ? AND ejercicio = ? AND periodo = ?"
                       " AND estado IN ('autorizado', 'presentado') ORDER BY autorizado_en DESC LIMIT 1",
                       (modelo, int(ejercicio), periodo)).fetchone()
