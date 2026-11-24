"""P18, tarea 4: ausencias con visto bueno (opcional), teletrabajo y saldo de vacaciones (M69)."""

from datetime import date
from decimal import Decimal as D

import pytest

from cerengest import agenda, agenda_cambios, ausencias, personas
from cerengest import usuarios as us
from cerengest.bd import nuevo_id, transaccion, usuario_actual
from cerengest.terceros import DatoInvalido
from cerengest.web import crear_app
from test_permisos import _token, como

LUNES = date(2026, 12, 7)


@pytest.fixture
def estudio(con):
    us.crear(con, "david", "David", "socio")
    us.crear(con, "ana", "Ana", "empleado")
    david = personas.crear(con, "David", horas_semana="40", usuario_id="david")
    ana = personas.crear(con, "Ana", horas_semana="40", usuario_id="ana")
    return {"david": david, "ana": ana}


def test_migracion_m69(tmp_path, monkeypatch):
    from cerengest import entidad, esquema

    monkeypatch.setattr(esquema, "VERSION_ACTUAL", 68)
    con, _ = entidad.crear_entidad(tmp_path, "m69", "M69", "comunidad_bienes")
    id_p = personas.crear(con, "Ana", horas_semana="40")
    id_a = nuevo_id()
    with transaccion(con):
        con.execute("INSERT INTO ausencias (id, persona_id, desde, hasta, motivo, nota) VALUES"
                    " (?, ?, '2026-08-03', '2026-08-14', 'vacaciones', 'Agosto')", (id_a, id_p))
    monkeypatch.setattr(esquema, "VERSION_ACTUAL", len(esquema.MIGRACIONES))
    assert esquema.migrar(con) >= 69
    fila = con.execute("SELECT * FROM ausencias WHERE id = ?", (id_a,)).fetchone()
    assert (fila["motivo"], fila["nota"], fila["estado"], fila["resuelta_por"]) == ("vacaciones", "Agosto", "aprobada",
                                                                                    None)
    personas.anadir_ausencia(con, id_p, "2026-09-01", "2026-09-01", "teletrabajo")
    assert con.execute("SELECT dias_vacaciones FROM personas_equipo WHERE id = ?", (id_p,)).fetchone()[0] is None
    # la captura de cambios sigue funcionando en la tabla rehecha
    assert con.execute("SELECT 1 FROM sqlite_master WHERE type = 'trigger' AND name = 'sync_ausencias_alta'").fetchone()
    con.close()


def test_sin_interruptor_todo_vale_al_apuntarlo(con, estudio):
    ctx = agenda.contexto(con, "ana")
    agenda_cambios.apuntar_ausencia(con, ctx, estudio["ana"], "2026-12-07", "2026-12-11", "vacaciones")
    assert con.execute("SELECT estado FROM ausencias").fetchone()[0] == "aprobada"
    assert personas.capacidad_semanal(con, estudio["ana"], LUNES) == D(0)


