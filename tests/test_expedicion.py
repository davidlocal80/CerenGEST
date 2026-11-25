"""P23: expedir, rectificar y anular facturas desde CerenGEST (sin VERI*FACTU)."""

from __future__ import annotations

import json
from datetime import date, datetime, timedelta, timezone

import pytest
from lxml import etree

from cerengest import expedicion as ex
from cerengest import operaciones as op
from cerengest import proformas as pf
from cerengest import usuarios as us
from cerengest.registros_aeat import huella as hu
from cerengest.registros_aeat import registro as rg
from cerengest.terceros import DatoInvalido

MADRID = timezone(timedelta(hours=1))


def momento(dia: str, hora: int = 10) -> datetime:
    return datetime.fromisoformat(f"{dia}T{hora:02d}:00:00").replace(tzinfo=MADRID)


def preparar(con) -> None:
    """Datos del estudio y un socio, que la demo no trae."""
    us.crear(con, "david", "David", "socio")
    with con:
        for clave, valor in (("nif", "E12345674"), ("direccion", "C/ Mayor 1"), ("cp", "37001"),
                             ("municipio", "Salamanca"), ("provincia", "Salamanca"), ("iban", "ES9121000418450200051332")):
            con.execute("INSERT INTO metadatos (clave, valor) VALUES (?, ?) ON CONFLICT(clave) DO UPDATE SET"
                        " valor = excluded.valor", (clave, valor))


@pytest.fixture(autouse=True)
def equipo_propio(tmp_path, monkeypatch):
    """Cada prueba, su propio archivo del equipo: ahí se guarda el último número expedido en él."""
    monkeypatch.setenv("CERENGEST_EQUIPO", str(tmp_path / "equipo.json"))


@pytest.fixture
def demo(tmp_path, copia_demo):
    con, _ = copia_demo(tmp_path / "datos")
    preparar(con)
    yield con
    con.close()


def expediente(con, codigo="E26_001"):
    return con.execute("SELECT id FROM expedientes WHERE codigo = ?", (codigo,)).fetchone()[0]


def proforma(con, base=100000, ret=15, suplidos=0, codigo="E26_001", fecha="2026-11-20") -> str:
    return pf.crear(con, expediente(con, codigo), concepto="Proyecto básico", base_cent=base, iva_pct=21,
                    ret_pct=ret, suplidos_cent=suplidos, fecha=fecha)


def iniciar(con, serie="F26_", numero=2):
    ex.fijar_inicio(con, serie, numero, "david", hoy=date(2026, 11, 25))


# --- Inicio y números reservados ----------------------------------------------------------------------------------

def test_sin_inicio_no_se_expide(demo):
    id_p = proforma(demo)
    with pytest.raises(DatoInvalido, match="primera factura del programa"):
        ex.expedir(demo, id_p, usuario="david", momento=momento("2026-11-25"))


def test_el_inicio_va_detras_de_lo_apuntado_a_mano(demo):
    # La demo ya tiene la F26_001 apuntada a mano.
    with pytest.raises(DatoInvalido, match="F26_001"):
        ex.fijar_inicio(demo, "F26_", 1, "david", hoy=date(2026, 11, 25))
    with pytest.raises(DatoInvalido, match="serie"):
        ex.fijar_inicio(demo, "F24_", 5, "david", hoy=date(2026, 11, 25))
    iniciar(demo, numero=40)
    assert ex.siguiente(demo, "factura", 2026) == ("F26_", 40)
    assert ex.siguiente(demo, "factura", 2027) == ("F27_", 1)
    assert ex.siguiente(demo, "rectificativa", 2026) == ("R26_", 1)
    assert ex.reservado(demo, "F26_040") and ex.reservado(demo, "F27_001") and ex.reservado(demo, "R26_001")
    assert not ex.reservado(demo, "F26_039") and not ex.reservado(demo, "A26_050")


def test_solo_un_socio_fija_el_inicio(demo):
    us.crear(demo, "ana", "Ana", "empleado", niveles={"contabilidad": 2, "facturacion": 2})
    with pytest.raises(DatoInvalido, match="socio"):
        ex.fijar_inicio(demo, "F26_", 2, "ana", hoy=date(2026, 11, 25))


