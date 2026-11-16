from decimal import Decimal as D

import pytest

from cerengest import calculadora as calc
from cerengest import calculadora_inicial, estimacion_alta, estimacion_baja, urbanismo
from cerengest.calculadora import Entrada
from cerengest.terceros import DatoInvalido


@pytest.fixture
def cfg(con):
    """Toda entidad nueva arranca con la configuración inicial del programa."""
    return calc.cargar_config(con, 2026)


def tareas(cfg, tipo, **cantidades):
    """Las tareas que sugiere el tipo, con la cantidad según su unidad (unidad → cantidad)."""
    return [calc.tarea_de_catalogo(cfg.catalogo[i], cantidades.get(cfg.catalogo[i].unidad, 0))
            for i in cfg.tipos[tipo].sugeridas]


def ite(cfg, **extra):
    # ITE de 1.400 m², 10 viviendas + locales, a 120 km
    return Entrada(tipo="IEE_ITE", tareas=tareas(cfg, "IEE_ITE", **{"viviendas + locales": 10, "m²": 1400}),
                   km_ida=D(120), plazo_semanas=D(6), **extra)


# --- Configuración inicial y precios ------------------------------------------------------------

def test_configuracion_inicial(con, cfg):
    assert len(cfg.catalogo) == len(calculadora_inicial.TAREAS)
    assert {"IEE_ITE", "CEE_PISO", "PROYECTO_DO", "DIRECCION_OBRA", "URB_PLAN_GENERAL"} <= set(cfg.tipos)
    assert cfg.factor == 1 and cfg.tarifa == 50 and cfg.eur_km == D("0.3")
    assert cfg.tipos["CEE_PISO"].precio_fijo == D("124.71") and cfg.tipos["CEE_UNIFAM"].precio_fijo == D("141.24")
    assert len(cfg.tipos["IEE_ITE"].sugeridas) > 10
    # las horas por unidad pequeñas (0,003 h por m²) no se confunden con miles
    for categoria, nombre, unidad, fijas, por_ud, _ in calculadora_inicial.TAREAS:
        t = next(t for t in cfg.catalogo.values() if t.nombre == nombre and t.categoria in (categoria, None))
        assert (t.horas_fijas, t.horas_unidad) == (D(str(fijas)), D(str(por_ud))), nombre
    # cargarla otra vez no cambia nada
    assert calc.cargar_configuracion_inicial(con) == {"tipos": 0, "tareas": 0}


def test_factor_de_actualizacion(con, cfg):
    """Los importes son de 2025; lo que se cobra es importe × factor, y un año sin valor usa el anterior."""
    calc.guardar_parametro(con, 2027, "factor_actualizacion", "1,10")
    c27 = calc.cargar_config(con, 2027)
    assert (c27.tarifa, c27.eur_km) == (D("55.0"), D("0.33"))
    assert calc.calcular(c27, Entrada(tipo="CEE_PISO", modo="precio")).base == D("137.18")
    assert calc.cargar_config(con, 2028).factor == D("1.10")      # hereda el de 2027
    assert calc.cargar_config(con, 2026).factor == 1              # 2026 no cambia
    # el precio base se cambia al lado del factor
    calc.guardar_precio(con, 2027, "CEE_PISO", "130")
    assert calc.cargar_config(con, 2027).tipos["CEE_PISO"].precio_fijo == 130
    assert calc.cargar_config(con, 2026).tipos["CEE_PISO"].precio_fijo == D("124.71")
    with pytest.raises(DatoInvalido, match="mayor que cero"):
        calc.guardar_parametro(con, 2027, "factor_actualizacion", "0")


def test_parametro_no_numerico(con):
    with pytest.raises(DatoInvalido):
        calc.guardar_parametro(con, 2026, "eur_km", "mucho")