def test_con_interruptor_lo_solicitado_no_mueve_la_planificacion_hasta_aprobarlo(con, estudio):
    """Criterio de aceptación: con el interruptor encendido, unas vacaciones solicitadas no mueven la planificación
    hasta que se aprueban."""
    from cerengest import carga_trabajo
    from cerengest import expedientes as exp

    ausencias.guardar_visto_bueno(con, True)
    id_e = exp.crear_expediente(con, "E26_001", "Vivienda")
    with transaccion(con):
        con.execute("UPDATE expedientes SET estado = 'encargo', responsable_id = ?, horas_faltan = 60,"
                    " horas_faltan_fecha = '2026-12-01' WHERE id = ?", (estudio["ana"], id_e))

    def fin():
        p = carga_trabajo.plan(con, date(2026, 12, 7))
        return next(e.fin for e in p.encargos if e.exp_id == id_e)

    antes = fin()
    avisos = agenda_cambios.apuntar_ausencia(con, agenda.contexto(con, "ana"), estudio["ana"], "2026-12-07",
                                             "2026-12-11", "vacaciones", "Puente")
    assert "solicitada" in avisos[0]
    id_a, estado = con.execute("SELECT id, estado FROM ausencias").fetchone()
    assert estado == "solicitada"
    assert personas.capacidad_semanal(con, estudio["ana"], LUNES) == D(40)
    assert fin() == antes
    # la ve el socio como pendiente; Ana no puede aprobarla
    assert [a["id"] for a in ausencias.pendientes(con)] == [id_a]
    token = usuario_actual.set("ana")
    with pytest.raises(DatoInvalido, match="socio"):
        ausencias.resolver(con, id_a, True)
    usuario_actual.reset(token)
    token = usuario_actual.set("david")
    ausencias.resolver(con, id_a, True, "Disfrútalas")
    usuario_actual.reset(token)
    fila = con.execute("SELECT * FROM ausencias WHERE id = ?", (id_a,)).fetchone()
    assert (fila["estado"], fila["resuelta_por"], fila["nota_resolucion"]) == ("aprobada", "david", "Disfrútalas")
    assert personas.capacidad_semanal(con, estudio["ana"], LUNES) == D(0)
    assert fin() > antes
    assert [a["id"] for a in ausencias.resueltas_recientes(con, estudio["ana"])] == [id_a]
    with pytest.raises(DatoInvalido, match="no está pendiente"):
        token = usuario_actual.set("david")
        try:
            ausencias.resolver(con, id_a, False)
        finally:
            usuario_actual.reset(token)
    # si Ana cambia las fechas, vuelve a quedar solicitada; si las cambia un socio, no
    agenda_cambios.cambiar_fecha(con, agenda.contexto(con, "ana"), "ausencia", id_a, "2026-12-14",
                                 fecha_fin="2026-12-18")
    assert con.execute("SELECT estado, resuelta_por FROM ausencias").fetchone()[:] == ("solicitada", None)
    agenda_cambios.cambiar_fecha(con, agenda.contexto(con, "david"), "ausencia", id_a, "2026-12-14",
                                 fecha_fin="2026-12-17")
    assert con.execute("SELECT estado FROM ausencias").fetchone()[0] == "solicitada"
    # la de un socio vale al apuntarla aunque el interruptor esté encendido
    agenda_cambios.apuntar_ausencia(con, agenda.contexto(con, "david"), estudio["david"], "2026-12-21", "2026-12-21",
                                    "formacion")
    assert con.execute("SELECT estado FROM ausencias WHERE persona_id = ?", (estudio["david"],)).fetchone()[0] == \
        "aprobada"


def test_rechazada_no_sale_y_solicitada_y_teletrabajo_con_otro_trazo(con, estudio):
    ausencias.guardar_visto_bueno(con, True)
    ctx_ana = agenda.contexto(con, "ana")
    agenda_cambios.apuntar_ausencia(con, ctx_ana, estudio["ana"], "2026-12-07", "2026-12-07", "vacaciones")
    agenda_cambios.apuntar_ausencia(con, ctx_ana, estudio["ana"], "2026-12-08", "2026-12-08", "otro")
    agenda_cambios.apuntar_ausencia(con, agenda.contexto(con, "david"), estudio["david"], "2026-12-09", "2026-12-09",
                                    "teletrabajo")
    id_otro = con.execute("SELECT id FROM ausencias WHERE motivo = 'otro'").fetchone()[0]
    token = usuario_actual.set("david")
    ausencias.resolver(con, id_otro, False, "Hay entrega")
    usuario_actual.reset(token)
    evs = [e for e in agenda.eventos(con, LUNES, date(2026, 12, 11), "david") if e.origen == "ausencia"]
    clases = {e.fecha: (e.clase, e.titulo) for e in evs}
    assert clases == {"2026-12-07": ("solicitada", "Ana · vacaciones (solicitada)"),
                      "2026-12-09": ("teletrabajo", "David · teletrabajo")}
    # el teletrabajo no quita capacidad ni sale como ausente
    assert personas.capacidad_semanal(con, estudio["david"], LUNES) == D(40)


