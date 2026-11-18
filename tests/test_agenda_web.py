"""P17: pantallas de la agenda, cambios de fecha desde la agenda, ausencias, avisos y archivo de calendario."""

import re
from datetime import date, timedelta

import pytest

from cerengest import agenda, agenda_ics
from cerengest import agenda_cambios
from cerengest import expedientes as exp
from cerengest import personas
from cerengest import usuarios as us
from cerengest.terceros import DatoInvalido
from cerengest.web import crear_app

from test_agenda_fuentes import HOY, MAYO, anotar, estudio  # noqa: F401  (fixture)
from test_permisos import _token, como


@pytest.fixture
def web(tmp_path, copia_demo):
    con, _ = copia_demo(tmp_path / "datos")
    app = crear_app(con, carpeta_recibidos=tmp_path / "recibidos", carpeta_documentos=tmp_path / "expedientes",
                    carpeta_plantillas=tmp_path / "plantillas", carpeta_exportaciones=tmp_path / "exportaciones")
    app.testing = True
    yield app, con, tmp_path
    con.close()


def _exp(con, codigo="E26_001"):
    return con.execute("SELECT id FROM expedientes WHERE codigo = ?", (codigo,)).fetchone()[0]


def test_alta_desde_el_expediente_y_vuelta(web, entrar):
    app, con, _ = web
    c = entrar(app)
    id_e = _exp(con)
    html = c.get(f"/agenda/anotacion/nueva?expediente={id_e}").get_data(as_text=True)
    assert f'<option value="{id_e}" selected>' in html
    t = _token(c, "/agenda")
    manana = (date.today() + timedelta(days=1)).isoformat()
    r = c.post("/agenda/anotacion", data={"_token": t, "titulo": "Reunión con el cliente", "fecha": manana,
                                          "hora_inicio": "10:00", "expediente_id": id_e, "clase": "reunion",
                                          "vuelta": f"http://127.0.0.1/expedientes/{id_e}"})
    assert r.status_code == 302 and r.headers["Location"].endswith(f"/expedientes/{id_e}")
    fila = con.execute("SELECT * FROM agenda_eventos WHERE titulo = 'Reunión con el cliente'").fetchone()
    assert fila["expediente_id"] == id_e and fila["usuario_id"] == "david"
    assert "Reunión con el cliente" in c.get(f"/expedientes/{id_e}").get_data(as_text=True)
    assert "Reunión con el cliente" in c.get("/").get_data(as_text=True)          # Hoy y próximos 7 días
    for vista in ("mes", "semana", "lista", "dia"):
        assert "Reunión con el cliente" in c.get(f"/agenda?vista={vista}&fecha={manana}").get_data(as_text=True)
    # error: conserva lo escrito y no guarda
    r = c.post("/agenda/anotacion", data={"_token": t, "titulo": "", "fecha": manana},
               headers={"Referer": "http://127.0.0.1/agenda/anotacion/nueva"})
    assert r.status_code == 302 and con.execute("SELECT count(*) FROM agenda_eventos WHERE titulo = ''"
                                                ).fetchone()[0] == 0


def test_acciones_sobre_una_anotacion(web, entrar):
    app, con, _ = web
    c = entrar(app)
    t = _token(c, "/agenda")
    c.post("/agenda/anotacion", data={"_token": t, "titulo": "Semanal", "fecha": "2026-05-04", "repeticion": "semanal",
                                      "expediente_id": _exp(con)})
    id_a = con.execute("SELECT id FROM agenda_eventos WHERE titulo = 'Semanal'").fetchone()[0]
    assert "Solo la del 11/05/2026" in c.get(f"/agenda/anotacion/{id_a}?ocurrencia=2026-05-11").get_data(as_text=True)
    c.post(f"/agenda/anotacion/{id_a}", data={"_token": t, "accion": "anular_una_vez", "ocurrencia": "2026-05-11"})
    assert con.execute("SELECT anulada FROM agenda_excepciones").fetchone()[0] == 1
    c.post(f"/agenda/anotacion/{id_a}", data={"_token": t, "accion": "hecha", "pasar_al_bloc": "1"})
    assert con.execute("SELECT estado FROM agenda_eventos WHERE id = ?", (id_a,)).fetchone()[0] == "hecha"
    assert con.execute("SELECT count(*) FROM notas_expediente WHERE texto = 'Semanal'").fetchone()[0] == 1
    c.post(f"/agenda/anotacion/{id_a}", data={"_token": t, "accion": "anular"})
    assert con.execute("SELECT estado FROM agenda_eventos WHERE id = ?", (id_a,)).fetchone()[0] == "anulada"


