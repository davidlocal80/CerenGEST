"""Autorización de la web por módulo y por expediente (P2)."""

import re

import pytest

from cerengest import usuarios as us
from cerengest.web import crear_app, permisos


def _token(cliente, url="/quien"):
    return re.search(r'name="_token" value="([^"]+)"', cliente.get(url).get_data(as_text=True)).group(1)


@pytest.fixture
def demo(tmp_path, copia_demo):
    con, _ = copia_demo(tmp_path / "datos")
    app = crear_app(con, carpeta_recibidos=tmp_path / "recibidos", carpeta_documentos=tmp_path / "expedientes",
                    carpeta_plantillas=tmp_path / "plantillas")   # crea «david» (socio)
    app.testing = True
    yield app, con
    con.close()


def como(app, entrar, usuario):
    """Cliente con la sesión abierta y el usuario elegido en «¿Quién eres?»."""
    c = entrar(app)
    r = c.post("/quien", data={"_token": _token(c), "usuario": usuario})
    assert r.status_code == 302, r.status_code
    return c


def test_ninguna_ruta_sin_modulo(demo):
    app, _ = demo
    sin = [r.endpoint for r in app.url_map.iter_rules()
           if not permisos.libre(r.endpoint) and permisos.modulo_de(r.endpoint) is None]
    assert sin == []
    # los módulos declarados existen
    assert set(permisos.MODULO_DE_PREFIJO.values()) <= set(us.MODULOS)


def test_ruta_sin_modulo_da_403(demo, entrar):
    app, _ = demo

    @app.get("/sin-modulo")
    def ruta_nueva_sin_modulo():
        return "no debería verse"

    c = entrar(app)
    assert c.get("/sin-modulo").status_code == 403


def test_consulta_ve_pero_no_envia(demo, entrar):
    app, con = demo
    us.crear(con, "gestoria", "Asesoría", "asesoria")
    c = como(app, entrar, "gestoria")
    html = c.get("/contabilidad/diario").get_data(as_text=True)
    assert 'fieldset disabled class="consulta"' in html
    assert c.post("/contabilidad/asiento", data={"_token": _token(c, "/contabilidad")}).status_code == 403
    assert c.get("/terceros").status_code == 403
    # el menú solo enseña lo suyo
    menu = c.get("/contabilidad").get_data(as_text=True)
    assert "Modelos de impuestos" in menu and "Clientes y proveedores" not in menu and "Datos del estudio" not in menu
    # Inicio sin cifras de otros módulos
    inicio = c.get("/").get_data(as_text=True)
    assert "Saldo en bancos" in inicio and "Últimos expedientes" not in inicio and "Copias de seguridad" not in inicio


def test_desactivar_formularios_por_destino():
    cuerpo = ('<form method="post" action="/a"><input name="x"><button>Ir</button></form>'
              '<form method="get" action="/b"><input name="q"></form>'
              '<form method="post" action="/c?x=1&amp;y=2"><button>Otro</button></form>')
    rutas = {"/a": "uno", "/c": "dos"}
    salida = permisos.desactivar_formularios(cuerpo, "/", rutas.get, lambda ep: ep == "dos")
    assert salida.count('fieldset disabled class="consulta"') == 1
    assert '<form method="post" action="/a"><fieldset disabled' in salida
    assert '<form method="get" action="/b"><input name="q"></form>' in salida
