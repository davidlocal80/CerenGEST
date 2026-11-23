"""Fase 8: modelos 303, 111 y 349 — borrador, autorización, fichero, presentación y bloqueo de lo declarado."""

import pytest

from cerengest import documentos as docs
from cerengest import internacional as intl
from cerengest import modelos as md
from cerengest import operaciones as op
from cerengest import terceros as ter
from cerengest.terceros import DatoInvalido


@pytest.fixture
def base(con):
    banco = op.nuevo_banco(con, "Arquia")
    con.execute("UPDATE bolsas SET iban = 'ES0231839999420000054321' WHERE codigo = ?", (banco,))
    docs.guardar_datos_estudio(con, nombre="Ceren Arquitectura, C.B.", nif="E12345674", telefono="600 111 222",
                               contacto_fiscal="López García David")
    p = {"banco": banco,
         "cliente": ter.crear_tercero(con, nombre="Promociones Tormes", nif="B12345674", es_cliente=1),
         "prov": ter.crear_tercero(con, nombre="Papelería", nif="A12345674", es_proveedor=1),
         "arq": ter.crear_tercero(con, nombre="Jesús Peralta", nif="12345678Z", es_proveedor=1),
         "dropbox": ter.crear_tercero(con, nombre="Dropbox International", nif="IE9852817J", es_proveedor=1)}
    return con, p


def _factura(con, p, fecha, base="1000"):
    return op.apuntar(con, "factura_emitida", {"fecha": fecha, "numero": f"F{fecha[2:4]}_{fecha[5:7]}{fecha[8:]}",
                                               "tercero": p["cliente"], "concepto": "Honorarios", "base": base,
                                               "iva_pct": "21", "ret_pct": "0"})


def _gasto(con, p, fecha, total="121", ret="0", tercero=None):
    return op.apuntar(con, "gasto_factura", {"fecha": fecha, "tercero": tercero or p["prov"], "concepto": "Material",
                                             "total": total, "iva_pct": "21", "ret_pct": ret, "tipo_gasto": "600",
                                             "grupo": "comunes", "banco": p["banco"]})


def test_formato_de_campos():
    assert md.an("Cerén Arquitectura, C.B.", 12) == "CEREN ARQUIT" and md.an("Peña", 6) == "PEÑA  "
    assert md.num(12345, 17) == "00000000000012345" and md.sn(-12345, 17) == "N0000000000012345"
    assert md.nif9("E1234567") == "0E1234567"
    with pytest.raises(DatoInvalido):
        md.num(-1, 5)


def test_303_casillas_fichero_y_autorizacion(base):
    con, p = base
    _factura(con, p, "2026-04-10")                                  # 1.000 + 210
    _gasto(con, p, "2026-05-10")                                    # 100 + 21
    op.apuntar(con, "compra_ue", {"fecha": "2026-05-20", "tercero": p["dropbox"], "base": "100", "iva_pct": "21",
                                  "tipo_gasto": "629", "grupo": "comunes", "banco": p["banco"], "moneda": "EUR"})
    b = md.borrador(con, "303", 2026, "2T")
    c = b.casillas
    assert (c["07"], c["09"], c["10"], c["11"], c["27"]) == (100000, 21000, 10000, 2100, 23100)
    assert (c["28"], c["29"], c["36"], c["37"], c["45"], c["46"], c["71"]) == (10000, 2100, 10000, 2100, 4200, 18900, 18900)
    assert [k for k, _ in b.tipos_declaracion] == ["U", "I"] and not b.errores()
    with pytest.raises(DatoInvalido, match="IBAN"):
        md.autorizar(con, "303", 2026, "2T", "U")
    id_p = md.autorizar(con, "303", 2026, "2T", "U", "ES02 3183 9999 4200 0005 4321")
    nombre, contenido = md.fichero(con, id_p)
    texto = contenido.decode("latin-1")
    assert nombre == "303_2026_2T.txt" and len(texto) == 328 + 1581 + 1017 + 823 + 18
    assert texto.startswith("<T303020262T0000><AUX>") and texto.endswith("</T303020262T0000>")
    p1 = texto[328:328 + 1581]
    assert p1[:11] == "<T30301000>" and p1[12] == "U" and p1[13:22] == "E12345674"
    assert p1[325:342] == "00000000000100000" and p1[342:347] == "02100" and p1[347:364] == "00000000000021000"  # [07] [08] [09]
    assert p1[1018:1035] == "00000000000018900"                                                                  # [46]
    p3 = texto[328 + 1581:328 + 1581 + 1017]
    assert p3[:11] == "<T30303000>" and p3[407:424] == "00000000000018900"                                      # [71]
    assert "ES0231839999420000054321" in texto[328 + 1581 + 1017:]
    # si cambian los datos después de autorizar, hay que volver a autorizar
    _gasto(con, p, "2026-06-01")
    with pytest.raises(DatoInvalido, match="han cambiado"):
        md.fichero(con, id_p)
    assert md.resumen(con, 2026)[1]["estado"] == "cambiado"


