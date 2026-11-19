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


# --- Plazos y trámites -------------------------------------------------------------------------------------------------

def test_plazos_y_su_aviso_en_la_agenda(con):
    from datetime import date

    from cerengest import agenda
    from cerengest import usuarios as us

    us.asegurar_primero(con)
    socio = con.execute("SELECT id FROM usuarios LIMIT 1").fetchone()[0]
    e = exp.crear_expediente(con, "E26_050", "Vivienda", categoria="EDIFICACION", estado="encargo")
    id_p = seg.crear_plazo(con, e, "licencia", "Licencia de obra concedida", "2026-12-01", "10")
    seg.crear_plazo(con, e, "requerimiento", "Contestar requerimiento", "2026-11-10", 3)
    hoy = date(2026, 11, 22)
    evs = {ev.titulo: ev for ev in agenda.eventos(con, date(2026, 11, 1), date(2026, 12, 31), socio, hoy=hoy)}
    assert "Licencia · E26_050 Licencia de obra concedida" in evs
    assert evs["Requerimiento · E26_050 Contestar requerimiento"].atrasado
    avisos = agenda.avisos(con, hoy, socio)
    assert [ev.titulo for ev in avisos.previos] == ["Licencia · E26_050 Licencia de obra concedida"]
    assert any("Contestar requerimiento" in ev.titulo for ev in avisos.atrasados)
    seg.cambiar_plazo(con, id_p, "cumplido")
    assert [z["estado"] for z in seg.plazos(con, e)] == ["pendiente", "cumplido"]
    for clase, desc, fecha, aviso, campo in (("x", "a", "2026-12-01", 7, "clase"), ("otro", "", "2026-12-01", 7,
                                             "descripcion"), ("otro", "a", "1/12/2026", 7, "fecha"),
                                            ("otro", "a", "2026-12-01", "mucho", "aviso_dias")):
        with pytest.raises(DatoInvalido) as ex:
            seg.crear_plazo(con, e, clase, desc, fecha, aviso)
        assert ex.value.campo == campo


def test_tramites(con):
    from datetime import date

    from cerengest import agenda
    from cerengest import usuarios as us

    us.asegurar_primero(con)
    socio = con.execute("SELECT id FROM usuarios LIMIT 1").fetchone()[0]
    e = exp.crear_expediente(con, "E26_051", "Local", categoria="LICENCIAS", estado="encargo")
    id_t = seg.crear_tramite(con, e, "Ayuntamiento de Cabrerizos", "Licencia de actividad", estado="presentado",
                             fecha_presentacion="2026-10-01", numero_registro="2026/1234",
                             proxima_revision="2026-11-15")
    (t,) = seg.tramites_abiertos(con)
    assert t["codigo"] == "E26_051"
    evs = agenda.eventos(con, date(2026, 11, 1), date(2026, 11, 30), socio, hoy=date(2026, 11, 20))
    (ev,) = [x for x in evs if x.origen == "tramite"]
    assert ev.atrasado and ev.titulo.startswith("Revisar: Licencia de actividad (Ayuntamiento de Cabrerizos)")
    seg.actualizar_tramite(con, id_t, estado="resuelto", numero_registro="2026/1234", proxima_revision="2026-12-01")
    assert not seg.tramites_abiertos(con) and seg.tramites(con, e)[0]["proxima_revision"] is None
    with pytest.raises(DatoInvalido) as ex:
        seg.crear_tramite(con, e, "", "x")
    assert ex.value.campo == "organismo"


def test_migracion_m58(tmp_path, monkeypatch):
    from cerengest import entidad, esquema

    monkeypatch.setattr(esquema, "VERSION_ACTUAL", 57)
    con, _ = entidad.crear_entidad(tmp_path, "m58", "M58", "comunidad_bienes")
    monkeypatch.setattr(esquema, "VERSION_ACTUAL", len(esquema.MIGRACIONES))
    esquema.migrar(con)
    assert con.execute("SELECT count(*) FROM plazos").fetchone()[0] == 0
    assert con.execute("SELECT count(*) FROM tramites").fetchone()[0] == 0
    con.close()


def test_pantallas_de_plazos_y_tramites(web):
    c, con = web
    e = con.execute("SELECT id, codigo FROM expedientes WHERE estado = 'encargo' LIMIT 1").fetchone()
    html = c.get(f"/expedientes/{e['id']}?bloque=seguimiento", headers=H).get_data(as_text=True)
    t = _token(html)
    c.post(f"/encargos/{e['id']}/plazos", data={"_token": t, "clase": "visado", "descripcion": "Visar el proyecto",
                                               "fecha": "2030-01-10", "aviso_dias": "5"}, headers=H)
    c.post(f"/encargos/{e['id']}/tramites", data={"_token": t, "organismo": "Colegio", "asunto": "Visado",
                                                 "estado": "presentado", "proxima_revision": "2020-01-01"}, headers=H)
    (z,) = seg.plazos(con, e["id"])
    (tr,) = seg.tramites(con, e["id"])
    c.post(f"/encargos/plazo/{z['id']}", data={"_token": t, "estado": "cumplido"}, headers=H)
    c.post(f"/encargos/tramite/{tr['id']}", data={"_token": t, "estado": "requerimiento",
                                                  "proxima_revision": "2020-02-01"}, headers=H)
    assert seg.plazos(con, e["id"])[0]["estado"] == "cumplido"
    assert seg.tramites(con, e["id"])[0]["estado"] == "requerimiento"
    html = c.get(f"/expedientes/{e['id']}?bloque=seguimiento", headers=H).get_data(as_text=True)
    assert "Visar el proyecto" in html and "revisión vencida" in html
    html = c.get("/encargos/plazos", headers=H).get_data(as_text=True)
    assert "Visado" in html and "vencida" in html
