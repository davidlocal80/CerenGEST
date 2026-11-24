"""P18, tarea 1: tareas del estudio (M68), altas desde otro sitio, agenda, dietario y horas."""

from datetime import date, timedelta

import pytest

from cerengest import agenda, horas, seguimiento, tareas
from cerengest import expedientes as exp
from cerengest import usuarios as us
from cerengest.bd import ahora, nuevo_id, transaccion
from cerengest.terceros import DatoInvalido
from cerengest.web import crear_app
from test_permisos import _token, como


def _persona(con, nombre="Ana Arquitecta", usuario=None) -> str:
    return horas.crear_persona(con, nombre, horas_semana=40, usuario_id=usuario) if usuario else \
        horas.crear_persona(con, nombre, horas_semana=40)


# --- M68 ------------------------------------------------------------------------------------------------------------

def test_migracion_m68_y_compartimentos(tmp_path, monkeypatch):
    from cerengest import entidad, esquema
    from cerengest import sincronizacion as sync
    from cerengest import sync_accesos
    from cerengest import sync_mapa as mapa

    monkeypatch.setattr(esquema, "VERSION_ACTUAL", 67)
    con, _ = entidad.crear_entidad(tmp_path, "m68", "M68", "comunidad_bienes")
    id_e = exp.crear_expediente(con, "E26_001", "Vivienda en Villaprueba")
    id_p = horas.crear_persona(con, "Ana", horas_semana=40)
    with transaccion(con):      # a mano: `horas.registrar` ya escribe la columna nueva
        con.execute("INSERT INTO partes_horas (id, fecha, persona_id, expediente_id, tipo, horas, creado)"
                    " VALUES (?, '2026-01-02', ?, ?, 'TECNICO', 2, ?)", (nuevo_id(), id_p, id_e, ahora()))
    assert not con.execute("SELECT 1 FROM sqlite_master WHERE name = 'tareas'").fetchone()
    monkeypatch.setattr(esquema, "VERSION_ACTUAL", len(esquema.MIGRACIONES))
    assert esquema.migrar(con) >= 68
    assert con.execute("SELECT horas, tarea_id FROM partes_horas").fetchone()[:] == (2, None)
    for tabla in ("tareas", "tarea_comentarios"):
        assert tabla in sync.tablas_sincronizadas(con)
        assert mapa.sitio(tabla).modulo == "obra"
    # sin expediente, en el compartimento del módulo, que no llega a un colaborador
    id_t = tareas.crear(con, "Renovar el certificado digital")
    fila = dict(con.execute("SELECT * FROM tareas WHERE id = ?", (id_t,)).fetchone())
    assert mapa.compartimento_de(con, "tareas", fila) == "mod:obra"
    id_t2 = tareas.crear(con, "Medir", expediente_id=id_e)
    fila2 = dict(con.execute("SELECT * FROM tareas WHERE id = ?", (id_t2,)).fetchone())
    assert mapa.compartimento_de(con, "tareas", fila2) == f"exp:{id_e}:obra"
    assert "obra" in sync_accesos.SOLO_POR_EXPEDIENTE
    con.close()


def test_un_colaborador_no_recibe_las_tareas_sin_expediente(con):
    from cerengest import sync_accesos

    id_e = exp.crear_expediente(con, "E26_001", "Vivienda")
    us.crear(con, "colab", "Colaborador", "colaborador")
    us.asignar_expediente(con, "colab", id_e)
    compartimentos = sync_accesos.compartimentos_de(con, "colab")
    assert f"exp:{id_e}:obra" in compartimentos and "mod:obra" not in compartimentos


def test_la_base_no_deja_borrar_una_tarea(con):
    id_t = tareas.crear(con, "Algo")
    with pytest.raises(Exception, match="no se borran"):
        with transaccion(con):
            con.execute("DELETE FROM tareas WHERE id = ?", (id_t,))


# --- Crear, cambiar y mover -----------------------------------------------------------------------------------------

