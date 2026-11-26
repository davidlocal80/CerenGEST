"""Repaso de noviembre: pantallas que van juntas, como pestañas de una sola entrada del menú.

Cada pestaña conserva su dirección, su módulo y sus permisos; la entrada del menú lleva a la primera que puede ver
quien mira y la barra solo enseña las que puede abrir."""

import re

import pytest

from cerengest import usuarios as us
from cerengest.web import AREAS, PESTANAS, crear_app, menu_para
from test_permisos import como


@pytest.fixture
def web(tmp_path, copia_demo, entrar):
    con, rec = copia_demo(tmp_path / "datos")
    app = crear_app(con, rec)
    yield app, con, entrar
    con.close()


def _pestanas(html: str) -> list[str]:
    nav = re.search(r'<nav class="pestanas pestanas-menu".*?</nav>', html, re.S)
    return re.findall(r">([^<]+)</a>", nav.group(0)) if nav else []


def test_cada_pestana_es_una_pantalla_que_existe(web):
    app, _, _ = web
    rutas = {r.endpoint for r in app.url_map.iter_rules()}
    for grupo, pestanas in PESTANAS.items():
        assert {ep for _, ep, _ in pestanas} <= rutas, grupo
    entradas = {o[1] for _, opciones in AREAS for o in opciones}
    assert all(pestanas[0][1] in entradas for pestanas in PESTANAS.values())     # cada grupo, una entrada del menú


def test_un_socio_ve_todas_las_pestanas_y_la_activa(web):
    app, _, entrar = web
    c = como(app, entrar, "david")
    html = c.get("/encargos/semana").get_data(as_text=True)
    assert _pestanas(html) == ["Tablero", "Plan de la semana"]
    assert 'class="activa" aria-current=page>Plan de la semana' in html
    assert _pestanas(c.get("/contabilidad/prevision").get_data(as_text=True)) == [
        "Cobros pendientes", "Remesas de cobro", "Pagos pendientes", "Previsión de tesorería"]
    html = c.get("/panel/comercial").get_data(as_text=True)
    assert _pestanas(html) == ["Oportunidades", "Aceptación de presupuestos", "Pérdidas"]
    assert 'class="activo">Comercial</a>' in html.replace("\n", "")          # en el menú, la entrada de su grupo
    assert _pestanas(c.get("/expedientes").get_data(as_text=True)) == []     # una pantalla sin grupo, sin barra


def test_solo_las_pestanas_que_puede_abrir(web):
    """Un colaborador tiene la agenda y el seguimiento, no los honorarios ni los paneles: no ve «Comercial». Quien
    tiene los paneles pero no los honorarios entra en «Comercial» por la aceptación, sin barra (es su única pestaña)."""
    app, con, entrar = web
    us.crear(con, "colab", "Colaborador", "colaborador")
    menu = dict(menu_para(us.permisos(con, "colab"), con))
    assert "Comercial" not in [o[0] for o in menu.get("Paneles", [])]
    assert ("Tareas", "encargos_tareas_tablero") in [o[:2] for o in menu["Encargos"]]
    us.crear(con, "lectora", "Lectora", "empleado")
    us.cambiar(con, "lectora", niveles={"paneles": 1, "expedientes": 1}, quien="david")
    menu = dict(menu_para(us.permisos(con, "lectora"), con))
    assert ("Comercial", "panel_comercial") in [o[:2] for o in menu["Paneles"]]
    c = como(app, entrar, "lectora")
    assert _pestanas(c.get("/panel/comercial").get_data(as_text=True)) == []
    assert c.get("/oportunidades").status_code == 403                        # cada pestaña, con su permiso


def test_la_ayuda_explica_cada_pestana(web):
    app, _, entrar = web
    html = como(app, entrar, "david").get("/ayuda/paneles").get_data(as_text=True)
    assert "Comercial › Pérdidas" in html
    assert "Desde el móvil › Visitas de obra" in como(app, entrar, "david").get("/ayuda/importacion").get_data(as_text=True)


def test_datos_del_estudio_por_apartados(web):
    app, _, entrar = web
    c = como(app, entrar, "david")
    inicio = c.get("/estudio").get_data(as_text=True)
    assert "Para los modelos de la AEAT" in inicio and "Procedencia de los encargos" not in inicio
    assert "Procedencia de los encargos" in c.get("/estudio?seccion=listas").get_data(as_text=True)
    assert "Pasos de cada tipo de encargo" in c.get("/estudio?seccion=encargos").get_data(as_text=True)
    assert "Impresos de colegios" in c.get("/estudio?seccion=plantillas").get_data(as_text=True) or \
        "no tiene carpeta de plantillas" in c.get("/estudio?seccion=plantillas").get_data(as_text=True)
    assert "Para los modelos de la AEAT" in c.get("/estudio?seccion=otra").get_data(as_text=True)
