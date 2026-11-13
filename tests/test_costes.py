from datetime import date
from decimal import Decimal as D

from cerengest import costes, pem
from cerengest.pem import EntradaPEM, Partida

HOY = date(2026, 11, 13)


def test_ipc_desde_emedos():
    assert round(costes.factor_ipc("2025-02", "2026-11"), 4) == D("1.0679")
    assert costes.factor_ipc("2025-12", "2025-12") == 1
    # entre puntos conocidos interpola
    assert costes.indice_ipc("2025-02") < costes.indice_ipc("2025-06") < costes.indice_ipc("2025-10")


def test_vivienda_aislada_media_mediana_de_ocho_fuentes():
    r = costes.principal("unifamiliar_aislada", "media", HOY)
    assert r.n == 8 and r.valor == 1450
    ids = {f["id"]: f["pem"] for f in r.fuentes}
    assert ids["emedos_2025"] == 1311                 # 1.227,57 × IPC
    assert ids["mercado_constructoras"] == 1681       # 2.000 de contrata / 1,19
    assert (r.minimo, r.maximo) == (951, 1700)


def test_proporciones_y_estudio():
    nd = costes.partida("no_distribuida", "unifamiliar_aislada", "media", HOY)
    assert {f["id"] for f in nd.fuentes} == {"modulos_arquicostes", "coal_ratio", "coacyle_ratio", "estudio"}
    assert nd.valor == 740
    assert costes.partida("demolicion", "unifamiliar_aislada", "alta", HOY).valor == 100
    # el módulo del estudio solo cuenta como fuente en calidad media
    assert "estudio" not in {f["id"] for f in costes.principal("unifamiliar_aislada", "alta", HOY).fuentes}


def test_estimador_usa_los_modulos_recomendados():
    e = EntradaPEM([Partida("distribuida", D(200)), Partida("no_distribuida", D(40))], calidad="media")
    r = pem.calcular(e, fecha=HOY, colegios=[])
    assert r.partidas[0]["modulo"] == 1450 and r.partidas[1]["modulo"] == 740
    assert r.pem == D(200 * 1450 + 40 * 740)
    assert r.referencias["distribuida"]["valor"] == 1450
    # un módulo escrito a mano manda sobre el recomendado
    e.partidas[0].modulo = D(1800)
    assert pem.calcular(e, fecha=HOY, colegios=[]).partidas[0]["modulo"] == 1800


def test_todas_las_tipologias_tienen_referencia_en_calidad_media():
    tabla = costes.tabla_recomendada(HOY)
    sin = [t for t, cal in tabla.items() if cal["media"].valor is None]
    assert sin == []


# --- Obras propias y horquilla ------------------------------------------------------------

import pytest  # noqa: E402

from cerengest.terceros import DatoInvalido  # noqa: E402


def test_importe_a_pem():
    assert costes.importe_a_pem(D(119000), "PEC") == D(100000)
    assert round(costes.importe_a_pem(D(130900), "PEC_IVA", D(10))) == 100000
    assert costes.importe_a_pem(D(5), "PEM") == 5


def test_obras_del_estudio_como_fuente(con):
    costes.registrar_obra(con, fecha="2025-06", tipologia="unifamiliar_aislada", calidad="media", superficie=200,
                          importe=357000, tipo_importe="PEC", codigo_ine="37365", origen="adjudicación")
    costes.registrar_obra(con, fecha="2026-03", tipologia="unifamiliar_aislada", calidad="media", superficie=180,
                          importe=300000, tipo_importe="PEM")
    fuentes = costes.obras_como_fuentes(con)
    assert len(fuentes) == 2 and fuentes[0]["ambito"] in ("Villares De La Reina", "Castilla y León")
    r = costes.principal("unifamiliar_aislada", "media", HOY, fuentes)
    assert r.n == 10
    obra = next(f for f in r.fuentes if f.get("obra") and f["fecha"] == "2025-06")
    assert obra["pem"] == round(D(357000) / D("1.19") / 200 * costes.factor_ipc("2025-06", "2026-11"))
    # no entran en otra calidad
    assert costes.principal("unifamiliar_aislada", "alta", HOY, fuentes).n == 5


def test_obra_validaciones(con):
    with pytest.raises(DatoInvalido):
        costes.registrar_obra(con, fecha="junio", tipologia="unifamiliar_aislada", calidad="media",
                              superficie=100, importe=1000)
    with pytest.raises(DatoInvalido):
        costes.registrar_obra(con, fecha="2026-01", tipologia="unifamiliar_aislada", calidad="media",
                              superficie=0, importe=1000)


def test_horquilla_del_pem():
    e = EntradaPEM([Partida("distribuida", D(200)), Partida("no_distribuida", D(40))], calidad="media")
    r = pem.calcular(e, fecha=HOY, colegios=[])
    h = r.horquilla
    assert h["minimo"] <= h["bajo"] <= h["central"] <= h["alto"] <= h["maximo"]
    ref = r.referencias["distribuida"]
    assert h["bajo"] == 200 * ref["p25"] + 40 * r.referencias["no_distribuida"]["p25"]
    # una partida con módulo escrito a mano no se mueve
    e.partidas[1].modulo = D(800)
    h2 = pem.calcular(e, fecha=HOY, colegios=[]).horquilla
    assert h2["minimo"] - 200 * ref["minimo"] == 40 * 800


def test_guardar_usa_las_obras(con):
    from cerengest import expedientes as exp

    costes.registrar_obra(con, fecha="2026-06", tipologia="unifamiliar_aislada", calidad="media", superficie=100,
                          importe=200000, tipo_importe="PEM")
    id_e = exp.crear_expediente(con, "E26_090", "Vivienda")
    _, r = pem.guardar(con, id_e, EntradaPEM([Partida("distribuida", D(100))]))
    assert any(f.get("obra") for f in r.referencias["distribuida"]["fuentes"])
