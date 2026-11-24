"""P15, tarea 3: el 130 de una persona física (su actividad y lo que le atribuye la comunidad), su pago y el resumen
para la renta."""

from __future__ import annotations

import re

import pytest

from cerengest import contabilidad as cont
from cerengest import documentos as docs
from cerengest import imputaciones as imp
from cerengest import limites
from cerengest import modelos as md
from cerengest import operaciones as op
from cerengest import persona, renta
from cerengest import terceros as ter
from cerengest.bd import ahora, nuevo_id, transaccion
from cerengest.modelos import modelo_130
from cerengest.terceros import DatoInvalido
from cerengest.web import crear_app

NIF_COMUNIDAD, NIF_PERSONA = "B12345674", "12345678Z"


def _token(html: str) -> str:
    return re.search(r'name="_token" value="([^"]+)"', html).group(1)


@pytest.fixture
def yo(con_persona):
    con = con_persona
    docs.guardar_datos_estudio(con, nombre="Persona Apellido", nif=NIF_PERSONA)
    return con


def _factura(con, fecha, base, ret="15"):
    cliente = con.execute("SELECT id FROM terceros WHERE nombre = 'Cliente'").fetchone()
    cliente = cliente[0] if cliente else ter.crear_tercero(con, nombre="Cliente", es_cliente=1)
    n = con.execute("SELECT count(*) FROM operaciones WHERE tipo = 'factura_emitida'").fetchone()[0] + 1
    return op.apuntar(con, "factura_emitida", {"fecha": fecha, "numero": f"F{fecha[2:4]}_{n:03d}", "base": base,
                                               "iva_pct": "21", "ret_pct": ret, "tercero": cliente})


def _gasto(con, fecha, importe, tipo="629", **extra):
    return op.apuntar(con, "gasto_sin_factura", {"fecha": fecha, "concepto": "Gasto", "total": importe,
                                                 "tipo_gasto": tipo, "grupo": "comunes", "banco": "banco", **extra})


def _vinculo(con) -> dict:
    fila = con.execute("SELECT * FROM vinculos_entidad WHERE papel = 'socio' AND estado = 'activo'").fetchone()
    if fila is None:
        with transaccion(con):
            con.execute("INSERT INTO vinculos_entidad (id, papel, nif_comunidad, nif_socio, nombre, secreto, creado)"
                        " VALUES (?, 'socio', ?, ?, 'Estudio de prueba C.B.', ?, ?)",
                        (nuevo_id(), NIF_COMUNIDAD, NIF_PERSONA, "ab" * 32, ahora()))
        fila = con.execute("SELECT * FROM vinculos_entidad WHERE papel = 'socio'").fetchone()
    return dict(fila)


def _imputar(con, periodo, ingresos, gastos, dj, retenciones, *, con_retencion=0, ejercicio=2026, a_cuenta=0):
    """Trae una imputación de la comunidad con esas cifras (céntimos), como si la hubiera publicado ella."""
    desde, hasta = imp._fechas(ejercicio, periodo)
    datos = {"clase": "imputacion", "version": 1,
             "comunidad": {"nif": NIF_COMUNIDAD, "nombre": "Estudio de prueba C.B."},
             "socio": {"nif": NIF_PERSONA, "nombre": "Persona Apellido"},
             "ejercicio": ejercicio, "periodo": periodo, "desde": desde, "hasta": hasta, "participacion": "50",
             "ingresos": ingresos, "gastos": gastos, "dificil_justificacion": dj,
             "rendimiento": ingresos - gastos - dj, "retenciones": retenciones, "pagos_a_cuenta": a_cuenta,
             "ingresos_con_retencion": con_retencion, "ejercicio_cerrado": periodo == "0A"}
    return imp.traer(con, imp.cifrar(_vinculo(con), {"clase": "imputacion", "datos": datos,
                                                     "huella": imp._huella(datos), "publicada_en": imp._instante()}))


def _casillas(con, periodo, ejercicio=2026) -> dict:
    return md.borrador(con, "130", ejercicio, periodo).casillas


# --- Las casillas --------------------------------------------------------------------------------------------------------

