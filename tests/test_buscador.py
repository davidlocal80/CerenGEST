"""Buscador general (P4, tarea 4)."""

from cerengest import buscador
from cerengest import expedientes as exp
from cerengest import usuarios as us

H = {"Host": "127.0.0.1"}


def test_busca_por_partes_de_la_direccion_y_respeta_los_permisos(tmp_path, copia_demo, entrar):
    from cerengest.web import crear_app

    con, rec = copia_demo(tmp_path)
    c = entrar(crear_app(con, rec))                                   # crea el usuario «david»
    e1 = con.execute("SELECT id FROM expedientes WHERE codigo = 'E26_001'").fetchone()[0]
    exp.fijar_dato(con, e1, "emplazamiento.direccion", "Calle Olivo 12")
    r = buscador.buscar(con, "olivo ogijares", "david")             # una palabra de la dirección y otra del título
    assert [e["codigo"] for e in r["expedientes"]] == ["E26_001"]
    assert not buscador.buscar(con, "olivo granada", "david")["expedientes"]
    r = buscador.buscar(con, "OLIVO", "david")
    assert [e["codigo"] for e in r["expedientes"]] == ["E26_001"]
    assert buscador.buscar(con, "f26_001", "david")["facturas"]
    assert buscador.buscar(con, "maria lopez", "david")["terceros"]
    html = c.get("/buscar?q=olivo", headers=H).get_data(as_text=True)
    assert "E26_001" in html and 'class="buscador-general"' in html
    assert "Nada con" in c.get("/buscar?q=zzzz", headers=H).get_data(as_text=True)
    # colaborador: solo su expediente asignado, ni clientes ni facturas
    us.crear(con, "colab", "Colaborador", "colaborador")
    us.asignar_expediente(con, "colab", e1)
    r = buscador.buscar(con, "e26", "colab")
    assert [e["codigo"] for e in r["expedientes"]] == ["E26_001"]
    assert not r["terceros"] and not r["facturas"] and not r["presupuestos"]
