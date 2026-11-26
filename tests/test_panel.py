"""P12, tarea 1: panel del estudio. Cada cifra coincide con su pantalla de detalle y cada bloque exige su módulo."""

from datetime import date, timedelta

import pytest

from cerengest import carga_trabajo as ct
from cerengest import cobros, graficos, obra, panel
from cerengest import informes_contables as inf
from cerengest import operaciones as op
from cerengest import planificacion as pl
from cerengest import seguimiento as seg
from cerengest import tesoreria
from cerengest import usuarios as us
from cerengest.web import crear_app, euros
from test_agenda_fuentes import HOY, con_dinero, estudio  # noqa: F401  (fixtures)
from test_permisos import como

TODO = {m: 2 for m in us.MODULOS}


# --- Gráficos: solo geometría, en enteros ------------------------------------------------------------------------------

def test_barras_proporcionales_al_mayor():
    g = graficos.barras([("Sin vencer", 30000, "300,00 €", ""), ("1 a 30 días", 15000, "150,00 €", "mal"),
                         ("Más de 90 días", 0, "0,00 €", "mal")])
    largos = [f["largo"] for f in g["filas"]]
    assert largos[0] == g["ancho"] - 130 - 120 and largos[1] == largos[0] // 2 and largos[2] == 0
    assert [f["y"] for f in g["filas"]] == [0, 28, 56] and g["alto"] == 78
    assert all(isinstance(v, int) for f in g["filas"] for v in (f["y"], f["largo"]))


def test_columnas_con_negativos_y_huecos():
    g = graficos.columnas([("ene", [1000, -500], ["10 €", "-5 €"]), ("feb", [None, 250], ["", "2,50 €"])],
                          [("2026", ""), ("2025", "b")])
    assert len(g["barras"]) == 3                                    # el None no se dibuja
    arriba, abajo = g["barras"][0], g["barras"][1]
    assert arriba["y"] + arriba["alto"] == g["y_cero"] and abajo["y"] == g["y_cero"]
    assert arriba["alto"] == 2 * abajo["alto"] and abajo["y"] + abajo["alto"] <= g["alto"] - 18
    assert arriba["titulo"] == "ene · 2026: 10 €" and [e["texto"] for e in g["etiquetas"]] == ["ene", "feb"]


def test_linea_con_referencia_y_sin_datos():
    g = graficos.linea([("hoy", 500000, "5.000,00 €"), ("7/5", 200000, "2.000,00 €"), ("14/5", -100000, "-1.000,00 €")],
                       referencia=300000, texto_referencia="Colchón: 3.000,00 €", cada=2)
    ys = [m["y"] for m in g["marcas"]]
    assert ys[0] < g["y_referencia"] < ys[1] < g["y_cero"] < ys[2]
    assert [m["etiqueta"] for m in g["marcas"]] == ["hoy", "", "14/5"] and len(g["trazo"].split()) == 3
    assert graficos.linea([])["trazo"] == "" and graficos.barras([])["filas"] == []


# --- Cada cifra coincide con su pantalla de detalle ------------------------------------------------------------------

def test_dinero_igual_que_en_sus_pantallas(con_dinero):  # noqa: F811
    con = con_dinero["con"]
    p = panel.datos(con, TODO, hoy=HOY)
    # Tesorería: el saldo y los tres primeros meses de «Previsión de tesorería».
    prev = tesoreria.prevision(con, HOY)
    assert p["tesoreria"]["saldo"] == prev["saldo"] and p["tesoreria"]["minimo"] == prev["minimo"]
    assert [(m["entradas"], m["salidas"], m["saldo"]) for m in p["tesoreria"]["meses"]] == [
        (m["entradas"], m["salidas"], m["saldo"]) for m in prev["meses"][:3]]
    assert [m["etiqueta"] for m in p["tesoreria"]["meses"]] == ["may 26", "jun 26", "jul 26"]
    assert len(p["tesoreria"]["grafico"]["marcas"]) == 1 + len(prev["semanas"])
    # Cobros: dos facturas de 1.210 € sin cobrar, una de ellas vencida.
    deuda = cobros.deuda(con, HOY)
    assert p["cobros"]["total"] == deuda["total"] == 242000 and p["cobros"]["vencido"] == deuda["vencido"] == 121000
    assert {t["clave"]: t["importe"] for t in p["cobros"]["tramos"]} == deuda["tramos"]
    # IVA: como el resumen de la contabilidad.
    assert p["iva"] == [op.iva_trimestre(con, t) for t in ("2026-2T", "2026-1T")]
    assert p["iva"][0]["repercutido"] == 42000                      # dos facturas de abril, 210 € cada una
    # Resultado del año: como el resumen de la contabilidad.
    r = inf.resultado_mensual(con, 2026, HOY)
    assert (p["resultado"]["ingresos"], p["resultado"]["gastos"], p["resultado"]["resultado"]) == (
        r["ingresos"], r["gastos"], r["resultado"])
    assert p["resultado"]["ingresos"] == 300000 and [m["mes"] for m in p["resultado"]["meses"]] == [1, 2, 3, 4, 5]
    assert p["resultado"]["diferencia"] == r["resultado"] - r["meses"][4]["anterior_acumulado"]
    # Socios: el beneficio y lo cobrado de «Previsión de tesorería».
    assert [(s["socio"], s["beneficio"], s["cobrado"]) for s in p["socios"]] == [
        (s["socio"], s["rendimiento"], s["cobrado"]) for s in tesoreria.provision_socios(con, HOY)]


