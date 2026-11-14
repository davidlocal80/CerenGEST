from datetime import date

import pytest

from cerengest import contabilidad as cont
from cerengest import ejercicios as ej
from cerengest import operaciones as op
from cerengest import terceros as ter
from cerengest.terceros import DatoInvalido

HOY = date(2027, 2, 15)


@pytest.fixture
def ceren(con):
    op.nuevo_banco(con, "Arquia")
    op.nuevo_socio(con, "David", 50)
    op.nuevo_socio(con, "Miguel", 50)
    return con


def _tercero(con, nombre, **tipo):
    fila = con.execute("SELECT id FROM terceros WHERE nombre = ?", (nombre,)).fetchone()
    return fila[0] if fila else ter.crear_tercero(con, nombre=nombre, **tipo)


def _factura(con, fecha, base="1.000,00"):
    n = con.execute("SELECT count(*) FROM operaciones").fetchone()[0]
    return op.apuntar(con, "factura_emitida", {"fecha": fecha, "numero": f"F{n}", "base": base, "iva_pct": "21",
                                               "ret_pct": "0", "tercero": _tercero(con, "Cliente", es_cliente=1)})


def _gasto(con, fecha, base="300,01"):
    return op.apuntar(con, "gasto_factura", {"fecha": fecha, "concepto": "Luz", "lineas": f"{base}:21", "total": "",
                                             "iva_pct": "21", "ret_pct": "0", "tipo_gasto": "628", "grupo": "comunes",
                                             "banco": "banco_arquia",
                                             "tercero": _tercero(con, "Iberdrola", es_proveedor=1)})


def _ganado(con, anio):
    return next(s for s in op.saldos(con, anio) if s["codigo"] == "ingresos")["importe"]


def test_no_se_cierra_un_anio_sin_terminar(ceren):
    with pytest.raises(DatoInvalido, match="no ha terminado"):
        ej.cerrar(ceren, 2026, hoy=date(2026, 12, 31))


def test_cierre_regulariza_reparte_y_bloquea(ceren):
    _factura(ceren, "2026-03-01")
    _gasto(ceren, "2026-05-01")
    p = ej.cerrar(ceren, 2026, hoy=HOY)
    assert p["resultado"] == 100000 - 30001
    assert [r["importe"] for r in p["reparto"]] == [35000, 34999]   # el céntimo del redondeo, al último
    assert cont.saldo(ceren, "6") == 0 and cont.saldo(ceren, "7") == 0 and cont.saldo(ceren, "129") == 0
    assert cont.saldo(ceren, "5571") == -35000 and cont.saldo(ceren, "5572") == -34999
    # Lo ganado en el año se sigue viendo aunque esté regularizado.
    assert _ganado(ceren, 2026) == 100000 and ej.resultado(ceren, 2026) == 69999
    with pytest.raises(DatoInvalido, match="cerrado"):
        _factura(ceren, "2026-12-30")
    with pytest.raises(DatoInvalido, match="cerrado"):
        _factura(ceren, "2025-06-01")
    _factura(ceren, "2027-01-10")                                     # el año siguiente sigue abierto
    assert ej.anios(ceren, HOY)[1] == {"anio": 2026, "estado": "cerrado", "resultado": 69999, "descuadre": False}


def test_los_asientos_del_cierre_no_se_deshacen_sueltos(ceren):
    _factura(ceren, "2026-03-01")
    ej.cerrar(ceren, 2026, hoy=HOY)
    reg = ceren.execute("SELECT id FROM operaciones WHERE tipo = 'regularizacion'").fetchone()[0]
    with pytest.raises(DatoInvalido, match="reabre"):
        op.deshacer(ceren, reg)


def test_reabrir_deshace_el_cierre_y_se_puede_volver_a_cerrar(ceren):
    _factura(ceren, "2026-03-01")
    ej.cerrar(ceren, 2026, hoy=HOY)
    with pytest.raises(DatoInvalido, match="por qué"):
        ej.reabrir(ceren, 2026, "")
    ej.reabrir(ceren, 2026, "Falta una factura de diciembre")
    assert ej.estado(ceren, 2026) == "abierto"
    assert cont.saldo(ceren, "7") == -100000 and cont.saldo(ceren, "557") == 0
    _factura(ceren, "2026-12-20", "500")
    p = ej.cerrar(ceren, 2026, hoy=HOY)
    assert p["resultado"] == 150000 and _ganado(ceren, 2026) == 150000
    assert cont.saldo(ceren, "5571") == -75000
    assert [h["accion"] for h in ej.historial(ceren, 2026)] == ["cierre", "reapertura", "cierre"]


