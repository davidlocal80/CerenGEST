"""P25, tareas 2 a 4: una persona ligada a varias entidades (su comunidad y su pareja), cada una con su motivo y su
cuenta; lo que viaja dice de qué tipo es; y el reparto de una pareja al céntimo."""

from __future__ import annotations

import re

import pytest

from cerengest import contabilidad as cont
from cerengest import documentos as docs
from cerengest import grupo, grupo_reparto
from cerengest import imputaciones as imp
from cerengest import operaciones as op
from cerengest import terceros as ter
from cerengest.bd import id_fijo, nuevo_id, transaccion
from cerengest.modelos import modelo_130
from cerengest.terceros import DatoInvalido
from cerengest.web import crear_app, menu_para

NIF_COMUNIDAD, NIF_ANA, NIF_LUIS = "B12345674", "12345678Z", "X1234567L"
CAT = lambda clave: id_fijo("categoria_personal", clave)      # noqa: E731


def _token(html: str) -> str:
    return re.search(r'name="_token" value="([^"]+)"', html).group(1)


@pytest.fixture
def comunidad(con):
    docs.guardar_datos_estudio(con, nombre="Estudio de prueba C.B.", nif=NIF_COMUNIDAD)
    codigo = op.nuevo_socio(con, "Ana", 100)
    op.cambiar_bolsa(con, codigo, nif=NIF_ANA, nombre_fiscal="Apellido Apellido Ana")
    cliente = ter.crear_tercero(con, nombre="Cliente", es_cliente=1)
    op.apuntar(con, "factura_emitida", {"fecha": "2026-02-10", "numero": "F26_001", "base": "1.000,00",
                                        "iva_pct": "21", "ret_pct": "15", "tercero": cliente})
    return con


@pytest.fixture
def pareja(con_grupo):
    docs.guardar_datos_estudio(con_grupo, nombre="Ana y Luis")
    ana = op.nuevo_socio(con_grupo, "Ana", "50")
    luis = op.nuevo_socio(con_grupo, "Luis", "50")
    op.cambiar_bolsa(con_grupo, ana, nif=NIF_ANA, nombre_fiscal="Apellido Apellido Ana")
    op.cambiar_bolsa(con_grupo, luis, nif=NIF_LUIS, nombre_fiscal="Apellido Apellido Luis")
    return con_grupo


@pytest.fixture
def ana(con_persona):
    docs.guardar_datos_estudio(con_persona, nombre="Ana Apellido", nif=NIF_ANA)
    return con_persona


def _vincular_las_dos(comunidad, pareja, ana):
    codigo = imp.crear_vinculo(comunidad, "socio_ana")
    v_comunidad = imp.vincular_con_comunidad(ana, "Estudio de prueba C.B.", NIF_COMUNIDAD, codigo)
    codigo = imp.crear_vinculo(pareja, "socio_ana")
    v_pareja = imp.vincular_con_comunidad(ana, "Ana y Luis", grupo.identificador(pareja), codigo)
    return v_comunidad, v_pareja


# --- Tarea 2: vínculos generales -------------------------------------------------------------------------------------

def test_migracion_m83_conserva_los_vinculos_de_p15(tmp_path, monkeypatch, almacen_memoria):
    from cerengest import entidad, esquema

    monkeypatch.setattr(esquema, "VERSION_ACTUAL", 82)
    con, _ = entidad.crear_entidad(tmp_path, "m83", "M83", "persona_fisica")
    id_v = nuevo_id()
    with transaccion(con):
        con.execute("INSERT INTO vinculos_entidad (id, papel, nif_comunidad, nif_socio, nombre, secreto, creado)"
                    " VALUES (?, 'socio', ?, ?, 'Comunidad', ?, '2026-01-01')", (id_v, NIF_COMUNIDAD, NIF_ANA, "ab" * 32))
    monkeypatch.setattr(esquema, "VERSION_ACTUAL", len(esquema.MIGRACIONES))
    assert esquema.migrar(con) >= 83
    v = con.execute("SELECT * FROM vinculos_entidad WHERE id = ?", (id_v,)).fetchone()
    assert (v["motivo"], v["cuenta"], v["secreto"]) == ("empresa", None, "ab" * 32)
    assert imp.cuenta_de(v) == "5521"                    # la de P24
    # volver a vincular la misma comunidad conserva su cuenta
    assert imp._cuenta_para(con, NIF_COMUNIDAD, "Comunidad") == "5521"
    con.close()


