"""P15, tareas 5 y 6: la economía personal de una persona física (aparte de su actividad) y sus ingresos personales."""

from __future__ import annotations

import re
from datetime import date

import pytest

from cerengest import contabilidad as cont
from cerengest import documentos as docs
from cerengest import economia as eco
from cerengest import modelos as md
from cerengest import operaciones as op
from cerengest import persona
from cerengest import terceros as ter
from cerengest.bd import id_fijo
from cerengest.terceros import DatoInvalido
from cerengest.web import crear_app, menu_para

CAT = lambda clave: id_fijo("categoria_personal", clave)      # noqa: E731


def _token(html: str) -> str:
    return re.search(r'name="_token" value="([^"]+)"', html).group(1)


@pytest.fixture
def yo(con_persona):
    docs.guardar_datos_estudio(con_persona, nombre="Persona Apellido", nif="12345678Z")
    return con_persona


def _gasto(con, fecha, importe, categoria="alimentacion", **extra):
    return op.apuntar(con, "gasto_personal", {"fecha": fecha, "importe": importe, "categoria": CAT(categoria),
                                              "banco": "banco", **extra})


# --- Tarea 5: categorías, gastos personales, compartidos, presupuesto y panel ------------------------------------------

def test_categorias_de_partida_con_identificador_fijo(con, yo):
    todas = eco.categorias(yo)
    assert len(todas) == len(eco.CATEGORIAS_INICIALES)
    assert {c["clase"] for c in todas} == set(eco.CLASES)
    assert {c["id"] for c in todas} == {CAT(clave) for clave, *_ in eco.CATEGORIAS_INICIALES}
    assert [c["nombre"] for c in eco.categorias(yo, "ingreso")][0] == "De la comunidad, a cuenta del beneficio"
    eco.cambiar_categoria(yo, CAT("ocio"), nombre="Ocio y cultura")
    eco.sembrar(yo)                                             # repetir no duplica ni pisa lo cambiado
    assert len(eco.categorias(yo)) == len(eco.CATEGORIAS_INICIALES)
    assert eco.categoria(yo, CAT("ocio"), "gasto")["nombre"] == "Ocio y cultura"
    assert eco.categorias(con) == []                            # la comunidad no las tiene


def test_crear_y_cambiar_categorias(yo):
    id_c = eco.crear_categoria(yo, "Mascotas", "variable")
    assert eco.categoria(yo, id_c, "gasto")["clase"] == "variable"
    with pytest.raises(DatoInvalido, match="Ya existe"):
        eco.crear_categoria(yo, "mascotas", "fijo")
    with pytest.raises(DatoInvalido, match="solo vale para un ingreso"):
        eco.crear_categoria(yo, "Gimnasio", "fijo", "juego")
    with pytest.raises(DatoInvalido, match="nombre"):
        eco.crear_categoria(yo, " ", "fijo")
    eco.cambiar_categoria(yo, id_c, clase="ocasional", activa=False)
    assert [c["id"] for c in eco.categorias(yo) if c["id"] == id_c] == []
    assert eco.categoria(yo, id_c, "gasto")["clase"] == "ocasional"          # sigue existiendo para lo apuntado
    with pytest.raises(DatoInvalido, match="no pasa de gasto a ingreso"):
        eco.cambiar_categoria(yo, id_c, clase="ingreso")
    alquileres = eco.crear_categoria(yo, "Premios", "ingreso", "juego")
    eco.cambiar_categoria(yo, alquileres, tratamiento="ninguno")
    assert eco.categoria(yo, alquileres, "ingreso")["tratamiento"] == "ninguno"
    with pytest.raises(DatoInvalido, match="Elige la categoría"):
        eco.categoria(yo, alquileres, "gasto")


