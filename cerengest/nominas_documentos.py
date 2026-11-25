"""Documentos de las nóminas (P13B): el recibo de salarios y el fichero CRA para SILTRA.

- Recibo: modelo oficial de la Orden ESS/2098/2014 (anexo), en Word, del que se saca el PDF con Word.
- CRA (conceptos retributivos abonados): fichero plano del Sistema RED, versión 1.2 (instrucciones técnicas «Mensaje
  de conceptos retributivos abonados», ed. 10/2014; manual de la TGSS actualizado a 1/7/2026). Registros de 70
  caracteres: ETI (envío), DDE (cuenta de cotización y periodo), TRB (trabajador) y CRE (cada concepto). Se importa
  en SILTRA, que lo valida y lo envía con el certificado del autorizado RED.
"""

from __future__ import annotations

import json
import re
from datetime import datetime
from pathlib import Path

from . import nominas_tablas as nt
from .documentos import euros
from .personal import obtener
from .terceros import DatoInvalido

_MESES = ("enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre",
          "noviembre", "diciembre")


def _nomina(con, id_op: str) -> dict:
    o = con.execute("SELECT * FROM operaciones WHERE id = ? AND tipo = 'nomina' AND estado = 'activa'",
                    (id_op or "",)).fetchone()
    if o is None:
        raise DatoInvalido("Esa nómina no existe.")
    return {**dict(o), **json.loads(o["datos"])}


def _e(cent: int | None) -> str:
    return euros((cent or 0) / 100)


# --- Recibo de salarios -----------------------------------------------------------------------------------------------

def recibo(con, id_op: str, carpeta: Path | str) -> Path:
    """Recibo individual de salarios de una nómina apuntada (con su cálculo)."""
    import calendar

    from docx import Document
    from docx.shared import Pt

    n = _nomina(con, id_op)
    c = n.get("calculo")
    if not c:
        raise DatoInvalido("Esta nómina se apuntó a mano, sin cálculo: no hay detalle para el recibo.")
    e = obtener(con, n["empleado"])
    meta = dict(con.execute("SELECT clave, valor FROM metadatos").fetchall())
    a, m = int(n["mes"][:4]), int(n["mes"][5:])
    ultimo = calendar.monthrange(a, m)[1]
    doc = Document()
    estilo = doc.styles["Normal"]
    estilo.font.size = Pt(9)
    doc.add_heading("Recibo individual justificativo del pago de salarios", level=1)

    def tabla(filas, anchos=None):
        t = doc.add_table(rows=0, cols=len(filas[0]))
        t.style = "Table Grid"
        for fila in filas:
            celdas = t.add_row().cells
            for celda, texto in zip(celdas, fila):
                celda.text = str(texto)
        return t

    ccc = nt.fijo(con, "ccc")
    tabla([["Empresa", meta.get("nombre", ""), "Trabajador", e["nombre_fiscal"] or e["nombre"]],
           ["Domicilio", f"{meta.get('direccion', '')} {meta.get('cp', '')} {meta.get('municipio', '')}".strip(),
            "NIF", e["nif"] or ""],
           ["CIF", meta.get("nif", ""), "Nº de afiliación a la S. S.", e["nss"] or ""],
           ["C. C. C.", ccc, "Categoría / grupo profesional",
            f"{c.get('nivel_descripcion') or e['categoria'] or ''}"],
           ["Convenio", c.get("convenio", ""), "Grupo de cotización", str(c.get("grupo") or "")]])
    doc.add_paragraph(f"Periodo de liquidación: del 1 al {ultimo} de {_MESES[m - 1]} de {a} · "
                      f"Total días: {c['dias']}")

    # P26: lo que pasa de lo exento en dietas y kilometraje cotiza, pero sigue siendo una percepción no salarial
    salariales = [d for d in c["devengos"] if (d["cotiza"] and d["clase"] != "sujeto")
                  or d["clase"] in ("paga", "prorrata")]
    no_salariales = [d for d in c["devengos"] if d not in salariales]
    doc.add_heading("I. Devengos", level=2)
    filas = [["1. Percepciones salariales", "", "Importe"]]
    filas += [["", d["concepto"], _e(d["importe_cent"])] for d in salariales]
    filas += [["2. Percepciones no salariales", "", ""]]
    filas += [["", d["concepto"], _e(d["importe_cent"])] for d in no_salariales] or [["", "—", ""]]
    filas += [["A. TOTAL DEVENGADO", "", _e(c["bruto_cent"])]]
    tabla(filas)
    doc.add_heading("II. Deducciones", level=2)
    filas = [["1. Aportación del trabajador a las cotizaciones a la Seguridad Social y conceptos de recaudación "
              "conjunta", "", ""]]
    filas += [["", f"{q['concepto']} ({q['tipo'].replace('.', ',')} %)", _e(q["importe_cent"])]
              for q in c["cuotas_trabajador"]]
    filas += [["", "Total aportaciones", _e(c["ss_trabajador_cent"])]]
    tipo = (c.get("irpf") or {}).get("tipo", "0")
    filas += [["2. Impuesto sobre la renta de las personas físicas", f"{tipo.replace('.', ',')} %",
               _e(c["irpf_cent"])],
              ["3. Anticipos", "", ""], ["4. Valor de los productos recibidos en especie", "", ""],
              ["5. Otras deducciones", "", ""],
              ["B. TOTAL A DEDUCIR", "", _e(c["ss_trabajador_cent"] + c["irpf_cent"])],
              ["LÍQUIDO TOTAL A PERCIBIR (A − B)", "", _e(c["liquido_cent"])]]
    tabla(filas)
    doc.add_paragraph(f"\n{meta.get('municipio', '')}, a {ultimo} de {_MESES[m - 1]} de {a}\n\n"
                      "Firma y sello de la empresa                                        Recibí")

    doc.add_heading("Determinación de las bases de cotización a la Seguridad Social y conceptos de recaudación "
                    "conjunta y de la base sujeta a retención del IRPF, y aportación de la empresa", level=2)
    b = c.get("bases") or {}
    emp = {q["concepto"]: q for q in c["cuotas_empresa"]}
    filas = [["", "Base", "Tipo", "Aportación de la empresa"]]
    if b:
        remuneracion = b["cc_cent"] - b["prorrata_cent"] if b["cc_cent"] > b["prorrata_cent"] else b["cc_cent"]
        cc = emp.get("Contingencias comunes")
        filas += [["1. Contingencias comunes", "", "", ""],
                  ["   Importe remuneración mensual", _e(remuneracion), "", ""],
                  ["   Importe prorrata pagas extraordinarias", _e(b["prorrata_cent"]), "", ""],
                  ["   TOTAL", _e(b["cc_cent"]), (cc or {}).get("tipo", "").replace(".", ",") + " %",
                   _e((cc or {}).get("importe_cent"))]]
        filas += [["2. Contingencias profesionales y conceptos de recaudación conjunta", _e(b["at_cent"]), "", ""]]
        for nombre in ("Accidentes de trabajo y enfermedades profesionales", "Desempleo", "Formación profesional",
                       "FOGASA", "Mecanismo de equidad intergeneracional"):
            q = emp.get(nombre)
            if q:
                filas.append([f"   {nombre}", _e(q["base_cent"]), q["tipo"].replace(".", ",") + " %",
                              _e(q["importe_cent"])])
        for q in c["cuotas_empresa"]:
            if q["concepto"].startswith(("Horas extraordinarias", "Cuota de solidaridad")):
                filas.append([f"3. {q['concepto']}", _e(q["base_cent"]), q["tipo"].replace(".", ",") + " %",
                              _e(q["importe_cent"])])
    filas.append(["4. Base sujeta a retención del IRPF", _e(c.get("tributable_cent", c["bruto_cent"])), "", ""])
    tabla(filas)
    carpeta = Path(carpeta)
    carpeta.mkdir(parents=True, exist_ok=True)
    destino = carpeta / f"recibo_salarios_{re.sub(r'[^A-Za-z0-9]+', '_', e['nombre'])}_{n['mes']}.docx"
    doc.save(destino)
    return destino