def test_una_persona_con_su_comunidad_y_su_pareja(comunidad, pareja, ana):
    v_comunidad, v_pareja = _vincular_las_dos(comunidad, pareja, ana)
    activos = {v["id"]: v for v in imp.vinculos(ana, "socio")}
    assert set(activos) == {v_comunidad, v_pareja}
    assert (activos[v_comunidad]["motivo"], imp.cuenta_de(activos[v_comunidad])) == ("empresa", "5521")
    assert (activos[v_pareja]["motivo"], imp.cuenta_de(activos[v_pareja])) == ("pareja", "55211")
    assert activos[v_pareja]["nif_comunidad"] == grupo.identificador(pareja)
    # en la pareja, el vínculo con Ana lleva el identificador en lugar del NIF
    en_pareja = imp.vinculo_de_socio(pareja, "socio_ana")
    assert (en_pareja["nif_comunidad"], en_pareja["motivo"]) == (grupo.identificador(pareja), "pareja")
    # vincular otra vez la pareja (un código nuevo) anula el anterior y conserva la cuenta
    codigo = imp.crear_vinculo(pareja, "socio_ana", "familia")
    otro = imp.vincular_con_comunidad(ana, "Ana y Luis", grupo.identificador(pareja), codigo, "familia")
    assert imp.cuenta_de(imp.vinculo(ana, otro)) == "55211" and imp.vinculo(ana, v_pareja) is None
    with pytest.raises(DatoInvalido, match="motivo"):
        imp.crear_vinculo(pareja, "socio_luis", "herencia")


def test_un_miembro_sin_nif_no_se_vincula(pareja):
    op.cambiar_bolsa(pareja, "socio_luis", nif="")
    with pytest.raises(DatoInvalido, match="Falta el NIF de Luis"):
        imp.crear_vinculo(pareja, "socio_luis")


def test_movimiento_es_de_la_entidad_elegida(comunidad, pareja, ana):
    v_comunidad, v_pareja = _vincular_las_dos(comunidad, pareja, ana)
    datos = {"fecha": "2026-03-01", "importe": "60", "sentido": "sale", "banco": "banco"}
    with pytest.raises(DatoInvalido, match="Elige con qué entidad"):
        op.apuntar(ana, "es_de_la_comunidad", datos)
    op.apuntar(ana, "es_de_la_comunidad", {**datos, "vinculo": v_pareja})
    op.apuntar(ana, "es_de_la_comunidad", {**datos, "importe": "40", "vinculo": v_comunidad})
    assert (cont.saldo(ana, "55211"), cont.saldo(ana, "5521") - cont.saldo(ana, "55211")) == (6000, 4000)
    from cerengest import persona

    campo = next(c for c in persona.tipos_operacion(ana)["es_de_la_comunidad"]["campos"] if c.nombre == "vinculo")
    assert set(campo.opciones) == {"", v_comunidad, v_pareja}


# --- Tarea 3: de qué tipo es lo que viaja ---------------------------------------------------------------------------

