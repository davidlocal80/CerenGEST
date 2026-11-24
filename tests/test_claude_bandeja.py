"""P22, tarea 5: la bandeja de propuestas de Claude. Confirmar apunta lo mismo que la pantalla de siempre."""

from __future__ import annotations

import json
from datetime import date, timedelta

import pytest

from cerengest import claude_entrada as ce
from cerengest import claude_bandeja as cb
from cerengest import historial, horas, notas, obra
from cerengest import usuarios as us
from cerengest.bd import ahora, nuevo_id, trabajando_como, transaccion
from cerengest.terceros import DatoInvalido
from test_claude_entrada import (VISITA, _cuentas, _id, _llamar, _propuestas, encendida,  # noqa: F401 (fixtures)
                                 estudio)
from test_permisos import _token, como

PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 20


def _fila(con, tabla, id_fila, *sin):
    """La fila sin lo que cambia de una vez a otra (su id y el momento en que se creó)."""
    fila = dict(con.execute(f"SELECT * FROM {tabla} WHERE id = ?", (id_fila,)).fetchone())
    return {k: v for k, v in fila.items() if k not in ("id", "creado", "modificado", *sin)}


def _proponer(app, herramienta, argumentos) -> str:
    con = app.config["CON_DE_PRUEBA"]
    assert _llamar(app, herramienta, argumentos).status_code == 200
    return _propuestas(con)[-1]["id"]


@pytest.fixture
def bandeja(encendida):
    app, con = encendida
    app.config["CON_DE_PRUEBA"] = con
    return app, con


# --- Confirmar deja exactamente el mismo apunte que su pantalla ------------------------------------------------------------

def test_confirmar_una_visita_deja_lo_mismo_que_el_diario_y_el_rastro_en_el_historial(bandeja, entrar):
    """Criterio de aceptación: mismo apunte que en su pantalla, y en el historial quién la pidió, que la preparó
    Claude y quién la confirmó."""
    app, con = bandeja
    us.crear(con, "miguel", "Miguel", "socio")
    id_p = _proponer(app, "proponer_entrada_diario_obra", VISITA)              # la pide david (encendió la entrada)
    e1 = _id(con, "E26_001")
    c = como(app, entrar, "miguel")                                             # y la confirma el otro socio
    html = c.get(f"/claude/{id_p}").get_data(as_text=True)
    assert "Esto es lo que se va a apuntar" in html and "Se ha hormigonado el forjado de planta primera." in html
    assert "Pedida por David" in html and "preparada por Claude" in html and "No está apuntada" in html
    assert "apunta la visita del viernes a la obra de Ogíjares" in html
    r = c.post(f"/claude/{id_p}/confirmar", data={"_token": _token(c, f"/claude/{id_p}")})
    assert r.status_code == 302 and r.headers["Location"].endswith("/claude")
    (p,) = _propuestas(con)
    assert (p["estado"], p["resuelto_por"], p["tabla_creada"], p["apuntado"]) == ("confirmada", "miguel", "obra_diario", None)
    # El mismo apunte que hace la pantalla del diario con esos datos.
    with_pantalla = c.post(f"/encargos/{e1}/diario", data={
        "_token": _token(c, f"/encargos/{e1}/diario"), "clase": "visita", "fecha": "2026-11-20",
        "texto": "Se ha hormigonado el forjado de planta primera.", "asistentes": "David y el encargado"})
    assert with_pantalla.status_code == 302
    de_claude, de_pantalla = (_fila(con, "obra_diario", f["id"]) for f in con.execute(
        "SELECT id FROM obra_diario WHERE expediente_id = ? AND fecha = '2026-11-20' ORDER BY creado", (e1,)))
    assert de_claude == de_pantalla and de_claude["usuario_id"] == "miguel" and de_claude["clase"] == "visita"
    assert con.execute("SELECT id FROM obra_diario WHERE id = ?", (p["id_creado"],)).fetchone()
    # El rastro: alta a nombre de quien la pidió, con «Claude» y lo que proponía; cambio a nombre de quien confirmó.
    cambio, alta = historial.de_fila(con, "claude_propuestas", id_p)
    assert (alta.op, alta.usuario) == ("alta", "david")
    campos = {c: d for c, _, d in alta.campos}
    assert campos["preparado_por"] == "Claude" and campos["pedido_por"] == "david" and campos["estado"] == "pendiente"
    assert json.loads(campos["datos"])["texto"] == "Se ha hormigonado el forjado de planta primera."
    assert (cambio.op, cambio.usuario) == ("cambio", "miguel")
    cambios = {c: (a, d) for c, a, d in cambio.campos}
    assert cambios["estado"] == ("pendiente", "confirmada") and cambios["resuelto_por"] == (None, "miguel")
    assert cambios["id_creado"] == (None, p["id_creado"])
    (apunte,) = historial.de_fila(con, "obra_diario", p["id_creado"])
    assert (apunte.op, apunte.usuario) == ("alta", "miguel")
    # Y en la bandeja pasa a «Confirmadas», con el enlace a lo apuntado.
    assert "No hay propuestas esperando." in c.get("/claude").get_data(as_text=True)
    assert "Entrada del diario de obra" in c.get("/claude?estado=confirmada").get_data(as_text=True)
    html = c.get(f"/claude/{id_p}").get_data(as_text=True)
    assert "Confirmada" in html and f"/encargos/{e1}/diario" in html and "Confirmar y apuntar" not in html


