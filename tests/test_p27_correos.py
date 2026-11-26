"""P27: correos y chats con el cliente o el proveedor (y, si se elige, con su expediente), sin correo basura.

Outlook no se abre nunca: `conftest._sin_outlook` lo da por no instalado y aquí se sustituyen sus funciones con una
bandeja de demostración de mensajes inventados.
"""

import io
import re

import pytest

from cerengest import correo, outlook, whatsapp
from cerengest import expedientes as exp
from cerengest import terceros as ter
from cerengest import usuarios as us
from cerengest.correo import Mensaje
from cerengest.terceros import DatoInvalido

H = {"Host": "127.0.0.1"}
PROPIA = "estudio@ceren-inventado.es"


@pytest.fixture
def base(con, tmp_path):
    cli = ter.crear_tercero(con, nombre="Lucía Prueba", email="lucia@ejemplo-cliente.es", es_cliente=1)
    prov = ter.crear_tercero(con, nombre="Suministros Inventados SL", email="facturas@suministros-inventados.com",
                             telefono="600112233", es_proveedor=1)
    e1 = exp.crear_expediente(con, "E26_031", "Casa", cliente_id=cli, estado="encargo")
    e2 = exp.crear_expediente(con, "E26_040", "Otro", estado="encargo")
    con.execute("INSERT INTO expediente_contactos (id, expediente_id, papel, nombre, email) VALUES ('c1', ?, 'otro', 'Técnico municipal',"
                " 'tecnico@ayto-inventado.es')", (e2,))
    con.execute("INSERT INTO metadatos (clave, valor) VALUES ('email', ?)"
                " ON CONFLICT(clave) DO UPDATE SET valor = excluded.valor", (PROPIA,))
    carpeta = tmp_path / "1_ACTIVIDAD"
    carpeta.mkdir()
    return con, {"cli": cli, "prov": prov, "e1": e1, "e2": e2}, carpeta


def _m(n, **kw):
    datos = dict(id_outlook=f"<{n}@x>", fecha="2026-11-19T10:30", de_nombre="Lucía",
                 de_direccion="lucia@ejemplo-cliente.es", para=PROPIA, asunto="Planos", cuerpo="Hola", adjuntos=[],
                 cabeceras="", carpeta="entrada", entry_id=f"E{n}")
    datos.update(kw)
    return Mensaje(**datos)


def bandeja_de_demostracion() -> list[Mensaje]:
    """Lo que llega a una bandeja normal: clientes, proveedores, un contacto de un expediente, lo enviado y basura."""
    return [
        _m(1, asunto="Dudas de la cocina"),                                                   # cliente
        _m(2, de_nombre="Suministros", de_direccion="facturas@suministros-inventados.com", asunto="Factura 12",
           adjuntos=["fra12.pdf"]),                                                           # proveedor
        _m(3, de_nombre="Técnico", de_direccion="tecnico@ayto-inventado.es", asunto="Requerimiento"),   # contacto
        _m(4, carpeta="enviados", de_direccion=PROPIA, para="Lucía",
           para_direcciones=["lucia@ejemplo-cliente.es"], asunto="Planos E26_031"),           # enviado a un cliente
        _m(5, de_nombre="Ofertas", de_direccion="ofertas@tienda-cualquiera.com", asunto="¡50 % de descuento!"),
        _m(6, de_nombre="Suministros", de_direccion="facturas@suministros-inventad0s.com",
           asunto="Cambio de cuenta bancaria"),                                               # suplantación
        _m(7, de_nombre="Boletín", de_direccion="noticias@colegio-inventado.es", asunto="Boletín de noviembre"),
        _m(8, carpeta="enviados", de_direccion=PROPIA, para="desconocido@sitio.es", asunto="Una consulta"),
    ]


def _guardar(destino, adjuntos):
    (destino / "mensaje.msg").write_bytes(b"MSG")
    for a in adjuntos:
        (destino / a).write_bytes(b"%PDF-1.4 " + a.encode())
    return list(adjuntos)


# --- Qué correos salen ------------------------------------------------------------------------------------------------

def test_de_la_bandeja_de_demostracion_no_sale_ningun_desconocido(base):
    con, t, _ = base
    filas, fuera = correo.de_conocidos(con, bandeja_de_demostracion())
    assert [m.id_outlook for m, _ in filas] == ["<1@x>", "<2@x>", "<3@x>", "<4@x>"]
    assert fuera == {"fuera": 4, "parecidos": 1}
    terceros = {m.id_outlook: a["tercero"] for m, a in filas}
    assert terceros == {"<1@x>": t["cli"], "<2@x>": t["prov"], "<3@x>": None, "<4@x>": t["cli"]}
    # El contacto de un expediente propone su expediente; sin cliente en él, no hay cliente propuesto.
    a3 = next(a for m, a in filas if m.id_outlook == "<3@x>")
    assert a3["propuesto"] == t["e2"] and a3["contacto"]["nombre"] == "Técnico municipal"


