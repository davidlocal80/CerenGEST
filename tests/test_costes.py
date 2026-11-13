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
