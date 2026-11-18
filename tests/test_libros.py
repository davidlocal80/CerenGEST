"""P7, tarea 7: libros e informes para la asesoría."""

import re

import openpyxl
import pytest

from cerengest import libros
from cerengest import operaciones as op
from cerengest.contabilidad import Linea, registrar_asiento


@pytest.fixture
def base(con):
    op.nuevo_banco(con, "Arquia")
    registrar_asiento(con, "2025-12-31", "Saldo de 2025", [Linea("5721", debe_cent=100000), Linea("100", haber_cent=100000)])
    op.apuntar(con, "gasto_factura", {"fecha": "2026-03-05", "total": "121", "iva_pct": "21", "tipo_gasto": "628",
                                      "banco": "banco_arquia", "concepto": "Luz"})
    op.apuntar(con, "gasto_sin_factura", {"fecha": "2026-02-01", "total": "10", "tipo_gasto": "626",
                                          "banco": "banco_arquia", "concepto": "Comisión"})
    op.apuntar(con, "gasto_sin_factura", {"fecha": "2026-02-01", "total": "5", "tipo_gasto": "626",
                                          "banco": "banco_arquia", "concepto": "Otra comisión"})
    return con


def test_numero_de_asiento_correlativo_por_ejercicio(base):
    con = base
    n26 = libros.numeros_asiento(con, 2026)
    assert sorted(n26.values()) == [1, 2, 3]
    conceptos = {a["concepto"]: a["numero"] for a in libros.diario(con, "2026-01-01", "2026-12-31")}
    assert conceptos["Comisión"] == 1 and conceptos["Otra comisión"] == 2 and conceptos["Luz"] == 3
    assert list(libros.numeros_asiento(con, 2025).values()) == [1]


def test_mayor_con_saldo_acumulado(base):
    m = libros.mayor(base, "572", "2026-01-01", "2026-12-31")
    assert m["anterior"] == 100000
    assert [f["saldo"] for f in m["filas"]] == [99000, 98500, 98500 - 12100]
    assert [f["numero"] for f in m["filas"]] == [1, 2, 3]
    assert (m["debe"], m["haber"], m["saldo"]) == (0, 13600, 86400)


def test_sumas_y_saldos_cuadran(base):
    ss = libros.sumas_y_saldos(base, "2026-01-01", "2026-12-31")
    assert ss["cuadra"] and ss["debe"] == ss["haber"] == 13600
    assert ss["deudor"] == ss["acreedor"]
    fila = {f["cuenta"]: f for f in ss["filas"]}
    assert (fila["626"]["deudor"], fila["5721"]["acreedor"]) == (1500, 13600)


def test_exportar_libros_y_bolsas(base, tmp_path):
    destino = libros.exportar(base, tmp_path / "exportaciones", 2026)
    libro = openpyxl.load_workbook(destino)
    assert libro.sheetnames == ["Diario", "Mayor", "Sumas y saldos", "Facturas emitidas", "Facturas recibidas",
                                "Bienes y amortizaciones"]
    assert libro["Diario"].max_row == 1 + 2 + 2 + 3
    assert libro["Facturas recibidas"]["F2"].value == 100
    fijo = libros.exportar_bolsas(base, tmp_path / "exportaciones", 2026, "prueba")
    assert fijo.name == "bolsas_prueba.xlsx"
    assert libros.exportar_bolsas(base, tmp_path / "exportaciones", 2026, "prueba") == fijo   # mismo archivo
    filas = {r[0]: r[2] for r in openpyxl.load_workbook(fijo)["Bolsas"].iter_rows(min_row=2, values_only=True)}
    assert filas["Arquia"] == 864


def test_pantallas_de_libros(base, entrar, tmp_path):
    from cerengest.web import crear_app

    c = entrar(crear_app(base, carpeta_exportaciones=tmp_path / "exportaciones"))
    html = c.get("/contabilidad/libros?cuenta=572&anio=2026").get_data(as_text=True)
    assert "Mayor de la 572" in html and "Sumas y saldos" in html and "864,00" in html
    token = re.search(r'name="_token" value="([^"]+)"', html).group(1)
    c.post("/contabilidad/libros/exportar", data={"_token": token, "anio": "2026"})
    c.post("/contabilidad/libros/bolsas", data={"_token": token, "anio": "2026"})
    nombres = sorted(p.name for p in (tmp_path / "exportaciones").iterdir())
    assert nombres[0] == "bolsas_prueba.xlsx" and nombres[1].startswith("libros_2026_")
    assert c.get("/contabilidad/libros?desde=mal").status_code == 404
    diario = c.get("/contabilidad/diario").get_data(as_text=True)
    assert "<th>Nº</th>" in diario and "/contabilidad/libros?cuenta=" in diario
