"""Operaciones internacionales: compras a la UE, servicios de fuera de la UE, importaciones, 303, libros, 349 y VIES."""

import json

import pytest

from cerengest import contabilidad as cont
from cerengest import internacional as intl
from cerengest import nif as nifmod
from cerengest import operaciones as op
from cerengest import recibidos as rec
from cerengest import terceros as ter
from cerengest.terceros import DatoInvalido


@pytest.fixture
def base(con):
    banco = op.nuevo_banco(con, "Arquia")
    p = {
        "banco": banco,
        "dropbox": ter.crear_tercero(con, nombre="Dropbox International", nif="IE9852817J", es_proveedor=1),
        "aleman": ter.crear_tercero(con, nombre="Messtechnik GmbH", nif="DE123456789", es_proveedor=1),
        "uk_soft": ter.crear_tercero(con, nombre="Software Ltd", nif="GB123456789", es_proveedor=1),
        "japon": ter.crear_tercero(con, nombre="Camera Co. Japan", nif="T1234567890123", pais="JP", es_proveedor=1),
        "dhl": ter.crear_tercero(con, nombre="DHL Express Spain", nif="A12345674", es_proveedor=1),
        "nacional": ter.crear_tercero(con, nombre="Papelería", nif="B12345674", es_proveedor=1),
    }
    return con, p


def _d(p, **extra):
    d = {"fecha": "2026-04-15", "concepto": "", "iva_pct": "21", "tipo_gasto": "629", "grupo": "comunes",
         "banco": p["banco"], "moneda": "EUR"}
    d.update(extra)
    return d


def test_nif_extranjero(con):
    assert nifmod.validar("de 123456789").tipo == "ue" and nifmod.prefijo_ue("IE9852817J") == "IE"
    assert nifmod.validar("GB123456789").tipo == "extranjero"
    assert nifmod.validar("T1234567890123", "JP").tipo == "extranjero"
    with pytest.raises(nifmod.NifInvalido, match="otro país"):
        nifmod.validar("T1234567890123")
    t = con.execute("SELECT pais, nif FROM terceros WHERE id = ?",
                    (ter.crear_tercero(con, nombre="Grecia", nif="EL123456789"),)).fetchone()
    assert (t["pais"], t["nif"]) == ("GR", "EL123456789")


def test_servicio_de_la_ue_inversion_del_sujeto_pasivo(base):
    con, p = base
    id_op = op.apuntar(con, "compra_ue", _d(p, tercero=p["dropbox"], base="100", concepto="Dropbox abril"))
    asiento = {(a["cuenta"], a["debe_cent"], a["haber_cent"]) for a in con.execute(
        "SELECT ap.* FROM apuntes ap JOIN operaciones o ON o.asiento_id = ap.asiento_id WHERE o.id = ?", (id_op,))}
    assert asiento == {("629", 10000, 0), ("472", 2100, 0), ("477", 0, 2100), ("5721", 0, 10000)}
    iva = op.iva_por_tipos(con, "2026-04-01", "2026-06-30")
    c = iva["casillas"]
    assert (c["10"], c["11"], c["36"], c["37"], c["27"], c["45"], c["46"]) == (10000, 2100, 10000, 2100, 2100, 2100, 0)
    assert iva["repercutido"] == [] and iva["resultado"] == 0 and not iva["descuadre"]
    # el 303 se liquida a cero: lo devengado y lo deducido se compensan
    assert op.iva_trimestre(con, "2026-2T")["resultado"] == 0
    # libros: solo en el de recibidas, con la cuota devengada al lado
    assert op.libro_registro(con, "repercutido", "2026-01-01", "2026-12-31") == []
    [fila] = op.libro_registro(con, "soportado", "2026-01-01", "2026-12-31")
    assert (fila["regimen"], fila["cuota_cent"], fila["cuota_devengada"]) == ("ue_servicios", 2100, 2100)
    # 349: clave I, cuadra con la casilla 10
    r = intl.resumen_349(con, "2026-2T")
    assert [(l["pais"], l["nif"], l["clave"], l["base"]) for l in r["lineas"]] == [("IE", "9852817J", "I", 10000)]
    assert r["cuadra"]


