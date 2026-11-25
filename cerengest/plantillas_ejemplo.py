"""Crea las plantillas Word del estudio (presupuesto y hoja de encargo).

Siguen los modelos de CEREN (impresos/E25_*.docx y E23_135 hoja de encargo):
Courier New 9, cabecera con los datos del estudio, «Presupuesto E25_xxx  fecha»,
CLIENTE, CONCEPTO, CONDICIONES, HONORARIOS, FORMA DE PAGO y firma.

Son un punto de partida: ábrelas en Word y cambia lo que quieras, respetando los
huecos {{ … }} y las líneas {%p … %} / {%tr … %}. Si en la carpeta de plantillas
hay un logo.jpg / logo.jpeg / logo.png, se pone arriba a la izquierda.

Desde P23 CerenGEST expide las facturas: `factura.docx` es su documento (sin QR ni la
leyenda VERI*FACTU). La proforma tiene la suya, marcada como sin validez fiscal.
"""

from __future__ import annotations

from pathlib import Path

LETRA = "Courier New"
TAM = 9
LOGOS = ("logo.png", "logo.jpg", "logo.jpeg")

CABECERA = [
    "{{ estudio.nombre }}",
    "{{ estudio.direccion }} {{ estudio.cp }} {{ estudio.municipio }}",
    "(CIF: {{ estudio.nif }})",
    "Tel.: {{ estudio.telefono }}",
    "Email: {{ estudio.email }}",
    "{{ estudio.web }}",
]
LINEA = "." * 74

# Firma: el proyectista asignado al expediente (si no hay, queda en blanco para firmar a mano).
FIRMANTE = "{{ proyectista.nombre }}"


def _logo(carpeta: Path | None) -> Path | None:
    if carpeta is None:
        return None
    return next((carpeta / n for n in LOGOS if (carpeta / n).exists()), None)


def _documento(logo: Path | None):
    from docx import Document
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.shared import Cm, Pt

    doc = Document()
    s = doc.sections[0]
    s.page_width, s.page_height = Cm(21), Cm(29.7)
    s.left_margin = s.right_margin = Cm(3)
    s.top_margin, s.bottom_margin = Cm(1.75), Cm(2)
    for nombre in ("Normal", "List Bullet", "Table Grid"):
        estilo = doc.styles[nombre]
        estilo.font.name = LETRA
        estilo.font.size = Pt(TAM)
        rpr = estilo.element.get_or_add_rPr()
        fuentes = rpr.find("{http://schemas.openxmlformats.org/wordprocessingml/2006/main}rFonts")
        if fuentes is not None:
            for a in ("w:ascii", "w:hAnsi", "w:cs", "w:eastAsia"):
                fuentes.set("{http://schemas.openxmlformats.org/wordprocessingml/2006/main}" + a.split(":")[1], LETRA)
    doc.styles["Normal"].paragraph_format.space_after = Pt(0)
    if logo:
        doc.add_paragraph().add_run().add_picture(str(logo), width=Cm(6))
    for i, linea in enumerate(CABECERA):
        p = doc.add_paragraph()
        r = p.add_run(linea)
        r.bold = i in (0, len(CABECERA) - 1)
    doc.add_paragraph(LINEA)
    pie = s.footer.paragraphs[0]
    pie.text = "{{ estudio.web }} · {{ estudio.email }} · {{ estudio.telefono }}"
    pie.alignment = WD_ALIGN_PARAGRAPH.CENTER
    return doc


def _p(doc, texto="", *, negrita=False, justificado=True, antes=0):
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.shared import Pt

    p = doc.add_paragraph()
    if texto:
        p.add_run(texto).bold = negrita
    if justificado:
        p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    p.paragraph_format.space_before = Pt(antes)
    return p


def _apartado(doc, titulo):
    return _p(doc, titulo, negrita=True, antes=10)


def _tabla_honorarios(doc, filas_fijas):
    """Una fila por fase (nombre e importe sin IVA) y después las filas fijas (base, IVA, tasas, total)."""
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.shared import Cm

    t = doc.add_table(rows=0, cols=2)
    t.style = "Table Grid"
    for a, b in [("{%tr for f in presupuesto.fases %}", ""), ("{{ f.nombre }}", "{{ f.importe }}"),
                 ("{%tr endfor %}", "")] + filas_fijas:
        c = t.add_row().cells
        c[0].text, c[1].text = a, b
        c[1].paragraphs[0].alignment = WD_ALIGN_PARAGRAPH.RIGHT
        if a == "TOTAL":
            for celda in c:
                celda.paragraphs[0].runs[0].bold = True
    for fila in t.rows:
        fila.cells[0].width, fila.cells[1].width = Cm(11), Cm(4)
    return t


