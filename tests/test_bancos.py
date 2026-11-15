"""Fase 7, bancos: lectura de extractos, importación sin duplicados, propuestas, reglas y conciliación."""

import io

import openpyxl
import pytest

from cerengest import bancos
from cerengest import contabilidad as cont
from cerengest import extractos
from cerengest import operaciones as op
from cerengest import terceros as ter
from cerengest.terceros import DatoInvalido

IBAN_BBVA = "ES6601829999480000012345"
IBAN_ARQUIA = "ES0231839999420000054321"


def _n43(movs, saldo_ini=100000, cuenta="018299990000012345"):
    """Norma 43 mínimo: movs = [(aammdd, importe_cent con signo, concepto)]."""
    lineas = [f"11{cuenta}260801261130{'2'}{saldo_ini:014d}9781CEREN ARQUITECTURA CB".ljust(80)]
    for f, imp, concepto in movs:
        lineas.append(f"2201820001{f}{f}04007{'1' if imp < 0 else '2'}{abs(imp):014d}0000000000{concepto[:28]:<28}".ljust(80))
    final = saldo_ini + sum(m[1] for m in movs)
    debe = [m for m in movs if m[1] < 0]
    haber = [m for m in movs if m[1] > 0]
    lineas.append(f"33{cuenta}{len(debe):05d}{sum(-m[1] for m in debe):014d}{len(haber):05d}"
                  f"{sum(m[1] for m in haber):014d}2{final:014d}978".ljust(80))
    lineas.append("88" + "9" * 18 + f"{len(lineas) + 1:06d}".ljust(60))
    return "\n".join(lineas).encode()


def _excel_bbva(filas, iban=IBAN_BBVA):
    """Como el «Histórico de movimientos» de BBVA: cabecera con la cuenta y tabla del más reciente al más antiguo."""
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append([None, None, "Movimientos"])
    ws.append([None, None, "Cuenta", None, None, iban])
    ws.append([])
    ws.append([None, None, "F. CONTABLE", "F. VALOR", "CÓDIGO", "CONCEPTO", "BENEFICIARIO/ORDENANTE", "OBSERVACIONES",
               "IMPORTE", "SALDO", "DIVISA", "OFICINA", "REMESA"])
    saldo = 100000 + sum(f[1] for f in filas)
    for i, (fecha, imp, concepto, quien, obs) in enumerate(reversed(filas)):
        ws.append([None, None, fecha, fecha, "00007", concepto, quien, obs, imp / 100, saldo / 100, "EUR", "1333",
                   f"REF{i:04d}"])
        saldo -= imp
    b = io.BytesIO()
    wb.save(b)
    return b.getvalue()


def _excel_arquia(filas):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["Nombre", "Ceren Arquitectura, C.B."])
    ws.append(["IBAN", "ES02 3183 9999 4200 0005 4321"])
    ws.append(["Fecha de la operación", "Fecha valor", "Tipo movimiento", "Importe", "Saldo", "Nro. Apunte"])
    saldo = 50000 + sum(f[1] for f in filas)
    for n, (fecha, imp, texto) in enumerate(reversed(filas)):
        ws.append([fecha, fecha, texto, imp / 100, saldo / 100, 2000 - n])
        saldo -= imp
    b = io.BytesIO()
    wb.save(b)
    return b.getvalue()


@pytest.fixture
def base(con):
    bbva = op.nuevo_banco(con, "BBVA CEREN")
    arquia = op.nuevo_banco(con, "Arquia")
    op.nuevo_socio(con, "David", 50)
    op.nuevo_socio(con, "Miguel", 50)
    return con, bbva, arquia


# --- Lectura -------------------------------------------------------------------------------------

def test_norma43_saldos_y_aviso():
    ex = extractos.leer("extracto.txt", _n43([("260819", -180000, "PAGO DE NOMINAS"), ("260820", 122513, "TRANSFERENCIAS")]))
    assert ex.formato == "norma43" and ex.cuenta_n43 == "018299990000012345"
    assert [(m.fecha, m.importe_cent, m.saldo_cent) for m in ex.movimientos] == [
        ("2026-08-19", -180000, -80000), ("2026-08-20", 122513, 42513)]
    assert ex.saldo_final_cent == 42513 and not ex.avisos
    roto = _n43([("260819", -1000, "X")]).replace(b"200000000099000978", b"200000000098000978")
    assert "no cuadra" in extractos.leer("x.txt", roto).avisos[0]


