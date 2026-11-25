"""Sesión de la web local: entrada con código de un solo uso, reentrada, inactividad y archivo de instancia."""

import io
import json

import pytest

from cerengest import equipo
from cerengest.web import crear_app, sesion

HOST = {"Host": "127.0.0.1"}


@pytest.fixture
def app(tmp_path, copia_demo):
    con, _ = copia_demo(tmp_path / "datos")
    aplicacion = crear_app(con, carpeta_recibidos=tmp_path / "recibidos")
    aplicacion.testing = True
    yield aplicacion
    con.close()


def _cliente(app):
    app.config["SERVER_NAME"] = "127.0.0.1"
    return app.test_client()


def test_sin_sesion_no_se_ve_nada(app):
    c = _cliente(app)
    for url in ["/", "/terceros", "/contabilidad", "/personas"]:
        r = c.get(url)
        assert r.status_code == 403 and "acceso directo" in r.get_data(as_text=True)
        assert "María" not in r.get_data(as_text=True)
    # Un POST sin sesión tampoco hace nada, aunque traiga un token.
    assert c.post("/terceros", data={"_token": "x", "nombre": "Intruso"}).status_code == 403
    # Lo estático sí se sirve (la página de 403 lo usa).
    assert c.get("/static/estilo.css").status_code == 200


def test_entrar_con_el_codigo_una_sola_vez(app):
    codigo = app.config["CODIGO_ENTRADA"]
    c = _cliente(app)
    r = c.get(f"/entrar?c={codigo}")
    assert r.status_code == 302 and r.headers["Location"].endswith("/")
    cookie = r.headers["Set-Cookie"]
    assert "HttpOnly" in cookie and "SameSite=Strict" in cookie and "Secure" not in cookie
    assert c.get("/").status_code == 200
    # El mismo código, desde otro navegador (u otro usuario del equipo), ya no vale.
    otro = _cliente(app)
    assert otro.get(f"/entrar?c={codigo}").status_code == 403
    assert otro.get("/entrar?c=inventado").status_code == 403
    assert otro.get("/").status_code == 403


def test_sin_sesion_solo_con_la_demo(con, tmp_path, copia_demo):
    with pytest.raises(ValueError, match="demo"):
        crear_app(con, exigir_sesion=False)
    demo, _ = copia_demo(tmp_path / "demo")
    try:
        app = crear_app(demo, exigir_sesion=False)
        assert _cliente(app).get("/").status_code == 200
    finally:
        demo.close()


def test_reentrada_con_clave_buena_y_mala(app):
    c = _cliente(app)
    assert c.post("/entrar/nuevo", headers={sesion.CABECERA_REENTRADA: "mala"}).status_code == 403
    assert c.post("/entrar/nuevo").status_code == 403
    r = c.post("/entrar/nuevo", headers={sesion.CABECERA_REENTRADA: app.config["CLAVE_REENTRADA"]})
    assert r.status_code == 200
    nuevo = r.get_json()["codigo"]
    assert nuevo != app.config["CODIGO_ENTRADA"]
    assert c.get(f"/entrar?c={nuevo}").status_code == 302 and c.get("/").status_code == 200
    # El código inicial sigue sirviendo una vez (no lo invalida pedir otro).
    assert _cliente(app).get(f"/entrar?c={app.config['CODIGO_ENTRADA']}").status_code == 302


