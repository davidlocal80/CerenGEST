"""Planificación de encargos (P3, C7c): reparto puro y datos de la base."""

import re
from datetime import date, timedelta
from decimal import Decimal

import pytest

from cerengest import calculadora as calc
from cerengest import carga_trabajo as ct
from cerengest import expedientes as exp
from cerengest import horas, personas
from cerengest import planificacion as pl
from cerengest import presupuestos as pres
from cerengest.terceros import DatoInvalido

LUNES = date(2027, 3, 1)          # lunes
D = Decimal


def _ana(**kw):
    return pl.Persona("ana", "Ana", D(40), **kw)


def _e(id_, horas, entrega=None, **kw):
    return pl.Encargo(id_, id_.upper(), id_, "ana", D(horas), fecha_entrega=entrega, **kw)


def test_dos_encargos_con_una_persona_por_fecha_de_entrega():
    a = _e("a", 60, date(2027, 4, 30))
    b = _e("b", 30, date(2027, 3, 12))
    plan = pl.planificar([_ana()], [a, b], LUNES)
    # b entrega antes: va primero. Semana 0: 30 h de b + 10 h de a. Semana 1: 40 h de a. Semana 2: 10 h de a.
    assert b.horas == {0: D(30)} and b.fin == date(2027, 3, 5) and b.aviso == "ok"
    assert a.horas == {0: D(10), 1: D(40), 2: D(10)} and a.inicio == LUNES and a.fin == date(2027, 3, 19)
    assert plan.carga("ana", 0) == 1 and plan.carga("ana", 2) == D("0.25") and plan.carga("ana", 5) == 0


def test_semana_con_festivo_y_ausencia():
    festivo = date(2027, 3, 2)
    vacaciones = {LUNES + timedelta(weeks=1, days=i) for i in range(5)}
    a = _e("a", 60)
    plan = pl.planificar([_ana(dias_libres=frozenset({festivo, *vacaciones}))], [a], LUNES)
    assert plan.cap("ana", 0) == 32 and plan.cap("ana", 1) == 0
    assert a.horas == {0: D(32), 2: D(28)} and a.fin == date(2027, 3, 19)


def test_expediente_sin_entrega_va_al_final_por_codigo_y_sin_aviso():
    c = _e("c", 10)
    b = _e("b", 10)
    a = _e("a", 10, date(2027, 6, 1))
    pl.planificar([_ana(pct_facturable=D("0.25"))], [c, b, a], LUNES)    # 10 h/semana
    assert [x.id for x in pl.cola([c, b, a], "ana")] == ["a", "b", "c"]
    assert (a.fin, b.fin, c.fin) == (date(2027, 3, 5), date(2027, 3, 12), date(2027, 3, 19))
    assert c.holgura is None and c.aviso is None


def test_retraso_y_ajustado():
    a = _e("a", 80, date(2027, 3, 10))            # acaba el viernes 12: 2 días tarde
    b = _e("b", 36, date(2027, 3, 24))            # acaba el viernes 19: 5 días de margen
    pl.planificar([_ana()], [a, b], LUNES)
    assert a.holgura == -2 and a.aviso == "retraso"
    assert b.fin == date(2027, 3, 19) and b.aviso == "ajustado"


def test_orden_manual_no_antes_horas_por_semana_y_paralelo():
    a = _e("a", 40, date(2027, 3, 5))
    b = _e("b", 40, date(2027, 6, 1), orden=1)                              # orden manual: va primero
    obra = _e("obra", 30, paralelo=True, horas_semana=D(5))                 # dirección de obra: 5 h/semana
    tarde = _e("tarde", 10, date(2027, 3, 5), no_antes=date(2027, 3, 17))  # no empieza antes del 17
    pl.planificar([_ana()], [a, b, obra, tarde], LUNES)
    assert obra.horas == {s: D(5) for s in range(6)}                        # avanza siempre, a su ritmo
    assert b.horas == {0: D(35), 1: D(5)}                                   # 40 − 5 de la obra
    assert a.horas == {1: D(30), 2: D(10)}
    assert tarde.inicio == date(2027, 3, 17) and tarde.horas == {2: D(10)}


def test_horas_por_semana_limitan_y_lo_que_sobra_pasa_al_siguiente():
    a = _e("a", 20, date(2027, 3, 5), horas_semana=D(10))
    b = _e("b", 100, date(2027, 9, 1))
    pl.planificar([_ana()], [a, b], LUNES)
    assert a.horas == {0: D(10), 1: D(10)} and b.horas[0] == 30