def test_presentado_bloquea_lo_declarado(base):
    con, p = base
    id_f = _factura(con, p, "2026-04-10")
    id_p = md.autorizar(con, "303", 2026, "2T", "I")
    with pytest.raises(DatoInvalido, match="13 cifras"):
        md.registrar_presentacion(con, id_p, "123", "2026-07-15")
    with pytest.raises(DatoInvalido, match="anterior al final"):
        md.registrar_presentacion(con, id_p, "3030000000001", "2026-06-15")
    id_pago = md.registrar_presentacion(con, id_p, "3030000000001", "2026-07-15", p["banco"])
    assert con.execute("SELECT importe_cent FROM operaciones WHERE id = ?", (id_pago,)).fetchone()[0] == 21000
    # ni deshacer ni apuntar en el trimestre presentado lo que cambiaría el IVA declarado
    with pytest.raises(DatoInvalido, match="ya está presentado"):
        op.deshacer(con, id_f, "error")
    with pytest.raises(DatoInvalido, match="ya está presentado"):
        _gasto(con, p, "2026-05-31")
    # sí lo que no toca el IVA, y el IVA del trimestre siguiente
    op.apuntar(con, "socio_aporta", {"fecha": "2026-05-31", "socio": op.nuevo_socio(con, "David", 100),
                                     "importe": "100", "banco": p["banco"]})
    _gasto(con, p, "2026-07-01")
    with pytest.raises(DatoInvalido, match="ya está presentado"):
        md.autorizar(con, "303", 2026, "2T", "I")


def test_303_rectificativa(base):
    con, p = base
    _factura(con, p, "2026-04-10")                                  # 210 de IVA
    id_p = md.autorizar(con, "303", 2026, "2T", "I")
    md.registrar_presentacion(con, id_p, "3030000000020", "2026-07-15", p["banco"])
    with pytest.raises(DatoInvalido, match="ya está presentado"):
        _factura(con, p, "2026-05-10", base="500")
    with pytest.raises(DatoInvalido, match="motivo"):
        md.abrir_rectificacion(con, id_p, "")
    # abrir y cancelar sin tocar nada: vuelve a quedar cerrado
    md.abrir_rectificacion(con, id_p, "Prueba")
    md.cancelar_rectificacion(con, id_p)
    with pytest.raises(DatoInvalido, match="ya está presentado"):
        _factura(con, p, "2026-05-10", base="500")
    # abrir de verdad: se apunta la factura olvidada y sale la rectificativa por la diferencia
    md.abrir_rectificacion(con, id_p, "Factura F26_0510 olvidada")
    with pytest.raises(DatoInvalido, match="nada que rectificar"):
        md.autorizar(con, "303", 2026, "2T", "I")
    _factura(con, p, "2026-05-10", base="500")                      # +105 de IVA
    with pytest.raises(DatoInvalido, match="ya no son los presentados"):
        md.cancelar_rectificacion(con, id_p)
    b = md.borrador(con, "303", 2026, "2T")
    assert b.rectificativa["justificante"] == "3030000000020"
    assert (b.casillas["69"], b.casillas["70"], b.casillas["71"]) == (31500, 21000, 10500)
    id_r = md.autorizar(con, "303", 2026, "2T", "I")
    texto = md.fichero(con, id_r)[1].decode("latin-1")
    p3 = texto[328 + 1581:328 + 1581 + 1017]
    assert p3[356:373] == "00000000000021000" and p3[407:424] == "00000000000010500"          # [70] [71]
    assert p3[425] == "X" and p3[426:439] == "3030000000020" and p3[457] == "X"
    id_pago = md.registrar_presentacion(con, id_r, "3030000000021", "2026-09-01", p["banco"])
    pago = con.execute("SELECT importe_cent, referencia FROM operaciones WHERE id = ?", (id_pago,)).fetchone()
    assert (pago["importe_cent"], pago["referencia"]) == (10500, "2026-2T-R1")
    assert md.obtener(con, id_p)["estado"] == "sustituido" and md.vigente(con, "303", 2026, "2T")["id"] == id_r
    with pytest.raises(DatoInvalido, match="ya está presentado"):                # vuelve a estar cerrado
        _factura(con, p, "2026-06-10", base="100")


