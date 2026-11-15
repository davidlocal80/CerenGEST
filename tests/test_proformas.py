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
    assert p["numero"] == "P26_001" and p["estado"] == "emitida"
    assert p["iva_cent"] == round(h["importe_cent"] * 0.21)
    assert p["total_cent"] == h["importe_cent"] + p["iva_cent"] + 2910
    assert pf.siguiente_numero(con, 2026) == "P26_002"
    assert [x["numero"] for x in pf.pendientes(con)] == ["P26_001"]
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
    assert docx.name == "E26_002_P26_001_proforma.docx"
    from docx import Document

    d = Document(str(docx))
    texto = "\n".join([p.text for p in d.paragraphs] + [c.text for t in d.tables for r in t.rows for c in r.cells])
    assert "FACTURA PROFORMA" in texto and "sin validez fiscal" in texto and "P26_001" in texto
    assert "1.800,00 €" in texto and "378,00 €" in texto and "2.178,00 €" in texto
    assert "{{" not in texto and "{%" not in texto and "VERI*FACTU" not in texto


def _saldo(con, cuenta):
    return con.execute("SELECT COALESCE(SUM(debe_cent - haber_cent), 0) FROM apuntes WHERE cuenta = ?",
                       (cuenta,)).fetchone()[0]


def test_proforma_cobrada_y_su_factura(demo):
    from cerengest import operaciones as op

    con, _ = demo
    id_e = _expediente(con)
    h = _hito(con, id_e)
    id_p = pf.crear(con, id_e, hito_id=h["id"], concepto="Proyecto básico", base_cent=100000, iva_pct=21,
                    ret_pct=15, suplidos_cent=2910, fecha="2026-11-13")
    assert pf.obtener(con, id_p)["total_cent"] == 100000 + 21000 - 15000 + 2910
    # el cliente paga la proforma antes de facturar: anticipo (438)
    op.apuntar(con, "cobro_proforma", {"fecha": "2026-11-20", "proforma": id_p, "banco": "banco"})
    assert pf.cobrado(con, id_p) == 108910 and _saldo(con, "438") == -108910
    with pytest.raises(DatoInvalido, match="cobrado"):
        pf.anular(con, id_p)
    # la factura que la sustituye, rellenada desde la proforma
    datos = {**pf.datos_factura(con, id_p), "fecha": "2026-11-21", "numero": op.siguiente_factura(con, 2026)}
    id_f = op.apuntar(con, "factura_emitida", datos)
    p = pf.obtener(con, id_p)
    assert p["estado"] == "facturada" and p["factura_op_id"] == id_f and p["factura_ref"] == datos["numero"]
    assert con.execute("SELECT estado FROM hitos_facturacion WHERE id = ?", (h["id"],)).fetchone()[0] == "facturado"
    f = con.execute("SELECT * FROM operaciones WHERE id = ?", (id_f,)).fetchone()
    assert f["importe_cent"] == 108910 and op.pendiente_de(con, f) == 0     # cobrada con el anticipo
    assert _saldo(con, "438") == 0
    with pytest.raises(DatoInvalido, match="facturada"):
        op.preparar(con, "cobro_proforma", {"proforma": id_p, "banco": "banco"})
    # deshacer la factura: la proforma vuelve a estar pendiente y el anticipo, sin aplicar
    op.deshacer(con, id_f, "prueba")
    p = pf.obtener(con, id_p)
    assert p["estado"] == "emitida" and p["factura_op_id"] is None
    assert con.execute("SELECT estado FROM hitos_facturacion WHERE id = ?", (h["id"],)).fetchone()[0] == "pendiente"
    assert _saldo(con, "438") == -108910


def test_siguiente_numero_de_factura(demo):
    from cerengest import operaciones as op

    con, _ = demo
    antes = op.siguiente_factura(con, 2026)
    assert antes.startswith("F26_")
    id_e = _expediente(con)
    op.apuntar(con, "factura_emitida", {"fecha": "2026-11-21", "numero": antes, "expediente": id_e,
                                        "base": "100", "iva_pct": "21", "ret_pct": "0"})
    assert op.siguiente_factura(con, 2026) == f"F26_{int(antes[4:]) + 1:03d}"


