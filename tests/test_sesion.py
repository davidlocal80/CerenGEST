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
    for url in ["/", "/terceros", "/contabilidad", "/equipo"]:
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
    assert r.status_code == 403 and "inactividad" in r.get_data(as_text=True)
    assert c.get("/").status_code == 403    # la sesión queda cerrada
    # 0 = no caduca nunca.
    equipo.guardar_seccion("web", {"minutos_inactividad": 0})
    c = entrar_de_nuevo(app)
    reloj[0] += 10 * 24 * 3600
    assert c.get("/").status_code == 200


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