def test_un_numero_reservado_no_se_apunta_a_mano(demo):
    iniciar(demo)
    with pytest.raises(DatoInvalido, match="numera CerenGEST"):
        op.apuntar(demo, "factura_emitida", {"fecha": "2026-11-25", "numero": "F26_002",
                                             "expediente": expediente(demo), "base": "100", "iva_pct": "21"})
    # Otra serie (por ejemplo, la de la aplicación de la AEAT) sí.
    op.apuntar(demo, "factura_emitida", {"fecha": "2026-11-25", "numero": "A26_001", "expediente": expediente(demo),
                                         "base": "100", "iva_pct": "21"})


# --- Expedir ------------------------------------------------------------------------------------------------------

def test_expedir_desde_la_proforma(demo):
    iniciar(demo)
    id_p = proforma(demo, base=100000, ret=15, suplidos=2910)
    id_f = ex.expedir(demo, id_p, usuario="david", momento=momento("2026-11-25"))
    f = demo.execute("SELECT * FROM facturas_expedidas WHERE id = ?", (id_f,)).fetchone()
    assert (f["referencia"], f["fecha"], f["tipo_factura"]) == ("F26_002", "2026-11-25", "F1")
    # Al céntimo: base 1.000, IVA 210, retención 150, suplidos 29,10.
    assert (f["base_cent"], f["cuota_cent"], f["retencion_cent"], f["suplidos_cent"]) == (100000, 21000, 15000, 2910)
    assert f["total_factura_cent"] == 121000 and f["total_pagar_cent"] == 108910
    o = demo.execute("SELECT * FROM operaciones WHERE id = ?", (f["operacion_id"],)).fetchone()
    assert (o["tipo"], o["referencia"], o["importe_cent"], o["estado"]) == ("factura_emitida", "F26_002", 108910,
                                                                            "activa")
    assert pf.obtener(demo, id_p)["estado"] == "facturada"
    foto = json.loads(f["datos"])
    assert foto["destinatario"]["nif"] == "12345678Z" and foto["emisor"]["nif"] == "E12345674"
    # Su registro de alta: formato oficial, primero de la cadena, huella de la especificación.
    r = demo.execute("SELECT * FROM registros_facturacion WHERE factura_id = ?", (id_f,)).fetchone()
    assert r["tipo"] == "alta" and r["anterior_id"] is None
    xml = etree.fromstring(r["xml"].encode())
    rg.validar_registro(xml)
    assert hu.de_registro(xml) == r["huella"]
    ns = {"sf": rg.NS_SF}
    assert xml.findtext("sf:IDFactura/sf:NumSerieFactura", namespaces=ns) == "F26_002"
    assert xml.findtext("sf:ImporteTotal", namespaces=ns) == "1210.00"      # base + IVA, sin la retención
    assert xml.find("sf:Encadenamiento/sf:PrimerRegistro", namespaces=ns) is not None


def test_numero_correlativo_y_cadena(demo):
    iniciar(demo)
    a = ex.expedir(demo, proforma(demo), usuario="david", momento=momento("2026-11-25", 10))
    b = ex.expedir(demo, proforma(demo), usuario="david", momento=momento("2026-11-25", 11))
    refs = [r[0] for r in demo.execute("SELECT referencia FROM facturas_expedidas ORDER BY numero")]
    assert refs == ["F26_002", "F26_003"]
    ra = demo.execute("SELECT * FROM registros_facturacion WHERE factura_id = ?", (a,)).fetchone()
    rb = demo.execute("SELECT * FROM registros_facturacion WHERE factura_id = ?", (b,)).fetchone()
    assert rb["anterior_id"] == ra["id"] and rb["huella_anterior"] == ra["huella"]
    xml = etree.fromstring(rb["xml"].encode())
    ns = {"sf": rg.NS_SF}
    assert xml.findtext("sf:Encadenamiento/sf:RegistroAnterior/sf:Huella", namespaces=ns) == ra["huella"]
    assert xml.findtext("sf:Encadenamiento/sf:RegistroAnterior/sf:NumSerieFactura", namespaces=ns) == "F26_002"