def test_coste_hora_y_tarifa_sugerida(con, cfg):
    assert round(cfg.horas_produccion) == 1144
    assert round(cfg.coste_directo_hora, 2) == D("31.47")
    calc.guardar_parametro(con, 2026, "tarifa_modo", "COSTE")
    cfg2 = calc.cargar_config(con, 2026)
    assert cfg2.tarifa == cfg2.tarifa_sugerida


# --- Por tareas -----------------------------------------------------------------------------------

def test_ite_por_tareas(cfg):
    r = calc.calcular(cfg, ite(cfg))
    assert r.modo == "tareas" and r.horas_imprevistos == 0
    assert r.horas_viaje == D("12")                 # 4 viajes × 240 km / 80 km/h
    assert r.total_horas == r.horas_tecnicas + 12
    assert r.honorarios == r.horas_tecnicas * 50 + 12 * 50
    assert r.kilometraje == D("288.0")
    assert r.base % 10 == 0 and r.total == r.base + r.iva
    assert sum(f["importe"] for f in r.fases) == r.base


def test_tareas_cantidad_horas_propias_y_lineas_libres(cfg):
    primera = cfg.catalogo[cfg.tipos["IEE_ITE"].sugeridas[0]]          # 2 h + 0,05 h por vivienda
    e = Entrada(tipo="IEE_ITE", tareas=[
        calc.tarea_de_catalogo(primera, 20),
        calc.tarea_de_catalogo(primera, 20, horas=D(7)),
        {"id": None, "nombre": "Planos de patologías", "unidad": "", "cantidad": D(0), "horas_fijas": D(5),
         "horas_unidad": D(0), "horas": None},
    ])
    r = calc.calcular(cfg, e)
    assert [l.horas_finales for l in r.lineas] == [primera.horas_fijas + primera.horas_unidad * 20, 7, 5]
    assert r.lineas[-1].tarea == "Planos de patologías"
    with pytest.raises(DatoInvalido, match="negativas"):
        calc.calcular(cfg, Entrada(tipo="IEE_ITE", tareas=[calc.tarea_de_catalogo(primera, -1)]))


def test_las_tareas_del_presupuesto_no_cambian_con_el_catalogo(con, cfg):
    t = cfg.catalogo[cfg.tipos["IEE_ITE"].sugeridas[0]]
    e = Entrada(tipo="IEE_ITE", tareas=[calc.tarea_de_catalogo(t, 10)])
    antes = calc.calcular(cfg, e).horas_tecnicas
    calc.guardar_tarea(con, t.id, t.categoria, t.nombre, t.unidad, 99, 0)
    assert calc.calcular(calc.cargar_config(con, 2026), e).horas_tecnicas == antes


def test_catalogo_y_sugeridas(con, cfg):
    nueva = calc.guardar_tarea(con, None, "CEE", "Visita a la cubierta", "visitas", "1,5", "0,5", "nota")
    c = calc.cargar_config(con, 2026)
    assert c.catalogo[nueva].unidad == "visitas" and c.catalogo[nueva].horas_unidad == D("0.5")
    assert nueva in {t.id for t in c.tareas_de("CEE")} and nueva not in {t.id for t in c.tareas_de("URBANISMO")}
    calc.fijar_sugeridas(con, "CEE_PISO", [nueva])
    assert calc.cargar_config(con, 2026).tipos["CEE_PISO"].sugeridas == [nueva]
    calc.quitar_tarea(con, nueva)
    c = calc.cargar_config(con, 2026)
    assert nueva not in c.catalogo and c.tipos["CEE_PISO"].sugeridas == []
    with pytest.raises(DatoInvalido, match="qué es la unidad"):
        calc.guardar_tarea(con, None, None, "Algo", "", 0, 1)
    with pytest.raises(DatoInvalido, match="nombre"):
        calc.guardar_tarea(con, None, None, " ", "", 1, 0)