def test_lo_de_la_pareja_no_entra_en_el_130(comunidad, pareja, ana, tmp_path):
    _vincular_las_dos(comunidad, pareja, ana)
    op.apuntar(pareja, "ingreso_personal", {"fecha": "2026-06-30", "importe": "81,00", "retencion": "19,00",
                                            "categoria": CAT("dividendos"), "banco": "banco"})
    carpeta = tmp_path / "exportaciones"
    imp.publicar(comunidad, "socio_ana", 2026, "1T", carpeta)
    r = imp.publicar(pareja, "socio_ana", 2026, "0A", carpeta)
    assert r["ruta"] is not None
    with pytest.raises(DatoInvalido, match="año completo"):
        imp.publicar(pareja, "socio_ana", 2026, "1T", carpeta)
    archivos = {a["archivo"]: a for a in imp.en_carpeta(ana, carpeta)}
    assert len(archivos) == 2
    for archivo in archivos:
        imp.traer_de_carpeta(ana, carpeta, archivo)
    capital = imp.recibidas(ana, 2026, tipo="capital_mobiliario")
    assert len(capital) == 1 and imp.tipo_de(capital[0]["datos"]) == "capital_mobiliario"
    assert (capital[0]["datos"]["integro"], capital[0]["datos"]["retenciones"]) == (5000, 950)      # la mitad de 100 y 19
    actividad = imp.recibidas(ana, 2026, tipo="actividad")
    assert len(actividad) == 1 and "tipo" in actividad[0]["datos"]
    # el 130 solo suma lo de la comunidad
    t = imp.del_periodo(ana, 2026, "1T")
    assert t["n"] == 1 and t["comunidades"] == ["Estudio de prueba C.B."]
    assert modelo_130.actividad(ana, 2026, "2026-03-31")["imputado"]["n"] == 1
    # el archivo de la pareja no se abre en la entidad de Luis sin su vínculo
    assert imp.en_carpeta(pareja, carpeta) == []


def test_una_imputacion_de_antes_sin_tipo_es_de_actividad():
    assert imp.tipo_de({"ingresos": 1}) == "actividad"
    assert imp.tipo_de({"tipo": "capital_mobiliario"}) == "capital_mobiliario"


# --- Tarea 4: reparto de una pareja o familia ----------------------------------------------------------------------

def test_reparto_al_centimo_entre_tres(con_grupo):
    a = op.nuevo_socio(con_grupo, "Ana", "33.33")
    b = op.nuevo_socio(con_grupo, "Bea", "33.33")
    c = op.nuevo_socio(con_grupo, "Carlos", "33.34")
    op.apuntar(con_grupo, "socio_aporta", {"fecha": "2026-01-02", "socio": a, "importe": "100", "banco": "banco"})
    op.apuntar(con_grupo, "gasto_personal", {"fecha": "2026-01-03", "importe": "100", "categoria": CAT("ocio"),
                                             "banco": "banco"})
    r = grupo_reparto.reparto(con_grupo, "2026-01-01", "2026-12-31")
    filas = {f["miembro"]["codigo"]: f for f in r["miembros"]}
    assert [filas[x]["toca"] for x in (a, b, c)] == [3333, 3333, 3334]
    assert sum(f["toca"] for f in filas.values()) == r["comun"] == 10000
    assert [filas[x]["saldo"] for x in (a, b, c)] == [6667, -3333, -3334]
    assert sum(f["saldo"] for f in filas.values()) == 0
    assert grupo_reparto.repartir(1, {"x": op.D(50), "y": op.D(50)}) == {"x": 1, "y": 0}


def test_reparto_con_un_gasto_pagado_por_un_miembro_y_un_ingreso(pareja):
    op.apuntar(pareja, "socio_aporta", {"fecha": "2026-02-01", "socio": "socio_ana", "importe": "300", "banco": "banco"})
    op.apuntar(pareja, "gasto_personal", {"fecha": "2026-02-02", "importe": "200", "categoria": CAT("ocio"),
                                          "banco": "banco"})
    op.apuntar(pareja, "gasto_personal", {"fecha": "2026-02-03", "importe": "90", "categoria": CAT("ocio"),
                                          "banco": "socio_luis"})
    op.apuntar(pareja, "ingreso_personal", {"fecha": "2026-02-04", "importe": "10", "categoria": CAT("dividendos"),
                                            "banco": "banco"})
    r = grupo_reparto.reparto(pareja, "2026-01-01", "2026-12-31")
    filas = {f["miembro"]["codigo"]: f for f in r["miembros"]}
    assert r["comun"] == 28000                           # 200 + 90 − 10
    assert (filas["socio_ana"]["puesto"], filas["socio_ana"]["toca"], filas["socio_ana"]["saldo"]) == (30000, 14000, 16000)
    assert (filas["socio_luis"]["puesto"], filas["socio_luis"]["toca"], filas["socio_luis"]["saldo"]) == (9000, 14000, -5000)
    # el año siguiente, nada
    assert grupo_reparto.reparto(pareja, "2027-01-01", "2027-12-31")["comun"] == 0


