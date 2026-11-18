"""P17: agenda y dietario."""

from cerengest import entidad
from cerengest import expedientes as exp
from cerengest import sync_mapa as mapa


def test_migracion_m41(tmp_path, monkeypatch):
    from cerengest import esquema

    monkeypatch.setattr(esquema, "VERSION_ACTUAL", 40)
    con, _ = entidad.crear_entidad(tmp_path, "m41", "M41", "comunidad_bienes")
    id_e = exp.crear_expediente(con, "E26_001", "Uno")
    assert esquema.version(con) == 40
    monkeypatch.setattr(esquema, "VERSION_ACTUAL", len(esquema.MIGRACIONES))
    esquema.migrar(con)
    assert con.execute("SELECT codigo FROM expedientes WHERE id = ?", (id_e,)).fetchone()[0] == "E26_001"
    for tabla in ("agenda_eventos", "agenda_participantes", "agenda_excepciones", "agenda_notas_dia",
                  "agenda_preferencias", "agenda_calendario_fiscal"):
        assert con.execute(f"SELECT count(*) FROM {tabla}").fetchone()[0] == 0
    con.close()


def test_compartimentos_de_la_agenda(con):
    id_e = exp.crear_expediente(con, "E26_001", "Uno")
    con.execute("INSERT INTO agenda_eventos (id, clase, titulo, fecha, expediente_id, usuario_id, creado, modificado)"
                " VALUES ('a1', 'reunion', 'R', '2026-01-01', ?, 'david', 'x', 'x')", (id_e,))
    con.execute("INSERT INTO agenda_eventos (id, clase, titulo, fecha, usuario_id, creado, modificado)"
                " VALUES ('a2', 'reunion', 'R', '2026-01-01', 'david', 'x', 'x')")
    assert mapa.compartimento_de(con, "agenda_eventos", {"expediente_id": id_e}) == f"exp:{id_e}:agenda"
    assert mapa.compartimento_de(con, "agenda_eventos", {"expediente_id": None}) == "mod:agenda"
    assert mapa.compartimento_de(con, "agenda_participantes", {"evento_id": "a1"}) == f"exp:{id_e}:agenda"
    assert mapa.compartimento_de(con, "agenda_excepciones", {"evento_id": "a2"}) == "mod:agenda"
    assert mapa.compartimento_de(con, "agenda_notas_dia", {"usuario_id": "david"}) == "mod:agenda"


def test_migracion_m42_nota_del_dia_compartida(tmp_path, monkeypatch):
    from cerengest import esquema

    monkeypatch.setattr(esquema, "VERSION_ACTUAL", 41)
    con, _ = entidad.crear_entidad(tmp_path, "m42", "M42", "comunidad_bienes")
    con.execute("INSERT INTO agenda_notas_dia (usuario_id, fecha, texto, modificado) VALUES ('david', '2026-05-04',"
                " 'Antes de M42', 'x')")
    monkeypatch.setattr(esquema, "VERSION_ACTUAL", len(esquema.MIGRACIONES))
    esquema.migrar(con)
    assert tuple(con.execute("SELECT texto, compartida FROM agenda_notas_dia").fetchone()) == ("Antes de M42", 0)
    con.close()


def test_nota_del_dia_compartida(con):
    from datetime import date

    from cerengest import agenda
    from cerengest import usuarios as us

    us.crear(con, "david", "David", "socio")
    us.crear(con, "ana", "Ana", "empleado")
    agenda.guardar_nota_dia(con, "david", "2026-05-04", "Solo mía")
    assert agenda.dietario(con, date(2026, 5, 4), "ana").compartidas == []
    agenda.guardar_nota_dia(con, "david", "2026-05-04", "Para todos", compartida=True)
    d_ana = agenda.dietario(con, date(2026, 5, 4), "ana")
    assert d_ana.compartidas == [("David", "Para todos")] and d_ana.nota == ""
    d_david = agenda.dietario(con, date(2026, 5, 4), "david")
    assert d_david.nota == "Para todos" and d_david.nota_compartida and d_david.compartidas == []
    us.crear(con, "gestoria", "Asesoría", "asesoria")
    assert agenda.dietario(con, date(2026, 5, 4), "gestoria").compartidas == []
