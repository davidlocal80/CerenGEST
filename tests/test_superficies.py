"""Superficies y usos con una clasificación única, módulos de PEM y estimación del PEM (P3C)."""

import json
import re
from decimal import Decimal as D

import pytest

from cerengest import esquema
from cerengest import expedientes as exp
from cerengest import superficies as sup
from cerengest.terceros import DatoInvalido


def F(tipologia, clase, m2, intervencion="obra_nueva", **kw):
    return sup.Fila(tipologia, clase, intervencion, D(str(m2)), **kw)


# --- Correspondencias (una prueba por fila de la tabla de P3C) -------------------------------------

@pytest.mark.parametrize("fila,uso,tipologia,intervencion,m2", [
    (F("VIV_UNI_AISLADA", "distribuida", 150), "Residencial", "Unifamiliar", "Nueva planta", 150),
    (F("VIV_PLURI_ABIERTA", "no_distribuida", 80), "Residencial", "Plurifamiliar", "Nueva planta", 80),
    (F("VIV_UNI_AISLADA", "porches", 30), "Residencial", "Unifamiliar", "Nueva planta", 15),
    (F("VIV_UNI_AISLADA", "porches", 30, cerrado_tres_lados=True), "Residencial", "Unifamiliar", "Nueva planta", 30),
    (F("VIV_UNI_AISLADA", "garaje", 40), "Aparcamiento", "Bajo rasante", "Nueva planta", 40),
    (F("VIV_UNI_AISLADA", "piscina", 32), "Deportivo", "Piscina descubierta", "Nueva planta", 32),
    (F("VIV_UNI_AISLADA", "urbanizacion", 300), "Urbanización", "Ajardinamiento", "Nueva planta", 300),
    (F("LOCAL", "distribuida", 90, "reforma"), "Comercial", "Local terminado", "Reforma general", 90),
    (F("OFICINAS", "distribuida", 90, "rehabilitacion", grado="completa"), "Oficina", "Oficina en otro edificio",
     "Rehabilitación general", 90),
    (F("NAVE", "distribuida", 500, "rehabilitacion", grado="energetica"), "Naves", "Naves industriales",
     "Rehabilitación parcial", 500),
    (F("RES_PUBLICO", "distribuida", 900), "Hostelería", "Hotel 2* / 3*", "Nueva planta", 900),
    (F("EQUIPAMIENTO", "distribuida", 900, "demolicion"), "Docente", "Colegio / instituto / centro FP",
     "Reforma menor", 900),
])
def test_correspondencia_con_la_estimacion_baja(fila, uso, tipologia, intervencion, m2):
    (u,) = sup.usos_baja([fila])
    assert (u["uso"], u["tipologia"], u["intervencion"], u["superficie"]) == (uso, tipologia, intervencion, D(m2))
    from cerengest import estimacion_baja

    assert tipologia in estimacion_baja.TIPOLOGIAS[uso] and intervencion in estimacion_baja.INTERVENCIONES


@pytest.mark.parametrize("tipologia,viviendas,alta", [
    ("VIV_UNI_AISLADA", 1, "Unifamiliar aislada"),
    ("VIV_UNI_ADOSADA", 8, "Unifamiliar en hilera < 10 viviendas"),
    ("VIV_UNI_ADOSADA", 20, "Unifamiliar en hilera 10-25 viviendas"),
    ("VIV_PLURI_ABIERTA", 12, "Plurifamiliar bloque aislado < 16 viviendas"),
    ("VIV_PLURI_MANZANA", 50, "Plurifamiliar manzana cerrada > 40 viviendas"),
    ("OFICINAS", 0, "Oficinas sin decoración ni instalaciones"),
    ("LOCAL", 0, "Locales diáfanos en estructura, sin acabados"),
    ("NAVE", 0, None),
])
def test_correspondencia_con_la_estimacion_alta(tipologia, viviendas, alta):
    from cerengest import estimacion_alta

    filas = [F(tipologia, "distribuida", 200), F("VIV_UNI_AISLADA", "garaje", 300)]   # el garaje no cuenta
    assert sup.tipologia_alta(filas, viviendas) == alta
    assert alta is None or alta in estimacion_alta.TIPOLOGIAS


def test_partidas_para_el_colegio():
    e = sup.entrada_colegio([F("VIV_UNI_AISLADA", "distribuida", 150), F("VIV_UNI_AISLADA", "porches", 30),
                             F("VIV_UNI_AISLADA", "piscina", 32), F("VIV_UNI_AISLADA", "distribuida", 50,
                                                                    "rehabilitacion", grado="acabados")])
    assert e.tipologia == "unifamiliar_aislada"
    assert [(p.tipo, p.superficie) for p in e.partidas] == [
        ("distribuida", 150), ("no_distribuida", 15), ("otro", 32), ("rehabilitacion", 50)]
    assert e.partidas[3].grado_rehabilitacion == "acabados"


