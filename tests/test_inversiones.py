"""P25, tarea 8: inversiones de una persona o de una pareja o familia (aportaciones, retiradas, valor y rendimientos)."""

from __future__ import annotations

import re

import pytest

from cerengest import contabilidad as cont
from cerengest import documentos as docs
from cerengest import grupo, grupo_reparto, persona, renta
from cerengest import imputaciones as imp
from cerengest import inversiones as inv
from cerengest import operaciones as op
from cerengest.bd import id_fijo
from cerengest.terceros import DatoInvalido
from cerengest.web import crear_app

CAT = lambda clave: id_fijo("categoria_personal", clave)      # noqa: E731


def _token(html: str) -> str:
    return re.search(r'name="_token" value="([^"]+)"', html).group(1)


@pytest.fixture
def yo(con_persona):
    docs.guardar_datos_estudio(con_persona, nombre="Ana Apellido", nif="12345678Z")
    return con_persona


def test_meter_y_sacar_dinero_con_la_ganancia_del_banco(yo):
    fondo = inv.crear(yo, "Fondo indexado", "fondo", "Gestora")
    op.apuntar(yo, "inversion_aporta", {"fecha": "2026-01-10", "inversion": fondo, "importe": "1.000", "banco": "banco"})
    op.apuntar(yo, "inversion_aporta", {"fecha": "2026-02-10", "inversion": fondo, "importe": "500", "banco": "banco"})
    assert cont.saldo(yo, "250") == 150000 and cont.saldo(yo, "550") == 0         # no es un gasto
    # vende por 700 que entran en el banco; el banco dice 120 de ganancia y retiene 22,80
    id_op = op.apuntar(yo, "inversion_retira", {"fecha": "2026-06-01", "inversion": fondo, "importe": "700",
                                                "banco": "banco", "ganancia": "120", "retencion": "22,80"})
    r = inv.resumen(yo, fondo)
    # sale de lo invertido: 700 + 22,80 − 120 = 602,80
    assert (r["aportado"], r["retirado"], r["invertido"], r["ganancias"]) == (150000, 70000, 150000 - 60280, 12000)
    assert cont.saldo(yo, "250") == 150000 - 60280
    assert cont.saldo(yo, "550") == -(70000 - 60280)                    # lo personal gana 97,20 (120 − 22,80)
    # un dividendo de esa inversión
    op.apuntar(yo, "ingreso_personal", {"fecha": "2026-07-01", "importe": "81", "retencion": "19",
                                        "categoria": CAT("dividendos"), "banco": "banco", "inversion": fondo})
    assert inv.resumen(yo, fondo)["rendimientos"] == 10000
    # para la renta
    v = inv.ganancias_del_anio(yo, 2026)
    assert (v["ganancias"], v["perdidas"]) == (12000, 0)
    assert renta.resumen(yo, 2026)["inversiones"]["ganancias"] == 12000
    op.deshacer(yo, id_op, "error")
    assert inv.ganancias_del_anio(yo, 2026)["ganancias"] == 0


def test_una_perdida_y_el_valor(yo):
    acciones = inv.crear(yo, "Acciones", "acciones")
    op.apuntar(yo, "inversion_aporta", {"fecha": "2026-01-10", "inversion": acciones, "importe": "1.000",
                                        "banco": "banco"})
    op.apuntar(yo, "inversion_retira", {"fecha": "2026-03-10", "inversion": acciones, "importe": "800",
                                        "banco": "banco", "perdida": "200"})
    assert inv.resumen(yo, acciones)["invertido"] == 0 and cont.saldo(yo, "250") == 0
    assert cont.saldo(yo, "550") == 20000                                 # lo personal pierde 200
    assert inv.ganancias_del_anio(yo, 2026)["perdidas"] == 20000
    inv.anotar_valor(yo, acciones, "2026-04-01", "0")
    assert inv.resumen(yo, acciones)["valor"] == 0
    inv.cerrar(yo, acciones)
    with pytest.raises(DatoInvalido, match="cerrada"):
        op.apuntar(yo, "inversion_aporta", {"fecha": "2026-05-01", "inversion": acciones, "importe": "1",
                                            "banco": "banco"})


