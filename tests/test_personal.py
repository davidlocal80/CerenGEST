"""P13: personal, nóminas apuntadas, registro de jornada y protección de datos."""

import json
import re
from datetime import date, datetime

import openpyxl
import pytest

from cerengest import entidad
from cerengest import informes_contables as inf
from cerengest import jornada
from cerengest import modelos as md
from cerengest import operaciones as op
from cerengest import personal as pers
from cerengest import personas
from cerengest import proteccion_datos as rgpd
from cerengest import terceros as ter
from cerengest import usuarios as us
from cerengest.contabilidad import Linea, registrar_asiento
from cerengest.terceros import DatoInvalido


@pytest.fixture
def base(con):
    op.nuevo_banco(con, "Arquia")
    us.crear(con, "david", "David", "socio")
    us.crear(con, "ana", "Ana", "empleado")
    ana = personas.crear(con, "Ana López", usuario_id="ana")
    becaria = personas.crear(con, "Lucía Prácticas")
    id_ana = pers.guardar(con, ana, {"clase": "empleado", "fecha_alta": "2026-01-01", "nif": "12345678Z",
                                      "nombre_fiscal": "LOPEZ GARCIA ANA", "anio_nacimiento": "1995", "cp": "37001",
                                      "situacion_familiar": "3", "jornada_horas_semana": "40"})
    id_lucia = pers.guardar(con, becaria, {"clase": "becario", "fecha_alta": "2026-10-01", "fecha_baja": "2026-12-31"})
    return con, {"ana": id_ana, "lucia": id_lucia, "persona_ana": ana}


def _nomina(con, empleado, mes="2026-03", **extra):
    datos = {"fecha": f"{mes}-28", "empleado": empleado, "mes": mes, "bruto": "2000", "ss_trabajador": "130",
             "irpf": "240", "ss_empresa": "640"}
    datos.update(extra)
    return op.apuntar(con, "nomina", datos)


# --- Fichas y becarios ------------------------------------------------------------------------------------------------

def test_fichas(base):
    con, b = base
    e = pers.obtener(con, b["ana"])
    assert (e["nombre"], e["nif"], e["convenio"]) == ("Ana López", "12345678Z", pers.CONVENIO)
    with pytest.raises(DatoInvalido, match="ya tiene ficha"):
        pers.guardar(con, b["persona_ana"], {"fecha_alta": "2026-01-01"})
    with pytest.raises(DatoInvalido, match="NIF"):
        pers.guardar(con, b["persona_ana"], {"fecha_alta": "2026-01-01", "nif": "12345678A"}, b["ana"])
    with pytest.raises(DatoInvalido, match="anterior al alta"):
        pers.guardar(con, b["persona_ana"], {"fecha_alta": "2026-05-01", "fecha_baja": "2026-04-01"}, b["ana"])


def test_dias_de_practicas(base):
    con, b = base
    pers.guardar_dias(con, b["lucia"], "2026-11", "18")
    with pytest.raises(DatoInvalido, match="becarios"):
        pers.guardar_dias(con, b["ana"], "2026-11", "3")
    assert [(x["empleado"]["nombre"], x["dias"]) for x in pers.dias_del_mes(con, "2026-11")] == [("Lucía Prácticas", 18)]
    assert pers.dias_del_mes(con, "2027-01") == []                   # ya de baja


def test_carpeta_de_personal(base, tmp_path):
    con, b = base
    relativa = pers.guardar_contrato(con, b["lucia"], tmp_path / "personal", "convenio.pdf", b"%PDF")
    assert (tmp_path / "personal" / relativa).read_bytes() == b"%PDF"
    with pytest.raises(DatoInvalido, match="PDF"):
        pers.guardar_contrato(con, b["lucia"], tmp_path / "personal", "virus.exe", b"x")


# --- Nóminas ----------------------------------------------------------------------------------------------------------

