"""P16: ayuda dentro de la aplicación, una página por área del menú."""

import pytest

from cerengest import ayuda
from cerengest import usuarios as us
from cerengest.web import AREAS, PESTANAS, crear_app, menu_para, opciones_para_ayuda
from test_permisos import como


def test_cada_opcion_del_menu_tiene_su_ayuda():
    """Quien añada una pantalla al menú (o una pestaña de una entrada del menú) tiene que decir en `ayuda.PANTALLAS`
    para qué sirve."""
    del_menu = {o[1] for _, opciones in opciones_para_ayuda() for o in opciones
                if o[1] and not o[1].startswith("ayuda_")}
    assert {ep for pestanas in PESTANAS.values() for _, ep, _ in pestanas} <= del_menu
    assert del_menu - set(ayuda.PANTALLAS) == set()
    assert set(ayuda.PANTALLAS) - del_menu == set()                # y no queda ayuda de pantallas que ya no están
    assert [a for a, _ in AREAS] == list(ayuda.AREAS)              # una página por área, en su orden
    for area, opciones in AREAS:
        assert opciones[-1][:2] == ("Ayuda", ayuda.ruta_de(area))  # la última opción de cada área
    assert all(len(texto) > 40 and texto.endswith(".") for texto in ayuda.PANTALLAS.values())


def test_dice_lo_que_el_programa_no_hace():
    todo = " ".join(ayuda.NO_HACE)
    assert "No expide facturas por su cuenta" in todo and "No presenta impuestos" in todo and "No paga" in todo
    datos = ayuda.de_area("Contabilidad", dict(AREAS)["Contabilidad"])
    assert datos["no_hace"] == ayuda.NO_HACE and datos["no_hace_aqui"]
    etiquetas = [p["etiqueta"] for p in datos["pantallas"]]
    assert etiquetas[0] == "Resumen y operaciones" and "Ayuda" not in etiquetas and "Modelos de impuestos" in etiquetas


@pytest.fixture
def web(tmp_path, copia_demo, entrar):
    con, _ = copia_demo(tmp_path / "datos")
    yield crear_app(con), con, entrar
    con.close()


def test_paginas_de_ayuda(web):
    app, con, entrar = web
    c = como(app, entrar, "david")
    antes = con.total_changes
    for area in ayuda.AREAS:
        if area == "Economía personal":      # P15: solo existe en la entidad de una persona (la demo es la comunidad)
            assert c.get(f"/ayuda/{ayuda.slug_de(area)}").status_code == 404
            continue
        html = c.get(f"/ayuda/{ayuda.slug_de(area)}").get_data(as_text=True)
        assert f"Ayuda · {area}" in html and "Qué hace cada pantalla" in html and "Lo que CerenGEST no hace" in html
        assert "No expide facturas por su cuenta" in html and "No presenta impuestos" in html and "No paga ni cobra" in html
    html = c.get("/ayuda/contabilidad").get_data(as_text=True)
    assert "Bancos: importar y apuntar" in html and "propone qué es cada movimiento" in html
    assert 'class="activo">Ayuda</a>' in html.replace("\n", "")     # marcada en el menú, dentro de su área
    assert c.get("/ayuda/no-existe").status_code == 404
    assert con.total_changes == antes


def test_la_ayuda_la_ve_cualquier_usuario_pero_no_abre_areas(web):
    app, con, entrar = web
    us.crear(con, "ana", "Ana", "empleado")
    c = como(app, entrar, "ana")
    assert c.get("/ayuda/contabilidad").status_code == 200           # son textos: no enseña ningún dato
    areas = [a for a, _ in menu_para(us.permisos(con, "ana"))]
    assert "Gestión" in areas and "Contabilidad" not in areas        # un área sin pantallas suyas no sale por la ayuda
    menu = c.get("/ayuda/gestion").get_data(as_text=True)
    assert "/ayuda/gestion" in menu and 'href="/contabilidad"' not in menu
