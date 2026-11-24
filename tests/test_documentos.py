from datetime import date

import pytest
from docx import Document

from cerengest import documentos as docs
from cerengest import plantillas_ejemplo
from cerengest.terceros import DatoInvalido


@pytest.fixture
def demo(tmp_path, copia_demo):
    con, _ = copia_demo(tmp_path / "datos")
    docs.guardar_datos_estudio(con, nombre="Estudio Demo C.B.", nif="E12345674", direccion="C/ Real 1",
                               cp="18001", municipio="Granada", telefono="958000000", email="estudio@example.com")
    plantillas_ejemplo.crear_si_faltan(tmp_path / "plantillas")
    yield con, tmp_path
    con.close()


def _texto(ruta):
    d = Document(str(ruta))
    partes = [p.text for p in d.paragraphs]
    for t in d.tables:
        for fila in t.rows:
            partes += [c.text for c in fila.cells]
    return "\n".join(partes)


def _id(con, codigo):
    return con.execute("SELECT id FROM expedientes WHERE codigo = ?", (codigo,)).fetchone()[0]


def test_datos_anidados_y_formateados(demo):
    con, _ = demo
    d = docs.datos(con, _id(con, "E26_001"), hoy=date(2026, 11, 13))
    assert d["promotor"]["nombre"] == "María López García"
    assert d["obra"]["pem"] == "245.000,00 €"          # el vigente; el del básico está en su versión
    v = con.execute("SELECT id FROM ficha_versiones WHERE motivo = 'Proyecto básico'").fetchone()[0]
    assert docs.datos(con, _id(con, "E26_001"), version_ficha=v)["obra"]["pem"] == "230.000,00 €"
    assert d["obra"]["sup_construida"] == "186,4"
    assert d["obra"]["tipo_intervencion"] == "obra nueva"
    assert d["fecha"] == "13 de noviembre de 2026"
    assert d["estudio"]["nif"] == "E12345674"
    assert d["presupuesto"]["base"].endswith(" €") and d["presupuesto"]["fases"]


def test_presupuesto_y_hoja_de_encargo(demo):
    con, tmp = demo
    id_e = _id(con, "E26_001")
    (docx,) = docs.generar(con, tmp / "plantillas" / "presupuesto.docx", id_e, tmp / "salida", pdf=False,
                           hoy=date(2026, 11, 13))
    assert docx.name == "E26_001_presupuesto_v1_2026-11-13.docx"
    texto = _texto(docx)
    assert "María López García" in texto and "Proyecto básico" in texto
    assert "{{" not in texto and "{%" not in texto
    (hoja,) = docs.generar(con, tmp / "plantillas" / "hoja_encargo.docx", id_e, tmp / "salida", pdf=False)
    texto = _texto(hoja)
    assert "NOTA ENCARGO" in texto and "Arquitecto del estudio" in texto and "María López García" in texto
    assert "es decir," in texto and "{{" not in texto and "{%" not in texto
    assert con.execute("SELECT count(*) FROM documentos WHERE expediente_id = ?", (id_e,)).fetchone()[0] == 2


def test_plantilla_mal_escrita(demo, tmp_path):
    con, tmp = demo
    from docx import Document as Nuevo

    mala = tmp / "mala.docx"
    d = Nuevo()
    d.add_paragraph("{{ promotor.nombre ")
    d.save(mala)
    with pytest.raises(DatoInvalido, match="hueco mal escrito"):
        docs.generar(con, mala, _id(con, "E26_001"), tmp / "salida", pdf=False)


def test_no_sobrescribe_plantillas(tmp_path):
    assert len(plantillas_ejemplo.crear_si_faltan(tmp_path)) == len(plantillas_ejemplo.PLANTILLAS)
    assert plantillas_ejemplo.crear_si_faltan(tmp_path) == []


def test_nif_del_estudio_validado(demo):
    con, _ = demo
    with pytest.raises(DatoInvalido):
        docs.guardar_datos_estudio(con, nif="B12345675")


@pytest.mark.lenta
def test_pdf_con_word(demo):
    con, tmp = demo
    try:
        docx, pdf = docs.generar(con, tmp / "plantillas" / "presupuesto.docx", _id(con, "E26_002"), tmp / "salida")
    except DatoInvalido as exc:
        pytest.skip(str(exc))
    assert pdf.exists() and pdf.read_bytes().startswith(b"%PDF")


def test_formato_de_los_modelos_del_estudio(demo):
    con, tmp = demo
    (docx,) = docs.generar(con, tmp / "plantillas" / "presupuesto.docx", _id(con, "E26_001"), tmp / "salida",
                           pdf=False, hoy=date(2026, 11, 13))
    texto = _texto(docx)
    for apartado in ("Presupuesto E26_001", "CLIENTE:", "CONCEPTO:", "CONDICIONES:", "HONORARIOS:",
                     "FORMA DE PAGO:", "Base imponible", "TOTAL", "Estudio Demo C.B."):
        assert apartado in texto, apartado
    assert Document(str(docx)).styles["Normal"].font.name == "Courier New"


def test_logo_y_renovar(tmp_path):
    from PIL import Image

    Image.new("RGB", (200, 60), "white").save(tmp_path / "logo.png")
    plantillas_ejemplo.crear_si_faltan(tmp_path)
    assert len(Document(str(tmp_path / "presupuesto.docx")).inline_shapes) == 1
    assert len(plantillas_ejemplo.renovar(tmp_path)) == len(plantillas_ejemplo.PLANTILLAS)
    assert len(list((tmp_path / "anteriores").glob("*.docx"))) == len(plantillas_ejemplo.PLANTILLAS)


def test_la_demo_tiene_expedientes_variados(demo):
    import json

    con, _ = demo
    tipos = {t for t, in con.execute("SELECT DISTINCT tipo_encargo FROM expedientes")}
    assert con.execute("SELECT count(*) FROM expedientes").fetchone()[0] >= 10 and len(tipos) >= 10
    modos = {json.loads(e)["modo"] for e, in con.execute("SELECT entrada FROM presupuestos")}
    assert modos >= {"horas", "tareas", "superficie", "urbanismo", "precio"}
    estados = {e for e, in con.execute("SELECT DISTINCT estado FROM presupuestos")}
    assert estados >= {"borrador", "enviado", "aceptado", "rechazado"}
