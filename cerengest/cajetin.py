"""Datos para el cajetín de los planos (P8, tarea 6).

«Exportar datos para el cajetín» deja en la carpeta del expediente `<código>_cajetin.txt` con una línea
`ETIQUETA = valor` por dato. Las etiquetas son los nombres de la ficha en mayúsculas y con guion bajo
(`promotor.nombre` → `PROMOTOR_NOMBRE`, `obra.pem` → `OBRA_PEM`), las mismas que deben llevar los atributos del bloque
del cajetín. La rutina `extras/cajetin.lsp` (orden CAJETIN en AutoCAD) lee el archivo y rellena los atributos de todos
los bloques del dibujo cuya etiqueta coincida.

El archivo va en ANSI de Windows (cp1252): es lo que lee AutoLISP sin más, con tildes y eñes.
"""

from __future__ import annotations

import re
from datetime import date
from pathlib import Path

from .terceros import DatoInvalido

RUTINA = Path(__file__).resolve().parents[1] / "extras" / "cajetin.lsp"
_FUERA = ("presupuesto.", "estudio.clausula_rgpd", "estudio.url_verifactu", "estudio.contacto_fiscal")


def etiqueta(nombre: str) -> str:
    return re.sub(r"[^A-Z0-9]+", "_", nombre.upper()).strip("_")


def pares(con, id_expediente: str, hoy: date | None = None) -> list[tuple[str, str]]:
    from . import impresos

    datos = impresos.datos(con, id_expediente, hoy)
    resultado = {}
    for nombre, valor in datos.items():
        if nombre.startswith(_FUERA) or not str(valor).strip():
            continue
        resultado[etiqueta(nombre)] = re.sub(r"\s+", " ", str(valor)).strip()
    return sorted(resultado.items())


def exportar(con, id_expediente: str, carpeta_expediente: Path | str, hoy: date | None = None) -> Path:
    e = con.execute("SELECT codigo FROM expedientes WHERE id = ?", (id_expediente,)).fetchone()
    if e is None:
        raise DatoInvalido("No existe ese expediente.")
    carpeta = Path(carpeta_expediente)
    carpeta.mkdir(parents=True, exist_ok=True)
    codigo = re.sub(r"[^\w\-]+", "_", e["codigo"])
    destino = carpeta / f"{codigo}_cajetin.txt"
    lineas = [f"; Datos del cajetín de {e['codigo']} exportados por CerenGEST el {(hoy or date.today()):%d/%m/%Y}.",
              "; En AutoCAD: APPLOAD cajetin.lsp y orden CAJETIN. Una línea por atributo: ETIQUETA = valor."]
    lineas += [f"{k} = {v}" for k, v in pares(con, id_expediente, hoy)]
    destino.write_text("\r\n".join(lineas) + "\r\n", encoding="cp1252", errors="replace")
    return destino


def leer(ruta: Path | str) -> dict[str, str]:
    """Lo mismo que hace la rutina AutoLISP (para las pruebas): etiqueta → valor."""
    valores = {}
    for linea in Path(ruta).read_text(encoding="cp1252").splitlines():
        if linea.startswith(";") or " = " not in linea:
            continue
        clave, valor = linea.split(" = ", 1)
        valores[clave.strip()] = valor
    return valores