def _firma(doc, izquierda, derecha=None):
    t = doc.add_table(rows=1, cols=2 if derecha else 1)
    for celda, lineas in zip(t.rows[0].cells, (izquierda, derecha)):
        celda.text = "\n".join(lineas)
        celda.paragraphs[0].paragraph_format.keep_together = True
    t.rows[0]._tr.get_or_add_trPr().append(_no_partir())
    return t


def _no_partir():
    from docx.oxml import OxmlElement

    return OxmlElement("w:cantSplit")


def crear_presupuesto(destino: Path, logo: Path | None = None) -> None:
    doc = _documento(logo)
    _p(doc, "Presupuesto {{ expediente.codigo }}{% if presupuesto.version > 1 %} (v{{ presupuesto.version }})"
            "{% endif %}\t\t\t\t{{ presupuesto.fecha }}", negrita=True, justificado=False, antes=6)

    _apartado(doc, "CLIENTE:")
    _p(doc, "\t{{ promotor.nombre }}")
    _p(doc, "{%p if promotor.telefono %}")
    _p(doc, "\tTel. {{ promotor.telefono }}")
    _p(doc, "{%p endif %}")

    _apartado(doc, "CONCEPTO:")
    _p(doc, "{{ expediente.titulo }}{% if presupuesto.descripcion_tipo %} ({{ presupuesto.descripcion_tipo }})"
            "{% endif %}, en {{ emplazamiento.direccion }}{% if emplazamiento.municipio %}, "
            "{{ emplazamiento.municipio }}{% endif %}{% if emplazamiento.provincia %} ({{ emplazamiento.provincia }})"
            "{% endif %}.", negrita=True)
    _p(doc, "{%p if emplazamiento.ref_catastral %}")
    _p(doc, "Referencia catastral: {{ emplazamiento.ref_catastral }}.")
    _p(doc, "{%p endif %}")
    _p(doc, "{%p if obra.sup_construida %}")
    _p(doc, "Superficie construida aproximada: {{ obra.sup_construida }} m².")
    _p(doc, "{%p endif %}")

    _apartado(doc, "CONDICIONES:")
    _p(doc, "El contenido documental de este trabajo profesional será el establecido en la legislación vigente. "
            "Se incluyen los siguientes trabajos:")
    _p(doc, "{%p for t in presupuesto.tareas_tecnicas %}")
    doc.add_paragraph("{{ t.tarea }}", style="List Bullet")
    _p(doc, "{%p endfor %}")
    _p(doc, "{%p if presupuesto.notas %}")
    _p(doc, "{{ presupuesto.notas }}", antes=6)
    _p(doc, "{%p endif %}")
    _p(doc, "Los honorarios no incluyen ningún tipo de tasa administrativa distinta de las indicadas.", antes=6)

    _apartado(doc, "HONORARIOS:")
    _tabla_honorarios(doc, [("Base imponible", "{{ presupuesto.base }}"),
                            ("IVA ({{ presupuesto.iva_pct }})", "{{ presupuesto.iva }}"),
                            ("{%tr if presupuesto.suplidos %}", ""),
                            ("Tasas y suplidos (sin IVA)", "{{ presupuesto.suplidos }}"),
                            ("{%tr endif %}", ""),
                            ("TOTAL", "{{ presupuesto.total }}")])
    doc.add_paragraph("Se aplicará el IVA correspondiente en la fecha de devengo.", style="List Bullet")
    doc.add_paragraph("El presupuesto tiene una validez de {{ presupuesto.validez_dias }} días.", style="List Bullet")
    _p(doc, "{%p if presupuesto.plazo_semanas %}")
    doc.add_paragraph("Plazo estimado de entrega: {{ presupuesto.plazo_semanas }} semanas desde la aceptación.",
                      style="List Bullet")
    _p(doc, "{%p endif %}")

    _apartado(doc, "FORMA DE PAGO:")
    _p(doc, "En caso de aceptación del presupuesto, se fijarían las siguientes fases de pago:")
    _p(doc, "{%p for f in presupuesto.fases %}")
    doc.add_paragraph("{{ f.nombre }}: {{ f.pct }}, {{ f.importe }} + IVA.", style="List Bullet")
    _p(doc, "{%p endfor %}")
    _p(doc, "{%p if estudio.iban %}")
    _p(doc, "Mediante transferencia bancaria a la cuenta {{ estudio.iban }}.", antes=6)
    _p(doc, "{%p endif %}")

    # Lugar, fecha y firma siempre juntos (no se separan en dos páginas)
    lugar = _p(doc, "En {{ estudio.municipio }}, a {{ presupuesto.fecha }}", justificado=False, antes=18)
    lugar.paragraph_format.keep_with_next = True
    firma = _p(doc, "\n\n" + FIRMANTE + "\n{{ estudio.nombre }}", justificado=False)
    firma.paragraph_format.keep_together = True
    doc.save(destino)


