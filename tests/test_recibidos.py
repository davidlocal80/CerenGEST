"""Fase 6: bandeja de facturas y tickets recibidos, reglas de tickets y comidas, vivienda afecta y rutas del equipo."""

import json

import pytest

from cerengest import contabilidad as cont
from cerengest import equipo
from cerengest import operaciones as op
from cerengest import recibidos as rec
from cerengest import terceros as ter
from cerengest.terceros import DatoInvalido

PDF = b"%PDF-1.4 factura de prueba"


@pytest.fixture
def base(con, tmp_path):
    op.nuevo_banco(con, "Arquia")
    op.nuevo_socio(con, "David", 50)
    op.nuevo_socio(con, "Miguel", 50)
    prov = ter.crear_tercero(con, nombre="Telefonía S.A.", nif="A12345674", es_proveedor=1)
    return con, tmp_path / "recibidos", prov


def _gasto(prov, **extra):
    d = {"fecha": "2026-05-10", "tercero": prov, "concepto": "Teléfono mayo", "total": "121", "iva_pct": "21",
         "ret_pct": "0", "tipo_gasto": "628", "grupo": "comunes", "banco": "banco_arquia"}
    d.update(extra)
    return d


def test_bandeja_sin_duplicados_y_carpeta_de_entrada(base):
    con, raiz, prov = base
    id_d = rec.anadir(con, raiz, "factura mayo.pdf", PDF)
    doc = rec.obtener(con, id_d)
    assert doc["estado"] == "pendiente" and rec.archivo_de(raiz, doc).read_bytes() == PDF
    with pytest.raises(DatoInvalido, match="ya está en la bandeja"):
        rec.anadir(con, raiz, "otra copia.pdf", PDF)
    with pytest.raises(DatoInvalido, match="no admitido"):
        rec.anadir(con, raiz, "nota.txt", b"hola")
    entrada = raiz / "Entrada"
    entrada.mkdir(parents=True, exist_ok=True)
    (entrada / "ticket.jpg").write_bytes(b"\xff\xd8 foto")
    (entrada / "repetida.pdf").write_bytes(PDF)
    r = rec.recoger_entrada(con, raiz)
    assert r["nuevos"] == 1 and r["repetidos"] == ["repetida.pdf"]
    assert not (entrada / "ticket.jpg").exists() and (entrada / "Repetidos" / "repetida.pdf").exists()


def test_validar_aprender_del_proveedor_y_deshacer(base):
    con, raiz, prov = base
    id_d = rec.anadir(con, raiz, "f1.pdf", PDF)
    id_op = rec.validar(con, id_d, _gasto(prov, socio_imputado="socio_david"))
    doc = rec.obtener(con, id_d)
    assert doc["estado"] == "validado" and doc["operacion_id"] == id_op
    assert json.loads(con.execute("SELECT datos FROM operaciones WHERE id = ?", (id_op,)).fetchone()[0])["documento"] == id_d
    # la siguiente factura del mismo proveedor viene con lo de la última vez
    id_d2 = rec.anadir(con, raiz, "f2.pdf", PDF + b"2")
    prop = rec.propuesta(con, rec.obtener(con, id_d2), prov)
    assert prop["tipo_gasto"] == "628" and prop["banco"] == "banco_arquia" and prop["socio_imputado"] == "socio_david"
    # si se deshace el gasto, el documento vuelve a estar por revisar
    op.deshacer(con, id_op, "prueba")
    assert rec.obtener(con, id_d)["estado"] == "pendiente"