def test_crear_con_sus_datos_y_errores(con):
    id_e = exp.crear_expediente(con, "E26_001", "Vivienda")
    ana = _persona(con)
    id_t = tareas.crear(con, "  Medir la planta baja ", expediente_id=id_e, persona_id=ana, vence="2026-12-01",
                        dia_previsto="2026-11-30", horas_previstas="2,5", prioridad="alta", detalle="Con láser")
    t = tareas.ficha(con, id_t)
    assert (t["titulo"], t["codigo"], t["persona"], t["vence"], t["dia_previsto"], t["horas_previstas"],
            t["prioridad"], t["estado"]) == ("Medir la planta baja", "E26_001", "Ana Arquitecta", "2026-12-01",
                                             "2026-11-30", 2.5, "alta", "pendiente")
    for datos, campo in [({"titulo": " "}, "titulo"), ({"titulo": "x" * 201}, "titulo"),
                         ({"titulo": "a", "expediente_id": "no"}, "expediente_id"),
                         ({"titulo": "a", "persona_id": "no"}, "persona_id"),
                         ({"titulo": "a", "vence": "31/12/2026"}, "vence"),
                         ({"titulo": "a", "horas_previstas": "0"}, "horas_previstas"),
                         ({"titulo": "a", "horas_previstas": "mucho"}, "horas_previstas"),
                         ({"titulo": "a", "prioridad": "urgente"}, "prioridad")]:
        with pytest.raises(DatoInvalido) as ex:
            tareas.crear(con, datos.pop("titulo"), **datos)
        assert ex.value.campo == campo


def test_mover_entre_columnas_y_orden(con):
    a, b, c = (tareas.crear(con, n) for n in "ABC")
    assert [t["titulo"] for t in tareas.lista(con, estados=("pendiente",))] == ["A", "B", "C"]
    tareas.mover(con, c, "pendiente", antes_de=a)                    # recolocar en su columna
    assert [t["titulo"] for t in tareas.lista(con, estados=("pendiente",))] == ["C", "A", "B"]
    tareas.mover(con, a, "en_curso")
    tareas.mover(con, b, "en_curso", antes_de=a)
    assert [t["titulo"] for t in tareas.lista(con, estados=("en_curso",))] == ["B", "A"]
    assert [t["titulo"] for t in tareas.lista(con, estados=("pendiente",))] == ["C"]
    tareas.mover(con, b, "hecha")
    assert tareas.obtener(con, b)["terminada"]
    tareas.mover(con, b, "en_espera")                                 # reabrir quita la marca
    assert tareas.obtener(con, b)["terminada"] is None
    tareas.anular(con, c)
    assert tareas.obtener(con, c)["estado"] == "anulada"
    assert "C" not in [t["titulo"] for t in tareas.lista(con)]
    with pytest.raises(DatoInvalido):
        tareas.mover(con, c, "hecha")                                 # anulada: solo se recupera
    tareas.mover(con, c, "pendiente")
    with pytest.raises(DatoInvalido):
        tareas.mover(con, c, "cerrada")


def test_guardar_y_comentar(con):
    id_e = exp.crear_expediente(con, "E26_001", "Vivienda")
    id_t = tareas.crear(con, "Medir")
    tareas.guardar(con, id_t, {"titulo": "Medir bien", "expediente_id": id_e, "horas_previstas": "3"})
    t = tareas.ficha(con, id_t)
    assert (t["titulo"], t["expediente_id"], t["horas_previstas"]) == ("Medir bien", id_e, 3)
    tareas.comentar(con, id_t, "Llevar el láser")
    assert [c["texto"] for c in tareas.comentarios(con, id_t)] == ["Llevar el láser"]
    with pytest.raises(DatoInvalido):
        tareas.comentar(con, id_t, "  ")


# --- Altas rápidas ----------------------------------------------------------------------------------------------------

