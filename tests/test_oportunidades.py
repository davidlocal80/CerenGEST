"""P19, tarea 1: oportunidades (etapa calculada, probabilidad de partida, ponderado, próxima acción, pérdidas)."""

import json
import re
from datetime import date
from decimal import Decimal as D

import pytest

from cerengest import esquema, notas, oportunidades as op
from cerengest import expedientes as exp
from cerengest import usuarios as us
from cerengest.bd import nuevo_id, transaccion
from cerengest.terceros import DatoInvalido
from cerengest.web import crear_app
from test_comercial import _presupuesto
from test_permisos import como

HOY = date(2026, 11, 24)


def _vivo(con, id_p, id_e, base, *, estado="borrador", envio=None, version=1, tipo="CEE_PISO", iva=None,
          fases=None, hitos=None):
    """Un presupuesto vivo con su resultado (fases) y su entrada (hitos con semanas), como los de la calculadora."""
    resultado = {"fases": fases or [{"nombre": "Encargo completo", "pct": "1"}]}
    entrada = {"tipo": tipo, "hitos": hitos or []}
    con.execute(
        """INSERT INTO presupuestos (id, expediente_id, version, fecha, estado, fecha_envio, entrada, resultado,
           horas_total, base_cent, iva_cent, total_cent, creado, modificado)
           VALUES (?, ?, ?, '2026-10-01', ?, ?, ?, ?, 10, ?, ?, ?, 'x', 'x')""",
        (id_p, id_e, version, estado, envio, json.dumps(entrada), json.dumps(resultado), base,
         iva if iva is not None else base * 21 // 100, base))


def _anotacion(con, clase, titulo, fecha, id_e, hora=None):
    with transaccion(con):
        con.execute("""INSERT INTO agenda_eventos (id, clase, titulo, fecha, hora_inicio, expediente_id, usuario_id,
                       creado, modificado) VALUES (?, ?, ?, ?, ?, ?, 'david', 'x', 'x')""",
                    (nuevo_id(), clase, titulo, fecha, hora, id_e))


def test_m73_motivos_de_partida_y_tabla(con):
    assert [m["codigo"] for m in op.motivos(con)] == [c for c, _ in op.MOTIVOS_INICIALES]
    assert esquema.version(con) == esquema.VERSION_ACTUAL
    columnas = {c[1] for c in con.execute("PRAGMA table_info(terceros)")}
    assert "posible_cliente" in columnas


def test_etapa_calculada_y_fijada(con):
    e1 = exp.crear_expediente(con, "E26_101", "Solo contacto")
    e2 = exp.crear_expediente(con, "E26_102", "Con visita")
    e3 = exp.crear_expediente(con, "E26_103", "Enviado")
    e4 = exp.crear_expediente(con, "E26_104", "Negociando")
    with transaccion(con):
        con.execute("UPDATE expedientes SET fecha_visita = '2026-10-10' WHERE id IN (?, ?)", (e2, e4))
        _vivo(con, "p3", e3, 100000, estado="enviado", envio="2026-11-01")
        _vivo(con, "p4", e4, 200000, estado="enviado", envio="2026-11-01")
        _vivo(con, "p1", e1, 50000)                                            # un borrador no cambia la etapa
    notas.crear(con, e3, fecha="2026-10-20", clase="llamada", texto="Antes del envío: no cuenta")
    notas.crear(con, e4, fecha="2026-11-05", clase="llamada", texto="Pide rebaja")
    etapas = {o["codigo"]: o["etapa"] for o in op.lista(con, hoy=HOY)}
    assert etapas == {"E26_101": "contacto", "E26_102": "visita", "E26_103": "enviado", "E26_104": "negociacion"}
    # Una reunión de la agenda después del envío también cuenta como negociación.
    _anotacion(con, "reunion", "Reunión con el cliente", "2026-11-10", e3)
    assert {o["codigo"]: o["etapa"] for o in op.lista(con, hoy=HOY)}["E26_103"] == "negociacion"
    # Fijada a mano manda, y la calculada se sigue viendo.
    op.guardar(con, e1, etapa_fijada="negociacion")
    o1 = next(o for o in op.lista(con, hoy=HOY) if o["id"] == e1)
    assert (o1["etapa"], o1["etapa_calculada"], o1["etapa_fijada"]) == ("negociacion", "contacto", "negociacion")
    op.guardar(con, e1, etapa_fijada="")
    assert next(o for o in op.lista(con, hoy=HOY) if o["id"] == e1)["etapa"] == "contacto"


def test_probabilidad_de_partida(con):
    t = op.tasas(con)
    assert op.partida(t, "Web", "CEE_PISO") == (D(50), "sin presupuestos decididos todavía: 50 %")
    # Seis decididos de «Web» en CEE_PISO (4 aceptados) y dos de otra procedencia (ninguno aceptado).
    for i in range(6):
        e = exp.crear_expediente(con, f"E25_0{i:02d}", "Histórico", procedencia="Web")
        _presupuesto(con, f"h{i}", e, "2025-05-01", "aceptado" if i < 4 else "rechazado", 10000)
    for i in range(2):
        e = exp.crear_expediente(con, f"E25_1{i:02d}", "Histórico", procedencia="Colegio")
        _presupuesto(con, f"c{i}", e, "2025-05-01", "rechazado", 10000)
    t = op.tasas(con)
    assert op.partida(t, "Web", "CEE_PISO")[0] == D("66.7")                  # 4 de 6: su propia tasa
    assert op.partida(t, "Colegio", "CEE_PISO") == (D("50.0"), "aceptación general del estudio: 4 de 8")
    assert op.partida(t, "Web", "PROYECTO_DO")[0] == D("50.0")              # sin casos de ese tipo: la general
    # En la lista: la de partida, salvo que se escriba otra.
    e = exp.crear_expediente(con, "E26_200", "Nuevo", procedencia="Web")
    with transaccion(con):
        _vivo(con, "pn", e, 123456)
    o = next(o for o in op.lista(con, hoy=HOY) if o["id"] == e)
    assert (o["probabilidad"], o["probabilidad_anotada"]) == (D("66.7"), False)
    op.guardar(con, e, probabilidad="35,5")
    o = next(o for o in op.lista(con, hoy=HOY) if o["id"] == e)
    assert (o["probabilidad"], o["probabilidad_anotada"], o["origen"]) == (D("35.5"), True, "anotada a mano")


def test_ponderado_calculado_a_mano(con):
    """Tres oportunidades: 1.000,00 € al 35 % (350,00), 2.333,33 € al 33,3 % (776,999… → 777,00) y una sin
    presupuesto. Total 3.333,33 €; ponderado 1.127,00 €."""
    a = exp.crear_expediente(con, "E26_301", "A")
    b = exp.crear_expediente(con, "E26_302", "B")
    exp.crear_expediente(con, "E26_303", "Sin presupuesto")
    with transaccion(con):
        _vivo(con, "pa", a, 100000)
        _vivo(con, "pb", b, 233333)
    op.guardar(con, a, probabilidad="35", decision_prevista="2026-12-15")
    op.guardar(con, b, probabilidad="33.3", decision_prevista="2026-10-01")    # ya pasó: cuenta en noviembre
    lista = op.lista(con, hoy=HOY)
    assert {o["codigo"]: o["ponderado"] for o in lista} == {"E26_301": 35000, "E26_302": 77700, "E26_303": 0}
    r = op.resumen(lista, HOY)
    assert (r["n"], r["importe"], r["ponderado"]) == (3, 333333, 112700)
    assert r["por_mes"] == [{"mes": "2026-11", "ponderado": 77700}, {"mes": "2026-12", "ponderado": 35000}]
    assert r["sin_fecha"] == 0
    assert sum(x["ponderado"] for x in r["por_etapa"]) == r["ponderado"]


def test_la_ultima_version_viva_da_el_importe(con):
    e = exp.crear_expediente(con, "E26_401", "Dos versiones")
    with transaccion(con):
        _vivo(con, "v1", e, 100000, estado="enviado", envio="2026-11-01")
        _vivo(con, "v2", e, 90000, version=2)
    o = op.lista(con, hoy=HOY)[0]
    assert (o["importe"], o["etapa"], o["fecha_envio"]) == (90000, "enviado", "2026-11-01")


def test_proxima_accion_y_avisos(con):
    e = exp.crear_expediente(con, "E26_501", "Callado")
    with transaccion(con):
        con.execute("UPDATE expedientes SET fecha_alta = '2026-09-01' WHERE id = ?", (e,))
    o = op.lista(con, hoy=HOY)[0]
    assert o["proxima"] is None and o["dias_sin_contacto"] == 84
    assert o["avisos"] == ["sin próxima acción", "84 días sin contacto"]
    _anotacion(con, "llamada", "Llamar para cerrar", "2026-11-28", e, "10:00")
    _anotacion(con, "reunion", "Reunión", "2026-12-05", e)
    o = op.lista(con, hoy=HOY)[0]
    assert o["proxima"]["fecha"] == "2026-11-28" and o["proxima"]["titulo"] == "Llamar para cerrar"
    assert o["avisos"] == ["84 días sin contacto"]
    r = op.resumen([o], HOY)
    assert (r["sin_accion"], r["sin_contacto"]) == (0, 1)


def test_solo_en_presupuesto_y_datos_validos(con):
    e = exp.crear_expediente(con, "E26_601", "X")
    with pytest.raises(DatoInvalido, match="de 0 a 100"):
        op.guardar(con, e, probabilidad="120")
    with pytest.raises(DatoInvalido, match="número"):
        op.guardar(con, e, probabilidad="mucha")
    with pytest.raises(DatoInvalido):
        op.guardar(con, e, etapa_fijada="ganada")
    with transaccion(con):
        con.execute("UPDATE expedientes SET estado = 'encargo' WHERE id = ?", (e,))
    with pytest.raises(DatoInvalido, match="en presupuesto"):
        op.guardar(con, e, probabilidad="50")
    assert op.lista(con, hoy=HOY) == []
    with pytest.raises(DatoInvalido, match="rechazado"):
        op.guardar_perdida(con, e, "PRECIO")


def test_rechazar_con_motivo_y_informe_de_perdidas(con):
    a = exp.crear_expediente(con, "E26_701", "Caro", procedencia="Web")
    b = exp.crear_expediente(con, "E26_702", "Otra versión viva", procedencia="Web")
    c = exp.crear_expediente(con, "E26_703", "Sin motivo", procedencia="Colegio")
    with transaccion(con):
        _vivo(con, "pa", a, 100000, estado="enviado", envio="2026-10-01")
        _vivo(con, "pb1", b, 50000, estado="enviado", envio="2026-10-01")
        _vivo(con, "pb2", b, 45000, version=2)
        _vivo(con, "pc", c, 30000, estado="enviado", envio="2026-10-01", tipo="PROYECTO_DO")
    with pytest.raises(DatoInvalido, match="motivo"):
        op.rechazar(con, "pa", "2026-11-02", None, "NO_EXISTE")
    assert con.execute("SELECT estado FROM presupuestos WHERE id = 'pa'").fetchone()[0] == "enviado"
    assert op.rechazar(con, "pa", "2026-11-02", "Le parece caro", "PRECIO") is True
    # Si al expediente le queda otra versión viva, no está perdido: el motivo no se anota.
    assert op.rechazar(con, "pb1", "2026-11-02", None, "PLAZO") is False
    assert op.de_expediente(con, b) is None
    assert op.rechazar(con, "pc", "2026-11-03") is True
    x = op.de_expediente(con, a)
    assert (x["motivo_perdida"], x["nota_perdida"]) == ("PRECIO", "Le parece caro")
    d = op.perdidas(con)
    assert d["total"] == {"n": 2, "importe": 130000} and d["anios"] == [2026]
    assert [(g["clave"], g["n"], g["importe"]) for g in d["grupos"]["motivo"]] == [
        ("Precio", 1, 100000), ("Sin indicar", 1, 30000)]
    assert {g["clave"] for g in d["grupos"]["tipo"]} == {"CEE_PISO", "PROYECTO_DO"}
    assert op.perdidas(con, anio=2025)["total"]["n"] == 0
    # El motivo se puede anotar después desde el expediente.
    op.guardar_perdida(con, c, "OTRO_ESTUDIO", "Se lo dieron a otro")
    assert [g["clave"] for g in op.perdidas(con)["grupos"]["motivo"]] == ["Otro estudio", "Precio"]


def test_motivos_editables(con):
    codigo = op.crear_motivo(con, "Financiación")
    assert op.crear_motivo(con, "financiacion") == codigo                   # no se duplica
    op.cambiar_motivo(con, codigo, activo=False)
    assert codigo not in [m["codigo"] for m in op.motivos(con)]
    assert codigo in [m["codigo"] for m in op.motivos(con, todos=True)]
    with pytest.raises(DatoInvalido):
        op.cambiar_motivo(con, "PRECIO", nombre="  ")


def test_probable_por_hitos_con_iva(con):
    """10.000,00 € al 50 % = 5.000,00 € ponderado, repartido 40/60 entre dos hitos del estudio con 4 y 6 semanas
    desde la decisión prevista; con IVA (21 %): 2.420,00 € y 3.630,00 €."""
    e = exp.crear_expediente(con, "E26_801", "Proyecto")
    with transaccion(con):
        _vivo(con, "pp", e, 1000000, fases=[{"nombre": "Básico", "pct": "0.4"}, {"nombre": "Ejecución", "pct": "0.6"}],
              hitos=[{"nombre": "Básico", "semanas": 4}, {"nombre": "Ejecución", "semanas": 6}])
    op.guardar(con, e, probabilidad="50", decision_prevista="2026-12-01")
    lineas = op.probable(con, op.lista(con, hoy=HOY), HOY)
    assert [(x["hito"], x["fecha"], x["importe"]) for x in lineas] == [
        ("Básico", "2026-12-29", 242000), ("Ejecución", "2027-02-09", 363000)]


# --- Web -----------------------------------------------------------------------------------------------------------

@pytest.fixture
def web(tmp_path, copia_demo, entrar):
    con, _ = copia_demo(tmp_path / "datos")
    app = crear_app(con, carpeta_recibidos=tmp_path / "recibidos", carpeta_documentos=tmp_path / "expedientes")
    c = entrar(app)
    yield app, c, con
    con.close()


def _token(c, url="/oportunidades"):
    return re.search(r'name="_token" value="([^"]+)"', c.get(url).get_data(as_text=True)).group(1)


def test_web_guardar_y_rechazar(web):
    app, c, con = web
    e = exp.crear_expediente(con, "E26_901", "Desde la web")
    with transaccion(con):
        _vivo(con, "pw", e, 100000, estado="enviado", envio="2026-11-01")
    html = c.get(f"/expedientes/{e}?bloque=presupuestos").get_data(as_text=True)
    assert "Oportunidad" in html and "Presupuesto enviado" in html
    r = c.post(f"/oportunidades/{e}", data={"_token": _token(c), "probabilidad": "40", "decision_prevista": "2026-12-20",
                                            "etapa_fijada": ""})
    assert r.status_code == 302
    assert op.de_expediente(con, e)["probabilidad"] == "40"
    assert "E26_901" in c.get("/oportunidades").get_data(as_text=True)
    vivo = con.execute("SELECT id FROM presupuestos WHERE estado IN ('borrador', 'enviado') LIMIT 1").fetchone()[0]
    assert 'name="motivo_perdida"' in c.get(f"/presupuestos/{vivo}").get_data(as_text=True)
    r = c.post("/presupuestos/pw/rechazar", data={"_token": _token(c), "motivo_perdida": "PLAZO", "motivo": "Tarde"})
    assert r.status_code == 302
    assert op.de_expediente(con, e)["motivo_perdida"] == "PLAZO"
    assert "Motivo de pérdida" in c.get(f"/expedientes/{e}?bloque=presupuestos").get_data(as_text=True)
    assert "E26_901" in c.get("/oportunidades/perdidas").get_data(as_text=True)


def test_web_motivos_en_datos_del_estudio(web):
    app, c, con = web
    r = c.post("/estudio/motivos-perdida", data={"_token": _token(c), "motivo_nuevo": "Licencia denegada"})
    assert r.status_code == 302
    assert "Licencia denegada" in [m["nombre"] for m in op.motivos(con)]
    assert "Motivos de pérdida" in c.get("/estudio?seccion=listas").get_data(as_text=True)


def test_sin_honorarios_no_ve_oportunidades(web, entrar):
    app, c, con = web
    us.crear(con, "ana", "Ana", "empleado")
    with transaccion(con):
        con.execute("DELETE FROM usuario_permisos WHERE usuario_id = 'ana' AND modulo = 'honorarios'")
    c2 = como(app, entrar, "ana")
    assert c2.get("/oportunidades").status_code == 403
    assert c2.get("/oportunidades/perdidas").status_code == 403


# --- Tesorería y panel (lo que P11 y P12 dejaron esperando) ------------------------------------------------------

def test_probable_aparte_de_la_tesoreria(con):
    from cerengest import tesoreria

    antes = tesoreria.prevision(con, HOY)
    e = exp.crear_expediente(con, "E26_811", "Proyecto")
    with transaccion(con):
        _vivo(con, "pq", e, 1000000, fases=[{"nombre": "Básico", "pct": "0.4"}, {"nombre": "Ejecución", "pct": "0.6"},
                                            {"nombre": "Dirección de obra", "pct": "0"}],
              hitos=[{"nombre": "Básico", "semanas": 4}, {"nombre": "Ejecución", "semanas": 6}])
    op.guardar(con, e, probabilidad="50", decision_prevista="2026-12-01")
    p = op.probable_por_meses(con, hoy=HOY)
    assert [f["importe"] for f in p["meses"]] == [0, 242000, 0, 363000, 0, 0]
    assert (p["total"], p["despues"]) == (605000, 0)
    # Nunca entra en la previsión: el saldo y cada mes quedan igual.
    despues = tesoreria.prevision(con, HOY)
    assert [m["saldo"] for m in despues["meses"]] == [m["saldo"] for m in antes["meses"]]
    assert despues["minimo"] == antes["minimo"]


def test_el_panel_cuenta_lo_mismo_que_la_pantalla(con):
    from cerengest import panel

    a = exp.crear_expediente(con, "E26_821", "A")
    exp.crear_expediente(con, "E26_822", "B")
    with transaccion(con):
        _vivo(con, "pz", a, 100000, estado="enviado", envio="2026-11-01")
    op.guardar(con, a, probabilidad="35", decision_prevista="2026-12-15")
    r = op.resumen(op.lista(con, hoy=HOY), HOY)
    b = panel.oportunidades(con, HOY)
    assert (b["n"], b["ponderado"], b["importe"]) == (r["n"], r["ponderado"], r["importe"]) == (2, 35000, 100000)
    assert [e["n"] for e in b["etapas"]] == [1, 0, 1, 0]
    sin = panel.oportunidades(con, HOY, cifras=False)
    assert sin["ponderado"] is None and sin["importe"] is None and sin["por_mes"] == []
    assert all(e["ponderado"] is None for e in sin["etapas"])
    # Sin honorarios no se calcula.
    assert panel.datos(con, {"paneles": 1, "obra": 1}, hoy=HOY)["oportunidades"] is None
    assert panel.datos(con, {"paneles": 1, "honorarios": 1}, hoy=HOY)["oportunidades"]["n"] == 2


def test_web_prevision_y_panel(web):
    app, c, con = web
    html = c.get("/contabilidad/prevision").get_data(as_text=True)
    assert "Probable (oportunidades), aparte" in html
    assert "Oportunidades" in c.get("/panel").get_data(as_text=True)


def test_demo_ponderado_calculado_a_mano(tmp_path, copia_demo):
    """Criterio de aceptación: las oportunidades de la demo, a mano. Probabilidad de partida: la general del estudio
    (4 aceptados de 5 decididos = 80 %), salvo E26_007 (60 %, anotada) y E26_012 (35 %).
    540,00 × 80 % = 432,00 · 4.190,00 × 80 % = 3.352,00 · 14.380,00 × 80 % = 11.504,00 · 4.110,00 × 60 % = 2.466,00
    · 3.010,00 × 80 % = 2.408,00 · 1.090,00 × 35 % = 381,50 → 20.543,50 €. Nada de eso entra en la tesorería."""
    from cerengest import tesoreria

    con, _ = copia_demo(tmp_path)
    lista = op.lista(con)
    assert {o["codigo"]: (o["importe"], o["probabilidad"], o["ponderado"]) for o in lista} == {
        "E26_003": (54000, D("80.0"), 43200), "E26_005": (419000, D("80.0"), 335200),
        "E26_006": (1438000, D("80.0"), 1150400), "E26_007": (411000, D("60"), 246600),
        "E26_011": (301000, D("80.0"), 240800), "E26_012": (109000, D("35"), 38150)}
    r = op.resumen(lista)
    assert r["ponderado"] == 2054350
    assert [(e["etapa"], e["n"]) for e in r["por_etapa"]] == [("contacto", 1), ("visita", 1), ("enviado", 3),
                                                              ("negociacion", 1)]
    p = tesoreria.prevision(con)
    assert all("oportunidad" not in x["grupo"].lower() and "probable" not in x["grupo"].lower() for x in p["lineas"])
    assert op.probable_por_meses(con)["total"] > 0
    con.close()