def test_sesion_caduca_por_inactividad(app, entrar, monkeypatch):
    equipo.guardar_seccion("web", {"minutos_inactividad": 30})
    reloj = [1_000_000.0]
    monkeypatch.setattr(sesion.time, "time", lambda: reloj[0])
    c = entrar(app)
    reloj[0] += 29 * 60
    assert c.get("/").status_code == 200
    reloj[0] += 29 * 60     # cuenta desde la última petición, no desde la entrada
    assert c.get("/").status_code == 200
    reloj[0] += 31 * 60
    r = c.get("/")
    # P2: se vuelve a «¿Quién eres?», no a la pantalla de 403
    assert r.status_code == 302 and r.headers["Location"].endswith("/quien")
    assert "inactividad" in c.get("/quien").get_data(as_text=True)
    assert c.get("/").status_code == 302    # no se vuelve a entrar solo, aunque haya un único usuario
    # P24: sin contraseña ya no se entra con el nombre: se pide elegir una
    r = c.post("/quien", data={"_token": _token(c), "usuario": "david"})
    assert r.status_code == 200 and "Elige tu contraseña" in r.get_data(as_text=True)
    r = c.post("/quien", data={"_token": _token(c), "modo": "primera", "usuario": "david",
                               "nueva": "contraseña de david", "repetida": "contraseña de david"})
    assert r.status_code == 302
    assert c.get("/").status_code == 200
    # 0 = no caduca nunca.
    equipo.guardar_seccion("web", {"minutos_inactividad": 0})
    reloj[0] += 10 * 24 * 3600
    assert c.get("/").status_code == 200


def _token(cliente, url="/quien"):
    import re

    return re.search(r'name="_token" value="([^"]+)"', cliente.get(url).get_data(as_text=True)).group(1)


def entrar_de_nuevo(app):
    c = _cliente(app)
    codigo = app.config["NUEVO_CODIGO"]()
    assert c.get(f"/entrar?c={codigo}").status_code == 302
    return c


def test_archivo_de_instancia_y_reentrada(app, monkeypatch):
    ruta = sesion.escribir_instancia("demo", 8765, app.config["CLAVE_REENTRADA"])
    assert ruta == equipo.archivo().parent / "instancia-demo.json"
    assert json.loads(ruta.read_text(encoding="utf-8"))["puerto"] == 8765

    cliente = _cliente(app)

    def urlopen(peticion, timeout):
        assert peticion.full_url == "http://127.0.0.1:8765/entrar/nuevo" and timeout <= 5
        r = cliente.post("/entrar/nuevo", headers=dict(peticion.header_items()))
        if r.status_code != 200:
            raise OSError(r.status_code)
        return io.BytesIO(r.get_data())

    monkeypatch.setattr(sesion.urllib.request, "urlopen", urlopen)
    puerto, codigo = sesion.pedir_codigo_a_instancia_viva("demo")
    assert puerto == 8765 and _cliente(app).get(f"/entrar?c={codigo}").status_code == 302
    sesion.borrar_instancia("demo")
    assert not ruta.exists()


def test_archivo_de_instancia_huerfano_se_borra(monkeypatch):
    ruta = sesion.escribir_instancia("demo", 8765, "clave")

    def sin_respuesta(peticion, timeout):
        raise ConnectionRefusedError

    monkeypatch.setattr(sesion.urllib.request, "urlopen", sin_respuesta)
    assert sesion.pedir_codigo_a_instancia_viva("demo") is None
    assert not ruta.exists()
    assert sesion.pedir_codigo_a_instancia_viva("demo") is None


def test_este_equipo_explica_la_seguridad(app, entrar):
    equipo.guardar_seccion("web", {"minutos_inactividad": 45})
    html = entrar(app).get("/este-equipo").get_data(as_text=True)
    assert "Seguridad de este equipo" in html and "45 minutos" in html
    assert "solo desde este ordenador" in html and "no</strong> protege" in html


# --- Usuario de la sesión (P2) ------------------------------------------------------------------------

def _con(app):
    return app.config["CON_PRUEBAS"]


@pytest.fixture
def app_usuarios(tmp_path, copia_demo):
    """Demo con dos usuarios: David (socio, con contraseña) y Ana (empleada, sin contraseña)."""
    from cerengest import usuarios as us

    con, _ = copia_demo(tmp_path / "datos")
    aplicacion = crear_app(con, carpeta_recibidos=tmp_path / "recibidos")   # crea «david»
    us.fijar_contrasena(con, "david", "contraseña de david")
    us.crear(con, "ana", "Ana", "empleado")
    aplicacion.testing = True
    aplicacion.config["CON_PRUEBAS"] = con
    yield aplicacion
    con.close()


