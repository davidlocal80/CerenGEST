"""P7, tarea 3: plan de cuentas por bloques, subcuentas del PGC de pymes."""

import re

import pytest

from cerengest import operaciones as op
from cerengest import plan_cuentas as pc
from cerengest.contabilidad import Linea, registrar_asiento
from cerengest.terceros import DatoInvalido


def test_cuadro_del_pgc_de_pymes():
    cuadro = pc.pgc()
    assert len(cuadro) > 250
    assert all(re.fullmatch(r"[1-7]\d\d", c) for c in cuadro)
    assert cuadro["705"]["tipo"] == "ingreso" and cuadro["572"]["tipo"] == "activo"
    assert cuadro["170"]["tipo"] == "pasivo" and cuadro["129"]["tipo"] == "patrimonio"
    assert {"tipo"} <= set(cuadro["662"]) and cuadro["662"]["nombre"] == "Intereses de deudas"
    assert {c["tipo"] for c in cuadro.values()} <= {"activo", "pasivo", "patrimonio", "ingreso", "gasto"}


def test_las_cuentas_que_usa_cerengest_cuelgan_del_cuadro(con):
    cuadro = pc.pgc()
    sin = [c for (c,) in con.execute("SELECT codigo FROM cuentas") if c[:3] not in cuadro]
    assert sin == []


def test_alta_de_subcuentas(con):
    assert pc.alta_subcuenta(con, "629", "Cuotas del colegio") == "6293"      # 6291, 6292 y 6295 ya existen
    assert pc.alta_subcuenta(con, "629", "Formación") == "6294"
    assert pc.alta_subcuenta(con, "662", "Intereses del préstamo ICO") == "6621"   # 662 no estaba: tipo del cuadro
    assert con.execute("SELECT tipo FROM cuentas WHERE codigo = '6621'").fetchone()[0] == "gasto"
    with pytest.raises(DatoInvalido, match="tres cifras"):
        pc.alta_subcuenta(con, "62", "Mal")
    with pytest.raises(DatoInvalido, match="nombre"):
        pc.alta_subcuenta(con, "629", " ")
    for n in range(7):
        pc.alta_subcuenta(con, "625", f"Seguro {n}")
    assert pc.alta_subcuenta(con, "625", "Seguro 8") == "6258"
    assert pc.alta_subcuenta(con, "625", "Seguro 9") == "6259"
    assert pc.alta_subcuenta(con, "625", "Seguro 10") == "62510"


def test_renombrar_y_desactivar(con):
    pc.renombrar(con, "629", "Otros servicios y cuotas")
    assert con.execute("SELECT nombre FROM cuentas WHERE codigo = '629'").fetchone()[0] == "Otros servicios y cuotas"
    pc.activar(con, "627", False)
    with pytest.raises(DatoInvalido, match="desactivada"):
        registrar_asiento(con, "2026-05-01", "x", [Linea("627", debe_cent=100), Linea("570", haber_cent=100)])
    pc.activar(con, "627", True)
    registrar_asiento(con, "2026-05-01", "x", [Linea("627", debe_cent=100), Linea("570", haber_cent=100)])
    with pytest.raises(DatoInvalido, match="movimientos"):
        pc.activar(con, "627", False)
    with pytest.raises(DatoInvalido, match="nombre"):
        pc.renombrar(con, "627", "")


def test_bloques_sin_bancos_ni_socios(con):
    op.nuevo_banco(con, "Arquia")
    op.nuevo_socio(con, "Socia A", 50)
    codigos = [c["codigo"] for g in pc.cuentas_por_grupos(con) for c in g["cuentas"]]
    assert "705" in codigos and "430" in codigos
    assert not any(c.startswith(("572", "551", "557", "118")) for c in codigos)
    assert [g["grupo"] for g in pc.cuentas_por_grupos(con)] == sorted(g["grupo"] for g in pc.cuentas_por_grupos(con))


def test_pantalla_del_plan_de_cuentas(con, entrar):
    from cerengest.web import crear_app

    app = crear_app(con)
    c = entrar(app)
    html = c.get("/configuracion/plan-de-cuentas").get_data(as_text=True)
    assert "Plan de cuentas" in html and "no está obligada" in html and "Bancos y caja" in html
    token = re.search(r'name="_token" value="([^"]+)"', html).group(1)
    c.post("/configuracion/plan-de-cuentas", data={"_token": token, "accion": "subcuenta", "padre": "629",
                                                   "nombre_subcuenta": "Cuotas del colegio"})
    assert con.execute("SELECT nombre FROM cuentas WHERE codigo = '6293'").fetchone()[0] == "Cuotas del colegio"
    registrar_asiento(con, "2026-05-01", "x", [Linea("627", debe_cent=100), Linea("570", haber_cent=100)])
    datos = {"_token": token, "accion": "cuentas", "cuenta:6293": "Cuotas colegiales", "cuenta:627": "Publicidad",
             "activa_cuenta:627": "1"}          # 6293 sin marcar: deja de usarse
    c.post("/configuracion/plan-de-cuentas", data=datos)
    filas = dict(con.execute("SELECT codigo, activa FROM cuentas WHERE codigo IN ('6293', '627')").fetchall())
    assert filas == {"6293": 0, "627": 1}
    assert con.execute("SELECT nombre FROM cuentas WHERE codigo = '6293'").fetchone()[0] == "Cuotas colegiales"
    # la cuenta con movimientos no se puede desmarcar: la pantalla manda un oculto, y si no, da error
    r = c.post("/configuracion/plan-de-cuentas", data={"_token": token, "accion": "cuentas", "cuenta:627": "Publicidad"},
               follow_redirects=True)
    assert "tiene movimientos" in r.get_data(as_text=True)
    assert con.execute("SELECT activa FROM cuentas WHERE codigo = '627'").fetchone()[0] == 1
