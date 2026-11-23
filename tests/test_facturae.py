"""P14: Facturae para administraciones, como cambio de formato de una factura ya emitida en la AEAT."""

import re

import pytest

from cerengest import facturae as fe
from cerengest import terceros as ter
from cerengest.terceros import DatoInvalido

# Códigos DIR3 inventados (9 letras y cifras).
DIR3 = {"dir3_contable": "L01999901", "dir3_gestor": "L01999902", "dir3_tramitadora": "L01999903"}


def _token(html: str) -> str:
    return re.search(r'name="_token" value="([^"]+)"', html).group(1)


# --- Ficha del cliente: administración pública y códigos DIR3 -----------------------------------------------------

def test_administracion_guarda_los_codigos_dir3_y_sin_la_marca_los_quita(con):
    id_t = ter.crear_tercero(con, nombre="Ayuntamiento de Villaprueba", nif="P4799000G", es_cliente=1)
    fe.cambiar_administracion(con, id_t, True, {**DIR3, "dir3_gestor": " l01 999902 ", "dir3_proponente": ""})
    t = con.execute("SELECT * FROM terceros WHERE id = ?", (id_t,)).fetchone()
    assert (t["es_administracion"], t["dir3_contable"], t["dir3_gestor"], t["dir3_tramitadora"],
            t["dir3_proponente"]) == (1, "L01999901", "L01999902", "L01999903", None)
    fe.cambiar_administracion(con, id_t, True, {**DIR3, "dir3_proponente": "GE0009999"})
    assert con.execute("SELECT dir3_proponente FROM terceros WHERE id = ?", (id_t,)).fetchone()[0] == "GE0009999"
    fe.cambiar_administracion(con, id_t, False, DIR3)
    t = con.execute("SELECT * FROM terceros WHERE id = ?", (id_t,)).fetchone()
    assert (t["es_administracion"], t["dir3_contable"], t["dir3_gestor"], t["dir3_tramitadora"]) == (0, None, None, None)


def test_administracion_exige_los_tres_codigos_y_su_formato(con):
    id_t = ter.crear_tercero(con, nombre="Ayuntamiento de Villaprueba", es_cliente=1)
    with pytest.raises(DatoInvalido, match="unidad tramitadora") as error:
        fe.cambiar_administracion(con, id_t, True, {**DIR3, "dir3_tramitadora": ""})
    assert error.value.campo == "dir3_tramitadora"
    for malo in ("L0199990", "L019999011", "101999901", "L01-99901"):
        with pytest.raises(DatoInvalido, match="9 letras y cifras") as error:
            fe.cambiar_administracion(con, id_t, True, {**DIR3, "dir3_contable": malo})
        assert error.value.campo == "dir3_contable"
    assert con.execute("SELECT es_administracion FROM terceros WHERE id = ?", (id_t,)).fetchone()[0] == 0
    with pytest.raises(DatoInvalido, match="No existe"):
        fe.cambiar_administracion(con, "no-existe", True, DIR3)


def test_migracion_m65_y_compartimento(tmp_path, monkeypatch):
    from cerengest import entidad, esquema
    from cerengest import sincronizacion as sync
    from cerengest import sync_mapa as mapa

    monkeypatch.setattr(esquema, "VERSION_ACTUAL", 64)
    con, _ = entidad.crear_entidad(tmp_path, "m65", "M65", "comunidad_bienes")
    id_t = ter.crear_tercero(con, codigo="C_001", nombre="Ayuntamiento de Villaprueba", es_cliente=1)
    assert not con.execute("SELECT 1 FROM sqlite_master WHERE name = 'facturae'").fetchone()
    monkeypatch.setattr(esquema, "VERSION_ACTUAL", len(esquema.MIGRACIONES))
    assert esquema.migrar(con) >= 65
    t = con.execute("SELECT nombre, es_administracion, dir3_contable FROM terceros WHERE id = ?", (id_t,)).fetchone()
    assert tuple(t) == ("Ayuntamiento de Villaprueba", 0, None)                     # lo que había sigue, sin marca
    assert con.execute("SELECT count(*) FROM facturae").fetchone()[0] == 0
    assert "facturae" in sync.tablas_sincronizadas(con)
    assert mapa.sitio("facturae").modulo == "contabilidad"
    con.close()


def test_pantalla_del_cliente_guarda_los_codigos(con, entrar):
    from cerengest.web import crear_app

    id_t = ter.crear_tercero(con, nombre="Ayuntamiento de Villaprueba", es_cliente=1)
    c = entrar(crear_app(con))
    html = c.get(f"/terceros/{id_t}").get_data(as_text=True)
    assert "Administración pública (factura electrónica)" in html and "Oficina contable" in html
    assert "Órgano proponente (opcional)" in html
    r = c.post(f"/terceros/{id_t}/administracion", data={"_token": _token(html), "es_administracion": "on", **DIR3})
    assert r.status_code == 302
    html = c.get(f"/terceros/{id_t}").get_data(as_text=True)
    assert "Datos de administración pública guardados." in html and "oficina contable L01999901" in html
    # Un código mal escrito no se guarda y se dice cuál es.
    c.post(f"/terceros/{id_t}/administracion", data={"_token": _token(html), "es_administracion": "on", **DIR3,
                                                    "dir3_gestor": "MAL"})
    html = c.get(f"/terceros/{id_t}").get_data(as_text=True)
    assert "Órgano gestor: un código DIR3" in html
    assert con.execute("SELECT dir3_gestor FROM terceros WHERE id = ?", (id_t,)).fetchone()[0] == "L01999902"