def test_errores(yo, con):
    fondo = inv.crear(yo, "Fondo", "fondo")
    with pytest.raises(DatoInvalido, match="Ya hay"):
        inv.crear(yo, "fondo", "otra")
    with pytest.raises(DatoInvalido, match="Elige la inversión"):
        op.apuntar(yo, "inversion_aporta", {"fecha": "2026-01-10", "importe": "10", "banco": "banco"})
    with pytest.raises(DatoInvalido, match="no las dos"):
        op.apuntar(yo, "inversion_retira", {"fecha": "2026-01-10", "inversion": fondo, "importe": "10",
                                            "banco": "banco", "ganancia": "1", "perdida": "1"})
    with pytest.raises(DatoInvalido, match="no saldría nada"):
        op.apuntar(yo, "inversion_retira", {"fecha": "2026-01-10", "inversion": fondo, "importe": "10",
                                            "banco": "banco", "ganancia": "10"})
    # sacar más de lo aportado avisa (no lo impide: puede faltar apuntar algo)
    plan = op.preparar(yo, "inversion_retira", {"fecha": "2026-01-10", "inversion": fondo, "importe": "10",
                                                "banco": "banco"})
    assert plan.avisos and "solo constan" in plan.avisos[0]
    with pytest.raises(DatoInvalido, match="persona o de una pareja"):
        inv.crear(con, "En la comunidad", "fondo")
    assert "inversion_aporta" not in persona.tipos_operacion(con)               # la comunidad no cambia


def test_plan_de_pensiones_avisa_en_la_renta(yo):
    plan = inv.crear(yo, "Plan", "plan_pensiones")
    op.apuntar(yo, "inversion_aporta", {"fecha": "2026-12-01", "inversion": plan, "importe": "1.500", "banco": "banco"})
    r = renta.resumen(yo, 2026)
    assert r["inversiones"]["planes_pensiones"] == 150000
    assert any("planes de pensiones" in a for a in r["avisos"])


def test_lo_vendido_por_la_pareja_llega_a_cada_miembro(con_grupo):
    ana = op.nuevo_socio(con_grupo, "Ana", "50")
    op.cambiar_bolsa(con_grupo, ana, nif="12345678Z")
    op.nuevo_socio(con_grupo, "Luis", "50")
    fondo = inv.crear(con_grupo, "Fondo común", "fondo")
    op.apuntar(con_grupo, "inversion_aporta", {"fecha": "2026-01-10", "inversion": fondo, "importe": "1.000",
                                               "banco": "banco"})
    op.apuntar(con_grupo, "inversion_retira", {"fecha": "2026-05-10", "inversion": fondo, "importe": "1.101",
                                               "banco": "banco", "ganancia": "101"})
    d = imp.datos_imputacion(con_grupo, ana, 2026, "0A")
    assert (d["ganancias"], d["perdidas"]) == (5050, 0)                 # la mitad de 101
    assert grupo_reparto.para_la_renta(con_grupo, 2026)["ganancias"] == 10100
    assert grupo.identificador(con_grupo) == d["comunidad"]["nif"]


def test_migracion_m85(tmp_path, monkeypatch, almacen_memoria):
    from cerengest import entidad, esquema

    for tipo, con_cuenta in (("persona_fisica", True), ("comunidad_bienes", False)):
        monkeypatch.setattr(esquema, "VERSION_ACTUAL", 84)
        con, _ = entidad.crear_entidad(tmp_path / tipo, f"m85-{tipo[:4]}", "M85", tipo)
        monkeypatch.setattr(esquema, "VERSION_ACTUAL", len(esquema.MIGRACIONES))
        assert esquema.migrar(con) >= 85
        assert bool(con.execute("SELECT 1 FROM cuentas WHERE codigo = '250'").fetchone()) is con_cuenta
        assert bool(con.execute("SELECT 1 FROM bolsas WHERE codigo = 'inversiones'").fetchone()) is con_cuenta
        con.close()


def test_pantallas_de_inversiones(yo, entrar):
    c = entrar(crear_app(yo))
    html = c.get("/economia/inversiones").get_data(as_text=True)
    assert "Ninguna inversión apuntada" in html
    r = c.post("/economia/inversiones", data={"_token": _token(html), "nombre": "Depósito", "clase": "deposito"})
    assert r.status_code == 302
    [x] = inv.lista(yo)
    url = f"/economia/inversiones/{x['inversion']['id']}"
    html = c.get(url).get_data(as_text=True)
    assert "Anotar lo que vale" in html
    c.post(url, data={"_token": _token(html), "accion": "valor", "fecha": "2026-03-01", "valor": "1.010,00"})
    assert inv.resumen(yo, x["inversion"]["id"])["valor"] == 101000
    html = c.get(f"/contabilidad/operacion/inversion_aporta?inversion={x['inversion']['id']}").get_data(as_text=True)
    assert "Meto dinero en una inversión" in html and "Depósito" in html
    assert "De qué inversión" in c.get("/contabilidad/operacion/ingreso_personal").get_data(as_text=True)
    c.post(url, data={"_token": _token(html), "accion": "cerrar"})
    assert inv.obtener(yo, x["inversion"]["id"])["estado"] == "cerrada"
    for u in ("/economia/inversiones?todas=1", "/economia/renta?anio=2026", "/ayuda/economia"):
        assert c.get(u).status_code == 200, u
    assert c.get("/economia/inversiones/no-existe").status_code == 404
