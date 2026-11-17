"""Historial de cambios (P2): quién, cuándo, qué campo, de qué valor a cuál. No se puede borrar ni editar."""

import pytest
import sqlcipher3

from cerengest import bd, historial
from cerengest import expedientes as exp
from cerengest import terceros as ter
from cerengest import usuarios as us


def test_cambios_de_un_cliente_con_usuario_y_fecha(con):
    us.crear(con, "david", "David")
    with bd.trabajando_como(con, "david"):
        id_t = ter.crear_tercero(con, nombre="Ana Pérez", telefono="600000001", es_cliente=1)
        ter.modificar_tercero(con, id_t, nombre="Ana Pérez", telefono="600000002", es_cliente=1)
    cambios = historial.de_fila(con, "terceros", id_t)
    assert [c.op for c in cambios] == ["cambio", "alta"]
    ultimo = cambios[0]
    assert ultimo.usuario == "david" and ultimo.nombre_usuario == "David" and ultimo.momento[:4] >= "2026"
    assert ("telefono", "600000001", "600000002") in ultimo.campos
    assert all(c[0] != "nombre" for c in ultimo.campos)     # lo que no cambia no aparece
    assert ("nombre", None, "Ana Pérez") in cambios[1].campos
    assert len(ultimo.hora_local) == 16 and ultimo.hora_local[2] == "/"


def test_el_historial_no_se_puede_borrar_ni_editar(con):
    ter.crear_tercero(con, nombre="Ana Pérez")
    with pytest.raises(sqlcipher3.IntegrityError, match="no se puede borrar"):
        con.execute("DELETE FROM sync_historial")
    with pytest.raises(sqlcipher3.IntegrityError, match="no se puede modificar"):
        con.execute("UPDATE sync_historial SET usuario = 'otro'")


def test_no_guarda_contrasenas(con):
    us.crear(con, "david", "David")
    us.fijar_contrasena(con, "david", "una contraseña larga")
    for fila in con.execute("SELECT antes, despues FROM sync_historial WHERE tabla = 'usuarios'"):
        assert "scrypt" not in (fila[0] or "") + (fila[1] or "")
        assert "contrasena" not in (fila[0] or "") + (fila[1] or "")
    # pero sí se sincroniza
    assert any("scrypt" in (f[0] or "") for f in con.execute("SELECT despues FROM sync_cambios WHERE tabla = 'usuarios'"))


def test_historial_del_expediente_incluye_su_ficha(con):
    id_e = exp.crear_expediente(con, "E26_001", "Vivienda")
    exp.fijar_dato(con, id_e, "obra.pem", "100000")
    exp.fijar_dato(con, id_e, "obra.pem", "120000")
    otro = exp.crear_expediente(con, "E26_002", "Otra")
    exp.fijar_dato(con, otro, "obra.pem", "5")
    cambios = historial.de_expediente(con, id_e)
    tablas = [c.tabla for c in cambios]
    assert tablas.count("expediente_datos") >= 2 and "expedientes" in tablas
    assert all(c.pk != historial._pk(id=otro) for c in cambios)
    assert any(("valor", "100000", "120000") in c.campos for c in cambios)


def test_actividad_con_filtros(con):
    us.crear(con, "david", "David")
    us.crear(con, "ana", "Ana", "empleado")
    with bd.trabajando_como(con, "ana"):
        ter.crear_tercero(con, nombre="Cliente de Ana")
    with bd.trabajando_como(con, "david"):
        exp.crear_expediente(con, "E26_001", "De David")
    de_ana = historial.actividad(con, usuario="ana")
    assert de_ana and {c.usuario for c in de_ana} == {"ana"}
    assert {c.tabla for c in historial.actividad(con, usuario="david", tabla="expedientes")} == {"expedientes"}
    hoy = bd.ahora()[:10]
    assert historial.actividad(con, desde=hoy, hasta=hoy)
    assert not historial.actividad(con, hasta="2000-01-01")


def test_cambios_recibidos_de_otro_equipo(tmp_path):
    """El historial del otro equipo lleva el usuario, el equipo y la hora del cambio original."""
    from cerengest import claves, entidad
    from cerengest import sincronizacion as sync

    dropbox = tmp_path / "Dropbox"
    dropbox.mkdir()
    a, recuperacion = entidad.crear_entidad(tmp_path / "pcA", "ceren", "CEREN", "comunidad_bienes")
    sync.vincular(a, dropbox, "david", nombre_dispositivo="PC estudio")
    sync.sincronizar(a, claves.leer_de_almacen("ceren"))
    from conftest import equipo_nuevo

    equipo_nuevo()
    b = entidad.unirse_a_entidad(tmp_path / "pcB", dropbox, "ceren", recuperacion, "miguel", "Portátil")
    try:
        with bd.trabajando_como(a, "david"):
            id_t = ter.crear_tercero(a, nombre="Cliente compartido", telefono="1")
            ter.modificar_tercero(a, id_t, nombre="Cliente compartido", telefono="2")
        sync.sincronizar(a, claves.leer_de_almacen("ceren"))
        sync.sincronizar(b, claves.leer_de_almacen("ceren"))
        cambios = historial.de_fila(b, "terceros", id_t)
        assert cambios and all(c.usuario == "david" for c in cambios)
        assert cambios[0].dispositivo == a.execute("SELECT valor FROM metadatos WHERE clave = 'sync_dispositivo'"
                                                   ).fetchone()[0]
        assert any(campo == "telefono" for c in cambios for campo, *_ in c.campos)
    finally:
        a.close()
        b.close()
