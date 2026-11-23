"""P5, tarea 7: elegir, crear e importar entidades desde la aplicación (lanzador)."""

import io
import re

import pytest
from werkzeug.test import Client

from cerengest import claves, copias, entidad, equipo
from cerengest import terceros as ter
from cerengest.web.lanzador import Lanzador

H = {"Host": "127.0.0.1"}


@pytest.fixture
def lanzador(tmp_path):
    rutas = {c: tmp_path / c for c in ("datos", "copias", "exportaciones", "plantillas", "expedientes", "recibidos")}
    rutas["copias2"] = None
    lz = Lanzador(rutas, avisar=lambda _t: None)
    yield lz
    lz.cerrar()


def _cliente(lz):
    c = Client(lz)
    r = c.get(f"/entrar?c={lz.codigo_entrada()}", headers=H)
    assert r.status_code == 302
    return c


def _post(c, lz, url, datos=None, **kw):
    return c.post(url, headers=H, data={"_token": lz.puerta.token, **(datos or {})}, **kw)


def _texto(r):
    return r.get_data(as_text=True)


def test_sin_entidad_abierta_todo_va_a_la_pantalla_de_entidades(lanzador):
    c = _cliente(lanzador)
    r = c.get("/", headers=H)
    assert r.status_code == 302 and r.headers["Location"].endswith("/entidades")
    html = _texto(c.get("/entidades", headers=H))
    assert "Crear una entidad nueva" in html and "Abrir la demo" in html


def test_sin_sesion_no_se_ve(lanzador):
    assert Client(lanzador).get("/entidades", headers=H).status_code == 403


def test_crear_cambiar_y_volver(lanzador):
    c = _cliente(lanzador)
    r = _post(c, lanzador, "/entidades/crear", {"id": "ceren", "nombre": "CEREN Arquitectura C.B.",
                                                "tipo": "comunidad_bienes"})
    assert r.status_code == 302
    html = _texto(c.get("/", headers=H, follow_redirects=True))
    assert "CEREN Arquitectura C.B." in html and "clave de recuperación sin guardar" in html
    assert "Cambiar de entidad" in html and "DATOS DE PRUEBA" not in html
    assert equipo.ultima_entidad() == "ceren"
    # Cambiar de entidad: se cierra y se vuelve a la lista, sin volver a entrar
    token = re.search(r'name="_token" value="([^"]+)"', html).group(1)
    assert c.post("/entidades/cerrar", headers=H, data={"_token": token}).status_code == 302
    assert lanzador.actual is None
    html = _texto(c.get("/entidades", headers=H))
    assert "CEREN Arquitectura C.B." in html
    _post(c, lanzador, "/entidades/abrir", {"entidad": "ceren"})
    assert lanzador.actual["id"] == "ceren"
    assert "CEREN Arquitectura C.B." in _texto(c.get("/", headers=H, follow_redirects=True))


def test_abrir_la_demo_lleva_la_banda(lanzador, copia_demo):
    con, _ = copia_demo(lanzador.carpeta_datos)
    con.close()
    c = _cliente(lanzador)
    _post(c, lanzador, "/entidades/abrir", {"entidad": "demo"})
    assert "DATOS DE PRUEBA" in _texto(c.get("/", headers=H, follow_redirects=True))


def test_el_usuario_se_elige_en_cada_entidad(lanzador, copia_demo):
    from cerengest import usuarios as us

    con, _ = copia_demo(lanzador.carpeta_datos)
    us.crear(con, "ana", "Ana", "socio")
    us.crear(con, "miguel", "Miguel", "socio")
    con.close()
    entidad.crear_entidad(lanzador.carpeta_datos, "ceren", "CEREN", "comunidad_bienes")[0].close()
    c = _cliente(lanzador)
    _post(c, lanzador, "/entidades/abrir", {"entidad": "ceren"})
    assert c.get("/", headers=H).status_code == 200            # un solo usuario sin contraseña: entra solo
    _post(c, lanzador, "/entidades/cerrar")
    _post(c, lanzador, "/entidades/abrir", {"entidad": "demo"})
    r = c.get("/", headers=H)
    assert r.status_code == 302 and r.headers["Location"].endswith("/quien")   # en la demo hay dos: se elige


def test_errores_se_ensenan_en_la_pantalla(lanzador):
    c = _cliente(lanzador)
    r = _post(c, lanzador, "/entidades/crear", {"id": "Con Espacios", "nombre": "X", "tipo": "comunidad_bienes"},
              follow_redirects=True)
    assert "minúsculas" in _texto(r) and lanzador.actual is None
    r = _post(c, lanzador, "/entidades/abrir", {"entidad": "noexiste"}, follow_redirects=True)
    assert "No existe la entidad" in _texto(r)
    assert c.post("/entidades/abrir", headers=H, data={"_token": "otro", "entidad": "x"}).status_code == 403


