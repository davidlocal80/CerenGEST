"""Importador con un Excel inventado que reproduce la estructura y los casos del real."""

from datetime import datetime

import openpyxl
import pytest

from cerengest import expedientes as exp
from cerengest import migracion


def _excel(ruta):
    libro = openpyxl.Workbook()
    libro.remove(libro.active)

    cli = libro.create_sheet("CLIENTES")
    cli.append([None, "CLIENTES CEREN"]); cli.append([])
    cli.append(["CLIENTE", "NIF", "NOMBRE CLIENTE", "PROVINCIA", "MUNICIPIO", "C.P.", "DIRECCIÓN CLIENTE", "TELÉFONO", "EMAIL", "OBSERVACIONES"])
    cli.append(["C_001", "06958743-R", "Milagros Ejemplo", "Badajoz", "Montijo", 6480, "Pza San Antonio 3", 649966672, None, None])
    cli.append(["C_002", "12345678A", "NIF Mal Escrito", None, None, None, None, None, None, "buen cliente"])
    cli.append(["C_003", "B-15044357", "Empresa S.L.U.", "Coruña (A)", "Sada", 15160, None, "981 000 000", None, None])
    cli.append(["C_004", "06958743R", "Milagros Duplicada", None, None, None, None, None, None, None])
    cli.append(["C_005", None, None, None, None, None, "Solo dirección", None, None, None])
    cli.append(["C_006", None, None, None, None, None, None, None, None, None])

    e = libro.create_sheet("EXPEDIENTES")
    e.append([None, None, "CEREN - EXPEDIENTES 2025"]); e.append([])
    cab = ["REF EXPEDIENTE", "FECHA EXPEDIENTE", "PROVINCIA", "ACEP", "TIPO", "SUP. (m²)", "PRECIO iva incluido",
           "PROCEDENCIA", "CONCEPTO", "FECHA VISITA", "CLIENTE"] + [None] * 8 + ["ARCHIV", "OBSERVACIONES"]
    e.append(cab)
    fila = lambda *v: list(v) + [None] * (21 - len(v))  # noqa: E731
    e.append(fila("E25_001", datetime(2025, 1, 2), "Salamanca", "SI", "CEE_PISO", 85.5, 165, "TECNOCASA",
                  "CEE Manuel de Falla 21", None, "C_001"))
    e.append(fila("E25_002", datetime(2025, 1, 3), None, "NO", "PROYECTO", None, 3000.5, None, "Proyecto rechazado"))
    e.append(fila("E25_003", None, None, None, "OTROS", None, None, None, "Sin fecha ni cliente"))
    e.append(fila("E25_004", datetime(2025, 2, 1), None, None, "CEE_PISO", None, None, None, "Facturado",
                  None, "Juan Texto Libre tel 600"))
    e.append(fila("E25_005"))  # referencia preparada y vacía

    f = libro.create_sheet("FACTURAS")
    f.append([None, None, None, "FACTURAS CEREN 2025"]); f.append([])
    f.append(["Nº FACTURA", "REF. EXPEDIENTE", "FECHA FACTURA", "CONCEPTO", "PRECIO", "BASE", "% IVA", "IVA",
              "% IRPF", "IRPF", "SUPLIDOS", "TOTAL", "CLIENTE"])
    f.append(["F25_001", "e24_061", datetime(2025, 1, 2), "CEE adosados", 1230, 1230, 0.21, 258.3, None, 0, None, 1488.3, "C_003"])
    f.append([None, None, None, "Pedido Nº 9600494085"])  # línea de continuación
    f.append(["F25_002", "E25_004", datetime(2025, 2, 10), "CEE piso", 100, 100, 0.21, 21, None, 0, None, 121, "C_003"])
    f.append(["F25_003", None, None, None])  # número preparado y vacío
    libro.save(ruta)
    return ruta


@pytest.fixture
def informe(con, tmp_path):
    return migracion.importar_cuentas(con, _excel(tmp_path / "cuentas.xlsx"))


def _t(con, codigo):
    return con.execute("SELECT * FROM terceros WHERE codigo = ?", (codigo,)).fetchone()


