"""P26: la nómina por cantidades (horas, kilómetros y días) con los precios del convenio, comprobada a mano al céntimo.

La persona de la prueba es la de `test_nominas_calculo` (ingeniería, nivel 1, 40 h): en 2026 el convenio le paga
28.664,12 € al año y la jornada anual es de 1.792 h, así que su hora ordinaria es 28.664,12 ÷ 1.792 = 16,00 €.
"""

import json
import re

import pytest
from test_nominas_calculo import _ficha, base  # noqa: F401 (fixture)

from cerengest import jornada
from cerengest import nominas_calculo as nc
from cerengest import nominas_cantidades as nq
from cerengest import nominas_precios as np_
from cerengest import operaciones as op
from cerengest import personal as pers
from cerengest import personas
from cerengest.terceros import DatoInvalido

FUENTE = "BOE de prueba, p. 7"


def _dev(n) -> dict:
    return {d["concepto"]: d for d in n["devengos"]}


def _cra(n) -> dict:
    return {(c["concepto"], c["ie"]): c["importe_cent"] for c in n["cra"]}


# --- Horas extra ------------------------------------------------------------------------------------------------------

def test_hora_extra_con_precio_del_convenio(base):
    con, b = base
    np_.guardar(con, "ingenieria", 2026, "hora_extra", "1", "18,40", FUENTE)
    sin = nc.calcular(con, b["ana"], "2026-02", {})
    n = nc.calcular(con, b["ana"], "2026-02", {"horas_extra_h": "6"})
    d = _dev(n)["Horas extraordinarias (6 h × 18,40 €; precio del convenio)"]
    assert (d["importe_cent"], d["clase"], d["cra"]) == (11040, "horas_extra", "0002")
    # cotiza en la base de AT, no en la de contingencias comunes, y lleva su cuota de horas extra (4,70 % y 23,60 %)
    assert n["bases"]["cc_cent"] == sin["bases"]["cc_cent"]
    assert n["bases"]["at_cent"] == sin["bases"]["at_cent"] + 11040
    he = {c["concepto"]: c["importe_cent"] for c in n["cuotas_trabajador"]}
    assert he["Horas extraordinarias"] == 519                     # 110,40 × 4,70 % = 5,1888
    assert {c["concepto"]: c["importe_cent"] for c in n["cuotas_empresa"]}["Horas extraordinarias"] == 2605
    assert n["tributable_cent"] == sin["tributable_cent"] + 11040
    assert any("a revisar" in a for a in n["avisos"])


def test_hora_extra_sin_precio_con_recargo_y_sin_nada(base):
    con, b = base
    n = nc.calcular(con, b["ana"], "2026-02", {"horas_extra_h": "2,5"})
    (d,) = [x for x in n["devengos"] if x["clase"] == "horas_extra"]
    assert d["importe_cent"] == 4000                              # 2,5 h × 16,00 € (la ordinaria, lo mínimo)
    assert "28.664,12 € ÷ 1.792 h al año = 16,00 €" in d["concepto"]
    assert any("no fija precio ni recargo" in a for a in n["avisos"])
    np_.guardar(con, "ingenieria", 2026, "recargo_hora_extra_pct", None, "75", FUENTE, "vigente")
    n = nc.calcular(con, b["ana"], "2026-02", {"horas_extra_h": "2,5"})
    (d,) = [x for x in n["devengos"] if x["clase"] == "horas_extra"]
    assert d["importe_cent"] == 7000                              # 16,00 × 1,75 = 28,00 € × 2,5 h
    assert "× 28,00 €" in d["concepto"] and "+ 75 %" in d["concepto"]
    # la de fuerza mayor va aparte, con su recargo (aquí ninguno: la ordinaria) y su cotización
    n = nc.calcular(con, b["ana"], "2026-02", {"horas_extra_fm_h": "1"})
    (d,) = [x for x in n["devengos"] if x["clase"] == "horas_extra_fm"]
    assert (d["importe_cent"], d["cra"]) == (1600, "0003")
    assert {c["concepto"]: c["importe_cent"] for c in n["cuotas_trabajador"]}[
        "Horas extraordinarias por fuerza mayor"] == 32               # 16,00 × 2 %


