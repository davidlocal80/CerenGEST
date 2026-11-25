"""Usuarios, perfiles, permisos por módulo, expedientes asignados y contraseñas (P2)."""

import pytest

from cerengest import esquema, usuarios as us
from cerengest import expedientes as exp
from cerengest.terceros import DatoInvalido


@pytest.fixture
def socio(con):
    return us.crear(con, "david", "David", "socio")


def test_migracion_m31_deja_como_socios_a_los_usuarios_que_ya_habia(tmp_path, monkeypatch, almacen_memoria):
    from cerengest import entidad

    monkeypatch.setattr(esquema, "VERSION_ACTUAL", 30)
    conexion, _ = entidad.crear_entidad(tmp_path, "m31", "M31", "comunidad_bienes")
    conexion.execute("INSERT INTO usuarios (id, nombre, creado) VALUES ('miguel', 'Miguel', '2026-01-01')")
    monkeypatch.setattr(esquema, "VERSION_ACTUAL", len(esquema.MIGRACIONES))
    esquema.migrar(conexion)
    u = us.obtener(conexion, "miguel")
    assert (u["perfil"], u["alcance"], u["activo"], u["contrasena"]) == ("socio", "todos", 1, None)
    assert us.permisos(conexion, "miguel") == {m: 2 for m in us.MODULOS}
    assert conexion.execute("SELECT usuario FROM sync_control").fetchone()[0] is None
    conexion.close()


def test_migracion_m34_pasa_a_los_perfiles_nuevos_solo_a_quien_no_se_ajusto(tmp_path, monkeypatch,
                                                                             almacen_memoria):
    from cerengest import entidad

    monkeypatch.setattr(esquema, "VERSION_ACTUAL", 33)
    conexion, _ = entidad.crear_entidad(tmp_path, "m34", "M34", "comunidad_bienes")
    for u, perfil in [("ana", "empleado"), ("eva", "empleado"), ("colab", "colaborador")]:
        conexion.execute("INSERT INTO usuarios (id, nombre, perfil, creado) VALUES (?, ?, ?, '2026-01-01')",
                         (u, u, perfil))
    for u in ("ana", "eva", "colab"):
        perfil = "colaborador" if u == "colab" else "empleado"
        for m, n in us.PERMISOS_DE_PERFIL_ANTES_DE_P3B[perfil].items():
            conexion.execute("INSERT INTO usuario_permisos VALUES (?, ?, ?)", (u, m, n))
    conexion.execute("UPDATE usuario_permisos SET nivel = 2 WHERE usuario_id = 'eva' AND modulo = 'honorarios'")
    monkeypatch.setattr(esquema, "VERSION_ACTUAL", len(esquema.MIGRACIONES))
    esquema.migrar(conexion)
    assert us.permisos(conexion, "ana")["clientes"] == 0 and us.permisos(conexion, "ana")["horas"] == 2
    assert us.permisos(conexion, "colab")["documentos"] == 0 and us.permisos(conexion, "colab")["obra"] == 2
    assert us.permisos(conexion, "eva")["honorarios"] == 2 and us.permisos(conexion, "eva")["clientes"] == 2
    conexion.close()


def test_perfiles_de_partida(con, socio):
    us.crear(con, "ana", "Ana", "empleado", quien=socio)
    us.crear(con, "colab", "Colaborador", "colaborador", quien=socio)
    us.crear(con, "gestoria", "Asesoría", "asesoria", quien=socio)
    # P3B (David, 17/11/2026): del expediente, solo datos generales, horas y planificación (y la agenda, P17)
    assert us.permisos(con, "ana") == {**{m: 0 for m in us.MODULOS}, "expedientes": 2, "horas": 2, "obra": 2, "agenda": 2}
    assert us.obtener(con, "colab")["alcance"] == "asignados"
    assert us.permisos(con, "colab") == {**{m: 0 for m in us.MODULOS}, "expedientes": 1, "horas": 2, "obra": 2, "agenda": 1}
    assert us.permiso(con, "gestoria", "contabilidad") == 1 and not us.puede(con, "gestoria", "contabilidad", 2)