def test_viajes_visitas_y_externalizado(cfg):
    e = Entrada(tipo="PROYECTO_DO", modo="horas", horas_totales=D(100), visitas=D(10), km_ida=D(30),
                externalizado=D(1000), suplidos=D(300), descuento_pct=D("0.05"))
    r = calc.calcular(cfg, e)
    assert r.viajes == 12  # 2 por defecto + 10 visitas
    assert r.externalizado == D(1000) * (1 + cfg.p["externalizado_pct"])
    assert r.total == r.base + r.iva + D(300)  # suplidos sin IVA
    assert r.base % 10 == 0 and r.descuento < 0


def test_viajes_indicados_a_mano(cfg):
    r = calc.calcular(cfg, Entrada(tipo="INFORME", modo="horas", horas_totales=D(1), km_ida=D(100), viajes=D(1)))
    assert r.horas_viaje == D("2.5") and r.kilometraje == D("60.0")


def test_horas_rentables(cfg):
    r = calc.calcular(cfg, ite(cfg))
    disponible = r.base - r.kilometraje - r.rc
    assert r.rentabilidad["horas_equilibrio"] == disponible / cfg.coste_hora
    assert r.rentabilidad["horas_con_beneficio"] < r.rentabilidad["horas_equilibrio"]


def test_entrada_ida_y_vuelta_json(cfg):
    e = ite(cfg, pem=D(3), factores={"Formal": "Alto"}, otro_precio=D("99.5"))
    e.tareas.append({"id": None, "nombre": "x", "unidad": "", "cantidad": D(0), "horas_fijas": D("1.5"),
                     "horas_unidad": D(0), "horas": D(2)})
    assert Entrada.desde_json(e.a_json()) == e


# --- Superficie: estimaciones baja y alta ---------------------------------------------------------

VIVIENDA = [{"superficie": D("186.4"), "uso": "Residencial", "tipologia": "Unifamiliar",
             "intervencion": "Nueva planta"}]
BAJA_VIVIENDA = D("362.27") * estimacion_baja.COEFICIENTE   # con el coeficiente del estudio


def test_superficie_usa_la_estimacion_baja_por_defecto(cfg):
    r = calc.calcular(cfg, Entrada(tipo="PROYECTO_DO", modo="superficie", usos=VIVIENDA))
    assert abs(r.referencias["baja"] - BAJA_VIVIENDA) < D("0.02")
    assert r.horas_tecnicas == r.referencias["baja"]
    assert [l.tarea for l in r.lineas] == ["Documentación", "Dirección de obra"]
    assert "alta" not in r.referencias and r.alta is None   # sin PEM no hay estimación alta


def test_estimacion_alta_y_media(cfg):
    e = Entrada(tipo="PROYECTO_DO", modo="superficie", usos=VIVIENDA, pem=D(245000),
                tipologia_alta="Unifamiliar aislada", fuente_horas="media", km_ida=D(30))
    r = calc.calcular(cfg, e)
    ref = r.referencias
    assert ref["alta"] > ref["baja"] and ref["media"] == (ref["baja"] + ref["alta"]) / 2
    assert abs(r.horas_tecnicas - ref["media"]) < D("0.000001")
    e.fuente_horas = "alta"
    assert abs(calc.calcular(cfg, e).horas_tecnicas - ref["alta"]) < D("0.000001")
    # horas base = k × (a·S^0,88 + b·(PEM/1000)^0,88 + c), con el coeficiente del estudio al 100 %
    base = D("3.64243385") * D(str(186.4 ** 0.88)) + D("4.20245448") * D(str(245 ** 0.88)) + D("29.26160007")
    assert abs(r.alta["horas_base"] - base) < D("0.001")
    assert r.alta["incremento_distancia"] == D("0.018")
    # con todos los factores en «Medio», cada complejidad de la alta toma su segundo nivel
    complejidad = sum(list(o.values())[1] for g, o in estimacion_alta.FACTORES.values() if g == "complejidad")
    esperado = base * (1 + complejidad) * D("1.018") * estimacion_alta.COEFICIENTE
    assert abs(r.alta["horas_100"] - esperado) < D("0.001")