def test_trabajo_igual_que_en_sus_pantallas(tmp_path, copia_demo):
    con, _ = copia_demo(tmp_path / "datos")
    try:
        hoy = date.today()
        p = panel.datos(con, TODO, hoy=hoy)
        # Carga: las ocho primeras semanas de «Planificación».
        plan = ct.plan(con, hoy)
        semanas = pl.columnas(plan, "semanas")[:8]
        assert p["carga"]["semanas"] == [c.etiqueta for c in semanas] and len(semanas) == 8
        assert [x["carga"] for x in p["carga"]["personas"]] == [
            [pl.porcentaje(pl.carga_en(plan, persona.id, c)) for c in semanas] for persona in plan.personas]
        assert any(v for x in p["carga"]["personas"] for v in x["carga"])     # la demo tiene trabajo repartido
        # Presupuestos: los enviados del registro y la aceptación de las estadísticas.
        enviados = con.execute("SELECT count(*), sum(base_cent) FROM presupuestos WHERE estado = 'enviado'").fetchone()
        assert (p["presupuestos"]["enviados"], p["presupuestos"]["base_enviados"]) == tuple(enviados)
        assert p["presupuestos"]["enviados"] > 0
        decididos = con.execute("SELECT count(DISTINCT expediente_id) FROM presupuestos WHERE fecha >= ?"
                                " AND estado IN ('aceptado', 'rechazado')", (f"{hoy.year}-01-01",)).fetchone()[0]
        assert p["presupuestos"]["aceptacion"]["decididos"] == decididos
        # Obras y plazos: los de «Diario de obra» y «Plazos y trámites» a 30 días.
        assert [o["id"] for o in p["obras"]["obras"]] == [
            o["id"] for o in obra.obras(con) if o["estado_obra"] != "terminada"]
        limite = (hoy + timedelta(days=30)).isoformat()
        assert [x["id"] for x in p["obras"]["plazos"]] == [
            x["id"] for x in seg.plazos_pendientes(con) if x["fecha"] <= limite]
    finally:
        con.close()


# --- Cada bloque exige su módulo ---------------------------------------------------------------------------------------

def test_sin_contabilidad_ningun_bloque_con_dinero(con_dinero):  # noqa: F811
    con = con_dinero["con"]
    p = panel.datos(con, {"paneles": 1, "horas": 2, "obra": 2, "honorarios": 1}, hoy=HOY)
    assert all(p[b] is None for b in panel.BLOQUES_ECONOMICOS)
    assert p["carga"] is not None and p["obras"] is not None and p["presupuestos"] is not None
    solo_paneles = panel.datos(con, {"paneles": 1}, hoy=HOY)
    assert all(solo_paneles[b] is None for b in (*panel.BLOQUES_ECONOMICOS, "carga", "obras", "presupuestos"))
    # Sin cifras (modo pantalla de partida): ni con contabilidad sale dinero, y los presupuestos van sin importe.
    sin = panel.datos(con, TODO, hoy=HOY, cifras=False)
    assert all(sin[b] is None for b in panel.BLOQUES_ECONOMICOS) and sin["presupuestos"]["base_enviados"] is None


def test_respeta_los_expedientes_asignados(con_dinero):  # noqa: F811
    con, e1, e2 = con_dinero["con"], con_dinero["e1"], con_dinero["e2"]
    seg.crear_plazo(con, e1, "licencia", "Plazo del asignado", (HOY + timedelta(days=5)).isoformat())
    seg.crear_plazo(con, e2, "licencia", "Plazo del otro", (HOY + timedelta(days=6)).isoformat())
    filtro, params = us.filtro_expedientes(con, "colab")
    p = panel.datos(con, {"obra": 2}, filtro=filtro, params=params, hoy=HOY)
    assert [x["descripcion"] for x in p["obras"]["plazos"]] == ["Plazo del asignado"]
    todos = panel.datos(con, {"obra": 2}, hoy=HOY)
    assert len(todos["obras"]["plazos"]) == 2


# --- La pantalla ---------------------------------------------------------------------------------------------------------

@pytest.fixture
def web(tmp_path, copia_demo):
    con, _ = copia_demo(tmp_path / "datos")
    yield crear_app(con), con
    con.close()