def test_303_compensa_trimestres_anteriores(base):
    con, p = base
    _gasto(con, p, "2026-02-10", total="1210")                      # 1T: 210 a compensar
    b1 = md.borrador(con, "303", 2026, "1T")
    assert b1.casillas["71"] == -21000 and [k for k, _ in b1.tipos_declaracion] == ["C"]
    md.registrar_presentacion(con, md.autorizar(con, "303", 2026, "1T", "C"), "3030000000002", "2026-04-15")
    _factura(con, p, "2026-04-10", base="500")                      # 2T: 105 devengado
    c = md.borrador(con, "303", 2026, "2T").casillas
    assert (c["46"], c["110"], c["78"], c["87"], c["71"]) == (10500, 21000, 10500, 10500, 0)
    md.registrar_presentacion(con, md.autorizar(con, "303", 2026, "2T", "N"), "3030000000003", "2026-07-15", p["banco"])
    assert md.borrador(con, "303", 2026, "3T").casillas["110"] == 10500


def test_111_retenciones_profesionales(base):
    con, p = base
    _gasto(con, p, "2026-04-15", total="106", ret="15", tercero=p["arq"])     # base 100, IVA 21, retención 15
    _gasto(con, p, "2026-05-15", total="212", ret="15", tercero=p["arq"])     # base 200
    b = md.borrador(con, "111", 2026, "2T")
    assert (b.casillas["07"], b.casillas["08"], b.casillas["09"], b.casillas["30"]) == (1, 30000, 4500, 4500)
    texto = md.fichero(con, md.autorizar(con, "111", 2026, "2T", "I"))[1].decode("latin-1")
    p1 = texto[328:1328]
    assert len(texto) == 328 + 1000 + 18 and p1[:11] == "<T11101000>"
    assert p1[192:200] == "00000001" and p1[200:217] == "00000000000030000" and p1[217:234] == "00000000000004500"
    vacio = md.borrador(con, "111", 2026, "3T")
    assert [k for k, _ in vacio.tipos_declaracion] == ["N"]