def test_alta_valida_el_id_y_no_repite(con, socio):
    with pytest.raises(DatoInvalido) as e:
        us.crear(con, "Miguel Ángel", "Miguel", quien=socio)
    assert e.value.campo == "usuario"
    with pytest.raises(DatoInvalido):
        us.crear(con, "david", "Otro", quien=socio)
    with pytest.raises(DatoInvalido):
        us.crear(con, "sistema", "Sistema", quien=socio)


def test_solo_un_socio_administra_usuarios(con, socio):
    us.crear(con, "ana", "Ana", "empleado", quien=socio)
    with pytest.raises(DatoInvalido):
        us.crear(con, "pepe", "Pepe", "empleado", quien="ana")
    with pytest.raises(DatoInvalido):
        us.cambiar(con, "ana", quien="ana", niveles={"contabilidad": 2})


def test_siempre_queda_un_socio_activo(con, socio):
    with pytest.raises(DatoInvalido):
        us.cambiar(con, socio, quien=socio, perfil="empleado")
    with pytest.raises(DatoInvalido):
        us.desactivar(con, socio, quien=socio)
    us.crear(con, "miguel", "Miguel", "socio", quien=socio)
    us.cambiar(con, socio, quien=socio, perfil="empleado")
    assert us.obtener(con, socio)["perfil"] == "empleado"
    assert us.permiso(con, socio, "contabilidad") == 0


def test_desactivar_conserva_el_usuario_y_le_quita_todo(con, socio):
    us.crear(con, "ana", "Ana", "empleado", quien=socio)
    us.desactivar(con, "ana", quien=socio)
    assert us.obtener(con, "ana") is not None
    assert us.permisos(con, "ana") == {m: 0 for m in us.MODULOS}
    us.activar(con, "ana", quien=socio)
    assert us.permiso(con, "ana", "expedientes") == 2


def test_alcance_asignados_no_admite_modulos_sin_expediente(con, socio):
    with pytest.raises(DatoInvalido) as e:
        us.crear(con, "colab", "Colab", "colaborador", niveles={"contabilidad": 1}, quien=socio)
    assert "Contabilidad" in str(e.value)
    us.crear(con, "colab", "Colab", "colaborador", quien=socio)
    with pytest.raises(DatoInvalido):
        us.cambiar(con, "colab", quien=socio, niveles={"clientes": 1, "obra": 2})


def test_expedientes_visibles_y_filtro(con, socio):
    e1 = exp.crear_expediente(con, "E26_001", "Uno")
    e2 = exp.crear_expediente(con, "E26_002", "Dos")
    us.crear(con, "colab", "Colab", "colaborador", quien=socio)
    assert us.expedientes_visibles(con, socio) is None
    assert us.expedientes_visibles(con, "colab") == set()
    us.asignar_expediente(con, "colab", e1, quien=socio)
    assert us.expedientes_visibles(con, "colab") == {e1}
    assert us.ve_expediente(con, "colab", e1) and not us.ve_expediente(con, "colab", e2)
    sql, params = us.filtro_expedientes(con, "colab")
    ids = [f[0] for f in con.execute("SELECT e.id FROM expedientes e WHERE 1 = 1" + sql, params)]
    assert ids == [e1]
    assert us.filtro_expedientes(con, socio) == ("", [])
    us.quitar_expediente(con, "colab", e1, quien=socio)
    assert us.expedientes_visibles(con, "colab") == set()
    # un usuario desconocido no ve nada
    sql, params = us.filtro_expedientes(con, "nadie")
    assert not con.execute("SELECT e.id FROM expedientes e WHERE 1 = 1" + sql, params).fetchall()


def test_asignar_a_quien_ve_todo_no_tiene_sentido(con, socio):
    e1 = exp.crear_expediente(con, "E26_001", "Uno")
    us.crear(con, "ana", "Ana", "empleado", quien=socio)
    with pytest.raises(DatoInvalido):
        us.asignar_expediente(con, "ana", e1, quien=socio)