def test_filtros_se_recuerdan_por_usuario(web, entrar):
    app, con, _ = web
    c = entrar(app)
    r = c.post("/agenda/filtros", data={"_token": _token(c, "/agenda"), "clases": ["entrega", "hito"], "vista": "lista",
                                        "solo_mio": "1"})
    assert r.status_code == 302
    pref = agenda.preferencias(con, "david")
    assert pref["clases"] == ["entrega", "hito"] and pref["solo_mio"] and pref["vista"] == "lista"
    assert "Filtros (activos)" in c.get("/agenda").get_data(as_text=True)


def test_cambiar_la_entrega_desde_la_agenda_queda_en_el_historial(web, entrar):
    app, con, _ = web
    c = entrar(app)
    id_e = _exp(con)
    r = c.post("/agenda/fecha", data={"_token": _token(c, "/agenda"), "origen": "entrega", "origen_id": id_e,
                                      "fecha": "2026-12-15"})
    assert r.status_code == 302
    assert con.execute("SELECT fecha_entrega FROM expedientes WHERE id = ?", (id_e,)).fetchone()[0] == "2026-12-15"
    fila = con.execute("SELECT usuario FROM sync_historial WHERE tabla = 'expedientes' AND despues LIKE '%2026-12-15%'"
                       " ORDER BY rowid DESC").fetchone()
    assert fila["usuario"] == "david"
    ev = [ev for ev in agenda.eventos(con, date(2026, 12, 1), date(2026, 12, 31), "david") if ev.origen == "entrega"]
    assert [e.fecha for e in ev if e.origen_id == id_e] == ["2026-12-15"]       # la agenda lo lee del expediente


def test_cambiar_fechas_exige_el_permiso_del_origen(estudio):
    con, e1 = estudio["con"], estudio["e1"]
    from test_agenda_fuentes import hito

    hito(con, e1, "Básico", 1000, "2026-05-12")
    ana = agenda.contexto(con, "ana", HOY)              # expedientes en edición, sin honorarios
    agenda_cambios.cambiar_fecha(con, ana, "visita_encargo", e1, "2026-05-20")
    assert con.execute("SELECT fecha_visita FROM expedientes WHERE id = ?", (e1,)).fetchone()[0] == "2026-05-20"
    with pytest.raises(DatoInvalido):
        agenda_cambios.cambiar_fecha(con, ana, "hito", "h1", "2026-06-01")
    agenda_cambios.cambiar_fecha(con, agenda.contexto(con, "david", HOY), "hito", "h1", "2026-06-01")
    assert con.execute("SELECT fecha_prevista FROM hitos_facturacion").fetchone()[0] == "2026-06-01"
    with pytest.raises(DatoInvalido):          # el colaborador solo consulta expedientes
        agenda_cambios.cambiar_fecha(con, agenda.contexto(con, "colab", HOY), "entrega", e1, "2026-06-01")
    with pytest.raises(DatoInvalido):          # y no ve E26_002
        agenda_cambios.cambiar_fecha(con, agenda.contexto(con, "david", HOY), "festivo", "x", "2026-06-01")