def crear_hoja_encargo(destino: Path, logo: Path | None = None) -> None:
    doc = _documento(logo)
    _p(doc, "NOTA ENCARGO que presenta el {{ proyectista.titulacion or 'Arquitecto' }} "
            "{{ proyectista.nombre }}, mayor de edad, inscrito en el {{ proyectista.colegio }} con el nº "
            "{{ proyectista.num_colegiado }} y provisto del documento nacional de identidad nº {{ proyectista.nif }}, "
            "quien tiene su domicilio profesional en {{ estudio.municipio }}, {{ estudio.direccion }}, en nombre de "
            "{{ estudio.nombre }}, con CIF {{ estudio.nif }}; a {{ promotor.nombre }}, mayor de edad, titular del "
            "documento de identidad nº {{ promotor.nif }}, con domicilio en {{ promotor.direccion }}, "
            "{{ promotor.municipio }}{% if representante.nombre %}, representado por {{ representante.nombre }} "
            "(NIF {{ representante.nif }}){% endif %}, a quien en adelante se denominará el Cliente, por la "
            "realización de los trabajos profesionales que más abajo se detallan.", antes=10)

    _apartado(doc, "Concepto.")
    _p(doc, "El Arquitecto acepta realizar, junto con los colaboradores que estime conveniente o necesario emplear, "
            "el siguiente trabajo profesional:")
    _p(doc, "{{ expediente.titulo }}{% if obra.sup_construida %}, de unos {{ obra.sup_construida }} m² de superficie "
            "construida{% endif %}, en {{ emplazamiento.direccion }}, {{ emplazamiento.municipio }}"
            "{% if emplazamiento.provincia %}, provincia de {{ emplazamiento.provincia }}{% endif %}.", negrita=True)
    _p(doc, "El contenido documental de este trabajo profesional será el establecido en la legislación vigente.",
       antes=6)
    _p(doc, "{%p if presupuesto.notas %}")
    _p(doc, "{{ presupuesto.notas }}", antes=6)
    _p(doc, "{%p endif %}")
    _p(doc, "Los honorarios no incluyen ningún tipo de tasa administrativa.", antes=6)

    _apartado(doc, "Retribución.")
    t = doc.add_table(rows=0, cols=2)
    for a, b in (("BASE IMPONIBLE", "{{ presupuesto.base }}"), ("IVA", "{{ presupuesto.iva }}"),
                 ("{%tr if presupuesto.suplidos %}", ""), ("TASAS Y SUPLIDOS", "{{ presupuesto.suplidos }}"),
                 ("{%tr endif %}", ""), ("TOTAL", "{{ presupuesto.total }}")):
        c = t.add_row().cells
        c[0].text, c[1].text = a, b

    _apartado(doc, "Forma de pago.")
    _p(doc, "{%p for f in presupuesto.fases %}")
    doc.add_paragraph("{{ f.nombre }}: {{ f.pct }} del total, {{ f.importe }} + IVA ({{ f.iva }}), es decir, "
                      "{{ f.total }}.", style="List Bullet")
    _p(doc, "{%p endfor %}")
    _p(doc, "La primera cantidad se abonará a la firma de esta hoja de encargo, en concepto de provisión de fondos, "
            "y se descontará del precio total.", antes=6)
    _p(doc, "{%p if estudio.iban %}")
    _p(doc, "Se realizará una transferencia al siguiente número de cuenta: IBAN {{ estudio.iban }}", antes=6)
    _p(doc, "{%p endif %}")

    _p(doc, "{{ estudio.municipio }}, a {{ fecha }}", justificado=False, antes=18).paragraph_format.keep_with_next = True
    _firma(doc, ["El Arquitecto", "", "", "", FIRMANTE, "{{ estudio.nombre }}"],
           ["El Cliente", "", "", "", "{{ promotor.nombre }}", "Aceptado el presupuesto y conforme",
            "con las condiciones expuestas."])
    doc.save(destino)