def test_bienes_de_la_ue_de_inversion_y_en_dolares(base):
    con, p = base
    plan = op.preparar(con, "compra_ue", _d(p, tercero=p["aleman"], clase="bienes", tipo_gasto="217",
                                            moneda="USD", importe_divisa="1.100", tipo_cambio="1,10",
                                            concepto="Estación total"))
    assert plan.importe_cent == 100000 and plan.datos_extra["moneda"] == "USD"
    assert plan.bien["valor_cent"] == 100000 and plan.bien["pct_anual"] == "26"
    assert any("VIES" in a for a in plan.avisos)
    op.apuntar(con, "compra_ue", {**_d(p, tercero=p["aleman"], clase="bienes", tipo_gasto="217", base="1000")})
    c = op.iva_por_tipos(con, "2026-04-01", "2026-06-30")["casillas"]
    assert (c["10"], c["38"], c["39"], c["36"]) == (100000, 100000, 21000, 0)
    assert intl.resumen_349(con, "2026-2T")["lineas"][0]["clave"] == "A"


def test_compra_ue_exige_nif_iva_y_xi_solo_bienes(base):
    con, p = base
    with pytest.raises(DatoInvalido, match="NIF-IVA de la UE"):
        op.preparar(con, "compra_ue", _d(p, tercero=p["nacional"], base="10"))
    with pytest.raises(DatoInvalido, match="Compra a la UE"):
        op.preparar(con, "servicio_extranjero", _d(p, tercero=p["dropbox"], base="10"))
    xi = ter.crear_tercero(con, nombre="Belfast Tools", nif="XI123456789", es_proveedor=1)
    with pytest.raises(DatoInvalido, match="Irlanda del Norte"):
        op.preparar(con, "compra_ue", _d(p, tercero=xi, base="10"))
    assert op.preparar(con, "compra_ue", _d(p, tercero=xi, base="10", clase="bienes")).iva[0]["regimen"] == "ue_bienes"


def test_servicio_de_fuera_de_la_ue_va_a_12_13_y_no_al_349(base):
    con, p = base
    op.apuntar(con, "servicio_extranjero", _d(p, tercero=p["uk_soft"], moneda="GBP", importe_divisa="85",
                                              tipo_cambio="0,85", concepto="Licencia"))
    c = op.iva_por_tipos(con, "2026-04-01", "2026-06-30")["casillas"]
    assert (c["12"], c["13"], c["28"], c["29"], c["10"]) == (10000, 2100, 10000, 2100, 0)
    assert intl.resumen_349(con, "2026-2T")["lineas"] == []


def test_actividad_exenta_devenga_pero_no_deduce(base):
    con, p = base
    plan = op.preparar(con, "compra_ue", _d(p, tercero=p["dropbox"], base="100", grupo="exenta"))
    debe = {l.cuenta: l.debe_cent for l in plan.lineas if l.debe_cent}
    assert debe == {"629": 12100} and {l.cuenta for l in plan.lineas if l.haber_cent} == {"477", "5721"}


