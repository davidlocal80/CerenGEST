"""P26: precios del convenio por año (hora extra, kilómetro, dietas y teletrabajo), con su fuente y su estado."""

import re

import pytest

from cerengest import nominas_precios as np_
from cerengest import nominas_tablas as nt
from cerengest.terceros import DatoInvalido


def test_migracion_m79(tmp_path, monkeypatch):
    from cerengest import entidad, esquema

    monkeypatch.setattr(esquema, "VERSION_ACTUAL", 78)
    con, _ = entidad.crear_entidad(tmp_path, "m79", "M79", "comunidad_bienes")
    nt.guardar_convenio(con, "oficinas_sa", {"notas": "Mías"})
    assert not con.execute("SELECT 1 FROM sqlite_master WHERE name = 'convenio_precios'").fetchone()
    assert np_.precio(con, "oficinas_sa", 2026, "km") is None          # sin la tabla, ningún precio (no falla)
    monkeypatch.setattr(esquema, "VERSION_ACTUAL", len(esquema.MIGRACIONES))
    assert esquema.migrar(con) >= 79
    assert con.execute("SELECT notas FROM convenios WHERE id = 'oficinas_sa'").fetchone()[0] == "Mías"
    np_.guardar(con, "oficinas_sa", 2026, "km", None, "0,19", "BOP n.º 144, p. 12")
    assert np_.precio(con, "oficinas_sa", 2026, "km")["importe_cent"] == 19
    assert con.execute("SELECT 1 FROM sqlite_master WHERE type = 'trigger' AND name = 'sync_convenio_precios_alta'"
                       ).fetchone()


def test_guardar_con_fuente_y_a_revisar(con):
    with pytest.raises(DatoInvalido, match="boletín y la página"):
        np_.guardar(con, "ingenieria", 2026, "km", None, "0,22", "")
    np_.guardar(con, "ingenieria", 2026, "km", None, "0,22", "BOE-A-2023-6346, p. 9")
    f = np_.precio(con, "ingenieria", 2026, "km")
    assert (f["importe_cent"], f["estado"], f["fuente"]) == (22, "revisar", "BOE-A-2023-6346, p. 9")
    np_.guardar(con, "ingenieria", 2026, "recargo_hora_extra_pct", None, "75 %", "art. 25", "vigente")
    assert np_.precio(con, "ingenieria", 2026, "recargo_hora_extra_pct")["pct"] == "75"
    with pytest.raises(DatoInvalido, match="de 0 a 100"):
        np_.guardar(con, "ingenieria", 2026, "recargo_hora_extra_pct", None, "150", "art. 25")
    with pytest.raises(DatoInvalido, match="por nivel"):
        np_.guardar(con, "ingenieria", 2026, "km", "1", "0,22", "art. 25")
    with pytest.raises(DatoInvalido, match="más de dos decimales"):
        np_.guardar(con, "ingenieria", 2026, "dieta_media", None, "10,555", "art. 30")
    # sin valor, se quita
    np_.guardar(con, "ingenieria", 2026, "km", None, "", "")
    assert np_.precio(con, "ingenieria", 2026, "km") is None


def test_hora_extra_por_nivel_y_para_todos(con):
    np_.guardar(con, "construccion_sa", 2026, "hora_extra", None, "15", "BOP n.º 29, p. 4")
    np_.guardar(con, "construccion_sa", 2026, "hora_extra", "V", "18,40", "BOP n.º 29, p. 4")
    assert np_.precio(con, "construccion_sa", 2026, "hora_extra", "V")["importe_cent"] == 1840
    assert np_.precio(con, "construccion_sa", 2026, "hora_extra", "VI")["importe_cent"] == 1500
    # uno pendiente no vale
    np_.guardar(con, "construccion_sa", 2026, "hora_extra", "V", "18,40", "BOP n.º 29, p. 4", "pendiente")
    assert np_.precio(con, "construccion_sa", 2026, "hora_extra", "V")["importe_cent"] == 1500
    filas = np_.para_pantalla(con, "construccion_sa", 2026)
    assert [(f["clave"], f["nivel"], f["valor"]) for f in filas if f["clave"] == "hora_extra"] == [
        ("hora_extra", None, "15,00"), ("hora_extra", "V", "18,40")]
    assert len(filas) == len(np_.CLAVES) + 1