def test_130_solo_con_la_actividad_propia(yo):
    _factura(yo, "2026-02-10", "1.000,00")              # retención del 15 %: 150
    _gasto(yo, "2026-03-01", "200,00")
    c = _casillas(yo, "1T")
    # previo 800; difícil justificación, el 5 %: 40; el 20 % de 760; menos 150 de retenciones
    assert (c["01"], c["02"], c["03"], c["04"], c["05"], c["06"], c["07"]) == (100000, 24000, 76000, 15200, 0, 15000, 200)
    assert (c["12"], c["13"], c["14"], c["15"], c["16"], c["17"], c["18"], c["19"]) == (200, 0, 200, 0, 0, 200, 0, 200)
    b = md.borrador(yo, "130", 2026, "1T")
    assert [t for t, _ in b.tipos_declaracion] == ["U", "I"] and b.errores() == []
    assert (b.desde, b.hasta) == ("2026-01-01", "2026-03-31")


def test_130_suma_la_imputacion_de_la_comunidad_y_un_solo_tope(yo):
    _factura(yo, "2026-02-10", "1.000,00")
    _gasto(yo, "2026-03-01", "200,00")
    _imputar(yo, "1T", 3000000, 500000, 125000, 300000)
    c = _casillas(yo, "1T")
    assert c["01"] == 100000 + 3000000
    assert c["02"] == 20000 + 500000 + 4000 + 125000          # los dos de difícil justificación caben en el tope
    assert c["06"] == 15000 + 300000 and c["04"] == op._r(op.D(c["03"]) * 20 / 100) == 490200
    assert c["07"] == 490200 - 315000 == c["19"]
    # si entre los dos pasan del máximo anual, se aplica el máximo una sola vez
    _imputar(yo, "1T", 5000000, 500000, 199000, 300000)
    b = md.borrador(yo, "130", 2026, "1T")
    tope = limites.del_anio(2026).dificil_justificacion_maximo_cent
    assert b.casillas["02"] == 20000 + 500000 + tope
    assert any("se aplica el máximo anual" in x["texto"] for x in b.comprobaciones)


def test_avisa_si_falta_la_imputacion_del_trimestre(yo):
    _factura(yo, "2026-02-10", "1.000,00")
    _imputar(yo, "1T", 3000000, 500000, 125000, 300000)
    avisos = lambda per: [x["texto"] for x in md.borrador(yo, "130", 2026, per).comprobaciones]      # noqa: E731
    assert not any("No has traído la imputación" in a for a in avisos("1T"))
    assert any("No has traído la imputación de Estudio de prueba C.B." in a for a in avisos("2T"))
    assert _casillas(yo, "2T")["01"] == 100000          # sin la del 2T, solo lo propio


def test_trimestres_encadenados_y_resultado_negativo_a_deducir(yo):
    modelo_130.guardar_dato(yo, 2026, "0A", modelo_130.DATO_RENDIMIENTO_ANTERIOR, 850000)     # ≤ 9.000 €: minora 100 €
    _factura(yo, "2026-02-10", "1.000,00")              # 1T: el 20 % de 950 son 190; menos 150 de retención: 40
    t1 = _casillas(yo, "1T")
    assert (t1["07"], t1["12"], t1["13"], t1["14"], t1["17"], t1["19"]) == (4000, 4000, 10000, -6000, -6000, -6000)
    assert [t for t, _ in md.borrador(yo, "130", 2026, "1T").tipos_declaracion] == ["B"]
    _factura(yo, "2026-05-10", "9.000,00", ret="0")     # 2T: acumulado 10.000, sin más retención
    t2 = _casillas(yo, "2T")
    assert t2["03"] == 1000000 - 50000 and t2["04"] == 190000
    assert t2["05"] == 4000                              # lo positivo de la 07 del 1T
    assert t2["07"] == 190000 - 4000 - 15000 == 171000
    assert (t2["13"], t2["14"], t2["15"]) == (10000, 161000, 6000)      # se deduce el negativo del 1T
    assert t2["19"] == 155000
    t3 = _casillas(yo, "3T")
    assert t3["05"] == 4000 + 171000 and t3["15"] == 0                  # el negativo ya se dedujo en el 2T
    # en el 4T un resultado negativo ya no es «a deducir»
    assert [t for t, _ in md.borrador(yo, "130", 2026, "4T").tipos_declaracion] == ["N"]