def test_confirmar_horas_nota_proforma_y_agenda(bandeja, entrar):
    from cerengest import agenda_anotaciones as an
    from cerengest import proformas

    app, con = bandeja
    c = como(app, entrar, "david")
    e4, e10 = _id(con, "E26_004"), _id(con, "E26_010")
    arquitecto = us.persona_de(con, "david")["id"]

    def confirmar(id_p, **cambios):
        r = c.post(f"/claude/{id_p}/confirmar", data={"_token": _token(c, f"/claude/{id_p}"), **cambios})
        assert r.status_code == 302, r.get_data(as_text=True)[:400]
        return next(p for p in _propuestas(con) if p["id"] == id_p)

    # Horas a un expediente y a una actividad: lo mismo que `horas.registrar` desde la pantalla de horas.
    p = confirmar(_proponer(app, "proponer_parte_horas", {"horas": "2,5", "expediente": "E26_004", "fecha": "2026-11-19",
                                                         "tipo": "VIAJE", "nota": "Visita al solar"}))
    esperado = _fila(con, "partes_horas", horas.registrar(con, "2026-11-18", arquitecto, "2,5", expediente_id=e4,
                                                          tipo="VIAJE", nota="Visita al solar"), "fecha")
    assert _fila(con, "partes_horas", p["id_creado"], "fecha") == esperado and p["tabla_creada"] == "partes_horas"
    p = confirmar(_proponer(app, "proponer_parte_horas", {"horas": 1, "actividad": "GESTION", "fecha": "2026-11-19"}))
    assert _fila(con, "partes_horas", p["id_creado"]) == {
        "fecha": "2026-11-19", "persona_id": arquitecto, "expediente_id": None, "actividad": "GESTION",
        "tipo": "GESTION", "horas": 1.0, "nota": None, "tarea_id": None}

    # Nota del bloc.
    p = confirmar(_proponer(app, "proponer_nota_expediente", {"expediente": "E26_010", "clase": "llamada",
                                                             "texto": "Quiere la tasación antes del día 30.",
                                                             "fecha": "2026-11-21"}))
    with trabajando_como(con, "david"):
        esperado = _fila(con, "notas_expediente", notas.crear(con, e10, fecha="2026-11-21", clase="llamada",
                                                              texto="Quiere la tasación antes del día 30."))
    assert _fila(con, "notas_expediente", p["id_creado"]) == esperado and esperado["usuario_id"] == "david"

    # Proforma del hito «Proyecto básico» (25 %): la misma que sale del formulario abierto desde ese hito.
    hito = con.execute("SELECT * FROM hitos_facturacion WHERE expediente_id = ? AND nombre = 'Proyecto básico'",
                       (e4,)).fetchone()
    contabilidad = _cuentas(con)["operaciones"], _cuentas(con)["asientos"]
    p = confirmar(_proponer(app, "proponer_proforma_de_hito", {"expediente": "E26_004", "hito": 2}))
    pf = proformas.obtener(con, p["id_creado"])
    de_hito = proformas.propuesta_de_hito(con, hito["id"])
    assert (pf["hito_id"], pf["expediente_id"], pf["estado"]) == (hito["id"], e4, "emitida")   # una proforma, no factura
    assert (pf["base_cent"], pf["iva_cent"], pf["ret_cent"], pf["total_cent"]) == (648250, 136133, 0, 784383)
    assert pf["concepto"] == de_hito["concepto"] and pf["numero"].startswith("P") and pf["fecha"] == date.today().isoformat()
    assert con.execute("SELECT estado FROM hitos_facturacion WHERE id = ?", (hito["id"],)).fetchone()[0] == "pendiente"
    assert (_cuentas(con)["operaciones"], _cuentas(con)["asientos"]) == contabilidad    # ni factura ni contabilidad

    # Anotación de agenda.
    p = confirmar(_proponer(app, "proponer_anotacion_agenda", {"titulo": "Llamar al aparejador", "fecha": "2026-12-01",
                                                              "hora_inicio": "10:00", "expediente": "E26_001",
                                                              "aviso_dias": 1}))
    ev = an.obtener(con, p["id_creado"])
    assert (ev["titulo"], ev["clase"], ev["fecha"], ev["hora_inicio"], ev["expediente_id"], ev["aviso_dias"],
            ev["visibilidad"], ev["usuario_id"], ev["estado"]) == \
        ("Llamar al aparejador", "recordatorio", "2026-12-01", "10:00", _id(con, "E26_001"), 1, "estudio", "david",
         "pendiente")
    assert an.participantes(con, ev["id"]) == [arquitecto]
    assert [x["estado"] for x in _propuestas(con)] == ["confirmada"] * 5 and ce.pendientes(con) == 0