def test_excel_bbva_y_arquia():
    ex = extractos.leer("h.xlsx", _excel_bbva([("20/08/2026", 122513, "TRANSFERENCIAS", "CAIXABANK, S.A.", "F26 027"),
                                               ("24/08/2026", -180000, "PAGO DE NOMINAS POR SU CUENTA", "*******", "NominaMiguel")]))
    assert ex.formato == "bbva_historico" and ex.iban == IBAN_BBVA and ex.desde == "2026-08-20"
    m = ex.movimientos[1]
    assert (m.importe_cent, m.contraparte, m.observaciones, m.referencia) == (-180000, "", "NominaMiguel", "REF0000")
    assert not ex.avisos
    ar = extractos.leer("a.xlsx", _excel_arquia([("05/11/2026", -1890, "rcbo.finetwork")]))
    assert ar.formato == "arquia" and ar.iban == IBAN_ARQUIA and ar.movimientos[0].concepto == "rcbo.finetwork"
    with pytest.raises(DatoInvalido, match="formato"):
        extractos.leer("x.txt", b"hola")


# --- Importación ---------------------------------------------------------------------------------

def test_importar_reconoce_el_banco_y_no_duplica(base, tmp_path):
    con, bbva, arquia = base
    excel = _excel_bbva([("20/08/2026", 122513, "TRANSFERENCIAS", "CAIXABANK, S.A.", "PAGO FACTURAS"),
                         ("20/08/2026", -1142, "CARGO POR SEGUROS SOCIALES", "", "TGSS"),
                         ("21/08/2026", 18000, "TRANSFERENCIAS", "CLAY PROPERTY", "F26 017"),
                         ("21/08/2026", 18000, "TRANSFERENCIAS", "OTRO CLIENTE", "F26 018")])
    with pytest.raises(DatoInvalido, match="elige el banco"):
        bancos.importar(con, "h.xlsx", excel)
    r = bancos.importar(con, "h.xlsx", excel, bbva, tmp_path)
    assert (r["nuevos"], r["repetidos"]) == (4, 0) and (tmp_path / "Extractos" / bbva).is_dir()
    assert op._bolsa(con, bbva)["iban"] == IBAN_BBVA
    # el mismo periodo en Norma 43: lo reconoce por la cuenta y no duplica (dos de 180 € el mismo día, tampoco)
    n43 = _n43([("260820", 122513, "TRANSFERENCIAS"), ("260820", -1142, "SEGUROS SOCIALES"),
                ("260821", 18000, "TRANSFERENCIAS"), ("260821", 18000, "TRANSFERENCIAS"),
                ("260822", -500, "COMISION")])
    r = bancos.importar(con, "n43.txt", n43)
    assert (r["banco"], r["nuevos"], r["repetidos"]) == (bbva, 1, 4)
    with pytest.raises(DatoInvalido, match="no de «Arquia»"):
        bancos.importar(con, "h.xlsx", excel, arquia)
    # al revés: primero Norma 43 (sin nombres) y luego el Excel completa el ordenante
    con.execute("DELETE FROM movimientos_banco")
    con.execute("UPDATE bolsas SET iban = NULL")
    bancos.importar(con, "n43.txt", n43, bbva)
    bancos.importar(con, "h.xlsx", excel)          # lo reconoce por la cuenta y guarda el IBAN completo
    assert op._bolsa(con, bbva)["iban"] == IBAN_BBVA
    assert {m["contraparte"] for m in bancos.lista(con) if m["importe_cent"] == 18000} == {"CLAY PROPERTY", "OTRO CLIENTE"}


# --- Propuestas ----------------------------------------------------------------------------------

def _importar(con, banco, filas):
    bancos.importar(con, "h.xlsx", _excel_bbva(filas), banco)
    return {m["observaciones"] or m["concepto"]: m for m in bancos.lista(con)}


