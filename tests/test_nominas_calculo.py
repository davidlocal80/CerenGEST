"""P13B: tablas de nóminas y cálculo de la nómina del mes, comprobados a mano al céntimo."""

import json
from decimal import Decimal as D

import pytest

from cerengest import irpf_retencion as irpf
from cerengest import nominas_calculo as nc
from cerengest import nominas_tablas as nt
from cerengest import operaciones as op
from cerengest import personal as pers
from cerengest import personas
from cerengest.terceros import DatoInvalido


@pytest.fixture
def base(con):
    op.nuevo_banco(con, "Arquia")
    ana = personas.crear(con, "Ana López")
    id_ana = pers.guardar(con, ana, {"clase": "empleado", "fecha_alta": "2026-01-01", "nif": "12345678Z",
                                      "anio_nacimiento": "1995", "situacion_familiar": "3",
                                      "jornada_horas_semana": "40", "grupo_cotizacion": "1",
                                      "convenio_id": "ingenieria", "nivel": "1"})
    return con, {"ana": id_ana, "persona_ana": ana}


def _precios(con, anio=2026):
    """Precios de prueba del convenio (P26): la hora extra del nivel 1 a 50 € y la media dieta a 25 €."""
    from cerengest import nominas_precios as np_

    np_.guardar(con, "ingenieria", anio, "hora_extra", "1", "50", "prueba, p. 1")
    np_.guardar(con, "ingenieria", anio, "dieta_media", None, "25", "prueba, p. 1")


def _ficha(con, b, **cambios):
    e = dict(pers.obtener(con, b["ana"]))
    datos = {"clase": e["clase"], "fecha_alta": e["fecha_alta"], "fecha_baja": e["fecha_baja"] or "",
             "nif": e["nif"], "anio_nacimiento": str(e["anio_nacimiento"]), "situacion_familiar": "3",
             "jornada_horas_semana": "40", "grupo_cotizacion": "1", "convenio_id": "ingenieria", "nivel": "1",
             "contrato": "1"}
    datos.update(cambios)
    pers.guardar(con, b["persona_ana"], datos, b["ana"])


# --- Tablas -----------------------------------------------------------------------------------------------------------

def test_tablas_cargadas(con):
    assert nt.numero(con, 2026, "tope_max_mes") == D("5101.20")
    assert nt.numero(con, 2026, "cc_empresa") == D("23.60")
    assert {c["id"] for c in nt.convenios(con)} == {"ingenieria", "oficinas_sa", "oficinas_va", "construccion_sa",
                                                     "construccion_va"}
    n1 = nt.nivel(con, "ingenieria", 2026, "1")
    assert (n1["base_mes_cent"], n1["plus_anual_cent"], n1["estado"]) == (186933, 249350, "revisar")
    assert nt.nivel(con, "oficinas_sa", 2026, "TGS")["base_mes_cent"] == 187653
    assert nt.nivel(con, "construccion_va", 2026, "VI")["base_dia_cent"] == 3694
    # lo que no hay, no se inventa
    with pytest.raises(DatoInvalido, match="No hay tabla de 2027"):
        nt.nivel(con, "ingenieria", 2027, "1")
    with pytest.raises(DatoInvalido, match="no lo inventa"):
        nt.valor(con, 2025, "tope_max_mes")
    # volver a cargar no pisa lo cambiado a mano
    nt.guardar_parametro(con, 2026, "at_it", "0.65", "CNAE 71", "vigente")
    assert nt.cargar_referencia(con) == 0
    assert nt.valor(con, 2026, "at_it") == "0.65"


def test_copiar_anio_y_editar(con):
    assert nt.copiar_anio(con, "oficinas_sa", 2026, 2027) == 13
    n = nt.nivel(con, "oficinas_sa", 2027, "ADM")
    assert (n["base_mes_cent"], n["estado"]) == (140620, "revisar")
    nt.guardar_nivel(con, "oficinas_sa", 2027, {"nivel": "ADM", "descripcion": "Administrativo",
                                                 "base_mes_cent": "1.448,39", "estado": "vigente",
                                                 "fuente": "BOP 144/2026, anexo II, 2027"})
    assert nt.nivel(con, "oficinas_sa", 2027, "ADM")["base_mes_cent"] == 144839
    assert nt.copiar_parametros(con, 2026, 2027) > 40
    assert nt.parametros(con, 2027)[0]["estado"] == "revisar"


