"""P25: pareja, familia o grupo sin NIF (solo para organizarse): crearla, sus miembros y lo que se apunta."""

from __future__ import annotations

import pytest

from cerengest import contabilidad as cont
from cerengest import entidad, grupo, modulos, persona
from cerengest import modelos as md
from cerengest import operaciones as op
from cerengest.bd import id_fijo
from cerengest.terceros import DatoInvalido

CAT = lambda clave: id_fijo("categoria_personal", clave)      # noqa: E731
CONTRASENA = "contraseña del administrador"


def _cuenta(con, codigo: str) -> str:
    return op._bolsa(con, codigo)["cuentas"].split("|")[0]


@pytest.fixture
def pareja(con_grupo):
    ana = op.nuevo_socio(con_grupo, "Ana", "50")
    luis = op.nuevo_socio(con_grupo, "Luis", "50")
    return con_grupo, ana, luis


# --- Tarea 1: crear una pareja o familia ----------------------------------------------------------------------------

def test_crear_un_grupo(con_grupo):
    assert grupo.es_grupo(con_grupo) and not persona.es_persona(con_grupo)
    ident = grupo.identificador(con_grupo)
    assert grupo.es_identificador(ident) and ident.startswith("G-")
    grupo.preparar(con_grupo)                                   # repetir no cambia el identificador
    assert grupo.identificador(con_grupo) == ident
    assert op._bolsa(con_grupo, "personal")["nombre"] == "Lo común"
    assert op._bolsa(con_grupo, "fondo")["nombre"] == "Patrimonio común"
    assert md.modelos_de(con_grupo) == {}                       # ningún modelo de impuestos
    assert persona.con_economia(con_grupo)
    assert persona.nombre_tipo("grupo") == "Pareja, familia o grupo (sin NIF)"


def test_el_identificador_no_es_un_nif():
    assert grupo.es_identificador("G-ABCDE23456")
    assert not grupo.es_identificador("12345678Z")
    assert not grupo.es_identificador("G-ABC")
    assert not grupo.es_identificador("G-ABCDE2345O")       # la O no está en el alfabeto


def test_crear_con_administrador_propone_organizarse(tmp_path, almacen_memoria):
    con, _ = entidad.crear_con_administrador(tmp_path, "casa", "Casa", "grupo", usuario="ana", nombre_usuario="Ana",
                                             contrasena=CONTRASENA, repetida=CONTRASENA)
    try:
        assert modulos.activos(con) == modulos.de_partida("organizarse")
        assert not {"impuestos", "facturacion", "expedientes", "contabilidad"} & modulos.activos(con)
        assert grupo.identificador(con)
    finally:
        con.close()
    assert modulos.clase_de_partida("grupo") == "organizarse"
    assert modulos.clase_de_partida("comunidad_bienes") == "estudio"


def test_que_se_apunta_en_un_grupo(pareja):
    con, ana, _ = pareja
    tipos = persona.tipos_operacion(con)
    assert set(tipos) == set(persona.TIPOS_GRUPO)
    gasto = {c.nombre: c for c in tipos["gasto_personal"]["campos"]}
    assert "mi_parte_pct" not in gasto and gasto["banco"].clase == "pagador"
    assert "corriente" not in {c.nombre for c in tipos["socio_retira"]["campos"]}
    assert tipos["socio_aporta"]["nombre"] == "Aportación de un miembro"
    # sin economía personal, solo bancos y miembros
    modulos.guardar(con, modulos.de_partida("organizarse") - {"economia"})
    assert set(persona.tipos_operacion(con)) == {"traspaso", "socio_aporta", "socio_retira"}


def test_gasto_pagado_por_un_miembro_y_aportaciones(pareja):
    con, ana, luis = pareja
    op.apuntar(con, "socio_aporta", {"fecha": "2026-03-01", "socio": ana, "importe": "500", "banco": "banco"})
    op.apuntar(con, "gasto_personal", {"fecha": "2026-03-02", "importe": "80", "categoria": CAT("ocio"),
                                       "banco": luis})
    op.apuntar(con, "gasto_personal", {"fecha": "2026-03-03", "importe": "120", "categoria": CAT("alimentacion"),
                                       "banco": "banco"})
    op.apuntar(con, "socio_retira", {"fecha": "2026-03-04", "socio": ana, "importe": "50", "banco": "banco"})
    assert cont.saldo(con, _cuenta(con, ana)) == -45000          # puso 500 y se llevó 50: le debemos 450
    assert cont.saldo(con, _cuenta(con, luis)) == -8000          # pagó 80 de su bolsillo
    assert cont.saldo(con, grupo.CUENTA_COMUN) == 20000          # lo gastado en común
    assert cont.saldo(con, "557") == 0                            # nada «a cuenta del beneficio»
    assert cont.saldo(con, "6") == 0 and cont.saldo(con, "7") == 0


def test_en_la_comunidad_y_en_la_persona_un_miembro_no_paga(con, con_persona):
    socio = op.nuevo_socio(con, "Ana", "100")
    with pytest.raises(DatoInvalido):
        op.apuntar(con, "gasto_personal", {"fecha": "2026-03-02", "importe": "80", "categoria": CAT("ocio"),
                                           "banco": socio})
    assert "gasto_personal" not in persona.tipos_operacion(con)
    assert "socio_aporta" in persona.tipos_operacion(con)
    assert {c.nombre for c in persona.tipos_operacion(con_persona)["gasto_personal"]["campos"]} >= {"mi_parte_pct"}
