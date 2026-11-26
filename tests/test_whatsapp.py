"""Chats de WhatsApp exportados al expediente (P8, añadido por David). Chats inventados."""

import io
import re
import zipfile

import pytest

from cerengest import expedientes as exp
from cerengest import terceros as ter
from cerengest import whatsapp
from cerengest.terceros import DatoInvalido

H = {"Host": "127.0.0.1"}

ANDROID = """19/11/26, 9:58 - Los mensajes y las llamadas están cifrados de extremo a extremo.
19/11/26, 10:30 - +34 600 11 22 33: Hola, ¿cómo va el proyecto?
Segunda línea del mismo mensaje
19/11/26, 10:31 - David: Bien, te mando los planos el lunes
19/11/26, 10:35 - +34 600 11 22 33: IMG-20261119-WA0001.jpg (archivo adjunto)
19/11/26, 10:36 - +34 600 11 22 33: presupuesto-cocina.pdf (archivo adjunto)
19/11/26, 10:37 - +34 600 11 22 33: virus.exe (archivo adjunto)
"""

IPHONE = """[19/11/26, 10:30:15] Lucía Prueba: Hola
[20/11/26, 8:05:00] Lucía Prueba: ‎<adjunto: 00000012-PHOTO-2026-11-20-08-05-00.jpg>
[20/11/26, 8:06:00 p. m.] David: Recibido
"""


def _zip(nombre_txt, texto, archivos=None):
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        z.writestr(nombre_txt, texto)
        for n, c in (archivos or {}).items():
            z.writestr(n, c)
    return b.getvalue()


def test_leer_android_e_iphone():
    lineas = whatsapp.leer_texto(ANDROID)
    assert [li.momento for li in lineas][:3] == ["2026-11-19 09:58", "2026-11-19 10:30", "2026-11-19 10:31"]
    assert lineas[0].autor == "" and lineas[1].autor == "+34 600 11 22 33"
    assert lineas[1].texto == "Hola, ¿cómo va el proyecto?\nSegunda línea del mismo mensaje"
    assert lineas[3].adjunto == "IMG-20261119-WA0001.jpg"
    ios = whatsapp.leer_texto(IPHONE)
    assert ios[1].adjunto == "00000012-PHOTO-2026-11-20-08-05-00.jpg" and ios[2].momento == "2026-11-20 20:06"


def test_leer_zip_con_archivos_y_lista_cerrada():
    contenido = _zip("Chat de WhatsApp con +34 600 11 22 33.txt", ANDROID,
                     {"IMG-20261119-WA0001.jpg": b"jpg", "presupuesto-cocina.pdf": b"%PDF", "virus.exe": b"MZ"})
    e = whatsapp.leer("WhatsApp Chat - +34 600 11 22 33.zip", contenido)
    assert e.nombre_chat == "+34 600 11 22 33" and len(e.lineas) == 6
    assert set(e.archivos) == {"IMG-20261119-WA0001.jpg", "presupuesto-cocina.pdf"} and e.no_guardados == ["virus.exe"]
    assert whatsapp.leer("Chat de WhatsApp con Lucía Prueba (1).txt", IPHONE.encode()).nombre_chat == "Lucía Prueba"
    with pytest.raises(DatoInvalido, match="no es un .zip"):
        whatsapp.leer("x.zip", b"no")
    with pytest.raises(DatoInvalido, match="no es una exportación"):
        whatsapp.leer("x.pdf", b"x")
    with pytest.raises(DatoInvalido, match="no está el texto"):
        whatsapp.leer("x.zip", _zip("foto.jpg", "x"))


@pytest.fixture
def base(con, tmp_path):
    cli = ter.crear_tercero(con, nombre="Lucía Prueba", telefono="600112233", es_cliente=1)
    e = exp.crear_expediente(con, "E26_031", "Casa", cliente_id=cli, estado="encargo", categoria="EDIFICACION")
    otro = exp.crear_expediente(con, "E26_032", "Otra", estado="encargo")
    carpeta = tmp_path / "1_ACTIVIDAD"
    carpeta.mkdir()
    return con, e, otro, carpeta


def test_reconocer_por_telefono_o_nombre(base):
    con, e, otro, _ = base
    r = whatsapp.reconocer(con, whatsapp.leer("Chat de WhatsApp con +34 600 11 22 33.txt", ANDROID.encode()))
    assert r["propuesto"] == e and r["contactos"][0]["nombre"] == "Lucía Prueba" and r["mensajes"] == 6
    r = whatsapp.reconocer(con, whatsapp.leer("Chat de WhatsApp con Lucia prueba.txt", IPHONE.encode()))
    assert r["propuesto"] == e
    assert whatsapp.reconocer(con, whatsapp.leer("Chat de WhatsApp con Lucía Prueba.txt", IPHONE.encode()),
                              visibles={otro})["propuesto"] is None
    r = whatsapp.reconocer(con, whatsapp.leer("Chat de WhatsApp con Desconocido.txt", b"19/11/26, 10:00 - X: hola"))
    assert r["propuesto"] is None and not r["contactos"]