def test_provisional_va_detras_y_sin_responsable_no_se_planifica():
    p = _e("p", 10, date(2027, 3, 1), provisional=True)
    a = _e("a", 10, date(2027, 9, 1))
    huerfano = pl.Encargo("h", "H", "h", None, D(10))
    plan = pl.planificar([_ana(pct_facturable=D("0.25"))], [p, a, huerfano], LUNES)
    assert a.horas == {0: D(10)} and p.horas == {1: D(10)}
    assert plan.sin_responsable() == [huerfano] and huerfano.fin is None


def test_persona_sin_capacidad_no_acaba():
    a = _e("a", 10, date(2027, 3, 5))
    pl.planificar([pl.Persona("ana", "Ana", D(0))], [a], LUNES, horizonte=8)
    assert a.fin is None and a.aviso == "sin_fin"


def test_columnas_de_semanas_meses_y_trimestres():
    a = _e("a", 400, date(2027, 5, 14))
    plan = pl.planificar([_ana()], [a], LUNES)
    sem = pl.columnas(plan, "semanas")
    assert len(sem) == 16 and sem[0].etiqueta == "1/3" and sem[0].semanas == [0]
    meses = pl.columnas(plan, "meses")
    assert len(meses) == 12 and meses[0].etiqueta == "mar 27" and meses[0].semanas == [0, 1, 2, 3, 4]
    assert sum(pl.horas_en(a, m) for m in meses) == 400
    assert any(m.contiene(a.fecha_entrega) for m in meses)
    tri = pl.columnas(plan, "trimestres")
    assert len(tri) == 12 and tri[0].etiqueta == "1T 27" and tri[1].etiqueta == "2T 27"
    assert pl.porcentaje(pl.carga_en(plan, "ana", meses[0])) == 100


# --- Con la base ------------------------------------------------------------------------------

@pytest.fixture
def estudio(con):
    calc.cargar_configuracion_inicial(con)
    ana = horas.crear_persona(con, "Ana", horas_semana=40)
    return con, ana


def _encargo(con, codigo, horas_presup, responsable=None, **kw):
    e = exp.crear_expediente(con, codigo, codigo, tipo_encargo="CEE_PISO")
    p = pres.crear(con, e, calc.Entrada(tipo="CEE_PISO", modo="horas", horas_totales=D(horas_presup), **kw),
                   responsable_id=responsable)
    pres.enviar(con, p, "2027-02-01")
    return e, p


def test_horas_pendientes_y_correccion_a_mano(estudio):
    con, ana = estudio
    e, p = _encargo(con, "E27_001", 50, ana)
    pres.aceptar(con, p, "2027-02-10")
    horas_presup = D(str(con.execute("SELECT horas_total FROM presupuestos WHERE id = ?", (p,)).fetchone()[0]))
    horas.registrar(con, (date.today() - timedelta(days=2)).isoformat(), ana, 8, expediente_id=e)
    fila = lambda: con.execute("SELECT * FROM expedientes WHERE id = ?", (e,)).fetchone()  # noqa: E731
    assert ct.horas_pendientes(con, fila()) == horas_presup - 8
    exp.cambiar_planificacion(con, e, horas_faltan="20")
    assert fila()["horas_faltan_fecha"] == date.today().isoformat()
    horas.registrar(con, date.today().isoformat(), ana, 5, expediente_id=e)
    assert ct.horas_pendientes(con, fila()) == 15
    exp.cambiar_planificacion(con, e, horas_faltan="")
    assert fila()["horas_faltan"] is None and ct.horas_pendientes(con, fila()) == horas_presup - 13


def test_al_aceptar_se_propone_responsable_y_entrega(estudio):
    con, ana = estudio
    e, p = _encargo(con, "E27_002", 10, ana, plazo_semanas=D(4))
    pres.aceptar(con, p, "2027-02-10")
    f = con.execute("SELECT * FROM expedientes WHERE id = ?", (e,)).fetchone()
    assert f["responsable_id"] == ana and f["fecha_entrega"] == "2027-03-10" == f["fecha_entrega_inicial"]
    exp.cambiar_planificacion(con, e, fecha_entrega="2027-04-01")       # se amplía el plazo
    f = con.execute("SELECT * FROM expedientes WHERE id = ?", (e,)).fetchone()
    assert (f["fecha_entrega"], f["fecha_entrega_inicial"]) == ("2027-04-01", "2027-03-10")


def test_paralelo_exige_horas_por_semana(estudio):
    con, _ = estudio
    e, _ = _encargo(con, "E27_003", 10)
    with pytest.raises(DatoInvalido) as err:
        exp.cambiar_planificacion(con, e, plan_paralelo="1")
    assert err.value.campo == "plan_horas_semana"
    exp.cambiar_planificacion(con, e, plan_paralelo="1", plan_horas_semana="4")
    with pytest.raises(DatoInvalido):
        exp.cambiar_planificacion(con, e, responsable_id="no-existe")