def test_la_fecha_no_retrocede(demo):
    iniciar(demo)
    ex.expedir(demo, proforma(demo), usuario="david", momento=momento("2026-11-26"))
    with pytest.raises(DatoInvalido, match="hacia atrás"):
        ex.expedir(demo, proforma(demo), usuario="david", momento=momento("2026-11-25"))


def test_permisos_solo_socios_en_la_comunidad(demo):
    iniciar(demo)
    us.crear(demo, "ana", "Ana", "empleado", niveles={"contabilidad": 2, "facturacion": 2})
    us.crear(demo, "luis", "Luis", "empleado", niveles={"contabilidad": 2})
    id_p = proforma(demo)
    with pytest.raises(DatoInvalido, match="socio"):
        ex.expedir(demo, id_p, usuario="ana", momento=momento("2026-11-25"))
    with pytest.raises(DatoInvalido, match="permiso"):
        ex.expedir(demo, id_p, usuario="luis", momento=momento("2026-11-25"))
    assert not demo.execute("SELECT 1 FROM facturas_expedidas").fetchone()


def test_la_proforma_cobrada_antes_lleva_la_fecha_del_cobro(demo):
    iniciar(demo)
    id_p = proforma(demo, ret=0)
    banco = demo.execute("SELECT codigo FROM bolsas WHERE clase = 'banco' LIMIT 1").fetchone()[0]
    op.apuntar(demo, "cobro_proforma", {"fecha": "2026-09-30", "proforma": id_p, "banco": banco})
    r = ex.revisar(demo, id_p, date(2026, 11, 25))
    assert r["foto"]["fecha_operacion"] == "2026-09-30" and r["foto"]["pendiente_cent"] == 0
    assert any("otro trimestre" in a for a in r["avisos"])
    id_f = ex.expedir(demo, id_p, usuario="david", momento=momento("2026-11-25"))
    xml = demo.execute("SELECT xml FROM registros_facturacion WHERE factura_id = ?", (id_f,)).fetchone()[0]
    assert "<sf:FechaOperacion>30-09-2026</sf:FechaOperacion>" in xml
    # lo cobrado se aplica a la factura: no queda nada pendiente
    f = demo.execute("SELECT operacion_id FROM facturas_expedidas WHERE id = ?", (id_f,)).fetchone()[0]
    assert op.pendiente_de(demo, demo.execute("SELECT * FROM operaciones WHERE id = ?", (f,)).fetchone()) == 0


def test_el_303_recoge_la_factura_expedida(demo):
    from cerengest import modelos as md

    antes = md.borrador(demo, "303", 2026, "4T").casillas
    iniciar(demo)
    ex.expedir(demo, proforma(demo, base=100000), usuario="david", momento=momento("2026-11-25"))
    c = md.borrador(demo, "303", 2026, "4T").casillas
    assert (c["07"] - antes["07"], c["09"] - antes["09"]) == (100000, 21000)


# --- Lo expedido no se toca ---------------------------------------------------------------------------------------

def test_la_base_no_deja_cambiar_ni_borrar(demo):
    iniciar(demo)
    id_f = ex.expedir(demo, proforma(demo), usuario="david", momento=momento("2026-11-25"))
    for sql in ("UPDATE facturas_expedidas SET base_cent = 1 WHERE id = ?", "DELETE FROM facturas_expedidas WHERE id = ?",
                "UPDATE registros_facturacion SET huella = 'X' WHERE factura_id = ?",
                "DELETE FROM registros_facturacion WHERE factura_id = ?"):
        with pytest.raises(Exception, match="no se"):
            with demo:
                demo.execute(sql, (id_f,))


def test_el_apunte_de_una_expedida_no_se_deshace(demo):
    iniciar(demo)
    id_f = ex.expedir(demo, proforma(demo), usuario="david", momento=momento("2026-11-25"))
    id_op = demo.execute("SELECT operacion_id FROM facturas_expedidas WHERE id = ?", (id_f,)).fetchone()[0]
    with pytest.raises(DatoInvalido, match="expedida F26_002"):
        op.deshacer(demo, id_op)