# --- IRPF -------------------------------------------------------------------------------------------------------------

def _tablas(con):
    return irpf.tablas_desde(lambda c: nt.numero(con, 2026, c), lambda c: nt.valor(con, 2026, c), 2026)


def test_escala(con):
    t = _tablas(con)
    # el ejemplo del propio algoritmo: base 24.000 → 5.365,50
    assert irpf.escala(t, D("24000")) == D("5365.50")
    assert irpf.escala(t, D("5550")) == D("1054.50")


def test_retencion_con_hijos(con):
    """Situación 2, dos hijos (uno menor de 3 años, otro compartido): cuentas del algoritmo a mano."""
    t = _tablas(con)
    d = irpf.Datos(anio=2026, anio_nacimiento=1985, situacion=2, retrib=D("30000"), cotizaciones=D("1950"),
                   descendientes=[irpf.Descendiente(2016, entero=False), irpf.Descendiente(2025)])
    r = irpf.calcular(t, d)
    p = r["pasos"]
    # RNT 28.050; sin reducción del art. 20; base 26.050
    assert (p["RNT"], p["RED20"], p["BASE"]) == (D("28050"), D("0.00"), D("26050"))
    # mínimo: 5.550 + 2.400 × 0,5 + 2.700 + 2.800 = 12.250
    assert p["MINPERFA"] == D("12250.00")
    # cuota1 = 4.225,50 + 5.850 × 0,30 = 5.980,50; cuota2 = 2.365,50 + (12.250 − 12.450 < 0 → 12.250 × 0,19) = 2.327,50
    assert (p["CUOTA1"], p["CUOTA2"], r["cuota"]) == (D("5980.50"), D("2327.50"), D("3653.00"))
    assert r["tipo"] == D("12.17")          # 3.653 / 30.000 = 12,176… truncado


def test_exento_y_minimo_contrato_corto(con):
    t = _tablas(con)
    r = irpf.calcular(t, irpf.Datos(anio=2026, anio_nacimiento=2000, situacion=3, retrib=D("15000"),
                                    cotizaciones=D("975")))
    assert (r["exento"], r["tipo"]) == (True, 0)
    r = irpf.calcular(t, irpf.Datos(anio=2026, anio_nacimiento=2000, situacion=3, retrib=D("16500"),
                                    cotizaciones=D("1072.50"), contrato_menos_anio=True))
    assert r["tipo"] == D("2")              # la cuota queda en 0 por la reducción del art. 20: mínimo del 2 %


# --- Nómina del mes ---------------------------------------------------------------------------------------------------

def test_nomina_enero_ingenieria_nivel_1(base):
    """Hecha a mano: base 1.869,33 + plus 2.493,50 / 12 = 207,79; prorrata de pagas 1.869,33 × 2 / 12 = 311,56."""
    con, b = base
    n = nc.calcular(con, b["ana"], "2026-01")
    assert [(d["concepto"], d["importe_cent"]) for d in n["devengos"]] == [("Salario base", 186933),
                                                                            ("Plus de convenio", 20779)]
    assert n["bruto_cent"] == 207712
    assert n["bases"]["cc_cent"] == n["bases"]["at_cent"] == 238868          # 2.077,12 + 311,56
    assert [c["importe_cent"] for c in n["cuotas_trabajador"]] == [11227, 3702, 239, 358]
    assert n["ss_trabajador_cent"] == 15526
    assert [c["importe_cent"] for c in n["cuotas_empresa"]] == [56373, 3583, 13138, 478, 1433, 1792]
    assert n["ss_empresa_cent"] == 76797
    # IRPF: RETRIB 2.077,12 × 12 + 1.869,33 × 2 = 28.664,10; cotizaciones 155,26 × 12 = 1.863,12
    assert (n["irpf"]["retrib_cent"], n["irpf"]["cotizaciones_cent"]) == (2866410, 186312)
    assert n["irpf"]["tipo"] == "15.87"
    assert n["irpf_cent"] == 32964                                           # 2.077,12 × 15,87 %
    assert n["liquido_cent"] == 207712 - 15526 - 32964
    assert any("a revisar" in a for a in n["avisos"])                       # tablas de 2024 en ultraactividad
    assert {(c["concepto"], c["ie"]): c["importe_cent"] for c in n["cra"]} == {("0001", "I"): 207712,
                                                                                ("0004", "I"): 31156}