def test_mover_en_la_cola(estudio):
    con, ana = estudio
    ids = []
    for i, entrega in enumerate(["2027-05-01", "2027-04-01", "2027-06-01"]):
        e, p = _encargo(con, f"E27_01{i}", 10, ana)
        pres.aceptar(con, p, "2027-02-10")
        exp.cambiar_planificacion(con, e, fecha_entrega=entrega)
        ids.append(e)
    cola = lambda: [x.exp_id for x in pl.cola(ct.encargos(con), ana)]  # noqa: E731
    assert cola() == [ids[1], ids[0], ids[2]]
    ct.mover(con, ids[2], "subir")
    assert cola() == [ids[1], ids[2], ids[0]]
    ct.mover(con, ids[1], "subir")                                      # ya es el primero: no cambia
    assert cola() == [ids[1], ids[2], ids[0]]
    ct.quitar_orden(con, ana)
    assert cola() == [ids[1], ids[0], ids[2]]


def test_criterio_de_aceptacion_40_horas_dos_encargos_y_vacaciones(estudio):
    """Una persona con 40 h semanales, dos encargos y una semana de vacaciones: plan coherente a mano."""
    con, ana = estudio
    hoy = date(2027, 3, 3)
    e1, p1 = _encargo(con, "E27_021", 60, ana)
    e2, p2 = _encargo(con, "E27_022", 30, ana)
    for e, p, entrega in ((e1, p1, "2027-03-26"), (e2, p2, "2027-03-12")):
        pres.aceptar(con, p, "2027-02-10")
        exp.cambiar_planificacion(con, e, fecha_entrega=entrega, horas_faltan=None)
    con.execute("UPDATE expedientes SET horas_faltan = CASE id WHEN ? THEN 60 ELSE 30 END,"
                " horas_faltan_fecha = '2027-03-01'", (e1,))
    personas.anadir_ausencia(con, ana, "2027-03-08", "2027-03-12", "vacaciones")
    plan = ct.plan(con, hoy)
    porid = {x.id: x for x in plan.encargos}
    # Semana del 1/3: 30 h de E27_022 + 10 de E27_021. Semana del 8/3: vacaciones. Semana del 15/3: 40 h. 22/3: 10 h.
    assert porid[e2].fin == date(2027, 3, 5) and porid[e2].aviso == "ok"
    assert porid[e1].horas == {0: D(10), 2: D(40), 3: D(10)}
    assert porid[e1].fin == date(2027, 3, 26) and porid[e1].aviso == "ajustado"
    assert plan.carga(ana, 1) is None


def test_pantalla_de_planificacion(tmp_path, copia_demo, entrar):
    from cerengest.web import crear_app

    con, rec = copia_demo(tmp_path)
    c = entrar(crear_app(con, rec))
    h = {"Host": "127.0.0.1"}
    e = con.execute("SELECT id FROM expedientes WHERE estado = 'encargo' LIMIT 1").fetchone()[0]
    for escala in ("semanas", "meses", "trimestres"):
        html = c.get(f"/planificacion?escala={escala}&provisionales=1&editar={e}", headers=h).get_data(as_text=True)
        assert "Planificación" in html and "Carga de cada persona" in html
    token = re.search(r'name="_token" value="([^"]+)"', html).group(1)
    persona = con.execute("SELECT id FROM personas_equipo LIMIT 1").fetchone()[0]
    r = c.post(f"/planificacion/{e}", headers=h, data={
        "_token": token, "responsable_id": persona, "fecha_entrega": "2027-12-01", "horas_faltan": "12",
        "plan_no_antes": "", "plan_horas_semana": "", "plan_paralelo": ""})
    assert r.status_code == 302
    f = con.execute("SELECT * FROM expedientes WHERE id = ?", (e,)).fetchone()
    assert (f["responsable_id"], f["fecha_entrega"], f["horas_faltan"]) == (persona, "2027-12-01", 12)
    assert c.post(f"/planificacion/{e}/mover", headers=h, data={"_token": token, "direccion": "bajar"}
                  ).status_code == 302
    c.post(f"/expedientes/{e}/plazo", headers=h, data={"_token": token, "responsable_id": persona,
                                                         "fecha_entrega": "2028-01-15"})
    html = c.get(f"/expedientes/{e}", headers=h).get_data(as_text=True)
    assert 'value="2028-01-15"' in html and "Plazo comprometido al principio: 01/12/2027" in html
