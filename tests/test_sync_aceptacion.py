"""P6 · A6: aceptación de la parte A. Dos y tres equipos de socios trabajando a la vez terminan iguales."""

import time
from datetime import date
from decimal import Decimal as D

import pytest

from cerengest import calculadora as calc
from cerengest import claves, ejercicios, entidad
from cerengest import expedientes as exp
from cerengest import operaciones as op
from cerengest import presupuestos as pres
from cerengest import sincronizacion as sync
from cerengest import sync_recepcion as recepcion
from cerengest import terceros as ter
from conftest import equipo_nuevo
from test_sincronizacion import volcado_completo


def sinc(con):
    return sync.sincronizar(con, claves.leer_de_almacen("ceren"))


def _iguales(*equipos):
    volcados = [volcado_completo(c) for c in equipos]
    for v in volcados[1:]:
        distintas = [t for t in volcados[0] if volcados[0][t] != v[t]]
        assert distintas == [], distintas


def test_dos_socios_trabajando_a_la_vez(tmp_path):
    dropbox = tmp_path / "Dropbox"
    dropbox.mkdir()
    a, recuperacion = entidad.crear_entidad(tmp_path / "pcA", "ceren", "CEREN", "comunidad_bienes")
    calc.cargar_configuracion_inicial(a)
    op.cambiar_bolsa(a, "banco", nombre="Banco principal")
    op.nuevo_socio(a, "Socia A", 50)
    op.nuevo_socio(a, "Socio B", 50)
    sync.vincular(a, dropbox, "david", nombre_dispositivo="Estudio")
    sinc(a)
    equipo_nuevo()
    b = entidad.unirse_a_entidad(tmp_path / "pcB", dropbox, "ceren", recuperacion, "miguel", "Portátil")
    sinc(a)

    # A: cliente, expediente y presupuesto; B, a la vez y sin conexión: un gasto y un cliente
    cliente = ter.crear_tercero(a, codigo="C_001", nombre="Comunidad Calle Real 3", nif="H18000000", es_cliente=1)
    e = exp.crear_expediente(a, "E26_001", "ITE Calle Real 3", cliente_id=cliente, categoria=None)
    p = pres.crear(a, e, calc.Entrada(tipo="CEE_UNIFAM", modo="precio", km_ida=D(8)), fecha="2026-03-01")
    pres.enviar(a, p, "2026-03-02")
    op.apuntar(b, "gasto_factura", {"fecha": "2026-03-05", "concepto": "Papelería", "total": "48,40",
                                    "iva_pct": "21", "tipo_gasto": "600", "grupo": "comunes", "banco": "banco"})
    ter.crear_tercero(b, codigo="C_002", nombre="Proveedor de papel", es_proveedor=1)
    sinc(a); sinc(b); sinc(a)

    # B acepta el presupuesto y factura; A cobra; los dos tocan el mismo cliente (campos distintos)
    pres.aceptar(b, p, "2026-03-10")
    factura = op.apuntar(b, "factura_emitida", {"fecha": "2026-03-15", "numero": "F26_001", "expediente": e,
                                                "tercero": cliente, "base": "141,24", "iva_pct": "21"})
    ter.modificar_tercero(a, cliente, telefono="958000000")
    ter.modificar_tercero(b, cliente, email="administrador@example.com")
    sinc(b); sinc(a)
    op.apuntar(a, "cobro", {"fecha": "2026-03-20", "factura": factura, "banco": "banco"})
    sinc(a); sinc(b)

    # cierre de 2025 en A
    ejercicios.cerrar(a, 2025, hoy=date(2026, 2, 1))
    sinc(a); sinc(b); sinc(a)

    _iguales(a, b)
    assert ejercicios.estado(b, 2025) == "cerrado"
    fila = b.execute("SELECT telefono, email FROM terceros WHERE id = ?", (cliente,)).fetchone()
    assert tuple(fila) == ("958000000", "administrador@example.com")
    assert recepcion.avisos(a) == [] and recepcion.avisos(b) == []
    a.close()
    b.close()


def test_tres_equipos_y_dropbox_parado(tmp_path):
    dropbox = tmp_path / "Dropbox"
    dropbox.mkdir()
    a, recuperacion = entidad.crear_entidad(tmp_path / "pcA", "ceren", "CEREN", "comunidad_bienes")
    sync.vincular(a, dropbox, "david")
    sinc(a)
    equipo_nuevo()
    b = entidad.unirse_a_entidad(tmp_path / "pcB", dropbox, "ceren", recuperacion, "miguel")
    equipo_nuevo()
    c = entidad.unirse_a_entidad(tmp_path / "pcC", dropbox, "ceren", recuperacion, "david", "Casa")
    for i, con in enumerate((a, b, c)):
        ter.crear_tercero(con, codigo=f"C_{i}00", nombre=f"Del equipo {i}")
    for con in (a, b, c, a, b):
        sinc(con)
    _iguales(a, b, c)

    # Dropbox parado: se sigue trabajando y, al volver, todo llega
    dropbox.rename(tmp_path / "Dropbox-parado")
    ter.crear_tercero(b, codigo="C_999", nombre="Sin conexión")
    with pytest.raises(sync.ErrorSincronizacion, match="No se encuentra"):
        sinc(b)
    (tmp_path / "Dropbox-parado").rename(dropbox)
    for con in (b, a, c):
        sinc(con)
    _iguales(a, b, c)
    assert c.execute("SELECT 1 FROM terceros WHERE codigo = 'C_999'").fetchone()
    for con in (a, b, c):
        con.close()


def test_un_equipo_no_aplica_dos_veces_lo_mismo(tmp_path):
    """Leer otra vez desde una lectura anterior (p. ej. tras una foto) no cambia nada: lo aplicado no se repite."""
    dropbox = tmp_path / "Dropbox"
    dropbox.mkdir()
    a, recuperacion = entidad.crear_entidad(tmp_path / "pcA", "ceren", "CEREN", "comunidad_bienes")
    sync.vincular(a, dropbox, "david")
    sinc(a)
    equipo_nuevo()
    b = entidad.unirse_a_entidad(tmp_path / "pcB", dropbox, "ceren", recuperacion, "miguel")
    ter.crear_tercero(a, codigo="C_001", nombre="Uno")
    sinc(a); sinc(b)
    antes = volcado_completo(b)
    b.execute("DELETE FROM sync_lecturas")
    time.sleep(0.002)
    assert sinc(b).recibidos == 0
    assert volcado_completo(b) == antes
    a.close()
    b.close()
