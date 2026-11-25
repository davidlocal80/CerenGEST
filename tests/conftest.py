"""Configuración común de las pruebas.

- Almacén de claves en memoria: nunca se toca el de Windows.
- Rapidez: la entidad vacía y la demo se crean una sola vez por sesión de pruebas; cada prueba trabaja con una
  copia del archivo `.cgdb`. Además, las conexiones de las pruebas no esperan a que el disco confirme cada
  escritura (`synchronous = OFF`): en un disco mecánico eso costaba más de un segundo por prueba. El programa
  real no cambia.
"""

import shutil
from pathlib import Path

import keyring
import pytest
from keyring.backend import KeyringBackend


class AlmacenMemoria(KeyringBackend):
    priority = 1

    def __init__(self):
        super().__init__()
        self.datos = {}

    def get_password(self, service, username):
        return self.datos.get((service, username))

    def set_password(self, service, username, password):
        self.datos[(service, username)] = password

    def delete_password(self, service, username):
        if (service, username) not in self.datos:
            raise keyring.errors.PasswordDeleteError(username)
        del self.datos[(service, username)]


def equipo_nuevo():
    """Desde aquí, el almacén de claves es el de otro equipo (vacío). La fixture `almacen_memoria` deja el de
    antes al terminar la prueba. Desde P5 cada equipo tiene su clave local: dos «equipos» de una prueba no
    pueden compartir almacén.

    Excepción (P6): las claves de firma y de recepción de la sincronización (`firma:` y
    `recepcion:<entidad>:<equipo>`, una por equipo y sin
    choques) se conservan, porque una prueba sigue sincronizando con los «equipos» anteriores."""
    nuevo = AlmacenMemoria()
    anterior = keyring.get_keyring()
    for (servicio, nombre), valor in getattr(anterior, "datos", {}).items():
        if nombre.startswith(("firma:", "recepcion:")):
            nuevo.datos[(servicio, nombre)] = valor
    keyring.set_keyring(nuevo)


@pytest.fixture(scope="session", autouse=True)
def _escrituras_sin_esperar_al_disco():
    from cerengest import entidad

    original = entidad._conectar

    def conectar(ruta, clave):
        conexion = original(ruta, clave)
        conexion.execute("PRAGMA synchronous = OFF")
        return conexion

    entidad._conectar = conectar
    yield
    entidad._conectar = original


@pytest.fixture(scope="session", autouse=True)
def _configuracion_en_carpeta_temporal(tmp_path_factory):
    """El registro de errores y la configuración de este equipo de las pruebas no van a %APPDATA%."""
    import os

    carpeta = tmp_path_factory.mktemp("appdata")
    nuevas = {"CERENGEST_REGISTRO": str(carpeta / "registro" / "cerengest.log"),
              "CERENGEST_EQUIPO": str(carpeta / "equipo.json"),
              # el primer usuario de una entidad se llama como la sesión de Windows: en las pruebas, «david»
              "USERNAME": "david"}
    anteriores = {k: os.environ.get(k) for k in nuevas}
    os.environ.update(nuevas)
    yield
    for k, v in anteriores.items():
        if v is None:
            os.environ.pop(k, None)
        else:
            os.environ[k] = v


@pytest.fixture
def entrar():
    """entrar(app) → cliente de pruebas con la sesión abierta por /entrar, como el navegador al arrancar."""

    def _entrar(app):
        app.testing = True
        # P24: en las pruebas, el único usuario sin contraseña («david») entra solo, como en la demo
        app.config["ENTRADA_DIRECTA"] = True
        app.config["SERVER_NAME"] = "127.0.0.1"   # mismo host en todas las peticiones (la cookie va por host)
        cliente = app.test_client()
        r = cliente.get(f"/entrar?c={app.config['CODIGO_ENTRADA']}")
        assert r.status_code == 302, r.status_code
        return cliente

    return _entrar


@pytest.fixture
def cambiar_a():
    """cambiar_a(cliente, usuario) → el mismo cliente, ya dentro como `usuario` (sin pasar por la pantalla de
    entrada, que desde P24 pide la contraseña)."""

    def _cambiar(cliente, usuario):
        with cliente.session_transaction() as s:
            s["usuario"] = usuario
            s["entidad"] = cliente.application.config["ID_ENTIDAD"]
            s.pop("elegir", None)
        return cliente

    return _cambiar


