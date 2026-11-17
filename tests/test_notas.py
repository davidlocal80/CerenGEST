"""Bloc de notas del expediente (P4, tarea 2)."""

import io
import re

import pytest

from cerengest import expedientes as exp
from cerengest import notas
from cerengest.terceros import DatoInvalido

H = {"Host": "127.0.0.1"}
PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 20


def test_crear_corregir_y_anular(con, tmp_path):
    e = exp.crear_expediente(con, "E26_001", "Vivienda")
    carpeta = tmp_path / "E26_001"
    id_n = notas.crear(con, e, fecha="2026-11-17", clase="reunion", texto="Cambios en cocina",
                       adjuntos=[("foto.JPG", PNG), ("acta.pdf", b"%PDF-1.4")], carpeta_expediente=carpeta)
    (n,) = notas.lista(con, e)
    assert [a["archivo"] for a in n["adjuntos"]] == ["20261117_E26_001_nota_01.jpg", "20261117_E26_001_nota_01.pdf"]
    assert (carpeta / "Notas" / "20261117_E26_001_nota_01.jpg").read_bytes() == PNG
    notas.corregir(con, id_n, texto="Cambios en cocina y baño", adjuntos=[("audio.m4a", b"audio")],
                   carpeta_expediente=carpeta)
    (n,) = notas.lista(con, e)
    assert n["texto"] == "Cambios en cocina y baño" and n["adjuntos"][2]["clase"] == "audio"
    notas.anular(con, id_n)
    assert notas.lista(con, e)[0]["anulada"] == 1 and not notas.lista(con, e, con_anuladas=False)
    with pytest.raises(DatoInvalido):
        notas.corregir(con, id_n, texto="no")                        # anulada: no se corrige
    notas.anular(con, id_n, False)
    assert notas.lista(con, e, con_anuladas=False)


def test_errores_y_nada_a_medias(con, tmp_path):
    e = exp.crear_expediente(con, "E26_002", "Otro")
    carpeta = tmp_path / "E26_002"
    with pytest.raises(DatoInvalido) as err:
        notas.crear(con, e, texto="")
    assert err.value.campo == "texto"
    with pytest.raises(DatoInvalido):
        notas.crear(con, e, clase="fiesta", texto="x")
    with pytest.raises(DatoInvalido) as err:
        notas.crear(con, e, texto="x", adjuntos=[("bien.png", PNG), ("malo.exe", b"MZ")], carpeta_expediente=carpeta)
    assert err.value.campo == "adjuntos"
    assert not notas.lista(con, e) and not list((carpeta / "Notas").glob("*"))   # ni la nota ni el primer archivo
    with pytest.raises(DatoInvalido):
        notas.crear(con, e, texto="x", adjuntos=[("a.png", PNG)], carpeta_expediente=None)


def test_notas_en_el_expediente(tmp_path, copia_demo, entrar):
    from cerengest.web import crear_app

    con, rec = copia_demo(tmp_path / "datos")
    c = entrar(crear_app(con, rec, carpeta_documentos=tmp_path / "docs"))
    e = con.execute("SELECT id FROM expedientes WHERE codigo = 'E26_001'").fetchone()[0]
    html = c.get(f"/expedientes/{e}", headers=H).get_data(as_text=True)
    assert "Añadir una nota" in html
    token = re.search(r'name="_token" value="([^"]+)"', html)[1]
    r = c.post(f"/expedientes/{e}/notas", headers=H, content_type="multipart/form-data",
               data={"_token": token, "fecha": "2026-11-17", "clase": "visita", "texto": "Replanteo",
                     "adjuntos": [(io.BytesIO(PNG), "replanteo.png"), (io.BytesIO(b"ogg"), "nota.ogg")]})
    assert r.status_code == 302
    (n,) = notas.lista(con, e)
    html = c.get(f"/expedientes/{e}", headers=H).get_data(as_text=True)
    assert "Replanteo" in html and "<audio controls" in html
    a = n["adjuntos"][0]
    r = c.get(f"/notas/adjunto/{a['id']}", headers=H)
    assert r.status_code == 200 and r.data == PNG and r.headers["Content-Security-Policy"] == "sandbox"
    c.post(f"/notas/{n['id']}", headers=H, data={"_token": token, "accion": "anular"})
    assert notas.lista(con, e)[0]["anulada"] == 1
    assert c.get("/notas/adjunto/no-existe", headers=H).status_code == 404