def test_hora_extra_nunca_por_debajo_de_la_ordinaria(base):
    con, b = base
    np_.guardar(con, "ingenieria", 2026, "hora_extra", None, "12", FUENTE)
    n = nc.calcular(con, b["ana"], "2026-02", {"horas_extra_h": "1"})
    assert [x["importe_cent"] for x in n["devengos"] if x["clase"] == "horas_extra"] == [1600]
    assert any("por debajo de la hora ordinaria" in a for a in n["avisos"])


def test_hora_extra_sin_jornada_anual(base):
    con, b = base
    con.execute("UPDATE convenios SET jornada_anual = NULL WHERE id = 'ingenieria'")
    with pytest.raises(DatoInvalido, match="Falta la jornada anual"):
        nc.calcular(con, b["ana"], "2026-02", {"horas_extra_h": "1"})
    # con precio del convenio sí se calcula, avisando de que no se ha podido comprobar la ordinaria
    np_.guardar(con, "ingenieria", 2026, "hora_extra", None, "20", FUENTE)
    n = nc.calcular(con, b["ana"], "2026-02", {"horas_extra_h": "1"})
    assert any("Sin la jornada anual" in a for a in n["avisos"])


def test_hora_ordinaria_con_salario_pactado(base):
    con, b = base
    _ficha(con, b, salario_anual="35.840")
    e = pers.obtener(con, b["ana"])
    o = nq.hora_ordinaria(nc._Contexto(con, e, "2026-02"))
    assert o["precio"] == 20                                      # 35.840 ÷ 1.792
    assert o["cuenta"].startswith("salario pactado 35.840,00 €")


def test_compensadas_y_tope_de_80_horas(base):
    con, b = base
    np_.guardar(con, "ingenieria", 2026, "hora_extra", None, "20", FUENTE)
    n = nc.calcular(con, b["ana"], "2026-01", {"horas_extra_h": "78", "horas_compensadas_h": "10"})
    assert not any("tope" in a and "pasan" in a for a in n["avisos"])
    assert any("compensadas con descanso" in a for a in n["avisos"])
    assert n["entradas"]["horas_compensadas_h"] == "10"
    assert [x["importe_cent"] for x in n["devengos"] if x["clase"].startswith("horas_extra")] == [156000]
    op.apuntar(con, "nomina", {"fecha": "2026-01-31", "empleado": b["ana"], "mes": "2026-01", "calculo": json.dumps(n)})
    # la fuerza mayor no cuenta para el tope; las normales, sí
    n = nc.calcular(con, b["ana"], "2026-02", {"horas_extra_fm_h": "5"})
    assert not any("pasan del tope" in a for a in n["avisos"])
    n = nc.calcular(con, b["ana"], "2026-02", {"horas_extra_h": "3"})
    assert any("van 81 horas extra en 2026: pasan del tope de 80" in a for a in n["avisos"])
    assert n["horas_extra_anio"] == "81"


def test_nominas_viejas_con_horas_extra_en_euros(base):
    """Las nóminas apuntadas antes de P26 guardan las horas extra en euros: no se tocan y se avisa en el tope."""
    con, b = base
    vieja = nc.calcular(con, b["ana"], "2026-01", {})
    vieja["entradas"] = {"horas_extra": "100"}
    op.apuntar(con, "nomina", {"fecha": "2026-01-31", "empleado": b["ana"], "mes": "2026-01",
                               "calculo": json.dumps(vieja)})
    np_.guardar(con, "ingenieria", 2026, "hora_extra", None, "20", FUENTE)
    n = nc.calcular(con, b["ana"], "2026-02", {"horas_extra_h": "1"})
    assert any("solo en euros" in a for a in n["avisos"])
    (guardada,) = pers.nominas(con, b["ana"], 2026)
    assert guardada["calculo"]["entradas"] == {"horas_extra": "100"}


def test_propuesta_de_horas_extra_desde_el_registro_de_jornada(base):
    con, b = base
    e = pers.obtener(con, b["ana"])
    assert nq.horas_de_mas(con, e, "2026-03") is None             # no ha fichado
    # marzo de 2026: 22 días laborables; un festivo y un día de vacaciones dejan 20 → 160 h pactadas
    personas.anadir_festivo(con, "2026-03-19", "San José")
    personas.anadir_ausencia(con, b["persona_ana"], "2026-03-20", "2026-03-20", "vacaciones")
    for dia in range(2, 32):
        fecha = f"2026-03-{dia:02d}"
        if fecha in ("2026-03-19", "2026-03-20") or __import__("datetime").date.fromisoformat(fecha).weekday() > 4:
            continue
        jornada.anadir(con, b["persona_ana"], fecha, "08:00", "16:30", 0, "prueba")     # 8,5 h
    p = nq.horas_de_mas(con, e, "2026-03")
    assert (p["laborables"], p["pactado_h"], p["fichado_h"], p["horas"]) == (20, 160, 170, 10)


