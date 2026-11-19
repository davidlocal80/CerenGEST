"""Seguimiento de encargos (P9): pasos, plazos y trámites."""

import re

import pytest

from cerengest import expedientes as exp
from cerengest import seguimiento as seg
from cerengest.terceros import DatoInvalido

H = {"Host": "127.0.0.1"}


def _token(html):
    return re.search(r'name="_token" value="([^"]+)"', html).group(1)


# --- Pasos -----------------------------------------------------------------------------------------------------------

def test_listas_de_partida(con):
    assert seg.plantilla(con, "CEE")[0] == "Visita y toma de datos" and len(seg.plantilla(con, "EDIFICACION")) == 14
    assert seg.plantilla(con, "INFORMES") == seg.plantilla(con, "OTROS")


def test_al_pasar_a_encargo_se_copian_una_vez(con):
    e = exp.crear_expediente(con, "E26_040", "CEE piso", categoria="CEE")
    assert not seg.pasos(con, e)
    exp.cambiar_estado(con, e, "encargo")
    assert [p["texto"] for p in seg.pasos(con, e)][:2] == ["Visita y toma de datos", "Cálculo"]
    exp.cambiar_estado(con, e, "presupuesto")
    exp.cambiar_estado(con, e, "encargo")
    assert len(seg.pasos(con, e)) == 5                          # no se duplican
    assert seg.copiar_pasos(con, e) == 0


def test_marcar_anadir_y_quitar(con):
    e = exp.crear_expediente(con, "E26_041", "ITE", categoria="ITE_IEE")
    seg.copiar_pasos(con, e)
    primero, segundo, *_ = seg.pasos(con, e)
    seg.marcar_paso(con, primero["id"], True, "2026-11-19", "Con el administrador")
    p = seg.pasos(con, e)[0]
    assert (p["hecho"], p["fecha"], p["nota"]) == (1, "2026-11-19", "Con el administrador")
    assert seg.proximo_paso(con, e)["id"] == segundo["id"]
    seg.marcar_paso(con, primero["id"], False)
    assert seg.pasos(con, e)[0]["fecha"] is None
    seg.quitar_paso(con, segundo["id"])
    assert segundo["id"] not in [x["id"] for x in seg.pasos(con, e)]
    id_n = seg.anadir_paso(con, e, "Pedir planos al administrador")
    assert seg.pasos(con, e)[-1]["id"] == id_n
    with pytest.raises(DatoInvalido):
        seg.anadir_paso(con, e, "  ")
    with pytest.raises(DatoInvalido):
        seg.marcar_paso(con, primero["id"], True, "19/11/2026")


def test_editar_la_lista_de_una_categoria(con):
    seg.guardar_plantilla(con, "CEE", "Visita\n\nCertificado\nRegistro")
    assert seg.plantilla(con, "CEE") == ["Visita", "Certificado", "Registro"]
    seg.guardar_plantilla(con, "CEE", "Visita")
    assert seg.plantilla(con, "CEE") == ["Visita"]
    with pytest.raises(DatoInvalido):
        seg.guardar_plantilla(con, "NO_EXISTE", "x")


def test_aceptar_presupuesto_copia_los_pasos(copia_demo, tmp_path):
    from cerengest import presupuestos as pres

    con, _ = copia_demo(tmp_path)
    p = con.execute("SELECT id, expediente_id FROM presupuestos WHERE estado = 'enviado' LIMIT 1").fetchone()
    con.execute("DELETE FROM expediente_pasos WHERE expediente_id = ?", (p["expediente_id"],))
    pres.aceptar(con, p["id"])
    assert seg.pasos(con, p["expediente_id"])
    con.close()


def test_migracion_m57(tmp_path, monkeypatch):
    from cerengest import entidad, esquema

    monkeypatch.setattr(esquema, "VERSION_ACTUAL", 56)
    con, _ = entidad.crear_entidad(tmp_path, "m57", "M57", "comunidad_bienes")
    e = exp.crear_expediente(con, "E25_001", "Antiguo", estado="encargo")
    monkeypatch.setattr(esquema, "VERSION_ACTUAL", len(esquema.MIGRACIONES))
    esquema.migrar(con)
    assert con.execute("SELECT count(*) FROM pasos_plantilla").fetchone()[0] > 30
    assert not seg.pasos(con, e)                                # los de antes no reciben pasos solos
    con.close()


# --- Web -------------------------------------------------------------------------------------------------------------

@pytest.fixture
def web(tmp_path, copia_demo, entrar):
    from cerengest.web import crear_app

    con, rec = copia_demo(tmp_path / "e")
    c = entrar(crear_app(con, rec))
    yield c, con
    con.close()


def test_pantallas_de_pasos(web):
    c, con = web
    e = con.execute("SELECT id, codigo FROM expedientes WHERE estado = 'encargo' LIMIT 1").fetchone()
    html = c.get(f"/expedientes/{e['id']}?bloque=seguimiento", headers=H).get_data(as_text=True)
    assert "Pasos (" in html
    c.post(f"/encargos/{e['id']}/pasos", data={"_token": _token(html), "accion": "copiar"}, headers=H)
    c.post(f"/encargos/{e['id']}/pasos", data={"_token": _token(html), "texto": "Paso propio"}, headers=H)
    pasos = seg.pasos(con, e["id"])
    assert pasos[-1]["texto"] == "Paso propio"
    c.post(f"/encargos/paso/{pasos[0]['id']}", data={"_token": _token(html), "accion": "hecho",
                                                      "fecha": "2026-11-19"}, headers=H)
    assert seg.pasos(con, e["id"])[0]["hecho"] == 1
    html = c.get("/encargos", headers=H).get_data(as_text=True)
    assert "Control de encargos" in html and e["codigo"] in html
    html = c.get("/estudio", headers=H).get_data(as_text=True)
    assert "Pasos de cada tipo de encargo" in html
    c.post("/estudio/pasos", data={"_token": _token(html), "categoria": "CEE", "pasos": "Uno\nDos"}, headers=H)
    assert seg.plantilla(con, "CEE") == ["Uno", "Dos"]
