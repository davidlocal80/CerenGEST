"""Redondeos de dinero: siempre con Decimal y «la mitad hacia arriba», nunca con float ni round()."""

from decimal import Decimal

from cerengest import costes, horas, modelos, presupuestos, proformas


def test_reparto_por_fases_redondea_la_mitad_hacia_arriba():
    # 1050 céntimos × 45 % = 472,5: round() daba 472 (redondeo «al par»); lo correcto es 473.
    assert round(1050 * float("0.45")) == 472
    assert presupuestos.repartir_por_fases(1050, [{"pct": "0.45"}, {"pct": "0.55"}]) == [473, 577]
    # Base 1.000,05 € en tres tercios: suman exactamente la base, la última fase absorbe el redondeo.
    tercios = [{"pct": "0.3333"}, {"pct": "0.3333"}, {"pct": "0.3334"}]
    importes = presupuestos.repartir_por_fases(100005, tercios)
    assert importes == [33332, 33332, 33341] and sum(importes) == 100005


def test_coste_por_hora_al_centimo(con):
    # 12,345 € × 100 = 1234,5: round() daba 1234.
    id_p = horas.crear_persona(con, "Persona de prueba", coste_hora="12,345")
    assert con.execute("SELECT coste_hora_cent FROM personas_equipo WHERE id = ?", (id_p,)).fetchone()[0] == 1235
    horas.modificar_persona(con, id_p, coste_hora="0,125")
    assert con.execute("SELECT coste_hora_cent FROM personas_equipo WHERE id = ?", (id_p,)).fetchone()[0] == 13


def test_porcentaje_del_184():
    assert modelos._pct184("33,3333") == "0333333"
    # 12,33325 %: round() daba 3332 en los decimales.
    assert modelos._pct184("12,33325") == "0123333"
    # 49,99995 %: antes salía «04910000» (un campo de 5 cifras que descuadraba el fichero).
    assert modelos._pct184("49,99995") == "0500000"
    assert modelos._pct184("100") == "1000000"


def test_coste_de_obra_no_trunca_los_centimos(con):
    id_o = costes.registrar_obra(con, fecha="2026-05", tipologia=_tipologia(), calidad=_calidad(),
                                 superficie="100", importe="1000.005", iva_pct="10")
    fila = con.execute("SELECT importe_cent, iva_pct FROM obras_coste WHERE id = ?", (id_o,)).fetchone()
    assert fila[0] == 100001 and fila[1] == 10


def test_proforma_redondea_la_mitad_hacia_arriba():
    # El cálculo ya era con Decimal (P0 solo cambia cómo se guarda el porcentaje): queda fijado aquí.
    assert proformas._iva_cent(100005, Decimal("33.33")) == 33332
    assert proformas._iva_cent(150, Decimal("21")) == 32       # 31,5 → 32


def _tipologia():
    from cerengest.pem import TIPOLOGIAS

    return next(iter(TIPOLOGIAS))


def _calidad():
    return next(iter(costes.CALIDADES))