def test_estimacion_alta_nivel_no_valido(cfg):
    with pytest.raises(DatoInvalido):
        calc.calcular(cfg, Entrada(tipo="PROYECTO_DO", modo="superficie", usos=VIVIENDA, pem=D(1000),
                                   tipologia_alta="Unifamiliar aislada", factores={"Formal": "Barroca"}))


def test_horas_propias(cfg):
    e = Entrada(tipo="PROYECTO_DO", modo="superficie", usos=VIVIENDA, fuente_horas="propias", horas_propias=D(280))
    assert calc.calcular(cfg, e).horas_tecnicas == 280
    e.horas_propias = None
    with pytest.raises(DatoInvalido, match="Escribe tus horas"):
        calc.calcular(cfg, e)


def test_factores_y_reformas(cfg):
    usos = [{**VIVIENDA[0], "intervencion": "Reforma general"}]
    r = calc.calcular(cfg, Entrada(tipo="PROYECTO_DO", modo="superficie", usos=usos,
                                   factores={"Formal": "Alto", "Posicionamiento": "Medio"}))
    assert abs(r.referencias["baja"] - D("271.7") * D("1.05") * estimacion_baja.COEFICIENTE) < D("0.03")


def test_cantidad_segun_la_unidad():
    e = Entrada(tipo="X", superficie=D(1500), unidades=D(12), visitas=D(4))
    assert [calc.cantidad_de(u, e) for u in ("", "m²", "ha", "visitas", "viviendas + locales")] == [
        1, D(1500), D("0.15"), D(4), D(12)]


def test_modo_horas_automatico_con_las_tareas_del_tipo(cfg):
    """Por horas: las tareas que sugiere el tipo, con la superficie, las unidades y las visitas del encargo."""
    datos = dict(tipo="IEE_ITE", modo="horas", superficie=D(1400), unidades=D(10), km_ida=D(120))
    r = calc.calcular(cfg, Entrada(**datos))
    a_mano = calc.calcular(cfg, ite(cfg))          # las mismas tareas con las cantidades escritas
    assert r.horas_tecnicas == a_mano.horas_tecnicas and len(r.lineas) == len(cfg.tipos["IEE_ITE"].sugeridas)
    assert r.referencias == {"tareas": r.horas_tecnicas} and r.fuente_horas is None
    # más superficie, más horas
    assert calc.calcular(cfg, Entrada(**{**datos, "superficie": D(3000)})).horas_tecnicas > r.horas_tecnicas
    # horas totales escritas a mano
    r2 = calc.calcular(cfg, Entrada(**datos, horas_totales=D(80)))
    assert r2.horas_tecnicas == 80 and r2.lineas[0].horas_calculadas == r.horas_tecnicas
    assert r2.fuente_horas == "propias"
    with pytest.raises(DatoInvalido, match="más de cero"):
        calc.calcular(cfg, Entrada(**datos, horas_totales=D(0)))
    # un tipo sin tareas sugeridas necesita las horas totales
    with pytest.raises(DatoInvalido, match="no sugiere tareas"):
        calc.calcular(cfg, Entrada(tipo="URB_PLAN_GENERAL", modo="horas"))
    assert calc.calcular(cfg, Entrada(tipo="URB_PLAN_GENERAL", modo="horas", horas_totales=D(12))).horas_tecnicas == 12


def test_por_tareas_la_cantidad_sale_de_los_datos_del_encargo(cfg):
    t = next(cfg.catalogo[i] for i in cfg.tipos["CEE_UNIFAM"].sugeridas if cfg.catalogo[i].unidad == "m²")
    e = Entrada(tipo="CEE_UNIFAM", superficie=D(200), tareas=[calc.tarea_de_catalogo(t)])
    assert calc.calcular(cfg, e).lineas[0].cantidad == 200
    e.tareas[0]["cantidad"] = D(150)                 # escrita a mano, manda
    assert calc.calcular(cfg, e).lineas[0].horas_calculadas == t.horas_fijas + t.horas_unidad * 150