def test_nomina_asiento_111_190_y_balance(base):
    con, b = base
    id_n = _nomina(con, b["ana"])
    a = con.execute("SELECT asiento_id FROM operaciones WHERE id = ?", (id_n,)).fetchone()[0]
    lineas = {f["cuenta"]: f["s"] for f in con.execute(
        "SELECT cuenta, SUM(debe_cent - haber_cent) AS s FROM apuntes WHERE asiento_id = ? GROUP BY cuenta", (a,))}
    assert lineas == {"640": 200000, "642": 64000, "476": -77000, "4751": -24000, "465": -163000}
    with pytest.raises(DatoInvalido, match="ya está apuntada"):
        _nomina(con, b["ana"])
    with pytest.raises(DatoInvalido, match="no estaba de alta"):
        _nomina(con, b["lucia"], "2026-03")
    c111 = md.borrador(con, "111", 2026, "1T").casillas
    assert (c111["01"], c111["02"], c111["03"]) == (1, 200000, 24000)
    assert (c111["07"], c111["08"], c111["09"]) == (0, 0, 0) and c111["28"] == 24000
    b190 = md.borrador(con, "190", 2026, "0A")
    (r,) = b190.registros
    assert (r["clave"], r["subclave"], r["percepcion"], r["retencion"], r["gastos"]) == ("A", "  ", 200000, 24000, 13000)
    linea = md.modelos.MODELOS["190"]["fichero"]({**b190.__dict__, "opciones": {"numero": "1900000000001"}}) \
        if hasattr(md, "modelos") else md.MODELOS["190"]["fichero"]({**b190.__dict__, "opciones": {"numero": "1900000000001"}})
    reg2 = linea.split("\r\n")[1]
    assert len(reg2) == 500
    assert reg2[77] == "A" and reg2[78:80] == "  "                    # clave y subclave (posiciones 78 y 79-80)
    assert reg2[152:156] == "1995" and reg2[156] == "3"               # año de nacimiento (153-156) y situación (157)
    assert reg2[167] == "1"                                           # contrato o relación (168)
    assert reg2[183:196] == "0000000013000"                           # gastos deducibles (184-196)
    # pagos y balance
    op.apuntar(con, "pago_nomina", {"fecha": "2026-03-31", "nomina": id_n, "banco": "banco_arquia"})
    op.apuntar(con, "pago_seguridad_social", {"fecha": "2026-04-30", "mes": "2026-03", "banco": "banco_arquia"})
    assert op.pendientes(con, "nomina") == []
    assert con.execute("SELECT SUM(debe_cent - haber_cent) FROM apuntes WHERE cuenta = '476'").fetchone()[0] == 0
    assert inf.balance(con, "2026-12-31")["diferencia"] == 0


def test_coste_real_desde_las_nominas(base):
    con, b = base
    for mes in ("2026-01", "2026-02", "2026-03"):
        _nomina(con, b["ana"], mes)
    c = pers.coste_real(con, b["ana"], 2026)
    assert c == {"meses": 3, "total": 3 * 264000, "anual": 12 * 264000}
    assert pers.aplicar_coste_real(con, b["ana"], 2026) == 12 * 264000
    fila = con.execute("SELECT * FROM personas_coste WHERE persona_id = ? AND anio = 2026", (b["persona_ana"],)).fetchone()
    assert fila["coste_anual_cent"] == 12 * 264000 and fila["jornada_h"] == 40 * 46
    with pytest.raises(DatoInvalido, match="no tiene nóminas"):
        pers.aplicar_coste_real(con, b["lucia"], 2026)


# --- Registro de jornada (con las horas, por persona del estudio) ---------------------------------------------------

