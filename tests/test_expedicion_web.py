"""P23: las pantallas de expedir, la ficha de una factura expedida y el Registro de facturación."""

from __future__ import annotations

import email
import re
from pathlib import Path

import pytest

from cerengest import expedicion as ex
from cerengest import proformas as pf
from cerengest import usuarios as us
from cerengest.web import crear_app
from test_expedicion import expediente, preparar, proforma
from test_permisos import como

RAIZ = Path(__file__).resolve().parents[1]


@pytest.fixture(autouse=True)
def equipo_propio(tmp_path, monkeypatch):
    monkeypatch.setenv("CERENGEST_EQUIPO", str(tmp_path / "equipo.json"))


@pytest.fixture
def web(tmp_path, copia_demo, entrar):
    con, recuperacion = copia_demo(tmp_path / "datos")
    preparar(con)
    app = crear_app(con, recuperacion, carpeta_plantillas=tmp_path / "plantillas",
                    carpeta_documentos=tmp_path / "expedientes", carpeta_exportaciones=tmp_path / "exportaciones")
    app.config["FACTURA_PDF"] = False          # sin Word: el documento se queda en .docx
    yield app, con, entrar, tmp_path
    con.close()


def _token(c, url="/contabilidad/facturas"):
    html = c.get(url).get_data(as_text=True)
    return re.search(r'name="_token" value="([^"]+)"', html).group(1)


def _iniciar(c):
    t = _token(c, "/contabilidad/facturas/registro")
    r = c.post("/contabilidad/facturas/registro/inicio", data={"_token": t, "serie": "F26_", "numero": "2"})
    assert r.status_code == 302


def test_sin_inicio_la_pantalla_sigue_como_antes(web):
    app, con, entrar, _ = web
    c = como(app, entrar, "david")
    proforma(con)
    html = c.get("/contabilidad/facturas").get_data(as_text=True)
    assert "Apuntar su factura" in html and "Expedir" not in html
    assert "Abrir la aplicación de facturación de la AEAT" in html


def test_expedir_desde_la_pantalla(web):
    app, con, entrar, tmp = web
    c = como(app, entrar, "david")
    _iniciar(c)
    id_p = proforma(con, base=100000, ret=15)
    html = c.get("/contabilidad/facturas").get_data(as_text=True)
    assert f"/contabilidad/facturas/expedir/{id_p}" in html and "Apuntar su factura" not in html
    html = c.get(f"/contabilidad/facturas/expedir/{id_p}").get_data(as_text=True)
    assert "Factura F26_002" in html and "Será la primera factura que expide CerenGEST" in html
    assert "1.210,00" in html and "1.060,00" in html          # total factura y total a pagar
    r = c.post(f"/contabilidad/facturas/expedir/{id_p}", data={"_token": _token(c)})
    assert r.status_code == 302 and "/contabilidad/facturas/expedida/" in r.headers["Location"]
    f = con.execute("SELECT * FROM facturas_expedidas").fetchone()
    assert f["referencia"] == "F26_002" and f["usuario_id"] == "david"
    # Su documento original, en la carpeta Facturas del expediente, con su SHA-256 anotado.
    d = con.execute("SELECT * FROM facturas_documentos WHERE factura_id = ?", (f["id"],)).fetchone()
    assert d["clase"] == "original" and d["archivo"] == "F26_002.docx"
    assert list((tmp / "expedientes").rglob("Facturas/F26_002.docx"))
    html = c.get(r.headers["Location"]).get_data(as_text=True)
    assert "Factura F26_002" in html and "el archivo es el que se sacó" in html
    # Un GET no expide nada.
    c.get(f"/contabilidad/facturas/expedir/{proforma(con)}")
    assert con.execute("SELECT count(*) FROM facturas_expedidas").fetchone()[0] == 1


def test_copia_correo_y_ya_no_se_anula(web):
    app, con, entrar, _ = web
    c = como(app, entrar, "david")
    _iniciar(c)
    c.post(f"/contabilidad/facturas/expedir/{proforma(con)}", data={"_token": _token(c)})
    id_f = con.execute("SELECT id FROM facturas_expedidas").fetchone()[0]
    ficha = f"/contabilidad/facturas/expedida/{id_f}"
    t = _token(c, ficha)
    c.post(f"{ficha}/documento", data={"_token": t})
    clases = [r[0] for r in con.execute("SELECT clase FROM facturas_documentos ORDER BY creado")]
    assert clases == ["original", "copia"]
    r = c.post(f"{ficha}/correo", data={"_token": t})
    assert r.status_code == 200 and r.mimetype == "message/rfc822"
    mensaje = email.message_from_bytes(r.data)
    assert mensaje["X-Unsent"] == "1" and "F26_002" in mensaje["Subject"]
    adjuntos = [p.get_filename() for p in mensaje.walk() if p.get_filename()]
    assert adjuntos == ["F26_002.docx"]                        # el original, no la copia
    assert con.execute("SELECT medio FROM facturas_entregas").fetchone()[0] == "correo"
    html = c.get(ficha).get_data(as_text=True)
    assert "Ya se ha entregado al cliente" in html and "Anular la factura" not in html
    c.post(f"{ficha}/anular", data={"_token": t, "motivo": "Error"})
    assert not ex.anulada(con, id_f)