# --- Rectificar y anular ------------------------------------------------------------------------------------------

def _xml(con, id_f):
    return etree.fromstring(con.execute("SELECT xml FROM registros_facturacion WHERE factura_id = ? AND tipo = 'alta'",
                                        (id_f,)).fetchone()[0].encode())


def test_rectificativa_por_diferencias(demo):
    iniciar(demo)
    id_f = ex.expedir(demo, proforma(demo, base=100000, ret=15), usuario="david", momento=momento("2026-11-25"))
    id_op = demo.execute("SELECT operacion_id FROM facturas_expedidas WHERE id = ?", (id_f,)).fetchone()[0]
    id_r = ex.rectificar(demo, id_op, forma="I", tipo="R1", motivo="Descuento acordado", base="200",
                         usuario="david", momento=momento("2026-11-26"))
    r = demo.execute("SELECT * FROM facturas_expedidas WHERE id = ?", (id_r,)).fetchone()
    assert (r["referencia"], r["clase"], r["tipo_rectificativa"], r["rectifica_id"]) == ("R26_001", "rectificativa",
                                                                                        "I", id_f)
    assert (r["base_cent"], r["cuota_cent"]) == (-20000, -4200)
    o = demo.execute("SELECT * FROM operaciones WHERE id = ?", (r["operacion_id"],)).fetchone()
    assert o["tipo"] == "rectificativa_emitida" and o["referencia"] == "R26_001"
    xml = _xml(demo, id_r)
    rg.validar_registro(xml)
    ns = {"sf": rg.NS_SF}
    assert xml.findtext("sf:TipoRectificativa", namespaces=ns) == "I"
    assert xml.findtext("sf:FacturasRectificadas/sf:IDFacturaRectificada/sf:NumSerieFactura", namespaces=ns) == "F26_002"
    assert xml.findtext("sf:ImporteTotal", namespaces=ns) == "-242.00"


def test_rectificativa_por_sustitucion(demo):
    iniciar(demo)
    id_f = ex.expedir(demo, proforma(demo, base=100000, ret=0), usuario="david", momento=momento("2026-11-25"))
    id_op = demo.execute("SELECT operacion_id FROM facturas_expedidas WHERE id = ?", (id_f,)).fetchone()[0]
    id_r = ex.rectificar(demo, id_op, forma="S", tipo="R1", motivo="Honorarios rebajados", base="100",
                         usuario="david", momento=momento("2026-11-26"))
    r = demo.execute("SELECT * FROM facturas_expedidas WHERE id = ?", (id_r,)).fetchone()
    assert (r["base_cent"], r["cuota_cent"]) == (90000, 18900)          # cómo queda la factura
    foto = json.loads(r["datos"])
    assert foto["diferencia"]["base_cent"] == -10000 and foto["diferencia"]["cuota_cent"] == -2100
    xml = _xml(demo, id_r)
    rg.validar_registro(xml)
    ns = {"sf": rg.NS_SF}
    assert xml.findtext("sf:TipoRectificativa", namespaces=ns) == "S"
    assert xml.findtext("sf:ImporteRectificacion/sf:BaseRectificada", namespaces=ns) == "1000.00"
    assert xml.findtext("sf:ImporteRectificacion/sf:CuotaRectificada", namespaces=ns) == "210.00"
    assert xml.findtext("sf:ImporteTotal", namespaces=ns) == "1089.00"
    # El apunte es la diferencia, igual que por diferencias.
    o = demo.execute("SELECT importe_cent FROM operaciones WHERE id = ?", (r["operacion_id"],)).fetchone()
    assert o[0] == 12100


