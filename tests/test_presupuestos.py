from datetime import date
from decimal import Decimal as D

import pytest

from cerengest import calculadora as calc
from cerengest import expedientes as exp
from cerengest import presupuestos as pres
from cerengest.calculadora import Entrada
from cerengest.terceros import DatoInvalido

# ITE: 59,3 h de trabajo + 12 h de viaje (4 viajes a 120 km) = 71,3 h → base 4.180 €
EJEMPLO = Entrada(tipo="IEE_ITE", modo="horas", horas_totales=D("59.3"), km_ida=D(120))


@pytest.fixture
def expediente(con):
    return exp.crear_expediente(con, "E26_050", "IEE C/ Barbieri", procedencia="Administrador de fincas")


def _p(con, id_p):
    return con.execute("SELECT * FROM presupuestos WHERE id = ?", (id_p,)).fetchone()


def _e(con, id_e):
    return con.execute("SELECT * FROM expedientes WHERE id = ?", (id_e,)).fetchone()


def test_crear_guarda_calculo_congelado(con, expediente):
    id_p = pres.crear(con, expediente, EJEMPLO, fecha="2026-11-06")
    p = _p(con, id_p)
    assert (p["version"], p["estado"], p["base_cent"], p["total_cent"]) == (1, "borrador", 418000, 505780)
    assert p["horas_total"] == pytest.approx(71.3)
    assert _e(con, expediente)["tipo_encargo"] == "IEE_ITE"


def test_solo_el_borrador_se_recalcula(con, expediente):
    id_p = pres.crear(con, expediente, EJEMPLO, fecha="2026-11-06")
    pres.recalcular(con, id_p, Entrada(tipo="IEE_ITE", modo="horas", horas_totales=D(80), km_ida=D(120)))
    assert _p(con, id_p)["base_cent"] > 418000
    pres.enviar(con, id_p, "2026-11-07")
    with pytest.raises(DatoInvalido, match="nueva versión"):
        pres.recalcular(con, id_p, EJEMPLO)
    id_v2 = pres.nueva_version(con, id_p)
    assert (_p(con, id_v2)["version"], _p(con, id_v2)["estado"]) == (2, "borrador")


def test_aceptar_crea_hitos_y_pasa_a_encargo(con, expediente):
    v1 = pres.crear(con, expediente, EJEMPLO, fecha="2026-11-06")
    pres.enviar(con, v1)
    v2 = pres.nueva_version(con, v1)
    pres.aceptar(con, v2, "2026-11-20")
    assert _p(con, v1)["estado"] == "sustituido"
    assert _e(con, expediente)["estado"] == "encargo"
    assert _e(con, expediente)["importe_cent"] == _p(con, v2)["total_cent"]
    hitos = con.execute("SELECT * FROM hitos_facturacion WHERE expediente_id = ? ORDER BY orden", (expediente,)).fetchall()
    assert [h["nombre"] for h in hitos] == ["Aceptación del encargo (provisión de fondos)", "Entrega del trabajo"]
    assert [h["importe_cent"] for h in hitos] == [125400, 292600]
    assert sum(h["importe_cent"] for h in hitos) == _p(con, v2)["base_cent"]
    with pytest.raises(DatoInvalido):
        pres.aceptar(con, v2)


def test_rechazar_el_unico_rechaza_el_expediente(con, expediente):
    v1 = pres.crear(con, expediente, EJEMPLO)
    pres.enviar(con, v1)
    pres.rechazar(con, v1, motivo="caro")
    assert _e(con, expediente)["estado"] == "rechazado"
    assert "caro" in _p(con, v1)["notas"]


def test_pendientes_y_caducados(con, expediente):
    v1 = pres.crear(con, expediente, EJEMPLO, fecha="2026-10-01")
    pres.enviar(con, v1, "2026-10-01")
    assert [p["id"] for p in pres.pendientes_respuesta(con, 15, date(2026, 10, 20))] == [v1]
    assert pres.pendientes_respuesta(con, 15, date(2026, 10, 10)) == []
    assert pres.caducado(_p(con, v1), date(2026, 11, 5))
    assert not pres.caducado(_p(con, v1), date(2026, 10, 20))


def test_estadisticas(con, expediente):
    otro = exp.crear_expediente(con, "E26_051", "CEE piso", procedencia="Web")
    tercero = exp.crear_expediente(con, "E26_052", "Otro CEE", procedencia="Web")
    for e, aceptar in ((expediente, True), (otro, False), (tercero, True)):
        tipo = "IEE_ITE" if e == expediente else "CEE_PISO"
        id_p = pres.crear(con, e, Entrada(tipo=tipo, modo="horas", horas_totales=D(8)))
        pres.enviar(con, id_p)
        (pres.aceptar if aceptar else pres.rechazar)(con, id_p)
    from decimal import Decimal

    from cerengest import comercial

    est = comercial.datos(con)["grupos"]
    web = next(f for f in est["procedencia"] if f["clave"] == "Web")
    assert (web["decididos"], web["aceptados"], web["pct"]) == (2, 1, Decimal("50.0"))
    assert {f["clave"] for f in est["tipo"]} == {"IEE_ITE", "CEE_PISO"}


def test_eliminar_borrador(con, expediente):
    id_p = pres.crear(con, expediente, EJEMPLO, fecha="2026-11-06")
    assert pres.borrar(con, id_p) == expediente
    assert _p(con, id_p) is None
    enviado = pres.crear(con, expediente, EJEMPLO, fecha="2026-11-06")
    pres.enviar(con, enviado)
    with pytest.raises(DatoInvalido, match="Solo se puede eliminar un borrador"):
        pres.borrar(con, enviado)
