"""Diario de obra (P9, tarea 4): datos de la obra, entradas que no se cambian ni se borran, libro de órdenes."""

import io
import re

from datetime import date

import pytest

from cerengest import expedientes as exp
from cerengest import obra
from cerengest.terceros import DatoInvalido

H = {"Host": "127.0.0.1"}
PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 20


@pytest.fixture
def base(con, tmp_path):
    e = exp.crear_expediente(con, "E26_060", "Dirección de obra de vivienda", categoria="EDIFICACION",
                             estado="encargo")
    return con, e, tmp_path / "1_ACTIVIDAD"


def test_datos_de_la_obra(base):
    con, e, _ = base
    obra.guardar_datos(con, e, fecha_inicio="2026-09-01", fecha_fin_prevista="2027-06-30",
                       contratista="Construcciones Inventadas", importe_contrata_cent=25000000, control_economico=True)
    d = obra.datos(con, e)
    assert (d["contratista"], d["importe_contrata_cent"], d["control_economico"], d["estado"]) == (
        "Construcciones Inventadas", 25000000, 1, "en_curso")
    with pytest.raises(DatoInvalido) as ex:
        obra.guardar_datos(con, e, fecha_inicio="2026-09-01", fecha_fin_prevista="2026-08-01")
    assert ex.value.campo == "fecha_fin_prevista"


def test_anotar_con_fotos_y_libro(base):
    con, e, carpeta = base
    id_v = obra.anotar(con, e, clase="visita", texto="Replanteo con el constructor", fecha="2026-09-02",
                       asistentes="Constructor, promotor", proxima_visita="2026-09-09",
                       adjuntos=[("IMG_1.jpg", PNG), ("nota.m4a", b"audio")], carpeta_expedientes=carpeta)
    obra.anotar(con, e, clase="orden", texto="Ejecutar zapatas según plano E-02", fecha="2026-09-02")
    obra.anotar(con, e, clase="asistencia", texto="Asistencia a la recepción del hormigón", fecha="2026-09-05")
    dia = carpeta / "E26_060" / "05_OBRA" / "Diario" / "2026-09-02"
    assert sorted(p.name for p in dia.iterdir()) == ["20260902_E26_060_visita_01.jpg", "20260902_E26_060_visita_02.m4a"]
    entradas = obra.diario(con, e)
    assert entradas[0]["clase"] == "asistencia"                  # lo más reciente primero
    (v,) = [x for x in entradas if x["id"] == id_v]
    assert [a["clase"] for a in v["adjuntos"]] == ["foto", "audio"]
    assert obra.ruta_adjunto(con, v["adjuntos"][0]["id"], carpeta) == dia / "20260902_E26_060_visita_01.jpg"
    assert [(o["numero"], o["clase"]) for o in obra.libro(con, e)] == [(1, "orden"), (2, "asistencia")]
    assert [x["clase"] for x in obra.diario(con, e, "orden")] == ["orden"]
    assert obra.ultima_visita(con, e)["id"] == id_v


def test_no_se_cambia_ni_se_borra(base):
    con, e, carpeta = base
    id_d = obra.anotar(con, e, clase="orden", texto="Orden uno", adjuntos=[("a.jpg", PNG)], carpeta_expedientes=carpeta)
    for sql in ("UPDATE obra_diario SET texto = 'otro' WHERE id = ?", "DELETE FROM obra_diario WHERE id = ?"):
        with pytest.raises(Exception, match="diario de obra"):
            con.execute(sql, (id_d,))
    with pytest.raises(Exception, match="adjuntos del diario"):
        con.execute("DELETE FROM obra_adjuntos WHERE entrada_id = ?", (id_d,))
    # Se corrige con otra entrada que cita a la anterior.
    id_c = obra.anotar(con, e, clase="orden", texto="Corrige: orden dos", corrige_a=id_d)
    entradas = {x["id"]: x for x in obra.diario(con, e)}
    assert entradas[id_d]["corregida"] and entradas[id_c]["corrige_a"] == id_d
    otro = exp.crear_expediente(con, "E26_061", "Otra")
    with pytest.raises(DatoInvalido, match="no es de esta obra"):
        obra.anotar(con, otro, clase="nota", texto="x", corrige_a=id_d)


