"""P17: anotaciones propias de la agenda."""

from datetime import date

import pytest

from cerengest import agenda
from cerengest import agenda_anotaciones as an
from cerengest import personas
from cerengest import usuarios as us
from cerengest.terceros import DatoInvalido

from test_agenda_fuentes import HOY, MAYO, estudio  # noqa: F401  (fixture)


def ctx(con, usuario):
    return agenda.contexto(con, usuario, HOY)


def test_alta_con_menos_de_seis_campos_desde_el_expediente(estudio):
    con, e1 = estudio["con"], estudio["e1"]
    id_a = an.guardar(con, {"titulo": "Reunión con el cliente", "fecha": "2026-05-06", "hora_inicio": "9:30",
                            "expediente_id": e1, "participantes": [estudio["david"]]}, ctx(con, "david"))
    fila = an.obtener(con, id_a)
    assert (fila["clase"], fila["hora_inicio"], fila["visibilidad"], fila["usuario_id"]) == \
        ("reunion", "09:30", "estudio", "david")
    assert an.participantes(con, id_a) == [estudio["david"]]
    ev = next(ev for ev in agenda.eventos(con, *MAYO, "colab", hoy=HOY) if ev.origen == "anotacion")
    assert ev.codigo == "E26_001" and not ev.editable            # el colaborador solo consulta


@pytest.mark.parametrize("datos,campo", [
    ({"titulo": "", "fecha": "2026-05-06"}, "titulo"),
    ({"titulo": "x", "fecha": "06/05/2026"}, "fecha"),
    ({"titulo": "x", "fecha": "2026-05-06", "fecha_fin": "2026-05-01"}, "fecha_fin"),
    ({"titulo": "x", "fecha": "2026-05-06", "hora_inicio": "10:00", "hora_fin": "09:00"}, "hora_fin"),
    ({"titulo": "x", "fecha": "2026-05-06", "hora_inicio": "25:00"}, "hora_inicio"),
    ({"titulo": "x", "fecha": "2026-05-06", "clase": "fiesta"}, "clase"),
    ({"titulo": "x", "fecha": "2026-05-06", "aviso_dias": "-1"}, "aviso_dias"),
    ({"titulo": "x", "fecha": "2026-05-06", "participantes": ["nadie"]}, "participantes"),
])
def test_errores_de_alta(estudio, datos, campo):
    with pytest.raises(DatoInvalido) as e:
        an.guardar(estudio["con"], datos, ctx(estudio["con"], "david"))
    assert e.value.campo == campo


def test_expediente_no_visible_no_se_puede_usar(estudio):
    con = estudio["con"]
    con.execute("INSERT INTO usuario_permisos (usuario_id, modulo, nivel) VALUES ('colab', 'agenda', 2)"
                " ON CONFLICT DO UPDATE SET nivel = 2")
    with pytest.raises(DatoInvalido) as e:
        an.guardar(con, {"titulo": "x", "fecha": "2026-05-06", "expediente_id": estudio["e2"]}, ctx(con, "colab"))
    assert e.value.campo == "expediente_id"
    an.guardar(con, {"titulo": "x", "fecha": "2026-05-06", "expediente_id": estudio["e1"]}, ctx(con, "colab"))


def test_quien_puede_cambiarla(estudio):
    con = estudio["con"]
    id_a = an.guardar(con, {"titulo": "De Ana", "fecha": "2026-05-06"}, ctx(con, "ana"))
    us.crear(con, "berta", "Berta", "empleado")
    with pytest.raises(DatoInvalido):
        an.guardar(con, {"titulo": "Cambiada", "fecha": "2026-05-06"}, ctx(con, "berta"), id_a)
    an.guardar(con, {"titulo": "Cambiada por el socio", "fecha": "2026-05-07"}, ctx(con, "david"), id_a)
    assert an.obtener(con, id_a)["titulo"] == "Cambiada por el socio"
    with pytest.raises(DatoInvalido):
        an.guardar(con, {"titulo": "x", "fecha": "2026-05-06"}, ctx(con, "colab"))      # solo consulta


def test_anular_no_borra_y_queda_historial(estudio):
    con = estudio["con"]
    id_a = an.guardar(con, {"titulo": "Llamar al aparejador", "fecha": "2026-05-06", "clase": "llamada"},
                      ctx(con, "david"))
    an.anular(con, id_a, ctx(con, "david"))
    assert an.obtener(con, id_a)["estado"] == "anulada"
    assert not [ev for ev in agenda.eventos(con, *MAYO, "david", hoy=HOY) if ev.origen == "anotacion"]
    an.reabrir(con, id_a, ctx(con, "david"))
    assert an.obtener(con, id_a)["estado"] == "pendiente"
    assert con.execute("SELECT count(*) FROM sync_historial WHERE tabla = 'agenda_eventos'").fetchone()[0] >= 3