def test_importacion_en_dos_pasos(base):
    con, p = base
    # 1) factura del vendedor japonés, en yenes, pendiente de pagar
    id_imp = op.apuntar(con, "importacion", _d(p, tercero=p["japon"], moneda="JPY", importe_divisa="320.000",
                                               tipo_cambio="160", tipo_gasto="217", banco="pendiente",
                                               concepto="Cámara"))
    imp = con.execute("SELECT * FROM operaciones WHERE id = ?", (id_imp,)).fetchone()
    assert imp["importe_cent"] == 200000 and not con.execute(
        "SELECT 1 FROM iva_lineas WHERE operacion_id = ?", (id_imp,)).fetchone()
    assert [i["id"] for i in intl.importaciones_sin_despacho(con)] == [id_imp]
    assert cont.saldo(con, "217") == 200000
    # 2) despacho de aduana: DUA, aranceles y comisión de DHL
    d = {"fecha": "2026-04-20", "importacion": id_imp, "dua": "26ES00281110012345", "base_iva": "2.100",
         "iva_pct": "21", "aranceles": "50", "tercero": p["dhl"], "comision": "20", "comision_iva_pct": "21",
         "banco": "pendiente"}
    id_des = op.apuntar(con, "despacho_aduana", d)
    des = con.execute("SELECT * FROM operaciones WHERE id = ?", (id_des,)).fetchone()
    assert des["importe_cent"] == 44100 + 5000 + 2000 + 420          # IVA DUA + aranceles + comisión + su IVA
    assert intl.importaciones_sin_despacho(con) == []
    assert cont.saldo(con, "217") == 200000 + 7000                     # aranceles y comisión, más coste
    c = op.iva_por_tipos(con, "2026-04-01", "2026-06-30")["casillas"]
    assert (c["34"], c["35"], c["30"], c["31"], c["32"]) == (210000, 44100, 2000, 420, 0)
    bienes = op.bienes(con)
    assert sorted(b["valor_cent"] for b in bienes) == [7000, 200000]
    assert all(b["pct_anual"] == "26" for b in bienes)
    # los dos quedan pendientes de pagar, cada uno a su proveedor
    pend = {f["tipo"]: q for f, q in op.pendientes(con, "gasto_factura")}
    assert pend == {"importacion": 200000, "despacho_aduana": 51520}
    op.apuntar(con, "pago_proveedor", {"fecha": "2026-04-25", "gasto": id_des, "banco": p["banco"]})
    assert {f["tipo"] for f, _ in op.pendientes(con, "gasto_factura")} == {"importacion"}
    # no se deshace la importación mientras tenga despacho; el despacho, solo sin pagos
    with pytest.raises(DatoInvalido, match="despacho"):
        op.deshacer(con, id_imp)
    with pytest.raises(DatoInvalido, match="pagos"):
        op.deshacer(con, id_des)
    with pytest.raises(DatoInvalido, match="ya tiene su despacho"):
        op.preparar(con, "despacho_aduana", d)


def test_importacion_de_la_ue_no(base):
    con, p = base
    with pytest.raises(DatoInvalido, match="Compra a la UE"):
        op.preparar(con, "importacion", _d(p, tercero=p["aleman"], base="10"))
    with pytest.raises(DatoInvalido, match="DUA"):
        id_imp = op.apuntar(con, "importacion", _d(p, tercero=p["japon"], base="10"))
        op.preparar(con, "despacho_aduana", {"fecha": "2026-04-20", "importacion": id_imp, "base_iva": "10",
                                             "banco": p["banco"]})


def test_vies_guarda_la_respuesta(base):
    con, p = base
    llamadas = []

    def falso(prefijo, numero):
        llamadas.append((prefijo, numero))
        return {"valid": True, "name": "DROPBOX INTERNATIONAL UNLIMITED COMPANY", "address": "Dublin"}

    v = intl.comprobar_vies(con, p["dropbox"], falso)
    assert llamadas == [("IE", "9852817J")] and v["valido"] == 1
    assert intl.ultima_vies(con, "IE9852817J")["nombre"].startswith("DROPBOX")
    assert not op.preparar(con, "compra_ue", _d(p, tercero=p["dropbox"], base="10")).avisos
    with pytest.raises(DatoInvalido, match="NIF-IVA de la UE"):
        intl.comprobar_vies(con, p["japon"], falso)
    with pytest.raises(DatoInvalido, match="VIES"):
        intl.comprobar_vies(con, p["dropbox"], lambda *_: (_ for _ in ()).throw(OSError("sin red")))


def test_desde_la_bandeja_de_recibidos(base, tmp_path):
    con, p = base
    raiz = tmp_path / "recibidos"
    id_doc = rec.anadir(con, raiz, "dropbox.pdf", b"%PDF-1.4 dropbox")
    assert rec.es_extranjero(con, {"tercero": p["dropbox"]}) and not rec.es_extranjero(con, {"tercero": p["nacional"]})
    id_op = rec.validar_como(con, id_doc, "compra_ue", _d(p, tercero=p["dropbox"], base="100"), None, raiz)
    doc = rec.obtener(con, id_doc)
    assert doc["estado"] == "validado" and doc["operacion_id"] == id_op and doc["ruta"].startswith("FR_2026_2T/")
    assert json.loads(con.execute("SELECT datos FROM operaciones WHERE id = ?", (id_op,)).fetchone()[0])["documento"] == id_doc
    op.deshacer(con, id_op, "prueba")
    assert rec.obtener(con, id_doc)["estado"] == "pendiente"