def test_presupuestos_antiguos_por_horas():
    """Los presupuestos guardados con horas de documentación y de dirección pasan a horas totales."""
    import json

    e = Entrada.desde_json(json.dumps({"tipo": "INFORME", "modo": "horas", "horas_doc": "9", "horas_do": "3"}))
    assert e.horas_totales == 12


def test_importe_definitivo_manda(cfg):
    e = Entrada(tipo="PROYECTO_DO", modo="superficie", usos=VIVIENDA, importe_definitivo=D(15000))
    r = calc.calcular(cfg, e)
    assert r.base == 15000 and r.base_calculada != 15000
    assert r.ajuste == 15000 - r.base_calculada
    assert r.iva == D(15000) * D("0.21")
    assert sum(f["importe"] for f in r.fases) == 15000
    sin = calc.calcular(cfg, Entrada(tipo="PROYECTO_DO", modo="superficie", usos=VIVIENDA))
    assert (r.rentabilidad["horas_con_beneficio"] > sin.rentabilidad["horas_con_beneficio"]) == (15000 > sin.base)
    with pytest.raises(DatoInvalido):
        calc.calcular(cfg, Entrada(tipo="INFORME", modo="horas", horas_totales=D(5), importe_definitivo=D(0)))


def test_tipos_de_edificacion_con_sus_fases(con, cfg):
    """Proyecto básico, dirección de obra… usan solo sus fases, también en la estimación alta."""
    do = cfg.tipos["DIRECCION_OBRA"]
    assert (do.categoria, do.modo, do.fases) == ("EDIFICACION", "superficie",
                                                 {"Dirección de obra": D("0.25"), "Liquidación de obra": D("0.05")})
    assert cfg.tipos["PROYECTO_DO"].fases is None
    todo = calc.calcular(cfg, Entrada(tipo="PROYECTO_DO", modo="superficie", usos=VIVIENDA))
    solo_do = calc.calcular(cfg, Entrada(tipo="DIRECCION_OBRA", modo="superficie", usos=VIVIENDA, fases=do.fases))
    basico = calc.calcular(cfg, Entrada(tipo="PROYECTO_BASICO", modo="superficie", usos=VIVIENDA,
                                        fases=cfg.tipos["PROYECTO_BASICO"].fases))
    assert abs(solo_do.horas_tecnicas / todo.horas_tecnicas - D("0.30")) < D("0.001")
    assert abs(basico.horas_tecnicas / todo.horas_tecnicas - D("0.40")) < D("0.001")
    con_pem = dict(usos=VIVIENDA, pem=D(200000), tipologia_alta="Unifamiliar aislada")
    a_todo = calc.calcular(cfg, Entrada(tipo="PROYECTO_DO", modo="superficie", **con_pem)).alta
    a_do = calc.calcular(cfg, Entrada(tipo="DIRECCION_OBRA", modo="superficie", fases=do.fases, **con_pem)).alta
    assert a_do["por_grupo"]["BASICO"] == 0 and a_do["total"] < a_todo["total"]
    assert a_do["por_grupo"]["DO"] == a_todo["por_grupo"]["DO"]
    assert cfg.tipos["DERRIBO"].modo == "tareas" and len(cfg.tipos["DERRIBO"].sugeridas) == 7
    with pytest.raises(DatoInvalido, match="sumar"):
        calc.guardar_tipo(con, "DIRECCION_OBRA", "x", metodo="superficie", fases={"Dirección de obra": 0})


# --- Forma de cálculo por tipo, urbanismo y precio cerrado ----------------------------------------

