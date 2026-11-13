from decimal import Decimal as D
from pathlib import Path

import pytest

from cerengest import calculadora as calc
from cerengest.calculadora import Entrada
from cerengest.calculadora_config import CONFIG_DEMO, leer_config_excel
from cerengest.terceros import DatoInvalido

EXCEL = Path(__file__).resolve().parents[1] / "datos_prueba" / "HONORARIOS_2026_2.xlsx"

# Ejemplo E26_IEE_BARB de HONORARIOS_2026_2.xlsx (fila pegada en REGISTRO 2026):
# 1.400 m², 10 unidades, 120 km → 71,3 h, base 4.180 €, 42 % de imprevistos.
EJEMPLO = Entrada(tipo="IEE_ITE", superficie=D(1400), unidades=D(10), km_ida=D(120), plazo_semanas=D(6))


@pytest.fixture
def cfg(con):
    calc.cargar_configuracion(con, CONFIG_DEMO, 2026)
    return calc.cargar_config(con, 2026)


def test_ejemplo_del_excel(cfg):
    r = calc.calcular(cfg, EJEMPLO)
    assert r.horas_tecnicas == D("34.3")
    assert r.horas_imprevistos == D("25")
    assert r.horas_viaje == D("12")
    assert r.total_horas == D("71.3")
    assert round(r.pct_imprevistos, 2) == D("0.42")
    assert r.honorarios == D("3565")
    assert round(r.rc, 2) == D("326.79")
    assert r.kilometraje == D("288")
    assert r.base == D("4180")
    assert r.iva == D("877.80")
    assert r.total == D("5057.80")
    assert [f["nombre"] for f in r.fases] == ["Aceptación del encargo (provisión de fondos)", "Entrega del trabajo"]
    assert sum(f["importe"] for f in r.fases) == r.base


@pytest.mark.skipif(not EXCEL.exists(), reason="no está la copia del Excel de honorarios")
def test_configuracion_leida_del_excel_da_lo_mismo(con):
    datos = leer_config_excel(EXCEL)
    assert len(datos["tipos"]) == 16 and len(datos["plantillas"]) == 164
    calc.cargar_configuracion(con, datos, 2026)
    r = calc.calcular(calc.cargar_config(con, 2026), EJEMPLO)
    assert (r.total_horas, r.base) == (D("71.3"), D("4180"))


def test_factores_multiplican_las_horas(cfg):
    e = Entrada(tipo="IEE_ITE", superficie=D(1400), unidades=D(10),
                niveles={"Constructiva": "Media", "Índice documental": "Exhaustivo"})
    r = calc.calcular(cfg, e)
    assert r.factor == (1 + D("0.02592")) * (1 + D("0.032"))
    assert r.horas_tecnicas == D("34.3") * r.factor


def test_nivel_no_valido(cfg):
    with pytest.raises(DatoInvalido):
        calc.calcular(cfg, Entrada(tipo="IEE_ITE", niveles={"Formal": "Barroca"}))


def test_quitar_ajustar_y_lineas_manuales(cfg):
    e = Entrada(tipo="IEE_ITE", superficie=D(1400), unidades=D(10),
                ajustes={4: {"incluir": False}, 7: {"horas": D(10)}},
                manuales=[{"bloque": "TECNICO", "tarea": "Planos de patologías", "horas": D(5)}])
    r = calc.calcular(cfg, e)
    # 34,3 − 3,8 (croquis quitado) − 7 + 10 (CEE ajustado) + 5 (manual)
    assert r.horas_tecnicas == D("38.5")
    assert r.lineas[-1].tarea == "Planos de patologías"


def test_viajes_visitas_y_externalizado(cfg):
    e = Entrada(tipo="PROYECTO_DO", superficie=D(200), visitas=D(10), km_ida=D(30),
                externalizado=D(1000), suplidos=D(300), descuento_pct=D("0.05"))
    r = calc.calcular(cfg, e)
    assert r.viajes == 12  # 2 por defecto + 10 visitas
    assert r.externalizado == D("1100")
    assert r.total == r.base + r.iva + D(300)  # suplidos sin IVA
    assert r.base % 10 == 0 and r.descuento < 0


def test_viajes_indicados_a_mano(cfg):
    r = calc.calcular(cfg, Entrada(tipo="IEE_ITE", km_ida=D(100), viajes=D(1)))
    assert r.horas_viaje == D("2.5") and r.kilometraje == D(60)


def test_contraste_arquicostes(cfg):
    e = Entrada(tipo="PROYECTO_DO", superficie=D(200), pem=D(250000), subuso="Unifamiliar aislada", km_ida=D(30))
    a = calc.calcular(cfg, e).arquicostes
    base = D("3.64243385") * D(200 ** 0.88) + D("4.20245448") * D(250 ** 0.88) + D("29.26160007")
    assert abs(a["horas_base"] - base) < D("0.0001")
    assert a["incremento_distancia"] == D("0.018")
    assert a["total"] > 0 and a["por_grupo"]["BASICO"]["plantilla"] > 0
    assert calc.calcular(cfg, Entrada(tipo="PROYECTO_DO", superficie=D(200))).arquicostes is None


def test_coste_hora_y_tarifa_sugerida(cfg, con):
    assert round(cfg.horas_produccion) == 1144
    assert round(cfg.coste_directo_hora, 2) == D("31.47")
    calc.guardar_parametro(con, 2026, "tarifa_modo", "COSTE")
    cfg2 = calc.cargar_config(con, 2026)
    assert cfg2.tarifa == cfg2.tarifa_sugerida


