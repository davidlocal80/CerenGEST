"""Lectura de extractos bancarios: Norma 43 (cualquier banco) y los Excel de BBVA y Arquia.

Cada lector devuelve un Extracto: la cuenta (IBAN o, en Norma 43, entidad + oficina + cuenta),
las fechas, los saldos y los movimientos en el orden del banco. Los Excel se reconocen por
los nombres de sus columnas, así que un banco nuevo con columnas parecidas suele leerse igual.
"""

from __future__ import annotations

import io
import re
import unicodedata
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

from .terceros import DatoInvalido


@dataclass
class Movimiento:
    fecha: str                      # AAAA-MM-DD (fecha contable u operación)
    importe_cent: int               # + entra, − sale
    fecha_valor: str | None = None
    saldo_cent: int | None = None   # tras el movimiento
    concepto: str = ""
    contraparte: str = ""           # ordenante o beneficiario
    observaciones: str = ""
    codigo: str = ""                # concepto del banco (Norma 43: común + propio)
    referencia: str = ""


@dataclass
class Extracto:
    formato: str
    movimientos: list[Movimiento] = field(default_factory=list)
    iban: str | None = None
    cuenta_n43: str | None = None   # entidad + oficina + cuenta (sin dígitos de control)
    titular: str = ""
    desde: str | None = None
    hasta: str | None = None
    saldo_inicial_cent: int | None = None
    saldo_final_cent: int | None = None
    avisos: list[str] = field(default_factory=list)


def leer(nombre: str, contenido: bytes) -> Extracto:
    """Reconoce el formato por la extensión y el contenido."""
    if not contenido:
        raise DatoInvalido("El archivo está vacío.")
    ext = nombre.lower().rsplit(".", 1)[-1] if "." in nombre else ""
    if ext in ("xlsx", "xlsm"):
        return leer_excel(contenido)
    if ext in ("xls",):
        raise DatoInvalido("Formato .xls antiguo: descárgalo en .xlsx o en Norma 43 (.txt, .n43).")
    texto = _texto(contenido)
    if re.match(r"11\d{18}\d{12}", texto):
        return leer_norma43(texto)
    raise DatoInvalido("No reconozco el formato del extracto: usa Norma 43 (cuaderno 43) o el Excel del banco.")


def _texto(contenido: bytes) -> str:
    for enc in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            return contenido.decode(enc)
        except UnicodeDecodeError:
            continue
    return contenido.decode("latin-1", "replace")


# --- Norma 43 (AEB, cuaderno 43) -----------------------------------------------------------------

def _f43(aammdd: str) -> str:
    return date(2000 + int(aammdd[:2]), int(aammdd[2:4]), int(aammdd[4:6])).isoformat()


