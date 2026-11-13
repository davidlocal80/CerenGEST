"""Crea las plantillas Word de ejemplo (presupuesto y hoja de encargo).

Son un punto de partida: ábrelas en Word y cambia logo, textos y formato como
quieras, respetando los huecos {{ … }} y las líneas {%p … %}. Los textos legales
de la hoja de encargo son de ejemplo y deben revisarse (o sustituirse por el
modelo del Colegio).
"""

from __future__ import annotations

from pathlib import Path

PIE_ESTUDIO = ("{{ estudio.nombre }} · NIF {{ estudio.nif }} · {{ estudio.direccion }}, {{ estudio.cp }} "
               "{{ estudio.municipio }} · {{ estudio.telefono }} · {{ estudio.email }}")


def _documento():
    from docx import Document
    from docx.shared import Pt

    doc = Document()
    estilo = doc.styles["Normal"]
    estilo.font.name = "Calibri"
    estilo.font.size = Pt(10.5)
    seccion = doc.sections[0]
    pie = seccion.footer.paragraphs[0]
    pie.text = PIE_ESTUDIO
    pie.runs[0].font.size = Pt(8)
    return doc


def _titulo(doc, texto):
    p = doc.add_paragraph()
    r = p.add_run(texto)
    r.bold = True
    from docx.shared import Pt

    r.font.size = Pt(15)
    return p


def _tabla(doc, filas, negrita_ultima=True):
    t = doc.add_table(rows=0, cols=2)
    t.style = "Table Grid"
    for i, (a, b) in enumerate(filas):
        celdas = t.add_row().cells
        celdas[0].text, celdas[1].text = a, b
        if negrita_ultima and i == len(filas) - 1:
            for c in celdas:
                c.paragraphs[0].runs[0].bold = True
    return t


def crear_presupuesto(destino: Path) -> None:
    doc = _documento()
    doc.add_paragraph().add_run("{{ estudio.nombre }}").bold = True
    _titulo(doc, "PRESUPUESTO DE HONORARIOS")
    doc.add_paragraph("Expediente {{ expediente.codigo }} · versión {{ presupuesto.version }} · {{ presupuesto.fecha }}")

    doc.add_paragraph().add_run("Cliente").bold = True
    doc.add_paragraph("{{ promotor.nombre }} · NIF {{ promotor.nif }}\n{{ promotor.direccion }} "
                      "{{ promotor.cp }} {{ promotor.municipio }}")

    doc.add_paragraph().add_run("Objeto del encargo").bold = True
    doc.add_paragraph("{{ expediente.titulo }} ({{ presupuesto.descripcion_tipo }})")
    doc.add_paragraph("Emplazamiento: {{ emplazamiento.direccion }} {{ emplazamiento.cp }} "
                      "{{ emplazamiento.municipio }}{% if emplazamiento.ref_catastral %} · "
                      "Ref. catastral {{ emplazamiento.ref_catastral }}{% endif %}")

    doc.add_paragraph().add_run("Trabajos incluidos").bold = True
    doc.add_paragraph("{%p for t in presupuesto.tareas_tecnicas %}")
    doc.add_paragraph("{{ t.tarea }}", style="List Bullet")
    doc.add_paragraph("{%p endfor %}")

    doc.add_paragraph().add_run("Honorarios").bold = True
    _tabla(doc, [("Honorarios (base imponible)", "{{ presupuesto.base }}"),
                 ("IVA ({{ presupuesto.iva_pct }})", "{{ presupuesto.iva }}"),
                 ("Suplidos: tasas y visado (sin IVA){% if not presupuesto.suplidos %} — no incluidos{% endif %}",
                  "{{ presupuesto.suplidos }}"),
                 ("TOTAL", "{{ presupuesto.total }}")])

    doc.add_paragraph().add_run("Forma de pago").bold = True
    doc.add_paragraph("{%p for f in presupuesto.fases %}")
    doc.add_paragraph("{{ f.nombre }}: {{ f.pct }} ({{ f.importe }} + IVA)", style="List Bullet")
    doc.add_paragraph("{%p endfor %}")

    doc.add_paragraph("{% if presupuesto.plazo_semanas %}Plazo estimado de entrega: {{ presupuesto.plazo_semanas }} "
                      "semanas desde la aceptación. {% endif %}Validez de esta oferta: {{ presupuesto.validez_dias }} días.")
    doc.add_paragraph("\nConforme, el cliente:\n\n\nFdo.: {{ promotor.nombre }}                 Fecha: ____________")
    doc.save(destino)