def crear_proforma(destino: Path, logo: Path | None = None) -> None:
    """Maqueta de la factura del estudio (F24_061), marcada como proforma sin validez fiscal.

    Sin QR ni leyenda VERI*FACTU: no es una factura. La factura real se emite en la AEAT.
    """
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.shared import Pt

    doc = _documento(logo)
    p = _p(doc, "FACTURA PROFORMA", negrita=True, justificado=False, antes=8)
    p.runs[0].font.size = Pt(13)
    _p(doc, "Documento sin validez fiscal. No es una factura: la factura se emitirá al recibir el pago.",
       justificado=False).runs[0].italic = True

    t = doc.add_table(rows=0, cols=2)
    for a, b in (("Proforma: {{ proforma.numero }}", "Fecha: {{ proforma.fecha_corta }}"),
                 ("Expediente: {{ expediente.codigo }}", "")):
        c = t.add_row().cells
        c[0].text, c[1].text = a, b
        c[1].paragraphs[0].alignment = WD_ALIGN_PARAGRAPH.RIGHT
    for c in t.rows[0].cells:
        c.paragraphs[0].runs[0].bold = True

    _apartado(doc, "CLIENTE:")
    _p(doc, "{{ promotor.nombre }}", negrita=True, justificado=False)
    _p(doc, "{%p if promotor.nif %}")
    _p(doc, "NIF: {{ promotor.nif }}", justificado=False)
    _p(doc, "{%p endif %}")
    _p(doc, "{{ promotor.direccion }}", justificado=False)
    _p(doc, "{{ promotor.cp }} {{ promotor.municipio }}{% if promotor.provincia %} ({{ promotor.provincia }}){% endif %}",
       justificado=False)

    _p(doc, antes=8)
    t = doc.add_table(rows=0, cols=2)
    t.style = "Table Grid"
    filas = [("CONCEPTO", "IMPORTE"),
             ("{%tr if proforma.desglose %}", ""), ("{{ proforma.concepto }}", ""), ("{%tr endif %}", ""),
             ("{%tr for l in proforma.lineas %}", ""), ("{{ l.descripcion }}", "{{ l.importe }}"),
             ("{%tr endfor %}", ""),
             ("BASE IMPONIBLE", "{{ proforma.base }}"), ("IVA {{ proforma.iva_pct }}", "{{ proforma.iva }}"),
             ("{%tr if proforma.suplidos %}", ""), ("Suplidos: tasas (sin IVA)", "{{ proforma.suplidos }}"),
             ("{%tr endif %}", ""), ("TOTAL", "{{ proforma.total }}")]
    for a, b in filas:
        c = t.add_row().cells
        c[0].text, c[1].text = a, b
        c[1].paragraphs[0].alignment = WD_ALIGN_PARAGRAPH.RIGHT
        if a in ("CONCEPTO", "TOTAL"):
            for celda in c:
                celda.paragraphs[0].runs[0].bold = True
    from docx.shared import Cm

    for fila in t.rows:
        fila.cells[0].width, fila.cells[1].width = Cm(12), Cm(3)
    _p(doc, "{%p if proforma.notas %}")
    _p(doc, "{{ proforma.notas }}", antes=6)
    _p(doc, "{%p endif %}")

    _p(doc, "{%p if estudio.iban %}")
    _p(doc, "Pago por transferencia: IBAN {{ estudio.iban }} (incluir «{{ proforma.numero }}» en el concepto).",
       justificado=False, antes=10)
    _p(doc, "{%p endif %}")
    _p(doc, "En {{ estudio.municipio }} a {{ proforma.fecha }}", justificado=False, antes=14)
    doc.save(destino)


