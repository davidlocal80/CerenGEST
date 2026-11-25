"""P15, tarea 7: migración del Excel personal (hojas MENSUAL, ANUAL y GRUPOS) a la entidad de una persona.

El Excel de la prueba es inventado: imita la estructura del real (bloques por mes, columnas de clasificación y
cabecera con lo que entra y sale de cada cuenta), con conceptos e importes de mentira.
"""

from __future__ import annotations

import json
from datetime import datetime

import pytest
from openpyxl import Workbook, load_workbook

from cerengest import contabilidad as cont
from cerengest import documentos as docs
from cerengest import economia as eco
from cerengest import migracion_personal as mp
from cerengest import modelos as md
from cerengest import operaciones as op
from cerengest import persona
from cerengest.terceros import DatoInvalido

CUENTAS = ("EFECTIVO", "EVO", "ARQUIA")
# (fila, mes, fecha, concepto, importe, grupo, tipo, iva, aeat, ret, caja)
FILAS = [
    (8, 1, None, "Internet enero", 121.00, "EMPRESA", "Suministros", 0.21, "SI", None, "ARQUIA"),
    (9, 1, None, "Cuota del colegio", 60.00, "EMPRESA", "Colegiacion", None, "SI", None, "ARQUIA"),
    (10, 1, None, "Previsión profesional", 200.00, "EMPRESA", "HNA SPP", None, "SI", None, None),
    (11, 1, datetime(2025, 1, 20), "Informe para un cliente", 1060.00, "INGRESOS", "FACTURAS", 0.21, "SI", 0.15, "ARQUIA"),
    (12, 1, datetime(2026, 1, 5), "Hipoteca", 500.00, "FIJOS", "HIPOTECA", None, None, None, "EVO"),   # año mal escrito
    (13, 1, None, "Supermercado", 80.55, "VARIABLES", "LA COMPRA", None, None, None, "EFECTIVO"),
    (14, 1, None, "Saco efectivo", 100.00, "TRASVASE", "A EFECTIVO", None, None, None, "EVO"),
    (15, 1, None, "A cuenta de la comunidad", 1500.00, "INGRESOS", "SUELD_CEREN", None, None, None, "EVO"),
    (20, 2, None, "Luz febrero", 70.00, "A_COMPARTIR", "LUZ", None, None, None, "EVO"),
    (21, 2, None, "Arreglo del coche", 300.00, "OCASIONALES", "EXTRAORDINARIO", None, None, None, "EVO"),
    (22, 2, None, "Amortización del ordenador", 50.00, "EMPRESA", "Amortizaciones", None, "SI", None, None),
    (23, 2, None, "Devolución de una compra", -10.00, "VARIABLES", "ROPA", None, None, None, None),
    (24, 2, None, "No sé qué es", 40.00, "INVENTADO", "COSA", None, None, None, "EVO"),
    (25, 2, None, "Regalo a un cliente", 30.00, "EMPRESA", "Otros", None, "NO", None, "ARQUIA"),
]
MESES = {1: 6, 2: 18}       # fila de la cabecera de cada mes


def _excel(carpeta, nombre="CUENTAS_Prueba_2025.xlsx"):
    """El libro como lo dejaría Excel (con los totales ya calculados): devuelve su ruta."""
    libro = Workbook()
    m = libro.active
    m.title = "MENSUAL"
    for col, texto in enumerate(["FECHA", "CONCEPTO", "IMPORTE", "GRUPO", "TIPO", "IVA", "BASE", "AEAT", "RET.", "CAJA"], 2):
        m.cell(4, col, texto)
    m.cell(3, 13, "TOTAL")
    for mes, fila in MESES.items():
        m.cell(fila, 2, mp.MESES[mes - 1])
    entra = {mes: dict.fromkeys(CUENTAS, 0.0) for mes in MESES}
    sale = {mes: dict.fromkeys(CUENTAS, 0.0) for mes in MESES}
    grupos: dict[str, float] = {}
    for fila, mes, fecha, concepto, importe, grupo, tipo, iva, aeat, ret, caja in FILAS:
        for col, valor in zip((2, 3, 4, 5, 6, 7, 9, 10, 11), (fecha, concepto, importe, grupo, tipo, iva, aeat, ret, caja)):
            if valor is not None:
                m.cell(fila, col, valor)
        grupos[grupo] = grupos.get(grupo, 0) + importe
        # las mismas reglas que las fórmulas del Excel: entra lo de INGRESOS y el destino de un trasvase
        if tipo.startswith("A ") and tipo[2:] in CUENTAS:
            entra[mes][tipo[2:]] += importe
        if caja:
            (entra if grupo == "INGRESOS" else sale)[mes][caja] += importe
    for n, cuenta in enumerate(CUENTAS):
        col = 15 + 2 * n
        m.cell(3, col, cuenta)
        m.cell(4, col, "ENTRADA")
        m.cell(4, col + 1, "SALIDA")
        for mes, fila in MESES.items():           # la fila de cada mes: lo que entra y sale de la cuenta ese mes
            m.cell(fila, col, entra[mes][cuenta])
            m.cell(fila, col + 1, sale[mes][cuenta])
    a = libro.create_sheet("ANUAL")
    for fila, (etiqueta, grupo) in enumerate([("INGRESOS", "INGRESOS"), ("GASTOS FIJOS", "FIJOS"),
                                              ("A COMPARTIR", "A_COMPARTIR"), ("GASTOS VARIABLES", "VARIABLES"),
                                              ("EMPRESA", "EMPRESA"), ("OCASIONALES", "OCASIONALES"),
                                              ("INGRESOS", "INGRESOS")], 5):      # INGRESOS sale dos veces, como en el real
        a.cell(fila, 2, etiqueta)
        a.cell(fila, 17, grupos.get(grupo, 0))
    libro.create_sheet("GRUPOS")
    ruta = carpeta / nombre
    libro.save(ruta)
    return ruta


