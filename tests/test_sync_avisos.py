"""P6 · A5.3–A5.5: referencias rotas, cambios cruzados y códigos repetidos."""

import re
import time

import pytest

from cerengest import claves, entidad
from cerengest import expedientes as exp
from cerengest import sincronizacion as sync
from cerengest import sync_codigos as codigos
from cerengest import sync_recepcion as recepcion
from cerengest import terceros as ter
from cerengest.terceros import DatoInvalido
from cerengest.web import crear_app
from conftest import equipo_nuevo
from test_sincronizacion import volcado_completo


def sinc(con):
    return sync.sincronizar(con, claves.leer_de_almacen("ceren"))


@pytest.fixture
def entorno(tmp_path):
    dropbox = tmp_path / "Dropbox"
    dropbox.mkdir()
    a, recuperacion = entidad.crear_entidad(tmp_path / "pcA", "ceren", "CEREN", "comunidad_bienes")
    ter.crear_tercero(a, codigo="C_001", nombre="María López")
    sync.vincular(a, dropbox, "david")
    sinc(a)
    equipo_nuevo()
    b = entidad.unirse_a_entidad(tmp_path / "pcB", dropbox, "ceren", recuperacion, "socio", "Portátil")
    sinc(a)
    yield {"a": a, "b": b, "recuperacion": recuperacion}
    a.close()
    b.close()


def _id_tercero(con, codigo="C_001"):
    return con.execute("SELECT id FROM terceros WHERE codigo = ?", (codigo,)).fetchone()[0]


def _telefono(con):
    return con.execute("SELECT telefono FROM terceros WHERE codigo = 'C_001'").fetchone()[0]


# --- Cambios cruzados ------------------------------------------------------------------------------------

def test_mismo_campo_sin_verse_deja_aviso_en_quien_pierde(entorno):
    a, b = entorno["a"], entorno["b"]
    ter.modificar_tercero(a, _id_tercero(a), telefono="111")
    sinc(a)
    time.sleep(0.005)
    ter.modificar_tercero(b, _id_tercero(b), telefono="222")      # b no ha visto el 111
    sinc(b); sinc(a)
    assert _telefono(a) == _telefono(b) == "222"
    (aviso,) = recepcion.avisos(a, clase="cruzado")
    assert (aviso["tabla"], aviso["campo"], aviso["valor_aqui"], aviso["valor_ganador"], aviso["usuario"]) == (
        "terceros", "telefono", '"111"', '"222"', "socio")
    assert "María López" in aviso["texto"]
    assert recepcion.avisos(b, clase="cruzado") == []              # el suyo ha ganado: nada que avisar
    # reponer el de aquí: es un cambio nuevo y llega a todos
    codigos.reponer(a, aviso["id"])
    assert recepcion.avisos(a, clase="cruzado") == []
    sinc(a); sinc(b)
    assert _telefono(a) == _telefono(b) == "111"
    assert recepcion.avisos(b, clase="cruzado") == []              # b ya había visto el suyo pisado: no es cruzado


def test_un_cambio_posterior_que_ya_vio_el_mio_no_es_cruzado(entorno):
    a, b = entorno["a"], entorno["b"]
    ter.modificar_tercero(a, _id_tercero(a), telefono="111")
    sinc(a); sinc(b)
    ter.modificar_tercero(b, _id_tercero(b), telefono="333")
    sinc(b); sinc(a)
    assert _telefono(a) == "333"
    assert recepcion.avisos(a, clase="cruzado") == []


def test_campos_distintos_no_son_cruzados(entorno):
    a, b = entorno["a"], entorno["b"]
    ter.modificar_tercero(a, _id_tercero(a), telefono="111")
    ter.modificar_tercero(b, _id_tercero(b), email="m@example.com")
    sinc(a); sinc(b); sinc(a)
    assert recepcion.avisos(a) == [] and recepcion.avisos(b) == []


def test_lo_contable_no_se_repone(entorno):
    a = entorno["a"]
    recepcion.avisar(a, "cruzado", "x", tabla="operaciones", pk='{"id":"o1"}', campo="concepto",
                     valor_aqui='"a"', valor_ganador='"b"')
    (aviso,) = recepcion.avisos(a, clase="cruzado")
    assert not codigos.se_puede_reponer(aviso)
    with pytest.raises(DatoInvalido, match="operación"):
        codigos.reponer(a, aviso["id"])


# --- Referencias rotas ---------------------------------------------------------------------------------