def crear_factura(destino: Path, logo: Path | None = None) -> None:
    """La factura que expide CerenGEST (P23), con la maqueta de la proforma. Sin QR ni leyenda VERI*FACTU: no se
    envía a la AEAT. «Total factura» (base + IVA) y «Total a pagar» (con retención y suplidos) van por separado, como
    recomienda la AEAT. Sirve también para las rectificativas y para las copias (marcadas como tales)."""
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.shared import Cm, Pt

    doc = _documento(logo)
    p = _p(doc, "{{ factura.titulo }}", negrita=True, justificado=False, antes=8)
    p.runs[0].font.size = Pt(13)
    _p(doc, "{%p if factura.copia %}")
    _p(doc, "COPIA: no es el original de la factura.", negrita=True, justificado=False)
    _p(doc, "{%p endif %}")

    t = doc.add_table(rows=0, cols=2)
    for a, b in (("Factura: {{ factura.numero }}", "Fecha: {{ factura.fecha }}"),
                 ("{% if factura.expediente %}Expediente: {{ factura.expediente }}{% endif %}",
                  "{% if factura.fecha_operacion %}Pago recibido el {{ factura.fecha_operacion }}{% endif %}")):
        c = t.add_row().cells
        c[0].text, c[1].text = a, b
        c[1].paragraphs[0].alignment = WD_ALIGN_PARAGRAPH.RIGHT
    for c in t.rows[0].cells:
        c.paragraphs[0].runs[0].bold = True

    _p(doc, "{%p if factura.rectifica %}")
    _p(doc, "{{ factura.rectifica }}", antes=6)
    _p(doc, "{%p endif %}")

    _apartado(doc, "CLIENTE:")
    _p(doc, "{{ factura.cliente.nombre }}", negrita=True, justificado=False)
    _p(doc, "NIF: {{ factura.cliente.nif }}", justificado=False)
    _p(doc, "{{ factura.cliente.direccion }}", justificado=False)
    _p(doc, "{{ factura.cliente.cp }} {{ factura.cliente.municipio }}"
            "{% if factura.cliente.provincia %} ({{ factura.cliente.provincia }}){% endif %}", justificado=False)

    _p(doc, antes=8)
    t = doc.add_table(rows=0, cols=2)
    t.style = "Table Grid"
    filas = [("CONCEPTO", "IMPORTE"),
             ("{%tr if factura.desglose %}", ""), ("{{ factura.concepto }}", ""), ("{%tr endif %}", ""),
             ("{%tr for l in factura.lineas %}", ""), ("{{ l.descripcion }}", "{{ l.importe }}"),
             ("{%tr endfor %}", ""),
             ("BASE IMPONIBLE", "{{ factura.base }}"), ("{{ factura.iva_texto }}", "{{ factura.iva }}"),
             ("TOTAL FACTURA", "{{ factura.total_factura }}"),
             ("{%tr if factura.retencion %}", ""), ("Retención IRPF {{ factura.retencion_pct }}", "{{ factura.retencion }}"),
             ("{%tr endif %}", ""),
             ("{%tr if factura.suplidos %}", ""), ("Suplidos: tasas pagadas por cuenta del cliente (sin IVA)",
                                                   "{{ factura.suplidos }}"), ("{%tr endif %}", ""),
             ("{{ factura.total_pagar_texto }}", "{{ factura.total_pagar }}"),
             ("{%tr for a in factura.pagado %}", ""), ("Pagado a cuenta el {{ a.fecha }}", "{{ a.importe }}"),
             ("{%tr endfor %}", ""),
             ("{%tr if factura.pagado %}", ""), ("PENDIENTE DE PAGO", "{{ factura.pendiente }}"), ("{%tr endif %}", "")]
    for a, b in filas:
        c = t.add_row().cells
        c[0].text, c[1].text = a, b
        c[1].paragraphs[0].alignment = WD_ALIGN_PARAGRAPH.RIGHT
        if a in ("CONCEPTO", "TOTAL FACTURA", "{{ factura.total_pagar_texto }}", "PENDIENTE DE PAGO"):
            for celda in c:
                celda.paragraphs[0].runs[0].bold = True
    for fila in t.rows:
        fila.cells[0].width, fila.cells[1].width = Cm(12), Cm(3)

    _p(doc, "{%p if factura.diferencia %}")
    _p(doc, "Importe de la rectificación: base {{ factura.diferencia.base }}; IVA {{ factura.diferencia.iva }}; "
            "{% if factura.diferencia.retencion %}retención {{ factura.diferencia.retencion }}; {% endif %}"
            "total {{ factura.diferencia.total }}.", antes=6)
    _p(doc, "{%p endif %}")
    _p(doc, "{%p if factura.exenta %}")
    _p(doc, "{{ factura.exenta }}", antes=6)
    _p(doc, "{%p endif %}")
    _p(doc, "{%p if factura.notas %}")
    _p(doc, "{{ factura.notas }}", antes=6)
    _p(doc, "{%p endif %}")
    _p(doc, "{%p if factura.iban %}")
    _p(doc, "Pago por transferencia{% if factura.vencimiento %} antes del {{ factura.vencimiento }}{% endif %}: IBAN "
            "{{ factura.iban }} (incluir «{{ factura.numero }}» en el concepto).", justificado=False, antes=10)
    _p(doc, "{%p endif %}")
    _p(doc, "En {{ estudio.municipio }} a {{ factura.fecha_larga }}", justificado=False, antes=14)
    p = _p(doc, "Huella del registro de facturación: {{ factura.huella }}", justificado=False, antes=14)
    p.runs[0].font.size = Pt(7)
    doc.save(destino)