def test_minoracion_por_tramos_y_deduccion_por_vivienda(yo):
    lim = limites.del_anio(2026)
    assert [modelo_130._minoracion(lim, v) for v in (None, 0, 900000, 900001, 1000000, 1100001, 1200000, 1200001)] == [
        0, 10000, 10000, 7500, 7500, 2500, 2500, 0]
    _factura(yo, "2026-02-10", "10.000,00", ret="0")
    modelo_130.guardar_dato(yo, 2026, "1T", modelo_130.DATO_VIVIENDA, 5000)
    c = _casillas(yo, "1T")
    assert c["16"] == 5000 and c["17"] == c["14"] - 5000
    modelo_130.guardar_dato(yo, 2026, "1T", modelo_130.DATO_VIVIENDA, 9999900)       # más del 2 % de la 03
    b = md.borrador(yo, "130", 2026, "1T")
    assert any("casilla 16" in e for e in b.errores())
    with pytest.raises(DatoInvalido, match="No se puede autorizar"):
        md.autorizar(yo, "130", 2026, "1T", "I")
    modelo_130.guardar_dato(yo, 2026, "1T", modelo_130.DATO_VIVIENDA, None)
    assert _casillas(yo, "1T")["16"] == 0
    with pytest.raises(DatoInvalido, match="no se escribe a mano"):
        modelo_130.guardar_dato(yo, 2026, "1T", "01", 100)


def test_gastos_ligados_a_la_comunidad_segun_la_opcion(yo):
    _factura(yo, "2026-02-10", "1.000,00", ret="0")
    _gasto(yo, "2026-03-01", "300,00", tipo="6294", ligado_comunidad="1")       # colegio, ligado a la comunidad
    _gasto(yo, "2026-03-02", "100,00")
    assert modelo_130.ligados(yo, "2026-01-01", "2026-03-31")["apuntados"] == 30000
    assert _casillas(yo, "1T")["02"] == 40000 + 3000                 # cuenta todo: 400 y el 5 % de 600
    persona.guardar_ajustes(yo, ["economia_personal", "simplificada"])      # sin «ligados_en_130»
    assert _casillas(yo, "1T")["02"] == 10000 + 4500                 # sin el colegio: 100 y el 5 % de 900
    persona.guardar_ajustes(yo, ["economia_personal", "ligados_en_130"])    # sin la modalidad simplificada
    assert _casillas(yo, "1T")["02"] == 40000


def test_aviso_del_70_por_ciento_con_retencion(yo):
    _factura(yo, "2025-06-01", "8.000,00")                  # 2025: con retención
    _factura(yo, "2025-07-01", "2.000,00", ret="0")
    _factura(yo, "2026-02-10", "1.000,00")
    ret = modelo_130.retencion_anio_anterior(yo, 2026)
    assert (ret["total"], ret["con_retencion"], str(ret["pct"])) == (1000000, 800000, "80.0")
    assert any("no está obligado a presentar el 130" in x["texto"]
               for x in md.borrador(yo, "130", 2026, "1T").comprobaciones)
    # con la parte de la comunidad baja del 70 %: ya no avisa
    _imputar(yo, "0A", 2000000, 0, 0, 0, con_retencion=100000, ejercicio=2025)
    assert str(modelo_130.retencion_anio_anterior(yo, 2026)["pct"]) == "30.0"
    assert not any("no está obligado" in x["texto"] for x in md.borrador(yo, "130", 2026, "1T").comprobaciones)
    assert modelo_130.retencion_anio_anterior(yo, 2025) is None       # sin ingresos en 2024


# --- El flujo y el pago --------------------------------------------------------------------------------------------------