# --- Kilometraje y dietas --------------------------------------------------------------------------------------------

def test_kilometraje_exento_y_lo_que_tributa(base):
    con, b = base
    with pytest.raises(DatoInvalido, match="Falta el precio del kilómetro"):
        nc.calcular(con, b["ana"], "2026-02", {"km": "120"})
    nq.guardar_km_estudio(con, "0,30")
    sin = nc.calcular(con, b["ana"], "2026-02", {})
    n = nc.calcular(con, b["ana"], "2026-02", {"km": "120"})
    d = _dev(n)
    assert d["Kilometraje exento (120 km × 0,26 €; precio del estudio)"]["importe_cent"] == 3120
    sujeto = d["Kilometraje que tributa (120 km × 0,04 €)"]
    assert (sujeto["importe_cent"], sujeto["cotiza"], sujeto["tributa"], sujeto["clase"]) == (480, True, True, "sujeto")
    assert n["bases"]["cc_cent"] == sin["bases"]["cc_cent"] + 480
    assert n["tributable_cent"] == sin["tributable_cent"] + 480
    assert n["bruto_cent"] == sin["bruto_cent"] + 3600
    assert _cra(n)[("0050", "E")] == 3120 and _cra(n)[("0050", "I")] == 480
    # el del convenio manda sobre el del estudio; por debajo del límite, todo exento
    np_.guardar(con, "ingenieria", 2026, "km", None, "0,19", FUENTE, "vigente")
    n = nc.calcular(con, b["ana"], "2026-02", {"km": "120"})
    assert _dev(n)["Kilometraje (120 km × 0,19 €; precio del convenio)"]["importe_cent"] == 2280
    assert n["tributable_cent"] == sin["tributable_cent"]


def test_dietas_por_clase_con_lo_exento_del_anio(base):
    con, b = base
    with pytest.raises(DatoInvalido, match="Dieta completa en España"):
        nc.calcular(con, b["ana"], "2026-02", {"dietas_completa": "2"})
    np_.guardar(con, "ingenieria", 2026, "dieta_completa", None, "60", FUENTE)
    np_.guardar(con, "ingenieria", 2026, "dieta_media_extranjero", None, "40", FUENTE)
    sin = nc.calcular(con, b["ana"], "2026-02", {})
    n = nc.calcular(con, b["ana"], "2026-02", {"dietas_completa": "2", "dietas_media_ext": "1"})
    d = _dev(n)
    assert d["Dieta completa en España exento (2 días × 53,34 €)"]["importe_cent"] == 10668
    assert d["Dieta completa en España que tributa (2 días × 6,66 €)"]["importe_cent"] == 1332
    assert d["Media dieta en el extranjero (1 días × 40,00 €)"]["importe_cent"] == 4000
    assert n["bases"]["cc_cent"] == sin["bases"]["cc_cent"] + 1332
    assert n["tributable_cent"] == sin["tributable_cent"] + 1332
    assert _cra(n)[("0045", "E")] == 14668 and _cra(n)[("0045", "I")] == 1332
    with pytest.raises(DatoInvalido, match="número entero de días"):
        nc.calcular(con, b["ana"], "2026-02", {"dietas_completa": "1,5"})


def test_importe_a_mano_pide_motivo(base):
    con, b = base
    with pytest.raises(DatoInvalido, match="por qué se cambia"):
        nc.calcular(con, b["ana"], "2026-02", {"km": "100", "a_mano_kilometraje": "40"})
    n = nc.calcular(con, b["ana"], "2026-02", {"km": "100", "a_mano_kilometraje": "40",
                                               "motivo_kilometraje": "peaje incluido"})
    d = _dev(n)
    exento = d["Kilometraje exento (100 km, importe a mano: peaje incluido)"]
    assert (exento["importe_cent"], exento["a_mano"]) == (2600, "peaje incluido")
    assert d["Kilometraje que tributa (lo que pasa de 100 km × 0,26 €)"]["importe_cent"] == 1400
    assert n["entradas"]["motivo_kilometraje"] == "peaje incluido"
    n = nc.calcular(con, b["ana"], "2026-02", {"horas_extra_h": "2", "a_mano_horas_extra": "50",
                                               "motivo_horas_extra": "acuerdo con la persona"})
    assert _dev(n)["Horas extraordinarias (2 h, importe a mano: acuerdo con la persona)"]["importe_cent"] == 5000


