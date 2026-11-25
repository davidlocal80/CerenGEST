"""Personas del estudio, festivos, ausencias, coste por año y capacidad semanal (P3, C4)."""

from datetime import date
from decimal import Decimal

import pytest

from cerengest import esquema, horas, personas
from cerengest import terceros as ter
from cerengest.terceros import DatoInvalido


def test_migracion_m32_enlaza_tecnicos_del_estudio_por_nombre(tmp_path, monkeypatch, almacen_memoria):
    from cerengest import entidad

    monkeypatch.setattr(esquema, "VERSION_ACTUAL", 31)
    con, _ = entidad.crear_entidad(tmp_path, "m32", "M32", "comunidad_bienes")
    for id_p, nombre in [("p1", "José Pérez"), ("p2", "Ana Gómez"), ("p3", "Ana Gómez"), ("p4", "Luis Ruiz")]:
        con.execute("INSERT INTO personas_equipo (id, nombre, creado) VALUES (?, ?, '2026-01-01')", (id_p, nombre))
    for id_t, nombre, interno in [("t1", "  jose  PEREZ", 1), ("t2", "Ana Gomez", 1), ("t3", "Luis Ruiz", 0),
                                  ("t4", "Nadie", 1)]:
        con.execute("INSERT INTO tecnicos (id, nombre, interno, creado, modificado) VALUES (?, ?, ?, 'x', 'x')",
                    (id_t, nombre, interno))
    con.execute("INSERT INTO expedientes (id, codigo, titulo, estado, fecha_alta, creado, modificado)"
                " VALUES ('e1', 'E26_001', 'Uno', 'encargo', '2026-01-01', 'x', 'x')")
    monkeypatch.setattr(esquema, "VERSION_ACTUAL", len(esquema.MIGRACIONES))
    esquema.migrar(con)
    enlaces = dict(con.execute("SELECT id, persona_id FROM tecnicos").fetchall())
    # Coincide sin mayúsculas ni tildes; el nombre repetido es dudoso; el externo no se enlaza.
    assert enlaces == {"t1": "p1", "t2": None, "t3": None, "t4": None}
    assert [t["id"] for t in personas.tecnicos_sin_persona(con)] == ["t2", "t4"]
    e = con.execute("SELECT responsable_id, fecha_entrega, plan_paralelo FROM expedientes").fetchone()
    assert tuple(e) == (None, None, 0)
    assert con.execute("SELECT COUNT(*) FROM festivos").fetchone()[0] == 0
    con.close()


def test_alta_de_persona_que_firma_crea_su_tecnico_enlazado(con):
    id_p = personas.crear(con, "María Sanz", rol="Arquitecta", horas_semana="35", firma=True,
                          titulacion="Arquitecta", colegio="COA Granada", num_colegiado="1234")
    p = next(x for x in personas.del_estudio(con) if x["id"] == id_p)
    assert (p["horas_semana"], p["titulacion"], p["num_colegiado"]) == (35, "Arquitecta", "1234")
    t = con.execute("SELECT interno, nombre FROM tecnicos WHERE persona_id = ?", (id_p,)).fetchone()
    assert tuple(t) == (1, "María Sanz")
    personas.modificar(con, id_p, firma=True, colegio="COA Almería", titulacion="Arquitecta", num_colegiado="1234")
    assert con.execute("SELECT colegio FROM tecnicos WHERE persona_id = ?", (id_p,)).fetchone()[0] == "COA Almería"
    personas.modificar(con, id_p, firma=False)
    assert con.execute("SELECT activo FROM tecnicos WHERE persona_id = ?", (id_p,)).fetchone()[0] == 0


def test_alta_de_colaborador_externo_sin_horas(con):
    id_t = personas.crear_colaborador(con, "Aparejador externo", titulacion="Arquitecto técnico", colegio="COAAT")
    assert [t["id"] for t in personas.colaboradores_externos(con)] == [id_t]
    assert con.execute("SELECT persona_id FROM tecnicos WHERE id = ?", (id_t,)).fetchone()[0] is None
    assert not personas.del_estudio(con)
    with pytest.raises(DatoInvalido):
        personas.crear_colaborador(con, " ")


def test_enlazar_a_mano_y_no_dos_veces(con):
    id_p = horas.crear_persona(con, "Pedro")
    t1 = ter.crear_tecnico(con, nombre="P. Martín", interno=1)
    t2 = ter.crear_tecnico(con, nombre="Pedro M.", interno=1)
    personas.enlazar(con, t1, id_p)
    assert not [t for t in personas.tecnicos_sin_persona(con) if t["id"] == t1]
    with pytest.raises(DatoInvalido) as e:
        personas.enlazar(con, t2, id_p)
    assert e.value.campo == "persona_id"
    personas.enlazar(con, t1, None)
    assert {t["id"] for t in personas.tecnicos_sin_persona(con)} == {t1, t2}


