"""P10: vencimientos, deuda por antigüedad, reclamaciones, por facturar y saldo a favor del cliente."""

import email
import re
from datetime import date

import pytest

from cerengest import cobros
from cerengest import entidad
from cerengest import expedientes as exp
from cerengest import operaciones as op
from cerengest import terceros as ter
from cerengest.contabilidad import Linea, registrar_asiento
from cerengest.terceros import DatoInvalido
from test_hitos import edificacion  # noqa: F401  (fixture)

HOY = date(2026, 6, 30)


@pytest.fixture
def base(con):
    op.nuevo_banco(con, "Arquia")
    con.execute("INSERT OR REPLACE INTO metadatos (clave, valor) VALUES ('nombre', 'CEREN Arquitectura C.B.'),"
                " ('iban', 'ES91 2100 0418 4502 0005 1332'), ('email', 'estudio@example.com')")
    a = ter.crear_tercero(con, nombre="Comunidad Calle Ancha 3", email="presidente@example.com", es_cliente=1,
                          dias_pago="60")
    b = ter.crear_tercero(con, nombre="Particular", es_cliente=1)
    return con, {"a": a, "b": b}


def _factura(con, numero, fecha, cliente, base="1000", **extra):
    return op.apuntar(con, "factura_emitida", {"fecha": fecha, "numero": numero, "tercero": cliente, "base": base,
                                               "iva_pct": "21", **extra})


def test_vencimiento_por_dias_de_pago_o_escrito(base):
    con, t = base
    f1 = _factura(con, "F26_001", "2026-03-01", t["a"])               # 60 días
    f2 = _factura(con, "F26_002", "2026-03-01", t["b"])               # 30 por defecto
    f3 = _factura(con, "F26_003", "2026-03-01", t["b"], vencimiento="2026-03-15")
    venc = {p["factura"]["id"]: p["vencimiento"] for p in cobros.pendientes_con_vencimiento(con, HOY)}
    assert venc == {f1: "2026-04-30", f2: "2026-03-31", f3: "2026-03-15"}
    with pytest.raises(DatoInvalido, match="anterior"):
        op.preparar(con, "factura_emitida", {"fecha": "2026-03-01", "numero": "F26_009", "tercero": t["b"],
                                             "base": "1", "vencimiento": "2026-02-01"})
    with pytest.raises(DatoInvalido, match="Días de pago"):
        ter.modificar_tercero(con, t["b"], dias_pago="mucho")


def test_deuda_por_antiguedad_cuadra_con_la_430(base):
    con, t = base
    _factura(con, "F26_001", "2026-06-20", t["a"])                     # sin vencer
    _factura(con, "F26_002", "2026-05-01", t["b"])                     # vence 31/05: 30 días
    _factura(con, "F26_003", "2026-02-01", t["b"])                     # vence 03/03: 119 días
    id_4 = _factura(con, "F26_004", "2026-04-15", t["b"])              # vence 15/05: 46 días, cobrada en parte
    op.apuntar(con, "cobro", {"fecha": "2026-06-01", "factura": id_4, "importe": "1000", "banco": "banco_arquia"})
    d = cobros.deuda(con, HOY)
    assert d["tramos"] == {"sin_vencer": 121000, "1_30": 121000, "31_60": 21000, "61_90": 0, "mas_90": 121000}
    assert d["total"] == 384000 and d["vencido"] == 263000
    assert d["saldo_430"] == d["total"] and d["otros"] == 0
    assert [c["nombre"] for c in d["clientes"]] == ["Particular", "Comunidad Calle Ancha 3"]
    # un saldo inicial sin factura se enseña aparte
    registrar_asiento(con, "2025-12-31", "Saldo inicial", [Linea("430", debe_cent=5000), Linea("100", haber_cent=5000)])
    assert cobros.deuda(con, HOY)["otros"] == 5000


def test_reclamacion_en_borrador_eml(base):
    con, t = base
    id_f = _factura(con, "F26_001", "2026-03-01", t["a"])              # vence 30/04
    with pytest.raises(DatoInvalido, match="aún no ha vencido"):
        cobros.preparar_reclamacion(con, id_f, hoy=date(2026, 4, 1))
    id_r, nombre, contenido = cobros.preparar_reclamacion(con, id_f, nota="llamado al presidente", hoy=HOY)
    assert nombre == "reclamacion_F26_001_1.eml"
    correo = email.message_from_bytes(contenido)
    assert correo["X-Unsent"] == "1" and correo["To"] == "presidente@example.com"
    assert correo["Subject"] == "Factura F26_001 pendiente de pago"
    cuerpo = correo.get_payload(decode=True).decode("utf-8")
    assert "1.210,00 €" in cuerpo and "30/04/2026" in cuerpo and "ES91 2100" in cuerpo and "CEREN" in cuerpo
    (p,) = cobros.pendientes_con_vencimiento(con, HOY)
    assert p["siguiente_nivel"] == 2
    cobros.guardar_plantilla(con, 2, "Aviso {factura}", "Van {dias} días, {cliente}.")
    _, _, c2 = cobros.preparar_reclamacion(con, id_f, hoy=HOY)
    correo = email.message_from_bytes(c2)
    assert correo["Subject"] == "Aviso F26_001"
    assert correo.get_payload(decode=True).decode("utf-8").strip() == "Van 61 días, Comunidad Calle Ancha 3."
    with pytest.raises(DatoInvalido, match="hueco"):
        cobros.guardar_plantilla(con, 3, "Aviso {facturita}", "x")
    assert [r["nivel"] for r in cobros.historial(con, t["a"])] == [2, 1]