def test_metodo_y_categoria_por_defecto(cfg):
    t = cfg.tipos
    assert (t["PROYECTO_DO"].categoria, t["PROYECTO_DO"].modo) == ("EDIFICACION", "superficie")
    assert (t["CEE_PISO"].categoria, t["CEE_PISO"].modo) == ("CEE", "precio")
    assert (t["IEE_ITE"].categoria, t["IEE_ITE"].modo) == ("ITE_IEE", "tareas")
    assert calc.metodo_por_defecto("URB_PLAN_PARCIAL", "URBANISMO") == "urbanismo"
    assert calc.metodo_por_defecto("URB_MODIFICACION", "URBANISMO") == "urbanismo"
    assert calc.metodo_por_defecto("URB_OTRA_COSA", "URBANISMO") == "tareas"


# Valores de referencia de urbanismo (16/11/2026, fases e innovación de partida), sin el coeficiente
@pytest.mark.parametrize("documento, x, horas", [
    ("URB_PLAN_PARCIAL", "3", "396.48"), ("URB_PLAN_PARCIAL", "5", "660.80"), ("URB_PLAN_PARCIAL", "5.01", "815.36"),
    ("URB_PLAN_PARCIAL", "20", "1691.06"), ("URB_PLAN_PARCIAL", "100", "3949.26"), ("URB_PLAN_PARCIAL", "120", "3864"),
    ("URB_ESTUDIO_DETALLE", "2", "76.45"), ("URB_ESTUDIO_DETALLE", "9.99", "200.65"), ("URB_ESTUDIO_DETALLE", "12", "252"),
    ("URB_PLAN_GENERAL", "10", "3766.08"), ("URB_PLAN_INTERMUNICIPAL", "10", "10306.88"),
    ("URB_PLAN_BASICO", "10", "5380.08"), ("URB_PLAN_ORDENACION_URBANA", "10", "1614"),
    ("URB_PLAN_REFORMA_INTERIOR", "10", "1961.05"), ("URB_ESTUDIO_ORDENACION", "10", "1391.39"),
    ("URB_PLAN_ESPECIAL", "10", "417.83"), ("URB_PLAN_ESPECIAL_PROTECCION", "10", "2591.29"),
    ("URB_CATALOGO", "10", "300"), ("URB_PARCELACION", "10", "64.71"), ("URB_DELIMITACION_UE", "10", "29.4"),
    ("URB_REPARCELACION", "10", "163.17"), ("URB_DISTRIBUCION_CARGAS", "10", "233.1"),
    ("URB_EXPROPIACION", "10", "213.7"), ("URB_PROYECTO_URBANIZACION", "10", "6369.4"),
    ("URB_PROYECTO_URBANIZACION", "100", "25000"), ("URB_DELIMITACION_ATU", "10", "66"),
    ("URB_DELIMITACION_ATU", "200", "3581.44"), ("URB_PLAN_ESPECIAL_ADECUACION", "10", "632.94"),
    ("URB_PROYECTO_ACTUACION", "10", "57.54"),
])
def test_urbanismo_curvas(documento, x, horas):
    esperado = D(horas) * urbanismo.COEFICIENTE
    calculado = urbanismo.horas(documento, D(x))
    assert abs(calculado - esperado) <= esperado * D("0.003"), calculado


def test_urbanismo_factores():
    c = urbanismo.COEFICIENTE
    assert abs(urbanismo.horas("URB_PLAN_PARCIAL", D(10), D(10), 3, True) - D("1047.50") * c) < D("0.1")
    assert abs(urbanismo.horas("URB_ESTUDIO_DETALLE", D(2), D(4), 2, True) - D("122.91") * c) < D("0.1")
    fases = {**urbanismo.FASES_DEFECTO, "Informe técnico de alegaciones": D(0)}
    assert abs(urbanismo.horas("URB_ESTUDIO_DETALLE", D(2), fases=fases) - D("72.63") * c) < D("0.05")
    assert abs(urbanismo.horas("URB_ESTUDIO_DETALLE", D(2), innovacion=D("0.5")) - D("38.23") * c) < D("0.05")