def test_corregir_antes_de_confirmar(bandeja, entrar):
    app, con = bandeja
    id_p = _proponer(app, "proponer_entrada_diario_obra", VISITA)
    c = como(app, entrar, "david")
    e4 = _id(con, "E26_004")
    en_el_propuesto = len(obra.diario(con, _id(con, "E26_001")))
    r = c.post(f"/claude/{id_p}/confirmar", data={
        "_token": _token(c, f"/claude/{id_p}"), "destino": f"e:{e4}", "clase": "incidencia", "fecha": "2026-11-21",
        "texto": "Se ha hormigonado el forjado de planta baja, no el de primera.", "asistentes": "David",
        "proxima_visita": "2026-11-28"})
    assert r.status_code == 302
    (p,) = _propuestas(con)
    assert p["estado"] == "confirmada" and p["expediente_id"] == _id(con, "E26_001")       # lo propuesto no se toca
    assert p["datos"]["texto"] == VISITA["texto"] and p["datos"]["clase"] == "visita"
    apuntado = json.loads(p["apuntado"])
    assert apuntado == {"clase": "incidencia", "fecha": "2026-11-21", "asistentes": "David", "expediente_id": e4,
                        "texto": "Se ha hormigonado el forjado de planta baja, no el de primera.",
                        "proxima_visita": "2026-11-28"}
    entrada = dict(con.execute("SELECT * FROM obra_diario WHERE id = ?", (p["id_creado"],)).fetchone())
    assert (entrada["expediente_id"], entrada["clase"], entrada["fecha"], entrada["texto"], entrada["proxima_visita"]) == \
        (e4, "incidencia", "2026-11-21", "Se ha hormigonado el forjado de planta baja, no el de primera.", "2026-11-28")
    assert len(obra.diario(con, _id(con, "E26_001"))) == en_el_propuesto     # al expediente propuesto no va nada
    html = c.get(f"/claude/{id_p}").get_data(as_text=True)
    assert "Lo que había propuesto Claude" in html and "Se ha hormigonado el forjado de planta primera." in html
    assert "corregida al confirmar" in c.get("/claude?estado=confirmada").get_data(as_text=True)


def test_lo_que_no_se_puede_corregir_a_algo_prohibido(bandeja, entrar):
    """Ni corrigiendo sale una orden del libro de órdenes, ni un expediente que no existe."""
    app, con = bandeja
    id_p = _proponer(app, "proponer_entrada_diario_obra", VISITA)
    c = como(app, entrar, "david")
    t = _token(c, f"/claude/{id_p}")
    antes = _cuentas(con)
    for cambios, mensaje in (({"clase": "orden"}, "Elige «Qué es»"), ({"destino": "e:no-existe"}, "Ese expediente no existe"),
                             ({"destino": ""}, "Elige el expediente"), ({"texto": "  "}, "Escribe lo que ha pasado"),
                             ({"fecha": "ayer"}, "Fecha no válida")):
        r = c.post(f"/claude/{id_p}/confirmar", data={"_token": t, **cambios})
        html = r.get_data(as_text=True)
        assert r.status_code == 200 and mensaje in html, (cambios, html[:300])
        assert "Confirmar y apuntar" in html                        # la pantalla se repinta, con lo escrito
    assert 'value="ayer"' in html
    assert _cuentas(con) == antes and _propuestas(con)[0]["estado"] == "pendiente"