def test_paga_extra_y_regularizacion(base):
    con, b = base
    for mes in ("2026-01", "2026-02", "2026-03", "2026-04", "2026-05", "2026-06"):
        n = nc.calcular(con, b["ana"], mes)
        op.apuntar(con, "nomina", {"fecha": f"{mes}-28", "empleado": b["ana"], "mes": mes,
                                   "calculo": json.dumps(n)})
    julio = nc.calcular(con, b["ana"], "2026-07")
    paga = [d for d in julio["devengos"] if d["clase"] == "paga"]
    assert paga[0]["importe_cent"] == 186933                                 # semestre entero
    assert julio["bruto_cent"] == 207712 + 186933
    assert julio["bases"]["cc_cent"] == 238868                               # la paga no entra en la base: la prorrata sí
    assert julio["irpf"]["tipo"] == "15.87" and not julio["irpf"]["regularizado"]
    # en agosto le suben el sueldo con un complemento: el tipo cambia y se regulariza
    _ficha(con, b, complemento_mes="300")
    for mes in ("2026-07",):
        op.apuntar(con, "nomina", {"fecha": f"{mes}-28", "empleado": b["ana"], "mes": mes,
                                   "calculo": json.dumps(julio)})
    agosto = nc.calcular(con, b["ana"], "2026-08")
    assert agosto["irpf"]["regularizado"]
    r = agosto["irpf"]
    pendiente = D(r["retrib_cent"] - r["percibido_cent"])
    esperado = ((D(r["cuota_cent"]) - r["retenido_cent"]) / pendiente * 100).quantize(D("0.01"), rounding="ROUND_DOWN")
    assert D(r["tipo"]) == esperado


def test_alta_a_mitad_de_mes_y_parcial(base):
    con, b = base
    _ficha(con, b, fecha_alta="2026-03-16", jornada_horas_semana="20")
    n = nc.calcular(con, b["ana"], "2026-03")
    assert n["dias"] == 16
    # 1.869,33 × 0,5 × 16 / 30 = 498,488 → 498,49
    assert n["devengos"][0]["importe_cent"] == 49849
    # base mínima del grupo 1: 1.989,30 × 16 / 30 × 0,5 = 530,48
    assert n["bases"]["minima_cent"] == 53048


def test_smi_y_por_debajo_de_la_minima(base):
    con, b = base
    _ficha(con, b, nivel="8", grupo_cotizacion="7")
    n = nc.calcular(con, b["ana"], "2026-01")
    conceptos = {d["concepto"]: d["importe_cent"] for d in n["devengos"]}
    # anual del nivel 8: 926,21 × 14 + 2.493,50 = 15.460,44; SMI 1.221 × 14 = 17.094 → 1.633,56 / 14 = 116,68 por paga
    assert conceptos["Complemento hasta el salario mínimo"] == 11668
    assert any("salario mínimo" in a for a in n["avisos"])


def test_prorrata_y_horas_extra(base):
    con, b = base
    _ficha(con, b, prorrata_pagas="1")
    _precios(con)
    n = nc.calcular(con, b["ana"], "2026-02", {"horas_extra_h": "2", "dietas_media": "2"})
    conceptos = {d["concepto"]: d["importe_cent"] for d in n["devengos"]}
    assert conceptos["Prorrata de las pagas extra"] == 31156
    assert n["bases"]["cc_cent"] == 238868                                   # sin horas extra
    assert n["bases"]["at_cent"] == 248868                                   # con ellas
    he = [c for c in n["cuotas_trabajador"] if c["concepto"] == "Horas extraordinarias"]
    assert he[0]["importe_cent"] == 470                                      # 100 × 4,70 %
    assert n["tributable_cent"] == n["bruto_cent"] - 5000                    # las dietas no tributan
    assert {(c["concepto"], c["ie"]) for c in n["cra"]} >= {("0002", "I"), ("0045", "E"), ("0004", "I")}


