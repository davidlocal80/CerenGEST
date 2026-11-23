"""P12, tarea 3: estadísticas comerciales (aceptación por años, procedencia y tipo, tiempo de respuesta, importes)."""

from datetime import date
from decimal import Decimal as D

import pytest

from cerengest import comercial, panel
from cerengest import expedientes as exp
from cerengest import presupuestos as pres
from cerengest import usuarios as us
from cerengest.web import crear_app
from test_permisos import como


def _presupuesto(con, id_p, id_e, fecha, estado, base_cent, *, version=1, tipo="CEE_PISO", horas=10, envio=None,
                 respuesta=None):
    con.execute(
        """INSERT INTO presupuestos (id, expediente_id, version, fecha, estado, fecha_envio, fecha_respuesta, entrada,
           resultado, horas_total, base_cent, iva_cent, total_cent, creado, modificado)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, '{}', ?, ?, 0, ?, 'x', 'x')""",
        (id_p, id_e, version, fecha, estado, envio, respuesta, '{"tipo": "%s"}' % tipo, horas, base_cent, base_cent))


@pytest.fixture
def registro(con):
    """2025: uno aceptado y uno rechazado. 2026: dos aceptados (uno tras rechazar la primera versión), uno rechazado
    y uno enviado sin respuesta, que no cuenta."""
    e = {n: exp.crear_expediente(con, f"E26_00{n}", f"Encargo {n}", procedencia=proc)
         for n, proc in ((1, "Web"), (2, "Web"), (3, "Recomendación"), (4, None), (5, "Web"), (6, "Web"))}
    _presupuesto(con, "p1", e[1], "2025-03-01", "aceptado", 100000, envio="2025-03-01", respuesta="2025-03-11")
    _presupuesto(con, "p2", e[2], "2025-06-01", "rechazado", 300000, tipo="PROYECTO_DO", envio="2025-06-01",
                 respuesta="2025-06-21")
    _presupuesto(con, "p3a", e[3], "2026-01-10", "rechazado", 500000, tipo="PROYECTO_DO")
    _presupuesto(con, "p3b", e[3], "2026-02-01", "aceptado", 400000, version=2, tipo="PROYECTO_DO",
                 envio="2026-02-01", respuesta="2026-02-06")
    _presupuesto(con, "p4", e[4], "2026-03-01", "aceptado", 20000, horas=5, envio="2026-03-02", respuesta="2026-03-03")
    _presupuesto(con, "p5", e[5], "2026-04-01", "rechazado", 60001, envio="2026-04-01")      # sin fecha de respuesta
    _presupuesto(con, "p6", e[6], "2026-05-01", "enviado", 99900, envio="2026-05-01")
    return con, e


def test_por_anios_con_medias_y_tiempo_de_respuesta(registro):
    con, _ = registro
    d = comercial.datos(con)
    a25, a26 = d["por_anios"]
    assert (a25["clave"], a25["decididos"], a25["aceptados"], a25["pct"]) == (2025, 2, 1, D("50.0"))
    assert (a25["base_media"], a25["base_media_aceptados"], a25["base_aceptada"]) == (200000, 100000, 100000)
    assert a25["dias_respuesta"] == D("15.0")                       # 10 y 20 días
    # 2026: la versión rechazada de E26_003 no cuenta (se aceptó la segunda); el enviado tampoco.
    assert (a26["clave"], a26["decididos"], a26["aceptados"], a26["pct"]) == (2026, 3, 2, D("66.7"))
    assert a26["base_media"] == 160000                              # (4.000,00 + 200,00 + 600,01) / 3 = 1.600,0033…
    assert a26["base_media_aceptados"] == 210000 and a26["base_aceptada"] == 420000
    assert a26["dias_respuesta"] == D("3.0")                        # 5 y 1 días; el que no tiene respuesta no cuenta
    assert a26["eur_h"] == D("192.00")                              # 4.800,01 € / 25 h
    assert d["anios"] == [2026, 2025] and d["total"]["decididos"] == 5 and d["total"]["pct"] == D("60.0")
    assert len(d["grafico_anios"]["barras"]) == 4


def test_por_procedencia_y_tipo_como_las_estadisticas_de_presupuestos(registro):
    con, _ = registro
    d = comercial.datos(con)
    for clave in ("procedencia", "tipo"):
        mias = {f["clave"]: (f["decididos"], f["aceptados"]) for f in d["grupos"][clave]}
        suyas = {f["clave"]: (f["presupuestos"], f["aceptados"]) for f in pres.estadisticas(con)[clave]}
        assert mias == suyas
    assert [(f["clave"], f["decididos"], f["pct"]) for f in d["grupos"]["procedencia"]] == [
        ("Web", 3, D("33.3")), ("Recomendación", 1, D("100.0")), ("Sin indicar", 1, D("100.0"))]
    # Con un año elegido, el detalle es de ese año; la evolución sigue entera.
    de_2026 = comercial.datos(con, anio=2026)
    assert de_2026["total"]["decididos"] == 3 and len(de_2026["por_anios"]) == 2
    assert [(f["clave"], f["decididos"]) for f in de_2026["grupos"]["tipo"]] == [("CEE_PISO", 2), ("PROYECTO_DO", 1)]
    vacio = comercial.datos(con, anio=2019)
    assert vacio["total"]["decididos"] == 0 and vacio["total"]["pct"] is None and vacio["grupos"]["tipo"] == []


def test_el_panel_ensena_la_fila_del_anio(registro):
    con, e = registro
    p = panel.presupuestos(con, date(2026, 6, 1))
    assert p["aceptacion"] == {"anio": 2026, "decididos": 3, "aceptados": 2, "pct": D("66.7")}
    assert (p["enviados"], p["base_enviados"], p["sin_respuesta"]) == (1, 99900, 1)
    # Alcance: quien solo ve un expediente, solo cuenta ese.
    us.crear(con, "colab", "Colab", "colaborador")
    us.asignar_expediente(con, "colab", e[4])
    filtro, params = us.filtro_expedientes(con, "colab")
    assert comercial.aceptacion(con, 2026, filtro, params)["decididos"] == 1
    assert comercial.datos(con, filtro, params)["total"]["decididos"] == 1


def test_pantalla_y_permisos(tmp_path, copia_demo, entrar):
    con, _ = copia_demo(tmp_path / "datos")
    try:
        app = crear_app(con)
        c = como(app, entrar, "david")
        antes = con.total_changes
        html = c.get("/panel/comercial").get_data(as_text=True)
        assert con.total_changes == antes
        for texto in ("Evolución por años", "Por procedencia", "Por tipo de encargo", "Tiempo medio de respuesta"):
            assert texto in html, texto
        assert html.count("<svg") == 3 and c.get("/panel/comercial?anio=x").status_code == 404
        # La aceptación del panel es la de la fila de este año.
        anio = date.today().year
        fila = comercial.aceptacion(con, anio)
        assert f"{fila['aceptados']} de {fila['decididos']} decididos" in c.get("/panel").get_data(as_text=True)
        assert f"{fila['aceptados']} de {fila['decididos']} decididos" in c.get(
            f"/panel/comercial?anio={anio}").get_data(as_text=True)
        # Con «paneles» pero sin honorarios, no entra.
        us.crear(con, "ana", "Ana", "empleado", niveles={"paneles": 1})
        assert como(app, entrar, "ana").get("/panel/comercial").status_code == 403
    finally:
        con.close()