# --- Filas del expediente -------------------------------------------------------------------------

@pytest.fixture
def expediente(con):
    from cerengest import calculadora as calc

    calc.cargar_configuracion_inicial(con)
    return exp.crear_expediente(con, "E27_100", "Vivienda", categoria="EDIFICACION")


def test_guardar_filas_actualiza_la_ficha_y_quita_el_grado_que_sobra(con, expediente):
    sup.guardar_filas(con, expediente, [F("VIV_UNI_AISLADA", "distribuida", "160.5", grado="acabados"),
                                         F("VIV_UNI_AISLADA", "garaje", 30), F("VIV_UNI_AISLADA", "piscina", 32),
                                         F("VIV_UNI_AISLADA", "distribuida", 40, "rehabilitacion")])
    filas = sup.filas(con, expediente)
    assert [f.grado for f in filas] == [None, None, None, "completa"]
    ficha = exp.ficha(con, expediente)
    assert ficha["obra.sup_construida"] == "230.5" and ficha["obra.uso"] == "residencial"
    with pytest.raises(DatoInvalido) as err:
        sup.guardar_filas(con, expediente, [F("NO_EXISTE", "distribuida", 10)])
    assert err.value.campo == "tipologia"
    assert len(sup.filas(con, expediente)) == 4                       # nada cambia si hay un error


def test_estimacion_del_pem(con, expediente):
    from cerengest import calculadora as calc

    factor = calc.cargar_config(con, 2026).factor
    filas = [F("VIV_UNI_AISLADA", "distribuida", 100), F("VIV_UNI_ADOSADA", "distribuida", 100),
             F("VIV_UNI_AISLADA", "porches", 20), F("VIV_UNI_AISLADA", "garaje", 30),
             F("VIV_UNI_AISLADA", "distribuida", 50, "rehabilitacion", grado="acabados"),
             F("VIV_UNI_AISLADA", "distribuida", 80, "demolicion")]
    r = sup.estimar_pem(con, filas, 2026, calidad="alta")
    imp = [l["importe"] for l in r.lineas]
    r2 = lambda x: x.quantize(D("0.01"))  # noqa: E731
    assert imp[0] == r2(100 * 1700 * factor * D("1.25"))                     # calidad alta
    assert imp[1] == r2(100 * 1700 * factor * D("0.85") * D("1.25"))         # tipología adosada
    assert imp[2] == r2(10 * 1100 * factor * D("1.25"))                      # porche al 50 %
    assert imp[3] == r2(30 * 850 * factor)                                   # garaje: sin tipología ni calidad
    assert imp[4] == r2(50 * 1700 * factor * D("0.23") * D("1.25"))          # rehabilitación de acabados
    assert imp[5] == r2(80 * 100 * factor)                                   # demolición
    assert r.pem == sum(imp) and r.superficie == 380
    # módulo escrito para un presupuesto
    r = sup.estimar_pem(con, filas[:1], 2026, modulos_escritos={0: D(2000)})
    assert r.pem == 200000 and r.lineas[0]["escrito"]


def test_modulos_y_coeficientes_por_anio(con, expediente):
    assert sup.modulos(con, 2027)["garaje"] == 850
    sup.guardar_modulos(con, 2027, {"garaje": "900", "piscina": ""})
    assert sup.modulos(con, 2027)["garaje"] == 900 and sup.modulos(con, 2027)["piscina"] == 800
    assert sup.modulos(con, 2030)["garaje"] == 900 and sup.modulos(con, 2026)["garaje"] == 850
    sup.guardar_coeficiente(con, "NAVE", "0,4")
    assert next(t for t in sup.tipologias(con) if t["codigo"] == "NAVE")["coeficiente"] == 0.4
    with pytest.raises(DatoInvalido):
        sup.guardar_coeficiente(con, "NAVE", "0")


# --- Migración M35 ----------------------------------------------------------------------------------