def test_anular_desde_la_ficha(web):
    app, con, entrar, _ = web
    c = como(app, entrar, "david")
    _iniciar(c)
    id_p = proforma(con)
    c.post(f"/contabilidad/facturas/expedir/{id_p}", data={"_token": _token(c)})
    id_f = con.execute("SELECT id FROM facturas_expedidas").fetchone()[0]
    ficha = f"/contabilidad/facturas/expedida/{id_f}"
    c.post(f"{ficha}/anular", data={"_token": _token(c, ficha), "motivo": "Cliente equivocado"})
    assert ex.anulada(con, id_f) and pf.obtener(con, id_p)["estado"] == "emitida"
    assert "anulada" in c.get(ficha).get_data(as_text=True)


def test_rectificar_desde_la_pantalla(web):
    app, con, entrar, _ = web
    c = como(app, entrar, "david")
    _iniciar(c)
    c.post(f"/contabilidad/facturas/expedir/{proforma(con, ret=0)}", data={"_token": _token(c)})
    id_op = con.execute("SELECT operacion_id FROM facturas_expedidas").fetchone()[0]
    url = f"/contabilidad/facturas/rectificar/{id_op}"
    html = c.get(url).get_data(as_text=True)
    assert "Rectificar la factura F26_002" in html and "Por sustitución" in html
    r = c.post(url, data={"_token": _token(c, url), "tipo": "R1", "motivo": "Honorarios rebajados", "base": "100",
                          "forma": "S"})
    assert r.status_code == 302
    rect = con.execute("SELECT * FROM facturas_expedidas WHERE clase = 'rectificativa'").fetchone()
    assert (rect["referencia"], rect["tipo_rectificativa"], rect["base_cent"]) == ("R26_001", "S", 90000)


def test_registro_de_facturacion(web):
    app, con, entrar, _ = web
    c = como(app, entrar, "david")
    html = c.get("/contabilidad/facturas/registro").get_data(as_text=True)
    assert "Aún no expide" in html and "Fijar la primera factura" in html
    t = _token(c, "/contabilidad/facturas/registro")
    c.post("/contabilidad/facturas/registro/inicio", data={"_token": t, "serie": "F26_", "numero": "1"})
    assert not ex.iniciado(con)                                 # la F26_001 ya está apuntada a mano
    _iniciar(c)
    c.post(f"/contabilidad/facturas/expedir/{proforma(con)}", data={"_token": _token(c)})
    html = c.get("/contabilidad/facturas/registro?comprobar=1").get_data(as_text=True)
    assert "CerenGEST numera desde la <strong>F26_002</strong>" in html and "Cadena correcta" in html
    assert "Fijar la primera factura" not in html and ">Cambiar</button>" not in html     # ya no se cambia
    r = c.post("/contabilidad/facturas/registro/libro", data={"_token": t, "anio": "2026"})
    assert r.status_code == 200 and r.headers["Content-Disposition"].endswith("libro_facturas_expedidas_2026.xlsx")


def test_solo_un_socio_expide_en_la_comunidad(web):
    app, con, entrar, _ = web
    us.crear(con, "ana", "Ana", "empleado", niveles={"contabilidad": 2, "facturacion": 2})
    us.crear(con, "luis", "Luis", "empleado", niveles={"contabilidad": 2})
    ex.fijar_inicio(con, "F26_", 2, "david")
    id_p = proforma(con)
    ana = como(app, entrar, "ana")
    html = ana.get(f"/contabilidad/facturas/expedir/{id_p}").get_data(as_text=True)
    assert "solo las expide un socio" in html and "Expedir la factura F26_002</button>" not in html
    ana.post(f"/contabilidad/facturas/expedir/{id_p}", data={"_token": _token(ana)})
    luis = como(app, entrar, "luis")
    assert luis.get(f"/contabilidad/facturas/expedir/{id_p}").status_code == 403      # sin el módulo
    assert not con.execute("SELECT 1 FROM facturas_expedidas").fetchone()