def test_autorizar_presentar_y_apuntar_el_pago(yo):
    _factura(yo, "2026-02-10", "10.000,00", ret="0")
    id_p = md.autorizar(yo, "130", 2026, "1T", "I")
    nombre, contenido = md.fichero(yo, id_p)
    assert nombre == "130_2026_1T.txt" and b"<T13001000>" in contenido
    id_op = md.registrar_presentacion(yo, id_p, "1301234567890", "2026-04-15")
    pago = yo.execute("SELECT * FROM operaciones WHERE id = ?", (id_op,)).fetchone()
    assert (pago["tipo"], pago["importe_cent"], pago["referencia"]) == ("impuesto_130", 190000, "2026-1T")
    assert cont.saldo(yo, "4732") == 190000
    # el pago fraccionado no se mezcla con las retenciones soportadas (cuenta 473 exacta)
    assert op._movimiento(yo, ["473"], "2026-01-01", "2026-12-31") == 0
    assert _casillas(yo, "1T")["06"] == 0
    # el 2T descuenta lo presentado en el 1T
    _factura(yo, "2026-05-10", "10.000,00", ret="0")
    assert _casillas(yo, "2T")["05"] == 190000
    with pytest.raises(DatoInvalido, match="ya está apuntado"):
        op.apuntar(yo, "impuesto_130", {"fecha": "2026-04-16", "trimestre": "2026-1T", "importe": "10,00",
                                        "banco": "banco"})
    r = renta.resumen(yo, 2026)
    assert r["total_fraccionado"] == 190000 and r["pagos_fraccionados"][0]["periodo"] == "1T"


def test_un_resultado_negativo_se_presenta_sin_pago(yo):
    _factura(yo, "2026-02-10", "1.000,00")
    _gasto(yo, "2026-03-01", "900,00")
    assert _casillas(yo, "1T")["19"] == 0
    id_p = md.autorizar(yo, "130", 2026, "1T", "N")
    assert md.registrar_presentacion(yo, id_p, "1301234567890", "2026-04-15") is None
    assert not yo.execute("SELECT 1 FROM operaciones WHERE tipo = 'impuesto_130'").fetchone()


def test_cada_modelo_en_su_entidad(con, yo):
    assert "130" in md.modelos_de(yo) and "184" not in md.modelos_de(yo)
    assert "184" in md.modelos_de(con) and "130" not in md.modelos_de(con)
    assert "303" in md.modelos_de(yo) and "303" in md.modelos_de(con)
    with pytest.raises(DatoInvalido, match="entidad de cada persona"):
        md.borrador(con, "130", 2026, "1T")
    with pytest.raises(DatoInvalido, match="comunidad"):
        md.borrador(yo, "184", 2026, "0A")
    assert {f["modelo"] for f in md.resumen(yo, 2026)} >= {"130", "303"}
    assert "130" not in {f["modelo"] for f in md.resumen(con, 2026)}


def test_limites_del_pago_fraccionado_con_su_fuente():
    lim = limites.del_anio(2026)
    assert lim.pago_fraccionado_pct == 20 and lim.pago_fraccionado_sin_obligacion_pct == 70
    assert lim.pago_fraccionado_vivienda_pct == 2 and lim.pago_fraccionado_vivienda_maximo_cent == 66014
    assert lim.pago_fraccionado_minoracion == ((900000, 10000), (1000000, 7500), (1100000, 5000), (1200000, 2500))
    claves = {f["clave"]: f for f in limites.tabla(lim)}
    for clave in ("pago_fraccionado_pct", "pago_fraccionado_minoracion", "pago_fraccionado_vivienda_pct",
                  "pago_fraccionado_vivienda_maximo_cent", "pago_fraccionado_sin_obligacion_pct"):
        assert claves[clave]["fuente"] and claves[clave]["valor"]


# --- El resumen para la renta ---------------------------------------------------------------------------------------

def test_resumen_para_la_renta(yo):
    _factura(yo, "2026-02-10", "10.000,00")                               # retención: 1.500
    _gasto(yo, "2026-03-01", "1.000,00")
    _gasto(yo, "2026-03-05", "600,00", tipo="6294", ligado_comunidad="1")    # colegio
    _gasto(yo, "2026-04-01", "2.400,00", tipo="6421")                     # mutualidad
    _imputar(yo, "2T", 2000000, 400000, 80000, 150000, a_cuenta=500000)
    r = renta.resumen(yo, 2026)
    assert r["periodo_imputacion"] == "2T" and any("año completo" in a for a in r["avisos"])
    _imputar(yo, "0A", 4000000, 800000, 160000, 300000, a_cuenta=900000)
    r = renta.resumen(yo, 2026)
    assert r["periodo_imputacion"] == "0A" and not any("año completo" in a for a in r["avisos"])
    assert r["propia"]["ingresos"] == 1000000 and r["propia"]["gastos"] == 100000 + 240000
    assert r["propia"]["previo"] == 660000 and r["propia"]["retenciones"] == 150000
    assert {g["cuenta"]: g["importe"] for g in r["propia"]["del_titular"]} == {"6421": 240000, "6294": 60000}
    assert r["atribuido"]["previo"] == 3200000 and r["atribuido"]["minoran"] == 60000
    assert r["atribuido"]["previo_neto"] == 3140000 and r["atribuido"]["pagos_a_cuenta"] == 900000
    # difícil justificación: el 5 % de (10.000 − 4.000) más lo de la comunidad, hasta el máximo
    assert r["dificil_justificacion"]["sin_tope"] == 30000 + 160000 and r["dificil_justificacion"]["aplicada"] == 190000
    assert r["rendimiento"] == 1000000 + 4000000 - (400000 + 800000 + 190000)
    assert r["retenciones"] == 150000 + 300000
    assert any("mutualidad" in a.lower() for a in r["avisos"])
    assert r["personales"] == []


