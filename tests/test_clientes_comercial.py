"""P19, tarea 2: posibles clientes y acciones comerciales."""

import re
from datetime import date

import pytest

from cerengest import clientes_comercial as cc
from cerengest import expedientes as exp
from cerengest import terceros as ter
from cerengest.bd import nuevo_id, transaccion
from cerengest.web import crear_app

HOY = date(2026, 11, 24)


def _accion(con, clase, titulo, fecha, id_t, estado="pendiente", visibilidad="estudio", usuario="david"):
    with transaccion(con):
        con.execute("""INSERT INTO agenda_eventos (id, clase, titulo, fecha, tercero_id, estado, visibilidad, usuario_id,
                       creado, modificado) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'x', 'x')""",
                    (nuevo_id(), clase, titulo, fecha, id_t, estado, visibilidad, usuario))


def test_estado_comercial(con):
    posible = ter.crear_tercero(con, nombre="Posible SL", posible_cliente=1)
    proveedor = ter.crear_tercero(con, nombre="Proveedor SL", es_proveedor=1)
    assert cc.estado(con, posible, 2026) == "posible"
    assert cc.estado(con, proveedor, 2026) is None
    assert [t["id"] for t in cc.posibles(con)] == [posible]
    # Con su primer expediente deja de ser «posible»: es cliente si el encargo está en curso ese año…
    e = exp.crear_expediente(con, "E26_001", "Primero", cliente_id=posible)
    with transaccion(con):
        con.execute("UPDATE expedientes SET estado = 'encargo', fecha_encargo = '2026-03-01' WHERE id = ?", (e,))
    assert cc.estado(con, posible, 2026) == "cliente" and cc.posibles(con) == []
    # …y antiguo cuando ya no tiene ninguno en curso.
    with transaccion(con):
        con.execute("UPDATE expedientes SET fecha_fin = '2026-06-30' WHERE id = ?", (e,))
    assert cc.estado(con, posible, 2027) == "antiguo"


def test_un_posible_sale_en_el_buscador_de_clientes(con):
    ter.crear_tercero(con, nombre="Futura Promotora", posible_cliente=1)
    assert [t["nombre"] for t in ter.buscar(con, "futura", tipo="clientes")] == ["Futura Promotora"]
    assert ter.buscar(con, "futura", tipo="proveedores") == []


def test_acciones_comerciales_hechas_y_proxima(con):
    t = ter.crear_tercero(con, nombre="Cliente con llamadas", es_cliente=1)
    _accion(con, "llamada", "Primera llamada", "2026-10-01", t, estado="hecha")
    _accion(con, "reunion", "Reunión pasada sin marcar", "2026-11-10", t)
    _accion(con, "visita", "Visita a la parcela", "2026-12-02", t)
    _accion(con, "llamada", "Llamada después", "2026-12-20", t)
    _accion(con, "recordatorio", "No es acción comercial", "2026-11-30", t)
    _accion(con, "llamada", "Anulada", "2026-11-26", t, estado="anulada")
    _accion(con, "llamada", "Privada de otro", "2026-11-25", t, visibilidad="privado", usuario="otro")
    a = cc.acciones(con, t, "david", HOY)
    assert [x["titulo"] for x in a["hechas"]] == ["Reunión pasada sin marcar", "Primera llamada"]
    assert a["proxima"]["titulo"] == "Visita a la parcela"
    assert [x["titulo"] for x in a["pendientes"]] == ["Visita a la parcela", "Llamada después"]


@pytest.fixture
def web(tmp_path, copia_demo, entrar):
    con, _ = copia_demo(tmp_path / "datos")
    app = crear_app(con, carpeta_recibidos=tmp_path / "recibidos")
    c = entrar(app)
    yield c, con
    con.close()


def _token(c, url="/terceros"):
    return re.search(r'name="_token" value="([^"]+)"', c.get(url).get_data(as_text=True)).group(1)


def test_web_alta_de_un_posible_y_su_ficha(web):
    c, con = web
    r = c.post("/terceros/nuevo", data={"_token": _token(c), "nombre": "Promociones Futuras SL", "es_cliente": "on",
                                        "posible_cliente": "on"})
    assert r.status_code == 302
    t = con.execute("SELECT * FROM terceros WHERE nombre = 'Promociones Futuras SL'").fetchone()
    assert (t["posible_cliente"], t["es_cliente"]) == (1, 0)
    assert "Promociones Futuras SL" in c.get("/terceros?tipo=posibles").get_data(as_text=True)
    _accion(con, "llamada", "Llamar para ofrecer el CEE", date.today().isoformat(), t["id"])
    html = c.get(f"/terceros/{t['id']}").get_data(as_text=True)
    assert "Posible cliente" in html and "Acciones comerciales" in html and "Llamar para ofrecer el CEE" in html
    html = c.get(f"/agenda/anotacion/nueva?tercero={t['id']}").get_data(as_text=True)
    assert f'value="{t["id"]}"' in html and "Promociones Futuras SL" in html
