"""P24: quitar una entidad de este equipo y eliminarla para todos."""

import re

import keyring
import pytest
from werkzeug.test import Client

from cerengest import claves, entidad, equipo
from cerengest import sincronizacion as sync
from cerengest import quitar_entidad
from cerengest import terceros as ter
from cerengest.web.lanzador import Lanzador

H = {"Host": "127.0.0.1"}
CONTRASENA = "contraseña del administrador"


@pytest.fixture
def lanzador(tmp_path, almacen_memoria):
    rutas = {c: tmp_path / c for c in ("datos", "copias", "exportaciones", "plantillas", "expedientes", "recibidos")}
    rutas["copias2"] = None
    lz = Lanzador(rutas, avisar=lambda _t: None)
    yield lz
    lz.cerrar()


def _post(c, lz, url, datos=None, **kw):
    return c.post(url, headers=H, data={"_token": lz.puerta.token, **(datos or {})}, **kw)


def _crear(lz, id_entidad, prueba):
    """Crea la entidad desde la pantalla, guarda la clave de recuperación y deja al administrador dentro."""
    c = Client(lz)
    c.get(f"/entrar?c={lz.codigo_entrada()}", headers=H)
    _post(c, lz, "/entidades/crear", {"id": id_entidad, "nombre": id_entidad.capitalize(), "tipo": "comunidad_bienes",
                                      "usuario": "david", "nombre_usuario": "David", "contrasena": CONTRASENA,
                                      "repetida": CONTRASENA, **({"prueba": "1"} if prueba else {})})
    html = c.get("/clave-de-recuperacion", headers=H).get_data(as_text=True)
    recuperacion = re.search(r'<code style="font-size:16px">([^<]+)</code>', html).group(1)
    _post(c, lz, "/clave-de-recuperacion")
    return c, recuperacion


def test_quitar_una_de_prueba_de_este_equipo(lanzador, almacen_memoria):
    c, _ = _crear(lanzador, "pruebas", prueba=True)
    assert "Quitar o eliminar la entidad" in c.get("/estudio", headers=H).get_data(as_text=True)   # en Configuración
    assert "Quitar de este equipo" in c.get("/entidad/quitar", headers=H).get_data(as_text=True)
    r = _post(c, lanzador, "/entidad/quitar", {"contrasena": "no es"})
    assert r.status_code == 403 and lanzador.actual is not None
    r = _post(c, lanzador, "/entidad/quitar", {"contrasena": CONTRASENA, "copia_final": "1"})
    html = r.get_data(as_text=True)
    assert r.status_code == 200 and "Último paso" in html and "Copia final" in html
    assert claves.leer_local("pruebas") is not None                    # aún no se ha borrado nada
    r = _post(c, lanzador, "/entidades/quitar")
    assert r.status_code == 302 and lanzador.actual is None
    assert not (lanzador.carpeta_datos / "pruebas.cgdb").exists()
    assert claves.leer_local("pruebas") is None and claves.leer_de_almacen("pruebas") is None
    assert "pruebas" not in equipo.usos_entidades() and equipo.ultima_entidad() is None
    assert list((lanzador.rutas["copias"] / "pruebas").glob("*.cgdb"))     # las copias se quedan
    html = c.get("/entidades", headers=H).get_data(as_text=True)
    assert "Entidades de este equipo" not in html and "Crear una entidad" in html
    # el último paso no se puede repetir ni hacer sin prepararlo
    assert "caducado" in _post(c, lanzador, "/entidades/quitar", follow_redirects=True).get_data(as_text=True)


def test_una_real_sin_sincronizar_no_se_quita_se_elimina_con_exportacion(lanzador, almacen_memoria):
    c, recuperacion = _crear(lanzador, "real", prueba=False)
    r = _post(c, lanzador, "/entidad/quitar", {"contrasena": CONTRASENA})
    assert r.status_code == 400 and "sería eliminarla" in r.get_data(as_text=True)
    # eliminar: hace falta la clave de recuperación y la exportación
    datos = {"contrasena": CONTRASENA, "recuperacion": "A" * 56, "contrasena_exportacion": "exportación larga",
             "repetida_exportacion": "exportación larga"}
    assert _post(c, lanzador, "/entidad/eliminar", datos).status_code == 403
    r = _post(c, lanzador, "/entidad/eliminar", {**datos, "recuperacion": recuperacion, "repetida_exportacion": "x"})
    assert r.status_code == 400 and "no coinciden" in r.get_data(as_text=True)
    r = _post(c, lanzador, "/entidad/eliminar", {**datos, "recuperacion": recuperacion})
    assert r.status_code == 200 and "Exportación cifrada" in r.get_data(as_text=True)
    exportados = sorted(p.suffix for p in lanzador.rutas["exportaciones"].iterdir())
    assert exportados == [".cgexp", ".xlsx"]
    _post(c, lanzador, "/entidad/quitar", {"contrasena": CONTRASENA})      # no cambia lo preparado
    r = _post(c, lanzador, "/entidad/eliminar", {**datos, "recuperacion": recuperacion})
    _post(c, lanzador, "/entidades/quitar")
    assert lanzador.actual is None and not (lanzador.carpeta_datos / "real.cgdb").exists()
    assert list((lanzador.rutas["copias"] / "real").glob("*.cgdb"))       # la copia del día se queda


