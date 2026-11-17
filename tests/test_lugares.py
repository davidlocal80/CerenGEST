"""Desplegables de provincia y municipio de la ficha (P4), con los nombres del Catastro."""

import re

from cerengest import expedientes as exp
from cerengest import lugares, pem

H = {"Host": "127.0.0.1"}


def test_provincias_y_municipios_del_catastro():
    provs = lugares.provincias()
    assert "Segovia" in provs and "Asturias" in provs and "Navarra" in provs and "Oviedo" not in provs
    assert len(provs) == 52
    segovia = lugares.municipios("Segovia")
    assert "Real Sitio de San Ildefonso" in segovia and "Villacastin" in segovia      # el Catastro, sin tildes
    assert lugares.municipios("Navarra") == []                        # foral: se escribe a mano
    assert lugares.esta_en_la_lista("segovia", "real sitio de san ildefonso")
    assert not lugares.esta_en_la_lista("Segovia", "La Granja de San Ildefonso")
    # lo elegido en el desplegable se encuentra para el COACYLE
    m = pem.buscar_municipio("Real Sitio de San Ildefonso", "Segovia")
    assert m and pem.colegio_de(m) == "COACYLE"


def test_desplegables_en_la_ficha(tmp_path, copia_demo, entrar):
    from cerengest.web import crear_app

    con, rec = copia_demo(tmp_path)
    c = entrar(crear_app(con, rec))
    e = con.execute("SELECT id FROM expedientes WHERE codigo = 'E26_004'").fetchone()[0]
    html = c.get(f"/expedientes/{e}", headers=H).get_data(as_text=True)
    assert "data-provincia" in html and re.search(r"<option selected ?>Real Sitio de San Ildefonso</option>", html)
    assert c.get("/lugares/municipios?provincia=Segovia", headers=H).get_json()[0] == "Abades"
    # un nombre que no está en el Catastro se conserva, pero se avisa
    exp.fijar_dato(con, e, "emplazamiento.municipio", "La Granja de San Ildefonso")
    html = c.get(f"/expedientes/{e}", headers=H).get_data(as_text=True)
    assert "no está en el Catastro" in html
    # con tilde se reconoce y se conserva como está escrito
    e1 = con.execute("SELECT id FROM expedientes WHERE codigo = 'E26_001'").fetchone()[0]
    html = c.get(f"/expedientes/{e1}", headers=H).get_data(as_text=True)
    assert re.search(r"<option selected ?>Ogíjares</option>", html) and "no está en el Catastro" not in html
