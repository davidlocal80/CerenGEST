"""P22: la entrada para Claude. Todo lo que prepara es una propuesta que una persona confirma en pantalla."""

from __future__ import annotations

import pytest
from sqlcipher3 import dbapi2 as sqlcipher

from cerengest import claude_entrada as ce
from cerengest import usuarios as us
from cerengest.bd import ahora, nuevo_id, transaccion
from cerengest.terceros import DatoInvalido
from cerengest.web import crear_app
from tests.test_permisos import _token, como


# --- Tarea 1: esquema M66 y módulo «claude» -----------------------------------------------------------------------------

def test_migracion_m66_y_compartimento(tmp_path, monkeypatch):
    from cerengest import entidad, esquema
    from cerengest import expedientes as exp
    from cerengest import sincronizacion as sync
    from cerengest import sync_mapa as mapa

    monkeypatch.setattr(esquema, "VERSION_ACTUAL", 65)
    con, _ = entidad.crear_entidad(tmp_path, "m66", "M66", "comunidad_bienes")
    id_e = exp.crear_expediente(con, "E26_001", "Vivienda en Villaprueba")
    assert not con.execute("SELECT 1 FROM sqlite_master WHERE name = 'claude_propuestas'").fetchone()
    monkeypatch.setattr(esquema, "VERSION_ACTUAL", len(esquema.MIGRACIONES))
    assert esquema.migrar(con) >= 66
    assert con.execute("SELECT titulo FROM expedientes WHERE id = ?", (id_e,)).fetchone()[0] == "Vivienda en Villaprueba"
    for tabla in ("claude_propuestas", "claude_lecturas"):
        assert con.execute(f"SELECT count(*) FROM {tabla}").fetchone()[0] == 0
        assert tabla in sync.tablas_sincronizadas(con)
        assert mapa.sitio(tabla).modulo == "claude" and mapa.sitio(tabla).expediente is None
    con.close()


def test_el_modulo_claude_solo_lo_tienen_los_socios_de_partida(con):
    assert "claude" in us.MODULOS and "claude" in us.MODULOS_SIN_EXPEDIENTE
    assert us.PERMISOS_DE_PERFIL["socio"][0]["claude"] == 2
    for perfil in ("empleado", "colaborador", "asesoria"):
        assert us.PERMISOS_DE_PERFIL[perfil][0].get("claude", 0) == 0


def _propuesta_a_mano(con, **cambios) -> str:
    fila = {"id": nuevo_id(), "accion": "nota_expediente", "modulo": "expedientes", "datos": "{}",
            "pedido_por": "david", "equipo": "equipo-de-prueba", "creado": ahora(), **cambios}
    with transaccion(con):
        con.execute(f"INSERT INTO claude_propuestas ({', '.join(fila)}) VALUES ({', '.join('?' for _ in fila)})",
                    list(fila.values()))
    return fila["id"]


def test_la_base_no_deja_borrar_ni_cambiar_lo_propuesto(con):
    id_p = _propuesta_a_mano(con)
    assert con.execute("SELECT estado, preparado_por FROM claude_propuestas WHERE id = ?",
                       (id_p,)).fetchone()[:] == ("pendiente", "Claude")
    with pytest.raises(sqlcipher.Error, match="no se borran"):
        con.execute("DELETE FROM claude_propuestas WHERE id = ?", (id_p,))
    for columna in ("accion", "datos", "peticion", "pedido_por", "preparado_por", "equipo", "de_documento"):
        with pytest.raises(sqlcipher.Error, match="no se cambia"):
            con.execute(f"UPDATE claude_propuestas SET {columna} = {columna} WHERE id = ?", (id_p,))
    with pytest.raises(sqlcipher.Error):                              # una acción que no está en la lista cerrada
        _propuesta_a_mano(con, accion="apunte_contable")
    with transaccion(con):
        con.execute("UPDATE claude_propuestas SET estado = 'descartada', resuelto_por = 'david', resuelto = ?"
                    " WHERE id = ?", (ahora(), id_p))
    with pytest.raises(sqlcipher.Error, match="ya está confirmada o descartada"):
        con.execute("UPDATE claude_propuestas SET estado = 'confirmada' WHERE id = ?", (id_p,))