def test_quien_ficha(base):
    con, b = base
    p = con.execute("SELECT ficha_jornada, ficha_hasta FROM personas_equipo WHERE id = ?", (b["persona_ana"],)).fetchone()
    assert tuple(p) == (1, None)                                       # los empleados fichan de partida
    assert jornada.persona_que_ficha(con, "ana")["id"] == b["persona_ana"]
    assert jornada.persona_que_ficha(con, "david") is None             # los socios no fichan
    assert jornada.persona_que_ficha(con, None) is None
    pers.guardar(con, b["persona_ana"], {"fecha_alta": "2026-01-01", "fecha_baja": "2026-06-30"}, b["ana"])
    assert jornada.persona_que_ficha(con, "ana", date(2026, 11, 18)) is None      # de baja
    lucia = con.execute("SELECT persona_id FROM empleados WHERE id = ?", (b["lucia"],)).fetchone()[0]
    assert con.execute("SELECT ficha_jornada FROM personas_equipo WHERE id = ?", (lucia,)).fetchone()[0] == 0
    pers.guardar(con, lucia, {"clase": "becario", "fecha_alta": "2026-10-01", "_ficha_en_formulario": "1",
                              "ficha_jornada": "1"}, b["lucia"])
    assert con.execute("SELECT ficha_jornada FROM personas_equipo WHERE id = ?", (lucia,)).fetchone()[0] == 1


def test_fichar_corregir_y_no_borrar(base):
    con, b = base
    ana = b["persona_ana"]
    assert jornada.fichar(con, ana, datetime(2026, 11, 16, 8, 58))[0] == "entrada"
    assert jornada.hoy(con, ana, date(2026, 11, 16))["desde"] == "08:58"
    que, _ = jornada.fichar(con, ana, datetime(2026, 11, 16, 17, 5))
    assert que == "salida"
    (j,) = jornada.vigentes(con, ana)
    assert (j["entrada"], j["salida"], jornada.minutos(j)) == ("08:58", "17:05", 487)
    id_c = jornada.corregir(con, j["id"], "09:00", "17:00", "30", "Olvidó la pausa de la comida")
    (j2,) = jornada.vigentes(con, ana)
    assert j2["id"] == id_c and jornada.minutos(j2) == 450
    assert [x["salida"] for x in jornada.historial(con, id_c)] == [None, "17:05", "17:00"]
    with pytest.raises(DatoInvalido, match="ya está corregido"):
        jornada.corregir(con, j["id"], "09:00", "17:00", "0", "otra vez")
    with pytest.raises(Exception, match="no se borra"):
        con.execute("DELETE FROM jornadas WHERE id = ?", (id_c,))
    with pytest.raises(Exception, match="no se modifica"):
        con.execute("UPDATE jornadas SET salida = '20:00' WHERE id = ?", (id_c,))
    with pytest.raises(DatoInvalido, match="por qué"):
        jornada.anadir(con, ana, "2026-11-17", "09:00", "17:00", "0", "")
    jornada.anadir(con, ana, "2026-11-17", "09:00", "14:00", "0", "Se le olvidó fichar")
    assert len(jornada.vigentes(con, ana)) == 2


def test_informe_del_mes_y_exportacion(base, tmp_path):
    con, b = base
    ana = b["persona_ana"]
    jornada.anadir(con, ana, "2026-11-17", "09:00", "13:00", "0", "prueba")
    actividad = con.execute("SELECT codigo FROM actividades LIMIT 1").fetchone()[0]
    con.execute("INSERT INTO partes_horas (id, fecha, persona_id, actividad, tipo, horas, creado)"
                " VALUES ('p1', '2026-11-17', ?, ?, 'GESTION', 6, 'x')", (ana, actividad))
    r = jornada.informe_mes(con, ana, "2026-11")
    assert r["minutos"] == 240 and r["partes_min"] == 360 and r["aviso"]
    docx, xlsx = jornada.exportar_mes(con, ana, "2026-11", tmp_path)
    assert docx.exists() and docx.suffix == ".docx"
    filas = list(openpyxl.load_workbook(xlsx).active.iter_rows(min_row=2, values_only=True))
    assert filas[0][:5] == ("2026-11-17", "09:00", "13:00", 0, 240)


def test_jornada_va_con_las_horas_no_con_el_personal(con):
    from cerengest import sync_mapa as mapa

    assert mapa.sitio("jornadas").modulo == "horas" and mapa.sitio("empleados").modulo == "personal"