@pytest.fixture(scope="session")
def _plantillas(tmp_path_factory, _escrituras_sin_esperar_al_disco):
    """Entidad vacía ya migrada y demo completa, creadas una vez. {nombre: (ruta, clave, recuperación)}."""
    from cerengest import claves, entidad
    from cerengest.demo import crear_demo

    anterior = keyring.get_keyring()
    keyring.set_keyring(AlmacenMemoria())
    try:
        carpeta = tmp_path_factory.mktemp("plantillas")
        conexion, recuperacion_vacia = entidad.crear_entidad(
            carpeta / "vacia", "prueba", "Entidad de prueba", "comunidad_bienes"
        )
        conexion.close()
        conexion, recuperacion_demo = crear_demo(carpeta / "demo")
        conexion.close()
        # P15: la entidad de una persona física (sus bolsas de partida no son las de la comunidad)
        conexion, recuperacion_persona = entidad.crear_entidad(
            carpeta / "persona", "prueba_persona", "Persona de prueba", "persona_fisica"
        )
        conexion.close()
        # P25: una pareja o familia sin NIF (lo común, sin socios ni modelos)
        conexion, recuperacion_grupo = entidad.crear_entidad(
            carpeta / "grupo", "prueba_grupo", "Pareja de prueba", "grupo"
        )
        conexion.close()
        return {
            "prueba_grupo": (entidad.ruta_entidad(carpeta / "grupo", "prueba_grupo"),
                             claves.leer_de_almacen("prueba_grupo"), claves.leer_local("prueba_grupo"),
                             recuperacion_grupo),
            "prueba_persona": (entidad.ruta_entidad(carpeta / "persona", "prueba_persona"),
                               claves.leer_de_almacen("prueba_persona"), claves.leer_local("prueba_persona"),
                               recuperacion_persona),
            "prueba": (entidad.ruta_entidad(carpeta / "vacia", "prueba"), claves.leer_de_almacen("prueba"),
                       claves.leer_local("prueba"), recuperacion_vacia),
            "demo": (entidad.ruta_entidad(carpeta / "demo", "demo"), claves.leer_de_almacen("demo"),
                     claves.leer_local("demo"), recuperacion_demo),
        }
    finally:
        keyring.set_keyring(anterior)


def _abrir_copia(plantillas, nombre, carpeta):
    """Copia la plantilla a `carpeta`, guarda sus claves (maestra y local) en el almacén de la prueba y la abre."""
    from cerengest import claves, entidad

    origen, maestra, local, recuperacion = plantillas[nombre]
    carpeta = Path(carpeta)
    carpeta.mkdir(parents=True, exist_ok=True)
    destino = carpeta / origen.name
    shutil.copyfile(origen, destino)
    claves.guardar_en_almacen(nombre, maestra)
    claves.guardar_local(nombre, local)
    return entidad.abrir_entidad(destino, local), recuperacion


@pytest.fixture
def con(tmp_path, _plantillas, almacen_memoria):
    """Entidad de prueba vacía (copia de la plantilla de la sesión)."""
    conexion, _ = _abrir_copia(_plantillas, "prueba", tmp_path)
    yield conexion
    conexion.close()


@pytest.fixture
def con_persona(tmp_path, _plantillas, almacen_memoria):
    """Entidad vacía de una persona física (P15), copia de la plantilla de la sesión."""
    conexion, _ = _abrir_copia(_plantillas, "prueba_persona", tmp_path / "persona")
    yield conexion
    conexion.close()


@pytest.fixture
def con_grupo(tmp_path, _plantillas, almacen_memoria):
    """Entidad vacía de una pareja o familia sin NIF (P25), copia de la plantilla de la sesión."""
    conexion, _ = _abrir_copia(_plantillas, "prueba_grupo", tmp_path / "grupo")
    yield conexion
    conexion.close()


@pytest.fixture
def copia_demo(_plantillas, almacen_memoria):
    """Sustituto rápido de `crear_demo(carpeta)`: devuelve (conexión, clave de recuperación) de una copia."""
    return lambda carpeta: _abrir_copia(_plantillas, "demo", carpeta)


@pytest.fixture(autouse=True)
def almacen_memoria():
    anterior = keyring.get_keyring()
    almacen = AlmacenMemoria()
    keyring.set_keyring(almacen)
    yield almacen
    keyring.set_keyring(anterior)


@pytest.fixture(autouse=True)
def _sin_outlook(monkeypatch):
    """Las pruebas nunca abren el Outlook de este equipo (P8): como si no estuviera. `test_correo` pone uno falso."""
    from contextlib import contextmanager

    from cerengest import outlook
    from cerengest.terceros import DatoInvalido

    @contextmanager
    def no_disponible():
        raise DatoInvalido(outlook.NO_DISPONIBLE)
        yield  # pragma: no cover

    monkeypatch.setattr(outlook, "_sesion", no_disponible)