def test_390_resumen_anual(base):
    con, p = base
    docs.guardar_datos_estudio(con, iae="843.2", representante_nif="12345678Z", representante_nombre="López García David")
    _gasto(con, p, "2026-02-10", total="1210")                      # 1T: -210 a compensar
    md.registrar_presentacion(con, md.autorizar(con, "303", 2026, "1T", "C"), "3030000000010", "2026-04-15")
    _factura(con, p, "2026-04-10", base="2000")                     # 2T: 420 - 210 compensado = 210
    op.apuntar(con, "compra_ue", {"fecha": "2026-11-20", "tercero": p["dropbox"], "base": "100", "iva_pct": "21",
                                  "tipo_gasto": "629", "grupo": "comunes", "banco": p["banco"], "moneda": "EUR"})
    b = md.borrador(con, "390", 2026, "0A")
    c = b.casillas
    assert (c["05"], c["06"], c["551"], c["552"], c["33"], c["34"], c["47"]) == (200000, 42000, 10000, 2100, 210000, 44100, 44100)
    assert (c["605"], c["606"], c["48"], c["49"], c["637"], c["597"], c["598"], c["64"], c["65"]) == (
        100000, 21000, 100000, 21000, 10000, 10000, 2100, 23100, 21000)
    # el 1T salió a compensar (210) y se compensó en el 2T: al año, 420 + 21 − 210 − 21 = 210 a ingresar
    assert (c["85"], c["86"], c["95"], c["662"], c["99"], c["108"]) == (0, 21000, 21000, 0, 200000, 200000)
    assert any("4T aún no está presentado" in x["texto"] for x in b.comprobaciones) and not b.errores()
    assert b.identificacion["clave_actividad"] == "A03"            # alta en la sección primera del IAE (843.2)
    texto = md.fichero(con, md.autorizar(con, "390", 2026, "0A", "T"))[1].decode("latin-1")
    largos = [1188, 1806, 531, 1840, 854, 862, 781]
    assert len(texto) == 328 + sum(largos) + 18 and texto.startswith("<T390020260A0000><AUX>")
    p1 = texto[328:328 + 1188]
    assert p1[13:22] == "E12345674" and p1[191:195] == "8432" and p1[477:486] == "12345678Z"
    p2 = texto[328 + 1188:328 + 1188 + 1806]
    assert p2[216:233] == "00000000000200000" and p2[233:250] == "00000000000042000"      # [05] [06]
    p6 = texto[328 + 1188 + 1806 + 531 + 1840 + 854:][:862]
    assert p6[:11] == "<T39006000>" and p6[97:114] == "00000000000021000"                  # [86]


def test_190_resumen_anual_de_retenciones(base):
    con, p = base
    ter.modificar_tercero(con, p["arq"], cp="37001")
    _gasto(con, p, "2026-04-15", total="106", ret="15", tercero=p["arq"])      # base 100, retención 15
    _gasto(con, p, "2026-10-15", total="212", ret="15", tercero=p["arq"])      # base 200, retención 30
    b = md.borrador(con, "190", 2026, "0A")
    assert not b.errores() and b.casillas == {"percepciones": 1, "importe": 30000, "retenciones": 4500}
    assert b.registros[0] | {} == {"nif": "12345678Z", "nombre": "JESUS PERALTA", "provincia": "37", "clave": "G",
                                   "subclave": "01", "percepcion": 30000, "retencion": 4500}
    lineas = md.fichero(con, md.autorizar(con, "190", 2026, "0A", "T"))[1].decode("latin-1").split("\r\n")[:-1]
    assert [len(x) for x in lineas] == [500, 500]
    t1, t2 = lineas
    assert t1[:17] == "11902026E12345674" and t1[57] == "T" and t1[135:144] == "000000001"
    assert t1[145:160] == "000000000030000" and t1[160:175] == "000000000004500"
    assert t2[17:26] == "12345678Z" and t2[75:80] == "37G01" and t2[81:94] == "0000000030000" and t2[94:107] == "0000000004500"
    ter.modificar_tercero(con, p["arq"], cp="")
    assert any("código postal" in e for e in md.borrador(con, "190", 2026, "0A").errores())