def test_cobro_por_numero_de_factura_y_deshacer(base):
    con, bbva, _ = base
    cliente = ter.crear_tercero(con, nombre="Ana Egido", es_cliente=1)
    id_f = op.apuntar(con, "factura_emitida", {"fecha": "2026-10-01", "numero": "F26_032", "tercero": cliente,
                                               "concepto": "Certificado", "base": "148,76", "iva_pct": "21",
                                               "ret_pct": "0"})
    movs = _importar(con, bbva, [("28/10/2026", 18000, "TRANSFERENCIAS", "Egido Gonzalez Ana", "FACTURA F26-032")])
    m = movs["FACTURA F26-032"]
    props = bancos.propuestas(con, m)
    assert props[0]["tipo"] == "cobro" and props[0]["datos"]["factura"] == id_f
    [id_c] = bancos.aplicar(con, m["id"], 0)
    assert bancos.obtener(con, m["id"])["estado"] == "apuntado" and op.pendientes(con, "factura_emitida") == []
    op.deshacer(con, id_c, "prueba")
    assert bancos.obtener(con, m["id"])["estado"] == "pendiente"


def test_ya_apuntado_y_pago_de_gasto_pendiente(base):
    con, bbva, _ = base
    prov = ter.crear_tercero(con, nombre="Jesús Peralta", es_proveedor=1)
    id_g = op.apuntar(con, "gasto_factura", {"fecha": "2026-09-15", "tercero": prov, "concepto": "Mediciones",
                                             "total": "424", "iva_pct": "21", "ret_pct": "0", "tipo_gasto": "623",
                                             "grupo": "comunes", "banco": "pendiente"})
    id_ya = op.apuntar(con, "gasto_sin_factura", {"fecha": "2026-09-20", "concepto": "Visado", "total": "348,70",
                                                  "tipo_gasto": "631", "grupo": "comunes", "banco": bbva})
    movs = _importar(con, bbva, [("21/09/2026", -42400, "TRANSFERENCIAS", "JESUS PERALTA SASTRE", "Colaboracion"),
                                 ("22/09/2026", -34870, "TRANSFERENCIAS", "colegio de arquitectos", "n de Expediente")])
    pago = bancos.propuestas(con, movs["Colaboracion"])[0]
    assert pago["tipo"] == "pago_proveedor" and pago["datos"]["gasto"] == id_g
    ya = bancos.propuestas(con, movs["n de Expediente"])[0]
    assert ya["accion"] == "enlazar" and ya["operacion_id"] == id_ya
    assert bancos.aplicar(con, movs["n de Expediente"]["id"], 0) == [id_ya]
    assert len(con.execute("SELECT * FROM operaciones WHERE estado = 'activa'").fetchall()) == 2   # nada nuevo


def test_socios_aportan_retiran_y_nominas_repartidas(base):
    con, bbva, _ = base
    movs = _importar(con, bbva, [("09/10/2026", 200000, "TRANSFERENCIAS", "MIGUEL LOPEZ VAZQUEZ", "DERRAMA CEREN"),
                                 ("19/08/2026", -180000, "PAGO DE NOMINAS POR SU CUENTA", "****", "NominaMiguel Julio26"),
                                 ("23/09/2026", -360000, "PAGO DE NOMINAS POR SU CUENTA", "", "A FAVOR DE VARIOS")])
    aporta = bancos.propuestas(con, movs["DERRAMA CEREN"])[0]
    assert (aporta["tipo"], aporta["datos"]["socio"]) == ("socio_aporta", "socio_miguel")
    retira = bancos.propuestas(con, movs["NominaMiguel Julio26"])[0]
    assert (retira["tipo"], retira["datos"]["socio"]) == ("socio_retira", "socio_miguel")
    reparto = bancos.propuestas(con, movs["A FAVOR DE VARIOS"])[0]
    assert reparto["accion"] == "reparto"
    ids = bancos.aplicar(con, movs["A FAVOR DE VARIOS"]["id"], 0)
    importes = {o["datos"]: o["importe_cent"] for o in (con.execute(
        "SELECT json_extract(datos, '$.socio') AS datos, importe_cent FROM operaciones WHERE id = ?", (i,)).fetchone()
        for i in ids)}
    assert importes == {"socio_david": 180000, "socio_miguel": 180000}


