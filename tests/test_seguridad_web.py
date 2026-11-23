"""Seguridad de la web local: origen de los POST, vuelta a la página anterior, tamaño de subida y GET sin escrituras."""

import re

import pytest

from cerengest import aeat_extension as aeat
from cerengest.web import crear_app

HOST = {"Host": "127.0.0.1"}


@pytest.fixture
def web(tmp_path, copia_demo, entrar):
    con, recuperacion = copia_demo(tmp_path / "datos")
    app = crear_app(con, recuperacion, carpeta_recibidos=tmp_path / "recibidos")
    c = entrar(app)
    yield app, c, con
    con.close()


def _token(c, url="/personas"):
    return re.search(r'name="_token" value="([^"]+)"', c.get(url, headers=HOST).get_data(as_text=True)).group(1)


def _tecnicos(con):
    return con.execute("SELECT count(*) FROM tecnicos").fetchone()[0]


def test_post_desde_otro_origen_se_rechaza(web):
    _, c, con = web
    token, antes = _token(c), _tecnicos(con)
    for origen in ["http://malo.example.com", "null", "http://127.0.0.1:9999", "https://127.0.0.1"]:
        r = c.post("/tecnicos/nuevo", headers={**HOST, "Origin": origen}, data={"_token": token, "nombre": "Intruso"})
        assert r.status_code == 403, origen
    assert _tecnicos(con) == antes
    # Desde la propia aplicación (o sin cabecera Origin) sí.
    r = c.post("/tecnicos/nuevo", headers={**HOST, "Origin": "http://127.0.0.1"}, data={"_token": token, "nombre": "Ana"})
    assert r.status_code == 302 and _tecnicos(con) == antes + 1


def test_volver_solo_a_paginas_propias(web):
    _, c, _ = web
    token = _token(c)
    r = c.post("/tecnicos/nuevo", headers={**HOST, "Referer": "http://127.0.0.1/personas?x=1"},
               data={"_token": token, "nombre": "Uno"})
    assert r.headers["Location"].endswith("/personas?x=1")
    r = c.post("/tecnicos/nuevo", headers={**HOST, "Referer": "http://malo.example.com/robar"},
               data={"_token": token, "nombre": "Dos"})
    assert "malo" not in r.headers["Location"] and r.headers["Location"].endswith("/")


def test_subida_de_mas_de_40_mb(web):
    _, c, con = web
    token = _token(c, "/recibidos")
    import io

    grande = io.BytesIO(b"0" * (40 * 1024 * 1024 + 1))
    r = c.post("/recibidos/subir", headers=HOST, content_type="multipart/form-data",
               data={"_token": token, "archivos": (grande, "enorme.pdf")})
    assert r.status_code == 413 and "40 MB" in r.get_data(as_text=True)
    assert con.execute("SELECT count(*) FROM documentos_recibidos WHERE nombre = 'enorme.pdf'").fetchone()[0] == 0


def test_ningun_get_escribe(web, tmp_path):
    app, c, con = web
    def cambios():
        return con.execute("SELECT count(*) FROM sync_cambios").fetchone()[0]

    antes = cambios()
    recorridas = 0
    for regla in app.url_map.iter_rules():
        if "GET" not in regla.methods or regla.arguments or regla.endpoint == "static":
            continue
        r = c.get(regla.rule, headers=HOST)
        assert r.status_code < 500, (regla.rule, r.status_code)
        recorridas += 1
    assert recorridas >= 25
    assert cambios() == antes


def test_la_clave_de_la_extension_se_crea_al_arrancar(tmp_path, copia_demo, entrar):
    con, _ = copia_demo(tmp_path / "datos")
    try:
        con.execute("DELETE FROM metadatos WHERE clave = ?", (aeat.CLAVE,))
        assert aeat.clave(con) is None
        c = entrar(crear_app(con))
        clave = aeat.clave(con)
        assert clave
        assert clave in c.get("/contabilidad/facturas/extension", headers=HOST).get_data(as_text=True)
        assert aeat.clave(con) == clave
    finally:
        con.close()


def test_clave_de_recuperacion_en_su_pantalla(web):
    _, c, _ = web
    inicio = c.get("/", headers=HOST).get_data(as_text=True)
    assert "Ver la clave de recuperación" in inicio
    pantalla = c.get("/clave-de-recuperacion", headers=HOST).get_data(as_text=True)
    clave = re.search(r'<code style="font-size:16px">([^<]+)</code>', pantalla).group(1)
    assert clave not in inicio
    # Se puede volver a ver mientras no se diga que está guardada.
    assert clave in c.get("/clave-de-recuperacion", headers=HOST).get_data(as_text=True)
    r = c.post("/clave-de-recuperacion", headers=HOST, data={"_token": _token(c)})
    assert r.status_code == 302
    assert clave not in c.get("/clave-de-recuperacion", headers=HOST).get_data(as_text=True)
    assert "Ver la clave de recuperación" not in c.get("/", headers=HOST).get_data(as_text=True)


def test_excel_sin_formulas_ajenas(con, tmp_path):
    from openpyxl import Workbook, load_workbook

    from cerengest import copias, excel
    from cerengest import migracion as mig
    from cerengest.terceros import crear_tercero

    malo = '=HYPERLINK("http://x.example.com","pulsa")'
    crear_tercero(con, nombre=malo, es_cliente=1)
    destino = copias.exportar_excel(con, tmp_path / "exportacion.xlsx")
    hoja = load_workbook(destino)["terceros"]
    celdas = [c for fila in hoja.iter_rows() for c in fila if c.value == malo]
    assert celdas and all(c.data_type == "s" for c in celdas)

    # El informe de la migración, igual.
    informe = mig.Informe()
    informe.aviso("revisar", "CLIENTES", 1, "=1+1")
    hoja = load_workbook(mig.guardar_informe(informe, tmp_path / "informe.xlsx"))["Avisos"]
    assert hoja["D2"].value == "=1+1" and hoja["D2"].data_type == "s"

    # Y la función común: los números siguen siendo números.
    libro = Workbook()
    excel.anadir_fila(libro.active, ["=SUMA(A1)", 12.5, None, "texto"])
    tipos = [c.data_type for c in libro.active[1]]
    assert tipos[0] == "s" and tipos[1] == "n" and tipos[3] == "s"


def test_api_de_la_extension_sin_cache_ni_cors(web):
    _, c, con = web
    clave = aeat.clave(con)
    r = c.get("/api/aeat/proformas", headers={**HOST, "X-CerenGEST-Clave": clave, "Origin": "http://malo.example.com"})
    assert r.status_code == 200
    assert r.headers["Cache-Control"] == "no-store"
    assert not any(k.lower().startswith("access-control-") for k in r.headers.keys())
    # Una página web no puede preguntar antes («preflight») para que se le deje leer.
    r = c.open("/api/aeat/proformas", method="OPTIONS",
               headers={**HOST, "Origin": "http://malo.example.com", "Access-Control-Request-Method": "GET",
                        "Access-Control-Request-Headers": "X-CerenGEST-Clave"})
    assert not any(k.lower().startswith("access-control-") for k in r.headers.keys())
    # Sin la clave, nada.
    assert c.get("/api/aeat/proformas", headers=HOST).status_code == 401