def test_faltan_datos(base):
    con, b = base
    _ficha(con, b, nivel="")
    with pytest.raises(DatoInvalido, match="convenio y el nivel"):
        nc.calcular(con, b["ana"], "2026-01")
    _ficha(con, b)
    with pytest.raises(DatoInvalido, match="No hay tabla de 2027"):
        nc.calcular(con, b["ana"], "2027-01")


def test_becaria_no_remunerada(con):
    lucia = personas.crear(con, "Lucía Prácticas")
    id_l = pers.guardar(con, lucia, {"clase": "becario", "fecha_alta": "2026-10-01", "fecha_baja": "2026-12-31"})
    with pytest.raises(DatoInvalido, match="días de prácticas"):
        nc.calcular(con, id_l, "2026-10")
    pers.guardar_dias(con, id_l, "2026-10", "20")
    n = nc.calcular(con, id_l, "2026-10")
    # 2,88 × 20 = 57,60 con el 95 % de reducción → 2,88; AT 0,35 × 20 = 7,00
    assert [c["importe_cent"] for c in n["cuotas_empresa"]] == [288, 700]
    assert (n["bruto_cent"], n["irpf_cent"]) == (0, 0)


def test_datos_145(base):
    con, b = base
    pers.guardar_145(con, b["ana"], {"fecha_145": "2026-01-10", "desc_anio_1": "2016", "desc_mitad_1": "1",
                                     "desc_anio_2": "2025", "asc_anio_1": "1950", "asc_conv_1": "2"})
    d = nc.datos_145(pers.obtener(con, b["ana"]))
    assert [x["entero"] for x in d["descendientes"]] == [False, True]
    assert d["ascendientes"][0]["convivencia"] == 2
    n = nc.calcular(con, b["ana"], "2026-01")
    # 5.550 + 2.400 × 0,5 + 2.700 + 2.800 (menor de 3) + (1.150 + 1.400) / 2 (ascendiente de 76 años, con dos)
    assert n["irpf"]["pasos"]["MINPERFA"] == "13525.00"


# --- Recibo y CRA -----------------------------------------------------------------------------------------------------

def test_recibo_y_cra(base, tmp_path):
    from datetime import datetime

    from docx import Document

    from cerengest import nominas_documentos as nd

    con, b = base
    _ficha(con, b, nss="281234567840")
    _precios(con)
    n = nc.calcular(con, b["ana"], "2026-02", {"horas_extra_h": "2", "dietas_media": "2"})
    id_op = op.apuntar(con, "nomina", {"fecha": "2026-02-28", "empleado": b["ana"], "mes": "2026-02",
                                       "calculo": json.dumps(n)})
    guardada = pers.nominas(con, b["ana"])[0]
    assert (guardada["bruto_cent"], guardada["irpf_cent"], guardada["tributable_cent"]) == (
        n["bruto_cent"], n["irpf_cent"], n["bruto_cent"] - 5000)
    doc = Document(nd.recibo(con, id_op, tmp_path))
    texto = "\n".join(c.text for t in doc.tables for f in t.rows for c in f.cells)
    assert "TOTAL DEVENGADO" in texto and "Horas extraordinarias (2 h × 50,00 €" in texto and "Media dieta en España (2 días × 25,00 €)" in texto
    assert nc.cent(D(0)) == 0
    with pytest.raises(DatoInvalido, match="cuenta de cotización"):
        nd.cra(con, "2026-02", tmp_path)
    nt.guardar_parametro(con, 0, "ccc", "37 1234567 89", None, "vigente")
    nt.guardar_parametro(con, 0, "autorizacion_red", "12345", None, "vigente")
    ruta = nd.cra(con, "2026-02", tmp_path, ahora=datetime(2026, 3, 5, 9, 30))
    lineas = ruta.read_bytes().decode("ascii").split("\r\n")[:-1]
    assert all(len(x) == 70 for x in lineas)
    assert lineas[0][:8] == "ETICRA12" and lineas[0][13:21] == "00012345" and lineas[0][29:41] == "202603050930"
    assert lineas[0][49:52] == "CRA"
    assert lineas[1][:24] == "DDE0111" + "37123456789" + "202602"
    assert lineas[2][:15] == "TRB281234567840"
    cre = {x[3:8]: int(x[8:17]) for x in lineas[3:]}
    assert cre == {"0001I": 207712, "0002I": 10000, "0004I": 31156, "0045E": 5000}