def test_copiar_el_anio_copia_los_precios(con):
    np_.guardar(con, "oficinas_sa", 2026, "km", None, "0,19", "BOP n.º 144, p. 12", "vigente")
    n = nt.copiar_anio(con, "oficinas_sa", 2026, 2027)
    f = np_.precio(con, "oficinas_sa", 2027, "km")
    assert n > 1 and (f["importe_cent"], f["estado"]) == (19, "revisar")
    assert f["fuente"].startswith("Copiado de 2026")
    assert nt.por_revisar(con)["precios"] >= 1


def test_cargar_la_referencia_no_pisa(con, monkeypatch):
    ref = nt._referencia()
    ref["convenios"][0]["precios"] = {"2026": {"km": ["0.24", "BOE, p. 3", "revisar"],
                                                "hora_extra": {"1": ["20.00", "BOE, p. 4", "revisar"]}}}
    monkeypatch.setattr(nt, "_referencia", lambda: ref)
    id_c = ref["convenios"][0]["id"]
    np_.guardar(con, id_c, 2026, "km", None, "0,30", "a mano", "vigente")
    assert np_.cargar_referencia(con) == 1
    assert np_.precio(con, id_c, 2026, "km")["importe_cent"] == 30
    assert np_.precio(con, id_c, 2026, "hora_extra", "1")["importe_cent"] == 2000


def test_jornada_anual_del_convenio(con):
    nt.guardar_convenio(con, "construccion_sa", {"jornada_anual": "1.736"})
    assert nt.convenio(con, "construccion_sa")["jornada_anual"] == 1736
    with pytest.raises(DatoInvalido, match="horas al año"):
        nt.guardar_convenio(con, "construccion_sa", {"jornada_anual": "40"})
    nt.guardar_convenio(con, "construccion_sa", {"jornada_anual": ""})
    assert nt.convenio(con, "construccion_sa")["jornada_anual"] is None


def test_pantalla_de_precios(con, entrar):
    from cerengest.web import crear_app

    app = crear_app(con)
    c = entrar(app)
    r = c.get("/personal/tablas?convenio=oficinas_sa&anio=2026")
    html = r.get_data(as_text=True)
    assert r.status_code == 200 and "Precios del convenio de 2026" in html
    token = re.search(r'name="_token" value="([^"]+)"', html).group(1)
    c.post("/personal/tablas", data={"_token": token, "accion": "precio", "convenio": "oficinas_sa", "anio": "2026",
                                     "clave": "teletrabajo_mes", "nivel": "", "valor": "25",
                                     "fuente": "BOP n.º 144, p. 14, art. 38", "estado": "revisar"})
    assert np_.precio(con, "oficinas_sa", 2026, "teletrabajo_mes")["importe_cent"] == 2500
    texto = c.get("/personal/tablas?convenio=oficinas_sa&anio=2026").get_data(as_text=True)
    assert "BOP n.º 144, p. 14, art. 38" in texto and "Jornada anual" in texto


def test_los_precios_que_trae_cerengest_llevan_su_pagina():
    """Regla de P26: ningún precio sin su fuente (boletín y página), y todos nacen «a revisar» o «pendiente»."""
    for c in nt._referencia()["convenios"]:
        for anio, claves in (c.get("precios") or {}).items():
            assert 2000 <= int(anio) <= 2100
            for clave, dato in claves.items():
                if clave.startswith("_"):
                    continue
                assert clave in np_.CLAVES, clave
                filas = dato.values() if isinstance(dato, dict) else [dato]
                assert not isinstance(dato, dict) or np_.CLAVES[clave][2], clave
                for valor, fuente, estado in filas:
                    assert estado in ("revisar", "pendiente") and re.search(r"\bp(ág)?\. ?\d", fuente), (clave, fuente)
                    np_._valores(clave, valor)


def test_tarea_del_anio_de_las_tablas_del_convenio(con):
    from cerengest import tareas_anuales as ta

    (t,) = [t for t in ta.lista(con, 2026) if t["codigo"] == "convenio"]
    assert "convenios/LEEME.md" in t["detalle"] and t["donde"] == (("personal_tablas", "Tablas de nóminas"),)
