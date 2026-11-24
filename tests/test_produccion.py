"""P18, tarea 5: producción del mes (M70). Cálculos comprobados a mano, al céntimo."""

from datetime import date

import pytest

from cerengest import coste_hora, horas, personas, produccion
from cerengest import expedientes as exp
from cerengest import operaciones as op
from cerengest import terceros as ter
from cerengest.terceros import DatoInvalido
from cerengest.web import crear_app


@pytest.fixture
def estudio(con):
    """Un encargo con tres hitos: básico 4.000 € (40 h), ejecución 6.000 € (60 h) y la licencia, que no depende del
    estudio (500 €). Una factura de 4.000 € de base en febrero, cobrada en marzo, y 50 h de Ana (25 €/h) en el
    trimestre."""
    op.nuevo_banco(con, "Arquia")
    cliente = ter.crear_tercero(con, nombre="Cliente de la producción", es_cliente=1)
    e1 = exp.crear_expediente(con, "E26_001", "Vivienda", estado="encargo", cliente_id=cliente)
    con.execute("""INSERT INTO presupuestos (id, expediente_id, version, fecha, estado, entrada, resultado, horas_total,
                   base_cent, iva_cent, total_cent, creado, modificado)
                   VALUES ('p1', ?, 1, '2026-01-01', 'aceptado', '{}', '{}', 100, 1050000, 0, 0, 'x', 'x')""", (e1,))
    for id_h, orden, nombre, importe, horas_h, estudio_ in [("h1", 1, "Proyecto básico", 400000, 40, 1),
                                                             ("h2", 2, "Proyecto de ejecución", 600000, 60, 1),
                                                             ("h3", 3, "Licencia", 50000, None, 0)]:
        con.execute("INSERT INTO hitos_facturacion (id, expediente_id, presupuesto_id, orden, nombre, pct, importe_cent,"
                    " horas, depende_estudio) VALUES (?, ?, 'p1', ?, ?, 0, ?, ?, ?)",
                    (id_h, e1, orden, nombre, importe, horas_h, estudio_))
    ana = personas.crear(con, "Ana")
    coste_hora.guardar_coste_persona(con, ana, 2026, "30.000", "1.500", "80")      # 25 €/h
    for dia, h in [("2026-01-12", 10), ("2026-01-13", 10), ("2026-01-14", 10), ("2026-02-10", 10), ("2026-03-10", 10)]:
        horas.registrar(con, dia, ana, h, expediente_id=e1)
    f = op.apuntar(con, "factura_emitida", {"fecha": "2026-02-15", "numero": "F26_001", "tercero": cliente,
                                            "expediente": e1, "base": "4000", "iva_pct": "21"})
    op.apuntar(con, "cobro", {"fecha": "2026-03-01", "factura": f, "banco": "banco_arquia"})
    return {"con": con, "e1": e1, "ana": ana}


def test_migracion_m70(tmp_path, monkeypatch):
    from cerengest import entidad, esquema
    from cerengest import sincronizacion as sync
    from cerengest import sync_mapa as mapa

    monkeypatch.setattr(esquema, "VERSION_ACTUAL", 69)
    con, _ = entidad.crear_entidad(tmp_path, "m70", "M70", "comunidad_bienes")
    assert not con.execute("SELECT 1 FROM sqlite_master WHERE name = 'produccion'").fetchone()
    monkeypatch.setattr(esquema, "VERSION_ACTUAL", len(esquema.MIGRACIONES))
    assert esquema.migrar(con) >= 70
    assert "produccion" in sync.tablas_sincronizadas(con)
    assert mapa.sitio("produccion") == mapa.Sitio("honorarios", "expediente_id")
    con.close()


