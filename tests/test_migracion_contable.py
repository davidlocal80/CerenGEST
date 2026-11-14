"""Migración de la hoja CONTABILIDAD con un Excel inventado con la estructura del real."""

from datetime import datetime

import openpyxl
import pytest

from cerengest import migracion
from cerengest import migracion_contable as mc
from cerengest import operaciones as op


def _fila(**celdas):
    fila = [None] * 70
    for col, v in celdas.items():
        fila[mc.C[col]] = v
    return fila


def _excel(ruta):
    libro = openpyxl.Workbook()
    libro.remove(libro.active)
    cli = libro.create_sheet("CLIENTES")
    cli.append([None, "CLIENTES CEREN"]); cli.append([])
    cli.append(["CLIENTE", "NIF", "NOMBRE CLIENTE"])
    cli.append(["C_001", None, "Cliente Uno"])
    e = libro.create_sheet("EXPEDIENTES")
    e.append([None]); e.append([]); e.append(["REF EXPEDIENTE"])
    e.append(["E25_001", datetime(2025, 1, 2), "Salamanca", "SI", "CEE_PISO", None, 165, "TECNOCASA", "CEE piso",
              None, "C_001"])
    f = libro.create_sheet("FACTURAS")
    f.append([None]); f.append([]); f.append(["Nº FACTURA"])
    f.append(["F25_001", "E25_001", datetime(2025, 1, 17), "CEE de piso", 112.31, 112.31, 0.21, 23.59, None, 0,
              29.1, 165, "C_001"] + [None] * 9 + ["CEE_PISO"])
    c = libro.create_sheet("CONTABILIDAD")
    c.append([None, "CEREN - CICLO CONTABLE 2025"]); c.append([]); c.append([])
    c.append(_fila(B="ANUAL", C="SUMAS", Y=500, Z=112.31))
    c.append(_fila(C="SALDO", G=0, K=10000 + 165 - 29.1 - 190.8 - 1000 + 500 - 12.05 - 27, M=0, O=0, Q=0))
    filas = [
        _fila(B=datetime(2023, 1, 1), C="Situación a 31-12-2024", K=10000, BP=10000),
        _fila(B=datetime(2025, 1, 17), C="E25_001 CEE", D="F25_001", E="FACTURA", F="SI_COBRADA", K=165, L=29.1,
              M=165, N=165, U=29.1, V=29.1, Z=112.31),
        _fila(B=datetime(2025, 2, 3), C="comisión tecnocasa", E="GASTO", F="CON_FACTURA", L=190.8, AC=0.21,
              AQ=180, BJ=27),
        _fila(B=datetime(2025, 2, 8), C="ionos", E="GASTO", F="SIN_FACTURA", L=12.05),
        _fila(B=datetime(2025, 2, 26), C="nominas marzo", E="REPARTO", F="SUELDOS", L=1000, BA=1000),
        _fila(B=datetime(2025, 3, 13), C="pago sin factura", E="COBRO", K=500, Y=500),
        _fila(B=datetime(2025, 4, 15), C="liquidacion retenciones 1T 2025", E="LIQUIDACIONES", L=27, BK=27),
    ]
    for fila in filas:
        c.append(fila)
    libro.save(ruta)
    return ruta


@pytest.fixture
def importado(con, tmp_path):
    ruta = _excel(tmp_path / "CUENTAS_CEREN_2025.xlsx")
    migracion.importar_cuentas(con, ruta)
    return con, mc.importar_contabilidad(con, ruta)


def test_cada_fila_es_su_operacion(importado):
    con, r = importado
    tipos = [t for (t,) in con.execute("SELECT tipo FROM operaciones WHERE estado = 'activa' ORDER BY fecha")]
    assert tipos.count("factura_emitida") == 1 and tipos.count("cobro") == 1
    assert tipos.count("pago_tasa_cliente") == 1 and tipos.count("gasto_factura") == 1
    assert tipos.count("gasto_sin_factura") == 1 and tipos.count("socio_retira") == 2
    assert tipos.count("impuesto_111") == 1 and tipos[0] == "apertura"
    # la factura queda cobrada y con su suplido
    assert op.pendientes(con, "factura_emitida") == []


def test_saldos_cuadran_con_el_excel(importado):
    con, r = importado
    comp = {q: (e, n) for q, e, n in r.comparacion}
    excel, nuestro = comp["Saldo a 31/12 · BBVA - CEREN"]
    assert excel == nuestro
    assert comp["Saldo a 31/12 · Tasas de clientes (positivo: pagadas por nosotros)"] == (0, 0)


def test_ingreso_sin_factura_es_una_duda(importado):
    _, r = importado
    dudas = [d for d in r.dudas if d.categoria == "ingreso_sin_factura"]
    assert len(dudas) == 1 and dudas[0].importe == 50000


def test_decisiones_por_fila(con, tmp_path):
    ruta = _excel(tmp_path / "CUENTAS_CEREN_2025.xlsx")
    migracion.importar_cuentas(con, ruta)
    op.nuevo_socio(con, "David", "50")
    op.nuevo_socio(con, "Miguel", "50")
    fila_cobro = 11                       # «pago sin factura»: 500 € que entran en BBVA CEREN
    r = mc.importar_contabilidad(con, ruta, decisiones={fila_cobro: "cobro_por_cuenta_de_socios"})
    assert not [d for d in r.dudas if d.categoria == "ingreso_sin_factura"]
    # nóminas (500 cada uno) y el cobro de los socios (250 cada uno) van a la cuenta de retribución y resultado
    saldos = {b: con.execute("SELECT SUM(debe_cent - haber_cent) FROM apuntes WHERE cuenta = ?",
                             (op.cuenta_resultado(op._bolsa(con, b)),)).fetchone()[0] for b in ("socio_david", "socio_miguel")}
    assert saldos == {"socio_david": -25000 + 50000, "socio_miguel": -25000 + 50000}