def test_saldo_de_vacaciones(con, estudio):
    ana = estudio["ana"]
    personas.anadir_festivo(con, "2026-12-08", "Inmaculada")
    personas.anadir_ausencia(con, ana, "2026-08-03", "2026-08-14", "vacaciones")           # 10 laborables, pasadas
    personas.anadir_ausencia(con, ana, "2026-12-07", "2026-12-11", "vacaciones")           # 4 (el 8 es festivo)
    personas.anadir_ausencia(con, ana, "2026-12-28", "2027-01-05", "vacaciones", estado="solicitada")  # 4 en 2026
    personas.anadir_ausencia(con, ana, "2026-12-14", "2026-12-15", "vacaciones", estado="rechazada")
    personas.anadir_ausencia(con, ana, "2026-11-02", "2026-11-03", "baja")                  # no es vacaciones
    s = ausencias.saldo(con, ana, 2026, hoy=date(2026, 12, 1))
    assert s == {"tocan": 22, "disfrutados": 10, "aprobados": 4, "solicitados": 4, "quedan": 8}
    ausencias.guardar_dias(con, ana, "25")
    assert ausencias.saldo(con, ana, 2026, hoy=date(2026, 12, 9))["quedan"] == 11
    assert ausencias.saldo(con, ana, 2026, hoy=date(2026, 12, 9))["disfrutados"] == 12      # más el 7 y el 9
    with pytest.raises(DatoInvalido):
        ausencias.guardar_dias(con, ana, "muchos")
    ausencias.guardar_dias(con, ana, "")
    assert ausencias.dias_que_tocan(con, ana) == 22


# --- Pantallas ------------------------------------------------------------------------------------------------------

@pytest.fixture
def web(tmp_path, copia_demo, entrar):
    con, rec = copia_demo(tmp_path)
    app = crear_app(con, rec, carpeta_recibidos=tmp_path / "recibidos")
    us.crear(con, "ana", "Ana", "empleado")
    ana = personas.crear(con, "Ana empleada", horas_semana="40", usuario_id="ana")
    yield app, con, ana
    con.close()


def test_pantallas_e_interruptor(web, entrar):
    app, con, ana = web
    c = como(app, entrar, "david")
    t = _token(c, "/estudio")
    assert "Las ausencias necesitan el visto bueno de un socio" in c.get("/estudio?seccion=listas").get_data(as_text=True)
    assert c.post("/estudio/ausencias", data={"_token": t, "visto_bueno": "1"}).status_code == 302
    assert ausencias.visto_bueno_activo(con)
    # Ana pide vacaciones desde la agenda
    ca = como(app, entrar, "ana")
    ta = _token(ca, "/agenda?vista=dia")
    r = ca.post("/agenda/ausencia", data={"_token": ta, "persona_id": ana, "desde": "2026-12-07", "hasta": "2026-12-11",
                                          "motivo": "vacaciones"})
    assert r.status_code == 302
    id_a = con.execute("SELECT id FROM ausencias WHERE persona_id = ?", (ana,)).fetchone()[0]
    html = ca.get("/agenda/ausencias?anio=2026").get_data(as_text=True)
    assert "esperando a un socio" in html and "Ana empleada" in html
    # Ana no puede aprobarla (solo socios); el socio la ve en Inicio y la aprueba
    assert ca.post(f"/agenda/ausencia/{id_a}/resolver", data={"_token": ta, "accion": "aprobar"}).status_code == 403
    assert ca.post("/estudio/ausencias", data={"_token": ta}).status_code == 403
    assert "esperando tu visto bueno" in c.get("/").get_data(as_text=True)
    r = c.post(f"/agenda/ausencia/{id_a}/resolver", data={"_token": t, "accion": "aprobar", "nota": "Vale"})
    assert r.status_code == 302
    assert con.execute("SELECT estado FROM ausencias WHERE id = ?", (id_a,)).fetchone()[0] == "aprobada"
    assert "está aprobada" in ca.get("/").get_data(as_text=True)
    assert c.get("/personas").status_code == 200
    r = c.post(f"/personas/{ana}/vacaciones", data={"_token": t, "dias_vacaciones": "23"})
    assert r.status_code == 302 and ausencias.dias_que_tocan(con, ana) == 23
    assert c.post("/estudio/ausencias", data={"_token": t}).status_code == 302
    assert not ausencias.visto_bueno_activo(con)