def test_marcar_hecha_pasa_la_nota_al_bloc(estudio):
    con, e1 = estudio["con"], estudio["e1"]
    id_a = an.guardar(con, {"titulo": "Reunión de obra", "fecha": "2026-05-04", "expediente_id": e1,
                            "nota": "Se decide cambiar la carpintería", "con_quien": "El cliente"}, ctx(con, "david"))
    id_nota = an.marcar_hecha(con, id_a, ctx(con, "david"), pasar_al_bloc=True)
    nota = con.execute("SELECT * FROM notas_expediente WHERE id = ?", (id_nota,)).fetchone()
    assert nota["expediente_id"] == e1 and nota["clase"] == "reunion" and nota["fecha"] == "2026-05-04"
    assert nota["texto"] == "Reunión de obra\nSe decide cambiar la carpintería\nCon: El cliente"
    assert an.obtener(con, id_a)["estado"] == "hecha"
    sin = an.guardar(con, {"titulo": "Otra", "fecha": "2026-05-04"}, ctx(con, "david"))
    assert an.marcar_hecha(con, sin, ctx(con, "david"), pasar_al_bloc=True) is None


def test_cambiar_y_anular_solo_esta_vez(estudio):
    con = estudio["con"]
    c = ctx(con, "david")
    id_a = an.guardar(con, {"titulo": "Reunión semanal", "fecha": "2026-05-04", "hora_inicio": "09:00",
                            "repeticion": "semanal", "repite_hasta": "2026-05-25"}, c)
    an.cambiar_una_vez(con, id_a, "2026-05-11", c, nueva_fecha="2026-05-12", hora_inicio="11:00")
    an.anular_una_vez(con, id_a, "2026-05-18", c)
    lista = [(ev.fecha, ev.hora_inicio) for ev in agenda.eventos(con, *MAYO, "david", hoy=HOY)]
    assert lista == [("2026-05-04", "09:00"), ("2026-05-12", "11:00"), ("2026-05-25", "09:00")]
    with pytest.raises(DatoInvalido):
        an.anular_una_vez(con, id_a, "2026-05-13", c)        # ese día no toca
    sola = an.guardar(con, {"titulo": "Sola", "fecha": "2026-05-04"}, c)
    with pytest.raises(DatoInvalido):
        an.anular_una_vez(con, sola, "2026-05-04", c)


def test_avisos_al_guardar(estudio):
    con = estudio["con"]
    c = ctx(con, "david")
    personas.anadir_festivo(con, "2026-05-15", "San Isidro")
    personas.anadir_ausencia(con, estudio["ana"], "2026-05-15", "2026-05-15", "vacaciones")
    an.guardar(con, {"titulo": "Primera", "fecha": "2026-05-15", "hora_inicio": "10:00", "hora_fin": "11:00",
                     "participantes": [estudio["david"]], "visibilidad": "privado"}, c)
    id_b = an.guardar(con, {"titulo": "Segunda", "fecha": "2026-05-15", "hora_inicio": "10:30",
                            "participantes": [estudio["david"], estudio["ana"]]}, c)
    avisos = an.avisos_al_guardar(con, id_b, HOY)
    assert avisos == ["El 15/05/2026 es festivo (San Isidro).", "Ana está ausente ese día.",
                      "David ya tiene otra cita a esa hora el 15/05/2026."]
    id_c = an.guardar(con, {"titulo": "Tarde", "fecha": "2026-05-14", "hora_inicio": "11:00",
                            "participantes": [estudio["david"]]}, c)
    assert an.avisos_al_guardar(con, id_c, HOY) == []


def test_agenda_del_expediente(estudio):
    con, e1 = estudio["con"], estudio["e1"]
    from cerengest import expedientes as exp

    exp.cambiar_planificacion(con, e1, fecha_entrega="2026-06-30")
    an.guardar(con, {"titulo": "Visita de obra", "fecha": "2026-05-20", "expediente_id": e1, "clase": "visita"},
               ctx(con, "david"))
    an.guardar(con, {"titulo": "Otra cosa", "fecha": "2026-05-20"}, ctx(con, "david"))
    lista = an.proximas_de_expediente(con, e1, ctx(con, "david"))
    assert [(ev.fecha, ev.clase) for ev in lista] == [("2026-05-20", "visita"), ("2026-06-30", "entrega")]
    assert date.fromisoformat(lista[0].fecha) > HOY
