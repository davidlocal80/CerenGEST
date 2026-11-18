"""P7, tarea 4: los gastos de la vivienda salen del menú de CEREN y los recibos se marcan «de un socio»."""

import re

import pytest

from cerengest import contabilidad as cont
from cerengest import entidad
from cerengest import operaciones as op
from cerengest import recibidos as rec
from cerengest.terceros import DatoInvalido
from cerengest.web import AREAS

PDF = b"%PDF-1.4 recibo de la luz"


@pytest.fixture
def base(con, tmp_path):
    op.nuevo_socio(con, "David", 50)
    op.nuevo_socio(con, "Miguel", 50)
    return con, tmp_path / "recibidos"


def test_la_vivienda_no_esta_en_el_menu_de_contabilidad():
    opciones = {endpoint: (area, prefijos) for area, ops in AREAS for _, endpoint, prefijos, _ in ops}
    assert "vivienda" not in opciones
    area, prefijos = opciones["contabilidad_bolsas"]
    assert area == "Configuración" and "vivienda" in prefijos      # la pantalla cuelga del plan de cuentas


def test_recibo_de_la_vivienda_de_un_socio(base):
    con, raiz = base
    id_d = rec.anadir(con, raiz, "luz.pdf", PDF)
    rec.cambiar_tipo(con, id_d, "vivienda", "socio_miguel")
    d = rec.obtener(con, id_d)
    assert (d["tipo"], d["socio"]) == ("vivienda", "socio_miguel")
    assert [x["nombre_socio"] for x in rec.lista(con) if x["id"] == id_d] == ["Miguel"]
    with pytest.raises(DatoInvalido, match="Gastos de la vivienda"):
        rec.validar(con, id_d, {"total": "50", "tipo_gasto": "628"})        # no genera gasto de CEREN
    with pytest.raises(DatoInvalido):
        rec.cambiar_tipo(con, id_d, "vivienda", "banco_que_no_es_socio")
    rec.afectar_vivienda(con, "socio_miguel", "100", "20", "2026-01-01")
    rec.anotar_gasto_vivienda(con, "socio_miguel", "2026-05-01", "Luz mayo", "suministro", 5000, id_d)
    assert rec.obtener(con, id_d)["estado"] == "validado"
    assert cont.saldo(con, "6") == 0
    # volver a factura quita el socio
    id_2 = rec.anadir(con, raiz, "otra.pdf", PDF + b"2")
    rec.cambiar_tipo(con, id_2, "vivienda", "socio_david")
    rec.cambiar_tipo(con, id_2, "factura")
    assert rec.obtener(con, id_2)["socio"] is None


def test_migracion_m44_toma_el_socio_del_gasto(tmp_path, monkeypatch):
    from cerengest import esquema

    monkeypatch.setattr(esquema, "VERSION_ACTUAL", 43)
    con, _ = entidad.crear_entidad(tmp_path, "m44", "M44", "comunidad_bienes")
    con.execute("INSERT INTO gastos_vivienda (id, socio, fecha, concepto, clase, importe_cent, deducible_cent, creado)"
                " VALUES ('g1', 'socio_david', '2026-05-01', 'Luz', 'suministro', 100, 6, 'x')")
    con.execute("INSERT INTO documentos_recibidos (id, hash, nombre, ruta, tipo, estado, recibido, gasto_vivienda_id,"
                " modificado) VALUES ('d1', 'h', 'luz.pdf', 'luz.pdf', 'vivienda', 'validado', 'x', 'g1', 'x')")
    monkeypatch.setattr(esquema, "VERSION_ACTUAL", len(esquema.MIGRACIONES))
    esquema.migrar(con)
    assert con.execute("SELECT socio FROM documentos_recibidos WHERE id = 'd1'").fetchone()[0] == "socio_david"
    con.close()


def test_pantallas(base, entrar):
    from cerengest.web import crear_app

    con, raiz = base
    app = crear_app(con, carpeta_recibidos=raiz)
    c = entrar(app)
    plan = c.get("/configuracion/plan-de-cuentas").get_data(as_text=True)
    assert "/vivienda?socio=socio_david" in plan and "Gastos de su vivienda" in plan
    html = c.get("/vivienda?socio=socio_miguel").get_data(as_text=True)
    assert "Gastos de la vivienda de Miguel" in html and "Plan de cuentas" in html
    assert c.get("/vivienda?socio=nadie").status_code == 404
    id_d = rec.anadir(con, raiz, "luz.pdf", PDF)
    html = c.get(f"/recibidos/{id_d}").get_data(as_text=True)
    assert 'value="vivienda:socio_miguel"' in html
    token = re.search(r'name="_token" value="([^"]+)"', html).group(1)
    c.post(f"/recibidos/{id_d}", data={"_token": token, "accion": "tipo", "tipo": "vivienda:socio_miguel"})
    assert rec.obtener(con, id_d)["socio"] == "socio_miguel"
    assert "Vivienda de Miguel" in c.get("/recibidos").get_data(as_text=True)