def test_un_gasto_personal_no_toca_la_actividad(yo):
    id_op = _gasto(yo, "2026-02-10", "120,50")
    o = yo.execute("SELECT * FROM operaciones WHERE id = ?", (id_op,)).fetchone()
    assert (o["ambito"], o["concepto"], o["importe_cent"]) == ("personal", "Alimentación", 12050)
    assert cont.saldo(yo, "550") == 12050 and cont.saldo(yo, "572") == -12050
    assert cont.saldo(yo, "6") == 0 and cont.saldo(yo, "472") == 0
    c = md.borrador(yo, "130", 2026, "1T").casillas
    assert (c["01"], c["02"], c["19"]) == (0, 0, 0)
    frases = {s["codigo"]: (s["frase"], s["importe"]) for s in op.saldos(yo, 2026)}
    assert frases["personal"] == ("gastado en lo personal", 12050)
    with pytest.raises(DatoInvalido, match="Elige la categoría"):
        op.apuntar(yo, "gasto_personal", {"fecha": "2026-02-10", "importe": "10", "banco": "banco"})
    with pytest.raises(DatoInvalido, match="Elige la categoría"):       # una de ingresos no vale para un gasto
        _gasto(yo, "2026-02-10", "10", categoria="dividendos")
    op.deshacer(yo, id_op)
    assert cont.saldo(yo, "550") == 0 and eco.movimientos(yo, 2026) == []


def test_gasto_compartido_y_lo_que_me_deben(yo):
    _gasto(yo, "2026-03-01", "101,01", categoria="casa_compartida", mi_parte_pct="50", concepto="Compra del mes")
    assert cont.saldo(yo, "550") == 5051 and cont.saldo(yo, "552") == 5050 and cont.saldo(yo, "572") == -10101
    [m] = eco.movimientos(yo, 2026)
    assert (m["importe"], m["resto"], m["total"], m["categoria"]) == (5051, 5050, 10101, "Gastos compartidos de casa")
    assert eco.panel(yo, 2026, date(2026, 3, 31))["me_deben"] == 5050
    plan = op.preparar(yo, "gasto_compartido_cobro", {"fecha": "2026-03-10", "importe": "80", "banco": "banco"})
    assert any("Solo te deben 50,50 €" in a for a in plan.avisos)
    op.apuntar(yo, "gasto_compartido_cobro", {"fecha": "2026-03-10", "importe": "50,50", "banco": "banco"})
    assert cont.saldo(yo, "552") == 0 and cont.saldo(yo, "550") == 5051          # cobrarlo no es un ingreso
    assert eco.panel(yo, 2026, date(2026, 3, 31))["gastos"]["total"] == 5051
    with pytest.raises(DatoInvalido, match="Tu parte"):
        _gasto(yo, "2026-03-01", "10", mi_parte_pct="0")


def test_panel_anual_con_media_y_estimacion(yo):
    _gasto(yo, "2026-01-10", "300,00")
    _gasto(yo, "2026-02-10", "330,00")
    _gasto(yo, "2026-03-10", "270,00")
    _gasto(yo, "2026-02-01", "900,00", categoria="vivienda")
    eco.guardar_presupuesto(yo, 2026, {CAT("alimentacion"): 28000, CAT("vivienda"): 90000})
    cliente = ter.crear_tercero(yo, nombre="Cliente", es_cliente=1)
    op.apuntar(yo, "factura_emitida", {"fecha": "2026-02-10", "numero": "F26_001", "base": "5.000,00",
                                       "iva_pct": "21", "ret_pct": "0", "tercero": cliente})
    p = eco.panel(yo, 2026, date(2026, 3, 31))
    assert p["meses_transcurridos"] == 3
    variables = next(b for b in p["bloques"] if b["clase"] == "variable")
    comida = next(f for f in variables["filas"] if f["nombre"] == "Alimentación")
    assert comida["meses"][:4] == [30000, 33000, 27000, 0]
    assert (comida["total"], comida["media"], comida["estimacion"]) == (90000, 30000, 360000)
    assert (comida["presupuesto_mes"], comida["presupuesto"]) == (28000, 336000)
    assert p["gastos"]["total"] == 180000 and p["gastos"]["media"] == 60000 and p["gastos"]["presupuesto"] == 1416000
    assert p["actividad"] == 500000 and p["ahorro"] == 500000 - 180000
    assert p["ahorro_meses"][:3] == [-30000, -123000, -27000]
    # un año ya terminado se promedia entre doce; uno que no ha empezado, sin media
    assert eco.panel(yo, 2026, date(2027, 5, 1))["gastos"]["media"] == 15000
    assert eco.panel(yo, 2027, date(2026, 3, 31))["gastos"]["media"] == 0
    assert [m["fecha"] for m in eco.movimientos(yo, 2026, mes=2)] == ["2026-02-10", "2026-02-01"]
    assert len(eco.movimientos(yo, 2026, categoria_id=CAT("vivienda"))) == 1