def test_desde_un_paso_y_al_terminar_marca_el_paso(con):
    id_e = exp.crear_expediente(con, "E26_001", "Vivienda")
    id_paso = seguimiento.anadir_paso(con, id_e, "Pedir la cédula urbanística")
    id_t = tareas.desde_paso(con, id_paso)
    t = tareas.obtener(con, id_t)
    assert (t["titulo"], t["expediente_id"], t["origen"], t["origen_id"]) == (
        "Pedir la cédula urbanística", id_e, "paso", id_paso)
    with pytest.raises(DatoInvalido, match="ya tiene una tarea"):
        tareas.desde_paso(con, id_paso)
    assert tareas.abiertas_de_pasos(con, id_e) == {id_paso: id_t}
    tareas.mover(con, id_t, "en_curso")
    assert not con.execute("SELECT hecho FROM expediente_pasos WHERE id = ?", (id_paso,)).fetchone()[0]
    tareas.mover(con, id_t, "hecha", hoy=date(2026, 11, 20))
    paso = con.execute("SELECT hecho, fecha, nota FROM expediente_pasos WHERE id = ?", (id_paso,)).fetchone()
    assert paso[:2] == (1, "2026-11-20") and "Tarea terminada" in paso[2]
    with pytest.raises(DatoInvalido, match="ya está hecho"):
        tareas.desde_paso(con, id_paso)
    with pytest.raises(DatoInvalido, match="no se cambia de expediente"):
        tareas.guardar(con, id_t, {"expediente_id": exp.crear_expediente(con, "E26_002", "Otro")})


def test_desde_correo_y_nota(con):
    from cerengest import notas

    id_e = exp.crear_expediente(con, "E26_001", "Vivienda")
    id_c = nuevo_id()
    with transaccion(con):
        con.execute("INSERT INTO correos (id, expediente_id, fecha, de, asunto, carpeta, id_outlook, creado)"
                    " VALUES (?, ?, '2026-11-20T10:00:00', 'cliente@ejemplo.es', 'Cambio de ventanas', 'x', 'y', ?)",
                    (id_c, id_e, ahora()))
    t = tareas.obtener(con, tareas.desde_correo(con, id_c))
    assert (t["titulo"], t["expediente_id"], t["origen"]) == ("Correo: Cambio de ventanas", id_e, "correo")
    assert "cliente@ejemplo.es" in t["detalle"]
    id_n = notas.crear(con, id_e, fecha="2026-11-20", clase="llamada", texto="Llamar al aparejador\nPor la grieta")
    t = tareas.obtener(con, tareas.desde_nota(con, id_n))
    assert (t["titulo"], t["detalle"], t["origen"]) == ("Llamar al aparejador",
                                                        "Llamar al aparejador\nPor la grieta", "nota")
    # pulsar dos veces no hace dos tareas (repaso de noviembre, m2); terminada la primera, sí se puede otra
    with pytest.raises(DatoInvalido, match="ya tiene una tarea abierta"):
        tareas.desde_correo(con, id_c)
    with pytest.raises(DatoInvalido, match="ya tiene una tarea abierta"):
        tareas.desde_nota(con, id_n)
    tareas.mover(con, t["id"], "hecha")
    assert tareas.desde_nota(con, id_n)


def test_pasar_a_tarea_una_anotacion_de_la_agenda(con):
    from cerengest import agenda_anotaciones as an

    id_e = exp.crear_expediente(con, "E26_001", "Vivienda")
    ana = _persona(con)
    us.crear(con, "david", "David", "socio")
    ctx = agenda.contexto(con, "david")
    id_ev = an.guardar(con, {"titulo": "Preparar la memoria", "clase": "tarea", "fecha": "2026-12-03",
                             "expediente_id": id_e, "nota": "La de calidades", "participantes": [ana]}, ctx)
    id_t = tareas.desde_anotacion(con, id_ev, ctx)
    t = tareas.obtener(con, id_t)
    assert (t["titulo"], t["detalle"], t["expediente_id"], t["persona_id"], t["vence"], t["origen"]) == (
        "Preparar la memoria", "La de calidades", id_e, ana, "2026-12-03", "agenda")
    assert an.obtener(con, id_ev)["estado"] == "anulada"
    id_reunion = an.guardar(con, {"titulo": "Reunión", "clase": "reunion", "fecha": "2026-12-03"}, ctx)
    with pytest.raises(DatoInvalido):
        tareas.desde_anotacion(con, id_reunion, ctx)


# --- Agenda, dietario y horas ---------------------------------------------------------------------------------------