def test_un_solo_usuario_sin_contrasena_entra_directo(app, entrar):
    c = entrar(app)
    html = c.get("/").get_data(as_text=True)
    assert "usuario-actual" in html and "David" in html and "Salir" in html


def test_varios_usuarios_piden_quien_eres(app_usuarios, entrar):
    c = entrar(app_usuarios)
    r = c.get("/terceros")
    assert r.status_code == 302 and r.headers["Location"].endswith("/quien")
    html = c.get("/quien").get_data(as_text=True)
    # P24: usuario y contraseña escritos; ningún nombre de usuario en la pantalla
    assert 'name="usuario"' in html and "<select" not in html and "Ana" not in html and "David" not in html
    t = _token(c)
    assert c.post("/quien", data={"_token": t, "usuario": "david", "contrasena": "mala de verdad"}).status_code == 403
    assert c.post("/quien", data={"_token": t, "usuario": "nadie", "contrasena": "x"}).status_code == 403
    assert c.get("/").status_code == 302
    assert c.post("/quien", data={"_token": t, "usuario": "david", "contrasena": "contraseña de david"}).status_code == 302
    assert c.get("/").status_code == 200
    # Salir vuelve a «¿Quién eres?»
    assert c.post("/salir", data={"_token": t}).status_code == 302
    assert c.get("/").status_code == 302
    # P24: Ana no tiene contraseña y este no es su equipo (David ya tiene la suya): no puede ponérsela aquí
    r = c.post("/quien", data={"_token": t, "usuario": "ana"})
    assert r.status_code == 403 and "desde su propio equipo" in r.get_data(as_text=True)
    primera = {"_token": t, "modo": "primera", "usuario": "ana", "nueva": "contraseña de ana",
               "repetida": "contraseña de ana"}
    assert c.post("/quien", data=primera).status_code == 403
    # en su propio equipo (el usuario de la sincronización es ella) sí
    con = _con(app_usuarios)
    con.execute("INSERT OR REPLACE INTO metadatos (clave, valor) VALUES ('sync_usuario', 'ana')")
    r = c.post("/quien", data={"_token": t, "usuario": "ana"})
    assert r.status_code == 200 and "Elige tu contraseña" in r.get_data(as_text=True)
    r = c.post("/quien", data={**primera, "repetida": "no coincide nada"})
    assert r.status_code == 400 and "no coinciden" in r.get_data(as_text=True)
    r = c.post("/quien", data={**primera, "nueva": "corta", "repetida": "corta"})
    assert r.status_code == 400 and "al menos" in r.get_data(as_text=True)
    assert c.post("/quien", data=primera).status_code == 302
    assert "Ana" in c.get("/").get_data(as_text=True)
    from cerengest import usuarios as us
    assert us.comprobar_contrasena(con, "ana", "contraseña de ana")


def test_con_la_clave_de_recuperacion_se_pone_otra(tmp_path, copia_demo, entrar):
    """P24: el administrador que olvidó la suya (o la de otro) pone una nueva con la clave de recuperación."""
    from cerengest import usuarios as us

    con, recuperacion = copia_demo(tmp_path / "datos")
    app = crear_app(con, carpeta_recibidos=tmp_path / "recibidos")
    us.fijar_contrasena(con, "david", "contraseña olvidada")
    c = entrar(app)
    assert c.get("/").status_code == 302
    html = c.get("/quien?olvido=1").get_data(as_text=True)
    assert "clave de recuperación" in html
    t = _token(c)
    datos = {"_token": t, "modo": "olvido", "usuario": "david", "recuperacion": "A" * 56,
             "nueva": "contraseña nueva de david", "repetida": "contraseña nueva de david"}
    assert c.post("/quien", data=datos).status_code == 403
    assert c.post("/quien", data={**datos, "recuperacion": recuperacion, "usuario": "nadie"}).status_code == 403
    r = c.post("/quien", data={**datos, "recuperacion": recuperacion.lower()})
    assert r.status_code == 302 and us.comprobar_contrasena(con, "david", "contraseña nueva de david")
    assert c.get("/").status_code == 302      # no entra como él: solo la deja puesta
    assert c.post("/quien", data={"_token": t, "usuario": "david",
                                  "contrasena": "contraseña nueva de david"}).status_code == 302
    con.close()