def test_porcentajes_que_no_suman_100(pareja):
    op.cambiar_bolsa(pareja, "socio_luis", participacion="40")
    assert grupo_reparto.reparto(pareja, "2026-01-01", "2026-12-31")["avisos"]
    with pytest.raises(DatoInvalido, match="100 %"):
        imp.datos_imputacion(pareja, "socio_ana", 2026, "0A")


# --- Pantallas ------------------------------------------------------------------------------------------------------

def test_pantallas_de_vinculos_en_la_persona(comunidad, ana, entrar):
    c = entrar(crear_app(ana))
    html = c.get("/configuracion/vinculos").get_data(as_text=True)
    assert "Vincular con otra entidad" in html and "Aún no te has vinculado" in html
    codigo = imp.crear_vinculo(comunidad, "socio_ana")
    r = c.post("/configuracion/vinculos/vincular", data={"_token": _token(html), "nombre": "Estudio de prueba C.B.",
                                                          "nif": NIF_COMUNIDAD, "codigo": codigo, "motivo": ""})
    assert r.status_code == 302
    html = c.get("/configuracion/vinculos").get_data(as_text=True)
    assert "Estudio de prueba C.B." in html and "Empresa" in html and "Cuenta 5521" in html
    assert c.get("/ayuda/configuracion").status_code == 200
    assert c.get("/economia/reparto").status_code == 404           # solo en una pareja o familia
    assert "Vínculos con otras entidades" in c.get("/ayuda/configuracion").get_data(as_text=True)


def test_pantallas_de_vinculos_y_reparto_en_la_pareja(pareja, entrar):
    c = entrar(crear_app(pareja))
    html = c.get("/configuracion/vinculos").get_data(as_text=True)
    assert grupo.identificador(pareja) in html and "Vincular con su entidad" in html
    r = c.post("/configuracion/vinculos/crear", data={"_token": _token(html), "socio": "socio_ana", "motivo": "pareja"})
    assert r.status_code == 302
    html = c.get("/configuracion/vinculos").get_data(as_text=True)
    assert re.search(r"[A-Z2-9]{5}-[A-Z2-9]{5}-[A-Z2-9]{5}-[A-Z2-9]{5}", html)
    r = c.post("/configuracion/vinculos/publicar", data={"_token": _token(html), "socio": "socio_ana", "anio": "2026"})
    assert r.status_code == 302
    assert imp.publicadas(pareja, 2026)[0]["datos"]["tipo"] == "capital_mobiliario"
    for url in ("/economia/reparto", "/economia/reparto?anio=todo", "/economia/reparto?anio=2025", "/economia",
                "/contabilidad/operacion/gasto_personal", "/contabilidad/operacion/socio_aporta", "/ayuda/economia"):
        assert c.get(url).status_code == 200, url
    assert c.get("/contabilidad/operacion/impuesto_130").status_code == 404
    assert c.get("/contabilidad/modelos").status_code == 404        # sin el módulo de impuestos
    areas = [a for a, _ in menu_para({m: 2 for m in ("economia", "configuracion", "bancos")}, pareja)]
    assert "Economía personal" in areas


def test_en_la_comunidad_sigue_la_pantalla_de_p15(comunidad, entrar):
    c = entrar(crear_app(comunidad))
    assert c.get("/configuracion/vinculos").status_code == 404
    assert c.get("/economia/reparto").status_code == 404
    assert c.get("/contabilidad/modelos/imputaciones").status_code == 200


# --- Tarea 5: un movimiento no se cuenta en dos entidades ----------------------------------------------------------