def test_un_desconocido_no_se_archiva(base):
    con, t, carpeta = base
    for m in bandeja_de_demostracion()[4:]:
        with pytest.raises(DatoInvalido, match="dirección desconocida"):
            correo.archivar(con, m, t["e1"], carpeta, _guardar, t["cli"])
    assert con.execute("SELECT count(*) FROM correos").fetchone()[0] == 0
    assert not list(carpeta.iterdir())


def test_las_defensas_de_p8_siguen_con_un_conocido(base):
    """Una dirección conocida con la firma del servidor que falla, o con un nombre engañoso, sale con su aviso."""
    con, _, _ = base
    cab = "Authentication-Results: mx.ejemplo.es; spf=fail smtp.mailfrom=ejemplo-cliente.es; dkim=fail\r\n"
    a = correo.analizar(con, _m(1, cabeceras=cab))
    assert a["conocido"] and a["peligro"] and "SPF, DKIM" in a["avisos"][0]
    a = correo.analizar(con, _m(1, de_nombre="jefe@ceren-inventado.es"))
    assert a["conocido"] and a["peligro"]
    a = correo.analizar(con, _m(1, adjuntos=["factura.pdf.exe"]))
    assert a["conocido"] and not a["adjuntos"][0]["se_guarda"]


# --- Dónde se archiva ---------------------------------------------------------------------------------------------------

def test_archivado_solo_en_el_cliente(base):
    con, t, carpeta = base
    id_c = correo.archivar(con, _m(1, asunto="RE: Dudas de la cocina", adjuntos=["boceto.pdf"]), None, carpeta,
                           _guardar, t["cli"])
    destino = carpeta / "_Clientes y proveedores" / "Lucía Prueba" / "Correos" / "20261119_Dudas_de_la_cocina"
    assert (destino / "mensaje.msg").exists() and (destino / "boceto.pdf").exists()
    (c,) = correo.de_tercero(con, t["cli"])
    assert c["id"] == id_c and c["expediente_id"] is None and c["carpeta"] == "Lucía Prueba/Correos/20261119_Dudas_de_la_cocina"
    assert not correo.de_expediente(con, t["e1"])
    assert correo.ruta_adjunto(con, id_c, "boceto.pdf", carpeta) == (destino / "boceto.pdf").resolve()
    with pytest.raises(DatoInvalido, match="ya está archivado en Lucía Prueba"):
        correo.archivar(con, _m(1), t["e1"], carpeta, _guardar, t["cli"])
    # Si el cliente cambia de nombre, lo archivado sigue donde estaba.
    con.execute("UPDATE terceros SET nombre = 'Lucía Prueba Otra' WHERE id = ?", (t["cli"],))
    assert correo.ruta_adjunto(con, id_c, "boceto.pdf", carpeta).exists()


def test_archivado_en_cliente_y_expediente(base):
    con, t, carpeta = base
    # Sin elegir cliente, el del expediente; los archivos, en la carpeta del expediente como siempre.
    id_c = correo.archivar(con, _m(1, adjuntos=["plano.pdf"]), t["e1"], carpeta, _guardar)
    assert (carpeta / "E26_031" / "Correos" / "20261119_Planos" / "plano.pdf").exists()
    fila = con.execute("SELECT tercero_id, expediente_id FROM correos WHERE id = ?", (id_c,)).fetchone()
    assert tuple(fila) == (t["cli"], t["e1"])
    assert [c["id"] for c in correo.de_tercero(con, t["cli"])] == [id_c] and correo.de_tercero(con, t["cli"])[0]["expediente"] == "E26_031"
    assert [c["id"] for c in correo.de_expediente(con, t["e1"])] == [id_c]
    # El proveedor de una obra, en el proveedor y en el expediente del cliente.
    id_p = correo.archivar(con, _m(2, de_direccion="facturas@suministros-inventados.com", asunto="Oferta E26_031"),
                           t["e1"], carpeta, _guardar, t["prov"])
    assert correo.de_tercero(con, t["prov"])[0]["id"] == id_p and len(correo.de_expediente(con, t["e1"])) == 2


def test_quien_solo_ve_lo_asignado_archiva_en_un_expediente(base):
    con, t, carpeta = base
    us.crear(con, "colab", "Colaborador", "colaborador", alcance="asignados")
    us.asignar_expediente(con, "colab", t["e1"])
    with pytest.raises(DatoInvalido, match="Elige uno de tus expedientes"):
        correo.archivar(con, _m(1), None, carpeta, _guardar, t["cli"], "colab")
    correo.archivar(con, _m(1), t["e1"], carpeta, _guardar, t["cli"], "colab")
    correo.archivar(con, _m(2, de_direccion="facturas@suministros-inventados.com"), None, carpeta, _guardar, t["prov"])
    # En la ficha del proveedor no ve lo que no es de sus expedientes.
    assert correo.de_tercero(con, t["prov"], "colab") == [] and len(correo.de_tercero(con, t["prov"])) == 1