def test_producido_de_un_trimestre_calculado_a_mano(estudio):
    """Criterio de aceptación. Enero: básico al 50 % → 2.000 €. Febrero: básico al 100 % y ejecución al 10 % →
    2.000 + 600 = 2.600 €. Marzo: ejecución al 35,5 % → 6.000 × 25,5 % = 1.530 €. Trimestre: 6.130 €.
    Facturado 4.000 €, así que la obra en curso a final de marzo es 6.130 − 4.000 = 2.130 €."""
    con, e1 = estudio["con"], estudio["e1"]
    produccion.anotar(con, "h1", "2026-01", "50")
    produccion.anotar(con, "h1", "2026-02", "100")
    produccion.anotar(con, "h2", "2026-02", "10")
    produccion.anotar(con, "h2", "2026-03", "35,5", "Estructura terminada")
    assert produccion.producido(con, e1, "2026-01", "2026-01") == 200000
    assert produccion.producido(con, e1, "2026-02", "2026-02") == 260000
    assert produccion.producido(con, e1, "2026-03", "2026-03") == 153000
    d = produccion.informe(con, "2026-01", "2026-03")
    f = d["filas"][0]
    assert (f["producido"], f["facturado"], f["cobrado"], f["coste_horas"]) == (613000, 400000, 484000, 125000)
    assert (f["obra_en_curso"], f["por_adelantado"]) == (213000, 0)
    assert f["obra_en_curso"] == f["producido_acumulado"] - f["facturado_acumulado"]
    assert [(m["mes"], m["producido"], m["facturado"], m["cobrado"], m["coste_horas"]) for m in d["por_mes"]] == [
        ("2026-01", 200000, 0, 0, 75000), ("2026-02", 260000, 400000, 0, 25000),
        ("2026-03", 153000, 0, 484000, 25000)]
    # Solo enero: aún nada facturado → obra en curso 2.000 €. Solo febrero: acumulado 4.600 − 4.000 = 600 €.
    assert produccion.informe(con, "2026-01", "2026-01")["total"]["obra_en_curso"] == 200000
    assert produccion.informe(con, "2026-02", "2026-02")["total"]["obra_en_curso"] == 60000
    assert produccion.obra_en_curso_al(con, date(2026, 3, 31))["obra_en_curso"] == 213000


def test_facturado_por_adelantado(estudio):
    con = estudio["con"]
    produccion.anotar(con, "h1", "2026-02", "25")              # 1.000 € producidos, 4.000 € facturados
    f = produccion.informe(con, "2026-02", "2026-02")["filas"][0]
    assert (f["obra_en_curso"], f["por_adelantado"]) == (0, 300000)


def test_la_propuesta_sale_de_las_horas_y_nunca_se_guarda_sola(estudio):
    con, e1 = estudio["con"], estudio["e1"]
    # hasta enero, 30 h: el básico (40 h) al 75 %; hasta marzo, 50 h: básico 100 % y ejecución 10 / 60 = 16,67 %
    assert produccion.propuesta(con, e1, "2026-01") == {"h1": 75, "h2": 0}
    p = produccion.propuesta(con, e1, "2026-03")
    assert p["h1"] == 100 and str(p["h2"]) == "16.67"
    filas = produccion.del_mes(con, "2026-03")
    assert [f["hito"]["id"] for f in filas] == ["h1", "h2"]            # la licencia no depende del estudio
    assert all(f["actual"] is None and f["producido"] == 0 for f in filas)
    assert not con.execute("SELECT 1 FROM produccion").fetchone()


def test_errores_y_quitar(estudio):
    con = estudio["con"]
    produccion.anotar(con, "h1", "2026-02", "60")
    for mes, pct, campo in [("2026-03", "50", "pct"), ("2026-03", "101", "pct"), ("2026-03", "mucho", "pct"),
                            ("2026-13", "70", "mes")]:
        with pytest.raises(DatoInvalido) as ex:
            produccion.anotar(con, "h1", mes, pct)
        assert ex.value.campo == campo
    with pytest.raises(DatoInvalido, match="no es del estudio"):
        produccion.anotar(con, "h3", "2026-03", "10")
    produccion.anotar(con, "h1", "2026-02", "70")                     # el mismo mes: se cambia, no se duplica
    assert con.execute("SELECT count(*), pct_avance FROM produccion").fetchone()[:] == (1, "70")
    produccion.quitar(con, "h1", "2026-02")
    assert produccion.avance(con, "h1", "2026-03") == 0


@pytest.fixture
def web(tmp_path, copia_demo, entrar):
    con, rec = copia_demo(tmp_path)
    app = crear_app(con, rec, carpeta_recibidos=tmp_path / "recibidos")
    yield app, con, entrar(app)
    con.close()