def test_modo_urbanismo(cfg):
    t = cfg.tipos["URB_ESTUDIO_DETALLE"]
    assert (t.modo, t.categoria, t.documento_urbanismo) == ("urbanismo", "URBANISMO", "URB_ESTUDIO_DETALLE")
    assert cfg.tipos["URB_PLAN_INTERMUNICIPAL"].modo == "urbanismo"   # los 22 documentos
    r = calc.calcular(cfg, Entrada(tipo="URB_ESTUDIO_DETALLE", modo="urbanismo", urb_x=D(2), urb_unidades=D(4),
                                   urb_factor=True, urb_opcionales=["Memoria económica", "Normativa urbanística"]))
    assert abs(r.referencias["urbanismo"] - D("122.91") * urbanismo.COEFICIENTE) < D("0.1")
    assert r.horas_tecnicas == r.referencias["urbanismo"]
    r = calc.calcular(cfg, Entrada(tipo="URB_ESTUDIO_DETALLE", modo="urbanismo", urb_x=D(2),
                                   fuente_horas="propias", horas_propias=D(100)))
    assert r.horas_tecnicas == D(100)
    with pytest.raises(DatoInvalido, match="no corresponde"):
        calc.calcular(cfg, Entrada(tipo="URB_ESTUDIO_DETALLE", modo="urbanismo", urb_x=D(2), urb_opcionales=["Otra"]))
    with pytest.raises(DatoInvalido, match="no tiene documento"):
        calc.calcular(cfg, Entrada(tipo="IEE_ITE", modo="urbanismo", urb_x=D(1)))
    e = Entrada(tipo="URB_PLAN_PARCIAL", modo="urbanismo", urb_x=D(3), urb_opcionales=["Estudio acústico"],
                urb_fases={"Avance": D("0.4")}, urb_innovacion=D("0.25"), urb_factor=True)
    assert Entrada.desde_json(e.a_json()) == e


def test_precio_cerrado_y_otro_precio(con, cfg):
    r = calc.calcular(cfg, Entrada(tipo="CEE_PISO", modo="precio"))
    assert (r.honorarios, r.rc, r.total_horas, r.base) == (D("124.71"), 0, 0, D("124.71"))
    r = calc.calcular(cfg, Entrada(tipo="CEE_PISO", modo="precio", km_ida=D(10)))
    assert r.base == D("124.71") + r.kilometraje
    # otro precio para este encargo
    r = calc.calcular(cfg, Entrada(tipo="CEE_PISO", modo="precio", otro_precio=D("150")))
    assert (r.base, r.precio["otro"], r.precio["tarifa"]) == (D(150), True, D("124.71"))
    with pytest.raises(DatoInvalido, match="mayor que cero"):
        calc.calcular(cfg, Entrada(tipo="CEE_PISO", modo="precio", otro_precio=D(0)))
    # sin precio en la tarifa, vale el otro precio
    with pytest.raises(DatoInvalido, match="no tiene precio cerrado"):
        calc.calcular(cfg, Entrada(tipo="INFORME", modo="precio"))
    assert calc.calcular(cfg, Entrada(tipo="INFORME", modo="precio", otro_precio=D(300))).base == 300
    # fijo + € por unidad
    calc.guardar_tipo(con, "LEVANTAMIENTO", "Levantamiento de planos", 1, "m²", metodo="precio")
    calc.guardar_precio(con, 2025, "LEVANTAMIENTO", 150, "0,5")
    r = calc.calcular(calc.cargar_config(con, 2027), Entrada(tipo="LEVANTAMIENTO", modo="precio", unidades=D(200)))
    assert r.base == D(250)


