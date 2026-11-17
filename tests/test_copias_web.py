"""P5, tarea 6: Configuración → Copias y claves."""

import sqlite3

import pytest

from cerengest import claves, copias, entidad
from cerengest import terceros as ter
from cerengest import usuarios as us
from cerengest.web import crear_app
from test_web import _get, _get_seguro, _token

H = {"Host": "127.0.0.1"}


@pytest.fixture
def web(con, tmp_path, entrar):
    app = crear_app(con, clave=claves.leer_de_almacen("prueba"), carpeta_copias=tmp_path / "copias",
                    carpeta_exportaciones=tmp_path / "exportaciones", carpeta_plantillas=tmp_path / "plantillas")
    c = entrar(app)
    return c, con, tmp_path


def _post(c, url, datos):
    token = _token(_get(c, "/copias"))
    return c.post(url, headers=H, data={"_token": token, **datos}, follow_redirects=True).get_data(as_text=True)


def test_pantalla_y_copia_ahora(web):
    c, con, tmp = web
    html = _get_seguro(c, "/copias")
    assert "Todavía no hay copias" in html and "Nunca se ha probado" in html
    html = _post(c, "/copias/ahora", {})
    assert "Copia hecha y verificada" in html
    assert len(copias.listar(tmp / "copias", "prueba")) == 1
    assert "Copias y claves" in _get(c, "/")  # el aviso de Inicio lleva aquí


def test_probar_una_copia(web):
    c, con, tmp = web
    ter.crear_tercero(con, nombre="Cliente", es_cliente=1)
    copia = copias.hacer_copia(con, tmp / "copias", claves.leer_de_almacen("prueba"))
    html = _post(c, "/copias/probar", {"copia": copia.ruta.name})
    assert "se restaura bien" in html and "1 clientes" in html
    assert copias.fecha_probada(con) is not None
    assert not list(tmp.rglob(".probando-copia-*"))       # la carpeta temporal se borra
    assert c.post("/copias/probar", headers=H, data={"_token": _token(html), "copia": "../otra.cgdb"}).status_code == 404


def test_restaurar_se_deja_para_el_siguiente_arranque(web):
    c, con, tmp = web
    ter.crear_tercero(con, nombre="Antes")
    copia = copias.hacer_copia(con, tmp / "copias", claves.leer_de_almacen("prueba"))
    ter.crear_tercero(con, nombre="Después")
    html = _post(c, "/copias/restaurar", {"copia": copia.ruta.name, "confirmacion": "otra cosa"})
    assert "escribe el nombre de la entidad" in html and copias.pendiente("prueba") is None
    html = _post(c, "/copias/restaurar", {"copia": copia.ruta.name, "confirmacion": "entidad de prueba"})
    assert "Cierra CerenGEST y vuelve a abrirlo" in html
    assert copias.pendiente("prueba") and "Restauración preparada" in _get(c, "/copias")
    # Siguiente arranque: con la entidad cerrada, antes de abrirla
    ruta = entidad.ruta_de(con)
    con.close()
    assert "Restaurada la copia" in copias.ejecutar_pendiente("prueba", ruta.parent)
    assert copias.pendiente("prueba") is None
    otra = entidad.abrir_entidad(ruta)
    assert [f[0] for f in otra.execute("SELECT nombre FROM terceros")] == ["Antes"]
    otra.close()
    assert copias.ejecutar_pendiente("prueba", ruta.parent) is None


def test_anular_la_restauracion(web):
    c, con, tmp = web
    copia = copias.hacer_copia(con, tmp / "copias", claves.leer_de_almacen("prueba"))
    copias.dejar_pendiente("prueba", copia.ruta)
    _post(c, "/copias/restaurar/anular", {})
    assert copias.pendiente("prueba") is None


def test_exportar_en_abierto_a_sqlite(web):
    c, con, tmp = web
    ter.crear_tercero(con, nombre="Legible sin CerenGEST")
    html = _post(c, "/exportar/sqlite", {})
    assert "Exportado sin cifrar" in html
    archivo = next((tmp / "exportaciones").glob("*_sin_cifrar.sqlite"))
    abierto = sqlite3.connect(archivo)
    assert abierto.execute("SELECT nombre FROM terceros").fetchone()[0] == "Legible sin CerenGEST"
    assert abierto.execute("SELECT count(*) FROM metadatos WHERE clave LIKE 'sync\\_%' ESCAPE '\\'").fetchone()[0] == 0
    abierto.close()


def test_exportar_con_contrasena_que_no_coincide(web):
    c, con, tmp = web
    html = _post(c, "/exportar/contrasena", {"contrasena": "una contraseña larga", "repetida": "otra"})
    assert "no coinciden" in html and not (tmp / "exportaciones").exists()


def test_clave_de_recuperacion_pide_la_contrasena(web):
    c, con, tmp = web
    html = _post(c, "/copias/clave-de-recuperacion", {"contrasena": ""})
    assert "ponte antes una contraseña" in html
    us.fijar_contrasena(con, "david", "una contraseña buena")
    html = _post(c, "/copias/clave-de-recuperacion", {"contrasena": "mala"})
    assert "no es correcta" in html
    r = c.post("/copias/clave-de-recuperacion", headers=H,
               data={"_token": _token(_get(c, "/copias")), "contrasena": "una contraseña buena"})
    assert r.status_code == 200 and r.headers["Cache-Control"] == "no-store"
    assert claves.a_recuperacion(claves.leer_de_almacen("prueba")) in r.get_data(as_text=True)


def test_cambiar_la_clave_de_este_equipo(web):
    c, con, tmp = web
    anterior = claves.leer_local("prueba")
    html = _post(c, "/copias/clave-local", {})
    assert "Clave de este equipo cambiada" in html
    assert claves.leer_local("prueba") != anterior
    assert con.execute("SELECT count(*) FROM terceros").fetchone()[0] >= 0   # la conexión sigue valiendo
