from datetime import date

import pytest

from cerengest import documentos as docs
from cerengest import plantillas_ejemplo
from cerengest import proformas as pf
from cerengest.demo import crear_demo
from cerengest.terceros import DatoInvalido


@pytest.fixture
def demo(tmp_path):
    con, _ = crear_demo(tmp_path / "datos")
    yield con, tmp_path
    con.close()


def _expediente(con, codigo="E26_002"):
    return con.execute("SELECT id FROM expedientes WHERE codigo = ?", (codigo,)).fetchone()[0]


def _hito(con, id_e):
    return con.execute("SELECT * FROM hitos_facturacion WHERE expediente_id = ? AND estado = 'pendiente'"
                       " ORDER BY orden LIMIT 1", (id_e,)).fetchone()


def test_proforma_de_un_hito(demo):
    con, _ = demo
    id_e = _expediente(con)
    h = _hito(con, id_e)
    prop = pf.propuesta_de_hito(con, h["id"])
    assert prop["base_cent"] == h["importe_cent"] and prop["iva_pct"] == 21
    id_p = pf.crear(con, id_e, hito_id=h["id"], suplidos_cent=2910, fecha="2026-11-13", **{
        k: prop[k] for k in ("concepto", "base_cent", "iva_pct")})
    p = pf.obtener(con, id_p)
    assert p["numero"] == "PF26_001" and p["estado"] == "emitida"
    assert p["iva_cent"] == round(h["importe_cent"] * 0.21)
    assert p["total_cent"] == h["importe_cent"] + p["iva_cent"] + 2910
    assert pf.siguiente_numero(con, 2026) == "PF26_002"
    assert [x["numero"] for x in pf.pendientes(con)] == ["PF26_001"]
    # al emitir la factura en la AEAT se anota y el hito queda facturado
    pf.sustituir_por_factura(con, id_p, "F26_061")
    assert pf.obtener(con, id_p)["factura_ref"] == "F26_061"
    assert con.execute("SELECT estado, factura_ref FROM hitos_facturacion WHERE id = ?", (h["id"],)).fetchone()[:] \
        == ("facturado", "F26_061")
    with pytest.raises(DatoInvalido):
        pf.anular(con, id_p)
    with pytest.raises(DatoInvalido):   # el hito ya no está pendiente
        pf.crear(con, id_e, concepto="x", base_cent=100, hito_id=h["id"])


def test_validaciones_y_anular(demo):
    con, _ = demo
    id_e = _expediente(con)
    with pytest.raises(DatoInvalido):
        pf.crear(con, id_e, concepto="", base_cent=100)
    with pytest.raises(DatoInvalido):
        pf.crear(con, id_e, concepto="x", base_cent=0)
    with pytest.raises(DatoInvalido):   # hito de otro expediente
        otro = _expediente(con, "E26_001")
        pf.crear(con, otro, concepto="x", base_cent=100, hito_id=_hito(con, id_e)["id"])
    id_p = pf.crear(con, id_e, concepto="Provisión de fondos", base_cent=180000, iva_pct=21)
    pf.anular(con, id_p)
    assert pf.obtener(con, id_p)["estado"] == "anulada" and pf.pendientes(con) == []


def test_documento_proforma(demo):
    con, tmp = demo
    plantillas_ejemplo.crear_si_faltan(tmp / "plantillas")
    assert docs.PLANTILLA_PROFORMA not in [p.name for p in docs.plantillas_disponibles(tmp / "plantillas")]
    id_e = _expediente(con)
    id_p = pf.crear(con, id_e, concepto="Provisión de fondos", base_cent=180000, iva_pct=21, fecha="2026-11-13")
    (docx,) = docs.generar(con, tmp / "plantillas" / "proforma.docx", id_e, tmp / "salida", id_proforma=id_p,
                           pdf=False, hoy=date(2026, 11, 13))
    assert docx.name == "E26_002_PF26_001_proforma.docx"
    from docx import Document

    d = Document(str(docx))
    texto = "\n".join([p.text for p in d.paragraphs] + [c.text for t in d.tables for r in t.rows for c in r.cells])
    assert "FACTURA PROFORMA" in texto and "sin validez fiscal" in texto and "PF26_001" in texto
    assert "1.800,00 €" in texto and "378,00 €" in texto and "2.178,00 €" in texto
    assert "{{" not in texto and "{%" not in texto and "VERI*FACTU" not in texto