def test_meses_sin_nomina_en_cerengest(base):
    """Alta en enero pero la primera nómina calculada es la de noviembre: la retención cuenta el año entero."""
    con, b = base
    enero = nc.calcular(con, b["ana"], "2026-01")
    noviembre = nc.calcular(con, b["ana"], "2026-11")
    assert noviembre["irpf"]["retrib_cent"] == enero["irpf"]["retrib_cent"] == 2866410
    assert noviembre["irpf"]["tipo"] == "15.87"
    assert any("Faltan en CerenGEST las nóminas de 10 mes(es)" in a for a in noviembre["avisos"])


def test_190_con_los_datos_del_145(base):
    from cerengest import modelos as md

    con, b = base
    _ficha(con, b, situacion_familiar="2", cp="37001", nombre_fiscal="LOPEZ GARCIA ANA")
    pers.guardar_145(con, b["ana"], {"fecha_145": "2026-01-10", "nif_conyuge": "00000000T", "discapacidad": "1",
                                     "movilidad": "1", "desc_anio_1": "2010", "desc_disc_1": "2",
                                     "desc_anio_2": "2025", "desc_mitad_2": "1", "asc_anio_1": "1948",
                                     "asc_conv_1": "2", "anualidades": "1200"})
    _precios(con)
    n = nc.calcular(con, b["ana"], "2026-01", {"dietas_media": "2"})
    op.apuntar(con, "nomina", {"fecha": "2026-01-31", "empleado": b["ana"], "mes": "2026-01", "calculo": json.dumps(n)})
    b190 = md.borrador(con, "190", 2026, "0A")
    (r,) = b190.registros
    assert r["percepcion"] == n["bruto_cent"] - 5000                   # las dietas exentas no van en la clave A
    assert any("clave L.01" in c["texto"] for c in b190.comprobaciones)
    linea = md.MODELOS["190"]["fichero"]({**b190.__dict__, "opciones": {"numero": "1900000000001"}})
    reg2 = linea.split("\r\n")[1]
    assert len(reg2) == 500
    assert reg2[156] == "2" and reg2[157:166] == "00000000T"         # situación 2 y NIF del cónyuge (158-166)
    assert reg2[166] == "1" and reg2[169] == "1"                      # discapacidad (167) y movilidad (170)
    assert reg2[209:222] == "0000000120000"                           # anualidades (210-222)
    # hijos: uno menor de 3 años (compartido) y otro de 16 con discapacidad y movilidad reducida, por entero
    assert reg2[222:228] == "10" + "01" + "01"                        # 223-228
    assert reg2[228:240] == "01" "01" "01" "01" "00" "00"             # 229-240
    assert reg2[240:244] == "0010"                                    # ascendiente de 78 años, compartido (241-244)
    assert reg2[250:253] == "120"                                     # el mayor por entero, el pequeño por mitad
    assert reg2[253] == "0"


# --- Pantallas --------------------------------------------------------------------------------------------------------