def test_rectificativa_que_solo_corrige_datos(demo):
    iniciar(demo)
    id_f = ex.expedir(demo, proforma(demo), usuario="david", momento=momento("2026-11-25"))
    id_op = demo.execute("SELECT operacion_id FROM facturas_expedidas WHERE id = ?", (id_f,)).fetchone()[0]
    with pytest.raises(DatoInvalido, match="sustitución"):
        ex.rectificar(demo, id_op, forma="I", tipo="R4", motivo="Dirección", base="0", usuario="david",
                      momento=momento("2026-11-26"))
    id_r = ex.rectificar(demo, id_op, forma="S", tipo="R4", motivo="Dirección del cliente", base="0",
                         usuario="david", momento=momento("2026-11-26"))
    r = demo.execute("SELECT * FROM facturas_expedidas WHERE id = ?", (id_r,)).fetchone()
    assert r["operacion_id"] is None and (r["base_cent"], r["cuota_cent"]) == (100000, 21000)
    rg.validar_registro(_xml(demo, id_r))


def test_anular_una_factura_no_entregada(demo):
    iniciar(demo)
    id_p = proforma(demo)
    id_f = ex.expedir(demo, id_p, usuario="david", momento=momento("2026-11-25", 10))
    id_a = ex.anular(demo, id_f, "Cliente equivocado", usuario="david", momento=momento("2026-11-25", 11))
    a = demo.execute("SELECT * FROM registros_facturacion WHERE id = ?", (id_a,)).fetchone()
    alta = demo.execute("SELECT * FROM registros_facturacion WHERE factura_id = ? AND tipo = 'alta'", (id_f,)).fetchone()
    assert a["tipo"] == "anulacion" and a["anterior_id"] == alta["id"]
    xml = etree.fromstring(a["xml"].encode())
    rg.validar_registro(xml)
    assert hu.de_registro(xml) == a["huella"]
    assert ex.anulada(demo, id_f)
    id_op = demo.execute("SELECT operacion_id FROM facturas_expedidas WHERE id = ?", (id_f,)).fetchone()[0]
    assert demo.execute("SELECT estado FROM operaciones WHERE id = ?", (id_op,)).fetchone()[0] == "deshecha"
    assert pf.obtener(demo, id_p)["estado"] == "emitida"
    # El número no se vuelve a usar.
    id_g = ex.expedir(demo, id_p, usuario="david", momento=momento("2026-11-25", 12))
    assert demo.execute("SELECT referencia FROM facturas_expedidas WHERE id = ?", (id_g,)).fetchone()[0] == "F26_003"


def test_no_se_anula_una_entregada(demo):
    iniciar(demo)
    id_f = ex.expedir(demo, proforma(demo), usuario="david", momento=momento("2026-11-25"))
    with demo:
        demo.execute("INSERT INTO facturas_entregas (id, factura_id, medio, creado) VALUES ('e1', ?, 'otro', 'x')",
                     (id_f,))
    with pytest.raises(DatoInvalido, match="rectificativa"):
        ex.anular(demo, id_f, "Error", usuario="david", momento=momento("2026-11-25", 11))


# --- Una copia restaurada que va por detrás -----------------------------------------------------------------------

def test_una_base_que_va_por_detras_no_expide(demo, tmp_path, monkeypatch):
    iniciar(demo)
    ex.expedir(demo, proforma(demo), usuario="david", momento=momento("2026-11-25", 10))
    # Este equipo recuerda que expidió la F26_005 (como si la base fuera una copia anterior).
    ex._anotar_guarda(demo, "F26_", 5)
    assert ex.atrasos(demo)[0]["faltan"] == ["F26_003", "F26_004", "F26_005"]
    with pytest.raises(DatoInvalido, match="va por detrás"):
        ex.expedir(demo, proforma(demo), usuario="david", momento=momento("2026-11-25", 11))
    ex.resolver_atraso(demo, "F26_", "david")
    assert ex.atrasos(demo) == []
    ex.expedir(demo, proforma(demo), usuario="david", momento=momento("2026-11-25", 12))