def test_el_registro_de_lecturas_no_se_toca(con):
    with transaccion(con):
        con.execute("INSERT INTO claude_lecturas (id, momento, usuario, consulta, filas) VALUES (?, ?, 'david',"
                    " 'expedientes_abiertos', 3)", (nuevo_id(), ahora()))
    with pytest.raises(sqlcipher.Error, match="no se modifica"):
        con.execute("UPDATE claude_lecturas SET filas = 0")
    with pytest.raises(sqlcipher.Error, match="no se borra"):
        con.execute("DELETE FROM claude_lecturas")


# --- Tarea 2: la entrada, apagada de partida ----------------------------------------------------------------------------

@pytest.fixture
def estudio(tmp_path, copia_demo):
    """La demo con su web: «david» es socio. La entrada para Claude está apagada, como en cualquier equipo."""
    con, _ = copia_demo(tmp_path / "datos")
    app = crear_app(con, carpeta_recibidos=tmp_path / "recibidos", carpeta_documentos=tmp_path / "expedientes")
    app.testing = True
    yield app, con
    con.close()


def _llamar(app, herramienta, argumentos=None, clave="la-de-este-equipo", **cabeceras):
    """Como el puente: un POST con la clave en la cabecera, sin sesión ni `_token`."""
    if clave == "la-de-este-equipo":
        clave = ce.clave_del_equipo()
    if clave is not None:
        cabeceras[ce.CABECERA] = clave
    return app.test_client().post(f"/api/claude/{herramienta}", json=argumentos or {}, headers=cabeceras)


def test_apagada_de_partida_nada_responde(estudio):
    app, con = estudio
    assert ce.estado(con) == {"encendida": False, "usuario": None, "nombre": None, "desde": None, "caducada": False}
    assert ce.clave_del_equipo() is None
    for clave in (None, "", "cualquiera"):
        r = _llamar(app, "expedientes_abiertos", clave=clave)
        assert (r.status_code, r.get_data()) == (404, b"")
    with pytest.raises(ce.EntradaApagada):
        ce.llamar(con, "expedientes_abiertos", {})
    assert con.execute("SELECT count(*) FROM claude_lecturas").fetchone()[0] == 0


def test_la_enciende_un_socio_y_la_clave_no_esta_en_la_base(estudio):
    from cerengest import sincronizacion as sync

    app, con = estudio
    us.crear(con, "ana", "Ana", "empleado")
    with pytest.raises(DatoInvalido, match="solo la puede encender un socio"):
        ce.encender(con, "ana")
    with pytest.raises(DatoInvalido, match="solo la puede encender un socio"):
        ce.encender(con, None)
    assert not ce.estado(con)["encendida"] and ce.clave_del_equipo() is None
    ce.encender(con, "david")
    e = ce.estado(con)
    assert e["encendida"] and e["usuario"] == "david" and e["desde"] and not e["caducada"]
    clave = ce.clave_del_equipo()
    assert clave and len(clave) >= 40 and ce.id_equipo()
    # En la base queda quién, desde cuándo y la huella de la clave; la clave, solo en el almacén. Y no viaja.
    guardado = con.execute("SELECT valor FROM metadatos WHERE clave = ?", (ce.META,)).fetchone()[0]
    assert clave not in guardado and ce.id_equipo() not in guardado
    assert not any(clave in str(v) for f in con.execute("SELECT clave, valor FROM metadatos") for v in f)
    assert ce.META not in sync.METADATOS_SINCRONIZADOS
    assert ce.clave_valida(con, clave) and not ce.clave_valida(con, clave + "x") and not ce.clave_valida(con, None)


def test_clave_equivocada_no_responde_y_no_deja_rastro_de_datos(estudio):
    app, con = estudio
    ce.encender(con, "david")
    for clave in (None, "", "no-es-esta", ce.clave_del_equipo()[:-1]):
        r = _llamar(app, "expedientes_abiertos", clave=clave)
        assert (r.status_code, r.get_data()) == (401, b""), clave
    assert con.execute("SELECT count(*) FROM claude_lecturas").fetchone()[0] == 0
    # Con la buena, lo que no está en la lista cerrada no existe.
    r = _llamar(app, "borrar_expediente")
    assert r.status_code == 400 and "no existe" in r.get_json()["error"]
    # Desde un navegador (una página siempre manda «Origin» en un POST) no hay nada, ni con la clave buena.
    assert _llamar(app, "expedientes_abiertos", Origin="http://127.0.0.1").status_code == 404
    assert _llamar(app, "expedientes_abiertos", Origin="https://ejemplo.invalid").status_code == 403   # ni llega
    # No hay forma de leer por GET (un GET nunca escribe, y cada lectura se anota).
    r = app.test_client().get("/api/claude/expedientes_abiertos", headers={ce.CABECERA: ce.clave_del_equipo()})
    assert r.status_code == 405