def test_ausencias_propias_y_aviso_de_retraso(estudio):
    con, e1 = estudio["con"], estudio["e1"]
    hoy = date.today()
    lunes = hoy - timedelta(days=hoy.weekday())
    entrega = lunes + timedelta(days=11)          # viernes de la semana que viene
    exp.cambiar_planificacion(con, e1, responsable_id=estudio["ana"], horas_faltan="70",
                              fecha_entrega=entrega.isoformat())
    ana = agenda.contexto(con, "ana")
    with pytest.raises(DatoInvalido):
        agenda_cambios.apuntar_ausencia(con, ana, estudio["david"], "2026-08-03", "2026-08-07", "vacaciones")
    siguiente = lunes + timedelta(days=7)
    avisos = agenda_cambios.apuntar_ausencia(con, ana, estudio["ana"], siguiente.isoformat(),
                                             (siguiente + timedelta(days=4)).isoformat(), "vacaciones")
    assert avisos and avisos[0].startswith("Con estas fechas, la entrega de E26_001 queda con")
    id_a = con.execute("SELECT id FROM ausencias").fetchone()[0]
    # el colaborador no cambia las de otros; el socio sí
    with pytest.raises(DatoInvalido):
        agenda_cambios.cambiar_fecha(con, agenda.contexto(con, "colab"), "ausencia", id_a, "2026-09-01")
    agenda_cambios.cambiar_fecha(con, agenda.contexto(con, "david"), "ausencia", id_a, "2026-09-01",
                                 fecha_fin="2026-09-04")
    assert tuple(con.execute("SELECT desde, hasta FROM ausencias").fetchone()) == ("2026-09-01", "2026-09-04")
    agenda_cambios.cambiar_fecha(con, ana, "ausencia", id_a, "", quitar=True)
    assert con.execute("SELECT count(*) FROM ausencias").fetchone()[0] == 0


def test_avisos_de_inicio(estudio):
    con, e1 = estudio["con"], estudio["e1"]
    anotar(con, "Atrasada", "2026-05-01", participantes=[estudio["david"]])
    anotar(con, "Hoy", "2026-05-04", participantes=[estudio["david"]])
    id_p = anotar(con, "Con aviso", "2026-05-08", participantes=[estudio["david"]])
    con.execute("UPDATE agenda_eventos SET aviso_dias = 5 WHERE id = ?", (id_p,))
    exp.cambiar_planificacion(con, e1, responsable_id=estudio["ana"], fecha_entrega="2026-05-14")
    personas.anadir_ausencia(con, estudio["ana"], "2026-05-11", "2026-05-11", "baja")
    a = agenda.avisos(con, HOY, "david")
    assert [ev.titulo for ev in a.hoy] == ["Hoy"]
    assert [ev.titulo for ev in a.atrasados if ev.origen == "anotacion"] == ["Atrasada"]
    assert "Presentar 303 del 1T de 2026" in [ev.titulo for ev in a.atrasados]       # sin presentar
    assert [ev.titulo for ev in a.previos] == ["Con aviso"]
    assert a.textos == ["La entrega de E26_001 (14/05/2026) cae en una semana en que Ana está ausente."]


# --- Archivo de calendario ---------------------------------------------------------------------------

def _leer_ics(texto):
    """Analizador sencillo: deshace el plegado y devuelve la lista de eventos como diccionarios."""
    assert texto.startswith("BEGIN:VCALENDAR\r\n") and texto.endswith("END:VCALENDAR\r\n")
    lineas = []
    for linea in texto.split("\r\n"):
        if linea.startswith(" "):
            lineas[-1] += linea[1:]
        elif linea:
            lineas.append(linea)
    eventos, actual = [], None
    for linea in lineas:
        assert len(linea.encode("utf-8")) > 0
        if linea == "BEGIN:VEVENT":
            actual = {}
        elif linea == "END:VEVENT":
            eventos.append(actual)
            actual = None
        elif actual is not None:
            clave, _, valor = linea.partition(":")
            actual[clave] = valor
    return eventos