def test_un_pago_de_ana_para_la_pareja_se_cuenta_una_sola_vez(comunidad, pareja, ana, tmp_path):
    """Criterio de aceptación: ningún movimiento queda contado en dos entidades. Ana paga con su tarjeta una cena que
    es de la pareja: en su entidad no es un gasto suyo (la pareja le debe), y en la pareja es un gasto común que pagó
    Ana de su bolsillo. Y al revés: la pareja paga algo de Ana."""
    from cerengest import bancos, economia
    from cerengest import movimientos_entre as entre
    from test_movimientos_entre import _movimiento

    _, v_pareja = _vincular_las_dos(comunidad, pareja, ana)
    carpeta = tmp_path / "exportaciones"
    mi_banco = op.nuevo_banco(ana, "Mi banco")
    mov = _movimiento(ana, mi_banco, -9000, "CENA")
    assert {v["nombre"] for v in entre.otras(ana)} == {"Estudio de prueba C.B.", "Ana y Luis"}
    entre.marcar(ana, mov["id"], v_pareja, carpeta)
    assert cont.saldo(ana, "55211") == 9000 and cont.saldo(ana, "550") == 0       # la pareja le debe; no es gasto suyo
    assert economia.panel(ana, 2026)["gastos"]["total"] == 0
    # la comunidad no lo ve: no se abre con su vínculo
    assert entre.en_carpeta(comunidad, carpeta) == []
    # la pareja lo trae una vez y lo apunta como gasto común pagado por Ana
    assert entre.traer(pareja, carpeta) == 1 and entre.traer(pareja, carpeta) == 0
    [m] = entre.bandeja(pareja)
    tipo, datos = entre.formulario_comunidad(pareja, m["id"])
    assert tipo == "gasto_personal" and datos["banco"] == "socio_ana"
    id_op = op.apuntar(pareja, tipo, {**datos, "categoria": CAT("ocio")})
    entre.confirmar_con(pareja, m["id"], id_op)
    assert cont.saldo(pareja, grupo.CUENTA_COMUN) == 9000
    filas = {f["miembro"]["codigo"]: f for f in grupo_reparto.reparto(pareja, "2026-01-01", "2026-12-31")["miembros"]}
    assert (filas["socio_ana"]["puesto"], filas["socio_ana"]["saldo"]) == (9000, 4500)
    # al revés: la pareja pagó con la cuenta común algo de Ana
    mov_p = _movimiento(pareja, "banco", -3000, "LIBRO", cuenta="018299990000054321")
    [vp] = [v for v in entre.otras(pareja) if v["socio"] == "socio_ana"]
    entre.marcar(pareja, mov_p["id"], vp["id"], carpeta)
    assert cont.saldo(pareja, grupo.CUENTA_COMUN) == 9000                      # no es un gasto de la pareja
    assert entre.traer(ana, carpeta) == 1
    [ma] = entre.bandeja(ana)
    entre.confirmar_persona(ana, ma["id"])
    assert cont.saldo(ana, "55211") == 9000 - 3000 and cont.saldo(ana, "5521") - cont.saldo(ana, "55211") == 0
    assert bancos.obtener(pareja, mov_p["id"])["estado"] == "apuntado"


# --- Tarea 6: resumen para la renta con todos los vínculos ---------------------------------------------------------