@pytest.mark.lenta
def test_importar_una_exportacion(lanzador, con, tmp_path):
    ter.crear_tercero(con, nombre="Viene de fuera")
    archivo = copias.exportar_con_contrasena(con, tmp_path / "fuera" / "prueba.cgexp", "una contraseña larga")
    from conftest import equipo_nuevo

    equipo_nuevo()
    c = _cliente(lanzador)
    r = _post(c, lanzador, "/entidades/importar",
              {"archivo": (io.BytesIO(archivo.read_bytes()), "prueba.cgexp"), "contrasena": "una contraseña larga"},
              content_type="multipart/form-data")
    assert r.status_code == 302 and lanzador.actual["id"] == "prueba"
    assert lanzador.actual["con"].execute("SELECT nombre FROM terceros").fetchone()[0] == "Viene de fuera"
    assert not list(lanzador.carpeta_datos.glob(".importando-*"))


def test_abrir_con_la_clave_de_recuperacion(lanzador, tmp_path):
    con, recuperacion = entidad.crear_entidad(tmp_path / "pc", "david", "David", "persona_fisica")
    maestra = claves.leer_de_almacen("david")
    entidad._rekey(con, maestra)          # base de antes de P5, traída de otro equipo
    con.close()
    lanzador.carpeta_datos.mkdir(parents=True)
    (tmp_path / "pc" / "david.cgdb").replace(lanzador.carpeta_datos / "david.cgdb")
    claves.borrar_de_almacen("david")
    claves.borrar_local("david")
    c = _cliente(lanzador)
    html = _texto(c.get("/entidades", headers=H))
    assert "Abrir con la clave de recuperación" in html
    _post(c, lanzador, "/entidades/recuperar", {"entidad": "david", "recuperacion": recuperacion})
    assert lanzador.actual["id"] == "david"


# --- P16: «Cerrar CerenGEST» (instalado no hay consola en la que pulsar Ctrl+C) ---

def test_cerrar_cerengest_cierra_la_entidad_y_para_el_programa(lanzador):
    parado = []
    lanzador.al_apagar = lambda: parado.append(True)
    c = _cliente(lanzador)
    _post(c, lanzador, "/entidades/crear", {"id": "ana", "nombre": "Ana", "tipo": "persona_fisica"})
    assert lanzador.actual is not None
    assert "Cerrar CerenGEST" in _texto(c.get("/", headers=H))            # en la cabecera de la entidad abierta
    r = _post(c, lanzador, "/entidades/apagar")
    assert r.status_code == 200 and "CerenGEST está cerrado" in _texto(r)
    assert parado == [True] and lanzador.actual is None                   # base cerrada antes de parar


def test_cerrar_cerengest_exige_sesion_y_testigo(lanzador):
    parado = []
    lanzador.al_apagar = lambda: parado.append(True)
    assert Client(lanzador).post("/entidades/apagar", headers=H).status_code == 403          # sin sesión
    c = _cliente(lanzador)
    assert c.post("/entidades/apagar", headers=H, data={"_token": "otro"}).status_code == 403
    assert "Cerrar CerenGEST" in _texto(c.get("/entidades", headers=H))
    assert parado == []


def test_el_instalador_puede_cerrarlo_con_la_clave_de_reentrada(lanzador):
    """Al actualizar, el instalador pide al CerenGEST abierto que se cierre: lo conoce por el archivo de
    instancia, que solo puede leer el mismo usuario de Windows."""
    from cerengest.web import sesion

    parado = []
    lanzador.al_apagar = lambda: parado.append(True)
    sin_sesion = Client(lanzador)
    r = sin_sesion.post("/entidades/apagar", headers={**H, sesion.CABECERA_REENTRADA: "no es"})
    assert r.status_code == 403 and parado == []
    r = sin_sesion.post("/entidades/apagar", headers={**H, sesion.CABECERA_REENTRADA: lanzador.puerta.clave_reentrada})
    assert r.status_code == 200 and parado == [True]


def test_sin_servidor_que_parar_solo_se_cierra_la_entidad(lanzador):
    c = _cliente(lanzador)
    r = _post(c, lanzador, "/entidades/apagar")
    assert r.status_code == 302 and r.headers["Location"].endswith("/entidades")