def test_pantallas_y_guardar(web):
    from test_permisos import _token

    app, con, c = web
    html = c.get("/contabilidad/produccion?mes=2026-11").get_data(as_text=True)
    assert "Producción de 2026-11" in html
    hitos = produccion.hitos(con)
    assert hitos, "la demo tiene hitos del estudio en encargos en curso"
    h = hitos[0]
    t = _token(c, "/contabilidad/produccion?mes=2026-11")
    r = c.post("/contabilidad/produccion", data={"_token": t, "mes": "2026-11", f"pct_{h['id']}": "40"})
    assert r.status_code == 302
    assert produccion.avance(con, h["id"], "2026-11") == 40
    assert c.get("/contabilidad/produccion/informe?desde=2026-01&hasta=2026-11").status_code == 200
    assert c.get("/contabilidad/produccion?mes=malo").status_code == 404
    assert "propuesta" in c.get("/contabilidad/produccion?mes=2026-11&propuesta=1").get_data(as_text=True)


def test_dato_para_la_asesoria_en_el_cierre(web):
    app, con, c = web
    h = produccion.hitos(con)[0]
    produccion.anotar(con, h["id"], "2026-06", "100")
    html = c.get("/contabilidad/cierre?anio=2026").get_data(as_text=True)
    assert "Obra en curso al 31/12/2026" in html


def test_produccion_de_un_trimestre_de_la_demo_a_mano(web):
    """Criterio de aceptación, con la demo (E26_004): hace dos meses, firma 100 % (5.186,00) y básico 40 % (40 % de
    6.482,50 = 2.593,00) = 7.779,00 €; el mes pasado, básico del 40 al 100 % (60 % = 3.889,50) y ejecución 20 % (20 % de
    7.779,00 = 1.555,80) = 5.445,30 €; este mes, nada. Trimestre: 13.224,30 €. Sin nada facturado en E26_004, toda es
    obra en curso: producido − facturado."""
    app, con, c = web
    hoy = date.today()
    este = f"{hoy:%Y-%m}"
    anterior = produccion.mes_anterior(este)
    hace_dos = produccion.mes_anterior(anterior)
    d = produccion.informe(con, hace_dos, este)
    assert [(m["mes"], m["producido"]) for m in d["por_mes"]] == [(hace_dos, 777900), (anterior, 544530), (este, 0)]
    f = next(x for x in d["filas"] if x["codigo"] == "E26_004")
    assert (f["producido"], f["facturado"]) == (1322430, 0)
    assert f["obra_en_curso"] == f["producido_acumulado"] - f["facturado_acumulado"] == 1322430
    html = c.get(f"/contabilidad/produccion/informe?desde={hace_dos}&hasta={este}").get_data(as_text=True)
    assert "13.224,30 €" in html


def test_el_avance_no_puede_pasar_del_de_un_mes_posterior(estudio):
    """Repaso de noviembre (M1): con marzo al 50 %, febrero no puede quedar al 80 % (marzo saldría negativo)."""
    con = estudio["con"]
    produccion.anotar(con, "h1", "2026-03", "50")
    with pytest.raises(DatoInvalido, match="ya tiene anotado 2026-03") as ex:
        produccion.anotar(con, "h1", "2026-02", "80")
    assert ex.value.campo == "pct"
    produccion.anotar(con, "h1", "2026-02", "50")                     # igual sí: marzo queda en 0
    assert produccion.producido(con, estudio["e1"], "2026-03", "2026-03") == 0


def test_guardar_la_pantalla_es_todo_o_nada(web):
    """Repaso de noviembre (M3): si un hito da error, no se guarda ninguno de la pantalla."""
    from test_permisos import _token

    app, con, c = web
    h1, h2 = produccion.hitos(con)[:2]
    t = _token(c, "/contabilidad/produccion?mes=2026-11")
    c.post("/contabilidad/produccion", data={"_token": t, "mes": "2026-11", f"pct_{h1['id']}": "40",
                                             f"pct_{h2['id']}": "mucho"})
    assert produccion.anotado(con, h1["id"], "2026-11") is None
    html = c.get("/contabilidad/produccion?mes=2026-11").get_data(as_text=True)
    assert "No se ha guardado nada" in html and h2["codigo"] in html
