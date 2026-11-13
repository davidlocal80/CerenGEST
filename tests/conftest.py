"""Las pruebas usan un almacén de claves en memoria: nunca tocan el de Windows."""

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


@pytest.fixture
def con(tmp_path):
    """Entidad de prueba recién creada."""
    from cerengest import entidad

    conexion, _ = entidad.crear_entidad(tmp_path, "prueba", "Entidad de prueba", "comunidad_bienes")
    yield conexion
    conexion.close()


@pytest.fixture(autouse=True)
def almacen_memoria():
    anterior = keyring.get_keyring()
    almacen = AlmacenMemoria()
    keyring.set_keyring(almacen)
    yield almacen
    keyring.set_keyring(anterior)