def test_subcarpeta_por_trimestre(base):
    from datetime import date

    con, raiz, prov = base
    assert rec.carpeta_trimestre("2026-01-31") == "FR_2026_1T" and rec.carpeta_trimestre("2026-12-01") == "FR_2026_4T"
    # llega en noviembre: va al trimestre del día de llegada
    id_d = rec.anadir(con, raiz, "f.pdf", PDF, hoy=date(2026, 11, 15))
    assert rec.obtener(con, id_d)["ruta"].startswith("FR_2026_4T/")
    # al validar con fecha de mayo, pasa a FR_2026_2T
    rec.validar(con, id_d, _gasto(prov), raiz=raiz)
    doc = rec.obtener(con, id_d)
    assert doc["ruta"].startswith("FR_2026_2T/") and rec.archivo_de(raiz, doc).read_bytes() == PDF
    assert not any((raiz / "FR_2026_4T").iterdir())
    # los archivados antes por años se ordenan al abrir la bandeja
    viejo = raiz / "2025" / "antiguo.pdf"
    viejo.parent.mkdir(parents=True)
    viejo.write_bytes(b"%PDF antiguo")
    id_v = rec.anadir(con, raiz, "antiguo.pdf", b"%PDF antiguo", hoy=date(2025, 8, 1))
    con.execute("UPDATE documentos_recibidos SET ruta = '2025/antiguo.pdf', lectura = ? WHERE id = ?",
                (json.dumps({"fecha": "2025-08-01"}), id_v))
    assert rec.ordenar_por_trimestre(con, raiz) == 1
    assert rec.obtener(con, id_v)["ruta"] == "FR_2025_3T/antiguo.pdf" and (raiz / "FR_2025_3T" / "antiguo.pdf").exists()


def test_ticket_sin_nif_no_deduce_iva(base):
    con, _, prov = base
    plan = op.preparar(con, "gasto_factura", _gasto(prov, justificante="ticket", tipo_gasto="600"))
    cuentas = {l.cuenta: l.debe_cent for l in plan.lineas if l.debe_cent}
    assert cuentas == {"600": 12100}                       # el IVA va al gasto
    plan = op.preparar(con, "gasto_factura", _gasto(prov, justificante="ticket_nif", tipo_gasto="600"))
    assert {l.cuenta: l.debe_cent for l in plan.lineas if l.debe_cent} == {"600": 10000, "472": 2100}


def test_comida_con_clientes_iva_no_deducible_y_limite_del_1(base):
    con, _, prov = base
    op.apuntar(con, "factura_emitida", {"fecha": "2026-03-01", "numero": "F26_001", "tercero": prov,
                                        "base": "10.000", "iva_pct": "21", "ret_pct": "0"})
    plan = op.preparar(con, "gasto_factura", _gasto(prov, tipo_gasto="6291", total="242"))   # 200 + IVA
    assert {l.cuenta: l.debe_cent for l in plan.lineas if l.debe_cent} == {"6291": 24200}
    assert plan.datos_extra["importe_no_deducible"] == 24200 - 10000        # límite: 1 % de 10.000 = 100 €


def test_factura_a_nombre_de_un_socio_no_deduce_el_iva(base):
    """Deduce quien figura como destinatario: con la factura a nombre de un socio, el IVA va entero al gasto."""
    con, _, prov = base
    plan = op.preparar(con, "gasto_factura", _gasto(prov, socio_imputado="socio_david"))
    assert {l.cuenta: l.debe_cent for l in plan.lineas if l.debe_cent} == {"628": 12100}        # sin 472
    assert ("IVA no deducible: la factura va a nombre de un socio", 2100) in plan.detalle
    # la misma factura a nombre de CEREN sí lo deduce
    plan = op.preparar(con, "gasto_factura", _gasto(prov))
    assert {l.cuenta: l.debe_cent for l in plan.lineas if l.debe_cent} == {"628": 10000, "472": 2100}
    # en una comida en viaje el socio es quien comió, no el destinatario: manda el justificante
    comida = _gasto(prov, tipo_gasto="6292", total="22", iva_pct="10", socio_imputado="socio_david",
                    pago_electronico="1")
    plan = op.preparar(con, "gasto_factura", comida)
    assert {l.cuenta: l.debe_cent for l in plan.lineas if l.debe_cent} == {"6292": 2000, "472": 200}