def test_presupuesto_por_categoria_y_anio(yo):
    eco.guardar_presupuesto(yo, 2026, {CAT("ocio"): 5000, CAT("ropa"): 4000})
    eco.guardar_presupuesto(yo, 2026, {CAT("ocio"): 6000, CAT("ropa"): None})
    assert eco.presupuesto(yo, 2026) == {CAT("ocio"): 6000} and eco.presupuesto(yo, 2027) == {}
    assert yo.execute("SELECT count(*) FROM presupuesto_personal").fetchone()[0] == 1
    with pytest.raises(DatoInvalido, match="negativo"):
        eco.guardar_presupuesto(yo, 2026, {CAT("ocio"): -1})
    with pytest.raises(DatoInvalido, match="no existe"):
        eco.guardar_presupuesto(yo, 2026, {"no-existe": 100})


def test_pantallas_de_la_economia_personal(yo, entrar):
    c = entrar(crear_app(yo))
    todo = {m: 2 for m in ("economia", "contabilidad", "configuracion")}
    assert "Economía personal" in [a for a, _ in menu_para(todo, yo)]
    for url in ("/economia", "/economia?anio=2025", "/economia/movimientos", "/economia/movimientos?mes=2",
                "/economia/presupuesto", "/economia/categorias", "/ayuda/economia"):
        assert c.get(url).status_code == 200, url
    html = c.get("/contabilidad/operacion/gasto_personal?_volver=/economia").get_data(as_text=True)
    assert "Alimentación" in html and "Mi parte %" in html and 'name="_volver" value="/economia"' in html
    t = _token(html)
    r = c.post("/contabilidad/operacion/gasto_personal", data={
        "_token": t, "accion": "apuntar", "_volver": "/economia", "fecha": "2026-02-10", "importe": "45,00",
        "categoria": CAT("ocio"), "banco": "banco", "concepto": "Cine", "mi_parte_pct": "100"})
    assert r.status_code == 302 and r.headers["Location"].endswith("/economia")
    assert "45,00 €" in c.get("/economia?anio=2026").get_data(as_text=True)
    movimientos = c.get("/economia/movimientos?anio=2026").get_data(as_text=True)
    assert "Cine" in movimientos and "Deshacer" in movimientos
    r = c.post("/economia/presupuesto", data={"_token": t, "anio": "2026", f"mes:{CAT('ocio')}": "60,00"},
               headers={"Referer": "http://127.0.0.1/economia/presupuesto?anio=2026"}, follow_redirects=True)
    assert "Presupuesto de 2026 guardado" in r.get_data(as_text=True) and eco.presupuesto(yo, 2026) == {CAT("ocio"): 6000}
    r = c.post("/economia/categorias", data={"_token": t, "accion": "nueva", "nombre": "Mascotas", "clase": "variable",
                                             "tratamiento": "ninguno"},
               headers={"Referer": "http://127.0.0.1/economia/categorias"}, follow_redirects=True)
    assert "Categoría añadida" in r.get_data(as_text=True) and "Mascotas" in r.get_data(as_text=True)
    # el resumen de contabilidad ofrece las operaciones personales
    resumen = c.get("/contabilidad").get_data(as_text=True)
    assert "Gasto personal" in resumen and "Economía personal" in resumen


