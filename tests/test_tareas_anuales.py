"""P16: tareas de cada enero («Configuración → Tareas del año»)."""

from datetime import date

import pytest

from cerengest import agenda, bd
from cerengest import tareas_anuales as tareas
from cerengest import usuarios as us
from cerengest.terceros import DatoInvalido
from cerengest.web import crear_app
from test_permisos import _token, como


def test_la_lista_del_anio_aparece_el_1_de_enero_sin_marcar_y_sin_escribir_nada(con):
    antes = con.total_changes
    uno_de_enero = date(2027, 1, 1)
    lista = tareas.lista(con, 2027, uno_de_enero)
    assert len(lista) == len(tareas.TAREAS) >= 10 and not any(t["hecha"] for t in lista)
    assert tareas.pendientes(con, hoy=uno_de_enero) == len(tareas.TAREAS)
    assert "Tareas de 2027" in tareas.aviso(con, uno_de_enero) and f"de {len(tareas.TAREAS)} por hacer" in tareas.aviso(con, uno_de_enero)
    assert con.total_changes == antes                                   # nada escrito: la lista es del programa
    assert con.execute("SELECT count(*) FROM tareas_anuales").fetchone()[0] == 0
    # Las series de la AEAT llevan el año: F27_ y R27_.
    assert "series de facturas de 2027 (F27_ y R27_)" in lista[0]["titulo"]
    # El día antes, 2027 aún no tiene lista (y el aviso es el de 2026).
    with pytest.raises(DatoInvalido, match="1 de enero"):
        tareas.lista(con, 2027, date(2026, 12, 31))
    assert tareas.anios(date(2026, 12, 31)) == [2026] and tareas.anios(uno_de_enero) == [2027, 2026]
    assert "Tareas de 2026" in tareas.aviso(con, date(2026, 12, 31))


def test_marcar_desmarcar_y_quien(con):
    hoy = date(2027, 1, 10)
    bd.usuario_actual.set("david")
    tareas.marcar(con, 2027, "precios", True, " factor 1,03 ", hoy)
    t = next(x for x in tareas.lista(con, 2027, hoy) if x["codigo"] == "precios")
    assert t["hecha"] and t["nota"] == "factor 1,03" and t["quien"] == "david" and t["cuando"]
    assert tareas.pendientes(con, 2027, hoy) == len(tareas.TAREAS) - 1
    assert tareas.pendientes(con, 2026, hoy) == len(tareas.TAREAS)       # cada año, su lista
    tareas.marcar(con, 2027, "precios", True, "factor 1,04", hoy)        # otra vez: no se duplica
    assert con.execute("SELECT count(*) FROM tareas_anuales").fetchone()[0] == 1
    fila = con.execute("SELECT id, nota FROM tareas_anuales").fetchone()
    assert fila["id"] == bd.id_fijo("tarea_anual", 2027, "precios") and fila["nota"] == "factor 1,04"
    tareas.marcar(con, 2027, "precios", False, "", hoy)
    assert tareas.pendientes(con, 2027, hoy) == len(tareas.TAREAS)

    with pytest.raises(DatoInvalido, match="no está en la lista"):
        tareas.marcar(con, 2027, "inventada", True, "", hoy)
    with pytest.raises(DatoInvalido, match="1 de enero"):
        tareas.marcar(con, 2028, "precios", True, "", hoy)
    with pytest.raises(DatoInvalido, match="demasiado larga"):
        tareas.marcar(con, 2027, "precios", True, "x" * 501, hoy)


def test_el_aviso_se_va_cuando_no_queda_nada(con):
    hoy = date(2027, 2, 1)
    for t in tareas.TAREAS[:-1]:
        tareas.marcar(con, 2027, t.codigo, True, "", hoy)
    assert "queda 1 de" in tareas.aviso(con, hoy)
    tareas.marcar(con, 2027, tareas.TAREAS[-1].codigo, True, "", hoy)
    assert tareas.aviso(con, hoy) is None and tareas.pendientes(con, 2027, hoy) == 0


def test_los_codigos_no_se_repiten_y_los_enlaces_existen(con):
    assert len({t.codigo for t in tareas.TAREAS}) == len(tareas.TAREAS)
    app = crear_app(con)
    rutas = {r.endpoint for r in app.url_map.iter_rules()}
    assert {endpoint for t in tareas.TAREAS for endpoint, _ in t.donde} <= rutas


def test_migracion_m64_y_compartimento(tmp_path, monkeypatch):
    from cerengest import entidad, esquema
    from cerengest import sincronizacion as sync
    from cerengest import sync_mapa as mapa
    from cerengest import terceros as ter

    monkeypatch.setattr(esquema, "VERSION_ACTUAL", 63)
    con, _ = entidad.crear_entidad(tmp_path, "m64", "M64", "comunidad_bienes")
    ter.crear_tercero(con, codigo="C_001", nombre="Ana Ruiz")
    assert not con.execute("SELECT 1 FROM sqlite_master WHERE name = 'tareas_anuales'").fetchone()
    monkeypatch.setattr(esquema, "VERSION_ACTUAL", len(esquema.MIGRACIONES))
    assert esquema.migrar(con) >= 64
    assert con.execute("SELECT count(*) FROM tareas_anuales").fetchone()[0] == 0
    assert con.execute("SELECT count(*) FROM terceros").fetchone()[0] == 1          # lo que había sigue
    assert "tareas_anuales" in sync.tablas_sincronizadas(con)
    assert mapa.sitio("tareas_anuales").modulo == "configuracion"
    con.close()