def test_184_y_datos_del_130(base):
    con, p = base
    docs.guardar_datos_estudio(con, iae="301", representante_nif="12345678Z", representante_nombre="López García David")
    for nombre, nif, fiscal in (("David", "12345678Z", "López García David"), ("Miguel", "X1234567L", "Pérez Ruiz Miguel")):
        s = op.nuevo_socio(con, nombre, 50)
        op.cambiar_bolsa(con, s, nif=nif, nombre_fiscal=fiscal, domicilio="C/ Mayor 1", cp="37001")
    op.apuntar(con, "factura_emitida", {"fecha": "2026-03-10", "numero": "F26_001", "tercero": p["cliente"],
                                        "concepto": "Proyecto", "base": "10000", "iva_pct": "21", "ret_pct": "15"})
    _gasto(con, p, "2026-05-10", total="1210")                                  # 1.000 de material (600)
    op.apuntar(con, "gasto_sin_factura", {"fecha": "2026-06-01", "concepto": "Donación", "total": "100",
                                          "tipo_gasto": "678", "grupo": "comunes", "banco": p["banco"]})
    b = md.borrador(con, "184", 2026, "0A")
    c = b.casillas
    assert (c["ingresos"], c["gastos"], c["rendimiento"], c["retenciones"]) == (1000000, 100000, 900000, 150000)
    assert dict(c["apartados"])["Consumos de explotación"] == 100000          # la donación no es deducible
    david = b.registros[0]
    # 5 % de 9.000 × 50 % = 225 €; rendimiento atribuido 4.500 − 225
    assert (david["previo"], david["provision"], david["rendimiento"], david["retenciones"]) == (450000, 22500, 427500, 75000)
    assert not b.errores()
    lineas = md.fichero(con, md.autorizar(con, "184", 2026, "0A", "T"))[1].decode("latin-1").split("\r\n")[:-1]
    assert [len(x) for x in lineas] == [500] * 7                             # declarante, D y K de la entidad, D y K por socio
    t1, e_d, e_k, s_d = lineas[:4]
    assert t1[:17] == "11842026E12345674" and t1[135:144] == "000000004" and t1[144:146] == "22"
    assert t1[220:229] == "000000002"
    assert e_d[75:79] == "ED01" and e_d[81:87] == "250301" and e_d[150:164] == " 0000001000000"
    assert e_d[164:176] == "000000100000" and e_d[176:190] == " 0000000900000"
    assert e_k[75:79] == "EK03" and e_k[232:244] == "000000150000"
    assert s_d[75] == "S" and s_d[76:78] == "37" and s_d[85:92] == "0500000" and s_d[92:95] == "D02"
    assert s_d[95:108] == " 000000427500" and s_d[159:171] == "000000022500"
    # datos para el 130 del 2T: acumulado de enero a junio, por socio; la casilla 02 lleva los 500 € de gastos
    # más los 225 € de difícil justificación (instrucciones del 130, modalidad simplificada)
    d130 = md.datos_130(con, 2026, "2T")
    assert [(x["01"], x["02"], x["dj"], x["03"], x["06"]) for x in d130] == [(500000, 72500, 22500, 427500, 75000)] * 2