def test_sesion_recordada_sin_contrasena_no_vale(con):
    """P24: una sesión recordada de antes, de un usuario sin contraseña, ya no deja entrar sola."""
    from cerengest import usuarios as us

    us.crear(con, "ana", "Ana", "empleado")
    us.recordar_sesion(con, "ana")
    assert us.sesion_recordada(con) is None
    assert sesion.usuario_automatico(con) is None
    us.fijar_contrasena(con, "ana", "contraseña de ana")
    us.recordar_sesion(con, "ana")
    assert us.sesion_recordada(con) == "ana" == sesion.usuario_automatico(con)


def test_solo_entra_sola_la_demo(con):
    """P24: el único usuario sin contraseña entra solo únicamente con `directa` (la demo y las pruebas)."""
    from cerengest import usuarios as us

    us.asegurar_primero(con)
    assert sesion.usuario_automatico(con) is None
    assert sesion.usuario_automatico(con, directa=True) == "david"
    assert us.puede_poner_la_primera(con, "david")      # nadie tiene contraseña: la pone el primero


def test_cinco_fallos_obligan_a_esperar(app_usuarios, entrar, monkeypatch):
    reloj = [1_000_000.0]
    monkeypatch.setattr(sesion.time, "time", lambda: reloj[0])
    c = entrar(app_usuarios)
    t = _token(c)
    for _ in range(5):
        assert c.post("/quien", data={"_token": t, "usuario": "david", "contrasena": "no es"}).status_code == 403
    buena = {"_token": t, "usuario": "david", "contrasena": "contraseña de david"}
    assert c.post("/quien", data=buena).status_code == 429
    reloj[0] += 31
    assert c.post("/quien", data=buena).status_code == 302


def test_recordarme_en_este_equipo(app_usuarios, entrar):
    from cerengest import usuarios as us

    c = entrar(app_usuarios)
    c.post("/quien", data={"_token": _token(c), "usuario": "david", "contrasena": "contraseña de david",
                           "recordar": "1"})
    # otra vez desde el acceso directo: entra sin preguntar
    otro = entrar_de_nuevo(app_usuarios)
    assert otro.get("/").status_code == 200
    # al cambiar la contraseña se anula
    us.fijar_contrasena(_con(app_usuarios), "david", "otra contraseña larga")
    assert entrar_de_nuevo(app_usuarios).get("/").status_code == 302


def test_lo_hecho_desde_la_web_lleva_el_usuario(app_usuarios, entrar):
    con = _con(app_usuarios)
    c = entrar(app_usuarios)
    t = _token(c)
    c.post("/quien", data={"_token": t, "usuario": "david", "contrasena": "contraseña de david"})
    r = c.post("/contabilidad/asiento", data={"_token": t, "fecha": "2026-03-01", "concepto": "Prueba de autoría",
                                              "cuenta": ["572", "100"], "debe": ["10", ""], "haber": ["", "10"]})
    assert r.status_code == 302
    fila = con.execute("SELECT usuario_id FROM asientos WHERE concepto = 'Prueba de autoría'").fetchone()
    assert fila[0] == "david"
    assert con.execute("SELECT usuario FROM sync_control").fetchone()[0] == "david"


def test_un_usuario_desactivado_sale(app_usuarios, entrar):
    from cerengest import usuarios as us

    c = entrar(app_usuarios)
    us.fijar_contrasena(_con(app_usuarios), "ana", "contraseña de ana")
    c.post("/quien", data={"_token": _token(c), "usuario": "ana", "contrasena": "contraseña de ana"})
    assert c.get("/").status_code == 200
    us.desactivar(_con(app_usuarios), "ana")
    assert c.get("/").status_code == 302