def test_el_resumen_de_la_renta_no_es_de_la_comunidad(con):
    with pytest.raises(DatoInvalido, match="de cada persona"):
        renta.resumen(con, 2026)


# --- Pantallas -----------------------------------------------------------------------------------------------------------

def test_pantallas_del_130_y_de_la_renta(yo, entrar):
    _factura(yo, "2026-02-10", "10.000,00", ret="0")
    c = entrar(crear_app(yo))
    lista = c.get("/contabilidad/modelos?anio=2026").get_data(as_text=True)
    assert "Pago fraccionado del IRPF" in lista and "Atribución de rentas" not in lista
    assert "Resumen para la renta" in lista and "Imputación de la comunidad" in lista
    assert "Datos para el 130 de cada socio" not in lista
    url = "/contabilidad/modelos/130/2026/1T"
    html = c.get(url).get_data(as_text=True)
    assert "Modelo 130" in html and "1.900,00 €" in html and "De dónde sale" in html
    assert "importa el fichero" in html and "Apellido1 Apellido2 Nombre" in html
    t = _token(html)
    r = c.post("/contabilidad/modelos/130/2026/1T/datos", data={"_token": t, "rendimiento_anterior": "8.500,00",
                                                               "vivienda": ""}, follow_redirects=True)
    html = r.get_data(as_text=True)
    assert "Datos guardados" in html and "1.800,00 €" in html            # con la minoración de 100 €
    assert modelo_130.dato(yo, 2026, "0A", modelo_130.DATO_RENDIMIENTO_ANTERIOR) == 850000
    r = c.post(url, data={"_token": t, "accion": "autorizar", "tipo": "I"}, follow_redirects=True)
    assert "Autorizado" in r.get_data(as_text=True)
    id_p = md.vigente(yo, "130", 2026, "1T")["id"]
    r = c.post(url, data={"_token": t, "accion": "presentado", "presentacion": id_p,
                          "justificante": "1301234567890", "fecha": "2026-04-15", "banco": "banco"},
               follow_redirects=True)
    assert "Presentación registrada" in r.get_data(as_text=True)
    assert cont.saldo(yo, "4732") == 180000
    pagina = c.get("/contabilidad/modelos/renta?anio=2026").get_data(as_text=True)
    assert "Resumen para la renta · 2026" in pagina and "10.000,00 €" in pagina and "1.800,00 €" in pagina
    assert c.get("/contabilidad/modelos/184/2026/0A").status_code == 404


def test_en_la_comunidad_no_hay_130_ni_resumen_de_renta(con, entrar):
    c = entrar(crear_app(con))
    assert c.get("/contabilidad/modelos/130/2026/1T").status_code == 404
    assert c.get("/contabilidad/modelos/renta?anio=2026").status_code == 404
    lista = c.get("/contabilidad/modelos?anio=2026").get_data(as_text=True)
    assert "Atribución de rentas" in lista and "Pago fraccionado del IRPF" not in lista
    assert "Datos para el 130 de cada socio" in lista


# --- Fichero (DR130e15v12, versión 1.2) ----------------------------------------------------------------------------------

def _pagina(texto: str) -> str:
    inicio = texto.index("<T13001000>")
    return texto[inicio:texto.index("</T13001000>") + len("</T13001000>")]