def test_pantallas_de_nominas(base, entrar, tmp_path):
    import re

    from test_permisos import como

    from cerengest import usuarios as us
    from cerengest.web import crear_app

    con, b = base
    us.crear(con, "david", "David", "socio")
    us.crear(con, "ana", "Ana", "empleado")
    app = crear_app(con, carpeta_exportaciones=tmp_path / "exp", carpeta_personal=tmp_path / "personal")
    socio = como(app, entrar, "david")
    html = socio.get("/personal/tablas?convenio=oficinas_sa").get_data(as_text=True)
    assert "Tablas de nóminas" in html and "1.876,53" in html and "tope_max_mes" in html
    token = re.search(r'name="_token" value="([^"]+)"', html).group(1)
    # la ficha: convenio y nivel en un desplegable
    ficha = socio.get(f"/personal/{b['ana']}").get_data(as_text=True)
    assert 'value="ingenieria|1" selected' in ficha and "Datos para la retención (modelo 145)" in ficha
    # el cálculo se ve con GET y no escribe nada
    _precios(con)
    calc = socio.get(f"/personal/{b['ana']}/nomina?mes=2026-01&horas_extra_h=1")
    assert calc.status_code == 200 and "Apuntar esta nómina" in calc.get_data(as_text=True)
    assert pers.nominas(con, b["ana"]) == []
    socio.post(f"/personal/{b['ana']}/nomina", data={"_token": token, "mes": "2026-01", "horas_extra_h": "1"})
    (n,) = pers.nominas(con, b["ana"])
    assert n["calculo"]["entradas"] == {"horas_extra_h": "1"}
    socio.post(f"/personal/{b['ana']}", data={"_token": token, "accion": "recibo", "nomina": n["id"]})
    assert list((tmp_path / "exp").glob("recibo_salarios_*.docx"))
    # datos fijos y fichero CRA
    socio.post("/personal/tablas", data={"_token": token, "accion": "fijos", "ccc": "37123456789",
                                         "autorizacion_red": "12345"})
    _ficha(con, b, nss="281234567840")
    socio.post("/personal", data={"_token": token, "accion": "cra", "mes": "2026-01"})
    assert list((tmp_path / "exp").glob("*.CRA"))
    # editar un nivel desde la pantalla
    socio.post("/personal/tablas", data={"_token": token, "accion": "nivel", "convenio": "oficinas_sa",
                                         "anio": "2026", "nivel": "ADM", "base_mes_cent": "1.406,20",
                                         "estado": "vigente", "fuente": "BOP 144/2026"})
    assert nt.nivel(con, "oficinas_sa", 2026, "ADM")["fuente"] == "BOP 144/2026"
    assert nt.nivel(con, "oficinas_sa", 2026, "ADM")["grupo_cotizacion"] == 5          # no venía: se queda
    socio.post("/personal/tablas", data={"_token": token, "accion": "nivel", "convenio": "oficinas_sa",
                                         "anio": "2026", "nivel": "ADM", "base_mes_cent": "1.406,20",
                                         "estado": "vigente", "grupo_cotizacion": "7", "categorias": "Administrativo"})
    assert nt.nivel(con, "oficinas_sa", 2026, "ADM")["grupo_cotizacion"] == 7
    tablas = socio.get("/personal/tablas?convenio=oficinas_sa&anio=2026").get_data(as_text=True)
    assert 'value="Administrativo"' in tablas and 'placeholder="Personal titulado de grado superior"' in tablas
    # una empleada no entra en nada de esto
    empleada = como(app, entrar, "ana")
    assert empleada.get("/personal/tablas").status_code == 403
    assert empleada.get(f"/personal/{b['ana']}/nomina?mes=2026-02").status_code == 403


# --- Repaso de noviembre: salario del convenio propuesto, desplegables y salario pactado ---------------------------------

