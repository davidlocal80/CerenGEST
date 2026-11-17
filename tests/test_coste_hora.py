"""Coste hora editable por año (P3, C5)."""

import re
from decimal import Decimal

import pytest

from cerengest import calculadora as calc
from cerengest import coste_hora, horas
from cerengest.contabilidad import Linea, registrar_asiento
from cerengest.terceros import DatoInvalido


@pytest.fixture
def dos_personas(con):
    calc.cargar_configuracion_inicial(con)
    a = horas.crear_persona(con, "Ana")
    b = horas.crear_persona(con, "Luis")
    return a, b


def _indirectos_2027(con):
    con.execute("DELETE FROM calc_coste_indirecto")
    coste_hora.guardar_indirecto(con, None, 2027, "Alquiler", "500", "mensual")        # 6.000
    coste_hora.guardar_indirecto(con, None, 2027, "Colegio", "250", "trimestral")      # 1.000
    coste_hora.guardar_indirecto(con, None, 2027, "Seguros", "1.300", "anual")         # 1.300


def test_coste_hora_con_dos_personas_y_tres_indirectos(con, dos_personas):
    a, b = dos_personas
    coste_hora.guardar_coste_persona(con, a, 2027, "36.000", "1.760", "75")    # 1.320 h
    coste_hora.guardar_coste_persona(con, b, 2027, "18.000", "880", "50")      # 440 h
    _indirectos_2027(con)
    cfg = calc.cargar_config(con, 2027)
    # A mano: horas = 1.320 + 440 = 1.760; directo = 54.000 / 1.760; estructura = 8.300 / 1.760.
    assert cfg.horas_produccion == 1760
    assert cfg.coste_directo_hora == Decimal(54000) / 1760
    assert cfg.coste_indirecto_hora == Decimal(8300) / 1760
    assert calc.centimos(cfg.coste_hora) == 3540                                # 62.300 / 1.760 = 35,397…


def test_anio_sin_datos_usa_el_anterior_y_hay_que_copiar_para_cambiar(con, dos_personas):
    a, _ = dos_personas
    coste_hora.guardar_coste_persona(con, a, 2027, "36.000", "1.760", "75")
    _indirectos_2027(con)
    antes = calc.cargar_config(con, 2028).coste_hora
    assert antes == calc.cargar_config(con, 2027).coste_hora
    # P3B: un año que hereda se edita directamente; el primer cambio copia antes todo el año de origen.
    hechos = coste_hora.copiar_del_anterior(con, 2028)
    assert hechos == {"personas": 1, "calculadora": 0, "indirectos": 3}
    coste_hora.guardar_coste_persona(con, a, 2028, "40.000", "1.760", "75")
    assert calc.cargar_config(con, 2028).coste_hora > antes
    assert calc.cargar_config(con, 2027).coste_hora == antes
    with pytest.raises(DatoInvalido):
        coste_hora.copiar_del_anterior(con, 2028)


def test_editar_un_anio_que_hereda_copia_antes_todo(con, dos_personas):
    a, b = dos_personas
    coste_hora.guardar_coste_persona(con, a, 2027, "36.000", "1.760", "75")
    coste_hora.guardar_coste_persona(con, b, 2027, "18.000", "880", "50")
    _indirectos_2027(con)
    alquiler = next(f for f in coste_hora.indirectos(con, 2029) if f["concepto"] == "Alquiler")
    assert alquiler["anio"] == 2027                                     # 2029 hereda de 2027
    coste_hora.guardar_indirecto(con, alquiler["id"], 2029, "Alquiler", "550", "mensual")
    filas = {f["concepto"]: f for f in coste_hora.indirectos(con, 2029)}
    assert {f["anio"] for f in filas.values()} == {2029} and len(filas) == 3
    assert filas["Alquiler"]["importe"] == 550
    assert next(f for f in coste_hora.indirectos(con, 2027) if f["concepto"] == "Alquiler")["importe"] == 500
    assert len(coste_hora.coste_personal(con, 2029)) == 2               # las dos personas, copiadas también
    # quitar un concepto de un año que hereda
    seguros = next(f for f in coste_hora.indirectos(con, 2031) if f["concepto"] == "Seguros")
    coste_hora.quitar_indirecto(con, seguros["id"], 2031)
    assert [f["concepto"] for f in coste_hora.indirectos(con, 2031)] == ["Alquiler", "Colegio"]
    assert len(coste_hora.indirectos(con, 2029)) == 3
    # y una persona
    coste_hora.guardar_coste_persona(con, b, 2032, "20.000", "880", "50")
    assert len(coste_hora.coste_personal(con, 2032)) == 2


def test_sin_costes_por_persona_se_usan_los_de_partida(con, dos_personas):
    cfg = calc.cargar_config(con, 2027)
    assert coste_hora.origen_directos(con, 2027) == ("calculadora", 2025)
    assert cfg.coste_directo_hora == Decimal(36000) / (Decimal(1760) * Decimal("0.65"))