def test_chat_en_un_proveedor(base):
    con, t, carpeta = base
    texto = ("19/11/26, 10:30 - +34 600 11 22 33: Os paso la oferta\n"
             "19/11/26, 10:31 - +34 600 11 22 33: IMG-20261119-WA0001.jpg (archivo adjunto)\n")
    b = io.BytesIO()
    import zipfile

    with zipfile.ZipFile(b, "w") as z:
        z.writestr("Chat de WhatsApp con +34 600 11 22 33.txt", texto)
        z.writestr("IMG-20261119-WA0001.jpg", b"jpg")
    exportacion = whatsapp.leer("x.zip", b.getvalue())
    r = whatsapp.reconocer(con, exportacion)
    assert r["tercero"] == t["prov"] and r["propuesto"] is None
    res = whatsapp.archivar(con, exportacion, None, carpeta, t["prov"])
    chat = carpeta / "_Clientes y proveedores" / "Suministros Inventados SL" / "Correos" / "WhatsApp" / "+34 600 11 22 33"
    assert res["nuevos"] == 2 and (chat / "chat.txt").exists() and (chat / "IMG-20261119-WA0001.jpg").exists()
    (w,) = whatsapp.de_tercero(con, t["prov"])
    assert w["expediente_id"] is None and w["mensajes"] == 2
    # Otra exportación del mismo chat: solo lo nuevo, en la misma fila.
    whatsapp.archivar(con, whatsapp.leer("Chat de WhatsApp con +34 600 11 22 33.txt",
                                         (texto + "20/11/26, 9:00 - David: Gracias\n").encode()), None, carpeta, t["prov"])
    (w,) = whatsapp.de_tercero(con, t["prov"])
    assert w["mensajes"] == 3
    # Con expediente: en el expediente, con el cliente del expediente si no se elige otro.
    whatsapp.archivar(con, whatsapp.leer("Chat de WhatsApp con Lucía Prueba.txt", b"19/11/26, 10:00 - Lucia: hola"),
                      t["e1"], carpeta)
    assert whatsapp.de_tercero(con, t["cli"])[0]["expediente"] == "E26_031"


# --- Migración -------------------------------------------------------------------------------------------------------

def test_migracion_m86_lo_archivado_toma_el_cliente_de_su_expediente(tmp_path, monkeypatch):
    from cerengest import entidad, esquema

    monkeypatch.setattr(esquema, "VERSION_ACTUAL", 85)
    con, _ = entidad.crear_entidad(tmp_path, "m86", "M86", "comunidad_bienes")
    cli = ter.crear_tercero(con, nombre="Cliente M86", es_cliente=1)
    e1 = exp.crear_expediente(con, "E26_001", "Con cliente", cliente_id=cli, estado="encargo")
    e2 = exp.crear_expediente(con, "E26_002", "Sin cliente", estado="encargo")
    for i, e in (("c1", e1), ("c2", e2)):
        con.execute("INSERT INTO correos (id, expediente_id, fecha, carpeta, id_outlook, creado) VALUES"
                    " (?, ?, '2026-11-01T10:00', '20261101_x', ?, '2026-11-01')", (i, e, f"<{i}>"))
        con.execute("INSERT INTO whatsapp_chats (id, expediente_id, nombre, carpeta, importado) VALUES"
                    " (?, ?, 'Chat', 'Correos/WhatsApp/Chat', '2026-11-01')", (f"w{i}", e))
    monkeypatch.setattr(esquema, "VERSION_ACTUAL", len(esquema.MIGRACIONES))
    esquema.migrar(con)
    assert esquema.version(con) >= 86
    filas = {f["id"]: tuple(f)[1:] for f in con.execute(
        "SELECT id, tercero_id, expediente_id, carpeta FROM correos ORDER BY id")}
    assert filas == {"c1": (cli, e1, "20261101_x"), "c2": (None, e2, "20261101_x")}
    chats = {f["id"]: tuple(f)[1:] for f in con.execute("SELECT id, tercero_id, expediente_id, carpeta FROM whatsapp_chats")}
    assert chats == {"wc1": (cli, e1, "Correos/WhatsApp/Chat"), "wc2": (None, e2, "Correos/WhatsApp/Chat")}
    # Sin cliente ni expediente no se admite.
    import sqlcipher3

    with pytest.raises(sqlcipher3.IntegrityError):
        con.execute("INSERT INTO correos (id, fecha, carpeta, id_outlook, creado) VALUES ('c3', 'x', 'y', 'z', 'w')")
    con.close()