def test_archivar_y_volver_a_importar_solo_lo_nuevo(base):
    con, e, _, carpeta = base
    contenido = _zip("Chat de WhatsApp con +34 600 11 22 33.txt", ANDROID,
                     {"IMG-20261119-WA0001.jpg": b"jpg", "presupuesto-cocina.pdf": b"%PDF"})
    res = whatsapp.archivar(con, whatsapp.leer("x.zip", contenido), e, carpeta)
    assert (res["nuevos"], res["repetidos"], res["fotos"], res["archivos"]) == (6, 0, 1, 1)
    chat = carpeta / "E26_031" / "Correos" / "WhatsApp" / "+34 600 11 22 33" / "chat.txt"
    texto = chat.read_text(encoding="utf-8")
    assert "2026-11-19 10:30 · +34 600 11 22 33: Hola, ¿cómo va el proyecto?\nSegunda línea" in texto
    assert "[guardado como 20261119_E26_031_01.jpg (en la carpeta de fotos)]" in texto
    assert (carpeta / "E26_031" / "05_OBRA" / "02_FOTOS" / "2026-11-19" / "20261119_E26_031_01.jpg").exists()
    assert (chat.parent / "presupuesto-cocina.pdf").read_bytes() == b"%PDF"
    # Exportación posterior del mismo chat: los seis de antes y dos nuevos (uno anterior en el tiempo).
    despues = ANDROID + "21/11/26, 12:00 - David: ¿Lo has visto?\n"
    despues = "18/11/26, 18:00 - David: Te llamo mañana\n" + despues
    res = whatsapp.archivar(con, whatsapp.leer("x.zip", _zip("Chat de WhatsApp con +34 600 11 22 33.txt", despues,
                                                             {"IMG-20261119-WA0001.jpg": b"jpg"})), e, carpeta)
    assert (res["nuevos"], res["repetidos"], res["fotos"]) == (2, 6, 0)
    lineas = [li for li in chat.read_text(encoding="utf-8").split("\n") if re.match(r"\d{4}-", li)]
    assert len(lineas) == 8 and lineas[0].startswith("2026-11-18 18:00") and lineas[-1].startswith("2026-11-21")
    (fila,) = whatsapp.de_expediente(con, e)
    assert (fila["mensajes"], fila["primero"], fila["ultimo"]) == (8, "2026-11-18 18:00", "2026-11-21 12:00")
    # Una tercera vez igual: nada nuevo.
    nombre = "Chat de WhatsApp con +34 600 11 22 33.txt"
    assert whatsapp.archivar(con, whatsapp.leer(nombre, despues.encode()), e, carpeta)["nuevos"] == 0


def test_archivar_errores(base):
    con, e, _, carpeta = base
    with pytest.raises(DatoInvalido, match="ningún mensaje"):
        whatsapp.archivar(con, whatsapp.leer("x.txt", b"hola"), e, carpeta)
    with pytest.raises(DatoInvalido, match="Elige el cliente o proveedor"):
        whatsapp.archivar(con, whatsapp.leer("x.txt", ANDROID.encode()), "", carpeta)


def test_migracion_m55(tmp_path, monkeypatch):
    from cerengest import entidad, esquema

    monkeypatch.setattr(esquema, "VERSION_ACTUAL", 54)
    con, _ = entidad.crear_entidad(tmp_path, "m55", "M55", "comunidad_bienes")
    monkeypatch.setattr(esquema, "VERSION_ACTUAL", len(esquema.MIGRACIONES))
    esquema.migrar(con)
    assert con.execute("SELECT count(*) FROM whatsapp_chats").fetchone()[0] == 0
    con.close()


def _token(html):
    return re.search(r'name="_token" value="([^"]+)"', html).group(1)


def test_pantalla_entrada_y_subida(tmp_path, copia_demo, entrar):
    from cerengest.web import crear_app

    con, rec = copia_demo(tmp_path / "e")
    carpeta = tmp_path / "1_ACTIVIDAD"
    carpeta.mkdir()
    entrada = tmp_path / "recibidos" / "Entrada" / "WhatsApp"
    entrada.mkdir(parents=True)
    e = con.execute("SELECT id, codigo, cliente_id FROM expedientes WHERE cliente_id IS NOT NULL"
                    " AND estado = 'encargo' LIMIT 1").fetchone()
    con.execute("UPDATE terceros SET telefono = '+34 699 000 111' WHERE id = ?", (e["cliente_id"],))
    (entrada / "Chat de WhatsApp con +34 699 000 111.txt").write_text(
        "19/11/26, 10:30 - +34 699 000 111: Hola\n", encoding="utf-8")
    (entrada / "roto.zip").write_bytes(b"no")
    c = entrar(crear_app(con, rec, carpeta_documentos=carpeta, carpeta_recibidos=tmp_path / "recibidos"))
    html = c.get("/whatsapp", headers=H).get_data(as_text=True)
    assert "+34 699 000 111" in html and "no es un .zip" in html
    r = c.post("/whatsapp/archivar", data={"_token": _token(html), "expediente": e["id"],
                                           "archivo": "Chat de WhatsApp con +34 699 000 111.txt"}, headers=H)
    assert r.status_code == 302
    assert (entrada / "Importados" / "Chat de WhatsApp con +34 699 000 111.txt").exists()
    assert whatsapp.de_expediente(con, e["id"])[0]["mensajes"] == 1
    r = c.post("/whatsapp/subir", data={"_token": _token(html), "expediente": e["id"],
                                        "exportacion": (io.BytesIO(IPHONE.encode()), "Chat de WhatsApp con Otra.txt")},
               headers=H, content_type="multipart/form-data")
    assert r.status_code == 302 and len(whatsapp.de_expediente(con, e["id"])) == 2
    html = c.get(f"/expedientes/{e['id']}", headers=H).get_data(as_text=True)
    assert "Chats de WhatsApp (2)" in html