def test_entrada_ida_y_vuelta_json():
    e = Entrada(tipo="IEE_ITE", superficie=D("1400.5"), pem=D(3), ajustes={4: {"incluir": False, "horas": None}},
                manuales=[{"bloque": "TECNICO", "tarea": "x", "horas": D("1.5")}], niveles={"Formal": "Alta"})
    assert Entrada.desde_json(e.a_json()) == e


def test_parametro_no_numerico(con):
    with pytest.raises(DatoInvalido):
        calc.guardar_parametro(con, 2026, "eur_km", "mucho")


def test_horas_rentables(cfg):
    r = calc.calcular(cfg, EJEMPLO)
    disponible = r.base - r.kilometraje - r.rc
    assert r.rentabilidad["horas_equilibrio"] == disponible / cfg.coste_hora
    assert r.rentabilidad["horas_con_beneficio"] < r.rentabilidad["horas_equilibrio"]
    # Tarifa 50 €/h y coste hora 44,65 €/h: con 71,3 h se cubren costes (79,8 h)
    # pero no se llega al 15 % de beneficio objetivo (69,4 h).
    assert round(r.rentabilidad["horas_equilibrio"], 1) == D("79.8")
    assert round(r.rentabilidad["horas_con_beneficio"], 1) == D("69.4")


# --- Modos «superficie» y «horas» e importe definitivo -----------------------------------

VIVIENDA = [{"superficie": D("186.4"), "uso": "Residencial", "tipologia": "Unifamiliar",
             "intervencion": "Nueva planta"}]


def test_modo_superficie_usa_casa_por_defecto(cfg):
    r = calc.calcular(cfg, Entrada(tipo="PROYECTO_DO", modo="superficie", usos=VIVIENDA))
    assert r.referencias["casa"] == D("362.27")
    assert r.horas_tecnicas == D("362.27") and r.horas_imprevistos == 0
    assert [l.tarea for l in r.lineas] == ["Documentación", "Dirección de obra"]
    assert abs(r.lineas[0].horas_finales - D("253.59")) < D("0.01")
    assert "arquicostes" not in r.referencias  # sin PEM no hay ArquiCOSTES


def test_referencias_casa_arquicostes_y_media(cfg):
    e = Entrada(tipo="PROYECTO_DO", modo="superficie", usos=VIVIENDA, pem=D(245000),
                subuso="Unifamiliar aislada", fuente_horas="media")
    r = calc.calcular(cfg, e)
    ref = r.referencias
    assert ref["arquicostes"] > ref["casa"]
    assert ref["media"] == (ref["casa"] + ref["arquicostes"]) / 2
    assert r.horas_tecnicas == ref["media"]
    e.fuente_horas = "arquicostes"
    assert calc.calcular(cfg, e).horas_tecnicas == ref["arquicostes"]


def test_horas_propias(cfg):
    e = Entrada(tipo="PROYECTO_DO", modo="superficie", usos=VIVIENDA, fuente_horas="propias", horas_propias=D(280))
    assert calc.calcular(cfg, e).horas_tecnicas == 280
    e.horas_propias = None
    with pytest.raises(DatoInvalido, match="Escribe tus horas"):
        calc.calcular(cfg, e)


def test_factores_casa_y_reformas(cfg):
    usos = [{**VIVIENDA[0], "intervencion": "Reforma general"}]
    r = calc.calcular(cfg, Entrada(tipo="PROYECTO_DO", modo="superficie", usos=usos,
                                   factores_casa={"Formal": "Alto", "Posicionamiento": "Medio"}))
    assert abs(r.referencias["casa"] - D("271.7") * D("1.05")) < D("0.02")


def test_modo_horas(cfg):
    r = calc.calcular(cfg, Entrada(tipo="INFORME", modo="horas", horas_doc=D(12), horas_do=D(0), km_ida=D(10)))
    assert r.horas_tecnicas == 12 and [l.tarea for l in r.lineas] == ["Documentación"]
    with pytest.raises(DatoInvalido):
        calc.calcular(cfg, Entrada(tipo="INFORME", modo="horas"))


def test_importe_definitivo_manda(cfg):
    e = Entrada(tipo="PROYECTO_DO", modo="superficie", usos=VIVIENDA, importe_definitivo=D(15000))
    r = calc.calcular(cfg, e)
    assert r.base == 15000 and r.base_calculada != 15000
    assert r.ajuste == 15000 - r.base_calculada
    assert r.iva == D(15000) * D("0.21")
    assert sum(f["importe"] for f in r.fases) == 15000
    # las horas rentables salen del importe definitivo
    sin = calc.calcular(cfg, Entrada(tipo="PROYECTO_DO", modo="superficie", usos=VIVIENDA))
    assert (r.rentabilidad["horas_con_beneficio"] > sin.rentabilidad["horas_con_beneficio"]) == (15000 > sin.base)
    with pytest.raises(DatoInvalido):
        calc.calcular(cfg, Entrada(tipo="INFORME", modo="horas", horas_doc=D(5), importe_definitivo=D(0)))


def test_nuevos_campos_ida_y_vuelta_json():
    e = Entrada(tipo="PROYECTO_DO", modo="superficie", usos=VIVIENDA, factores_casa={"Formal": "Alto"},
                fases_casa={"Estudio previo": D("0.05")}, fuente_horas="propias", horas_propias=D(300),
                importe_definitivo=D("9999.99"))
    assert Entrada.desde_json(e.a_json()) == e