def test_migracion_m78(tmp_path, monkeypatch):
    from cerengest import entidad, esquema

    monkeypatch.setattr(esquema, "VERSION_ACTUAL", 77)
    c, _ = entidad.crear_entidad(tmp_path, "m78", "M78", "comunidad_bienes")
    with c:
        c.execute("INSERT INTO sync_avisos (momento, clase, texto) VALUES ('x', 'acceso', 'aviso de antes')")
    monkeypatch.setattr(esquema, "VERSION_ACTUAL", len(esquema.MIGRACIONES))
    assert esquema.migrar(c) >= 78
    assert c.execute("SELECT texto FROM sync_avisos").fetchone()[0] == "aviso de antes"
    with c:
        c.execute("INSERT INTO sync_avisos (momento, clase, texto) VALUES ('x', 'inalterable', 'nuevo')")
    for tabla in ("facturas_expedidas", "registros_facturacion", "facturas_documentos", "facturas_entregas",
                  "facturacion_ajustes"):
        assert c.execute(f"SELECT count(*) FROM {tabla}").fetchone()[0] == 0
        # se sincronizan (tienen sus disparadores de captura)
        assert c.execute("SELECT 1 FROM sqlite_master WHERE type = 'trigger' AND name = ?",
                         (f"sync_{tabla}_alta",)).fetchone()
    c.close()


def test_tras_restaurar_una_copia_antigua_no_se_repite_un_numero(tmp_path, copia_demo):
    """Criterio de aceptación: la copia es anterior a la F26_003; restaurada, la base no la tiene, pero este equipo
    sí la recuerda (equipo.json): no deja expedir otra F26_003 hasta sincronizar o que un socio lo resuelva."""
    from cerengest import claves, copias, entidad

    con, _ = copia_demo(tmp_path / "pc")
    preparar(con)
    iniciar(con)
    ex.expedir(con, proforma(con), usuario="david", momento=momento("2026-11-25", 10))
    copia = copias.hacer_copia(con, tmp_path / "copias", claves.leer_de_almacen("demo"))
    ex.expedir(con, proforma(con), usuario="david", momento=momento("2026-11-25", 11))       # F26_003
    con.close()
    ruta = copias.restaurar(copia.ruta, tmp_path / "pc", claves.leer_de_almacen("demo"))
    con = entidad.abrir_entidad(ruta)
    try:
        assert [r[0] for r in con.execute("SELECT referencia FROM facturas_expedidas")] == ["F26_002"]
        assert ex.atrasos(con)[0]["faltan"] == ["F26_003"]
        with pytest.raises(DatoInvalido, match="va por detrás"):
            ex.expedir(con, proforma(con), usuario="david", momento=momento("2026-11-25", 12))
        assert con.execute("SELECT count(*) FROM facturas_expedidas").fetchone()[0] == 1
    finally:
        con.close()


def test_lo_que_dice_el_documento(demo):
    from cerengest import factura_documento as doc

    iniciar(demo)
    id_f = ex.expedir(demo, proforma(demo, base=100000, ret=15, suplidos=2910), usuario="david",
                      momento=momento("2026-11-25"))
    f = demo.execute("SELECT * FROM facturas_expedidas WHERE id = ?", (id_f,)).fetchone()
    d = doc.datos_plantilla(demo, f, copia=False)
    assert (d["titulo"], d["base"], d["total_factura"], d["retencion"], d["suplidos"]) == (
        "FACTURA", "1.000,00 €", "1.210,00 €", "-150,00 €", "29,10 €")
    assert (d["total_pagar_texto"], d["total_pagar"], d["iva_texto"]) == ("TOTAL A PAGAR", "1.089,10 €", "IVA 21 %")
    assert d["huella"] and not d["copia"] and doc.datos_plantilla(demo, f, copia=True)["copia"]
    id_r = ex.rectificar(demo, f["operacion_id"], forma="S", tipo="R1", motivo="Rebaja", base="100",
                         usuario="david", momento=momento("2026-11-26"))
    r = doc.datos_plantilla(demo, demo.execute("SELECT * FROM facturas_expedidas WHERE id = ?", (id_r,)).fetchone(),
                            copia=False)
    assert r["titulo"] == "FACTURA RECTIFICATIVA" and "Rectifica la factura F26_002" in r["rectifica"]
    assert (r["base"], r["total_pagar_texto"], r["total_pagar"]) == ("900,00 €", "TOTAL A FAVOR DEL CLIENTE", "106,00 €")
    assert r["diferencia"] == {"base": "-100,00 €", "iva": "-21,00 €", "retencion": "15,00 €", "total": "-106,00 €"}