def test_migracion_m51_pasa_los_fichajes_a_la_persona(tmp_path, monkeypatch):
    from cerengest import esquema

    monkeypatch.setattr(esquema, "VERSION_ACTUAL", 50)
    con2, _ = entidad.crear_entidad(tmp_path, "m51", "M51", "comunidad_bienes")
    persona = personas.crear(con2, "Empleado de antes")
    con2.execute("INSERT INTO empleados (id, persona_id, clase, fecha_alta, creado, modificado)"
                 " VALUES ('e1', ?, 'empleado', '2026-01-01', 'x', 'x')", (persona,))
    con2.execute("INSERT INTO jornadas (id, empleado_id, fecha, entrada, creado) VALUES ('j1', 'e1', '2026-11-16', '09:00', 'a')")
    con2.execute("INSERT INTO jornadas (id, empleado_id, fecha, entrada, salida, sustituye_a, motivo, creado)"
                 " VALUES ('j2', 'e1', '2026-11-16', '09:00', '17:00', 'j1', 'salida', 'b')")
    monkeypatch.setattr(esquema, "VERSION_ACTUAL", len(esquema.MIGRACIONES))
    esquema.migrar(con2)
    assert [tuple(f) for f in con2.execute("SELECT id, persona_id, salida FROM jornadas ORDER BY creado")] == [
        ("j1", persona, None), ("j2", persona, "17:00")]
    assert con2.execute("SELECT ficha_jornada FROM personas_equipo WHERE id = ?", (persona,)).fetchone()[0] == 1
    with pytest.raises(Exception, match="no se borra"):
        con2.execute("DELETE FROM jornadas")
    con2.close()


# --- Protección de datos ----------------------------------------------------------------------------------------------

def test_plazos_y_lo_pasado_de_plazo(base):
    con, b = base
    assert rgpd.plazos(con) == {"contabilidad": 6, "obra": 12, "presupuestos": 2, "personal": 4}   # obra: 10 + 2
    rgpd.guardar_plazos(con, {"obra": "15", "personal": ""})
    assert rgpd.plazos(con)["obra"] == 15
    with pytest.raises(DatoInvalido, match="años"):
        rgpd.guardar_plazos(con, {"obra": "cien"})
    registrar_asiento(con, "2018-05-01", "Viejo", [Linea("5721", debe_cent=100), Linea("100", haber_cent=100)])
    pers.guardar(con, b["persona_ana"], {"fecha_alta": "2015-01-01", "fecha_baja": "2020-01-31"}, b["ana"])
    pasados = rgpd.pasados_de_plazo(con, date(2026, 11, 18))
    assert [x["texto"][:13] for x in pasados["contabilidad"]] == ["Ejercicio 201"]
    assert len(pasados["personal"]) == 1


def test_anonimizar_y_derecho_de_acceso(base, tmp_path):
    con, b = base
    con_facturas = ter.crear_tercero(con, nombre="Cliente con facturas", nif="11111111H", email="a@b.es", es_cliente=1)
    op.apuntar(con, "factura_emitida", {"fecha": "2026-02-01", "numero": "F26_001", "tercero": con_facturas,
                                        "base": "100", "iva_pct": "21"})
    with pytest.raises(DatoInvalido, match="la ley obliga a conservarlos"):
        rgpd.anonimizar(con, con_facturas)
    rgpd.anotar_consentimiento(con, con_facturas, "2026-02-01", "hoja_encargo", "hoja.pdf")
    destino = rgpd.exportar_persona(con, con_facturas, tmp_path)
    hojas = openpyxl.load_workbook(destino).sheetnames
    assert hojas == ["Ficha", "Expedientes", "Documentos", "Facturas y operaciones", "Consentimientos"]
    solo_presupuesto = ter.crear_tercero(con, nombre="Pidió presupuesto", nif="22222222J", telefono="600", es_cliente=1)
    rgpd.anonimizar(con, solo_presupuesto, date(2026, 11, 18))
    t = con.execute("SELECT * FROM terceros WHERE id = ?", (solo_presupuesto,)).fetchone()
    assert (t["nombre"], t["nif"], t["telefono"], t["anonimizado"]) == ("Anonimizado el 18/11/2026", None, None,
                                                                        "2026-11-18")
    with pytest.raises(DatoInvalido, match="Ya está"):
        rgpd.anonimizar(con, solo_presupuesto)