def test_fichero_del_130_con_el_diseno_oficial(yo):
    docs.guardar_datos_estudio(yo, nombre="Apellidouno Apellidodos Nombre", nif=NIF_PERSONA)
    _factura(yo, "2026-02-10", "10.000,00", ret="0")
    id_p = md.autorizar(yo, "130", 2026, "1T", "U", "ES9121000418450200051332")
    nombre, crudo = md.fichero(yo, id_p)
    texto = crudo.decode("latin-1")
    assert texto.startswith("<T13002026" + "1T0000><AUX>") and texto.endswith("</T130020261T0000>")
    assert len(texto[texto.index("<AUX>"):texto.index("</AUX>") + 6]) == 5 + 70 + 4 + 4 + 9 + 213 + 6
    p = _pagina(texto)
    assert len(p) == 600
    campo = lambda posicion, largo: p[posicion - 1:posicion - 1 + largo]          # noqa: E731  (posiciones del diseño)
    assert campo(12, 1) == " " and campo(13, 1) == "U" and campo(14, 9) == NIF_PERSONA
    assert campo(23, 60).rstrip() == "APELLIDOUNO APELLIDODOS NOMBRE" and campo(83, 20) == " " * 20
    assert campo(103, 4) == "2026" and campo(107, 2) == "1T"
    casillas = {k: campo(109 + 17 * i, 17) for i, k in enumerate(modelo_130.CASILLAS_FICHERO)}
    assert casillas["01"] == "1000000".zfill(17) and casillas["04"] == "190000".zfill(17)
    assert casillas["19"] == "190000".zfill(17) and casillas["08"] == "0" * 17
    assert campo(432, 1) == " " and campo(433, 13) == " " * 13
    assert campo(446, 34).rstrip() == "ES9121000418450200051332" and campo(589, 12) == "</T13001000>"


def test_fichero_con_resultado_negativo_a_deducir(yo):
    _factura(yo, "2026-02-10", "1.000,00")
    _gasto(yo, "2026-03-01", "1.200,00")
    b = md.borrador(yo, "130", 2026, "1T")
    assert b.casillas["03"] < 0 and b.casillas["19"] == 0
    p = _pagina(md.fichero(yo, md.autorizar(yo, "130", 2026, "1T", "B" if b.casillas["19"] < 0 else "N"))[1]
                .decode("latin-1"))
    tres = p[108 + 17 * 2:108 + 17 * 3]
    assert tres.startswith("N") and int(tres[1:]) == -b.casillas["03"] and len(tres) == 17
    # un 1T con resultado negativo (por la minoración) va como «a deducir», con la N en la 19
    modelo_130.guardar_dato(yo, 2026, "0A", modelo_130.DATO_RENDIMIENTO_ANTERIOR, 100000)
    _factura(yo, "2026-03-05", "1.000,00", ret="0")
    b = md.borrador(yo, "130", 2026, "1T")
    assert b.casillas["19"] < 0 and [t for t, _ in b.tipos_declaracion] == ["B"]
    p = _pagina(md.fichero(yo, md.autorizar(yo, "130", 2026, "1T", "B"))[1].decode("latin-1"))
    assert p[12] == "B" and p[108 + 17 * 18:108 + 17 * 19] == "N" + str(-b.casillas["19"]).zfill(16)


def test_fichero_de_una_complementaria(yo):
    _factura(yo, "2026-02-10", "10.000,00", ret="0")
    id_p = md.autorizar(yo, "130", 2026, "1T", "I")
    md.registrar_presentacion(yo, id_p, "1301234567890", "2026-04-15", "banco")
    md.abrir_rectificacion(yo, id_p, "Factura olvidada")
    _factura(yo, "2026-03-20", "1.000,00", ret="0")
    b = md.borrador(yo, "130", 2026, "1T")
    assert (b.casillas["18"], b.casillas["19"]) == (190000, 19000)      # el 20 % de los 950 € netos de más
    p = _pagina(md.fichero(yo, md.autorizar(yo, "130", 2026, "1T", "I"))[1].decode("latin-1"))
    assert p[431] == "X" and p[432:445] == "1301234567890"
    assert p[108 + 17 * 17:108 + 17 * 18] == "190000".zfill(17)
    assert p[108 + 17 * 18:108 + 17 * 19] == "19000".zfill(17)
