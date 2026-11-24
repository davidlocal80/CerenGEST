"""P12, tarea 2: rentabilidad por expediente, agregada por tipo de encargo, cliente y procedencia."""

from datetime import date
from decimal import Decimal as D

import pytest
from openpyxl import load_workbook

from cerengest import coste_hora, horas, personas
from cerengest import expedientes as exp
from cerengest import operaciones as op
from cerengest import rentabilidad as rent
from cerengest import terceros as ter
from cerengest import usuarios as us
from cerengest.web import crear_app
from test_permisos import _token, como

HOY = date(2026, 6, 1)


@pytest.fixture
def estudio(con):
    """Un encargo con una factura de 1.000 €, un gasto de 100 € y 14 horas de dos personas."""
    op.nuevo_banco(con, "Arquia")
    cliente = ter.crear_tercero(con, nombre="Comunidad Calle Ancha 3", es_cliente=1)
    proveedor = ter.crear_tercero(con, nombre="Topógrafo Prueba", es_proveedor=1)
    e1 = exp.crear_expediente(con, "E26_001", "Rehabilitación de fachada", estado="encargo", cliente_id=cliente,
                              procedencia="Web")
    e2 = exp.crear_expediente(con, "E26_002", "Certificado energético", estado="terminado", cliente_id=cliente)
    e3 = exp.crear_expediente(con, "E26_003", "Solo presupuestado", estado="presupuesto")
    ana = personas.crear(con, "Ana")                                   # con coste del año: 30.000 € / (1.500 h × 80 %)
    coste_hora.guardar_coste_persona(con, ana, 2026, "30.000", "1.500", "80")
    luis = horas.crear_persona(con, "Luis", "Delineante", 20, "20")    # sin coste del año: el de su ficha, 20 €/h
    con.execute("DELETE FROM calc_coste_indirecto")                    # fuera los costes de estructura de partida
    coste_hora.guardar_indirecto(con, None, 2026, "Alquiler", "100", "mensual")     # 1.200 € / 1.200 h = 1 €/h
    op.apuntar(con, "factura_emitida", {"fecha": "2026-03-10", "numero": "F26_001", "tercero": cliente,
                                        "expediente": e1, "base": "1000", "iva_pct": "21"})
    op.apuntar(con, "gasto_factura", {"fecha": "2026-03-12", "tercero": proveedor, "numero": "T-1", "total": "121",
                                      "iva_pct": "21", "tipo_gasto": "623", "banco": "pendiente",
                                      "concepto": "Levantamiento", "expediente": e1})
    horas.registrar(con, "2026-03-02", ana, 10, expediente_id=e1)
    horas.registrar(con, "2026-03-03", luis, 4, expediente_id=e1)
    horas.registrar(con, "2026-04-01", ana, 2, expediente_id=e2)       # terminado: horas sin facturar
    horas.registrar(con, "2026-04-02", ana, 3, expediente_id=e3)       # en presupuesto: no entra
    return {"con": con, "e1": e1, "e2": e2, "ana": ana, "luis": luis, "cliente": cliente}


def test_margen_de_un_expediente_al_centimo(estudio):
    con = estudio["con"]
    filas = rent.por_expediente(con, hoy=HOY)
    assert [f["codigo"] for f in filas] == ["E26_002", "E26_001"]      # el que solo tiene presupuesto no sale
    f = filas[1]
    # 1.000 € facturados − (10 h × 25 € + 4 h × 20 €) − 100 € de gasto = 570 €; con estructura, − 14 h × 1 € = 556 €.
    assert (f["facturado"], f["coste_horas"], f["gastos"]) == (100000, 33000, 10000)
    assert f["horas"] == D(14) and f["margen"] == 57000 and f["margen_pct"] == D("57.0")
    assert f["estructura"] == 1400 and f["margen_completo"] == 55600 and f["margen_completo_pct"] == D("55.6")
    assert f["eur_h"] == D("71.43") and not f["sin_coste"]
    assert personas.coste_hora_persona_cent(con, estudio["ana"], 2026) == D(2500)
    assert personas.coste_hora_persona_cent(con, estudio["luis"], 2026) == D(2000)
    # Lo facturado es lo mismo que enseña la ficha del expediente.
    en_ficha = con.execute("SELECT SUM(haber_cent - debe_cent) FROM apuntes WHERE expediente_id = ? AND cuenta LIKE '705%'",
                           (estudio["e1"],)).fetchone()[0]
    assert f["facturado"] == en_ficha
    # El terminado sin facturar: solo coste (2 h × 25 €), margen negativo y sin porcentaje.
    t = filas[0]
    assert (t["facturado"], t["margen"], t["margen_pct"], t["eur_h"]) == (0, -5000, None, None)