def test_si_la_funcion_de_siempre_lo_rechaza_no_cambia_nada(bandeja, entrar):
    app, con = bandeja
    arquitecto = us.persona_de(con, "david")["id"]
    id_p = _proponer(app, "proponer_parte_horas", {"horas": 2, "expediente": "E26_004", "fecha": "2025-12-28"})
    horas.registrar(con, "2025-12-28", arquitecto, "23", actividad="GESTION")      # ese día ya tiene 23 horas
    antes = _cuentas(con)
    c = como(app, entrar, "david")
    r = c.post(f"/claude/{id_p}/confirmar", data={"_token": _token(c, f"/claude/{id_p}")})
    assert r.status_code == 200 and "no puede pasar de 24" in r.get_data(as_text=True)
    assert _cuentas(con) == antes and _propuestas(con)[0]["estado"] == "pendiente"
    with pytest.raises(DatoInvalido, match="no puede pasar de 24"):
        cb.confirmar(con, id_p, "david")
    assert cb.confirmar(con, id_p, "david", {"horas": "1"})["tabla"] == "partes_horas"     # corregido, entra
    with pytest.raises(DatoInvalido, match="ya está confirmada o descartada"):
        cb.confirmar(con, id_p, "david")                            # y no se apunta dos veces
    assert con.execute("SELECT count(*) FROM partes_horas WHERE fecha = '2025-12-28'").fetchone()[0] == 2


def test_descartar_no_apunta_y_no_borra_el_rastro(bandeja, entrar):
    app, con = bandeja
    id_p = _proponer(app, "proponer_nota_expediente", {"expediente": "E26_010", "texto": "Nota que no era"})
    antes = _cuentas(con)
    c = como(app, entrar, "david")
    r = c.post(f"/claude/{id_p}/descartar", data={"_token": _token(c, f"/claude/{id_p}")})
    assert r.status_code == 302
    (p,) = _propuestas(con)
    assert (p["estado"], p["resuelto_por"], p["id_creado"]) == ("descartada", "david", None) and p["resuelto"]
    assert p["datos"]["texto"] == "Nota que no era" and _cuentas(con) == antes
    html = c.get("/claude?estado=descartada").get_data(as_text=True)
    assert "Nota: Nota que no era" in html
    html = c.get(f"/claude/{id_p}").get_data(as_text=True)
    assert "Descartada" in html and "no se apuntó nada" in html and "Confirmar y apuntar" not in html
    r = c.post(f"/claude/{id_p}/confirmar", data={"_token": _token(c, "/claude")})
    assert "ya está confirmada o descartada" in r.get_data(as_text=True) and _cuentas(con) == antes
    cambio, alta = historial.de_fila(con, "claude_propuestas", id_p)
    assert alta.usuario == cambio.usuario == "david"
    assert {c: d for c, _, d in cambio.campos}["estado"] == "descartada"


# --- Con y sin permiso -----------------------------------------------------------------------------------------------------

def _dar(con, usuario, **modulos):
    with transaccion(con):
        for modulo, nivel in modulos.items():
            con.execute("INSERT INTO usuario_permisos (usuario_id, modulo, nivel) VALUES (?, ?, ?)"
                        " ON CONFLICT(usuario_id, modulo) DO UPDATE SET nivel = excluded.nivel", (usuario, modulo, nivel))