def test_migracion_m35(tmp_path, monkeypatch, almacen_memoria):
    from cerengest import entidad

    monkeypatch.setattr(esquema, "VERSION_ACTUAL", 34)
    con, _ = entidad.crear_entidad(tmp_path, "m35", "M35", "comunidad_bienes")
    for id_e, codigo in (("e1", "E26_001"), ("e2", "E26_002"), ("e3", "E26_003")):
        con.execute("INSERT INTO expedientes (id, codigo, titulo, estado, fecha_alta, creado, modificado)"
                    " VALUES (?, ?, 'x', 'encargo', '2026-01-01', 'x', 'x')", (id_e, codigo))
    pem_entrada = {"partidas": [
        {"tipo": "distribuida", "superficie": "150", "concepto": "Vivienda"},
        {"tipo": "no_distribuida", "superficie": "15", "concepto": "Porche"},
        {"tipo": "no_distribuida", "superficie": "40", "concepto": "Garaje"},
        {"tipo": "rehabilitacion", "superficie": "60", "grado_rehabilitacion": "acabados"},
        {"tipo": "otro", "superficie": "20", "concepto": "Algo raro"}], "tipologia": "unifamiliar_hilera"}
    con.execute("INSERT INTO pem_estimaciones (id, expediente_id, fecha, entrada, resultado, pem_cent, creado)"
                " VALUES ('p1', 'e1', '2026-01-01', ?, '{}', 0, 'x')", (json.dumps(pem_entrada),))
    usos = [{"superficie": "120", "uso": "Residencial", "tipologia": "Plurifamiliar", "intervencion": "Reforma general"},
            {"superficie": "30", "uso": "Aparcamiento", "tipologia": "Bajo rasante", "intervencion": "Nueva planta"}]
    con.execute("INSERT INTO presupuestos (id, expediente_id, version, fecha, entrada, resultado, horas_total,"
                " base_cent, iva_cent, total_cent, creado, modificado) VALUES ('b1', 'e2', 1, '2026-01-01', ?, '{}',"
                " 10, 100, 21, 121, 'x', 'x')", (json.dumps({"tipo": "PROYECTO_DO", "usos": usos}),))
    con.execute("INSERT INTO expediente_datos VALUES ('e3', 'obra.uso', '', 'comercial', 'x')")
    con.execute("INSERT INTO expediente_datos VALUES ('e3', 'obra.sup_construida', '', '85', 'x')")
    monkeypatch.setattr(esquema, "VERSION_ACTUAL", len(esquema.MIGRACIONES))
    esquema.migrar(con)
    f1 = sup.filas(con, "e1")
    assert [(f.tipologia, f.clase, f.intervencion, f.m2) for f in f1] == [
        ("VIV_UNI_ADOSADA", "distribuida", "obra_nueva", 150), ("VIV_UNI_ADOSADA", "porches", "obra_nueva", 30),
        ("VIV_UNI_ADOSADA", "garaje", "obra_nueva", 40), ("VIV_UNI_ADOSADA", "distribuida", "rehabilitacion", 60),
        ("VIV_UNI_ADOSADA", "urbanizacion", "obra_nueva", 20)]
    assert f1[3].grado == "acabados"
    assert [r["concepto"] for r in sup.para_revisar(con)] == ["Algo raro"]
    assert [(f.tipologia, f.clase, f.intervencion) for f in sup.filas(con, "e2")] == [
        ("VIV_PLURI_ABIERTA", "distribuida", "reforma"), ("OTRO", "garaje", "obra_nueva")]
    assert [(f.tipologia, f.m2) for f in sup.filas(con, "e3")] == [("LOCAL", 85)]
    # los presupuestos guardados no cambian
    assert json.loads(con.execute("SELECT entrada FROM presupuestos").fetchone()[0])["usos"] == usos
    assert con.execute("SELECT activo FROM campos_ficha WHERE campo = 'obra.sup_construida'").fetchone()[0] == 0
    con.close()


def test_bloque_de_superficies_en_el_expediente(tmp_path, copia_demo, entrar):
    from cerengest.web import crear_app

    con, rec = copia_demo(tmp_path)
    c = entrar(crear_app(con, rec))
    h = {"Host": "127.0.0.1"}
    e = con.execute("SELECT id FROM expedientes WHERE codigo = 'E26_001'").fetchone()[0]
    html = c.get(f"/expedientes/{e}", headers=h).get_data(as_text=True)
    assert "Superficies y usos" in html and "superficies.js" in html
    token = re.search(r'name="_token" value="([^"]+)"', html)[1]
    datos = {"_token": token, "s_n": "2", "s_tipologia:0": "VIV_UNI_AISLADA", "s_clase:0": "distribuida",
             "s_intervencion:0": "obra_nueva", "s_m2:0": "150,5", "s_tipologia:1": "VIV_UNI_AISLADA",
             "s_clase:1": "porches", "s_intervencion:1": "obra_nueva", "s_m2:1": "20", "s_cerrado:1": "1"}
    assert c.post(f"/expedientes/{e}/superficies", data=datos, headers=h).status_code == 302
    filas = sup.filas(con, e)
    assert [(f.clase, f.m2, f.cerrado_tres_lados) for f in filas] == [("distribuida", D("150.5"), False),
                                                                     ("porches", 20, True)]
    cee = con.execute("SELECT id FROM expedientes WHERE categoria = 'CEE' LIMIT 1").fetchone()[0]
    assert "Superficies y usos" not in c.get(f"/expedientes/{cee}", headers=h).get_data(as_text=True)