def crear_autopromocion(destino: Path, logo: Path | None = None) -> None:
    """Análisis de costes de autopromoción (P4), como los Excel del estudio (E25_009, E25_075…)."""
    from docx.shared import Pt

    doc = _documento(logo)
    p = _p(doc, "ANÁLISIS DE COSTES DE AUTOPROMOCIÓN", negrita=True, justificado=False, antes=8)
    p.runs[0].font.size = Pt(13)
    _p(doc, "{{ expediente.codigo }} · {{ expediente.titulo }}", justificado=False)
    _p(doc, "{{ emplazamiento.direccion }} {{ emplazamiento.municipio }}", justificado=False)
    _p(doc, "Cliente: {{ promotor.nombre }} · versión {{ autopromocion.version }} · {{ fecha }}", justificado=False)
    _p(doc, "{%p for b in autopromocion.bloques %}")
    _apartado(doc, "{{ b.nombre | upper }}")
    _p(doc, "{%p for l in b.lineas %}")
    _p(doc, "{{ l.concepto }}{% if l.nota %} {{ l.nota }}{% endif %}: {{ l.importe }}{% if not l.entra %} (no se suma){% endif %}",
       justificado=False)
    _p(doc, "{%p endfor %}")
    _p(doc, "Total {{ b.nombre | lower }}: {{ b.subtotal }}", negrita=True, justificado=False)
    _p(doc, "{%p endfor %}")
    _p(doc, "{%p if autopromocion.fases_cobro %}")
    _apartado(doc, "FASES DE COBRO DE LOS HONORARIOS")
    _p(doc, "{%p for f in autopromocion.fases_cobro %}")
    _p(doc, "{{ f.nombre }}: {{ f.base }} + IVA {{ f.iva }} = {{ f.total }}", justificado=False)
    _p(doc, "{%p endfor %}")
    _p(doc, "{%p endif %}")
    _p(doc, antes=6)
    _p(doc, "TOTAL: {{ autopromocion.total }}", negrita=True, justificado=False)
    _p(doc, "PEM: {{ autopromocion.pem }} · PEM «virtual» (base de la licencia y de los honorarios): "
       "{{ autopromocion.pem_virtual }} ({{ autopromocion.base_nombre }})", justificado=False)
    _p(doc, "{%p for n in autopromocion.notas %}")
    _p(doc, "{{ n }}", justificado=False)
    _p(doc, "{%p endfor %}")
    _p(doc, "En {{ estudio.municipio }} a {{ fecha }}", justificado=False, antes=14)
    doc.save(destino)


def crear_acta_visita(destino: Path, logo: Path | None = None) -> None:
    """P9: acta de visita de obra (modelo propio de CerenGEST, con el estilo del estudio)."""
    doc = _documento(logo)
    _p(doc, "ACTA DE VISITA DE OBRA\t\t\t\t{{ acta.fecha }}", negrita=True, justificado=False, antes=6)
    _apartado(doc, "OBRA:")
    _p(doc, "{{ expediente.codigo }} · {{ expediente.titulo }}")
    _p(doc, "{{ emplazamiento.direccion }}{% if emplazamiento.municipio %}, {{ emplazamiento.municipio }}{% endif %}"
            "{% if emplazamiento.provincia %} ({{ emplazamiento.provincia }}){% endif %}")
    _p(doc, "{%p if promotor.nombre %}")
    _p(doc, "Promotor: {{ promotor.nombre }}")
    _p(doc, "{%p endif %}")
    _p(doc, "{%p if acta.contratista %}")
    _p(doc, "Contratista: {{ acta.contratista }}")
    _p(doc, "{%p endif %}")
    _apartado(doc, "ASISTENTES:")
    _p(doc, "{{ acta.asistentes or '—' }}")
    _apartado(doc, "ESTADO DE LA OBRA Y LO TRATADO:")
    _p(doc, "{%p for parrafo in acta.parrafos %}")
    _p(doc, "{{ parrafo }}")
    _p(doc, "{%p endfor %}")
    _p(doc, "{%p if acta.ordenes %}")
    _apartado(doc, "ÓRDENES DADAS:")
    _p(doc, "{%p for o in acta.ordenes %}")
    doc.add_paragraph("{{ o }}", style="List Bullet")
    _p(doc, "{%p endfor %}")
    _p(doc, "{%p endif %}")
    _p(doc, "{%p if acta.fotos %}")
    _apartado(doc, "FOTOGRAFÍAS:")
    _p(doc, "{%p for f in acta.fotos %}")
    _p(doc, "{{ f }}", justificado=False)
    _p(doc, "{%p endfor %}")
    _p(doc, "{%p endif %}")
    _p(doc, "{%p if acta.proxima_visita %}")
    _p(doc, "Próxima visita prevista: {{ acta.proxima_visita }}.", antes=6)
    _p(doc, "{%p endif %}")
    lugar = _p(doc, "En {{ estudio.municipio }}, a {{ acta.fecha }}", justificado=False, antes=18)
    lugar.paragraph_format.keep_with_next = True
    firma = _p(doc, "\n\nLa dirección facultativa\n{{ director_obra.nombre or estudio.nombre }}", justificado=False)
    firma.paragraph_format.keep_together = True
    doc.save(destino)