def leer_norma43(texto: str) -> Extracto:
    """Registros 11 (cabecera de cuenta), 22 (movimiento), 23 (conceptos), 33 (final) y 88 (fin)."""
    ex = Extracto("norma43")
    cuentas = 0
    for n, linea in enumerate(texto.splitlines(), 1):
        if not linea.strip():
            continue
        tipo = linea[:2]
        try:
            if tipo == "11":
                cuentas += 1
                if cuentas > 1:
                    raise DatoInvalido("El fichero trae varias cuentas: descarga una cuenta en cada fichero.")
                ex.cuenta_n43 = linea[2:20]
                ex.desde, ex.hasta = _f43(linea[20:26]), _f43(linea[26:32])
                ex.saldo_inicial_cent = int(linea[33:47]) * (1 if linea[32] == "2" else -1)
                ex.titular = linea[51:77].strip()
                if linea[47:50] not in ("978", "000"):
                    raise DatoInvalido("El extracto no es en euros.")
            elif tipo == "22":
                importe = int(linea[28:42]) * (-1 if linea[27] == "1" else 1)
                refs = (linea[52:64] + linea[64:80]).strip()
                ex.movimientos.append(Movimiento(
                    fecha=_f43(linea[10:16]), fecha_valor=_f43(linea[16:22]), importe_cent=importe,
                    codigo=linea[22:24] + linea[24:27], concepto=refs, referencia=linea[42:52].strip("0 ")))
            elif tipo == "23" and ex.movimientos:
                m = ex.movimientos[-1]
                extra = " ".join(x for x in (linea[4:42].strip(), linea[42:80].strip()) if x)
                if extra and extra not in m.concepto:
                    # El primer complementario suele repetir el concepto completo
                    if m.concepto and extra.startswith(m.concepto[:20]):
                        m.concepto = extra
                    else:
                        m.observaciones = (m.observaciones + " " + extra).strip()
            elif tipo == "33":
                ex.saldo_final_cent = int(linea[59:73]) * (1 if linea[58] == "2" else -1)
        except (ValueError, IndexError) as exc:
            raise DatoInvalido(f"Norma 43: la línea {n} no tiene el formato esperado.") from exc
    if ex.cuenta_n43 is None:
        raise DatoInvalido("Norma 43 sin cabecera de cuenta (registro 11).")
    if ex.saldo_inicial_cent is not None:          # saldo tras cada movimiento (el fichero no lo trae)
        saldo = ex.saldo_inicial_cent
        for m in ex.movimientos:
            saldo += m.importe_cent
            m.saldo_cent = saldo
    if ex.saldo_final_cent is not None and ex.saldo_inicial_cent is not None:
        calculado = ex.saldo_inicial_cent + sum(m.importe_cent for m in ex.movimientos)
        if calculado != ex.saldo_final_cent:
            ex.avisos.append(f"El extracto no cuadra: saldo inicial más movimientos da {calculado / 100:.2f} € "
                             f"y el saldo final es {ex.saldo_final_cent / 100:.2f} €.")
    return ex


# --- Excel ---------------------------------------------------------------------------------------

def _norm(texto) -> str:
    t = unicodedata.normalize("NFKD", str(texto or "")).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "", t)


# Columna → nombres con que la llaman los bancos (normalizados). El orden importa: gana el primero.
COLUMNAS = {
    "fecha": ["fcontable", "fechacontable", "fechadelaoperacion", "fechaoperacion", "fecha"],
    "fecha_valor": ["fvalor", "fechavalor"],
    "codigo": ["codigo"],
    "concepto": ["concepto", "tipomovimiento", "descripcion"],
    "contraparte": ["beneficiarioordenante", "ordenantebeneficiario", "beneficiario", "ordenante"],
    "observaciones": ["observaciones", "movimiento", "masdatos", "informacionadicional"],
    "importe": ["importe", "importeeur"],
    "saldo": ["saldo", "disponible", "saldoeur"],
    "referencia": ["remesa", "nroapunte", "numeroapunte", "referencia"],
}
_IBAN = re.compile(r"\b([A-Z]{2}\d{2}(?:\s?[0-9A-Z]{4}){4,7}(?:\s?[0-9A-Z]{1,3})?)\b")


def _columnas(fila) -> dict[str, int] | None:
    normal = [_norm(v) for v in fila]
    cols: dict[str, int] = {}
    for campo, nombres in COLUMNAS.items():
        for nombre in nombres:
            if nombre in normal and normal.index(nombre) not in cols.values():
                cols[campo] = normal.index(nombre)
                break
    return cols if {"fecha", "importe"} <= cols.keys() and ({"concepto", "observaciones"} & cols.keys()) else None


def _fecha_excel(v) -> str | None:
    if isinstance(v, datetime):
        return v.date().isoformat()
    if isinstance(v, date):
        return v.isoformat()
    m = re.fullmatch(r"\s*(\d{1,2})[/.-](\d{1,2})[/.-](\d{2,4})\s*", str(v or ""))
    if not m:
        return None
    anio = int(m[3]) + (2000 if len(m[3]) == 2 else 0)
    try:
        return date(anio, int(m[2]), int(m[1])).isoformat()
    except ValueError:
        return None