def test_regla_aprendida_y_seguridad_social(base):
    con, _, arquia = base
    bancos.importar(con, "a.xlsx", _excel_arquia([("05/10/2026", -1890, "rcbo.finetwork")]), arquia)
    [m] = bancos.lista(con)
    assert m["contraparte"] is None and bancos.patron(m) == "finetwork"
    datos = {**bancos.datos_formulario(con, m["id"], "gasto_sin_factura"), "concepto": "Finetwork (internet)",
             "tipo_gasto": "628", "grupo": "comunes"}
    id_op = op.apuntar(con, "gasto_sin_factura", datos)
    bancos.apuntado_desde_formulario(con, m["id"], id_op, "gasto_sin_factura", datos)
    # el mes siguiente, la propuesta es la misma y se apunta con un clic
    bancos.importar(con, "a.xlsx", _excel_arquia([("05/10/2026", -1890, "rcbo.finetwork"),
                                                  ("05/11/2026", -1890, "rcbo.finetwork")]), arquia)
    [nuevo] = bancos.lista(con)
    p = bancos.propuestas(con, nuevo)[0]
    assert p["accion"] == "apuntar" and p["datos"]["tipo_gasto"] == "628" and p["datos"]["concepto"] == "Finetwork (internet)"
    [id2] = bancos.aplicar(con, nuevo["id"], 0)
    assert con.execute("SELECT fecha FROM operaciones WHERE id = ?", (id2,)).fetchone()[0] == "2026-11-05"
    ss = _importar(con, op.nuevo_banco(con, "Otro"), [("21/09/2026", -1142, "CARGO POR SEGUROS SOCIALES", "", "TGSS")])
    assert bancos.propuestas(con, ss["TGSS"])[0]["datos"]["tipo_gasto"] == "642"


def test_traspaso_entre_bancos(base):
    con, bbva, arquia = base
    _importar(con, bbva, [("07/10/2026", -30000, "TRANSFERENCIAS", "Ceren Arquitectura", "a Arquia")])
    bancos.importar(con, "a.xlsx", _excel_arquia([("07/10/2026", 30000, "trf. ceren arquitectura")]), arquia)
    entra = next(m for m in bancos.lista(con) if m["banco"] == arquia)
    p = next(p for p in bancos.propuestas(con, entra) if p["tipo"] == "traspaso")
    assert (p["datos"]["origen"], p["datos"]["destino"]) == (bbva, arquia)
    bancos.aplicar(con, entra["id"], bancos.propuestas(con, entra).index(p))
    assert bancos.lista(con) == []          # los dos movimientos, enlazados al mismo traspaso


def test_pago_en_divisa_con_diferencia_de_cambio(base):
    con, bbva, _ = base
    uk = ter.crear_tercero(con, nombre="Software Ltd", nif="GB123456789", es_proveedor=1)
    id_s = op.apuntar(con, "servicio_extranjero", {"fecha": "2026-10-01", "tercero": uk, "moneda": "GBP",
                                                   "importe_divisa": "85", "tipo_cambio": "0,85", "iva_pct": "21",
                                                   "tipo_gasto": "629", "grupo": "comunes", "banco": "pendiente"})
    movs = _importar(con, bbva, [("10/10/2026", -10250, "TRANSFERENCIAS", "SOFTWARE LTD", "Licencia")])
    p = bancos.propuestas(con, movs["Licencia"])[0]
    assert p["datos"]["gasto"] == id_s and p["datos"]["liquida"] == "1"
    bancos.aplicar(con, movs["Licencia"]["id"], 0)
    assert cont.saldo(con, "668") == 250 and op.pendientes(con, "gasto_factura") == []


def test_conciliacion(base):
    con, bbva, _ = base
    op.apuntar(con, "socio_aporta", {"fecha": "2026-08-01", "socio": "socio_david", "importe": "1000", "banco": bbva})
    movs = _importar(con, bbva, [("09/10/2026", 5000, "TRANSFERENCIAS", "Alguien", "algo")])
    [c] = [c for c in bancos.conciliacion(con) if c["banco"] == bbva]
    # saldo del banco 1.050 €; en la contabilidad, 1.000 €; los 50 € son el movimiento por apuntar
    assert (c["saldo_banco"], c["saldo_contable"], c["pendientes"], c["sin_explicar"]) == (105000, 100000, 1, 0)
    bancos.ignorar(con, movs["algo"]["id"], "prueba")
    assert [c for c in bancos.conciliacion(con) if c["banco"] == bbva][0]["sin_explicar"] == 5000