def test_referencia_rota_por_otro_equipo_deja_aviso(entorno):
    a, b = entorno["a"], entorno["b"]
    ter.crear_tercero(a, codigo="C_002", nombre="Cliente que se borra")
    sinc(a); sinc(b)
    exp.crear_expediente(b, "E26_001", "Encargo nuevo", cliente_id=_id_tercero(b, "C_002"))   # sin conexión
    a.execute("DELETE FROM terceros WHERE codigo = 'C_002'")                                  # en A, sin uso
    sinc(a); sinc(b); sinc(a)
    for con in (a, b):
        (aviso,) = recepcion.avisos(con, clase="referencias")
        assert "expedientes" in aviso["texto"] and "E26_001" in aviso["texto"] and "terceros" in aviso["texto"]
    # no se deshace nada y no se repite mientras siga sin revisar
    assert b.execute("SELECT 1 FROM expedientes WHERE codigo = 'E26_001'").fetchone()
    ter.crear_tercero(a, codigo="C_003", nombre="Otro")
    sinc(a); sinc(b)
    assert len(recepcion.avisos(b, clase="referencias")) == 1


# --- Códigos repetidos ---------------------------------------------------------------------------------

def test_renumerar_un_codigo_repetido(entorno):
    a, b = entorno["a"], entorno["b"]
    exp.crear_expediente(a, "E26_042", "En el estudio")
    exp.crear_expediente(b, "E26_042", "En el portátil")
    sinc(a); sinc(b); sinc(a)
    (rep,) = codigos.repetidos(a)
    assert rep["clase"] == "expedientes" and len(rep["filas"]) == 2
    movido = rep["filas"][1]["id"]
    assert codigos.renumerar(a, "expedientes", movido) == "E26_043"
    with pytest.raises(DatoInvalido, match="ya no está repetido"):
        codigos.renumerar(a, "expedientes", rep["filas"][0]["id"])
    sinc(a); sinc(b)
    assert codigos.repetidos(a) == codigos.repetidos(b) == []
    assert volcado_completo(a)["expedientes"] == volcado_completo(b)["expedientes"]


def test_codigos_de_clientes_y_proformas(con):
    ter.crear_tercero(con, codigo="C_0007", nombre="Uno")
    con.execute("INSERT INTO terceros (id, codigo, nombre, tipo_persona, creado, modificado)"
                " VALUES ('t2', 'C_0007', 'Dos', 'fisica', 'x', 'x')")
    con.execute("INSERT INTO terceros (id, codigo, nombre, tipo_persona, creado, modificado)"
                " VALUES ('t3', 'SINNUMERO', 'Tres', 'fisica', 'x', 'x')")
    con.execute("INSERT INTO terceros (id, codigo, nombre, tipo_persona, creado, modificado)"
                " VALUES ('t4', 'SINNUMERO', 'Cuatro', 'fisica', 'x', 'x')")
    assert codigos.renumerar(con, "terceros", "t2") == "C_0008"
    assert codigos.renumerar(con, "terceros", "t4") == "SINNUMERO_2"
    assert [r["codigo"] for r in codigos.repetidos(con)] == []
    assert ("proformas", "P26_001", 2) not in sync.codigos_duplicados(con)


# --- Pantallas -----------------------------------------------------------------------------------------

def _token(html):
    return re.search(r'name="_token" value="([^"]+)"', html).group(1)


def test_pantallas_de_cruzados_y_codigos(entorno, entrar):
    a, b = entorno["a"], entorno["b"]
    ter.modificar_tercero(a, _id_tercero(a), telefono="111")
    sinc(a)
    time.sleep(0.005)
    ter.modificar_tercero(b, _id_tercero(b), telefono="222")
    exp.crear_expediente(a, "E26_050", "Uno")
    exp.crear_expediente(b, "E26_050", "Otro")
    sinc(b); sinc(a)
    from test_permisos import como

    app = crear_app(a, clave=claves.desde_recuperacion(entorno["recuperacion"]))
    c = como(app, entrar, "david")
    inicio = c.get("/").get_data(as_text=True)
    assert "1 cambio(s) cruzado(s)" in inicio and "1 código(s) repetido(s)" in inicio
    html = c.get("/sincronizacion/cruzados").get_data(as_text=True)
    assert "Reponer el de aquí" in html and "111" in html and "222" in html
    (aviso,) = recepcion.avisos(a, clase="cruzado")
    c.post(f"/sincronizacion/cruzados/{aviso['id']}/reponer", data={"_token": _token(html)})
    assert _telefono(a) == "111"
    html = c.get("/sincronizacion/codigos").get_data(as_text=True)
    assert "E26_050" in html and "Cambiarle el código" in html
    (rep,) = codigos.repetidos(a)
    c.post("/sincronizacion/codigos/renumerar", data={"_token": _token(html), "clase": "expedientes",
                                                      "id": rep["filas"][0]["id"]})
    assert codigos.repetidos(a) == []
    assert c.get("/sincronizacion").status_code == 200