def test_el_coste_hora_es_el_de_cada_anio_y_lo_deshecho_no_cuenta(estudio):
    con, e1, ana = estudio["con"], estudio["e1"], estudio["ana"]
    coste_hora.guardar_coste_persona(con, ana, 2025, "24.000", "1.500", "80")       # 20 €/h en 2025
    horas.registrar(con, "2025-12-11", ana, 2, expediente_id=e1)
    f = next(x for x in rent.por_expediente(con, hoy=HOY) if x["codigo"] == "E26_001")
    assert f["coste_horas"] == 33000 + 2 * 2000 and f["horas"] == D(16)
    # Las horas de 2024, anteriores a cualquier coste por persona, van con el coste de la ficha (Ana no tiene: a 0).
    horas.registrar(con, "2024-12-01", ana, 1, expediente_id=e1)
    f = next(x for x in rent.por_expediente(con, hoy=HOY) if x["codigo"] == "E26_001")
    assert f["sin_coste"] and f["coste_horas"] == 37000 and personas.coste_hora_persona_cent(con, ana, 2024) is None
    # Una factura deshecha deja de contar.
    factura = con.execute("SELECT id FROM operaciones WHERE tipo = 'factura_emitida'").fetchone()[0]
    op.deshacer(con, factura)
    f = next(x for x in rent.por_expediente(con, hoy=HOY) if x["codigo"] == "E26_001")
    assert f["facturado"] == 0 and f["margen"] == -(37000 + 10000)


def test_agregados_totales_y_filtro_por_estado(estudio):
    con = estudio["con"]
    filas = rent.por_expediente(con, hoy=HOY)
    por_cliente = rent.agregado(filas, "cliente")
    assert [(g["clave"], g["expedientes"], g["facturado"], g["margen"]) for g in por_cliente] == [
        ("Comunidad Calle Ancha 3", 2, 100000, 52000)]
    assert por_cliente[0]["horas"] == D(16) and por_cliente[0]["eur_h"] == D("62.50")
    assert [g["clave"] for g in rent.agregado(filas, "procedencia")] == ["Web", "Sin indicar"]
    assert [g["clave"] for g in rent.agregado(filas, "categoria")] == ["Sin tipo de encargo"]
    total = rent.totales(filas)
    assert total["margen"] == sum(f["margen"] for f in filas) == 52000 and total["margen_pct"] == D("52.0")
    assert [f["codigo"] for f in rent.por_expediente(con, estado="en_curso", hoy=HOY)] == ["E26_001"]
    assert [f["codigo"] for f in rent.por_expediente(con, estado="terminados", hoy=HOY)] == ["E26_002"]
    # Alcance: quien solo ve un expediente, solo ese.
    us.crear(con, "colab", "Colab", "colaborador")
    us.asignar_expediente(con, "colab", estudio["e2"])
    filtro, params = us.filtro_expedientes(con, "colab")
    assert [f["codigo"] for f in rent.por_expediente(con, filtro, params, hoy=HOY)] == ["E26_002"]


def test_excel_con_una_hoja_por_agrupacion(estudio, tmp_path):
    filas = rent.por_expediente(estudio["con"], hoy=HOY)
    ruta = rent.exportar_excel(filas, tmp_path / "exportaciones" / "rentabilidad.xlsx")
    libro = load_workbook(ruta)
    assert libro.sheetnames == ["Por expediente", "Por tipo de encargo", "Por cliente", "Por procedencia"]
    hoja = libro["Por expediente"]
    fila = next(f for f in hoja.iter_rows(values_only=True) if f[0] == "E26_001")
    assert fila[6] == 1000 and fila[10] == 570 and fila[11] == 57 and fila[13] == 556
    assert [f[0] for f in hoja.iter_rows(values_only=True)][-1] == "Total"
    assert libro["Por cliente"]["A2"].value == "Comunidad Calle Ancha 3"


# --- Demo: un expediente comprobado a mano, la pantalla y los permisos -------------------------------------------------

@pytest.fixture
def web(tmp_path, copia_demo):
    con, _ = copia_demo(tmp_path / "datos")
    yield crear_app(con, carpeta_exportaciones=tmp_path / "exportaciones"), con, tmp_path
    con.close()


