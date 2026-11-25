"""P24: crear una entidad con su administrador y la marca de prueba."""

import pytest

from cerengest import claves, entidad, modulos
from cerengest import usuarios as us
from cerengest.terceros import DatoInvalido

CONTRASENA = "contraseña del administrador"


def _crear(carpeta, id_entidad="nueva", tipo="comunidad_bienes", **extra):
    datos = {"usuario": "ana", "nombre_usuario": "Ana", "contrasena": CONTRASENA, "repetida": CONTRASENA, **extra}
    return entidad.crear_con_administrador(carpeta, id_entidad, "Nueva", tipo, **datos)


def test_crear_con_administrador(tmp_path, almacen_memoria):
    con, recuperacion = _crear(tmp_path, prueba=True)
    try:
        assert [u["id"] for u in us.lista(con)] == ["ana"]
        assert us.es_socio(con, "ana") and us.comprobar_contrasena(con, "ana", CONTRASENA)
        assert entidad.de_prueba(con) is True
        assert modulos.activos(con) == modulos.de_partida("estudio") and modulos.revisados(con)
        assert entidad.es_su_recuperacion(con, recuperacion)
        assert not entidad.es_su_recuperacion(con, "no es una clave")
        # en la lista de este equipo sale con su marca
        base = next(b for b in entidad.bases_en(tmp_path) if b.id == "nueva")
        assert base.nombre == "Nueva" and base.de_prueba is True
    finally:
        con.close()


def test_persona_de_solo_economia(tmp_path, almacen_memoria):
    con, _ = _crear(tmp_path, "yo", "persona_fisica", clase="economia")
    try:
        assert modulos.activos(con) == modulos.de_partida("economia")
        assert entidad.de_prueba(con) is False and not modulos.por_revisar(con)
    finally:
        con.close()
    con, _ = _crear(tmp_path, "otra", "persona_fisica")
    try:
        assert modulos.activos(con) == modulos.de_partida("actividad")      # según el tipo
    finally:
        con.close()


@pytest.mark.parametrize("cambio,mensaje", [
    ({"repetida": "otra contraseña larga"}, "no coinciden"),
    ({"contrasena": "corta", "repetida": "corta"}, "al menos"),
    ({"usuario": "Ana López"}, "minúsculas"),
    ({"usuario": "sistema"}, "minúsculas"),
    ({"nombre_usuario": " "}, "nombre del administrador"),
    ({"clase": "otra"}, "qué vas a usar"),
])
def test_no_se_crea_nada_si_falta_algo(tmp_path, almacen_memoria, cambio, mensaje):
    with pytest.raises(DatoInvalido, match=mensaje):
        _crear(tmp_path, **cambio)
    assert not list(tmp_path.glob("*.cgdb")) and claves.leer_de_almacen("nueva") is None


def test_entidad_de_antes_sin_marcar(con):
    assert entidad.de_prueba(con) is None
    entidad.marcar_de_prueba(con, False)
    assert entidad.de_prueba(con) is False
