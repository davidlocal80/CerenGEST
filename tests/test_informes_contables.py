"""P7, tarea 1: resultado del año por meses y balance de situación."""

from datetime import date

import pytest

from cerengest import ejercicios
from cerengest import expedientes as exp
from cerengest import informes_contables as inf
from cerengest import migracion
from cerengest import migracion_contable as mc
from cerengest import operaciones as op
from cerengest import terceros as ter
from cerengest.contabilidad import Linea, registrar_asiento

HOY = date(2026, 12, 31)


@pytest.fixture
def base(con):
    banco = op.nuevo_banco(con, "Arquia")
    op.nuevo_socio(con, "Socia A", 50)
    op.nuevo_socio(con, "Socio B", 50)
    cliente = ter.crear_tercero(con, nombre="Comunidad Calle Ancha 3", es_cliente=1)
    id_e = exp.crear_expediente(con, "E26_001", "ITE", categoria="EDIFICACION", cliente_id=cliente)
    return con, {"banco": banco, "cliente": cliente, "exp": id_e}


def _operaciones(con, b):
    op.apuntar(con, "socio_aporta", {"fecha": "2026-01-10", "socio": "socio_socia_a", "importe": "3000",
                                     "banco": b["banco"]})
    id_f = op.apuntar(con, "factura_emitida", {"fecha": "2026-02-14", "numero": "F26_001", "expediente": b["exp"],
                                               "base": "1000", "iva_pct": "21", "ret_pct": "15"})
    op.apuntar(con, "cobro", {"fecha": "2026-03-01", "factura": id_f, "importe": "500", "banco": b["banco"]})
    op.apuntar(con, "gasto_factura", {"fecha": "2026-03-05", "concepto": "Cálculo", "total": "106", "iva_pct": "21",
                                      "ret_pct": "15", "tipo_gasto": "623", "grupo": "arquitectura",
                                      "banco": "pendiente"})
    op.apuntar(con, "gasto_factura", {"fecha": "2026-03-20", "concepto": "Donación", "total": "50", "iva_pct": "0",
                                      "tipo_gasto": "678", "grupo": "comunes", "banco": b["banco"]})
    op.apuntar(con, "socio_retira", {"fecha": "2026-04-01", "socio": "socio_socio_b", "importe": "200",
                                     "banco": b["banco"]})


def _epigrafes(bal, masa):
    return {e["nombre"]: e["importe"] for e in bal["masas"][masa]["epigrafes"]}


def test_balance_cuadra_y_reparte_por_epigrafes(base):
    con, b = base
    _operaciones(con, b)
    bal = inf.balance(con, "2026-12-31")
    assert bal["diferencia"] == 0 and bal["sin_epigrafe"] == []
    assert bal["activo"] == bal["patrimonio_pasivo"]
    ac = _epigrafes(bal, inf.AC)
    assert ac["Clientes y otros deudores"] == 106000 - 50000
    assert ac["Hacienda deudora"] == 2100 + 15000             # IVA soportado y retenciones que nos hicieron
    assert ac["Bancos y caja"] == 300000 + 50000 - 5000 - 20000
    pc = _epigrafes(bal, inf.PC)
    assert pc["Proveedores y acreedores"] == 10600
    assert pc["Hacienda y Seguridad Social acreedoras"] == 21000 + 1500
    pat = _epigrafes(bal, inf.PAT)
    assert pat[inf.RESULTADO_EJERCICIO] == 100000 - 10000 - 5000
    assert pat["Resultado y retribución de los socios"] == -20000     # lo retirado resta
    assert pc["Socios y entidades vinculadas: les debemos"] == 300000      # la aportación va a su cuenta corriente