def test_no_se_confirma_sin_el_modulo_o_sin_el_expediente(bandeja, entrar):
    """Criterio de aceptación: un usuario no puede confirmar una propuesta de un módulo o de un expediente que no
    tiene."""
    app, con = bandeja
    visita = _proponer(app, "proponer_entrada_diario_obra", VISITA)                              # obra · E26_001
    proforma = _proponer(app, "proponer_proforma_de_hito", {"expediente": "E26_004", "hito": 1})  # honorarios · E26_004
    agenda = _proponer(app, "proponer_anotacion_agenda", {"titulo": "Reunión", "fecha": "2026-12-01"})
    antes = _cuentas(con)

    # Sin el módulo «Claude» no hay bandeja (ni para un empleado con Seguimiento de encargos en edición).
    us.crear(con, "ana", "Ana", "empleado")
    c = como(app, entrar, "ana")
    assert c.get("/claude").status_code == 403 and c.get(f"/claude/{visita}").status_code == 403
    assert c.post(f"/claude/{visita}/confirmar", data={"_token": _token(c, "/mi-contrasena")}).status_code == 403
    assert "Propuestas de Claude" not in c.get("/").get_data(as_text=True)

    # Con «Claude», ve y confirma lo de sus módulos; lo de un módulo que no tiene (honorarios) no existe para ella.
    _dar(con, "ana", claude=2)
    html = c.get("/claude").get_data(as_text=True)
    assert "Entrada del diario de obra" in html and "Anotación en la agenda" in html and "Proforma" not in html
    assert c.get(f"/claude/{proforma}").status_code == 404
    t = _token(c, "/claude")
    assert c.post(f"/claude/{proforma}/confirmar", data={"_token": t}).status_code == 404
    assert c.post(f"/claude/{proforma}/descartar", data={"_token": t}).status_code == 404
    with pytest.raises(DatoInvalido, match="no existe"):
        cb.confirmar(con, proforma, "ana")

    # Con el módulo solo en consulta, la ve pero no la confirma ni la descarta.
    _dar(con, "ana", agenda=1)
    html = c.get(f"/claude/{agenda}").get_data(as_text=True)
    assert "No tienes permiso de edición en «Agenda»" in html and "Confirmar y apuntar" not in html
    with pytest.raises(DatoInvalido, match="No tienes permiso para apuntar en «Agenda»"):
        cb.confirmar(con, agenda, "ana")
    with pytest.raises(DatoInvalido, match="No tienes permiso para apuntar en «Agenda»"):
        cb.descartar(con, agenda, "ana")
    c.post(f"/claude/{agenda}/confirmar", data={"_token": t})
    assert _cuentas(con) == antes and [p["estado"] for p in _propuestas(con)] == ["pendiente"] * 3

    # Quien solo ve sus expedientes: la de un expediente que no tiene asignado no existe para él.
    us.crear(con, "colab", "Colaborador", "colaborador")
    _dar(con, "colab", claude=2)
    us.asignar_expediente(con, "colab", _id(con, "E26_004"))
    c2 = como(app, entrar, "colab")
    assert c2.get(f"/claude/{visita}").status_code == 404
    assert c2.post(f"/claude/{visita}/confirmar", data={"_token": _token(c2, "/claude")}).status_code == 404
    assert [x["accion"] for x in cb.lista(con, "colab")] == ["anotacion_agenda"]     # sin expediente; él, en consulta
    with pytest.raises(DatoInvalido, match="no existe"):
        cb.confirmar(con, visita, "colab")
    # Y no puede llevarla, corrigiendo, a un expediente que no ve.
    us.asignar_expediente(con, "colab", _id(con, "E26_001"))
    with transaccion(con):
        con.execute("DELETE FROM usuario_expedientes WHERE usuario_id = 'colab' AND expediente_id = ?", (_id(con, "E26_004"),))
    with pytest.raises(DatoInvalido, match="Ese expediente no existe"):
        cb.confirmar(con, visita, "colab", {"destino": f"e:{_id(con, 'E26_004')}"})
    assert _cuentas(con) == antes

    # Ana sí puede con la visita (tiene «Seguimiento de encargos» en edición).
    assert c.post(f"/claude/{visita}/confirmar", data={"_token": t}).status_code == 302
    assert next(p for p in _propuestas(con) if p["id"] == visita)["resuelto_por"] == "ana"


def test_las_horas_de_otro_solo_las_confirma_un_socio(bandeja):
    app, con = bandeja
    id_p = _proponer(app, "proponer_parte_horas", {"horas": 2, "expediente": "E26_004", "fecha": "2026-11-19"})
    us.crear(con, "colab", "Colaborador", "colaborador")
    _dar(con, "colab", claude=2)
    us.asignar_expediente(con, "colab", _id(con, "E26_004"))
    with pytest.raises(DatoInvalido, match="son de otra persona"):
        cb.confirmar(con, id_p, "colab")
    us.crear(con, "miguel", "Miguel", "socio")
    assert cb.confirmar(con, id_p, "miguel")["tabla"] == "partes_horas"


def test_el_puente_no_llega_a_confirmar(bandeja):
    """Confirmar y descartar son pantallas: sin sesión no hay nada, tenga o no la clave de la entrada."""
    app, con = bandeja
    id_p = _proponer(app, "proponer_entrada_diario_obra", VISITA)
    antes = _cuentas(con)
    cliente = app.test_client()
    for ruta in (f"/claude/{id_p}/confirmar", f"/claude/{id_p}/descartar"):
        r = cliente.post(ruta, json={}, headers={ce.CABECERA: ce.clave_del_equipo()})
        assert r.status_code in (302, 403) and "/claude" not in r.headers.get("Location", "/quien")
    assert _llamar(app, f"{id_p}/confirmar").status_code == 404                    # ni por la entrada del puente
    assert _cuentas(con) == antes and _propuestas(con)[0]["estado"] == "pendiente"


