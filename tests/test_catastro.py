"""«Traer del Catastro» (P4, tarea 5). Sin red: la respuesta se simula con un XML guardado (inventado)."""

import re
from pathlib import Path

import pytest

from cerengest import catastro
from cerengest import expedientes as exp
from cerengest.terceros import DatoInvalido

XML = (Path(__file__).parent / "datos" / "catastro_dnprc.xml").read_bytes()
H = {"Host": "127.0.0.1"}


def test_leer_la_respuesta():
    p = catastro.consultar("1234567 vg4113s 0001AB", pedir=lambda rc: XML)
    assert p["rc"] == "1234567VG4113S0001AB"
    assert p["campos"] == {"emplazamiento.direccion": "Calle Olivo de la Sierra 12, esc. 1 planta 00 puerta 01",
                           "emplazamiento.cp": "18151", "emplazamiento.municipio": "Ogijares",
                           "emplazamiento.provincia": "Granada"}
    assert p["informacion"] == {"Uso": "Residencial", "Superficie construida": "186 m²", "Año de construcción": "2003"}


def test_errores_en_llano():
    with pytest.raises(DatoInvalido):
        catastro.normalizar("123")
    error = b"""<consulta_dnp xmlns="http://www.catastro.meh.es/"><control><cuerr>1</cuerr></control>
                <lerr><err><cod>12</cod><des>LA REFERENCIA CATASTRAL NO EXISTE</des></err></lerr></consulta_dnp>"""
    with pytest.raises(DatoInvalido, match="NO EXISTE"):
        catastro.consultar("1234567VG4113S", pedir=lambda rc: error)

    def sin_red(rc):
        raise OSError("sin conexión")
    with pytest.raises(DatoInvalido, match="conexión"):
        catastro.consultar("1234567VG4113S", pedir=sin_red)
    with pytest.raises(DatoInvalido):
        catastro.consultar("1234567VG4113S", pedir=lambda rc: b"<html>caido</html")


def test_traer_del_catastro_desde_el_expediente(tmp_path, copia_demo, entrar):
    from cerengest.web import crear_app

    con, rec = copia_demo(tmp_path)
    app = crear_app(con, rec)
    enviadas = []
    app.config["CATASTRO_PEDIR"] = lambda rc: enviadas.append(rc) or XML
    c = entrar(app)
    e = con.execute("SELECT id FROM expedientes WHERE codigo = 'E26_001'").fetchone()[0]
    html = c.get(f"/expedientes/{e}", headers=H).get_data(as_text=True)
    assert "Traer del Catastro" in html
    token = re.search(r'name="_token" value="([^"]+)"', html)[1]
    html = c.post(f"/expedientes/{e}/catastro", headers=H, data={"_token": token, "rc": "1234567VG4113S0001AB"}
                  ).get_data(as_text=True)
    assert "Calle Olivo de la Sierra 12" in html and "año de construcción 2003" in html
    assert enviadas == ["1234567VG4113S0001AB"]                      # solo sale la referencia
    c.post(f"/expedientes/{e}/catastro/aceptar", headers=H, data={
        "_token": token, "rc": "1234567VG4113S0001AB", "aceptar": ["emplazamiento.cp"],
        "valor:emplazamiento.cp": "18151", "valor:emplazamiento.direccion": "no se pide"})
    f = exp.ficha(con, e)
    assert f["emplazamiento.cp"] == "18151" and f["emplazamiento.direccion"] != "no se pide"
