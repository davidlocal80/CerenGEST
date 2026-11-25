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


CONTRASENA = "contraseña del administrador"


def _crear(c, lz, id_entidad, nombre, tipo="comunidad_bienes", **extra):
    """P24: crear una entidad con su administrador («david») desde la pantalla de entidades."""
    return _post(c, lz, "/entidades/crear", {"id": id_entidad, "nombre": nombre, "tipo": tipo, "usuario": "david",
                                             "nombre_usuario": "David", "contrasena": CONTRASENA,
                                             "repetida": CONTRASENA, **extra})


def _poner_la_primera(c, lz, usuario="david"):
    """P24: en una entidad sin ninguna contraseña, el primero en entrar elige la suya."""
    r = _post(c, lz, "/quien", {"modo": "primera", "usuario": usuario, "nueva": "contraseña de prueba",
                                "repetida": "contraseña de prueba"})
    assert r.status_code == 302, r.status_code


def test_sin_entidad_abierta_todo_va_a_la_pantalla_de_entidades(lanzador):
    c = _cliente(lanzador)
    r = c.get("/", headers=H)
    assert r.status_code == 302 and r.headers["Location"].endswith("/entidades")
    html = _texto(c.get("/entidades", headers=H))
    # P24: en un equipo limpio, solo las dos opciones (y la demo aparte); ningún nombre de entidad ni de usuario
    assert "Crear una entidad" in html and "Unirme a una entidad" in html and "Ver la demo" in html
    assert "Entidades de este equipo" not in html and "Clave de recuperación" not in html


def test_sin_sesion_no_se_ve(lanzador):
    assert Client(lanzador).get("/entidades", headers=H).status_code == 403


def test_crear_cambiar_y_volver(lanzador):
    c = _cliente(lanzador)
    r = _crear(c, lanzador, "ceren", "CEREN Arquitectura C.B.")
    assert r.status_code == 302 and r.headers["Location"].endswith("/clave-de-recuperacion")
    # P24: el administrador ya está dentro, pero no se sigue hasta guardar la clave de recuperación
    r = c.get("/", headers=H)
    assert r.status_code == 302 and r.headers["Location"].endswith("/clave-de-recuperacion")
    html = _texto(c.get("/clave-de-recuperacion", headers=H))
    assert "Ya la he guardado" in html
    token = re.search(r'name="_token" value="([^"]+)"', html).group(1)
    c.post("/clave-de-recuperacion", headers=H, data={"_token": token})
    html = _texto(c.get("/", headers=H, follow_redirects=True))
    assert "CEREN Arquitectura C.B." in html and "usuario-actual" in html
    assert "Cambiar de entidad" in html and "DATOS DE PRUEBA" not in html
    assert equipo.ultima_entidad() == "ceren"
    # Cambiar de entidad: se cierra y se vuelve a la lista, sin volver a entrar
    token = re.search(r'name="_token" value="([^"]+)"', html).group(1)
    assert c.post("/entidades/cerrar", headers=H, data={"_token": token}).status_code == 302
    assert lanzador.actual is None
    html = _texto(c.get("/entidades", headers=H))
    assert "CEREN Arquitectura C.B." in html and "Entidades de este equipo" in html and "(de prueba)" not in html
    _post(c, lanzador, "/entidades/abrir", {"entidad": "ceren"})
    assert lanzador.actual["id"] == "ceren"
    html = _texto(c.get("/", headers=H, follow_redirects=True))
    assert "CEREN Arquitectura C.B." in html and "Entrar en otra entidad" in html      # P24: se vuelve a entrar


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
    r = c.get("/", headers=H)
    assert r.status_code == 302 and r.headers["Location"].endswith("/quien")   # P24: ya no entra solo
    _poner_la_primera(c, lanzador)
    assert c.get("/", headers=H).status_code == 200
    _post(c, lanzador, "/entidades/cerrar")
    _post(c, lanzador, "/entidades/abrir", {"entidad": "demo"})
    r = c.get("/", headers=H)
    assert r.status_code == 302 and r.headers["Location"].endswith("/quien")   # en la demo hay dos: se elige


def test_errores_se_ensenan_en_la_pantalla(lanzador):
    c = _cliente(lanzador)
    r = _crear(c, lanzador, "Con Espacios", "X")
    assert r.headers["Location"].endswith("/entidades?paso=crear")
    html = _texto(c.get("/entidades?paso=crear", headers=H))
    assert "minúsculas" in html and lanzador.actual is None and 'value="X"' in html
    assert CONTRASENA not in html                                   # la contraseña no se vuelve a pintar
    # P24: contraseñas que no coinciden o cortas: no se crea nada
    _crear(c, lanzador, "nueva", "Nueva", repetida="otra contraseña larga")
    assert "no coinciden" in _texto(c.get("/entidades?paso=crear", headers=H))
    _crear(c, lanzador, "nueva", "Nueva", contrasena="corta", repetida="corta")
    assert "al menos" in _texto(c.get("/entidades?paso=crear", headers=H))
    assert not (lanzador.carpeta_datos / "nueva.cgdb").exists() and claves.leer_de_almacen("nueva") is None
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
    assert "david" not in html.lower().replace("ver la demo", "")         # P24: no se enseña lo que no se abre
    html = _texto(c.get("/entidades?paso=otras", headers=H))
    assert "Abrir con la clave de recuperación" in html and "Hay 1 base" in html
    _post(c, lanzador, "/entidades/recuperar", {"entidad": "david", "recuperacion": recuperacion})
    assert lanzador.actual["id"] == "david"


# --- P16: «Cerrar CerenGEST» (instalado no hay consola en la que pulsar Ctrl+C) ---

def test_cerrar_cerengest_cierra_la_entidad_y_para_el_programa(lanzador):
    parado = []
    lanzador.al_apagar = lambda: parado.append(True)
    c = _cliente(lanzador)
    _crear(c, lanzador, "ana", "Ana", "persona_fisica", prueba="1")
    assert lanzador.actual is not None
    assert "Cerrar CerenGEST" in _texto(c.get("/clave-de-recuperacion", headers=H))            # en la cabecera de la entidad abierta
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