def test_fuente_de_la_agenda_y_dietario(con):
    us.crear(con, "david", "David", "socio")
    id_e = exp.crear_expediente(con, "E26_001", "Vivienda")
    ana = _persona(con)
    hoy = date(2026, 11, 24)
    con_dia = tareas.crear(con, "Medir", expediente_id=id_e, persona_id=ana, dia_previsto="2026-11-25",
                           vence="2026-11-27", prioridad="alta")
    solo_vence = tareas.crear(con, "Entregar el CEE", vence="2026-11-20")
    tareas.crear(con, "Sin fecha")
    evs = [e for e in agenda.eventos(con, date(2026, 11, 16), date(2026, 11, 30), "david", hoy=hoy)
           if e.origen == "tarea"]
    por_id = {e.origen_id: e for e in evs}
    assert set(por_id) == {con_dia, solo_vence}
    e = por_id[con_dia]
    assert (e.fecha, e.clase, e.titulo, e.personas, e.atrasado) == ("2026-11-25", "tarea", "E26_001 · Medir",
                                                                    (ana,), False)
    assert "Vence el 27/11/2026" in e.detalle and "alta" in e.detalle
    assert por_id[solo_vence].atrasado
    tareas.mover(con, solo_vence, "hecha")
    e = next(x for x in agenda.eventos(con, date(2026, 11, 16), date(2026, 11, 30), "david", hoy=hoy)
             if x.origen_id == solo_vence)
    assert e.estado == "hecha" and not e.atrasado
    tareas.anular(con, con_dia)
    assert not [x for x in agenda.eventos(con, date(2026, 11, 16), date(2026, 11, 30), "david", hoy=hoy)
                if x.origen_id == con_dia]
    # dietario: las terminadas ese día (UTC, como los documentos generados)
    hoy_utc = ahora()[:10]
    d = agenda.dietario(con, date.fromisoformat(hoy_utc), "david")
    assert any(h.clase == "tarea" and "Entregar el CEE" in h.texto for h in d.hecho)


def test_agenda_de_un_colaborador_solo_sus_tareas(con):
    id_e = exp.crear_expediente(con, "E26_001", "Vivienda")
    id_e2 = exp.crear_expediente(con, "E26_002", "Otro")
    us.crear(con, "colab", "Colaborador", "colaborador")
    us.asignar_expediente(con, "colab", id_e)
    tareas.crear(con, "Suya", expediente_id=id_e, vence="2026-11-25")
    tareas.crear(con, "De otro expediente", expediente_id=id_e2, vence="2026-11-25")
    tareas.crear(con, "Del estudio", vence="2026-11-25")
    titulos = [e.titulo for e in agenda.eventos(con, date(2026, 11, 24), date(2026, 11, 26), "colab",
                                                hoy=date(2026, 11, 24)) if e.origen == "tarea"]
    assert titulos == ["E26_001 · Suya"]


def test_horas_de_una_tarea(con):
    id_e = exp.crear_expediente(con, "E26_001", "Vivienda")
    id_e2 = exp.crear_expediente(con, "E26_002", "Otro")
    ana = _persona(con)
    id_t = tareas.crear(con, "Medir", expediente_id=id_e, horas_previstas="3")
    ayer = (date.today() - timedelta(days=1)).isoformat()
    horas.registrar(con, ayer, ana, "2,5", expediente_id=id_e, tarea_id=id_t)
    horas.registrar(con, ayer, ana, "1", expediente_id=id_e, tarea_id=id_t)
    assert tareas.ficha(con, id_t)["horas_apuntadas"] == 3.5
    with pytest.raises(DatoInvalido, match="otro expediente"):
        horas.registrar(con, ayer, ana, 1, expediente_id=id_e2, tarea_id=id_t)
    with pytest.raises(DatoInvalido, match="otro expediente"):
        horas.registrar(con, ayer, ana, 1, actividad="GESTION", tarea_id=id_t)
    with pytest.raises(DatoInvalido, match="no se cambia de expediente"):
        tareas.guardar(con, id_t, {"expediente_id": id_e2})
    assert [t["id"] for t in tareas.para_horas(con)] == [id_t]


# --- Pantallas y permisos -------------------------------------------------------------------------------------------

@pytest.fixture
def web(tmp_path, copia_demo, entrar):
    con, rec = copia_demo(tmp_path)
    app = crear_app(con, rec, carpeta_recibidos=tmp_path / "recibidos")
    yield app, con, entrar(app)
    con.close()