def test_correos_y_chats_sin_expediente_no_llegan_a_un_equipo_limitado():
    from cerengest import sync_accesos, sync_mapa

    assert sync_mapa.MAPA["correos"].opcional and sync_mapa.MAPA["whatsapp_chats"].opcional
    assert "documentos" in sync_accesos.SOLO_POR_EXPEDIENTE


# --- Web ---------------------------------------------------------------------------------------------------------------

def _token(html):
    return re.search(r'name="_token" value="([^"]+)"', html).group(1)


@pytest.fixture
def web(tmp_path, copia_demo, entrar, monkeypatch):
    from cerengest.web import crear_app

    con, rec = copia_demo(tmp_path / "e")
    carpeta = tmp_path / "1_ACTIVIDAD"
    carpeta.mkdir()
    cli = con.execute("SELECT id, nombre FROM terceros WHERE es_cliente = 1 LIMIT 1").fetchone()
    con.execute("UPDATE terceros SET email = 'lucia@ejemplo-cliente.es' WHERE id = ?", (cli["id"],))
    con.execute("UPDATE terceros SET email = NULL WHERE email = 'facturas@suministros-inventados.com'")
    mensajes = bandeja_de_demostracion()
    monkeypatch.setattr(outlook, "disponible", lambda: (True, ""))
    monkeypatch.setattr(outlook, "mensajes", lambda dias: mensajes)

    def archivar(con_, entry_id, carpeta_ol, id_e, carpeta_exp, id_t=None, usuario=None):
        m = next(x for x in mensajes if x.entry_id == entry_id)
        return correo.archivar(con_, m, id_e, carpeta_exp, _guardar, id_t, usuario)

    monkeypatch.setattr(outlook, "archivar_desde_outlook", archivar)
    c = entrar(crear_app(con, rec, carpeta_documentos=carpeta, carpeta_recibidos=tmp_path / "recibidos"))
    yield c, con, carpeta, cli
    con.close()


def test_pantalla_de_correos_solo_con_conocidos_y_ficha_del_cliente(web):
    c, con, carpeta, cli = web
    html = c.get("/correos", headers=H).get_data(as_text=True)
    assert "Dudas de la cocina" in html and "Planos E26_031" in html
    for basura in ("50 % de descuento", "Cambio de cuenta bancaria", "Boletín de noviembre", "Una consulta",
                   "Factura 12", "Requerimiento"):        # en la demo, el proveedor y el contacto no tienen ese correo
        assert basura not in html, basura
    texto = " ".join(html.split())
    assert "6 correos de direcciones desconocidas no salen" in texto and "posible suplantación" not in texto
    assert f'<option value="{cli["id"]}" selected>' in html
    r = c.post("/correos/archivar", data={"_token": _token(html), "entry_id": "E1", "carpeta": "entrada",
                                          "tercero": cli["id"], "expediente": ""}, headers=H)
    assert r.status_code == 302
    (correo_c,) = correo.de_tercero(con, cli["id"])
    assert correo_c["expediente_id"] is None
    # Un desconocido mandado a mano tampoco se archiva.
    c.post("/correos/archivar", data={"_token": _token(html), "entry_id": "E5", "carpeta": "entrada",
                                      "tercero": cli["id"]}, headers=H)
    assert con.execute("SELECT count(*) FROM correos").fetchone()[0] == 1
    ficha = c.get(f"/terceros/{cli['id']}", headers=H).get_data(as_text=True)
    assert "Correos (1)" in ficha and "Dudas de la cocina" in ficha and "sin expediente" in ficha
    html = c.get("/correos", headers=H).get_data(as_text=True)
    assert f"Ya archivado en {cli['nombre']}" in html


def test_pantalla_de_whatsapp_chat_en_un_proveedor(web):
    c, con, carpeta, _ = web
    prov = con.execute("SELECT id, nombre FROM terceros WHERE es_proveedor = 1 LIMIT 1").fetchone()
    html = c.get(f"/whatsapp?tercero={prov['id']}", headers=H).get_data(as_text=True)
    assert f'<option value="{prov["id"]}" selected>' in html and "— sin expediente —" in html
    r = c.post("/whatsapp/subir", data={"_token": _token(html), "tercero": prov["id"], "expediente": "",
                                        "exportacion": (io.BytesIO(b"19/11/26, 10:30 - Alguien: La oferta\n"),
                                                        "Chat de WhatsApp con Alguien.txt")},
               headers=H, content_type="multipart/form-data")
    assert r.status_code == 302
    (w,) = whatsapp.de_tercero(con, prov["id"])
    assert w["expediente_id"] is None
    ficha = c.get(f"/terceros/{prov['id']}", headers=H).get_data(as_text=True)
    assert "Chats de WhatsApp (1)" in ficha and "Alguien" in ficha
