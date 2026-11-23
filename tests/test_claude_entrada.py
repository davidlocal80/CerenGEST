"""P22: la entrada para Claude. Todo lo que prepara es una propuesta que una persona confirma en pantalla."""

from __future__ import annotations

import pytest
from sqlcipher3 import dbapi2 as sqlcipher

from cerengest import usuarios as us
from cerengest.bd import ahora, nuevo_id, transaccion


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