def crear_pedido(destino: Path, logo: Path | None = None) -> None:
    """P18: hoja de pedido o encargo a un colaborador: el expediente, quién lo hace, el alcance, el importe y la forma
    de pago. Se rellena desde cada subcontrato del expediente («pedido.*»)."""
    doc = _documento(logo)
    _p(doc, "ENCARGO A COLABORADOR\t\t\t\t{{ pedido.fecha }}", negrita=True, justificado=False, antes=8)
    _apartado(doc, "EXPEDIENTE:")
    _p(doc, "{{ expediente.codigo }} · {{ expediente.titulo }}{% if emplazamiento.municipio %}, "
            "{{ emplazamiento.municipio }}{% endif %}")
    _apartado(doc, "ENCARGA:")
    _p(doc, "{{ estudio.nombre }}{% if estudio.nif %} (NIF {{ estudio.nif }}){% endif %}")
    _apartado(doc, "COLABORADOR:")
    _p(doc, "{{ pedido.colaborador.nombre }}{% if pedido.colaborador.nif %} (NIF {{ pedido.colaborador.nif }})"
            "{% endif %}", negrita=True)
    _apartado(doc, "TRABAJO QUE SE ENCARGA:")
    _p(doc, "{{ pedido.concepto }}")
    _p(doc, "{%p if pedido.nota %}")
    _p(doc, "{{ pedido.nota }}", antes=6)
    _p(doc, "{%p endif %}")
    _apartado(doc, "IMPORTE:")
    _p(doc, "{{ pedido.importe }} más el IVA que corresponda.", negrita=True)
    _p(doc, "{%p if pedido.forma_pago %}")
    _apartado(doc, "FORMA DE PAGO:")
    _p(doc, "{{ pedido.forma_pago }}. Contra factura a nombre de {{ estudio.nombre }}, indicando el expediente "
            "{{ expediente.codigo }}.")
    _p(doc, "{%p endif %}")
    lugar = _p(doc, "En {{ estudio.municipio }}, a {{ fecha }}", justificado=False, antes=18)
    lugar.paragraph_format.keep_with_next = True
    t = doc.add_table(rows=1, cols=2)
    t.rows[0].cells[0].text = "Por el estudio\n\n\n{{ estudio.nombre }}"
    t.rows[0].cells[1].text = "Conforme, el colaborador\n\n\n{{ pedido.colaborador.nombre }}"
    doc.save(destino)


def crear_curriculum(destino: Path, logo: Path | None = None) -> None:
    """P19: currículum de proyectos. Portada con el logo y la presentación del estudio y, según el formato elegido,
    una ficha por proyecto (cada una en su página, con sus fotos) o un listado en tabla («cv.*»). Formato de partida
    a la espera del modelo que usa el estudio."""
    from docx.shared import Cm

    doc = _documento(logo)
    _p(doc, "CURRÍCULUM DE PROYECTOS\t\t\t\t{{ cv.fecha }}", negrita=True, justificado=False, antes=12)
    _p(doc, "{%p if cv.titulo %}")
    _p(doc, "{{ cv.titulo }}", negrita=True, antes=6)
    _p(doc, "{%p endif %}")
    _p(doc, "{%p for parrafo in cv.presentacion %}")
    _p(doc, "{{ parrafo }}", antes=6)
    _p(doc, "{%p endfor %}")
    _p(doc, "{%p if cv.formato == 'tabla' %}")
    t = doc.add_table(rows=0, cols=7)
    t.style = "Table Grid"
    filas = [("AÑO", "PROYECTO", "EMPLAZAMIENTO", "USO", "SUPERFICIE", "PEM", "CLIENTE"),
             ("{%tr for p in cv.proyectos %}", "", "", "", "", "", ""),
             ("{{ p.anio }}", "{{ p.titulo }}", "{{ p.emplazamiento }}", "{{ p.uso }}", "{{ p.superficie_texto }}",
              "{{ p.pem_texto }}", "{{ p.cliente }}"),
             ("{%tr endfor %}", "", "", "", "", "", "")]
    for i, fila in enumerate(filas):
        celdas = t.add_row().cells
        for celda, texto in zip(celdas, fila):
            celda.text = texto
            if i == 0:
                celda.paragraphs[0].runs[0].bold = True
    for fila in t.rows:
        for celda, ancho in zip(fila.cells, (1.2, 4, 3, 2, 1.8, 1.8, 2.2)):
            celda.width = Cm(ancho)
    _p(doc, "{%p else %}")
    _p(doc, "{%p for p in cv.proyectos %}")
    titulo = _p(doc, "{{ p.titulo }}", negrita=True, justificado=False)
    titulo.paragraph_format.page_break_before = True
    _p(doc, "{{ p.anio }}{% if p.emplazamiento %} · {{ p.emplazamiento }}{% endif %}", justificado=False)
    _p(doc, "{%p if p.cliente %}")
    _p(doc, "Cliente: {{ p.cliente }}", justificado=False)
    _p(doc, "{%p endif %}")
    _p(doc, "{{ p.datos }}", justificado=False)
    _p(doc, "{%p if p.papel %}")
    _p(doc, "Trabajo del estudio: {{ p.papel }}", justificado=False)
    _p(doc, "{%p endif %}")
    _p(doc, "{%p if p.descripcion %}")
    _p(doc, "{{ p.descripcion }}", antes=6)
    _p(doc, "{%p endif %}")
    _p(doc, "{%p if p.premios %}")
    _p(doc, "Premios y menciones: {{ p.premios }}", antes=6)
    _p(doc, "{%p endif %}")
    _p(doc, "{% for f in p.fotos %}{{ f }} {% endfor %}", justificado=False, antes=8)
    _p(doc, "{%p endfor %}")
    _p(doc, "{%p endif %}")
    doc.save(destino)


