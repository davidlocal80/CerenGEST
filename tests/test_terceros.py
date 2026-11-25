

def test_desplegables_separados_y_alta_rapida(con):
    """P3B: clientes y proveedores separados; alta de un proveedor desde el desplegable sin duplicar."""
    from cerengest import terceros as t

    cli = t.crear_tercero(con, nombre="Ana Cliente", es_cliente=1)
    t.crear_tercero(con, nombre="Papelería Ana", es_proveedor=1)
    assert [x["nombre"] for x in t.buscar(con, "ana", tipo="clientes")] == ["Ana Cliente"]
    assert [x["nombre"] for x in t.buscar(con, "ana", tipo="proveedores")] == ["Papelería Ana"]
    assert len(t.buscar(con, "ana")) == 2
    nuevo = t.alta_rapida(con, "  Ferretería  López ", "proveedores")
    assert nuevo["nuevo"] and nuevo["nombre"] == "Ferretería López"
    assert t.buscar(con, "ferreteria", tipo="proveedores")[0]["id"] == nuevo["id"]
    # un cliente que pasa a ser proveedor no se duplica
    mismo = t.alta_rapida(con, "ana cliente", "proveedores")
    assert mismo == {"id": cli, "nombre": "Ana Cliente", "nuevo": False}
    assert [x["id"] for x in t.buscar(con, "ana cliente", tipo="proveedores")] == [cli]
    import pytest

    with pytest.raises(t.DatoInvalido):
        t.alta_rapida(con, " ", "proveedores")


def test_cada_campo_de_tercero_dice_si_es_cliente_o_proveedor():
    from cerengest import operaciones as op

    for tipo, t in op.TIPOS.items():
        for c in t["campos"]:
            if c.clase == "tercero":
                esperado = "proveedores" if "Proveedor" in c.etiqueta else "clientes"
                assert c.tercero_tipo == esperado, (tipo, c.etiqueta)


def test_alta_rapida_desde_la_web(tmp_path, copia_demo, entrar):
    import re

    from cerengest.web import crear_app

    con, rec = copia_demo(tmp_path)
    c = entrar(crear_app(con, rec))
    h = {"Host": "127.0.0.1"}
    html = c.get("/contabilidad/operacion/gasto_factura", headers=h).get_data(as_text=True)
    assert 'data-tipo="proveedores"' in html and "data-alta=" in html
    token = re.search(r'name="_token" value="([^"]+)"', html)[1]
    r = c.post("/terceros/alta-rapida", data={"_token": token, "nombre": "Imprenta Nueva", "tipo": "proveedores"},
               headers=h)
    assert r.status_code == 200 and r.get_json()["nuevo"]
    assert c.post("/terceros/alta-rapida", data={"_token": token, "nombre": "", "tipo": "proveedores"},
                  headers=h).status_code == 400


def test_ficha_del_cliente_con_sus_datos(tmp_path, copia_demo, entrar):
    """P4: expedientes, presupuestos, facturas con lo pendiente y proformas del cliente; cada bloque con su permiso."""
    from cerengest import usuarios as us
    from cerengest.web import crear_app

    con, rec = copia_demo(tmp_path)
    app = crear_app(con, rec)
    c = entrar(app)
    h = {"Host": "127.0.0.1"}
    cliente = con.execute("SELECT e.cliente_id FROM expedientes e WHERE e.codigo = 'E26_002'").fetchone()[0]
    html = c.get(f"/terceros/{cliente}", headers=h).get_data(as_text=True)
    assert "<h2>Expedientes</h2>" in html and "<h2>Presupuestos</h2>" in html
    assert "Facturas emitidas y lo que falta por cobrar" in html and "F26_001" in html
    # la asesoría (solo contabilidad e impuestos) no llega a la ficha del cliente
    us.crear(con, "gestoria", "Asesoría", "asesoria")
    import re
    token = re.search(r'name="_token" value="([^"]+)"', c.get("/mi-contrasena", headers=h).get_data(as_text=True))[1]
    us.fijar_contrasena(con, "gestoria", "contraseña de la asesoría")
    c.post("/quien", headers=h, data={"_token": token, "usuario": "gestoria", "contrasena": "contraseña de la asesoría"})
    assert c.get(f"/terceros/{cliente}", headers=h).status_code == 403