def crear_hoja_encargo(destino: Path) -> None:
    doc = _documento()
    doc.add_paragraph().add_run("{{ estudio.nombre }}").bold = True
    _titulo(doc, "HOJA DE ENCARGO PROFESIONAL")
    doc.add_paragraph("Expediente {{ expediente.codigo }} · {{ fecha }}").runs[0].italic = True
    doc.add_paragraph("[Texto de ejemplo: revisa estas cláusulas o sustitúyelas por el modelo de tu Colegio.]")

    doc.add_paragraph().add_run("REUNIDOS").bold = True
    doc.add_paragraph("De una parte, {{ promotor.nombre }}, con NIF {{ promotor.nif }} y domicilio en "
                      "{{ promotor.direccion }}, {{ promotor.cp }} {{ promotor.municipio }}, en calidad de PROMOTOR."
                      "{% if representante.nombre %} Le representa {{ representante.nombre }}, NIF "
                      "{{ representante.nif }}.{% endif %}")
    doc.add_paragraph("De otra parte, {{ estudio.nombre }}, con NIF {{ estudio.nif }} y domicilio en "
                      "{{ estudio.direccion }}, {{ estudio.cp }} {{ estudio.municipio }}, que actúa por medio de "
                      "{{ proyectista.nombre }}, {{ proyectista.titulacion }}, colegiado/a nº "
                      "{{ proyectista.num_colegiado }} del {{ proyectista.colegio }}.")

    doc.add_paragraph().add_run("OBJETO DEL ENCARGO").bold = True
    doc.add_paragraph("{{ expediente.titulo }}. Tipo de trabajo: {{ presupuesto.descripcion_tipo }}.")
    doc.add_paragraph("Emplazamiento: {{ emplazamiento.direccion }}, {{ emplazamiento.cp }} {{ emplazamiento.municipio }} "
                      "({{ emplazamiento.provincia }}). Referencia catastral: {{ emplazamiento.ref_catastral }}.")
    doc.add_paragraph("{% if obra.sup_construida %}Superficie construida: {{ obra.sup_construida }} m². {% endif %}"
                      "{% if obra.pem %}Presupuesto de ejecución material estimado: {{ obra.pem }}.{% endif %}")

    doc.add_paragraph().add_run("TÉCNICOS QUE INTERVIENEN").bold = True
    for papel, texto in (("proyectista", "Proyecto"), ("director_obra", "Dirección de obra"),
                         ("director_ejecucion", "Dirección de ejecución"),
                         ("coordinador_seguridad", "Coordinación de seguridad y salud")):
        doc.add_paragraph(f"{{%p if {papel}.nombre %}}")
        doc.add_paragraph(f"{texto}: {{{{ {papel}.nombre }}}}, {{{{ {papel}.titulacion }}}}, "
                          f"col. nº {{{{ {papel}.num_colegiado }}}}", style="List Bullet")
        doc.add_paragraph("{%p endif %}")

    doc.add_paragraph().add_run("HONORARIOS Y FORMA DE PAGO").bold = True
    doc.add_paragraph("Honorarios: {{ presupuesto.base }} más IVA ({{ presupuesto.iva }}), total {{ presupuesto.total }}"
                      "{% if presupuesto.suplidos %}, más suplidos por {{ presupuesto.suplidos }}{% endif %}, "
                      "según el presupuesto versión {{ presupuesto.version }} de {{ presupuesto.fecha }}. "
                      "Se facturarán así:")
    doc.add_paragraph("{%p for f in presupuesto.fases %}")
    doc.add_paragraph("{{ f.nombre }}: {{ f.pct }} ({{ f.importe }} + IVA)", style="List Bullet")
    doc.add_paragraph("{%p endfor %}")

    doc.add_paragraph().add_run("OTRAS CONDICIONES").bold = True
    doc.add_paragraph("Los trabajos no incluidos expresamente en este encargo, las modificaciones solicitadas por el "
                      "promotor una vez aprobada cada fase y los requerimientos derivados de cambios normativos se "
                      "presupuestarán aparte. Las tasas, licencias, visados y estudios externos (geotécnico, topográfico…) "
                      "corren a cargo del promotor salvo que se indique lo contrario.")
    doc.add_paragraph("Protección de datos: los datos personales se tratarán únicamente para la gestión de este encargo y "
                      "el cumplimiento de obligaciones legales, y se conservarán durante los plazos legalmente exigibles.")

    doc.add_paragraph("\nEn {{ estudio.municipio }}, a {{ fecha }}.\n\n")
    _tabla(doc, [("EL PROMOTOR", "EL ARQUITECTO / EL ESTUDIO"),
                 ("\n\n\nFdo.: {{ promotor.nombre }}", "\n\n\nFdo.: {{ proyectista.nombre }}")], negrita_ultima=False)
    doc.save(destino)


def crear_si_faltan(carpeta: Path | str) -> list[Path]:
    """Crea las plantillas de ejemplo que no existan. No sobrescribe nunca."""
    carpeta = Path(carpeta)
    carpeta.mkdir(parents=True, exist_ok=True)
    creadas = []
    for nombre, funcion in (("presupuesto.docx", crear_presupuesto), ("hoja_encargo.docx", crear_hoja_encargo)):
        ruta = carpeta / nombre
        if not ruta.exists():
            funcion(ruta)
            creadas.append(ruta)
    return creadas
