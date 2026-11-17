"""Varios epígrafes del IAE y CNAE del estudio (P4, tarea 7)."""

import re

import pytest

from cerengest import actividades_estudio as act
from cerengest import documentos as docs
from cerengest.terceros import DatoInvalido


def test_principal_unico_y_metadatos_iae(con):
    a = act.anadir(con, "iae", "843.1", "Servicios técnicos de arquitectura")
    assert docs.datos_estudio(con)["iae"] == "843.1"                 # el primero de su clase es el principal
    b = act.anadir(con, "iae", "301")
    act.anadir(con, "cnae", "7111", "Servicios técnicos de arquitectura")
    assert [x["codigo"] for x in act.lista(con, "iae") if x["principal"]] == ["843.1"]
    act.hacer_principal(con, b)
    assert [x["codigo"] for x in act.lista(con, "iae") if x["principal"]] == ["301"]
    assert docs.datos_estudio(con)["iae"] == "301"
    act.quitar(con, b)
    assert docs.datos_estudio(con)["iae"] == "843.1" and act.lista(con, "iae")[0]["principal"] == 1
    assert act.lista(con, "cnae")[0]["principal"] == 1
    with pytest.raises(DatoInvalido):
        act.anadir(con, "iae", "843.1")
    with pytest.raises(DatoInvalido):
        act.anadir(con, "otra", "1")
    act.quitar(con, a)
    assert docs.datos_estudio(con)["iae"] == ""


def test_pantalla_de_actividades(tmp_path, copia_demo, entrar):
    from cerengest.web import crear_app

    con, rec = copia_demo(tmp_path)
    c = entrar(crear_app(con, rec))
    h = {"Host": "127.0.0.1"}
    html = c.get("/estudio", headers=h).get_data(as_text=True)
    assert "Actividades (IAE y CNAE)" in html
    token = re.search(r'name="_token" value="([^"]+)"', html)[1]
    c.post("/estudio/actividades", headers=h, data={"_token": token, "clase": "cnae", "codigo": "7111"})
    assert act.lista(con, "cnae")[0]["codigo"] == "7111"
    iae_antes = docs.datos_estudio(con)["iae"]
    datos = {k: v for k, v in docs.datos_estudio(con).items() if k != "iae"}
    c.post("/estudio", headers=h, data={"_token": token, **{k: v or "" for k, v in datos.items()}})
    assert docs.datos_estudio(con)["iae"] == iae_antes                # guardar los datos del estudio no lo borra