def test_la_extension_deja_de_recibir_datos(web):
    from cerengest import aeat_extension as aeat

    app, con, entrar, _ = web
    clave = aeat.asegurar_clave(con)
    c = app.test_client()
    cabecera = {"X-CerenGEST-Clave": clave, "Host": "127.0.0.1"}
    assert c.get("/api/aeat/proformas", headers=cabecera).status_code == 200
    ex.fijar_inicio(con, "F26_", 2, "david")
    r = c.get("/api/aeat/proformas", headers=cabecera)
    assert r.status_code == 409 and "ya expide" in r.get_json()["error"]
    ex.cambiar_extension(con, True, "david")
    assert c.get("/api/aeat/proformas", headers=cabecera).status_code == 200
    # La lista PROHIBIDOS de la extensión sigue como estaba.
    assert "PROHIBIDOS" in (RAIZ / "extension_chrome" / "rellenar.js").read_text(encoding="utf-8")


def test_claude_no_puede_expedir(web):
    """La entrada para Claude no tiene herramienta de facturas y no llega a nada de lo que expide; confirmar su
    propuesta de proforma deja una proforma, no una factura."""
    from cerengest import claude_herramientas

    nombres = {h["name"] for h in claude_herramientas.HERRAMIENTAS}
    assert nombres and not any(re.search(r"expedir|expedida|rectific|anular|emitir|^facturas?_", n) for n in nombres), nombres
    for ruta in (RAIZ / "cerengest").glob("claude_*.py"):
        texto = ruta.read_text(encoding="utf-8")
        assert not re.search(r"\b(expedicion|factura_documento|facturas_expedidas)\b", texto), ruta.name
    app, con, entrar, _ = web
    ex.fijar_inicio(con, "F26_", 2, "david")
    c = como(app, entrar, "david")
    for (id_prop,) in con.execute("SELECT id FROM claude_propuestas WHERE accion = 'proforma_hito'").fetchall():
        c.post(f"/claude/{id_prop}/confirmar", data={"_token": _token(c, "/claude")})
    assert not con.execute("SELECT 1 FROM facturas_expedidas").fetchone()


def test_facturae_como_original_sin_pdf(web):
    from cerengest import facturae

    app, con, entrar, tmp = web
    id_c = con.execute("SELECT cliente_id FROM expedientes WHERE codigo = 'E26_001'").fetchone()[0]
    facturae.cambiar_administracion(con, id_c, True, {"dir3_contable": "L01234567", "dir3_gestor": "L01234567",
                                                      "dir3_tramitadora": "L01234567"})
    c = como(app, entrar, "david")
    _iniciar(c)
    c.post(f"/contabilidad/facturas/expedir/{proforma(con, ret=0)}", data={"_token": _token(c)})
    f = con.execute("SELECT * FROM facturas_expedidas").fetchone()
    url = f"/contabilidad/facturas/{f['operacion_id']}/facturae"
    html = c.get(url).get_data(as_text=True)
    assert "es\n  su factura electrónica original" in html or "su factura electrónica original" in html
    assert 'type="file"' not in html
    r = c.post(url, data={"_token": _token(c, url)})
    assert r.status_code == 302
    anotado = facturae.registro(con, f["operacion_id"])
    assert (anotado["serie"], anotado["numero"], anotado["pdf"]) == ("F26_", "002", "F26_002.docx")
    xml = next((tmp / "expedientes").rglob("Facturas/Facturae_F26_002.xml")).read_text(encoding="utf-8")
    huella = con.execute("SELECT huella FROM registros_facturacion WHERE factura_id = ?", (f["id"],)).fetchone()[0]
    assert "<InvoiceSeriesCode>F26_</InvoiceSeriesCode>" in xml and "<InvoiceNumber>002</InvoiceNumber>" in xml
    assert huella in xml and "VERI*FACTU" not in xml
    with pytest.raises(Exception, match="sin el PDF de la AEAT"):
        facturae.generar(con, f["operacion_id"], b"%PDF-1.4", tmp / "expedientes", tmp / "exportaciones")


def test_inicio_avisa_de_un_numero_repetido(web):
    app, con, entrar, _ = web
    c = como(app, entrar, "david")
    _iniciar(c)
    c.post(f"/contabilidad/facturas/expedir/{proforma(con)}", data={"_token": _token(c)})
    assert "Facturas expedidas:" not in c.get("/").get_data(as_text=True)
    # Como si otro equipo hubiera expedido la misma F26_002 sin conexión (llega por la sincronización).
    f = dict(con.execute("SELECT * FROM facturas_expedidas").fetchone())
    with con:
        con.execute("UPDATE sync_control SET aplicando = 1 WHERE id = 1")
        con.execute(f"INSERT INTO facturas_expedidas ({', '.join(f)}) VALUES ({', '.join('?' for _ in f)})",
                    [*({**f, "id": "otra"}).values()])
        con.execute("UPDATE sync_control SET aplicando = 0 WHERE id = 1")
    html = c.get("/").get_data(as_text=True)
    assert "Facturas expedidas:" in html and "La F26_002 está expedida 2 veces" in html