def test_en_otro_equipo_se_ve_pero_no_se_confirma(bandeja, entrar):
    from conftest import equipo_nuevo

    app, con = bandeja
    id_p = _proponer(app, "proponer_entrada_diario_obra", VISITA)
    antes = _cuentas(con)
    equipo_nuevo()                                                  # la misma base, sincronizada, en el otro PC
    ce._guardar(ce.NOMBRE_CLAVE, "clave-del-otro")
    ce._guardar(ce.NOMBRE_EQUIPO, "otro-equipo")
    c = como(app, entrar, "david")
    lista = c.get("/claude").get_data(as_text=True)
    assert "pedida en otro equipo" in lista and "La entrada para Claude está apagada en este equipo" in lista
    assert cb.resumen(con, "david") == {"pendientes": 0, "viejas": 0}          # Inicio avisa donde se confirma
    assert "sin revisar" not in c.get("/").get_data(as_text=True)
    html = c.get(f"/claude/{id_p}").get_data(as_text=True)
    assert "se pidió en otro equipo" in html and "Confirmar y apuntar" not in html
    with pytest.raises(DatoInvalido, match="se pidió en otro equipo"):
        cb.confirmar(con, id_p, "david")
    with pytest.raises(DatoInvalido, match="se pidió en otro equipo"):
        cb.descartar(con, id_p, "david")
    assert _cuentas(con) == antes


def test_la_demo_trae_dos_propuestas_de_ejemplo_que_se_confirman_sin_encender_nada(tmp_path, copia_demo, entrar):
    from cerengest.web import crear_app

    con, _ = copia_demo(tmp_path / "datos")
    app = crear_app(con, carpeta_recibidos=tmp_path / "recibidos", carpeta_documentos=tmp_path / "expedientes")
    assert not ce.estado(con)["encendida"] and ce.clave_del_equipo() is None      # la entrada sigue apagada
    visita, proforma = cb.lista(con, "david")
    assert (visita["accion"], visita["expediente"][:7], visita["aqui"]) == ("diario_obra", "E26_001", True)
    assert (proforma["accion"], proforma["expediente"][:7], proforma["datos"]["base"]) == ("proforma_hito", "E26_004", "6.482,50")
    c = entrar(app)
    assert "2 propuestas de Claude sin revisar" in " ".join(c.get("/").get_data(as_text=True).split())
    antes = con.execute("SELECT count(*) FROM obra_diario").fetchone()[0]
    assert c.post(f"/claude/{visita['id']}/confirmar", data={"_token": _token(c, "/claude")}).status_code == 302
    assert con.execute("SELECT count(*) FROM obra_diario").fetchone()[0] == antes + 1
    # Fuera de la demo, una fila marcada así no es de ningún equipo: no se confirma.
    with transaccion(con):
        con.execute("UPDATE metadatos SET valor = 'ceren_prueba' WHERE clave = 'id'")
    with pytest.raises(DatoInvalido, match="se pidió en otro equipo"):
        cb.confirmar(con, proforma["id"], "david")
    con.close()


# --- Adjuntos de Entrada/Visitas, avisos y pantallas -------------------------------------------------------------------------

def test_una_visita_puede_llevar_lo_que_espera_en_la_entrada(bandeja, entrar, tmp_path):
    app, con = bandeja
    entrada = tmp_path / "recibidos" / "Entrada" / "Visitas"
    entrada.mkdir(parents=True)
    (entrada / "PXL_20261120_101500.jpg").write_bytes(PNG)
    (entrada / "otra.jpg").write_bytes(PNG + b"1")
    id_p = _proponer(app, "proponer_entrada_diario_obra", VISITA)
    assert con.execute("SELECT count(*) FROM obra_adjuntos").fetchone()[0] == 0 and len(list(entrada.iterdir())) == 2
    c = como(app, entrar, "david")
    html = c.get(f"/claude/{id_p}").get_data(as_text=True)
    assert "Adjuntar lo que espera en «Entrada/Visitas»" in html and "PXL_20261120_101500.jpg" in html
    assert len(list(entrada.iterdir())) == 2                        # mirar la propuesta no mueve nada
    r = c.post(f"/claude/{id_p}/confirmar", data={"_token": _token(c, f"/claude/{id_p}"),
                                                  "archivo": "PXL_20261120_101500.jpg"})
    assert r.status_code == 302
    (p,) = _propuestas(con)
    entrada_diario = next(x for x in obra.diario(con, _id(con, "E26_001")) if x["id"] == p["id_creado"])
    assert entrada_diario["texto"] == VISITA["texto"] and entrada_diario["clase"] == "visita"
    assert [a["clase"] for a in entrada_diario["adjuntos"]] == ["foto"]
    assert sorted(f.name for f in entrada.iterdir()) == ["Importados", "otra.jpg"]      # el elegido se aparta; el otro, no