def test_sin_economia_personal_no_hay_pantallas_ni_operaciones(yo, entrar):
    from cerengest import modulos

    modulos.guardar(yo, modulos.activos(yo) - {"economia"})       # P24: la persona no la lleva aquí (módulo)
    c = entrar(crear_app(yo))
    assert c.get("/economia").status_code == 404 and c.get("/ayuda/economia").status_code == 404
    assert c.get("/contabilidad/operacion/gasto_personal").status_code == 404
    assert "Gasto personal" not in c.get("/contabilidad").get_data(as_text=True)
    assert "Economía personal" not in [a for a, _ in menu_para({"economia": 2, "contabilidad": 2}, yo)]
    assert c.get("/contabilidad/operacion/impuesto_130").status_code == 200      # lo de su actividad sigue


def test_en_la_comunidad_no_existe_la_economia_personal(con, entrar):
    c = entrar(crear_app(con))
    for url in ("/economia", "/economia/movimientos", "/economia/presupuesto", "/economia/categorias",
                "/ayuda/economia", "/contabilidad/operacion/gasto_personal"):
        assert c.get(url).status_code == 404, url
    ayuda = c.get("/ayuda/contabilidad").get_data(as_text=True)
    assert "Economía personal" not in ayuda
    assert "Economía personal" not in [a for a, _ in menu_para({m: 2 for m in ("economia", "contabilidad")}, con)]
    assert "gasto_personal" not in persona.tipos_operacion(con)


# --- Tarea 6: ingresos personales sin factura y su tratamiento en la renta --------------------------------------------

def _ingreso(con, fecha, importe, categoria, **extra):
    return op.apuntar(con, "ingreso_personal", {"fecha": fecha, "importe": importe, "categoria": CAT(categoria),
                                                "banco": "banco", **extra})


def test_un_ingreso_personal_no_es_ingreso_de_la_actividad(yo):
    datos = {"fecha": "2026-04-10", "importe": "81,00", "categoria": CAT("dividendos"), "banco": "banco",
             "retencion": "19,00"}
    plan = op.preparar(yo, "ingreso_personal", datos)
    assert any(a.startswith("Dividendos e intereses: Rendimiento del capital mobiliario") for a in plan.avisos)
    assert dict(plan.detalle)["Importe íntegro"] == 10000
    id_op = op.apuntar(yo, "ingreso_personal", datos)
    o = yo.execute("SELECT ambito, concepto, importe_cent, datos FROM operaciones WHERE id = ?", (id_op,)).fetchone()
    assert (o["ambito"], o["concepto"], o["importe_cent"]) == ("personal", "Dividendos e intereses", 8100)
    assert cont.saldo(yo, "572") == 8100 and cont.saldo(yo, "550") == -8100
    assert cont.saldo(yo, "7") == 0 and cont.saldo(yo, "473") == 0          # ni ingreso ni retención de la actividad
    assert md.borrador(yo, "130", 2026, "2T").casillas["01"] == 0