def test_pantallas_y_altas_desde_la_web(web):
    app, con, c = web
    id_e = con.execute("SELECT id FROM expedientes WHERE codigo = 'E26_001'").fetchone()[0]
    html = c.get(f"/expedientes/{id_e}?bloque=seguimiento").get_data(as_text=True)
    assert "Tareas (" in html and "Convertir en tarea" in html
    t = _token(c, f"/expedientes/{id_e}?bloque=seguimiento")
    r = c.post("/encargos/tareas", data={"_token": t, "titulo": "Tarea desde el expediente", "expediente_id": id_e})
    assert r.status_code == 302
    id_t = con.execute("SELECT id FROM tareas WHERE titulo = 'Tarea desde el expediente'").fetchone()[0]
    assert "Tarea desde el expediente" in c.get(f"/expedientes/{id_e}?bloque=seguimiento").get_data(as_text=True)
    assert c.get(f"/encargos/tarea/{id_t}").status_code == 200
    r = c.post(f"/encargos/tarea/{id_t}", data={"_token": t, "accion": "mover", "estado": "en_curso"})
    assert r.status_code == 302 and tareas.obtener(con, id_t)["estado"] == "en_curso"
    r = c.post(f"/encargos/tarea/{id_t}", data={"_token": t, "accion": "comentar", "texto": "Hecho a medias"})
    assert "Hecho a medias" in c.get(f"/encargos/tarea/{id_t}").get_data(as_text=True)
    id_paso = con.execute("SELECT id FROM expediente_pasos WHERE expediente_id = ? AND hecho = 0 LIMIT 1",
                          (id_e,)).fetchone()[0]
    assert c.post(f"/encargos/paso/{id_paso}/tarea", data={"_token": t}).status_code == 302
    assert tareas.abiertas_de_pasos(con, id_e).get(id_paso)
    assert c.get("/encargos/tarea/no-existe").status_code == 404
    assert c.get("/horas").status_code == 200


def test_un_colaborador_solo_llega_a_las_tareas_de_su_expediente(web, entrar):
    app, con, _ = web
    e1 = con.execute("SELECT id FROM expedientes WHERE codigo = 'E26_001'").fetchone()[0]
    e2 = con.execute("SELECT id FROM expedientes WHERE codigo = 'E26_002'").fetchone()[0]
    us.crear(con, "colab", "Colaborador", "colaborador")
    us.asignar_expediente(con, "colab", e1)
    suya = tareas.crear(con, "Suya", expediente_id=e1)
    ajena = tareas.crear(con, "Ajena", expediente_id=e2)
    del_estudio = tareas.crear(con, "Del estudio")
    c = como(app, entrar, "colab")
    assert c.get(f"/encargos/tarea/{suya}").status_code == 200
    assert c.get(f"/encargos/tarea/{ajena}").status_code == 404
    assert c.get(f"/encargos/tarea/{del_estudio}").status_code == 404
    t = _token(c, f"/encargos/tarea/{suya}")
    assert c.post(f"/encargos/tarea/{suya}", data={"_token": t, "accion": "mover", "estado": "hecha"}).status_code == 302
    assert tareas.obtener(con, suya)["estado"] == "hecha"
    assert c.post(f"/encargos/tarea/{ajena}", data={"_token": t, "accion": "mover", "estado": "hecha"}).status_code == 404
    r = c.post("/encargos/tareas", data={"_token": t, "titulo": "Sin expediente"})
    assert r.status_code == 302 and not con.execute("SELECT 1 FROM tareas WHERE titulo = 'Sin expediente'").fetchone()
    r = c.post("/encargos/tareas", data={"_token": t, "titulo": "En otro", "expediente_id": e2})
    assert r.status_code == 404
    # del correo de su expediente a una tarea: hace falta ver los correos (repaso de noviembre, m3)
    id_c = nuevo_id()
    with transaccion(con):
        con.execute("INSERT INTO correos (id, expediente_id, fecha, de, asunto, carpeta, id_outlook, creado)"
                    " VALUES (?, ?, '2026-11-20T10:00:00', 'x@ejemplo.es', 'Asunto privado', 'x', 'y', ?)",
                    (id_c, e1, ahora()))
    assert c.post(f"/encargos/correo/{id_c}/tarea", data={"_token": t}).status_code == 403
    assert not con.execute("SELECT 1 FROM tareas WHERE origen = 'correo'").fetchone()