def test_aviso_en_inicio_y_las_de_mas_de_siete_dias(bandeja, entrar):
    app, con = bandeja
    c = como(app, entrar, "david")
    assert "sin revisar" not in c.get("/").get_data(as_text=True)
    _proponer(app, "proponer_nota_expediente", {"expediente": "E26_010", "texto": "De hoy"})
    assert "1 propuesta de Claude" in c.get("/").get_data(as_text=True).replace("\n ", "")
    hace_diez = (date.today() - timedelta(days=10)).isoformat() + "T09:00:00+00:00"
    with transaccion(con):
        con.execute("INSERT INTO claude_propuestas (id, accion, modulo, expediente_id, datos, pedido_por, equipo, creado)"
                    " VALUES (?, 'nota_expediente', 'expedientes', ?, ?, 'david', ?, ?)",
                    (nuevo_id(), _id(con, "E26_010"),
                     json.dumps({"clase": "nota", "fecha": hace_diez[:10], "texto": "De hace diez días"}),
                     ce.id_equipo(), hace_diez))
    assert cb.resumen(con, "david") == {"pendientes": 2, "viejas": 1}
    inicio = " ".join(c.get("/").get_data(as_text=True).split())
    assert "2 propuestas de Claude sin revisar (1 desde hace más de siete días)" in inicio
    assert "hace 10 días" in c.get("/claude").get_data(as_text=True)
    assert ahora() > hace_diez and ce.pendientes(con) == 2          # no caducan


def test_pantallas_de_la_bandeja_y_un_get_no_escribe(bandeja, entrar):
    app, con = bandeja
    id_p = _proponer(app, "proponer_proforma_de_hito", {"expediente": "E26_004", "hito": 2})
    _llamar(app, "expedientes_abiertos")
    c = como(app, entrar, "david")
    antes = con.execute("SELECT count(*), max(seq) FROM sync_historial").fetchone()[:]
    for url in ("/claude", "/claude?estado=confirmada", "/claude?estado=descartada", "/claude?estado=inventado",
                "/claude?lecturas=1", f"/claude/{id_p}", "/este-equipo", "/"):
        assert c.get(url).status_code == 200, url
    assert c.get("/claude/no-existe").status_code == 404
    assert con.execute("SELECT count(*), max(seq) FROM sync_historial").fetchone()[:] == antes
    html = c.get(f"/claude/{id_p}").get_data(as_text=True)
    assert "6.482,50" in html and "Una proforma no es una factura" in html and "Proyecto básico (25 % de los honorarios)" in html
    html = c.get("/claude?lecturas=1").get_data(as_text=True)
    assert "Lo que ha leído Claude" in html and "Expedientes abiertos" in html and "Hitos por facturar" not in html
    assert "Propuestas de Claude" in c.get("/").get_data(as_text=True)               # en el menú de Gestión
    assert c.post(f"/claude/{id_p}/confirmar", data={}).status_code == 403             # sin _token


# --- Entre dos equipos de socios -------------------------------------------------------------------------------------------

from test_sincronizacion import entorno, sinc  # noqa: E402,F401 (fixture: dos «PCs» y una carpeta de Dropbox)


def test_las_propuestas_viajan_como_rastro_y_se_confirman_donde_se_pidieron(entorno):  # noqa: F811
    from cerengest import expedientes as exp

    a, b = entorno["a"], entorno["b"]
    if not us.obtener(a, "david"):
        us.crear(a, "david", "David", "socio")
    id_e = exp.crear_expediente(a, "E26_001", "Dirección de obra", estado="encargo")
    ce.encender(a, "david")
    equipo_a = ce.id_equipo()
    with trabajando_como(a, "david"):
        ce.proponer(a, "david", "nota_expediente", {"expediente": "E26_001", "texto": "Nota pedida en el equipo A"})
        ce._leer_tipos_de_trabajo(a, "david", {})
    (id_p,) = (f[0] for f in a.execute("SELECT id FROM claude_propuestas"))
    sinc(a); sinc(b)                                                                    # noqa: E702
    # En B se ve, pendiente, con quién la pidió; pero B es otro equipo: ni está encendida allí ni se confirma allí.
    ce._guardar(ce.NOMBRE_EQUIPO, "equipo-b")
    assert not ce.estado(b)["encendida"]                           # encender es de cada equipo: no viaja
    en_b = cb.obtener(b, id_p, "david")
    assert (en_b["estado"], en_b["pedido_por"], en_b["preparado_por"], en_b["aqui"]) == ("pendiente", "david", "Claude", False)
    assert b.execute("SELECT consulta, filas FROM claude_lecturas").fetchall()[0][:] == ("tipos_de_trabajo", 6)
    with pytest.raises(DatoInvalido, match="se pidió en otro equipo"):
        cb.confirmar(b, id_p, "david")
    assert b.execute("SELECT count(*) FROM notas_expediente").fetchone()[0] == 0
    # Se confirma en A, y a B llegan el apunte y el rastro (quién la confirmó), sin que nada se duplique.
    ce._guardar(ce.NOMBRE_EQUIPO, equipo_a)
    with trabajando_como(a, "david"):
        hecho = cb.confirmar(a, id_p, "david", {"texto": "Nota pedida en el equipo A, corregida"})
    sinc(a); sinc(b); sinc(a)                                                           # noqa: E702
    ce._guardar(ce.NOMBRE_EQUIPO, "equipo-b")
    en_b = cb.obtener(b, id_p, "david")
    assert (en_b["estado"], en_b["resuelto_por"], en_b["id_creado"]) == ("confirmada", "david", hecho["id"])
    assert en_b["datos"]["texto"] == "Nota pedida en el equipo A" and en_b["apuntado"]["texto"].endswith("corregida")
    assert [tuple(f) for f in b.execute("SELECT id, expediente_id, texto FROM notas_expediente")] == \
        [(hecho["id"], id_e, "Nota pedida en el equipo A, corregida")]
    assert a.execute("SELECT count(*) FROM claude_propuestas").fetchone()[0] == 1 == \
        b.execute("SELECT count(*) FROM claude_propuestas").fetchone()[0]