def test_un_empleado_quita_pero_no_elimina(lanzador, almacen_memoria):
    from cerengest import usuarios as us

    c, _ = _crear(lanzador, "pruebas", prueba=True)
    con = lanzador.actual["con"]
    us.crear(con, "ana", "Ana", "empleado")
    us.fijar_contrasena(con, "ana", "contraseña de ana")
    _post(c, lanzador, "/salir")
    _post(c, lanzador, "/quien", {"usuario": "ana", "contrasena": "contraseña de ana"})
    html = c.get("/entidad/quitar", headers=H).get_data(as_text=True)
    assert "Quitar de este equipo" in html and "Eliminar la entidad para todos" not in html
    assert _post(c, lanzador, "/entidad/eliminar", {"contrasena": "contraseña de ana"}).status_code == 403


def test_no_se_quita_sin_sincronizar_salvo_que_se_confirme(lanzador, almacen_memoria, tmp_path):
    c, _ = _crear(lanzador, "pruebas", prueba=True)
    con = lanzador.actual["con"]
    dropbox = tmp_path / "dropbox"
    sync.vincular(con, dropbox, "david")
    ter.crear_tercero(con, codigo="C_001", nombre="Sin enviar")
    dropbox.rename(tmp_path / "dropbox_parado")                       # Dropbox parado: no se puede enviar
    r = _post(c, lanzador, "/entidad/quitar", {"contrasena": CONTRASENA})
    html = r.get_data(as_text=True)
    assert r.status_code == 409 and "No se ha podido sincronizar" in html and "sin enviar" in html
    r = _post(c, lanzador, "/entidad/quitar", {"contrasena": CONTRASENA, "aun_asi": "1"})
    assert r.status_code == 200 and "Último paso" in r.get_data(as_text=True)


def test_eliminar_para_todos_deja_la_marca_y_los_demas_paran(tmp_path, almacen_memoria):
    from conftest import AlmacenMemoria

    dropbox = tmp_path / "dropbox"
    almacenes = {"A": AlmacenMemoria(), "B": AlmacenMemoria()}
    keyring.set_keyring(almacenes["A"])
    a, recuperacion = entidad.crear_con_administrador(tmp_path / "pcA", "ceren", "CEREN", "comunidad_bienes",
                                                      usuario="david", nombre_usuario="David", contrasena=CONTRASENA,
                                                      repetida=CONTRASENA, prueba=True)
    ter.crear_tercero(a, codigo="C_001", nombre="Cliente")
    sync.vincular(a, dropbox, "david")
    sync.sincronizar(a, claves.leer_de_almacen("ceren"))
    keyring.set_keyring(almacenes["B"])
    b = entidad.unirse_a_entidad(tmp_path / "pcB", dropbox, "ceren", recuperacion, "david", "Portátil")
    keyring.set_keyring(almacenes["A"])
    sync.sincronizar(a, claves.leer_de_almacen("ceren"))
    try:
        quitar_entidad.marcar_eliminada(a, sync.configuracion(a), "david")
        assert [p.name for p in (dropbox / "ceren").iterdir()] == [quitar_entidad.MARCA]
        # una marca que no firma un socio conocido no vale
        falsa = dropbox / "otra"
        falsa.mkdir()
        (falsa / quitar_entidad.MARCA).write_text('{"entidad": "ceren", "dispositivo": "x", "firma": "AA=="}')
        assert quitar_entidad.leer_marca(a, falsa) is None
        # el otro equipo la ve al sincronizar, no escribe nada y se anota
        keyring.set_keyring(almacenes["B"])
        ter.crear_tercero(b, codigo="C_002", nombre="Tarde")
        with pytest.raises(sync.ErrorSincronizacion, match="eliminó para todos"):
            sync.sincronizar(b, claves.leer_de_almacen("ceren"))
        assert [p.name for p in (dropbox / "ceren").iterdir()] == [quitar_entidad.MARCA]
        assert b.execute("SELECT 1 FROM metadatos WHERE clave = 'eliminada_para_todos'").fetchone()
        nombres = quitar_entidad.nombres_en_el_almacen(b)
        assert "entidad:ceren" in nombres and any(n.startswith("firma:ceren:") for n in nombres)
    finally:
        a.close()
        b.close()
        keyring.set_keyring(almacenes["A"])