def test_tratamiento_propuesto_por_la_categoria_y_elegido_por_la_persona(yo):
    from cerengest import economia_fiscal as fiscal

    _ingreso(yo, "2026-01-05", "1.000,00", "de_la_comunidad")                     # no va a la renta por aquí
    _ingreso(yo, "2026-02-01", "81,00", "dividendos", retencion="19,00")
    _ingreso(yo, "2026-03-01", "40,50", "dividendos")
    _ingreso(yo, "2026-03-10", "300,00", "ventas", coste="120,00")
    _ingreso(yo, "2026-03-11", "50,00", "ventas", coste="80,00")                  # vendido por menos de lo que costó
    _ingreso(yo, "2026-04-01", "2.000,00", "otros_ingresos", tratamiento="donacion")   # lo decide la persona
    _ingreso(yo, "2026-05-01", "60,00", "juego", tratamiento="ninguno")           # y también que no vaya
    por = {p["tratamiento"]: p for p in fiscal.para_la_renta(yo, 2026)}
    assert set(por) == {"capital_mobiliario", "venta_objeto", "donacion"}
    assert (por["capital_mobiliario"]["n"], por["capital_mobiliario"]["integro"],
            por["capital_mobiliario"]["retencion"]) == (2, 10000 + 4050, 1900)
    assert (por["venta_objeto"]["integro"], por["venta_objeto"]["coste"], por["venta_objeto"]["ganancia"]) == (
        35000, 20000, 15000)
    assert por["donacion"]["integro"] == 200000 and "Sucesiones y Donaciones" in por["donacion"]["propuesta"]
    assert fiscal.para_la_renta(yo, 2025) == []
    from cerengest import renta

    assert [p["tratamiento"] for p in renta.resumen(yo, 2026)["personales"]] == [
        "capital_mobiliario", "venta_objeto", "donacion"]
    # el panel los cuenta como ingresos personales, por categoría
    p = eco.panel(yo, 2026, date(2026, 12, 31))
    assert p["ingresos"]["total"] == 100000 + 8100 + 4050 + 30000 + 5000 + 200000 + 6000
    assert p["gastos"]["total"] == 0 and p["ahorro"] == p["ingresos"]["total"]


def test_datos_que_no_casan_con_el_tratamiento(yo):
    with pytest.raises(DatoInvalido, match="solo se anota en dividendos"):
        _ingreso(yo, "2026-02-01", "100", "otros_ingresos", retencion="19")
    with pytest.raises(DatoInvalido, match="solo se anota en la venta"):
        _ingreso(yo, "2026-02-01", "100", "dividendos", coste="50")
    with pytest.raises(DatoInvalido, match="Elige cómo va en la renta"):
        _ingreso(yo, "2026-02-01", "100", "otros_ingresos", tratamiento="no-existe")
    with pytest.raises(DatoInvalido, match="Elige la categoría"):
        _ingreso(yo, "2026-02-01", "100", "ocio")                                 # una de gastos


def test_el_efectivo_ingresado_en_el_banco_es_un_traspaso(yo):
    _ingreso(yo, "2026-01-05", "500,00", "otros_ingresos", banco="caja")
    op.apuntar(yo, "traspaso", {"fecha": "2026-01-10", "origen": "caja", "destino": "banco", "importe": "400,00"})
    assert cont.saldo(yo, "570") == 10000 and cont.saldo(yo, "572") == 40000
    p = eco.panel(yo, 2026, date(2026, 1, 31))
    assert p["ingresos"]["total"] == 50000                       # el traspaso no suma como ingreso
    assert len(eco.movimientos(yo, 2026)) == 1


def test_pantallas_del_ingreso_personal_y_de_la_renta(yo, entrar):
    c = entrar(crear_app(yo))
    html = c.get("/contabilidad/operacion/ingreso_personal").get_data(as_text=True)
    assert "Dividendos e intereses" in html and "En la renta" in html and "Lo que propone la categoría" in html
    r = c.post("/contabilidad/operacion/ingreso_personal", data={
        "_token": _token(html), "accion": "previa", "fecha": "2026-02-10", "importe": "300,00",
        "categoria": CAT("ventas"), "banco": "banco", "coste": "120,00"})
    previa = r.get_data(as_text=True)
    assert "Venta de objetos personales: Posible ganancia patrimonial" in previa and "180,00" in previa
    r = c.post("/contabilidad/operacion/ingreso_personal", data={
        "_token": _token(html), "accion": "apuntar", "fecha": "2026-02-10", "importe": "300,00",
        "categoria": CAT("ventas"), "banco": "banco", "coste": "120,00"})
    assert r.status_code == 302
    pagina = c.get("/contabilidad/modelos/renta?anio=2026").get_data(as_text=True)
    assert "Ingresos personales que pueden ir a la renta" in pagina and "180,00 €" in pagina
    assert "Venta de objetos" in c.get("/economia/movimientos?anio=2026").get_data(as_text=True)
    assert "Apuntar un ingreso personal" in c.get("/economia").get_data(as_text=True)