def test_contrasena(con, socio):
    with pytest.raises(DatoInvalido):
        us.fijar_contrasena(con, socio, "corta")
    assert not us.comprobar_contrasena(con, socio, "lo-que-sea-12")      # aún sin contraseña
    us.fijar_contrasena(con, socio, "una contraseña larga")
    guardada = us.obtener(con, socio)["contrasena"]
    assert guardada.startswith("scrypt$32768$8$1$") and "larga" not in guardada
    assert us.comprobar_contrasena(con, socio, "una contraseña larga")
    assert not us.comprobar_contrasena(con, socio, "otra contraseña larga")
    assert not us.comprobar_contrasena(con, "nadie", "una contraseña larga")
    us.fijar_contrasena(con, socio, None)
    assert us.obtener(con, socio)["contrasena"] is None


def test_sesion_recordada(con, socio):
    assert us.sesion_recordada(con) is None
    us.fijar_contrasena(con, socio, "la primera contraseña")   # P24: sin contraseña no se recuerda
    us.recordar_sesion(con, socio)
    assert us.sesion_recordada(con) == socio
    # el testigo no está en la base, solo su resumen
    valor = con.execute("SELECT valor FROM metadatos WHERE clave = 'sesion_recordada'").fetchone()[0]
    testigo = __import__("keyring").get_password("CerenGEST", "sesion:prueba")
    assert testigo and testigo not in valor
    # cambiar la contraseña la anula
    us.fijar_contrasena(con, socio, "una contraseña larga")
    assert us.sesion_recordada(con) is None


def test_sesion_recordada_no_vale_con_otro_testigo(con, socio):
    us.recordar_sesion(con, socio)
    __import__("keyring").set_password("CerenGEST", "sesion:prueba", "otro")
    assert us.sesion_recordada(con) is None


def test_primer_usuario(con, monkeypatch):
    monkeypatch.setenv("USERNAME", "Dávid")
    assert us.asegurar_primero(con) == "david"
    assert us.obtener(con, "david")["perfil"] == "socio"
    assert us.asegurar_primero(con) is None


def test_primer_usuario_es_el_de_la_sincronizacion(con, monkeypatch):
    monkeypatch.setenv("USERNAME", "otro")
    con.execute("INSERT INTO metadatos (clave, valor) VALUES ('sync_usuario', 'miguel')")
    assert us.asegurar_primero(con) == "miguel"


# --- Quién está trabajando --------------------------------------------------------------------------

def test_lo_apuntado_lleva_el_usuario_actual(con, socio):
    from cerengest import bd
    from cerengest import operaciones as op

    arquia, bbva = op.nuevo_banco(con, "Arquia"), op.nuevo_banco(con, "BBVA")
    with bd.trabajando_como(con, socio):
        id_op = op.apuntar(con, "traspaso", {"fecha": "2026-01-03", "origen": bbva, "destino": arquia,
                                             "importe": "400"})
        assert con.execute("SELECT usuario FROM sync_control").fetchone()[0] == socio
        op.deshacer(con, id_op, "prueba")
    assert bd.usuario_actual.get() is None
    fila = con.execute("SELECT usuario_id, asiento_id FROM operaciones WHERE id = ?", (id_op,)).fetchone()
    assert fila["usuario_id"] == socio
    usuarios_asientos = {f[0] for f in con.execute("SELECT usuario_id FROM asientos")}
    assert usuarios_asientos == {socio}      # el asiento y su anulación
    # un usuario explícito manda sobre el actual
    with bd.trabajando_como(con, socio):
        id_2 = op.apuntar(con, "traspaso", {"fecha": "2026-01-04", "origen": bbva, "destino": arquia,
                                            "importe": "1"}, usuario_id="sistema")
    assert con.execute("SELECT usuario_id FROM operaciones WHERE id = ?", (id_2,)).fetchone()[0] == "sistema"


def test_cierre_del_ejercicio_lleva_el_usuario_actual(con, socio):
    from cerengest import bd, ejercicios

    with bd.trabajando_como(con, socio):
        ejercicios._anotar(con, 2025, "cierre", None, 0, None)
    assert con.execute("SELECT usuario_id FROM ejercicios_historial").fetchone()[0] == socio