def test_saldo_contrario_cambia_de_lado(base):
    con, b = base
    banco = op._cuenta_de(op._bolsa(con, b["banco"]))
    # un cliente nos paga de más (saldo a su favor) y el banco queda en descubierto
    registrar_asiento(con, "2026-05-02", "Pago de más", [Linea(banco, debe_cent=7000),
                                                         Linea("430", haber_cent=7000, tercero_id=b["cliente"])])
    registrar_asiento(con, "2026-05-03", "Comisión", [Linea("626", debe_cent=9000), Linea(banco, haber_cent=9000)])
    bal = inf.balance(con, "2026-12-31")
    assert bal["diferencia"] == 0
    pc = _epigrafes(bal, inf.PC)
    assert pc["Clientes con saldo a su favor"] == 7000
    assert pc["Bancos en descubierto"] == 2000
    (cuenta,) = next(e for e in bal["masas"][inf.PC]["epigrafes"]
                     if e["nombre"] == "Clientes con saldo a su favor")["cuentas"]
    assert "Comunidad Calle Ancha 3" in cuenta["nombre"]


def test_cuenta_sin_epigrafe_se_ensena(base):
    con, _ = base
    con.execute("INSERT INTO cuentas (codigo, nombre, tipo) VALUES ('0001', 'Cuenta rara', 'activo')")
    registrar_asiento(con, "2026-05-02", "Raro", [Linea("0001", debe_cent=1000), Linea("100", haber_cent=1000)])
    bal = inf.balance(con, "2026-12-31")
    assert bal["diferencia"] == -1000          # al activo le falta lo de la cuenta sin epígrafe
    assert [c["cuenta"] for c in bal["sin_epigrafe"]] == ["0001"]


def test_balance_a_una_fecha_y_resultado_de_anios_anteriores(base):
    con, b = base
    _operaciones(con, b)
    assert inf.balance(con, "2026-02-28")["masas"][inf.PC]["total"] == 300000 + 21000   # aportación e IVA
    bal = inf.balance(con, "2027-01-15")
    pat = _epigrafes(bal, inf.PAT)
    assert pat[inf.RESULTADO_ANTERIOR] == 85000 and inf.RESULTADO_EJERCICIO not in pat
    assert inf.fecha_balance(2026, HOY) == "2026-12-31" and inf.fecha_balance(2025, HOY) == "2025-12-31"
    assert inf.fecha_balance(2026, date(2026, 6, 1)) == "2026-06-01"


def test_resultado_mensual_y_fiscal(base):
    con, b = base
    _operaciones(con, b)
    registrar_asiento(con, "2025-07-01", "Factura del año pasado", [Linea("430", debe_cent=40000),
                                                                    Linea("705", haber_cent=40000)])
    r = inf.resultado_mensual(con, 2026, HOY)
    assert r["resultado"] == ejercicios.resultado(con, 2026) == 85000
    feb, mar = r["meses"][1], r["meses"][2]
    assert (feb["ingresos"], feb["gastos"], feb["acumulado"]) == (100000, 0, 100000)
    assert (mar["gastos"], mar["acumulado"]) == (15000, 85000)
    assert r["meses"][6]["anterior"] == 40000 and r["anterior"] == 40000
    f = r["fiscal"]
    assert f["no_deducible"] == 5000                         # la donación no resta en el IRPF
    assert f["rendimiento"] == 90000 == f["resultado_contable"] - f["otros_ingresos"] + f["no_deducible"]


def test_resultado_del_anio_en_curso_no_enseña_meses_futuros(base):
    con, b = base
    _operaciones(con, b)
    r = inf.resultado_mensual(con, 2026, date(2026, 4, 15))
    assert not r["meses"][3]["futuro"] and r["meses"][4]["futuro"]


def test_balance_cuadra_con_la_migracion_de_2025(con, tmp_path):
    from test_migracion_contable import _excel

    ruta = _excel(tmp_path / "CUENTAS_CEREN_2025.xlsx")
    migracion.importar_cuentas(con, ruta)
    mc.importar_contabilidad(con, ruta)
    bal = inf.balance(con, "2025-12-31")
    assert bal["diferencia"] == 0 and bal["sin_epigrafe"] == []
    assert inf.resultado_mensual(con, 2025, HOY)["resultado"] == ejercicios.resultado(con, 2025)


def test_todos_los_grupos_del_plan_tienen_epigrafe(con):
    """Las cuentas de balance que siembra CerenGEST tienen epígrafe (las 6 y 7 van al resultado)."""
    sin = [c for (c,) in con.execute("SELECT codigo FROM cuentas") if c[0] not in "67" and inf.regla(c) is None]
    assert sin == []