def test_resumen_para_la_renta_con_la_comunidad_y_la_pareja(comunidad, pareja, ana, tmp_path, entrar):
    """Criterio de aceptación: Ana, ligada a la comunidad y a su pareja, ve en su resumen lo de las dos, cada cosa con
    su origen. A mano: la comunidad factura 1.000 € con un 15 % de retención y Ana tiene el 100 %: rendimiento previo
    1.000, difícil justificación 5 % = 50, rendimiento 950 y retenciones 150. La pareja cobra 100 € íntegros de
    dividendos con 19 € de retención y Ana tiene el 50 %: 50 € y 9,50 €."""
    from cerengest import renta

    _vincular_las_dos(comunidad, pareja, ana)
    op.apuntar(pareja, "ingreso_personal", {"fecha": "2026-06-30", "importe": "81,00", "retencion": "19,00",
                                            "categoria": CAT("dividendos"), "banco": "banco"})
    carpeta = tmp_path / "exportaciones"
    imp.publicar(comunidad, "socio_ana", 2026, "0A", carpeta)
    imp.publicar(pareja, "socio_ana", 2026, "0A", carpeta)
    for a in imp.en_carpeta(ana, carpeta):
        imp.traer_de_carpeta(ana, carpeta, a["archivo"])
    r = renta.resumen(ana, 2026)
    [de_la_comunidad] = r["atribuido"]["filas"]
    assert de_la_comunidad["comunidad"] == "Estudio de prueba C.B."
    assert (r["atribuido"]["previo"], r["atribuido"]["dificil_justificacion"], r["rendimiento"], r["retenciones"]) == (
        100000, 5000, 95000, 15000)
    [de_la_pareja] = r["de_otras"]
    assert (de_la_pareja["de"], de_la_pareja["identificador"]) == ("Ana y Luis", grupo.identificador(pareja))
    assert (de_la_pareja["integro"], de_la_pareja["retenciones"], de_la_pareja["participacion"]) == (5000, 950, "50")
    assert r["capital_total"]["integro"] == 5000
    assert any("asesoría" in a for a in r["avisos"])
    html = entrar(crear_app(ana)).get("/contabilidad/modelos/renta?anio=2026").get_data(as_text=True)
    assert "Lo que te atribuyen tu pareja o tu familia" in html and "Ana y Luis" in html
    assert "Estudio de prueba C.B." in html


def test_resumen_para_la_renta_desde_la_economia(ana, pareja, entrar):
    from cerengest import modulos

    modulos.guardar(ana, modulos.de_partida("economia"))            # una persona sin actividad
    c = entrar(crear_app(ana))
    assert c.get("/contabilidad/modelos/renta").status_code == 404
    html = c.get("/economia/renta?anio=2026").get_data(as_text=True)
    assert "Resumen para la renta · 2026" in html and "Modelos de impuestos</a>" not in html
    assert entrar(crear_app(pareja)).get("/economia/renta").status_code == 404


def test_una_pareja_sin_contabilidad_confirma_por_la_economia(comunidad, pareja, ana, tmp_path, entrar):
    """En una pareja sin el módulo de contabilidad, confirmar un movimiento que llega de un miembro lleva al gasto de
    casa por la economía (no a Contabilidad, que no existe), y ahí se apunta."""
    from cerengest import modulos
    from cerengest import movimientos_entre as entre
    from test_movimientos_entre import _movimiento

    modulos.guardar(pareja, modulos.de_partida("organizarse"))
    _, v_pareja = _vincular_las_dos(comunidad, pareja, ana)
    carpeta = tmp_path / "exportaciones"
    mov = _movimiento(ana, op.nuevo_banco(ana, "Mi banco"), -9000, "CENA")
    entre.marcar(ana, mov["id"], v_pareja, carpeta)
    c = entrar(crear_app(pareja, carpeta_exportaciones=carpeta, carpeta_recibidos=tmp_path / "r"))
    html = c.get("/contabilidad/bancos/de-otra-entidad").get_data(as_text=True)
    assert "pagado o cobrado por el miembro" in html
    c.post("/contabilidad/bancos/de-otra-entidad/traer", data={"_token": _token(html)})
    [m] = entre.bandeja(pareja)
    r = c.post(f"/contabilidad/bancos/de-otra-entidad/{m['id']}", data={"_token": _token(html), "accion": "confirmar"})
    assert r.status_code == 302 and r.headers["Location"].startswith("/economia/apuntar/gasto_personal")
    html = c.get(r.headers["Location"]).get_data(as_text=True)
    assert "Quién paga" in html and "socio_ana" in html
    assert c.get("/economia/apuntar/socio_aporta").status_code == 200           # lo de los miembros, también
    assert "/economia/apuntar/gasto_personal" in c.get("/economia").get_data(as_text=True)
