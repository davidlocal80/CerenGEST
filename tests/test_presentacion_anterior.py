"""P7, tarea 8: registrar una presentación hecha fuera de CerenGEST."""

import re

import pytest

from cerengest import modelos as md
from cerengest import operaciones as op
from cerengest.contabilidad import Linea, registrar_asiento
from cerengest.terceros import DatoInvalido


@pytest.fixture
def base(con):
    op.nuevo_banco(con, "Arquia")
    return con


def test_303_anterior_bloquea_y_pasa_lo_pendiente_de_compensar(base):
    con = base
    id_p = md.registrar_anterior(con, "303", 2025, "4T", "3030000000001", "2026-01-28", "-350,40", "350,40")
    p = md.vigente(con, "303", 2025, "4T")
    assert p["id"] == id_p and p["estado"] == "presentado" and p["justificante"] == "3030000000001"
    assert md.resumen(con, 2025)[3]["estado"] == "presentado"
    # bloquea sus cuentas en ese periodo
    with pytest.raises(DatoInvalido, match="ya está presentado"):
        registrar_asiento(con, "2025-11-10", "IVA olvidado", [Linea("472", debe_cent=100), Linea("5721", haber_cent=100)])
    registrar_asiento(con, "2025-11-10", "Otra cosa", [Linea("629", debe_cent=100), Linea("5721", haber_cent=100)])
    # lo pendiente de compensar llega al 303 del 1T y al 390 de 2026
    assert op.pendiente_compensar(con, "2026-1T") == 35040
    assert md.borrador(con, "303", 2026, "1T").casillas["110"] == 35040
    assert md.borrador(con, "390", 2026, "0A").casillas["85"] == 0          # sin IVA a pagar, no se aplica nada
    # sin fichero ni asiento de pago, y no se rectifica desde aquí
    assert con.execute("SELECT count(*) FROM operaciones").fetchone()[0] == 0     # no apunta ninguna operación
    with pytest.raises(DatoInvalido, match="fuera de CerenGEST"):
        md.abrir_rectificacion(con, id_p, "prueba")
    with pytest.raises(DatoInvalido, match="ya está registrado"):
        md.registrar_anterior(con, "303", 2025, "4T", "3030000000002", "2026-01-29", "0")


def test_compensacion_anterior_se_aplica_en_el_303_siguiente(base):
    con = base
    md.registrar_anterior(con, "303", 2025, "4T", "3030000000001", "2026-01-28", "-100", "100")
    from cerengest import terceros as ter

    cliente = ter.crear_tercero(con, nombre="Cliente", es_cliente=1)
    op.apuntar(con, "factura_emitida", {"fecha": "2026-02-10", "numero": "F26_001", "tercero": cliente, "base": "1000",
                                        "iva_pct": "21"})
    c = md.borrador(con, "303", 2026, "1T").casillas
    assert (c["110"], c["78"], c["87"]) == (10000, 10000, 0)
    assert c["71"] == 21000 - 10000
    assert md.borrador(con, "390", 2026, "0A").casillas["85"] == 10000


def test_otros_modelos_y_errores(base):
    con = base
    md.registrar_anterior(con, "111", 2026, "1T", "1110000000001", "2026-04-15", "450")
    assert md.vigente(con, "111", 2026, "1T")["estado"] == "presentado"
    md.registrar_anterior(con, "390", 2025, "0A", "3900000000001", "2026-01-30", "0")
    with pytest.raises(DatoInvalido, match="13 cifras"):
        md.registrar_anterior(con, "303", 2026, "1T", "123", "2026-04-15", "0")
    with pytest.raises(DatoInvalido, match="anterior al final"):
        md.registrar_anterior(con, "303", 2026, "1T", "3030000000003", "2026-03-15", "0")
    with pytest.raises(DatoInvalido, match="Periodo"):
        md.registrar_anterior(con, "390", 2025, "1T", "3900000000002", "2026-01-30", "0")


def test_pantalla(base, entrar):
    from cerengest.web import crear_app

    c = entrar(crear_app(base))
    html = c.get("/contabilidad/modelos/303/2025/4T").get_data(as_text=True)
    assert "¿Se presentó fuera de CerenGEST?" in html and "a_compensar" in html
    token = re.search(r'name="_token" value="([^"]+)"', html).group(1)
    c.post("/contabilidad/modelos/303/2025/4T", data={"_token": token, "accion": "anterior",
                                                      "justificante": "3030000000001", "fecha": "2026-01-28",
                                                      "resultado": "-10", "a_compensar": "10"})
    html = c.get("/contabilidad/modelos/303/2025/4T").get_data(as_text=True)
    assert "Presentado fuera de CerenGEST" in html and "Abrir para rectificar" not in html
    assert "¿Se presentó fuera de CerenGEST?" not in html