def _e(con, codigo):
    return con.execute("SELECT * FROM expedientes WHERE codigo = ?", (codigo,)).fetchone()


def _avisos(inf, texto):
    return [a for a in inf.avisos if texto in a.mensaje]


def test_clientes(con, informe):
    c1 = _t(con, "C_001")
    assert (c1["nif"], c1["cp"], c1["telefono"]) == ("06958743R", "06480", "649966672")
    assert _t(con, "C_003")["tipo_persona"] == "juridica"
    assert informe.contadores["clientes: importados"] == 4
    assert informe.contadores["clientes: códigos vacíos (no se importan)"] == 1
    assert _t(con, "C_005") is None and _avisos(informe, "no nombre")


def test_nif_invalido_se_importa_sin_nif_y_se_avisa(con, informe):
    c2 = _t(con, "C_002")
    assert c2["nif"] is None
    assert "12345678A" in c2["notas"] and "buen cliente" in c2["notas"]
    assert _avisos(informe, "12345678A")[0].nivel == "revisar"


def test_nif_repetido_se_avisa(informe):
    (aviso,) = _avisos(informe, "Mismo NIF")
    assert aviso.ref == "C_001, C_004"


def test_expedientes(con, informe):
    e1 = _e(con, "E25_001")
    assert (e1["estado"], e1["tipo_encargo"], e1["importe_cent"], e1["procedencia"]) == ("encargo", "CEE_PISO", 16500, "TECNOCASA")
    ficha = exp.ficha(con, e1["id"])
    assert ficha["promotor.nombre"] == "Milagros Ejemplo"
    assert ficha["emplazamiento.provincia"] == "Salamanca"
    assert ficha["obra.sup_construida"] == "85.5"
    assert _e(con, "E25_002")["estado"] == "rechazado"
    assert _e(con, "E25_002")["importe_cent"] == 300050
    assert _e(con, "E25_005") is None


def test_expediente_sin_fecha_y_sin_cliente(con, informe):
    e3 = _e(con, "E25_003")
    assert e3["fecha_alta"] == "2025-01-01" and e3["estado"] == "presupuesto" and e3["cliente_id"] is None
    assert _avisos(informe, "Sin fecha")


def test_cliente_en_texto_libre_y_completado_desde_factura(con, informe):
    e4 = _e(con, "E25_004")
    assert "Juan Texto Libre" in e4["notas"]
    assert e4["cliente_id"] == _t(con, "C_003")["id"]  # tomado de F25_002
    assert e4["estado"] == "encargo"  # facturado
    assert _avisos(informe, "tomado de la factura F25_002")


def test_expediente_de_otro_anio_creado_desde_factura(con, informe):
    e = _e(con, "E24_061")
    assert e["titulo"] == "CEE adosados" and e["fecha_alta"] == "2025-01-02"
    assert "F25_001" in e["notas"]
    assert informe.contadores["facturas leídas (se importarán en la fase 5)"] == 2


def test_repetir_la_importacion_no_duplica(con, informe, tmp_path):
    otra = migracion.importar_cuentas(con, tmp_path / "cuentas.xlsx")
    assert con.execute("SELECT count(*) FROM terceros").fetchone()[0] == 4
    assert con.execute("SELECT count(*) FROM expedientes").fetchone()[0] == 5
    assert otra.contadores["clientes: ya existían"] == 4


def test_error_deshace_todo(con, tmp_path):
    ruta = _excel(tmp_path / "malo.xlsx")
    libro = openpyxl.load_workbook(ruta)
    libro["EXPEDIENTES"].append(["E25_009", datetime(2025, 1, 1), None, None, None, None, "no es precio"])
    libro.save(ruta)
    with pytest.raises(Exception):
        migracion.importar_cuentas(con, ruta)
    assert con.execute("SELECT count(*) FROM terceros").fetchone()[0] == 0


def test_informe_excel(informe, tmp_path):
    ruta = migracion.guardar_informe(informe, tmp_path / "informe.xlsx")
    libro = openpyxl.load_workbook(ruta)
    assert libro["Avisos"]["A2"].value == "revisar"