def test_teletrabajo_propuesto_desde_las_ausencias(base):
    con, b = base
    personas.anadir_ausencia(con, b["persona_ana"], "2026-02-02", "2026-02-06", "teletrabajo")     # 5 laborables
    n = nc.calcular(con, b["ana"], "2026-02", {})
    assert n["entradas"]["dias_teletrabajo"] == "5"
    assert any("no fija importe" in a for a in n["avisos"])
    np_.guardar(con, "ingenieria", 2026, "teletrabajo_dia", None, "3", FUENTE)
    np_.guardar(con, "ingenieria", 2026, "teletrabajo_mes", None, "12", FUENTE)
    n = nc.calcular(con, b["ana"], "2026-02", {})
    d = _dev(n)["Gastos de teletrabajo (5 días × 3,00 €, con el máximo del mes de 12,00 €)"]
    assert (d["importe_cent"], d["cotiza"], d["tributa"], d["cra"], d["ie"]) == (1200, False, True, "0062", "E")
    n = nc.calcular(con, b["ana"], "2026-02", {"dias_teletrabajo": "2"})       # el socio lo cambia
    assert _dev(n)["Gastos de teletrabajo (2 días × 3,00 €)"]["importe_cent"] == 600
    n = nc.calcular(con, b["ana"], "2026-02", {"dias_teletrabajo": "0"})
    assert not [x for x in n["devengos"] if x["cra"] == "0062"]


def test_recibo_con_lo_que_tributa_como_no_salarial(base, tmp_path):
    from docx import Document

    from cerengest import nominas_documentos as nd

    con, b = base
    nq.guardar_km_estudio(con, "0,30")
    n = nc.calcular(con, b["ana"], "2026-02", {"km": "120"})
    id_op = op.apuntar(con, "nomina", {"fecha": "2026-02-28", "empleado": b["ana"], "mes": "2026-02",
                                       "calculo": json.dumps(n)})
    doc = Document(nd.recibo(con, id_op, tmp_path))
    filas = [[c.text for c in f.cells] for t in doc.tables for f in t.rows]
    i = [f[0] for f in filas].index("2. Percepciones no salariales")
    assert any("Kilometraje que tributa" in f[1] for f in filas[i:])
    assert not any("Kilometraje" in f[1] for f in filas[:i])


# --- Pantallas -------------------------------------------------------------------------------------------------------

def test_pantalla_de_la_nomina_por_cantidades(base, entrar):
    from test_permisos import como

    from cerengest import usuarios as us
    from cerengest.web import crear_app

    con, b = base
    us.crear(con, "david", "David", "socio")
    app = crear_app(con)
    socio = como(app, entrar, "david")
    for dia in range(2, 7):                                       # una semana de 9 h al día; el resto, sin fichar
        jornada.anadir(con, b["persona_ana"], f"2026-03-{dia:02d}", "08:00", "17:00", 0, "prueba")
    for dia in range(9, 32):
        if __import__("datetime").date(2026, 3, dia).weekday() < 5:
            jornada.anadir(con, b["persona_ana"], f"2026-03-{dia:02d}", "08:00", "16:00", 0, "prueba")
    html = socio.get(f"/personal/{b['ana']}/nomina?mes=2026-03").get_data(as_text=True)
    assert "Horas extra compensadas con descanso" in html and "Cambiar un importe a mano" in html
    assert "Usar estas horas como horas extra" in html
    enlace = re.search(r'href="([^"]*horas_extra_h=[^"]*)"', html).group(1).replace("&amp;", "&")
    html = socio.get(enlace).get_data(as_text=True)
    assert "Horas extraordinarias (" in html and "Usar estas horas" not in html
    # el precio del kilómetro del estudio, en Datos del estudio (solo socios)
    token = re.search(r'name="_token" value="([^"]+)"', html).group(1)
    socio.post("/estudio/km-nominas", data={"_token": token, "km_estudio": "0,22"})
    assert nq.km_estudio(con) == 22
    assert "Kilometraje en las nóminas" in socio.get("/estudio?seccion=listas").get_data(as_text=True)
    socio.post("/estudio/km-nominas", data={"_token": token, "km_estudio": ""})
    assert nq.km_estudio(con) is None