def test_migracion_m27_reparte_metodos_y_precios(con):
    """En una base que ya tenía tipos, la migración pone categoría, método y los precios cerrados."""
    from cerengest import esquema

    con.execute("UPDATE tipos_encargo SET categoria = NULL, metodo = 'tareas'")
    con.execute("DELETE FROM calc_precios")
    esquema._semillas_m27(con)
    cfg = calc.cargar_config(con, 2026)
    assert (cfg.tipos["CEE_PISO"].metodo, cfg.tipos["CEE_PISO"].precio_fijo) == ("precio", D("124.71"))
    assert (cfg.tipos["PROYECTO_DO"].metodo, cfg.tipos["PROYECTO_DO"].categoria) == ("superficie", "EDIFICACION")


def test_migracion_m29_quita_tablas_y_parametros_antiguos(con):
    from cerengest import esquema

    con.execute("CREATE TABLE tabla_antigua (x)")
    con.execute("INSERT INTO calc_parametros VALUES (2026, 'parametro_antiguo', '1')")
    con.execute("INSERT INTO calc_parametros VALUES (2026, 'pem_distribuida', '1650')")
    esquema._semillas_m29(con)
    tablas = {n for n, in con.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
    assert "tabla_antigua" not in tablas and {"metadatos", "catalogo_tareas", "presupuestos"} <= tablas
    assert not con.execute("SELECT 1 FROM calc_parametros WHERE clave = 'parametro_antiguo'").fetchone()
    assert con.execute("SELECT valor FROM calc_parametros WHERE clave = 'pem_distribuida'").fetchone()[0] == "1650"


# --- Urgencia, visado e impresión -----------------------------------------------------------------

def test_urgencia_sobre_los_honorarios(cfg):
    sin = calc.calcular(cfg, ite(cfg))
    con_ = calc.calcular(cfg, ite(cfg, urgencia_pct=D("0.20")))
    assert con_.urgencia > 0 and con_.honorarios == sin.honorarios + con_.urgencia
    with pytest.raises(DatoInvalido, match="urgencia"):
        calc.calcular(cfg, ite(cfg, urgencia_pct=D("0.05")))


def test_visado_e_impresion_como_costes(cfg):
    base = Entrada(tipo="PROYECTO_DO", modo="superficie", usos=VIVIENDA)
    sin = calc.calcular(cfg, base)
    base.visado_provincia, base.impresion = "Segovia", True
    r = calc.calcular(cfg, base)
    assert r.visado > 0 and r.impresion > 0
    assert r.base_calculada >= sin.base_calculada + r.visado + r.impresion - cfg.p["redondeo"]
    e2 = Entrada.desde_json(base.a_json())
    assert e2.visado_provincia == "Segovia" and e2.impresion


def test_impresion_crece_con_la_superficie(cfg):
    assert calc.impresion(cfg, D(400)) > calc.impresion(cfg, D(200)) > calc.impresion(cfg, D(50))


def test_proyecto_de_200_m2_sale_en_unas_380_horas(cfg):
    r = calc.calcular(cfg, Entrada(tipo="PROYECTO_DO", modo="horas", superficie=D(200), visitas=D(15)))
    assert 360 <= r.horas_tecnicas <= 400


def test_hitos_de_facturacion_elegidos(cfg):
    e = ite(cfg)
    r = calc.calcular(cfg, e)
    assert [f["nombre"] for f in r.fases] == [n for n, _ in cfg.fases[cfg.tipos["IEE_ITE"].grupo_fases]]
    e.hitos = [{"nombre": "Firma", "pct": D("0.5")}, {"nombre": "Entrega", "pct": D("0.5")}]
    r = calc.calcular(cfg, e)
    assert [(f["nombre"], f["importe"]) for f in r.fases] == [("Firma", r.base / 2), ("Entrega", r.base / 2)]
    assert Entrada.desde_json(e.a_json()).hitos == e.hitos
    e.hitos[1]["pct"] = D("0.4")
    with pytest.raises(DatoInvalido, match="suman el 90"):
        calc.calcular(cfg, e)