def test_salario_del_convenio_al_centimo(con):
    """Ingeniería, nivel 1 (2026): 1.869,33 × 12 + 2.493,50 de plus + 2 pagas de 1.869,33 = 28.664,12."""
    p = nc.salario_convenio(con, "ingenieria", "1", 2026)
    assert (p["anual_cent"], p["pagas"], p["grupo"]) == (2866412, 2, 1)
    assert "Arquitecto" in p["categorias"] and p["revisar"]
    # Oficinas de Salamanca, titulado superior: 1.876,53 × 14 + plus del 7,5 % de eso = 28.241,78; a 19 h, la mitad
    sa = nc.salario_convenio(con, "oficinas_sa", "TGS", 2026)
    assert (sa["anual_cent"], sa["horas_convenio"], sa["grupo"]) == (2824178, D(38), 1)
    assert nc.salario_convenio(con, "oficinas_sa", "TGS", 2026, horas=19)["anual_cent"] == 1412089
    # Valladolid: sale el salario; sin categorías ni grupo propuestos (solo «Nivel 0…»)
    va = nc.salario_convenio(con, "oficinas_va", "0", 2026)
    assert va["anual_cent"] > 0 and (va["categorias"], va["grupo"]) == ([], None)


def test_categorias_de_cada_nivel(con):
    assert nt.categorias_de(nt.nivel(con, "construccion_va", 2026, "VI")) == ["Oficial administrativo de 1.ª",
                                                                              "Delineante de 1.ª"]
    assert nt.categorias_de(nt.nivel(con, "oficinas_sa", 2026, "OFI")) == ["Oficial (subalternos y oficios varios)"]
    # las escritas en la tabla mandan sobre la descripción
    nt.guardar_nivel(con, "oficinas_va", 2026, {**dict(nt.nivel(con, "oficinas_va", 2026, "0")),
                                                 "base_mes_cent": "2.444,26", "categorias": "Arquitecto; Ingeniero ;",
                                                 "grupo_cotizacion": "1"})
    n0 = nt.nivel(con, "oficinas_va", 2026, "0")
    assert (nt.categorias_de(n0), n0["grupo_cotizacion"]) == (["Arquitecto", "Ingeniero"], 1)
    # copiar el año lleva el grupo y las categorías
    nt.copiar_anio(con, "oficinas_va", 2026, 2027)
    assert nt.nivel(con, "oficinas_va", 2027, "0")["categorias"] == "Arquitecto; Ingeniero"
    with pytest.raises(DatoInvalido, match="del 1 al 11"):
        nt.leer_grupo("12")


def test_la_ficha_propone_categoria_y_grupo_del_nivel(base):
    con, b = base
    _ficha(con, b, grupo_cotizacion="", nivel="5")
    e = pers.obtener(con, b["ana"])
    assert (e["grupo_cotizacion"], e["categoria"]) == (5, "Delineante")
    # lo elegido a mano se respeta, y «Otra…» guarda lo escrito
    _ficha(con, b, nivel="5", grupo_cotizacion="4", categoria_lista=pers.OTRA_CATEGORIA,
           categoria_otra="Delineante BIM")
    e = pers.obtener(con, b["ana"])
    assert (e["grupo_cotizacion"], e["categoria"]) == (4, "Delineante BIM")


def test_salario_pactado_mayor_menor_e_igual(base):
    con, b = base
    # menor que el convenio: no se guarda
    with pytest.raises(DatoInvalido, match="no puede ser menor") as error:
        _ficha(con, b, salario_anual="28.000")
    assert error.value.campo == "salario_anual"
    assert pers.obtener(con, b["ana"])["salario_anual_cent"] is None
    # igual: no hay mejora
    _ficha(con, b, salario_anual="28.664,12")
    n = nc.calcular(con, b["ana"], "2026-01")
    assert "Mejora voluntaria sobre convenio" not in {d["concepto"] for d in n["devengos"]}
    # mayor: la diferencia, en doce meses → (30.000 − 28.664,12) / 12 = 111,32 al mes
    _ficha(con, b, salario_anual="30000")
    n = nc.calcular(con, b["ana"], "2026-01")
    assert {d["concepto"]: d["importe_cent"] for d in n["devengos"]}["Mejora voluntaria sobre convenio"] == 11132
    assert n["bruto_cent"] == 207712 + 11132
    # con un complemento fijo, el complemento cuenta dentro del pactado: (30.000 − 28.664,12 − 600) / 12 = 61,32
    _ficha(con, b, salario_anual="30000", complemento_mes="50")
    conceptos = {d["concepto"]: d["importe_cent"] for d in nc.calcular(con, b["ana"], "2026-01")["devengos"]}
    assert (conceptos["Complemento personal"], conceptos["Mejora voluntaria sobre convenio"]) == (5000, 6132)
    # si la tabla sube y el convenio pasa del pactado, se paga el convenio y se avisa
    con.execute("UPDATE empleados SET salario_anual_cent = 2800000, complemento_mes_cent = NULL WHERE id = ?",
                (b["ana"],))
    n = nc.calcular(con, b["ana"], "2026-01")
    assert n["bruto_cent"] == 207712 and any("menor que lo que paga el convenio" in a for a in n["avisos"])