# --- Criterio de aceptación -------------------------------------------------------------------------------------------

def test_nomina_de_la_demo_igual_que_a_mano(tmp_path, copia_demo):
    """La delineante de la demo (oficinas de Salamanca, nivel ADM, 38 h, grupo 5, indefinida) en marzo de 2026 con 6 h
    extra, 120 km y 2 medias dietas, con los precios inventados de la demo. Hecho a mano con las tablas:

    - Año del convenio: salario base 1.406,20 × 12 + dos pagas de 1.406,20 + plus de convenio (7,5 % de 1.406,20 × 14,
      123,0425 al mes) × 12 = 21.163,31 €. Hora ordinaria: 21.163,31 ÷ 1.735 h = 12,20 €; con el 75 %: 21,35 €.
    - Devengos: base 1.406,20 + plus 123,04 + horas extra 6 × 21,35 = 128,10 + kilometraje exento 120 × 0,26 = 31,20
      + que tributa 120 × 0,04 = 4,80 + dietas 2 × 20 = 40 (exentas, por debajo de 26,67) = 1.733,34 €.
    - Bases: prorrata de pagas 1.406,20 × 2 ÷ 12 = 234,37; contingencias comunes 1.406,20 + 123,04 + 4,80 + 234,37 =
      1.768,41; AT y desempleo, + 128,10 = 1.896,51.
    - Trabajador: CC 4,70 % 83,12 + desempleo 1,55 % 29,40 + FP 0,10 % 1,90 + MEI 0,15 % 2,65 + horas extra 4,70 %
      6,02 = 123,09. Empresa: CC 23,60 % 417,34 + AT 1,50 % 28,45 + desempleo 5,50 % 104,31 + FOGASA 0,20 % 3,79 +
      FP 0,60 % 11,38 + MEI 0,75 % 13,26 + horas extra 23,60 % 30,23 = 608,76.
    """
    from cerengest.demo import completar_demo_p26

    con, _ = copia_demo(tmp_path)
    id_e = completar_demo_p26(con)
    assert completar_demo_p26(con) == id_e                                # se puede llamar dos veces
    n = nc.calcular(con, id_e, "2026-03", {"horas_extra_h": "6", "km": "120", "dietas_media": "2"})
    assert {d["concepto"]: d["importe_cent"] for d in n["devengos"]} == {
        "Salario base": 140620,
        "Plus de convenio": 12304,
        "Horas extraordinarias (6 h × 21,35 €; salario del convenio 21.163,31 € ÷ 1.735 h al año = 12,20 € + 75 %)":
            12810,
        "Kilometraje exento (120 km × 0,26 €; precio del convenio)": 3120,
        "Kilometraje que tributa (120 km × 0,04 €)": 480,
        "Media dieta en España (2 días × 20,00 €)": 4000}
    assert (n["bruto_cent"], n["tributable_cent"]) == (173334, 166214)
    assert (n["bases"]["prorrata_cent"], n["bases"]["cc_cent"], n["bases"]["at_cent"]) == (23437, 176841, 189651)
    assert {c["concepto"]: c["importe_cent"] for c in n["cuotas_trabajador"]} == {
        "Contingencias comunes": 8312, "Desempleo": 2940, "Formación profesional": 190,
        "Mecanismo de equidad intergeneracional": 265, "Horas extraordinarias": 602}
    assert {c["concepto"]: c["importe_cent"] for c in n["cuotas_empresa"]} == {
        "Contingencias comunes": 41734, "Accidentes de trabajo y enfermedades profesionales": 2845, "Desempleo": 10431,
        "FOGASA": 379, "Formación profesional": 1138, "Mecanismo de equidad intergeneracional": 1326,
        "Horas extraordinarias": 3023}
    assert (n["ss_trabajador_cent"], n["ss_empresa_cent"]) == (12309, 60876)
    assert n["liquido_cent"] == 173334 - 12309 - n["irpf_cent"]