@pytest.fixture
def yo(con_persona):
    docs.guardar_datos_estudio(con_persona, nombre="Persona Apellido", nif="12345678Z")
    return con_persona


def _ops(con, tipo):
    return con.execute("SELECT * FROM operaciones WHERE tipo = ? AND estado = 'activa' ORDER BY fecha, creado",
                       (tipo,)).fetchall()


def test_importar_el_excel_personal(yo, tmp_path):
    r = mp.importar(yo, _excel(tmp_path))
    assert r.contadores["filas del Excel"] == len(FILAS)
    # la actividad: gasto con factura (IVA deducible), sin factura, no deducible y la factura con su cobro
    [con_factura] = _ops(yo, "gasto_factura")
    assert (con_factura["fecha"], con_factura["concepto"], con_factura["importe_cent"]) == (
        "2025-01-01", "Internet enero", 12100)
    assert cont.saldo(yo, "628") == 10000 and cont.saldo(yo, "472") == 2100
    sin_factura = {o["concepto"]: json.loads(o["datos"]) for o in _ops(yo, "gasto_sin_factura")}
    assert sin_factura["Cuota del colegio"]["tipo_gasto"] == "6294"
    assert sin_factura["Previsión profesional"]["tipo_gasto"] == "6421"
    assert sin_factura["Regalo a un cliente"]["no_deducible"] == "1"
    [factura] = _ops(yo, "factura_emitida")
    assert (factura["fecha"], factura["referencia"], factura["importe_cent"]) == ("2025-01-20", "X25_0011", 106000)
    assert cont.saldo(yo, "705") == -100000 and cont.saldo(yo, "430") == 0          # cobrada en su cuenta
    c = md.borrador(yo, "130", 2025, "1T").casillas
    assert c["01"] == 100000 and c["06"] == 15000
    # lo personal no toca la actividad y cada tipo del Excel es una categoría de su clase
    personales = {m["concepto"]: m for m in eco.movimientos(yo, 2025)}
    assert (personales["Hipoteca"]["categoria"], personales["Hipoteca"]["clase"]) == ("Hipoteca", "fijo")
    assert personales["Supermercado"]["clase"] == "variable" and personales["Luz febrero"]["clase"] == "compartido"
    assert personales["Arreglo del coche"]["clase"] == "ocasional"
    assert personales["A cuenta de la comunidad"]["categoria"] == "De la comunidad, a cuenta del beneficio"
    assert all(o["ambito"] == "personal" for o in _ops(yo, "gasto_personal") + _ops(yo, "ingreso_personal"))
    [traspaso] = _ops(yo, "traspaso")
    assert traspaso["importe_cent"] == 10000 and cont.saldo(yo, "570") == 10000 - 8055
    # lo que no se ha importado, y por qué
    por_fila = {d.fila: d for d in r.dudas if d.categoria in ("no_importado", "sin_clasificar")}
    assert set(por_fila) == {22, 23, 24}
    assert "amortizaciones" in por_fila[22].motivo and "no es positivo" in por_fila[23].motivo
    assert "INVENTADO" in por_fila[24].motivo
    assert {d.fila for d in r.dudas if d.categoria == "sin_cuenta"} == {10}
    # una fecha escrita con otro año se apunta en el mes de su bloque (así lo cuenta el Excel) y queda para revisar
    assert {d.fila for d in r.dudas if d.categoria == "revisar"} == {12}
    assert personales["Hipoteca"]["fecha"] == "2025-01-05"
    assert {d.fila for d in r.dudas if d.categoria == "factura"} == {11}