def test_orden_de_cierres_y_reaperturas(ceren):
    _factura(ceren, "2025-03-01")
    _factura(ceren, "2026-03-01")
    with pytest.raises(DatoInvalido, match="Cierra antes 2025"):
        ej.cerrar(ceren, 2026, hoy=HOY)
    ej.cerrar(ceren, 2025, hoy=HOY)
    ej.cerrar(ceren, 2026, hoy=HOY)
    with pytest.raises(DatoInvalido, match="Reabre antes 2026"):
        ej.reabrir(ceren, 2025, "error")


def test_participaciones_incompletas_impiden_repartir(ceren):
    op.cambiar_bolsa(ceren, "socio_miguel", participacion="40")
    _factura(ceren, "2026-03-01")
    with pytest.raises(DatoInvalido, match="90 %"):
        ej.cerrar(ceren, 2026, hoy=HOY)


def test_sin_socios_el_resultado_queda_en_la_129(con):
    op.nuevo_banco(con, "Arquia")
    _factura(con, "2026-03-01")
    ej.cerrar(con, 2026, hoy=HOY)
    assert cont.saldo(con, "129") == -100000


def test_avisos_antes_de_cerrar(ceren):
    _factura(ceren, "2026-03-01")
    p = ej.preparar_cierre(ceren, 2026, HOY)
    assert not p["bloqueos"]
    assert any("303" in a and "1T" in a for a in p["avisos"])
    assert any("sin cobrar" in a for a in p["avisos"])


def test_apunte_llegado_tras_el_cierre_se_detecta(ceren):
    _factura(ceren, "2026-03-01")
    ej.cerrar(ceren, 2026, hoy=HOY)
    # Simula un apunte de otro equipo sin conexión que llega después del cierre.
    ceren.execute("DELETE FROM ejercicios")
    _factura(ceren, "2026-06-01")
    cont.cerrar_ejercicio(ceren, 2026)
    assert ej.anios(ceren, HOY)[1]["descuadre"] is True


def test_gasto_a_nombre_de_un_socio_no_cambia_el_reparto(ceren):
    _factura(ceren, "2026-03-01")                                   # 1.000 de ingresos
    op.apuntar(ceren, "gasto_sin_factura", {"fecha": "2026-04-01", "concepto": "Cuota COAL David", "total": "200",
                                             "tipo_gasto": "629", "grupo": "comunes", "banco": "banco_arquia",
                                             "socio_imputado": "socio_david"})
    p = ej.preparar_cierre(ceren, 2026, HOY)
    assert p["resultado"] == 80000
    assert [(r["socio"], r["importe"]) for r in p["reparto"]] == [("David", 40000), ("Miguel", 40000)]
    ej.cerrar(ceren, 2026, hoy=HOY)
    # el reparto va a la cuenta de retribución y resultado; la cuenta corriente no se toca
    assert cont.saldo(ceren, "5571") == -40000 and cont.saldo(ceren, "5511") == 0


def test_sueldo_a_cuenta_y_prestamo_van_a_cuentas_distintas(ceren):
    op.apuntar(ceren, "socio_retira", {"fecha": "2026-01-31", "socio": "socio_david", "importe": "1000",
                                       "banco": "banco_arquia", "concepto": "Sueldo enero"})
    op.apuntar(ceren, "socio_retira", {"fecha": "2026-02-01", "socio": "socio_david", "importe": "300",
                                       "banco": "banco_arquia", "concepto": "Préstamo", "corriente": "1"})
    assert cont.saldo(ceren, "5571") == 100000 and cont.saldo(ceren, "5511") == 30000


def test_donacion_no_es_deducible(ceren):
    op.apuntar(ceren, "gasto_sin_factura", {"fecha": "2026-04-01", "concepto": "Donación", "total": "50",
                                             "tipo_gasto": "678", "grupo": "comunes", "banco": "banco_arquia"})
    import json
    datos = json.loads(ceren.execute("SELECT datos FROM operaciones WHERE tipo = 'gasto_sin_factura'").fetchone()[0])
    assert datos["no_deducible"] == "1"