def test_por_facturar(edificacion):
    from cerengest import presupuestos as pres
    from cerengest import proformas

    con, e, p = edificacion
    pres.aceptar(con, p, "2027-03-01")
    pf = proformas.crear(con, e, concepto="Anticipo", base_cent=30000)
    r = cobros.por_facturar(con, date(2027, 4, 20))
    assert [h["hito"] for h in r["hitos"]] == ["Provisión de fondos", "Proyecto básico"]   # 01/03 y 12/04
    assert [x["id"] for x in r["proformas"]] == [pf] and r["n"] == 3


def test_saldo_a_favor_se_aplica_o_se_devuelve(base):
    con, t = base
    a1 = _factura(con, "F26_001", "2026-03-01", t["a"])
    op.apuntar(con, "cobro", {"fecha": "2026-03-10", "factura": a1, "banco": "banco_arquia"})
    op.apuntar(con, "rectificativa_emitida", {"fecha": "2026-03-20", "factura": a1, "numero": "R26_001",
                                              "base": "200"})              # 242 a favor del cliente
    a2 = _factura(con, "F26_002", "2026-04-01", t["a"], base="100")       # 121 pendientes
    (fav,) = op.facturas_a_favor(con)
    assert fav["id"] == a1 and fav["a_favor"] == 24200
    id_ap = op.apuntar(con, "aplicar_saldo_favor", {"fecha": "2026-04-05", "origen": a1, "factura": a2})
    assert op.pendientes(con, "factura_emitida") == []
    assert op.facturas_a_favor(con)[0]["a_favor"] == 24200 - 12100
    otro = _factura(con, "F26_003", "2026-04-01", t["b"])
    with pytest.raises(DatoInvalido, match="mismo cliente"):
        op.preparar(con, "aplicar_saldo_favor", {"fecha": "2026-04-05", "origen": a1, "factura": otro})
    with pytest.raises(DatoInvalido, match="a su favor 121,00"):
        op.preparar(con, "devolver_saldo_favor", {"fecha": "2026-04-06", "origen": a1, "importe": "200",
                                                  "banco": "banco_arquia"})
    op.apuntar(con, "devolver_saldo_favor", {"fecha": "2026-04-06", "origen": a1, "banco": "banco_arquia"})
    assert op.facturas_a_favor(con) == []
    assert cobros.deuda(con, HOY)["a_favor"] == []
    with pytest.raises(DatoInvalido, match="deshaz antes"):
        op.deshacer(con, a1)
    with pytest.raises(DatoInvalido, match="cobros o pagos"):
        op.deshacer(con, a2)
    op.deshacer(con, id_ap)
    assert [p for _, p in op.pendientes(con, "factura_emitida") if _["id"] == a2] == [12100]


def test_migracion_m48(tmp_path, monkeypatch):
    from cerengest import esquema

    monkeypatch.setattr(esquema, "VERSION_ACTUAL", 47)
    con, _ = entidad.crear_entidad(tmp_path, "m48", "M48", "comunidad_bienes")
    id_t = ter.crear_tercero(con, nombre="Antes de M48", es_cliente=1)
    monkeypatch.setattr(esquema, "VERSION_ACTUAL", len(esquema.MIGRACIONES))
    esquema.migrar(con)
    assert con.execute("SELECT dias_pago FROM terceros WHERE id = ?", (id_t,)).fetchone()[0] is None
    assert con.execute("SELECT count(*) FROM reclamaciones").fetchone()[0] == 0
    con.close()


def test_pantallas(base, entrar):
    from cerengest.web import crear_app

    con, t = base
    id_f = _factura(con, "F26_001", "2026-01-10", t["a"])
    c = entrar(crear_app(con))
    html = c.get("/contabilidad/cobros").get_data(as_text=True)
    assert "Por antigüedad" in html and "F26_001" in html and "Preparar reclamación" in html
    assert "vencida" in c.get("/").get_data(as_text=True)
    token = re.search(r'name="_token" value="([^"]+)"', html).group(1)
    r = c.post("/contabilidad/cobros/reclamar", data={"_token": token, "factura": id_f, "nivel": "1"})
    assert r.status_code == 200 and r.mimetype == "message/rfc822"
    assert "attachment" in r.headers["Content-Disposition"] and r.headers["Content-Security-Policy"] == "sandbox"
    assert "Reclamaciones de cobro" in c.get(f"/terceros/{t['a']}").get_data(as_text=True)
    c.post("/contabilidad/cobros", data={"_token": token, "nivel": "1", "asunto": "Hola {factura}", "cuerpo": "x"})
    assert cobros.plantilla(con, 1) == ("Hola {factura}", "x")
    html = c.get("/contabilidad/operacion/aplicar_saldo_favor").get_data(as_text=True)
    assert "Factura con saldo a favor" in html