def test_ics_se_vuelve_a_leer_igual(estudio, tmp_path):
    con, e1 = estudio["con"], estudio["e1"]
    anotar(con, "Reunión, con coma; y punto y coma", "2026-05-06", hora="10:00")
    con.execute("UPDATE agenda_eventos SET hora_fin = '11:30', lugar = 'Estudio' WHERE titulo LIKE 'Reunión%'")
    anotar(con, "Curso de tres días " + "muy largo " * 10, "2026-05-11", fecha_fin="2026-05-13", clase="formacion")
    anotar(con, "Semanal", "2026-05-04", repeticion="semanal", repite_hasta="2026-05-18")
    exp.cambiar_planificacion(con, e1, fecha_entrega="2026-05-29")
    lista = agenda.eventos(con, *MAYO, "david", hoy=HOY)
    destino = tmp_path / "exportaciones" / "agenda.ics"
    n = agenda_ics.exportar(con, "david", *MAYO, destino)
    texto = destino.read_bytes().decode("utf-8")
    assert all(len(l.encode("utf-8")) <= 75 for l in texto.split("\r\n"))
    eventos = _leer_ics(texto)
    assert n == len(lista) == len(eventos) == 6
    por_titulo = {e["SUMMARY"]: e for e in eventos}
    r = por_titulo["Reunión\\, con coma\\; y punto y coma"]
    assert (r["DTSTART"], r["DTEND"], r["LOCATION"]) == ("20260506T100000", "20260506T113000", "Estudio")
    curso = next(e for t, e in por_titulo.items() if t.startswith("Curso"))
    assert (curso["DTSTART;VALUE=DATE"], curso["DTEND;VALUE=DATE"]) == ("20260511", "20260514")
    uids = [e["UID"] for e in eventos]
    assert len(set(uids)) == len(uids)
    # identificadores estables: mover la entrega no cambia su UID
    exp.cambiar_planificacion(con, e1, fecha_entrega="2026-05-28")
    agenda_ics.exportar(con, "david", *MAYO, destino)
    assert set(e["UID"] for e in _leer_ics(destino.read_bytes().decode("utf-8"))) == set(uids)


def test_exportar_desde_la_pantalla(web, entrar):
    app, con, tmp_path = web
    c = entrar(app)
    assert "sin el cifrado de CerenGEST" in c.get("/agenda?vista=lista").get_data(as_text=True)
    r = c.post("/agenda/exportar", data={"_token": _token(c, "/agenda"), "desde": "2026-01-01", "hasta": "2026-12-31"})
    assert r.status_code == 302
    archivos = list((tmp_path / "exportaciones").glob("agenda_david_*.ics"))
    assert len(archivos) == 1 and archivos[0].read_text(encoding="utf-8").startswith("BEGIN:VCALENDAR")


# --- Permisos ----------------------------------------------------------------------------------------

def test_colaborador_en_la_web(web, entrar):
    app, con, _ = web
    us.crear(con, "colab", "Colab", "colaborador")
    e1, e2 = _exp(con, "E26_001"), _exp(con, "E26_002")
    us.asignar_expediente(con, "colab", e1)
    exp.cambiar_planificacion(con, e2, fecha_entrega=date.today().isoformat())
    c = como(app, entrar, "colab")
    html = c.get(f"/agenda?vista=lista&desde={date.today().isoformat()}").get_data(as_text=True)
    assert "E26_002" not in html
    assert c.get(f"/agenda/anotacion/nueva?expediente={e2}").status_code == 404
    t = _token(c, "/agenda")
    assert c.post("/agenda/anotacion", data={"_token": t, "titulo": "x", "fecha": "2026-05-04"}).status_code == 403
    assert c.get("/contabilidad/modelos/calendario/2026").status_code == 403
    # la anotación privada de otro, ni por su dirección
    anotar(con, "Privada", "2026-05-04", visibilidad="privado", expediente=e1)
    assert c.get("/agenda/anotacion/a-Privada").status_code == 404


def test_calendario_de_impuestos_en_la_web(web, entrar):
    app, con, _ = web
    c = entrar(app)
    html = c.get("/contabilidad/modelos/calendario/2026").get_data(as_text=True)
    assert "calendario de partida" in html
    filas = re.findall(r'name="modelo" value="(\d+)"', html)
    periodos = re.findall(r'name="periodo" value="(\w+)"', html)
    fechas = re.findall(r'name="fecha" value="([\d-]+)"', html)
    domiciliar = re.findall(r'name="domiciliacion" value="([\d-]*)"', html)
    quitar = ["1" if m == "347" else "0" for m in filas]
    c.post("/contabilidad/modelos/calendario/2026", data={"_token": _token(c, "/agenda"), "modelo": filas,
                                                          "periodo": periodos, "fecha": fechas,
                                                          "domiciliacion": domiciliar, "quitar_flag": quitar})
    guardadas = {m for (m,) in con.execute("SELECT modelo FROM agenda_calendario_fiscal WHERE anio = 2026")}
    assert "347" not in guardadas and "303" in guardadas
    assert con.execute("SELECT domiciliacion FROM agenda_calendario_fiscal WHERE anio = 2026 AND modelo = '303'"
                       " AND periodo = '2T'").fetchone()[0] == "2026-07-15"
