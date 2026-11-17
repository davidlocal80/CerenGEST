"""Tras una acción se vuelve a la misma pantalla y bloque (P3B, tarea 1)."""

import re

import pytest

H = {"Host": "127.0.0.1"}


@pytest.fixture
def web(tmp_path, copia_demo, entrar):
    from cerengest.web import crear_app

    con, rec = copia_demo(tmp_path)
    c = entrar(crear_app(con, rec))
    token = re.search(r'name="_token" value="([^"]+)"', c.get("/mi-contrasena", headers=H).get_data(as_text=True))[1]
    e = con.execute("SELECT id FROM expedientes WHERE codigo = 'E26_001'").fetchone()[0]
    return c, con, token, e


def test_las_acciones_vuelven_a_la_misma_pantalla_y_bloque(web):
    c, con, token, e = web
    persona = con.execute("SELECT id FROM personas_equipo LIMIT 1").fetchone()[0]
    origen = f"http://127.0.0.1/expedientes/{e}?bloque=planificacion"
    acciones = [
        (f"/expedientes/{e}/estado", {"estado": "encargo"}),
        (f"/expedientes/{e}/plazo", {"responsable_id": persona, "fecha_entrega": "2027-01-15"}),
        ("/horas", {"fecha": "2026-01-02", "horas": "1", "destino": f"e:{e}", "persona_id": persona}),
        ("/calculadora/tarea", {"nombre": "Tarea de prueba", "horas_fijas": "1"}),
        ("/calculadora/coste/indirecto", {"anio": "2025", "concepto": "Prueba", "importe": "10",
                                          "periodicidad": "anual"}),
        ("/personas/festivos", {"fecha": "2029-05-02", "nombre": "Fiesta"}),
    ]
    for ruta, datos in acciones:
        r = c.post(ruta, data={"_token": token, **datos}, headers={**H, "Referer": origen})
        assert r.status_code == 302, ruta
        assert r.headers["Location"] == origen, (ruta, r.headers["Location"])


def test_los_avisos_salen_arriba_y_se_pueden_cerrar(web):
    c, con, token, e = web
    r = c.post(f"/expedientes/{e}/estado", data={"_token": token, "estado": "encargo"},
               headers={**H, "Referer": f"http://127.0.0.1/expedientes/{e}"}, follow_redirects=True)
    html = r.get_data(as_text=True)
    assert 'class="avisos-arriba"' in html and "cerrar-aviso" in html and "Estado cambiado." in html


def test_una_operacion_no_vuelve_fuera_de_la_aplicacion(web):
    c, con, token, e = web
    datos = {"fecha": "2026-03-02", "concepto": "Papelería", "total": "12,10", "iva_pct": "21", "tipo_gasto": "600",
             "grupo": "comunes", "banco": "banco"}
    r = c.post("/contabilidad/operacion/gasto_factura", headers=H,
               data={"_token": token, "accion": "apuntar", "_volver": "https://malo.example.com/", **datos})
    assert r.status_code == 302 and "malo.example.com" not in r.headers["Location"]
    r = c.post("/contabilidad/operacion/gasto_factura", headers=H,
               data={"_token": token, "accion": "apuntar", "_volver": "/contabilidad/movimientos?x=1", **datos})
    assert r.headers["Location"].endswith("/contabilidad/movimientos?x=1")


def test_enlace_a_la_aplicacion_de_facturacion_de_la_aeat(web):
    from cerengest import documentos as docs

    c, con, token, e = web
    html = c.get("/contabilidad/facturas", headers=H).get_data(as_text=True)
    assert docs.URL_VERIFACTU in html and 'target="_blank"' in html
    docs.guardar_datos_estudio(con, url_verifactu="https://sede.agenciatributaria.gob.es/otra")
    assert "https://sede.agenciatributaria.gob.es/otra" in c.get("/contabilidad/facturas", headers=H).get_data(as_text=True)
    with pytest.raises(Exception, match="https://"):
        docs.guardar_datos_estudio(con, url_verifactu="javascript:alert(1)")