def _cent(v) -> int | None:
    if v is None or v == "":
        return None
    if isinstance(v, (int, float)):
        return int((Decimal(str(v)) * 100).quantize(Decimal(1)))
    t = str(v).strip().replace("€", "").replace(" ", "")
    if "," in t:
        t = t.replace(".", "").replace(",", ".")
    try:
        return int((Decimal(t) * 100).quantize(Decimal(1)))
    except InvalidOperation:
        return None


def leer_excel(contenido: bytes) -> Extracto:
    import openpyxl

    try:
        wb = openpyxl.load_workbook(io.BytesIO(contenido), data_only=True, read_only=True)
    except Exception as exc:
        raise DatoInvalido("No se puede abrir el Excel del extracto.") from exc
    for ws in wb.worksheets:
        filas = [tuple(r) for r in ws.iter_rows(values_only=True)]
        for i, fila in enumerate(filas):
            cols = _columnas(fila)
            if cols:
                return _leer_tabla(filas[:i], filas[i + 1:], cols, [_norm(v) for v in fila])
    raise DatoInvalido("No encuentro la tabla de movimientos en el Excel (fecha, concepto e importe).")


def _leer_tabla(cabecera, filas, cols, nombres) -> Extracto:
    if "beneficiarioordenante" in nombres:
        formato = "bbva_historico"
    elif "disponible" in nombres:
        formato = "bbva_ultimos"
    elif "nroapunte" in nombres:
        formato = "arquia"
    else:
        formato = "excel"
    ex = Extracto(formato)
    for fila in cabecera:
        for v in fila:
            m = _IBAN.search(str(v or "").upper())
            if m and not ex.iban:
                ex.iban = re.sub(r"\s", "", m[1])
    def celda(fila, campo):
        i = cols.get(campo)
        return fila[i] if i is not None and i < len(fila) else None

    for fila in filas:
        fecha, importe = _fecha_excel(celda(fila, "fecha")), _cent(celda(fila, "importe"))
        if not fecha or importe is None:
            continue
        texto = lambda c: re.sub(r"\s+", " ", str(celda(fila, c) or "")).strip()
        contraparte = texto("contraparte")
        if set(contraparte) <= {"*"}:     # BBVA oculta así el beneficiario de las nóminas
            contraparte = ""
        ex.movimientos.append(Movimiento(
            fecha=fecha, fecha_valor=_fecha_excel(celda(fila, "fecha_valor")), importe_cent=importe,
            saldo_cent=_cent(celda(fila, "saldo")), concepto=texto("concepto"), contraparte=contraparte,
            observaciones=texto("observaciones"), codigo=texto("codigo"), referencia=texto("referencia")))
    if not ex.movimientos:
        raise DatoInvalido("El Excel no trae movimientos.")
    # Los bancos los dan del más reciente al más antiguo: se ponen en orden de fecha.
    if ex.movimientos[0].fecha > ex.movimientos[-1].fecha:
        ex.movimientos.reverse()
    ex.desde, ex.hasta = ex.movimientos[0].fecha, ex.movimientos[-1].fecha
    _cuadrar_saldos(ex)
    return ex


def _cuadrar_saldos(ex: Extracto) -> None:
    """Con saldo en cada fila: comprueba que cada saldo es el anterior más el importe."""
    con_saldo = [m for m in ex.movimientos if m.saldo_cent is not None]
    if len(con_saldo) != len(ex.movimientos):
        return
    primero = ex.movimientos[0]
    ex.saldo_inicial_cent = primero.saldo_cent - primero.importe_cent
    ex.saldo_final_cent = ex.movimientos[-1].saldo_cent
    for a, b in zip(ex.movimientos, ex.movimientos[1:]):
        if a.saldo_cent + b.importe_cent != b.saldo_cent:
            ex.avisos.append(f"Los saldos no encadenan el {b.fecha} ({b.concepto or b.observaciones}): "
                             "puede faltar algún movimiento en el extracto.")
            break