def test_clausula_y_registro_de_actividades(base, tmp_path):
    con, b = base
    from cerengest import documentos as docs

    docs.guardar_datos_estudio(con, nombre="CEREN Arquitectura C.B.", email="estudio@example.com")
    assert "CEREN Arquitectura C.B." in docs.datos_estudio(con)["clausula_rgpd"]
    docs.guardar_datos_estudio(con, clausula_rgpd="Texto propio.")
    assert docs.datos_estudio(con)["clausula_rgpd"] == "Texto propio."
    from docx import Document

    texto = "\n".join(p.text for p in Document(rgpd.registro_actividades(con, tmp_path)).paragraphs)
    assert "Registro de actividades de tratamiento" in texto and "Dropbox" in texto and "4 años" in texto


def test_migracion_m50(tmp_path, monkeypatch):
    from cerengest import esquema

    monkeypatch.setattr(esquema, "VERSION_ACTUAL", 49)
    con, _ = entidad.crear_entidad(tmp_path, "m50", "M50", "comunidad_bienes")
    id_t = ter.crear_tercero(con, nombre="Antes de M50", es_cliente=1)
    monkeypatch.setattr(esquema, "VERSION_ACTUAL", len(esquema.MIGRACIONES))
    esquema.migrar(con)
    assert con.execute("SELECT anonimizado FROM terceros WHERE id = ?", (id_t,)).fetchone()[0] is None
    for tabla in ("empleados", "practicas_dias", "jornadas", "consentimientos", "conservacion_plazos"):
        assert con.execute(f"SELECT count(*) FROM {tabla}").fetchone()[0] == 0
    con.close()


# --- Pantallas y permisos ---------------------------------------------------------------------------------------------

def _cliente(app, entrar, usuario):
    from test_permisos import como

    return como(app, entrar, usuario)


def test_pantallas_y_permisos(base, entrar, tmp_path):
    from cerengest.web import crear_app

    con, b = base
    app = crear_app(con, carpeta_exportaciones=tmp_path / "exp", carpeta_personal=tmp_path / "personal")
    socio = _cliente(app, entrar, "david")
    html = socio.get("/personal").get_data(as_text=True)
    assert "Ana López" in html and "Lucía Prácticas" in html
    assert "Entrar (fichar)" not in html                              # el socio no ficha
    assert socio.get(f"/personal/{b['ana']}").status_code == 200
    assert socio.get("/configuracion/proteccion-datos").status_code == 200
    assert "Nómina del mes" in socio.get(f"/contabilidad/operacion/nomina?empleado={b['ana']}").get_data(as_text=True)
    empleada = _cliente(app, entrar, "ana")
    assert empleada.get("/personal").status_code == 403                # personal: solo socios
    assert empleada.get(f"/personal/{b['ana']}").status_code == 403
    inicio = empleada.get("/").get_data(as_text=True)
    assert "Entrar (fichar)" in inicio
    token = re.search(r'name="_token" value="([^"]+)"', inicio).group(1)
    empleada.post("/horas/fichar", data={"_token": token})
    assert jornada.abierta(con, b["persona_ana"], date.today().isoformat()) is not None
    assert "Salir (fichar)" in empleada.get("/").get_data(as_text=True)
    horas = empleada.get("/horas").get_data(as_text=True)
    assert "Jornada de hoy: dentro desde las" in horas
    assert empleada.get("/horas/jornada").status_code == 200
    lucia = con.execute("SELECT persona_id FROM empleados WHERE id = ?", (b["lucia"],)).fetchone()[0]
    assert empleada.get(f"/horas/jornada?persona={lucia}").status_code == 200       # se queda con la suya
    assert empleada.post("/horas/jornada", data={"_token": token, "accion": "anadir"}).status_code == 403
    assert socio.post("/horas/fichar", data={"_token": token}).status_code == 404     # el socio no ficha
    assert "Ana López" in socio.get("/horas/jornada").get_data(as_text=True)