def test_los_totales_coinciden_con_el_excel_o_la_diferencia_esta_explicada(yo, tmp_path):
    r = mp.importar(yo, _excel(tmp_path))
    comparacion = {que: (excel, nuestro) for que, excel, nuestro in r.comparacion}
    assert comparacion["Ingresos del año (hoja ANUAL)"] == (256000, 256000)
    assert comparacion["Gastos fijos (hoja ANUAL)"] == (50000, 50000)
    assert comparacion["Gastos a compartir (hoja ANUAL)"] == (7000, 7000)
    assert comparacion["Gastos ocasionales (hoja ANUAL)"] == (30000, 30000)
    # cada cuenta mueve lo mismo que en el Excel, al céntimo
    assert comparacion["Arquia: lo que entra menos lo que sale en el año"] == (84900, 84900)
    assert comparacion["Evo: lo que entra menos lo que sale en el año"] == (49000, 53000)
    assert comparacion["Caja (efectivo): lo que entra menos lo que sale en el año"] == (1945, 1945)
    # las diferencias son justo las filas que no se han importado, que están en las dudas con su motivo
    diferencias = {que: nuestro - excel for que, excel, nuestro in r.diferencias()}
    assert diferencias == {"Gastos de la actividad (EMPRESA) (hoja ANUAL)": -5000,        # la amortización (fila 22)
                           "Gastos variables (hoja ANUAL)": 1000,                         # la devolución (fila 23)
                           "Evo: lo que entra menos lo que sale en el año": 4000}         # el grupo desconocido (24)
    no_importado = sum(d.importe for d in r.dudas if d.fila in (22, 23, 24))
    assert no_importado == 5000 - 1000 + 4000


def test_decisiones_junto_al_excel(tmp_path, _plantillas):
    from conftest import _abrir_copia

    excel = _excel(tmp_path)
    excel.with_suffix(".decisiones.json").write_text(json.dumps({"9": "personal", "25": "no_importar",
                                                                 "8": "no_deducible"}), encoding="utf-8")
    assert mp.leer_decisiones(excel) == {9: "personal", 25: "no_importar", 8: "no_deducible"}
    con, _ = _abrir_copia(_plantillas, "prueba_persona", tmp_path / "decidida")
    try:
        r = mp.importar(con, excel)
        assert [o["concepto"] for o in _ops(con, "gasto_sin_factura")] == ["Previsión profesional"]
        assert "Cuota del colegio" in {m["concepto"] for m in eco.movimientos(con, 2025)}      # ahora es personal
        assert json.loads(_ops(con, "gasto_factura")[0]["datos"])["no_deducible"] == "1"
        assert any(d.fila == 25 and "Decidido" in d.motivo for d in r.dudas)
    finally:
        con.close()
    excel.with_suffix(".decisiones.json").write_text('{"9": "lo-que-sea"}', encoding="utf-8")
    with pytest.raises(ValueError, match="Tratamientos desconocidos"):
        mp.leer_decisiones(excel)


def test_el_informe_lleva_la_columna_de_decision(yo, tmp_path):
    r = mp.importar(yo, _excel(tmp_path))
    informe = mp.guardar_informe(r, tmp_path / "informe" / "migracion.xlsx")
    libro = load_workbook(informe)
    assert libro.sheetnames == ["Comparación", "Dudas", "Decisiones posibles", "Criterios", "Resumen"]
    cabecera = [c.value for c in libro["Dudas"][1]]
    assert cabecera[-1] == "Decisión" and cabecera[1] == "Fila Excel"
    assert libro["Dudas"].max_row == len(r.dudas) + 1
    assert [c.value for c in libro["Comparación"][1]] == ["Qué", "Excel (€)", "CerenGEST (€)", "Diferencia (€)"]
    assert {f[0].value for f in libro["Decisiones posibles"].iter_rows(min_row=2)} == set(mp.TRATAMIENTOS)


def test_no_se_importa_dos_veces_el_mismo_anio(yo, tmp_path):
    excel = _excel(tmp_path)
    mp.importar(yo, excel)
    apuntes = yo.execute("SELECT count(*) FROM operaciones").fetchone()[0]
    with pytest.raises(DatoInvalido, match="ya tiene importado un Excel de 2025"):
        mp.importar(yo, excel)
    assert yo.execute("SELECT count(*) FROM operaciones").fetchone()[0] == apuntes


def test_solo_en_la_entidad_de_una_persona_con_economia_personal(con, yo, tmp_path):
    excel = _excel(tmp_path)
    with pytest.raises(DatoInvalido, match="persona física"):
        mp.importar(con, excel)
    from cerengest import modulos

    modulos.guardar(yo, modulos.activos(yo) - {"economia"})       # P24: la economía personal es un módulo
    with pytest.raises(DatoInvalido, match="economía personal"):
        mp.importar(yo, excel)
    assert yo.execute("SELECT count(*) FROM operaciones").fetchone()[0] == 0