def test_dos_equipos_que_marcan_la_misma_tarea_no_la_duplican(tmp_path):
    from test_sincronizacion import sinc
    from cerengest import entidad
    from cerengest import sincronizacion as sync
    from conftest import equipo_nuevo

    dropbox = tmp_path / "Dropbox"
    dropbox.mkdir()
    a, recuperacion = entidad.crear_entidad(tmp_path / "pcA", "ceren", "CEREN", "comunidad_bienes")
    sync.vincular(a, dropbox, "david", nombre_dispositivo="PC estudio")
    sinc(a)
    equipo_nuevo()
    b = entidad.unirse_a_entidad(tmp_path / "pcB", dropbox, "ceren", recuperacion, "miguel", "Portátil")
    hoy = date.today()
    tareas.marcar(a, hoy.year, "visado", True, "desde el PC")
    tareas.marcar(b, hoy.year, "visado", True, "desde el portátil")
    sinc(a); sinc(b); sinc(a)
    for con in (a, b):
        assert con.execute("SELECT count(*) FROM tareas_anuales").fetchone()[0] == 1
    assert a.execute("SELECT nota FROM tareas_anuales").fetchone()[0] == b.execute("SELECT nota FROM tareas_anuales").fetchone()[0]
    a.close()
    b.close()


def test_agenda_el_1_de_enero(con):
    hoy = date(2027, 1, 5)
    us.crear(con, "david", "David", "socio")
    us.crear(con, "ana", "Ana", "empleado")
    del_anio = [e for e in agenda.eventos(con, date(2027, 1, 1), date(2027, 12, 31), "david", hoy=hoy)
                if e.origen == "tareas_anio"]
    # quien no tiene Configuración no la ve en su agenda
    assert not [e for e in agenda.eventos(con, date(2027, 1, 1), date(2027, 12, 31), "ana", hoy=hoy)
                if e.origen == "tareas_anio"]
    assert [(e.fecha, e.titulo, e.estado) for e in del_anio] == [("2027-01-01", "Tareas de enero de 2027", "pendiente")]
    assert del_anio[0].destino == ("tareas_anio_pantalla", {"anio": 2027}) and "Quedan" in del_anio[0].detalle
    for t in tareas.TAREAS:
        tareas.marcar(con, 2027, t.codigo, True, "", hoy)
    hecho = [e for e in agenda.eventos(con, date(2027, 1, 1), date(2027, 1, 31), "david", hoy=hoy) if e.origen == "tareas_anio"]
    assert hecho[0].estado == "hecha" and hecho[0].detalle == "Todas hechas."
    # El año que viene ya se ve venir (sin enlace: su lista aún no existe); más allá, no.
    futuros = [e for e in agenda.eventos(con, date(2028, 1, 1), date(2029, 12, 31), "david", hoy=hoy) if e.origen == "tareas_anio"]
    assert [(e.fecha, e.destino) for e in futuros] == [("2028-01-01", None)]


@pytest.fixture
def web(tmp_path, copia_demo, entrar):
    con, _ = copia_demo(tmp_path / "datos")
    app = crear_app(con)
    yield app, con, entrar
    con.close()


def test_pantalla_inicio_y_marcar_desde_la_web(web):
    app, con, entrar = web
    c = como(app, entrar, "david")
    anio = date.today().year
    inicio = c.get("/").get_data(as_text=True)
    assert f"Tareas de {anio}: quedan {len(tareas.TAREAS)}" in inicio and "/tareas-del-anio" in inicio
    html = c.get("/tareas-del-anio").get_data(as_text=True)
    assert f"Tareas de {anio}" in html and "Marcar como hecha" in html and f"Quedan {len(tareas.TAREAS)} de" in html
    assert "Tareas del año" in html                                       # en el menú de Configuración
    r = c.post(f"/tareas-del-anio/{anio}/series_aeat", data={"_token": _token(c, "/tareas-del-anio"), "accion": "hecha",
                                                             "nota": "creadas el día 2"})
    assert r.status_code == 302
    html = c.get("/tareas-del-anio").get_data(as_text=True)
    assert "creadas el día 2" in html and "Volver a dejarla pendiente" in html and "Hecha por David" in html
    assert f"quedan {len(tareas.TAREAS) - 1}" in c.get("/").get_data(as_text=True)
    # queda en la actividad (historial), con quién
    assert con.execute("SELECT usuario FROM sync_historial WHERE tabla = 'tareas_anuales'").fetchone()[0] == "david"
    c.post(f"/tareas-del-anio/{anio}/series_aeat", data={"_token": _token(c, "/tareas-del-anio"), "accion": "pendiente"})
    assert tareas.pendientes(con) == len(tareas.TAREAS)
    assert c.get("/tareas-del-anio?anio=1999").status_code == 404
    assert c.get(f"/tareas-del-anio?anio={anio + 1}").status_code == 404   # la del año que viene, el 1 de enero
    r = c.post(f"/tareas-del-anio/{anio}/no_existe", data={"_token": _token(c, "/tareas-del-anio"), "accion": "hecha"},
               follow_redirects=True)
    assert "no está en la lista" in r.get_data(as_text=True)


def test_solo_los_socios(web):
    app, con, entrar = web
    us.crear(con, "ana", "Ana", "empleado")
    assert not us.es_socio(con, "ana")
    c = como(app, entrar, "ana")
    assert "Tareas de" not in c.get("/").get_data(as_text=True)           # ni el aviso de Inicio
    assert c.get("/tareas-del-anio").status_code == 403
    anio = date.today().year
    c2 = como(app, entrar, "david")
    t = _token(c2, "/tareas-del-anio")
    assert c.post(f"/tareas-del-anio/{anio}/precios", data={"_token": t, "accion": "hecha"}).status_code == 403
    assert tareas.pendientes(con) == len(tareas.TAREAS)