def test_presupuesto_guardado_no_cambia_al_cambiar_el_coste(con, dos_personas):
    from cerengest import expedientes as exp
    from cerengest import presupuestos as pres

    a, _ = dos_personas
    calc.guardar_parametro(con, 2027, "tarifa_modo", "COSTE")
    coste_hora.guardar_coste_persona(con, a, 2027, "36.000", "1.760", "75")
    e = exp.crear_expediente(con, "E27_001", "Prueba", tipo_encargo="CEE_PISO")
    entrada = calc.Entrada(tipo="CEE_PISO", modo="horas", horas_totales=Decimal(10))
    p = pres.crear(con, e, entrada, fecha="2027-02-01")
    base = con.execute("SELECT base_cent FROM presupuestos WHERE id = ?", (p,)).fetchone()[0]
    coste_hora.guardar_coste_persona(con, a, 2027, "60.000", "1.760", "75")
    assert con.execute("SELECT base_cent FROM presupuestos WHERE id = ?", (p,)).fetchone()[0] == base
    p2 = pres.crear(con, e, entrada, fecha="2027-02-02")
    assert con.execute("SELECT base_cent FROM presupuestos WHERE id = ?", (p2,)).fetchone()[0] > base


def _gasto(con, fecha, cuenta, cent, tercero=None, expediente=None):
    registrar_asiento(con, fecha, "Gasto", [
        Linea(cuenta, debe_cent=cent, tercero_id=tercero, expediente_id=expediente), Linea("572", haber_cent=cent)])


def test_propuesta_desde_la_contabilidad(con, dos_personas):
    from cerengest import expedientes as exp
    from cerengest import terceros as ter

    _indirectos_2027(con)
    gestoria = ter.crear_tercero(con, nombre="Gestoría", es_proveedor=1)
    ingeniero = ter.crear_tercero(con, nombre="Ingeniero", es_proveedor=1)
    e = exp.crear_expediente(con, "E26_009", "Obra")
    _gasto(con, "2026-03-01", "621", 480_000)                   # alquiler
    _gasto(con, "2026-04-01", "628", 90_000)                    # suministros
    _gasto(con, "2026-05-01", "629", 30_000)                    # software
    _gasto(con, "2026-06-01", "623", 120_000, gestoria)
    _gasto(con, "2026-06-02", "623", 300_000, ingeniero, e)
    _gasto(con, "2026-07-01", "640", 999_999)                   # personal: fuera
    _gasto(con, "2025-07-01", "621", 777_777)                   # otro año: fuera
    lineas = {x["clave"]: x for x in coste_hora.propuesta(con, 2026, 2027)}
    assert lineas["alquiler"]["concepto"] == "Alquiler" and lineas["alquiler"]["actual_cent"] == 600_000
    assert lineas["alquiler"]["propuesto_cent"] == 480_000
    assert lineas["suministros"]["propuesto_cent"] == 90_000 and lineas["suministros"]["id"] is None
    assert lineas["software"]["propuesto_cent"] == 30_000
    assert lineas["seguros"]["propuesto_cent"] == 0                 # existe, sin gasto
    assert "asesoria" not in lineas and "otros" not in lineas
    prof = {p["nombre"]: p for p in coste_hora.profesionales(con, 2026)}
    assert prof["Gestoría"]["importe_cent"] == 120_000 and not prof["Gestoría"]["en_encargos"]
    assert prof["Ingeniero"]["en_encargos"]
    # Nada cambia hasta aceptar; se acepta línea a línea.
    assert len(coste_hora.indirectos(con, 2027)) == 3
    coste_hora.aceptar_linea(con, 2027, "alquiler", 480_000)
    coste_hora.aceptar_asesoria(con, 2027, 2026, [gestoria])
    filas = {f["concepto"]: f for f in coste_hora.indirectos(con, 2027)}
    assert (filas["Alquiler"]["importe"], filas["Alquiler"]["periodicidad"]) == (4800, "anual")
    assert filas["Asesoría"]["importe"] == 1200
    assert filas["Colegio"]["importe"] == 250                       # lo no aceptado no se toca


def test_bloque_de_coste_hora_en_la_pantalla(tmp_path, copia_demo, entrar):
    from cerengest.web import crear_app

    con, rec = copia_demo(tmp_path)
    c = entrar(crear_app(con, rec))
    h = {"Host": "127.0.0.1"}
    html = c.get("/calculadora?anio=2027&propuesta=1", headers=h).get_data(as_text=True)
    assert "Coste hora de 2027" in html and "Propuesta desde la contabilidad de 2026" in html
    token = re.search(r'name="_token" value="([^"]+)"', html).group(1)
    assert c.post("/calculadora/coste/copiar", data={"_token": token, "anio": "2027"}, headers=h).status_code == 302
    id_p = con.execute("SELECT id FROM personas_equipo LIMIT 1").fetchone()[0]
    c.post("/calculadora/coste/persona", headers=h, data={"_token": token, "anio": "2027", "persona_id": id_p,
                                                          "coste_anual": "30000", "jornada_h": "1760",
                                                          "pct_facturable": "70"})
    assert con.execute("SELECT coste_anual_cent FROM personas_coste WHERE anio = 2027").fetchone()[0] == 3_000_000