def test_modulos_y_tipologias_en_la_calculadora(tmp_path, copia_demo, entrar):
    from cerengest.web import crear_app

    con, rec = copia_demo(tmp_path)
    c = entrar(crear_app(con, rec))
    h = {"Host": "127.0.0.1"}
    html = c.get("/calculadora?anio=2027", headers=h).get_data(as_text=True)
    assert "Módulos de PEM de 2027" in html and "Nave o almacén" in html
    token = re.search(r'name="_token" value="([^"]+)"', html)[1]
    c.post("/calculadora/modulos", data={"_token": token, "anio": "2027", "modulo:garaje": "875"}, headers=h)
    assert sup.modulos(con, 2027)["garaje"] == 875 and sup.modulos(con, 2027)["distribuida"] == 1700
    datos = {"_token": token}
    for t in sup.tipologias(con, todas=True):
        datos[f"coef:{t['codigo']}"] = str(t["coeficiente"]).replace(".", ",")
        datos[f"nombre:{t['codigo']}"] = t["nombre"]
        datos[f"activa:{t['codigo']}"] = "1"
    datos["coef:LOCAL"] = "0,82"
    del datos["activa:OTRO"]
    c.post("/calculadora/tipologias", data=datos, headers=h)
    assert next(t for t in sup.tipologias(con, todas=True) if t["codigo"] == "LOCAL")["coeficiente"] == 0.82
    assert "OTRO" not in [t["codigo"] for t in sup.tipologias(con)]


def test_modulos_de_los_colegios_por_anio_y_comparacion_con_los_dos(con, expediente):
    from datetime import date

    from cerengest import pem

    assert sup.modulos_colegio(con, 2026) == {"coal_pb": D(820), "coacyle_m": None}
    sup.guardar_modulos_colegio(con, 2027, {"coal_pb": "850", "coacyle_m": "600"})
    assert sup.modulos_colegio(con, 2028) == {"coal_pb": 850, "coacyle_m": 600}       # vale para los siguientes
    assert sup.modulos(con, 2027)["distribuida"] == 1700                              # no se mezclan con los del estudio
    filas = [F("VIV_UNI_AISLADA", "distribuida", 100), F("VIV_UNI_AISLADA", "garaje", 20)]
    refs = sup.comparar_colegio(filas, D(200000), "media", None, "Segovia", 2, date(2027, 6, 1),
                                sup.modulos_colegio(con, 2027))
    assert [r["colegio"] for r in refs] == ["COACYLE", "COAL"] and refs[0]["del_obra"]
    assert refs[0]["lineas"][0]["pr"] == D("750.00")                                # 600 × Ct 1,25
    assert refs[1]["lineas"][0]["pr"] == D("850") * D("1.10") * 1                   # Pb × a·b (aislada, 2 plantas)
    # sin módulo M ni municipio, el COACYLE lo dice; el COAL siempre se calcula con su Pb publicado
    refs = sup.comparar_colegio(filas, D(200000), "media", None, None, 2, date(2026, 6, 1), sup.modulos_colegio(con, 2026))
    assert refs[0].get("sin_modulo") and refs[1]["total"] > 0
    assert pem.pb_coal(date(2026, 6, 1)) == 820


def test_referencias_de_las_fuentes_con_sus_enlaces():
    filas = [F("VIV_UNI_AISLADA", "distribuida", 100), F("VIV_UNI_AISLADA", "garaje", 20),
             F("VIV_UNI_AISLADA", "piscina", 32), F("VIV_UNI_AISLADA", "urbanizacion", 200),
             F("VIV_UNI_AISLADA", "distribuida", 50, "reforma")]
    refs = sup.referencias(filas)
    assert set(refs) == {"distribuida", "garaje", "piscina", "urbanizacion", "rehabilitacion"}
    assert refs["piscina"]["valor"] < refs["distribuida"]["valor"] and refs["urbanizacion"]["valor"] < refs["piscina"]["valor"]
    urls = {f["url"] for f in refs["piscina"]["fuentes"]}
    assert "https://www.coagranada.org/vis_plan/visado/costesdereferencia2026.pdf" in urls
    assert any(f["url"] and "cype" in f["url"] for f in refs["distribuida"]["fuentes"])
    assert len(refs["garaje"]["fuentes"]) >= 5                       # proporciones de los colegios y CYPE