# --- Tarea 2: tablero -----------------------------------------------------------------------------------------------

def test_tablero_columnas_filtros_y_vencidas(web):
    app, con, c = web
    e1 = con.execute("SELECT id FROM expedientes WHERE codigo = 'E26_001'").fetchone()[0]
    ana = horas.crear_persona(con, "Ana del tablero", horas_semana=40)
    a = tareas.crear(con, "Tarea vencida del tablero", expediente_id=e1, persona_id=ana, vence="2020-01-01")
    b = tareas.crear(con, "Tarea en curso del tablero")
    tareas.mover(con, b, "en_curso")
    html = c.get("/encargos/tareas").get_data(as_text=True)
    assert "Tarea vencida del tablero" in html and "Tarea en curso del tablero" in html
    assert "Vencida el 01/01/2020" in html and 'draggable="true"' in html and "tablero.js" in html
    # filtros: por persona y por expediente
    html = c.get(f"/encargos/tareas?persona={ana}").get_data(as_text=True)
    assert "Tarea vencida del tablero" in html and "Tarea en curso del tablero" not in html
    html = c.get("/encargos/tareas?expediente=-").get_data(as_text=True)
    assert "Tarea vencida del tablero" not in html and "Tarea en curso del tablero" in html
    html = c.get("/encargos/tareas?vista=lista").get_data(as_text=True)
    assert "Tarea vencida del tablero" in html and "tablero.js" not in html
    # mover arrastrando = el mismo POST que los botones, con el puesto
    t = _token(c, "/encargos/tareas")
    r = c.post(f"/encargos/tarea/{a}", data={"_token": t, "accion": "mover", "estado": "en_curso", "antes_de": b},
               headers={"Referer": "http://127.0.0.1/encargos/tareas"})
    assert r.status_code == 302 and r.headers["Location"].endswith("/encargos/tareas")
    en_curso = [x["id"] for x in tareas.lista(con, estados=("en_curso",))]
    assert en_curso.index(a) + 1 == en_curso.index(b)            # justo delante de la b


def test_las_hechas_antiguas_no_llenan_la_columna(web):
    app, con, c = web
    vieja = tareas.crear(con, "Hecha hace mucho")
    tareas.mover(con, vieja, "hecha")
    with transaccion(con):
        con.execute("UPDATE tareas SET terminada = '2020-01-01T10:00:00+00:00' WHERE id = ?", (vieja,))
    html = c.get("/encargos/tareas").get_data(as_text=True)
    assert "Hecha hace mucho" not in html and "más hechas hace más de 30 días" in html


# --- Tarea 3: plan de la semana -------------------------------------------------------------------------------------

def test_capacidad_del_dia_con_festivo_ausencia_y_agenda(con):
    """40 h a la semana al 100 %: 8 h al día. El martes es festivo, el miércoles está de vacaciones, el jueves tiene
    una reunión de 10:00 a 12:30 y el viernes una cita sin hora de fin (una hora)."""
    from decimal import Decimal as D

    from cerengest import agenda_anotaciones as an
    from cerengest import personas, tareas_semana as ts

    us.crear(con, "david", "David", "socio")
    ana = personas.crear(con, "Ana", horas_semana="40", usuario_id="david")
    lunes = date(2026, 11, 23)
    personas.anadir_festivo(con, "2026-11-24", "Fiesta local")
    personas.anadir_ausencia(con, ana, "2026-11-25", "2026-11-25", "vacaciones")
    ctx = agenda.contexto(con, "david")
    an.guardar(con, {"titulo": "Reunión", "clase": "reunion", "fecha": "2026-11-26", "hora_inicio": "10:00",
                     "hora_fin": "12:30", "participantes": [ana]}, ctx)
    an.guardar(con, {"titulo": "Llamada", "clase": "llamada", "fecha": "2026-11-27", "hora_inicio": "09:00",
                     "participantes": [ana]}, ctx)
    an.guardar(con, {"titulo": "Sin hora", "clase": "tarea", "fecha": "2026-11-23", "participantes": [ana]}, ctx)
    tareas.crear(con, "Lunes largo", persona_id=ana, dia_previsto="2026-11-23", horas_previstas="6")
    tareas.crear(con, "Lunes corto", persona_id=ana, dia_previsto="2026-11-23", horas_previstas="3")
    tareas.crear(con, "Jueves", persona_id=ana, dia_previsto="2026-11-26", horas_previstas="5,5")
    tareas.crear(con, "Sin día", persona_id=ana)
    tareas.crear(con, "De nadie", dia_previsto="2026-11-27")
    fila = next(f for f in ts.plan(con, lunes) if f.persona_id == ana)
    lu, ma, mi, ju, vi = fila.dias
    assert (lu.capacidad, lu.previstas, lu.sobrecargado) == (D(8), D(9), True)
    assert (ma.capacidad, ma.libre) == (D(0), "Festivo")
    assert (mi.capacidad, mi.libre) == (D(0), "Vacaciones")
    assert (ju.comprometido, ju.capacidad, ju.previstas, ju.sobrecargado) == (D("2.5"), D("5.5"), D("5.5"), False)
    assert (vi.comprometido, vi.capacidad) == (D(1), D(7))
    assert [t["titulo"] for t in fila.sin_dia] == ["Sin día"]
    assert [t["titulo"] for t in ts.sin_asignar(con, lunes)] == ["De nadie"]
    assert not fila.sin_nada