def test_avisos_de_numeracion(demo):
    from cerengest import facturas
    from cerengest import operaciones as op

    con, _ = demo
    id_e = _expediente(con)
    n = int(op.siguiente_factura(con, 2026)[4:])
    for k in (n, n + 2):
        op.apuntar(con, "factura_emitida", {"fecha": "2026-11-21", "numero": f"F26_{k:03d}", "expediente": id_e,
                                            "base": "100", "iva_pct": "21", "ret_pct": "0"})
    avisos = facturas.numeracion(con, 2026)
    assert any(f"F26_{n + 1:03d}" in a and a.startswith("Faltan") for a in avisos)
    assert op.siguiente_factura(con, 2026) == f"F26_{n + 3:03d}"


def test_concepto_propuesto_y_numero_de_pedido(demo):
    from cerengest import terceros as ter

    con, _ = demo
    id_e = _expediente(con)
    h = _hito(con, id_e)
    concepto = pf.propuesta_de_hito(con, h["id"])["concepto"]
    assert concepto.startswith(h["nombre"]) and "% de los honorarios" in concepto and "Según presupuesto" in concepto
    # cliente que exige número de pedido
    cliente = con.execute("SELECT cliente_id FROM expedientes WHERE id = ?", (id_e,)).fetchone()[0]
    ter.modificar_tercero(con, cliente, exige_pedido=1)
    with pytest.raises(DatoInvalido, match="pedido"):
        pf.crear(con, id_e, concepto=concepto, base_cent=10000)
    id_p = pf.crear(con, id_e, concepto=concepto, base_cent=10000, pedido="PED-12345")
    p = pf.obtener(con, id_p)
    assert p["pedido"] == "PED-12345" and p["concepto"].endswith("Pedido nº PED-12345.")


def test_proforma_desglosada_en_lineas(demo):
    from cerengest import aeat_extension as aeat

    con, tmp = demo
    id_e = _expediente(con)
    with pytest.raises(DatoInvalido, match="Como mucho 3"):
        pf.crear(con, id_e, concepto="X", base_cent=0, lineas=[("a", 1), ("b", 1), ("c", 1), ("d", 1)])
    with pytest.raises(DatoInvalido, match="descripción"):
        pf.crear(con, id_e, concepto="X", base_cent=0, lineas=[("a", 100), ("", 200)])
    id_p = pf.crear(con, id_e, concepto="Informe de evaluación del edificio", base_cent=0, iva_pct=21,
                    lineas=[("Inspección y toma de datos", 60000), ("Redacción del informe", 40000)])
    p = pf.obtener(con, id_p)
    assert p["base_cent"] == 100000 and p["iva_cent"] == 21000
    d = pf.datos_plantilla(p)
    assert d["desglose"] and [l["descripcion"] for l in d["lineas"]] == ["Inspección y toma de datos",
                                                                         "Redacción del informe"]
    ficha = aeat.ficha(con, id_p)
    assert [l["importe_unitario"] for l in ficha["lineas"]] == ["600,00", "400,00"]
    # una sola línea: es el concepto de siempre
    id_q = pf.crear(con, id_e, concepto="CEE", base_cent=0, lineas=[("Certificado energético", 11231)])
    q = pf.obtener(con, id_q)
    assert q["lineas"] is None and q["base_cent"] == 11231
    # el documento de ejemplo con las líneas
    plantillas_ejemplo.crear_si_faltan(tmp / "plantillas")
    archivos = docs.generar(con, tmp / "plantillas" / docs.PLANTILLA_PROFORMA, id_e, tmp / "docs", id_proforma=id_p,
                            pdf=False)
    from docx import Document

    texto = "\n".join(c.text for t in Document(archivos[0]).tables for f in t.rows for c in f.cells)
    assert "Redacción del informe" in texto and "Informe de evaluación del edificio" in texto