# --- Fichero CRA ------------------------------------------------------------------------------------------------------

def _num(valor: int | str, largo: int) -> str:
    texto = str(valor)
    if not texto.isdigit() or len(texto) > largo:
        raise DatoInvalido(f"Dato numérico no válido para el fichero CRA: {valor}.")
    return texto.rjust(largo, "0")


def _registro(texto: str) -> str:
    if len(texto) > 70:
        raise ValueError(f"Registro CRA de {len(texto)} caracteres: {texto!r}")
    return texto.ljust(70)


def cra(con, mes: str, carpeta: Path | str, ahora: datetime | None = None) -> Path:
    """Fichero CRA del mes con las nóminas apuntadas. Las de cálculo llevan sus conceptos (0001 salario, 0002 horas
    extra, 0004 prorrata de pagas cada mes…); las apuntadas a mano, todo en 0001."""
    if not re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", mes or ""):
        raise DatoInvalido("Mes no válido (AAAA-MM).", campo="mes")
    ccc = nt.fijo(con, "ccc")
    red = re.sub(r"\D", "", nt.fijo(con, "autorizacion_red"))
    if len(ccc) != 11:
        raise DatoInvalido("Falta el código de cuenta de cotización del estudio (Personal → Tablas de nóminas, datos "
                           "fijos).")
    if not red:
        raise DatoInvalido("Falta el número de autorizado RED (Personal → Tablas de nóminas, datos fijos).")
    nominas = [{**dict(o), **json.loads(o["datos"])} for o in con.execute(
        "SELECT * FROM operaciones WHERE tipo = 'nomina' AND estado = 'activa' AND json_extract(datos, '$.mes') = ?"
        " ORDER BY creado", (mes,))]
    if not nominas:
        raise DatoInvalido(f"No hay nóminas apuntadas de {mes}.")
    ahora = ahora or datetime.now()
    referencia = f"C{mes[2:4]}{mes[5:]}{ahora:%d}"[:8]
    lineas = [_registro("ETI" + "CRA1" + "2" + " " * 4 + " " + _num(red, 8) + " " * 8 + f"{ahora:%Y%m%d}"
                        + f"{ahora:%H%M}" + referencia.ljust(8) + "CRA")]
    lineas.append(_registro("DDE" + "0111" + ccc[:2] + ccc[2:] + mes[:4] + mes[5:]))
    for n in nominas:
        e = obtener(con, n["empleado"])
        naf = re.sub(r"\D", "", e["nss"] or "")
        if len(naf) != 12:
            raise DatoInvalido(f"Falta el número de la Seguridad Social (12 cifras) de {e['nombre']}.")
        conceptos = (n.get("calculo") or {}).get("cra")
        if conceptos is None:
            conceptos = [{"concepto": "0001", "ie": "I", "importe_cent": int(n["bruto_cent"])}]
        if not conceptos:
            continue
        lineas.append(_registro("TRB" + naf[:2] + naf[2:]))
        for k in conceptos:
            lineas.append(_registro("CRE" + _num(k["concepto"], 4) + k["ie"] + _num(int(k["importe_cent"]), 9)))
    carpeta = Path(carpeta)
    carpeta.mkdir(parents=True, exist_ok=True)
    destino = carpeta / f"{referencia}.CRA"
    destino.write_bytes(("\r\n".join(lineas) + "\r\n").encode("ascii"))
    return destino