def test_pantalla_del_socio_con_las_cifras_de_sus_pantallas(web, entrar):
    app, con = web
    c = como(app, entrar, "david")
    antes = con.total_changes
    html = c.get("/panel").get_data(as_text=True)
    assert con.total_changes == antes                               # solo lee
    for titulo in ("Tesorería", "Pendiente de cobro", "Carga de trabajo", "IVA del trimestre", "Resultado de",
                   "Socios", "Presupuestos", "Obras en marcha"):
        assert f"<h2>{titulo}" in html, titulo
    assert html.count("<svg") >= 3 and "<script>" not in html and 'href="/static/panel.css"' in html
    # Las mismas cifras, escritas igual, en el panel y en la pantalla de la que salen.
    saldo = euros(tesoreria.prevision(con)["saldo"])
    assert saldo in html and saldo in c.get("/contabilidad/prevision").get_data(as_text=True)
    total = euros(cobros.deuda(con)["total"])
    assert total in html and total in c.get("/contabilidad/cobros").get_data(as_text=True)
    resultado = euros(inf.resultado_mensual(con, date.today().year)["resultado"])
    assert resultado in html and resultado in c.get("/contabilidad/resumen").get_data(as_text=True)
    # Cada bloque lleva a su detalle; el menú tiene el área nueva e Inicio enlaza al panel.
    for destino in ("/contabilidad/prevision", "/contabilidad/cobros", "/planificacion", "/presupuestos",
                    "/encargos/obras", "/encargos/plazos"):
        assert f'href="{destino}"' in html, destino
    assert ">Paneles</a>" in html and 'href="/panel"' in c.get("/").get_data(as_text=True)


def test_sin_contabilidad_no_ve_ninguna_cifra_economica(web, entrar):
    app, con = web
    us.crear(con, "ana", "Ana", "empleado", niveles={"paneles": 1})
    c = como(app, entrar, "ana")
    html = c.get("/panel").get_data(as_text=True)
    assert "Carga de trabajo" in html and "Obras en marcha" in html
    assert "€" not in html
    for oculto in ("Tesorería", "Pendiente de cobro", "IVA del trimestre", "Resultado de", "Socios", "<h2>Presupuestos"):
        assert oculto not in html, oculto


def test_modo_pantalla_sin_menu_sin_cifras_y_se_actualiza_solo(web, entrar):
    app, con = web
    c = como(app, entrar, "david")
    antes = con.total_changes
    html = c.get("/panel/pantalla").get_data(as_text=True)
    assert con.total_changes == antes
    assert '<meta http-equiv="refresh" content="300">' in html and "cada 5 minutos" in html
    assert 'class="lateral"' not in html and "<form" not in html and "<script" not in html     # ni menú ni acciones
    assert "Carga de trabajo" in html and "Obras en marcha" in html and "<h2>Presupuestos" in html
    assert "€" not in html and "Tesorería" not in html and "sin cifras económicas" in html
    # Con cifras, solo si un socio lo pide a propósito.
    con_cifras = c.get("/panel/pantalla?cifras=1").get_data(as_text=True)
    assert "Tesorería" in con_cifras and euros(tesoreria.prevision(con)["saldo"]) in con_cifras
    assert "con cifras económicas" in con_cifras and '<meta http-equiv="refresh" content="300">' in con_cifras
    us.crear(con, "socia", "Consulta", "empleado", niveles={"paneles": 1, "contabilidad": 1})
    consulta = como(app, entrar, "socia")
    assert consulta.get("/panel/pantalla?cifras=1").status_code == 403         # aunque vea la contabilidad
    sin = consulta.get("/panel/pantalla").get_data(as_text=True)
    assert "€" not in sin and "Enseñar las cifras" not in sin
    assert 'href="/panel/pantalla"' in c.get("/panel").get_data(as_text=True)


def test_el_modo_pantalla_mantiene_la_sesion_abierta(tmp_path, copia_demo, entrar, monkeypatch):
    """Cada actualización es una petición más: la sesión no caduca mientras la pantalla siga abierta."""
    import time

    from cerengest.web import sesion

    con, _ = copia_demo(tmp_path / "datos")
    try:
        app = crear_app(con)
        c = como(app, entrar, "david")
        monkeypatch.setattr(sesion, "minutos_inactividad", lambda: 10)
        reloj = [time.time()]
        monkeypatch.setattr(sesion.time, "time", lambda: reloj[0])
        for _ in range(6):                                  # media hora de pantalla, pidiéndola cada 5 minutos
            reloj[0] += 300
            assert c.get("/panel/pantalla").status_code == 200
        reloj[0] += 11 * 60                                 # cerrada la pantalla, a los 10 minutos caduca
        assert c.get("/panel/pantalla").status_code == 302
    finally:
        con.close()


def test_sin_el_modulo_paneles_no_hay_panel(web, entrar):
    app, con = web
    us.crear(con, "ana", "Ana", "empleado")
    us.crear(con, "gestoria", "Asesoría", "asesoria")                # con contabilidad, pero sin paneles
    for usuario in ("ana", "gestoria"):
        c = como(app, entrar, usuario)
        assert c.get("/panel").status_code == 403 and c.get("/panel/pantalla").status_code == 403
        inicio = c.get("/").get_data(as_text=True)
        # P27: el área Paneles puede salir por otras pantallas suyas de otros módulos (el resumen de la contabilidad, el
        # currículum), pero no el panel del estudio
        assert 'href="/panel"' not in inicio and "Panel del estudio" not in inicio