def test_expediente_de_la_demo_comprobado_a_mano(web):
    """E26_002 (certificado energético, terminado): factura de 143,18 € de base; 4 h del arquitecto a 31,50 € y 3 h
    del delineante a 25 €; ningún gasto. Margen: 143,18 − (126,00 + 75,00) = −57,82 €."""
    _, con, _ = web
    f = next(x for x in rent.por_expediente(con) if x["codigo"] == "E26_002")
    assert (f["facturado"], f["horas"], f["coste_horas"], f["gastos"]) == (14318, D(7), 20100, 0)
    assert f["margen"] == -5782 and f["margen_pct"] == D("-40.4") and f["eur_h"] == D("20.45")


def test_pantalla_exportacion_y_permisos(web, entrar):
    app, con, tmp_path = web
    c = como(app, entrar, "david")
    antes = con.total_changes
    html = c.get("/panel/rentabilidad").get_data(as_text=True)
    assert con.total_changes == antes
    assert "E26_002" in html and "-57,82 €" in html and "Por tipo de encargo" in html and "Por procedencia" in html
    assert "E26_002" not in c.get("/panel/rentabilidad?estado=en_curso").get_data(as_text=True)
    r = c.post("/panel/rentabilidad/exportar", data={"_token": _token(c, "/panel/rentabilidad"), "estado": ""})
    assert r.status_code == 302 and len(list((tmp_path / "exportaciones").glob("rentabilidad_*.xlsx"))) == 1
    # Con «paneles» pero sin contabilidad u horas: no entra (y un GET no escribe nada).
    us.crear(con, "ana", "Ana", "empleado", niveles={"paneles": 1})                       # horas sí, contabilidad no
    us.crear(con, "gestoria", "Asesoría", "asesoria", niveles={"paneles": 1})             # contabilidad sí, horas no
    us.crear(con, "socia", "Consulta", "empleado", niveles={"paneles": 1, "contabilidad": 1, "horas": 1})
    assert como(app, entrar, "ana").get("/panel/rentabilidad").status_code == 403
    assert como(app, entrar, "gestoria").get("/panel/rentabilidad").status_code == 403
    consulta = como(app, entrar, "socia")
    assert consulta.get("/panel/rentabilidad").status_code == 200
    r = consulta.post("/panel/rentabilidad/exportar", data={"_token": _token(consulta, "/panel/rentabilidad")})
    assert r.status_code == 302                                                           # exportar solo lee


def test_aviso_en_el_expediente_cuando_las_horas_superan_las_rentables(web, entrar):
    app, con, _ = web
    c = como(app, entrar, "david")
    e2 = con.execute("SELECT id FROM expedientes WHERE codigo = 'E26_002'").fetchone()[0]
    d = horas.de_expediente(con, e2)
    assert d["total_real"] > d["horas_equilibrio"]                    # 7 h apuntadas de 5 presupuestadas
    html = c.get(f"/expedientes/{e2}").get_data(as_text=True)
    assert "superan las que cubren costes" in html
    e4 = con.execute("SELECT id FROM expedientes WHERE codigo = 'E26_004'").fetchone()[0]
    assert "Las horas apuntadas (" not in c.get(f"/expedientes/{e4}").get_data(as_text=True)
    # Quien no ve honorarios no ve el aviso (lleva a deducir el presupuesto).
    us.crear(con, "ana", "Ana", "empleado")
    assert "Las horas apuntadas (" not in como(app, entrar, "ana").get(f"/expedientes/{e2}").get_data(as_text=True)


def test_el_coste_de_una_persona_no_depende_del_anio_de_otra(estudio):
    """Repaso de noviembre (I1): Ana tiene coste de 2024 y Luis de 2025; para las horas de Ana de 2025 vale el suyo de
    2024. Antes se buscaba «el último año con coste» de cualquier persona (2025) y a Ana no le encontraba ninguno.
    Pasaba con un año a medias: el que deja «Usar el coste de sus nóminas» de Personal o el que llega de otro equipo
    (la pantalla de costes copia el año entero)."""
    con, ana, luis = estudio["con"], estudio["ana"], estudio["luis"]
    personas.guardar_coste(con, ana, 2024, "24.000", "1.500", "80")       # 20 €/h
    personas.guardar_coste(con, luis, 2025, "40.000", "1.600", "100")     # 25 €/h
    assert personas.coste_hora_persona_cent(con, ana, 2025) == D(2000)
    assert personas.coste_hora_persona_cent(con, luis, 2025) == D(2500)
    horas.registrar(con, "2025-06-11", ana, 2, expediente_id=estudio["e1"])
    f = next(x for x in rent.por_expediente(con, hoy=HOY) if x["codigo"] == "E26_001")
    # 2 h de Ana a 20 € y, en 2026, las 4 h de Luis a su coste de 2025 (25 €) en vez del de su ficha (20 €)
    assert f["coste_horas"] == 33000 + 2 * 2000 + 4 * 500 and not f["sin_coste"]