def test_347_operaciones_con_terceros(base):
    con, p = base
    ter.modificar_tercero(con, p["cliente"], cp="37008")
    ter.modificar_tercero(con, p["prov"], cp="28001")
    _factura(con, p, "2026-02-10", base="2000")                    # 2.420 en el 1T
    _factura(con, p, "2026-11-10", base="1000")                    # 1.210 en el 4T → 3.630 en el año
    _gasto(con, p, "2026-05-10", total="1210")                     # Papelería: 1.210, no llega
    _gasto(con, p, "2026-06-10", total="3000", ret="15", tercero=p["arq"])   # profesional con retención: va en el 190
    empresa = ter.crear_tercero(con, nombre="Constructora", nif="A87654323", cp="37001", es_cliente=1)
    op.apuntar(con, "factura_emitida", {"fecha": "2026-07-10", "numero": "F26_100", "tercero": empresa,
                                        "concepto": "Dirección de obra", "base": "8000", "iva_pct": "21",
                                        "ret_pct": "15"})   # el cliente nos retiene: va en su 190, no en el 347
    for _ in range(3):                                       # tickets sin el NIF de CEREN: no identifican al destinatario
        op.apuntar(con, "gasto_factura", {"fecha": "2026-08-01", "tercero": p["prov"], "concepto": "Material",
                                          "total": "1210", "iva_pct": "21", "ret_pct": "0", "tipo_gasto": "600",
                                          "grupo": "comunes", "banco": p["banco"], "justificante": "ticket"})
    op.apuntar(con, "compra_ue", {"fecha": "2026-05-20", "tercero": p["dropbox"], "base": "5000", "iva_pct": "21",
                                  "tipo_gasto": "629", "grupo": "comunes", "banco": p["banco"], "moneda": "EUR"})
    b = md.borrador(con, "347", 2026, "0A")
    assert not b.errores()
    assert [(r["nombre"], r["clave"], r["total"], r["trimestres"]) for r in b.registros] == [
        ("PROMOCIONES TORMES", "B", 363000, [242000, 0, 0, 121000])]
    assert md.obligado_347(con, 2026)
    lineas = md.fichero(con, md.autorizar(con, "347", 2026, "0A", "T"))[1].decode("latin-1").split("\r\n")[:-1]
    assert [len(x) for x in lineas] == [500, 500]
    t1, t2 = lineas
    assert t1[:17] == "13472026E12345674" and t1[135:144] == "000000001" and t1[144:160] == " 000000000363000"
    assert t2[17:26] == "B12345674" and t2[75] == "D" and t2[76:78] == "37" and t2[81] == "B" and t2[82:98] == " 000000000363000"
    assert t2[135:151] == " 000000000242000" and t2[231:247] == " 000000000121000"            # 1T y 4T
    assert not md.obligado_347(con, 2025)


def test_349(base):
    con, p = base
    op.apuntar(con, "compra_ue", {"fecha": "2026-05-20", "tercero": p["dropbox"], "base": "119,88", "iva_pct": "21",
                                  "tipo_gasto": "629", "grupo": "comunes", "banco": p["banco"], "moneda": "EUR"})
    intl.comprobar_vies(con, p["dropbox"], lambda *_: {"valid": True, "name": "DROPBOX"})
    b = md.borrador(con, "349", 2026, "2T")
    assert not b.errores() and b.registros == [{"pais": "IE", "nif": "9852817J", "nombre": "DROPBOX INTERNATIONAL",
                                                "clave": "I", "base": 11988}]
    lineas = md.fichero(con, md.autorizar(con, "349", 2026, "2T", "T"))[1].decode("latin-1").split("\r\n")[:-1]
    assert [len(x) for x in lineas] == [500, 500]
    t1, t2 = lineas
    assert t1[:17] == "13492026E12345674" and t1[58:67] == "600111222" and t1[107:110] == "349"
    assert t1[135:137] == "2T" and t1[137:146] == "000000001" and t1[146:161] == "000000000011988"
    assert t2[75:77] == "IE" and t2[77:92] == "9852817J       " and t2[132] == "I" and t2[133:146] == "0000000011988"
    assert "no hay que presentar" in md.borrador(con, "349", 2026, "3T").errores()[0]
    # sustitutiva: «S» y el número de la declaración a la que sustituye
    id_p = md.vigente(con, "349", 2026, "2T")["id"]
    numero = t1[107:120]
    md.registrar_presentacion(con, id_p, "3490000000001", "2026-07-20")
    md.abrir_rectificacion(con, id_p, "Falta un proveedor")
    otro = ter.crear_tercero(con, nombre="Messtechnik GmbH", nif="DE123456789", es_proveedor=1)
    intl.comprobar_vies(con, otro, lambda *_: {"valid": True})
    op.apuntar(con, "compra_ue", {"fecha": "2026-06-20", "tercero": otro, "base": "50", "iva_pct": "21",
                                  "tipo_gasto": "629", "grupo": "comunes", "banco": p["banco"], "moneda": "EUR"})
    t1s = md.fichero(con, md.autorizar(con, "349", 2026, "2T", "T"))[1].decode("latin-1").split("\r\n")[0]
    assert t1s[120:122] == " S" and t1s[122:135] == numero and t1s[107:120] != numero