def test_la_entrada_no_usa_la_bandeja():
    """Lo que atiende al puente (leer y proponer) y lo que apunta (confirmar) están en módulos distintos, y el
    primero no conoce al segundo: desde la entrada del puente no hay camino hasta un apunte."""
    import ast
    from pathlib import Path

    from cerengest import claude_bandeja as bandeja

    def importa(modulo):
        arbol = ast.parse(Path(modulo.__file__).read_text(encoding="utf-8"))
        nombres = set()
        for nodo in ast.walk(arbol):
            if isinstance(nodo, ast.ImportFrom) and nodo.level:
                nombres |= {nodo.module.split(".")[0]} if nodo.module else {a.name for a in nodo.names}
        return nombres

    assert "claude_bandeja" not in importa(ce) and "claude_bandeja" not in Path(ce.__file__).read_text(encoding="utf-8")
    assert all(f.__module__ == ce.__name__ for f in ce._HERRAMIENTAS.values())
    # Las funciones que apuntan (las de las pantallas de siempre) solo las llama la bandeja.
    fuente = Path(ce.__file__).read_text(encoding="utf-8")
    for llamada in ("obra.anotar(", "horas.registrar(", "notas.crear(", "proformas.crear(", ".guardar(con",
                    "recoger(", "visitas_movil"):
        assert llamada not in fuente, llamada
    assert set(bandeja._APUNTAR) == set(ce.ACCIONES)
    # Y la bandeja tampoco toca facturas, contabilidad, impuestos, usuarios (más que para leer permisos), claves…
    assert importa(bandeja) <= {"usuarios", "bd", "claude_entrada", "terceros", "obra", "visitas_movil", "horas",
                                "notas", "proformas", "expedientes", "agenda", "agenda_anotaciones",
                                "tareas"}          # P18: la tarea propuesta, con la función de la pantalla de tareas


def test_p18_propuesta_de_tarea_y_confirmarla(bandeja, entrar):
    """P18: Claude propone una tarea (la confirma una persona) y queda como el alta de la pantalla de tareas."""
    from cerengest import tareas

    app, con = bandeja
    c = como(app, entrar, "david")
    persona = us.persona_de(con, "david")["id"]
    id_p = _proponer(app, "proponer_tarea", {"titulo": "Medir la planta baja", "expediente": "E26_004",
                                             "dia_previsto": "2026-12-03", "horas_previstas": "2,5",
                                             "prioridad": "alta", "peticion": "Ponme una tarea para el jueves"})
    assert not con.execute("SELECT 1 FROM tareas WHERE titulo = 'Medir la planta baja'").fetchone()   # aún nada
    r = c.post(f"/claude/{id_p}/confirmar", data={"_token": _token(c, f"/claude/{id_p}"), "prioridad": "normal"})
    assert r.status_code == 302, r.get_data(as_text=True)[:400]
    p = next(x for x in _propuestas(con) if x["id"] == id_p)
    assert (p["estado"], p["tabla_creada"]) == ("confirmada", "tareas")
    t = tareas.obtener(con, p["id_creado"])
    assert (t["titulo"], t["expediente_id"], t["persona_id"], t["dia_previsto"], t["horas_previstas"], t["prioridad"]) \
        == ("Medir la planta baja", _id(con, "E26_004"), persona, "2026-12-03", 2.5, "normal")
    # sin expediente también, y lo que no es de su lista no entra
    assert _llamar(app, "proponer_tarea", {"titulo": "Renovar el certificado"}).status_code == 200
    r = _llamar(app, "proponer_tarea", {"titulo": "x", "estado": "hecha"})
    assert r.status_code != 200 or "error" in r.get_data(as_text=True).lower()
