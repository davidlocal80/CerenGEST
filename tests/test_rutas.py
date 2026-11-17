"""Rutas y nombres de archivo guardados en la base: nunca salen de su carpeta ni abren lo que no deben."""

import os
import re

import pytest

from cerengest import bancos, rutas
from cerengest import recibidos as rec
from cerengest.bd import ahora, nuevo_id
from cerengest.terceros import DatoInvalido
from cerengest.web import crear_app

HOST = {"Host": "127.0.0.1"}


@pytest.mark.parametrize("mala", ["..\\fuera.pdf", "../fuera.pdf", "a/../../fuera.pdf", "C:\\Windows\\win.ini",
                                  "\\Windows\\win.ini", "/etc/passwd", "", "D:fuera.pdf"])
def test_dentro_de_rechaza_lo_que_sale(tmp_path, mala):
    with pytest.raises(DatoInvalido):
        rutas.dentro_de(tmp_path, mala)


def test_dentro_de_admite_lo_que_queda_dentro(tmp_path):
    assert rutas.dentro_de(tmp_path, "FR_2026_4T/a.pdf") == (tmp_path / "FR_2026_4T" / "a.pdf").resolve()


def test_nombre_simple():
    extensiones = frozenset({".docx", ".pdf"})
    assert rutas.nombre_simple("hoja.docx", extensiones) == "hoja.docx"
    for malo in ["programa.exe", "..\\hoja.docx", "sub/hoja.docx", "C:\\hoja.docx", "", "..", "sin_extension"]:
        with pytest.raises(DatoInvalido):
            rutas.nombre_simple(malo, extensiones)


@pytest.fixture
def web(tmp_path, copia_demo, entrar):
    con, _ = copia_demo(tmp_path / "datos")
    app = crear_app(con, carpeta_documentos=tmp_path / "docs", carpeta_recibidos=tmp_path / "recibidos",
                    carpeta_plantillas=tmp_path / "plantillas")
    yield app, entrar(app), con, tmp_path
    con.close()


def _token(c):
    return re.search(r'name="_token" value="([^"]+)"', c.get("/", headers=HOST).get_data(as_text=True)).group(1)


def test_abrir_documento_solo_si_es_seguro(web, monkeypatch):
    _, c, con, tmp_path = web
    abiertos = []
    monkeypatch.setattr(os, "startfile", lambda ruta: abiertos.append(ruta), raising=False)
    id_e, codigo = con.execute("SELECT id, codigo FROM expedientes WHERE codigo = 'E26_001'").fetchone()
    carpeta = tmp_path / "docs" / codigo
    carpeta.mkdir(parents=True)
    (carpeta / "hoja.docx").write_bytes(b"x")
    (tmp_path / "docs" / "fuera.docx").write_bytes(b"x")
    (carpeta / "virus.exe").write_bytes(b"x")

    def documento(archivo):
        id_d = nuevo_id()
        con.execute("INSERT INTO documentos (id, expediente_id, plantilla, archivo, generado) VALUES (?,?,?,?,?)",
                    (id_d, id_e, "prueba", archivo, ahora()))
        return id_d

    token = _token(c)
    for malo in ["..\\fuera.docx", "../fuera.docx", str(tmp_path / "docs" / "fuera.docx"), "virus.exe"]:
        c.post(f"/documentos/{documento(malo)}/abrir", headers=HOST, data={"_token": token})
    assert abiertos == []
    c.post(f"/documentos/{documento('hoja.docx')}/abrir", headers=HOST, data={"_token": token})
    assert [os.fspath(a) for a in abiertos] == [os.fspath((carpeta / "hoja.docx").resolve())]

    # Un código de expediente manipulado (llegado de otro equipo) tampoco saca la carpeta de su sitio.
    con.execute("UPDATE expedientes SET codigo = '..\\..' WHERE id = ?", (id_e,))
    c.post(f"/documentos/{documento('hoja.docx')}/abrir", headers=HOST, data={"_token": token})
    assert len(abiertos) == 1


def test_archivos_de_la_bandeja(web):
    _, c, con, tmp_path = web
    raiz = tmp_path / "recibidos"
    xml = (b'<?xml version="1.0"?><html xmlns="http://www.w3.org/1999/xhtml">'
           b'<script>alert(1)</script></html>')
    id_xml = rec.anadir(con, raiz, "factura.xml", xml)
    id_pdf = rec.anadir(con, raiz, "factura.pdf", b"%PDF-1.4 prueba")
    r = c.get(f"/recibidos/{id_xml}/archivo", headers=HOST)
    assert r.status_code == 200 and r.headers["Content-Disposition"].startswith("attachment")
    assert "sandbox" in r.headers.get_all("Content-Security-Policy")
    r = c.get(f"/recibidos/{id_pdf}/archivo", headers=HOST)
    assert r.status_code == 200 and r.headers["Content-Disposition"].startswith("inline")
    assert r.mimetype == "application/pdf" and "sandbox" in r.headers.get_all("Content-Security-Policy")
    # El visor de la propia aplicación puede enseñarlo en un marco; nadie más.
    assert "frame-ancestors 'self'" in ";".join(r.headers.get_all("Content-Security-Policy"))
    # Una ruta manipulada en la base no sirve nada de fuera.
    con.execute("UPDATE documentos_recibidos SET ruta = '../datos/demo.cgdb' WHERE id = ?", (id_pdf,))
    assert c.get(f"/recibidos/{id_pdf}/archivo", headers=HOST).status_code == 404


def test_extracto_no_sale_de_su_carpeta(tmp_path):
    with pytest.raises(DatoInvalido):
        bancos._archivar(tmp_path, "..\\..\\fuera", "extracto.n43", b"datos")
    assert bancos._archivar(tmp_path, "banco", "extracto.n43", b"datos").startswith("Extractos/banco/")