def test_capacidad_semanal_descuenta_festivos_y_ausencias(con):
    id_p = horas.crear_persona(con, "Ana", horas_semana=40)
    lunes = date(2027, 3, 1)
    assert personas.capacidad_semanal(con, id_p, lunes) == 40
    personas.guardar_coste(con, id_p, 2027, "30.000", "1.760", "75")
    assert personas.capacidad_semanal(con, id_p, lunes) == 30            # 40 × 75 %
    personas.anadir_festivo(con, "2027-03-02", "Fiesta local")
    personas.anadir_festivo(con, "2027-03-06", "Sábado: no cuenta")
    personas.anadir_ausencia(con, id_p, "2027-03-04", "2027-03-05", "vacaciones")
    assert personas.capacidad_semanal(con, id_p, lunes) == Decimal(12)   # 30 × 2/5
    otra = horas.crear_persona(con, "Luis", horas_semana=20)
    assert personas.capacidad_semanal(con, otra, lunes) == 16            # solo el festivo


def test_ausencia_valida_fechas_y_motivo(con):
    id_p = horas.crear_persona(con, "Ana")
    with pytest.raises(DatoInvalido) as e:
        personas.anadir_ausencia(con, id_p, "2027-03-05", "2027-03-01", "vacaciones")
    assert e.value.campo == "hasta"
    with pytest.raises(DatoInvalido) as e:
        personas.anadir_ausencia(con, id_p, "2027-03-01", "2027-03-02", "fiesta")
    assert e.value.campo == "motivo"


def test_copiar_festivos_del_anio_anterior_solo_si_esta_vacio(con):
    personas.anadir_festivo(con, "2026-01-01", "Año nuevo")
    personas.anadir_festivo(con, "2026-12-25", "Navidad")
    assert personas.copiar_festivos(con, 2027) == 2
    assert [f["fecha"] for f in personas.festivos(con, 2027)] == ["2027-01-01", "2027-12-25"]
    with pytest.raises(DatoInvalido):
        personas.copiar_festivos(con, 2027)


def test_coste_hora_de_una_persona(con):
    id_p = horas.crear_persona(con, "Ana")
    personas.guardar_coste(con, id_p, 2027, "33.000,00", "1760", "75 %")
    fila = personas.costes(con, 2027)[0]
    assert fila["coste_anual_cent"] == 3_300_000
    assert personas.coste_hora_euros(fila) == Decimal(25)                # 33.000 / (1.760 × 0,75)
    with pytest.raises(DatoInvalido) as e:
        personas.guardar_coste(con, id_p, 2027, "1000", "1760", "120")
    assert e.value.campo == "pct_facturable"


def test_pantalla_de_personas_y_sus_formularios(tmp_path, copia_demo, entrar):
    from cerengest.web import crear_app

    con, rec = copia_demo(tmp_path)
    app = crear_app(con, rec)
    c = entrar(app)
    html = c.get("/personas", headers={"Host": "127.0.0.1"}).get_data(as_text=True)
    assert "Personas del estudio" in html and "Aparejadora colaboradora" in html
    assert "Técnicos del estudio sin enlazar" not in html           # la demo ya viene enlazada
    import re
    token = re.search(r'name="_token" value="([^"]+)"', html).group(1)
    post = lambda url, **d: c.post(url, data={"_token": token, **d}, headers={"Host": "127.0.0.1"})  # noqa: E731
    assert post("/personas/nueva", nombre="Lucía", horas_semana="20", firma="1", titulacion="Arquitecta"
                ).status_code == 302
    id_p = con.execute("SELECT id FROM personas_equipo WHERE nombre = 'Lucía'").fetchone()[0]
    assert con.execute("SELECT titulacion FROM tecnicos WHERE persona_id = ?", (id_p,)).fetchone()[0] == "Arquitecta"
    post("/personas/festivos", fecha="2029-05-02", nombre="Fiesta local")
    # P26: las ausencias ya no se apuntan aquí (Gestión → Ausencias y vacaciones); queda el enlace
    post("/personas/ausencias", persona_id=id_p, desde="2027-05-03", hasta="2027-05-07", motivo="vacaciones")
    assert "Ausencias de esta persona" in html and "<summary>Apuntar" not in html
    post("/personas/colaborador", nombre="Ingeniero externo")
    assert personas.festivos(con, 2029)[0]["nombre"] == "Fiesta local"
    assert personas.ausencias(con, id_p) == []
    assert "Ingeniero externo" in [t["nombre"] for t in personas.colaboradores_externos(con)]
    assert c.get("/tecnicos", headers={"Host": "127.0.0.1"}).status_code == 302