def test_errores_y_nada_a_medias(base):
    con, e, carpeta = base
    with pytest.raises(DatoInvalido) as ex:
        obra.anotar(con, e, clase="orden", texto=" ")
    assert ex.value.campo == "texto"
    with pytest.raises(DatoInvalido):
        obra.anotar(con, e, clase="otra", texto="x")
    with pytest.raises(DatoInvalido, match="solo fotos"):
        obra.anotar(con, e, clase="nota", texto="x", adjuntos=[("a.jpg", PNG), ("b.exe", b"MZ")],
                    carpeta_expedientes=carpeta)
    with pytest.raises(DatoInvalido, match="carpeta de expedientes"):
        obra.anotar(con, e, clase="nota", texto="x", adjuntos=[("a.jpg", PNG)])
    assert not obra.diario(con, e)


def test_visitas_en_la_agenda(base):
    from cerengest import agenda
    from cerengest import usuarios as us

    con, e, _ = base
    us.asegurar_primero(con)
    socio = con.execute("SELECT id FROM usuarios LIMIT 1").fetchone()[0]
    obra.anotar(con, e, clase="visita", texto="Visita", fecha="2026-09-02", proxima_visita="2026-09-09")
    evs = agenda.eventos(con, date(2026, 9, 1), date(2026, 9, 30), socio, hoy=date(2026, 9, 3))
    assert [(x.fecha, x.origen) for x in evs if x.origen.startswith("visita_obra")] == [
        ("2026-09-02", "visita_obra"), ("2026-09-09", "visita_obra_prevista")]
    obra.anotar(con, e, clase="visita", texto="Visita hecha", fecha="2026-09-10")
    evs = agenda.eventos(con, date(2026, 9, 1), date(2026, 9, 30), socio, hoy=date(2026, 9, 11))
    assert not [x for x in evs if x.origen == "visita_obra_prevista"]


def test_la_sincronizacion_trata_el_diario_como_de_solo_anadir():
    from cerengest import sincronizacion

    assert {"obra_diario", "obra_adjuntos"} <= sincronizacion.TABLAS_SOLO_ANADIR


def test_migracion_m59(tmp_path, monkeypatch):
    from cerengest import entidad, esquema

    monkeypatch.setattr(esquema, "VERSION_ACTUAL", 58)
    con, _ = entidad.crear_entidad(tmp_path, "m59", "M59", "comunidad_bienes")
    monkeypatch.setattr(esquema, "VERSION_ACTUAL", len(esquema.MIGRACIONES))
    esquema.migrar(con)
    assert con.execute("SELECT count(*) FROM obra_diario").fetchone()[0] == 0
    con.close()


def _token(html):
    return re.search(r'name="_token" value="([^"]+)"', html).group(1)


def test_pantallas(tmp_path, copia_demo, entrar):
    from cerengest.web import crear_app

    con, rec = copia_demo(tmp_path / "e")
    carpeta = tmp_path / "1_ACTIVIDAD"
    carpeta.mkdir()
    c = entrar(crear_app(con, rec, carpeta_documentos=carpeta))
    e = con.execute("SELECT id, codigo FROM expedientes WHERE estado = 'encargo' LIMIT 1").fetchone()
    html = c.get(f"/encargos/{e['id']}/diario", headers=H).get_data(as_text=True)
    assert "Datos de la obra" in html and "Nada anotado" in html
    t = _token(html)
    c.post(f"/encargos/{e['id']}/obra", data={"_token": t, "estado": "en_curso", "fecha_inicio": "2026-09-01",
                                             "contratista": "Constructora", "importe_contrata": "250.000,00",
                                             "control_economico": "1"}, headers=H)
    assert obra.datos(con, e["id"])["importe_contrata_cent"] == 25000000
    r = c.post(f"/encargos/{e['id']}/diario", data={"_token": t, "clase": "orden", "texto": "Orden de prueba",
                                                    "fecha": "2026-09-03",
                                                    "adjuntos": (io.BytesIO(PNG), "foto.png")},
               headers=H, content_type="multipart/form-data")
    assert r.status_code == 302
    (d,) = obra.diario(con, e["id"])
    r = c.get(f"/encargos/adjunto/{d['adjuntos'][0]['id']}", headers=H)
    assert r.status_code == 200 and r.data == PNG and r.headers["Content-Security-Policy"] == "sandbox"
    html = c.get(f"/encargos/{e['id']}/libro", headers=H).get_data(as_text=True)
    assert "Orden de prueba" in html and "Libro de órdenes" in html
    html = c.get("/encargos/obras", headers=H).get_data(as_text=True)
    assert e["codigo"] in html
    html = c.get(f"/expedientes/{e['id']}?bloque=seguimiento", headers=H).get_data(as_text=True)
    assert "Orden de prueba" in html