def test_pantalla_del_plan_y_mover_de_dia(web):
    app, con, c = web
    persona = con.execute("SELECT id FROM personas_equipo WHERE activo = 1 ORDER BY nombre LIMIT 1").fetchone()[0]
    lunes = date.today() - timedelta(days=date.today().weekday())
    id_t = tareas.crear(con, "Tarea del plan", persona_id=persona, dia_previsto=lunes.isoformat(), horas_previstas="20")
    html = c.get("/encargos/semana").get_data(as_text=True)
    assert "Tarea del plan" in html and "sobrecargado" in html and "Días sobrecargados" in html
    otra = (lunes + timedelta(days=7)).isoformat()
    assert "Tarea del plan" not in c.get(f"/encargos/semana?semana={otra}").get_data(as_text=True)
    assert c.get("/encargos/semana?semana=mal").status_code == 404
    t = _token(c, "/encargos/semana")
    martes = (lunes + timedelta(days=1)).isoformat()
    r = c.post(f"/encargos/tarea/{id_t}", data={"_token": t, "accion": "planificar", "dia_previsto": martes,
                                                "persona_id": ""})
    assert r.status_code == 302
    fila = tareas.obtener(con, id_t)
    assert (fila["dia_previsto"], fila["persona_id"], fila["titulo"]) == (martes, None, "Tarea del plan")


# --- Tarea 7: panel y hoja del día ----------------------------------------------------------------------------------

def test_panel_tareas_vencidas_por_persona_y_produccion(web):
    from cerengest import panel, produccion
    from cerengest import usuarios as us_

    app, con, c = web
    persona = con.execute("SELECT id, nombre FROM personas_equipo WHERE activo = 1 ORDER BY nombre LIMIT 1").fetchone()
    tareas.crear(con, "Vencida", persona_id=persona["id"], vence="2020-01-01")
    tareas.crear(con, "Sin vencer", persona_id=persona["id"], vence="2099-01-01")
    tareas.crear(con, "De nadie")
    d = panel.tareas(con, date.today())
    fila = next(p for p in d["personas"] if p["nombre"] == persona["nombre"])
    assert (fila["abiertas"], fila["vencidas"]) >= (2, 1) and d["vencidas"] >= 1
    assert any(p["nombre"] == "Sin asignar" for p in d["personas"])
    # producción: el bloque sale del mismo informe que su pantalla
    h = produccion.hitos(con)[0]
    mes = f"{date.today():%Y-%m}"
    produccion.anotar(con, h["id"], mes, "50")
    bloque = panel.produccion(con, date.today())
    informe = produccion.informe(con, bloque["desde"], bloque["hasta"])
    assert bloque["meses"] == informe["por_mes"] and bloque["obra_en_curso"] == informe["total"]["obra_en_curso"]
    html = c.get("/panel").get_data(as_text=True)
    assert "Producción frente a facturado" in html and "Tareas" in html
    # sin cifras (modo pantalla), la producción no se calcula; las tareas sí
    datos = panel.datos(con, us_.permisos(con, "david"), cifras=False)
    assert datos["produccion"] is None and datos["tareas"] is not None
    assert "produccion" in panel.BLOQUES_ECONOMICOS


