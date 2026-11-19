"""Fotos de obra al expediente (P8, tarea 3)."""

import io
import os
import re
from datetime import datetime

import pytest
from PIL import Image

from cerengest import expedientes as exp
from cerengest import fotos
from cerengest.terceros import DatoInvalido

H = {"Host": "127.0.0.1"}


def jpg(fecha: str | None = None) -> bytes:
    """Un JPEG pequeño, con la fecha de la foto en el EXIF si se da (AAAA:MM:DD HH:MM:SS)."""
    img = Image.new("RGB", (4, 4), "white")
    exif = Image.Exif()
    if fecha:
        exif.get_ifd(0x8769)[36867] = fecha
    salida = io.BytesIO()
    img.save(salida, "JPEG", exif=exif)
    return salida.getvalue()


@pytest.fixture
def base(con, tmp_path):
    e = exp.crear_expediente(con, "E26_031", "Casa", categoria="EDIFICACION")
    entrada = tmp_path / "recibidos" / "Entrada" / "Fotos"
    entrada.mkdir(parents=True)
    expedientes = tmp_path / "1_ACTIVIDAD"
    expedientes.mkdir()
    return con, e, tmp_path / "recibidos", expedientes, entrada


def test_fecha_de_la_foto_del_nombre_o_del_archivo(tmp_path):
    a = tmp_path / "foto.jpg"
    a.write_bytes(jpg("2026:03:23 12:45:40"))
    assert fotos.fecha_de(a) == ("2026-03-23", "foto")
    b = tmp_path / "PXL_20260109_102151557.jpg"
    b.write_bytes(jpg())
    assert fotos.fecha_de(b) == ("2026-01-09", "nombre")
    c = tmp_path / "IMG-20261116-WA0006.jpg"
    c.write_bytes(b"no es una imagen")
    assert fotos.fecha_de(c) == ("2026-11-16", "nombre")
    d = tmp_path / "1794824064187.jpg"
    d.write_bytes(jpg())
    t = datetime(2026, 5, 2, 10, 0).timestamp()
    os.utime(d, (t, t))
    assert fotos.fecha_de(d) == ("2026-05-02", "archivo")


def test_recoger_a_la_carpeta_de_fotos_de_su_categoria(base):
    con, e, rec, expedientes, entrada = base
    (entrada / "a.jpg").write_bytes(jpg("2026:03:23 12:45:40"))
    (entrada / "b.JPEG").write_bytes(jpg("2026:03:23 12:46:00"))
    (entrada / "c.png").write_bytes(b"\x89PNG")             # sin EXIF: fecha del archivo
    (entrada / "nota.txt").write_text("x")
    assert [p["nombre"] for p in fotos.pendientes(rec)] == ["a.jpg", "b.JPEG", "c.png"]
    res = fotos.recoger(con, e, expedientes, rec, ["a.jpg", "b.JPEG", "no_esta.jpg", "../fuera.jpg"])
    dia = expedientes / "E26_031" / "05_OBRA" / "02_FOTOS" / "2026-03-23"
    assert res["movidas"] == ["20260323_E26_031_01.jpg", "20260323_E26_031_02.jpg"]
    assert (dia / "20260323_E26_031_02.jpg").exists() and not (entrada / "a.jpg").exists()
    assert len(res["fallos"]) == 2 and (entrada / "c.png").exists() and (entrada / "nota.txt").exists()
    # La numeración sigue la que haya en la carpeta.
    (entrada / "d.jpg").write_bytes(jpg("2026:03:23 18:00:00"))
    assert fotos.recoger(con, e, expedientes, rec, ["d.jpg"])["movidas"] == ["20260323_E26_031_03.jpg"]
    with pytest.raises(DatoInvalido, match="ninguna foto"):
        fotos.recoger(con, e, expedientes, rec, [])


def test_subir_una_foto(base):
    con, e, _, expedientes, _ = base
    ruta = fotos.guardar(con, e, expedientes, "IMG_1.HEIC", b"heic", fecha="2026-11-19")
    assert ruta.name == "20261119_E26_031_01.heic"
    ruta = fotos.guardar(con, e, expedientes, "x.jpg", jpg("2026:01:02 08:00:00"))
    assert ruta.parent.name == "2026-01-02"
    with pytest.raises(DatoInvalido, match="no es una foto"):
        fotos.guardar(con, e, expedientes, "x.pdf", b"%PDF")
    with pytest.raises(DatoInvalido, match="Elige el expediente"):
        fotos.guardar(con, "", expedientes, "x.jpg", b"x", fecha="2026-01-01")


def test_propuesta_por_visita(base):
    from cerengest import notas

    con, e, *_ = base
    otro = exp.crear_expediente(con, "E26_032", "Otra")
    assert fotos.propuesta(con, ["2026-03-23"]) is None
    exp.cambiar_visita(con, e, "2026-03-23")
    assert fotos.propuesta(con, ["2026-03-23", "2026-03-23"]) == e
    assert fotos.propuesta(con, ["2026-03-23", "2026-03-24"]) is None       # días distintos: no se propone
    assert fotos.propuesta(con, ["2026-03-23"], visibles={otro}) is None   # no lo ve
    notas.crear(con, otro, fecha="2026-04-01", clase="visita", texto="Replanteo")
    assert fotos.propuesta(con, ["2026-04-01"]) == otro
    notas.crear(con, e, fecha="2026-04-01", clase="visita", texto="Otra visita")
    assert fotos.propuesta(con, ["2026-04-01"]) is None                     # dos visitas ese día: elige tú


def _token(html):
    return re.search(r'name="_token" value="([^"]+)"', html).group(1)


def test_pantalla(tmp_path, copia_demo, entrar):
    from cerengest.web import crear_app

    con, rec = copia_demo(tmp_path / "e")
    expedientes = tmp_path / "1_ACTIVIDAD"
    expedientes.mkdir()
    entrada = tmp_path / "recibidos" / "Entrada" / "Fotos"
    entrada.mkdir(parents=True)
    (entrada / "PXL_20260109_1.jpg").write_bytes(jpg())
    c = entrar(crear_app(con, rec, carpeta_documentos=expedientes, carpeta_recibidos=tmp_path / "recibidos"))
    html = c.get("/fotos", headers=H).get_data(as_text=True)
    assert "PXL_20260109_1.jpg" in html and "09/01/2026" in html
    (id_e, codigo) = con.execute("SELECT id, codigo FROM expedientes ORDER BY codigo LIMIT 1").fetchone()
    r = c.post("/fotos/recoger", data={"_token": _token(html), "expediente": id_e, "foto": "PXL_20260109_1.jpg"},
               headers=H)
    assert r.status_code == 302 and not list(entrada.iterdir())
    assert list(expedientes.rglob(f"20260109_{codigo}_01.jpg"))
    r = c.post("/fotos/subir", data={"_token": _token(html), "expediente": id_e,
                                     "fotos": (io.BytesIO(jpg("2026:02:03 10:00:00")), "movil.jpg")},
               headers=H, content_type="multipart/form-data")
    assert r.status_code == 302 and list(expedientes.rglob(f"20260203_{codigo}_01.jpg"))