def test_las_nominas_del_anio_suman_lo_propuesto(base):
    """Doce nóminas (con sus dos pagas) suman lo que propone la ficha, salvo el redondeo mensual del plus."""
    con, b = base
    _ficha(con, b, salario_anual="31.000")
    total = sum(nc.calcular(con, b["ana"], f"2026-{m:02d}")["bruto_cent"] for m in range(1, 13))
    assert abs(total - 3100000) <= 12


def test_migracion_m77_propone_grupos_sin_pisar(tmp_path, monkeypatch):
    from cerengest import entidad, esquema

    monkeypatch.setattr(esquema, "VERSION_ACTUAL", 76)
    c, _ = entidad.crear_entidad(tmp_path, "m77", "M77", "comunidad_bienes")
    assert c.execute("SELECT count(*) FROM convenio_tablas").fetchone()[0] > 50
    monkeypatch.setattr(esquema, "VERSION_ACTUAL", len(esquema.MIGRACIONES))
    assert esquema.migrar(c) >= 77
    assert nt.nivel(c, "oficinas_sa", 2026, "AUX")["grupo_cotizacion"] == 7
    assert nt.nivel(c, "oficinas_va", 2026, "0")["grupo_cotizacion"] is None
    c.execute("UPDATE convenio_tablas SET grupo_cotizacion = 4 WHERE id = 'ingenieria:2024:1'")
    nt.proponer_grupos(c)
    assert nt.nivel(c, "ingenieria", 2024, "1")["grupo_cotizacion"] == 4
    c.close()


def test_pantalla_de_la_ficha_con_desplegables(base, entrar):
    import re

    from test_permisos import como

    from cerengest import usuarios as us
    from cerengest.web import crear_app

    con, b = base
    us.crear(con, "david", "David", "socio")
    socio = como(crear_app(con), entrar, "david")
    html = socio.get(f"/personal/{b['ana']}").get_data(as_text=True)
    assert "Según el convenio (tabla de 2026, a revisar): 28.664,12 € al año con 40 h a la semana" in html
    assert 'data-escalable="2866412"' in html and 'data-categorias="Ingeniero;Arquitecto;' in html
    assert '<option value="1" selected>1 · Ingenieros y licenciados' in html
    assert 'placeholder="28.664,12 € (convenio)"' in html and "personal_ficha.js" in html
    assert "<script>" not in html
    token = re.search(r'name="_token" value="([^"]+)"', html).group(1)
    datos = {"_token": token, "accion": "ficha", "clase": "empleado", "fecha_alta": "2026-01-01",
             "anio_nacimiento": "1995", "situacion_familiar": "3", "contrato": "1", "convenio_nivel": "ingenieria|1",
             "categoria_lista": "Arquitecto", "grupo_cotizacion": "1", "jornada_horas_semana": "40",
             "salario_anual": "30.000"}
    socio.post(f"/personal/{b['ana']}", data=datos)
    html = socio.get(f"/personal/{b['ana']}").get_data(as_text=True)
    assert "Mejora sobre el convenio: 111,32 € al mes" in html and "<option selected>Arquitecto</option>" in html
    # por debajo del convenio: dice por qué y no se guarda
    socio.post(f"/personal/{b['ana']}", data={**datos, "salario_anual": "20.000"})
    assert "no puede ser menor que el del convenio" in socio.get(f"/personal/{b['ana']}").get_data(as_text=True)
    assert pers.obtener(con, b["ana"])["salario_anual_cent"] == 3000000