def test_hoja_del_dia_con_mis_tareas(web):
    from cerengest import hoja_dia

    app, con, c = web
    us.crear(con, "ana", "Ana", "empleado")
    from cerengest import personas

    ana = personas.crear(con, "Ana de la hoja", horas_semana="40", usuario_id="ana")
    tareas.crear(con, "Tarea sin fecha de Ana", persona_id=ana)
    tareas.crear(con, "Tarea vencida de Ana", persona_id=ana, vence="2020-01-01")
    tareas.crear(con, "Tarea de otro")
    d = hoja_dia.datos(con, "ana")
    assert [t["titulo"] for t in d["mis_tareas"]] == ["Tarea sin fecha de Ana", "Tarea vencida de Ana"]
    assert d["mis_tareas"][1]["vencida"]
    assert "Mis tareas del tablero" in hoja_dia.html(d) and "Tarea sin fecha de Ana" in hoja_dia.html(d)


def test_migracion_m72_conserva_las_propuestas_de_claude(tmp_path, monkeypatch):
    from cerengest import entidad, esquema

    monkeypatch.setattr(esquema, "VERSION_ACTUAL", 71)
    con, _ = entidad.crear_entidad(tmp_path, "m72", "M72", "comunidad_bienes")
    with transaccion(con):
        con.execute("INSERT INTO claude_propuestas (id, accion, modulo, datos, pedido_por, equipo, creado, estado)"
                    " VALUES ('p1', 'nota_expediente', 'expedientes', '{}', 'david', 'eq', ?, 'pendiente')", (ahora(),))
    with pytest.raises(Exception):
        with transaccion(con):
            con.execute("INSERT INTO claude_propuestas (id, accion, modulo, datos, pedido_por, equipo, creado)"
                        " VALUES ('p2', 'tarea', 'obra', '{}', 'david', 'eq', ?)", (ahora(),))
    monkeypatch.setattr(esquema, "VERSION_ACTUAL", len(esquema.MIGRACIONES))
    assert esquema.migrar(con) >= 72
    assert con.execute("SELECT accion, estado FROM claude_propuestas WHERE id = 'p1'").fetchone()[:] == (
        "nota_expediente", "pendiente")
    with transaccion(con):
        con.execute("INSERT INTO claude_propuestas (id, accion, modulo, datos, pedido_por, equipo, creado)"
                    " VALUES ('p2', 'tarea', 'obra', '{}', 'david', 'eq', ?)", (ahora(),))
    for prohibido in ("DELETE FROM claude_propuestas WHERE id = 'p1'",
                      "UPDATE claude_propuestas SET datos = '{\"x\": 1}' WHERE id = 'p1'"):
        with pytest.raises(Exception):
            with transaccion(con):
                con.execute(prohibido)
    assert con.execute("SELECT 1 FROM sqlite_master WHERE type = 'trigger' AND name = 'sync_claude_propuestas_alta'"
                       ).fetchone()
    con.close()


def test_la_demo_trae_tareas_ausencias_y_subcontrato(web):
    from cerengest import ausencias, subcontratos

    app, con, c = web
    estados = {t["estado"] for t in tareas.lista(con, estados=tareas.COLUMNAS)}
    assert estados == set(tareas.COLUMNAS)
    assert any(t["origen"] == "paso" for t in tareas.lista(con))
    assert [a["motivo"] for a in ausencias.pendientes(con)] == ["vacaciones"]
    e4 = con.execute("SELECT id FROM expedientes WHERE codigo = 'E26_004'").fetchone()[0]
    sc = subcontratos.de_expediente(con, e4)
    assert (sc["contratado"], sc["filas"][0]["facturado"], sc["filas"][0]["queda"]) == (180000, 90000, 90000)
    # la ficha de cada tarea de la demo se abre (pantalla nueva)
    for t in tareas.lista(con, estados=tareas.COLUMNAS):
        assert c.get(f"/encargos/tarea/{t['id']}").status_code == 200
    html = c.get("/encargos/semana").get_data(as_text=True)
    assert "Redactar la memoria de calidades" in html and "Teletrabajo" not in html.split("<table")[0]