def test_comida_en_viaje_de_trabajo(base):
    con, _, prov = base
    efectivo = op.preparar(con, "gasto_factura", _gasto(prov, tipo_gasto="6292", total="22", iva_pct="10", socio_imputado="socio_david"))
    assert efectivo.datos_extra["importe_no_deducible"] == 2000             # en efectivo: nada
    d = _gasto(prov, tipo_gasto="6292", total="22", iva_pct="10", socio_imputado="socio_david", pago_electronico="1")
    assert op.preparar(con, "gasto_factura", d).datos_extra["importe_no_deducible"] == 0
    op.apuntar(con, "gasto_factura", d)
    # la segunda comida del mismo día pasa del límite de 26,67 €
    plan = op.preparar(con, "gasto_factura", d)
    assert plan.datos_extra["importe_no_deducible"] == 2000 + 2000 - 2667
    # con pernocta el límite es 53,34 €
    plan = op.preparar(con, "gasto_factura", {**d, "pernocta": "1"})
    assert plan.datos_extra["importe_no_deducible"] == 0
    # otro socio el mismo día tiene su propio límite
    plan = op.preparar(con, "gasto_factura", {**d, "socio_imputado": "socio_miguel"})
    assert plan.datos_extra["importe_no_deducible"] == 0


def test_vivienda_afecta(base):
    con, raiz, _ = base
    with pytest.raises(DatoInvalido, match="vivienda afecta"):
        rec.parte_deducible(con, "socio_david", "2026-05-01", "suministro", 10000)
    rec.afectar_vivienda(con, "socio_david", "100", "15", "2026-01-01")
    assert rec.parte_deducible(con, "socio_david", "2026-05-01", "suministro", 10000) == 450    # 30 % × 15 %
    assert rec.parte_deducible(con, "socio_david", "2026-05-01", "inmueble", 10000) == 1500     # 15 %
    id_d = rec.anadir(con, raiz, "luz.pdf", PDF, tipo="vivienda")
    rec.anotar_gasto_vivienda(con, "socio_david", "2026-05-01", "Luz mayo", "suministro", 8000, id_d)
    assert rec.obtener(con, id_d)["estado"] == "validado"
    assert rec.resumen_vivienda(con, 2026) == [{"socio": "socio_david", "suministro": 8000, "inmueble": 0,
                                               "deducible": 360, "comunidad": 0, "n": 1}]   # (P15) sin reparto
    assert cont.saldo(con, "6") == 0                        # no es gasto de CEREN


def test_rutas_del_equipo(tmp_path, monkeypatch):
    monkeypatch.setenv("CERENGEST_EQUIPO", str(tmp_path / "equipo.json"))
    assert not equipo.configurado() and equipo.leer()["datos"] == equipo.RAIZ / "datos"
    with pytest.raises(DatoInvalido, match="ruta completa"):
        equipo.guardar({"recibidos": "Dropbox/CerenGEST"})
    rutas = equipo.guardar({"recibidos": str(tmp_path / "Dropbox" / "Recibidos")})
    assert equipo.configurado() and rutas["recibidos"] == tmp_path / "Dropbox" / "Recibidos"
    assert rutas["recibidos"].is_dir() and rutas["copias"] == equipo.RAIZ / "copias"


def test_facturas_recurrentes_que_faltan(base):
    from datetime import date

    from cerengest import recurrentes

    con, _, prov = base
    for mes in range(3, 9):                      # marzo a agosto, hacia el día 6
        op.apuntar(con, "gasto_factura", _gasto(prov, fecha=f"2026-{mes:02d}-06", concepto="Fibra"))
    # gasto suelto e irregular: no avisa
    op.apuntar(con, "gasto_sin_factura", {"fecha": "2026-04-10", "concepto": "Visado COAL", "total": "14",
                                          "tipo_gasto": "629", "grupo": "comunes", "banco": "banco_arquia"})
    assert recurrentes.faltan(con, date(2026, 9, 10)) == []            # aún dentro del margen
    avisos = recurrentes.faltan(con, date(2026, 10, 20))
    assert [(a["proveedor"], a["periodo"], a["cada"]) for a in avisos] == [
        ("Telefonía S.A.", "2026-09", "mensual"), ("Telefonía S.A.", "2026-10", "mensual")]
    recurrentes.ignorar(con, avisos[0]["clave"], "2026-09")
    assert [a["periodo"] for a in recurrentes.faltan(con, date(2026, 10, 20))] == ["2026-10"]