def crear_estado_encargo(destino: Path, logo: Path | None = None) -> None:
    """P19: informe de estado del encargo para el cliente («informe.*»): la fase y, por apartados, las líneas que se
    dejaron al revisarlo. Nunca lleva horas, costes ni notas internas: no se le pasan."""
    doc = _documento(logo)
    _p(doc, "ESTADO DEL ENCARGO\t\t\t\t{{ informe.fecha }}", negrita=True, justificado=False, antes=8)
    _apartado(doc, "ENCARGO:")
    _p(doc, "{{ expediente.codigo }} · {{ expediente.titulo }}{% if emplazamiento.municipio %}, "
            "{{ emplazamiento.municipio }}{% endif %}")
    _p(doc, "{%p if promotor.nombre %}")
    _p(doc, "Cliente: {{ promotor.nombre }}")
    _p(doc, "{%p endif %}")
    _apartado(doc, "FASE ACTUAL:")
    _p(doc, "{{ informe.fase }}{% if informe.avance %} ({{ informe.avance }}){% endif %}.")
    _p(doc, "{%p for s in informe.secciones %}")
    _apartado(doc, "{{ s.titulo | upper }}:")
    _p(doc, "{%p for l in s.lineas %}")
    doc.add_paragraph("{{ l }}", style="List Bullet")
    _p(doc, "{%p endfor %}")
    _p(doc, "{%p endfor %}")
    _p(doc, "{%p if informe.pendiente %}")
    _p(doc, "Pendiente de pago: {{ informe.pendiente }}.", negrita=True, antes=6)
    _p(doc, "{%p endif %}")
    lugar = _p(doc, "En {{ estudio.municipio }}, a {{ informe.fecha }}", justificado=False, antes=18)
    lugar.paragraph_format.keep_with_next = True
    _p(doc, "\n{{ estudio.nombre }}", justificado=False)
    doc.save(destino)


PLANTILLAS = (("presupuesto.docx", crear_presupuesto), ("hoja_encargo.docx", crear_hoja_encargo),
              ("proforma.docx", crear_proforma), ("factura.docx", crear_factura),
              ("autopromocion.docx", crear_autopromocion),
              ("acta_visita.docx", crear_acta_visita), ("pedido.docx", crear_pedido),
              ("curriculum.docx", crear_curriculum), ("estado_encargo.docx", crear_estado_encargo))


def crear_si_faltan(carpeta: Path | str) -> list[Path]:
    """Crea las plantillas que no existan. No sobrescribe nunca."""
    carpeta = Path(carpeta)
    carpeta.mkdir(parents=True, exist_ok=True)
    creadas = []
    for nombre, funcion in PLANTILLAS:
        ruta = carpeta / nombre
        if not ruta.exists():
            funcion(ruta, _logo(carpeta))
            creadas.append(ruta)
    return creadas


def renovar(carpeta: Path | str) -> list[Path]:
    """Vuelve a crear las plantillas guardando antes las actuales en «anteriores/»."""
    from datetime import datetime

    carpeta = Path(carpeta)
    copia = carpeta / "anteriores"
    for nombre, _ in PLANTILLAS:
        ruta = carpeta / nombre
        if ruta.exists():
            copia.mkdir(parents=True, exist_ok=True)
            ruta.replace(copia / f"{ruta.stem}_{datetime.now():%Y-%m-%d_%H%M%S}{ruta.suffix}")
    return crear_si_faltan(carpeta)