def test_apagar_y_cambiar_la_clave(estudio):
    app, con = estudio
    with pytest.raises(DatoInvalido, match="está apagada"):
        ce.cambiar_clave(con, "david")
    ce.encender(con, "david")
    vieja = ce.clave_del_equipo()
    ce.cambiar_clave(con, "david")
    assert ce.clave_del_equipo() != vieja and ce.estado(con)["encendida"]
    assert _llamar(app, "x", clave=vieja).status_code == 401
    assert _llamar(app, "x").status_code == 400                    # con la nueva llega (y «x» no existe)
    ce.apagar(con)
    assert not ce.estado(con)["encendida"] and not ce.estado(con)["caducada"]
    assert _llamar(app, "x").status_code == 404
    ce.encender(con, "david")                                       # al volver a encender vale la misma clave
    assert _llamar(app, "x").status_code == 400


def test_una_base_llevada_a_otro_equipo_llega_apagada(estudio):
    from tests.conftest import equipo_nuevo

    app, con = estudio
    ce.encender(con, "david")
    clave = ce.clave_del_equipo()
    equipo_nuevo()                                  # el almacén de claves de otro ordenador: sin la clave de aquí
    e = ce.estado(con)
    assert not e["encendida"] and e["caducada"] and e["usuario"] is None
    assert _llamar(app, "x", clave=clave).status_code == 404
    # Aunque el otro equipo tenga su propia clave (encendió la entrada con otra entidad), esta base sigue apagada.
    ce._guardar(ce.NOMBRE_CLAVE, "la-clave-del-otro-equipo")
    ce._guardar(ce.NOMBRE_EQUIPO, "otro")
    assert not ce.estado(con)["encendida"]
    assert _llamar(app, "x", clave="la-clave-del-otro-equipo").status_code == 404


def test_si_quien_la_encendio_deja_de_ser_socio_se_apaga(estudio):
    app, con = estudio
    us.crear(con, "miguel", "Miguel", "socio")
    ce.encender(con, "miguel")
    assert _llamar(app, "x").status_code == 400
    with transaccion(con):
        con.execute("UPDATE usuarios SET activo = 0 WHERE id = 'miguel'")
    assert ce.estado(con)["caducada"] and _llamar(app, "x").status_code == 404


def test_este_equipo_enciende_y_apaga_solo_un_socio(estudio, entrar):
    app, con = estudio
    us.crear(con, "ana", "Ana", "empleado")
    with transaccion(con):                          # aunque tuviera Configuración y Claude en edición
        for modulo in ("configuracion", "claude"):
            con.execute("INSERT INTO usuario_permisos (usuario_id, modulo, nivel) VALUES ('ana', ?, 2)"
                        " ON CONFLICT(usuario_id, modulo) DO UPDATE SET nivel = 2", (modulo,))
    c = como(app, entrar, "ana")
    assert "Entrada para Claude" not in c.get("/este-equipo").get_data(as_text=True)
    r = c.post("/este-equipo/claude", data={"_token": _token(c, "/mi-contrasena"), "accion": "encender"})
    assert r.status_code == 403 and not ce.estado(con)["encendida"]

    c = como(app, entrar, "david")
    html = c.get("/este-equipo").get_data(as_text=True)
    assert "Entrada para Claude" in html and "Apagada." in html and "sale de este ordenador" in html
    assert "Encender en este equipo" in html
    t = _token(c, "/este-equipo")
    assert c.post("/este-equipo/claude", data={"accion": "encender"}).status_code == 403        # sin _token
    assert c.post("/este-equipo/claude", data={"_token": t, "accion": "encender"}).status_code == 302
    assert ce.estado(con)["usuario"] == "david"
    html = c.get("/este-equipo").get_data(as_text=True)
    assert "Encendida" in html and "todavía no ha llamado" in html and ce.clave_del_equipo() not in html
    _llamar(app, "x")
    assert "Claude ha llamado a CerenGEST por última vez hoy" in c.get("/este-equipo").get_data(as_text=True)
    assert c.post("/este-equipo/claude", data={"_token": t, "accion": "apagar"}).status_code == 302
    assert not ce.estado(con)["encendida"]
