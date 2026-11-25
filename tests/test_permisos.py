"""Autorización de la web por módulo y por expediente (P2)."""

import re

import pytest

from cerengest import usuarios as us
from cerengest.web import crear_app, permisos


def _token(cliente, url="/quien"):
    return re.search(r'name="_token" value="([^"]+)"', cliente.get(url).get_data(as_text=True)).group(1)


@pytest.fixture
def demo(tmp_path, copia_demo):
    con, recuperacion = copia_demo(tmp_path / "datos")
    app = crear_app(con, carpeta_recibidos=tmp_path / "recibidos", carpeta_documentos=tmp_path / "expedientes",
                    carpeta_plantillas=tmp_path / "plantillas")   # crea «david» (socio)
    app.testing = True
    app.config["CON_PERMISOS"] = con
    app.config["RECUPERACION_PERMISOS"] = recuperacion
    yield app, con
    con.close()


def como(app, entrar, usuario):
    """Cliente con la sesión abierta y el usuario elegido en «¿Quién eres?»."""
    app.testing = True
    app.config["SERVER_NAME"] = "127.0.0.1"
    c = app.test_client()
    assert c.get(f"/entrar?c={app.config['NUEVO_CODIGO']()}").status_code == 302
    # P24: la pantalla de entrada pide la contraseña (se prueba en test_sesion); aquí se entra ya como `usuario`
    with c.session_transaction() as s:
        s["usuario"] = usuario
        s["entidad"] = app.config["ID_ENTIDAD"]
    return c


def test_ninguna_ruta_sin_modulo(demo):
    app, _ = demo
    sin = [r.endpoint for r in app.url_map.iter_rules()
           if not permisos.libre(r.endpoint) and permisos.modulo_de(r.endpoint) is None]
    assert sin == []
    # los módulos declarados existen
    assert set(permisos.MODULO_DE_PREFIJO.values()) <= set(us.MODULOS)


def test_ruta_sin_modulo_da_403(demo, entrar):
    app, _ = demo

    @app.get("/sin-modulo")
    def ruta_nueva_sin_modulo():
        return "no debería verse"

    c = entrar(app)
    assert c.get("/sin-modulo").status_code == 403


def test_consulta_ve_pero_no_envia(demo, entrar):
    app, con = demo
    us.crear(con, "gestoria", "Asesoría", "asesoria")
    c = como(app, entrar, "gestoria")
    html = c.get("/contabilidad/diario").get_data(as_text=True)
    assert 'fieldset disabled class="consulta"' in html
    assert c.post("/contabilidad/asiento", data={"_token": _token(c, "/contabilidad")}).status_code == 403
    assert c.get("/terceros").status_code == 403
    # el menú solo enseña lo suyo
    menu = c.get("/contabilidad").get_data(as_text=True)
    assert "Modelos de impuestos" in menu and "Clientes y proveedores" not in menu and "Datos del estudio" not in menu
    # Inicio sin cifras de otros módulos
    inicio = c.get("/").get_data(as_text=True)
    assert "Saldo en bancos" in inicio and "Últimos expedientes" not in inicio and "Copias de seguridad" not in inicio


def test_desactivar_formularios_por_destino():
    cuerpo = ('<form method="post" action="/a"><input name="x"><button>Ir</button></form>'
              '<form method="get" action="/b"><input name="q"></form>'
              '<form method="post" action="/c?x=1&amp;y=2"><button>Otro</button></form>')
    rutas = {"/a": "uno", "/c": "dos"}
    salida = permisos.desactivar_formularios(cuerpo, "/", rutas.get, lambda ep: ep == "dos")
    assert salida.count('fieldset disabled class="consulta"') == 1
    assert '<form method="post" action="/a"><fieldset disabled' in salida
    assert '<form method="get" action="/b"><input name="q"></form>' in salida


# --- Alcance por expediente --------------------------------------------------------------------------

@pytest.fixture
def colaborador(demo):
    """Colaborador con E26_001 asignado y ligado a «Delineante (ejemplo)»; E26_002 no es suyo."""
    from cerengest import documentos

    app, con = demo
    us.crear(con, "colab", "Colaborador", "colaborador")
    e1, e2 = (con.execute("SELECT id FROM expedientes WHERE codigo = ?", (c,)).fetchone()[0]
              for c in ("E26_001", "E26_002"))
    us.asignar_expediente(con, "colab", e1)
    delineante = con.execute("SELECT id FROM personas_equipo WHERE nombre LIKE 'Delineante%'").fetchone()[0]
    con.execute("UPDATE personas_equipo SET usuario_id = 'colab' WHERE id = ?", (delineante,))
    carpeta = app.config.get("CARPETA_RECIBIDOS").parent / "expedientes"
    id_doc = documentos.adjuntar(con, e2, carpeta / "E26_002", "plano.pdf", b"%PDF-1.4 ajeno")
    return app, con, {"e1": e1, "e2": e2, "doc_ajeno": id_doc, "delineante": delineante}


def test_colaborador_ve_solo_lo_suyo(colaborador, entrar):
    app, con, d = colaborador
    c = como(app, entrar, "colab")
    lista = c.get("/expedientes").get_data(as_text=True)
    assert "E26_001" in lista and "E26_002" not in lista and "E26_003" not in lista
    assert c.get(f"/expedientes/{d['e1']}").status_code == 200
    assert c.get(f"/expedientes/{d['e2']}").status_code == 404
    assert c.get("/expedientes/no-existe").status_code == 404
    t = _token(c, "/expedientes")
    # sin el módulo de documentos desde P3B: ni siquiera llega a mirar de qué expediente es
    assert c.post(f"/documentos/{d['doc_ajeno']}/abrir", data={"_token": t}).status_code == 403
    presupuesto_ajeno = con.execute("SELECT id FROM presupuestos WHERE expediente_id = ?", (d["e2"],)).fetchone()[0]
    assert c.get(f"/presupuestos/{presupuesto_ajeno}").status_code == 403      # sin honorarios
    # fuera de su módulo: nada de contabilidad, configuración ni clientes, ni por dirección escrita
    for url in ["/contabilidad", "/terceros", "/terceros/buscar?q=a", "/estudio", "/personas", "/presupuestos",
                "/contabilidad/modelos", "/recibidos", "/este-equipo"]:
        assert c.get(url).status_code == 403, url
    inicio = c.get("/").get_data(as_text=True)
    assert "E26_001" in inicio and "E26_002" not in inicio and "Saldo en bancos" not in inicio
    menu = c.get("/expedientes").get_data(as_text=True)
    assert "Contabilidad" not in menu and "Configuración" not in menu and "Presupuestos" not in menu
    # en la ficha, sin contabilidad, presupuestos ni enlace al cliente
    ficha = c.get(f"/expedientes/{d['e1']}").get_data(as_text=True)
    assert "Movimientos contables" not in ficha and "<h2>Presupuestos</h2>" not in ficha
    assert "Quién puede verlo" not in ficha and "/terceros/" not in ficha


def test_colaborador_no_cambia_la_ficha_que_solo_consulta(colaborador, entrar):
    app, con, d = colaborador
    c = como(app, entrar, "colab")
    t = _token(c, "/expedientes")
    ficha = c.get(f"/expedientes/{d['e1']}").get_data(as_text=True)
    assert 'fieldset disabled class="consulta"' in ficha
    assert c.post(f"/expedientes/{d['e1']}/estado", data={"_token": t, "estado": "terminado"}).status_code == 403


def test_colaborador_solo_sus_horas(colaborador, entrar):
    app, con, d = colaborador
    c = como(app, entrar, "colab")
    t = _token(c, "/horas")
    pantalla = c.get("/horas").get_data(as_text=True)
    assert "Arquitecto del estudio" not in pantalla and "Resumen de" not in pantalla
    hoy = __import__("datetime").date.today().isoformat()
    base = {"_token": t, "fecha": hoy, "horas": "2", "tipo": "TECNICO", "nota": "parte del colaborador"}
    assert c.post("/horas", data={**base, "persona_id": d["delineante"], "destino": f"e:{d['e1']}"}).status_code == 302
    assert con.execute("SELECT count(*) FROM partes_horas WHERE persona_id = ? AND expediente_id = ?"
                       " AND nota = 'parte del colaborador'", (d["delineante"], d["e1"])).fetchone()[0] == 1
    # ni en un expediente ajeno ni a nombre de otro
    assert c.post("/horas", data={**base, "persona_id": d["delineante"], "destino": f"e:{d['e2']}"}).status_code == 404
    arquitecto = con.execute("SELECT id FROM personas_equipo WHERE nombre LIKE 'Arquitecto%'").fetchone()[0]
    assert c.post("/horas", data={**base, "persona_id": arquitecto, "destino": f"e:{d['e1']}"}).status_code == 404
    ajeno = con.execute("SELECT id FROM partes_horas WHERE persona_id = ?", (arquitecto,)).fetchone()[0]
    assert c.post(f"/horas/{ajeno}/borrar", data={"_token": t}).status_code == 404
    assert c.get(f"/horas?persona={arquitecto}").status_code == 404


def test_quien_puede_verlo_desde_la_ficha(colaborador, entrar):
    app, con, d = colaborador
    c = como(app, entrar, "david")     # David, el único socio
    ficha = c.get(f"/expedientes/{d['e2']}?bloque=planificacion").get_data(as_text=True)
    assert "Quién puede verlo" in ficha and "Dar acceso" in ficha
    t = _token(c, "/expedientes")
    assert c.post(f"/expedientes/{d['e2']}/acceso", data={"_token": t, "usuario": "colab"}).status_code == 302
    assert us.expedientes_visibles(con, "colab") == {d["e1"], d["e2"]}
    c.post(f"/expedientes/{d['e2']}/acceso", data={"_token": t, "usuario": "colab", "quitar": "1"})
    assert us.expedientes_visibles(con, "colab") == {d["e1"]}
    # un empleado no puede dar acceso
    us.crear(con, "ana", "Ana", "empleado")
    ana = como(app, entrar, "ana")
    assert ana.post(f"/expedientes/{d['e2']}/acceso",
                    data={"_token": _token(ana, "/expedientes"), "usuario": "colab"}).status_code == 403


# --- Pantalla de usuarios -----------------------------------------------------------------------------

def test_pantalla_de_usuarios_solo_socios(demo, entrar):
    app, con = demo
    us.crear(con, "ana", "Ana", "empleado")
    ana = como(app, entrar, "ana")
    for url in ["/usuarios", "/usuarios/david", "/actividad"]:
        assert ana.get(url).status_code == 403, url
    assert ana.post("/usuarios/nuevo", data={"_token": _token(ana, "/expedientes"), "usuario": "x",
                                             "nombre": "X"}).status_code == 403
    assert "Usuarios y permisos" not in ana.get("/expedientes").get_data(as_text=True)


def test_alta_permisos_y_asignaciones_desde_la_pantalla(demo, entrar):
    app, con = demo
    c = como(app, entrar, "david")
    t = _token(c, "/usuarios")
    r = c.post("/usuarios/nuevo", data={"_token": t, "usuario": "colab", "nombre": "Colaborador",
                                        "perfil": "colaborador", "contrasena": "contraseña de colab"})
    assert r.status_code == 302 and r.headers["Location"].endswith("/usuarios/colab")
    # P24: nadie conoce la contraseña de otro; la elige la persona al entrar
    assert us.obtener(con, "colab")["contrasena"] is None
    # error en llano y se conserva lo escrito
    r = c.post("/usuarios/nuevo", data={"_token": t, "usuario": "Mal Nombre", "nombre": "Pepe", "perfil": "empleado"})
    assert r.status_code == 200 and "minúsculas" in r.get_data(as_text=True) and 'value="Pepe"' in r.get_data(as_text=True)
    # ajustar niveles sin cambiar el perfil
    niveles = {f"nivel:{m}": "0" for m in us.MODULOS} | {"nivel:obra": "2", "nivel:expedientes": "1",
                                                          "nivel:documentos": "2"}
    c.post("/usuarios/colab", data={"_token": t, "nombre": "Colaborador", "perfil": "colaborador",
                                    "alcance": "asignados", **niveles})
    assert us.permiso(con, "colab", "documentos") == 2 and us.permiso(con, "colab", "horas") == 0
    # un módulo sin expediente con alcance «asignados» no se admite
    r = c.post("/usuarios/colab", data={"_token": t, "nombre": "Colaborador", "perfil": "colaborador",
                                        "alcance": "asignados", **niveles, "nivel:contabilidad": "1"})
    assert us.permiso(con, "colab", "contabilidad") == 0
    # expedientes asignados
    e1 = con.execute("SELECT id FROM expedientes WHERE codigo = 'E26_003'").fetchone()[0]
    c.post("/usuarios/colab/expediente", data={"_token": t, "expediente_asignar": e1})
    assert us.expedientes_visibles(con, "colab") == {e1}
    assert "E26_003" in c.get("/usuarios/colab").get_data(as_text=True)
    c.post("/usuarios/colab/expediente", data={"_token": t, "expediente_asignar": e1, "quitar": "1"})
    assert us.expedientes_visibles(con, "colab") == set()
    # cambiar el perfil pone los permisos del perfil nuevo
    c.post("/usuarios/colab", data={"_token": t, "nombre": "Colaborador", "perfil": "asesoria"})
    assert us.permiso(con, "colab", "contabilidad") == 1 and us.permiso(con, "colab", "obra") == 0
    # desactivar y activar
    c.post("/usuarios/colab/activo", data={"_token": t})
    assert not us.obtener(con, "colab")["activo"]
    c.post("/usuarios/colab/activo", data={"_token": t, "activar": "1"})
    assert us.obtener(con, "colab")["activo"]
    # P24: un socio no escribe la contraseña de otro sin la clave de recuperación
    us.fijar_contrasena(con, "colab", "contraseña de colab")
    assert "Poner la contraseña con la clave de recuperación" in c.get("/usuarios/colab").get_data(as_text=True)
    c.post("/usuarios/colab/contrasena", data={"_token": t, "contrasena": "otra contraseña", "repetida": "otra contraseña"})
    assert us.comprobar_contrasena(con, "colab", "contraseña de colab")
    recuperacion = app.config["RECUPERACION_PERMISOS"]
    c.post("/usuarios/colab/contrasena", data={"_token": t, "recuperacion": recuperacion,
                                               "contrasena": "otra contraseña", "repetida": "distinta"})
    assert us.comprobar_contrasena(con, "colab", "contraseña de colab")
    c.post("/usuarios/colab/contrasena", data={"_token": t, "recuperacion": recuperacion,
                                               "contrasena": "otra contraseña", "repetida": "otra contraseña"})
    assert us.comprobar_contrasena(con, "colab", "otra contraseña")
    c.post("/usuarios/colab/contrasena", data={"_token": t, "quitar": "1"})
    assert us.obtener(con, "colab")["contrasena"] is None
    # la lista avisa de quien no tiene contraseña
    assert "Todavía sin contraseña" in c.get("/usuarios").get_data(as_text=True)


def test_mi_contrasena(demo, entrar):
    app, con = demo
    us.fijar_contrasena(con, "david", "contraseña vieja")
    c = entrar(app)
    t = _token(c)
    c.post("/quien", data={"_token": t, "usuario": "david", "contrasena": "contraseña vieja"})
    r = c.post("/mi-contrasena", data={"_token": t, "actual": "no es", "contrasena": "contraseña nueva",
                                       "repetida": "contraseña nueva"})
    assert r.status_code == 200 and "no es correcta" in r.get_data(as_text=True)
    r = c.post("/mi-contrasena", data={"_token": t, "actual": "contraseña vieja", "contrasena": "contraseña nueva",
                                       "repetida": "contraseña nueva"})
    assert r.status_code == 302 and us.comprobar_contrasena(con, "david", "contraseña nueva")


def test_olvidar_la_sesion_recordada(demo, entrar):
    app, con = demo
    c = como(app, entrar, "david")
    us.recordar_sesion(con, "david")
    assert "recuerda la sesión" in c.get("/usuarios").get_data(as_text=True)
    c.post("/usuarios/sesion-recordada", data={"_token": _token(c, "/usuarios")})
    assert us.sesion_recordada(con) is None


# --- Recorrido completo por perfiles (tabla de la fase P2, escrita aquí aparte de PERMISOS_DE_PERFIL) ---------

ESPERADO = {     # módulo → nivel por perfil
    "socio": {m: 2 for m in us.MODULOS},
    "empleado": {"expedientes": 2, "horas": 2, "obra": 2, "agenda": 2},
    "colaborador": {"obra": 2, "expedientes": 1, "horas": 2, "agenda": 1},
    "asesoria": {"contabilidad": 1, "impuestos": 1, "bancos": 1, "recibidas": 1},     # P24: bancos y recibidas
}


@pytest.fixture
def cuatro(demo):
    app, con = demo
    for usuario, perfil in [("ana", "empleado"), ("colab", "colaborador"), ("gestoria", "asesoria")]:
        us.crear(con, usuario, usuario.capitalize(), perfil)
    e1 = con.execute("SELECT id FROM expedientes WHERE codigo = 'E26_001'").fetchone()[0]
    us.asignar_expediente(con, "colab", e1)
    delineante = con.execute("SELECT id FROM personas_equipo WHERE nombre LIKE 'Delineante%'").fetchone()[0]
    us.ligar_persona(con, "colab", delineante)
    valores = {
        "id_expediente": e1, "id_usuario": "david",
        "id_presupuesto": con.execute("SELECT id FROM presupuestos WHERE expediente_id = ?", (e1,)).fetchone()[0],
        "id_tercero": con.execute("SELECT id FROM terceros LIMIT 1").fetchone()[0],
        "id_op": (con.execute("SELECT id FROM operaciones LIMIT 1").fetchone() or ["x"])[0],
        "id_doc": "x", "id_p": "x", "id_r": "x", "id_e": "x", "id_adjunto": "x", "id_adjunto_obra": "x", "id_entrada": "x", "id_acta": "x", "id_hito": "x", "id_rc": "x", "modelo": "303", "anio": 2026, "id_evento": "x", "id_tarea": "x", "periodo": "2T", "tipo": "gasto_factura",
        "id_propuesta": "x", "id_i": "x", "nombre": "x.docx", "id_pregunta": "x",
        "id_proforma": "x", "id_factura": "x", "id_operacion": "x", "id_documento": "x", "accion": "x",   # P23
    }
    return app, con, valores


def _gets(app, valores):
    for regla in app.url_map.iter_rules():
        if "GET" not in regla.methods or permisos.libre(regla.endpoint):
            continue
        if set(regla.arguments) - set(valores):
            raise AssertionError(f"Falta un valor de prueba para {regla.rule}")
        with app.test_request_context():
            from flask import url_for
            yield regla.endpoint, url_for(regla.endpoint, **{a: valores[a] for a in regla.arguments})


@pytest.mark.parametrize("perfil,usuario", [("socio", "david"), ("empleado", "ana"), ("colaborador", "colab"),
                                            ("asesoria", "gestoria")])
def test_cada_perfil_en_cada_pantalla(cuatro, entrar, perfil, usuario):
    app, con, valores = cuatro
    c = como(app, entrar, usuario)
    for endpoint, url in _gets(app, valores):
        modulo = permisos.modulo_de(endpoint)
        permitido = ESPERADO[perfil].get(modulo, 0) >= 1 and (perfil == "socio" or not permisos.solo_socios(endpoint))
        r = c.get(url)
        assert r.status_code != 500, url
        if permitido:
            assert r.status_code != 403, (perfil, url)
        else:
            # P24: lo que no existe en esta entidad da 404 a todos, antes de mirar los permisos
            esperado = 403 if permisos.existe(con, endpoint) else 404
            assert r.status_code == esperado, (perfil, url, r.status_code)


POST_POR_MODULO = {
    "expedientes": ("/expedientes/{id_expediente}/estado", {"estado": "encargo"}),
    "clientes": ("/terceros/nuevo", {"nombre": "Cliente de la prueba de permisos"}),
    "honorarios": ("/expedientes/{id_expediente}/presupuesto", {"tipo": "NO_EXISTE"}),
    "horas": ("/horas", {"fecha": "2026-01-02", "horas": "1", "destino": "e:{id_expediente}"}),
    "documentos": ("/expedientes/{id_expediente}/documento", {"plantilla": "no-existe.docx"}),
    "contabilidad": ("/contabilidad/asiento", {"fecha": "2026-01-02", "concepto": "x"}),
    "impuestos": ("/contabilidad/modelos/303/2026/2T", {"accion": "nada"}),
    "configuracion": ("/estudio", {}),
    "agenda": ("/agenda/nota-del-dia", {"fecha": "2026-01-02", "texto": "Nota"}),
    "personal": ("/personal", {"persona": "no-existe", "fecha_alta": "2026-01-02"}),
    "obra": ("/encargos/{id_expediente}/pasos", {"texto": "Paso de la prueba de permisos"}),
    "paneles": ("/panel/rentabilidad/exportar", {}),     # (los informes en archivo, además, solo socios)
    "claude": ("/claude/no-existe/descartar", {}),       # P22 (404 para quien tiene el módulo: no existe)
    "facturacion": ("/contabilidad/facturas/registro/no-existe", {}),   # P23 (404 para quien puede: no existe)
}


@pytest.mark.parametrize("perfil,usuario", [("socio", "david"), ("empleado", "ana"), ("colaborador", "colab"),
                                            ("asesoria", "gestoria")])
def test_cada_perfil_en_un_post_de_cada_modulo(cuatro, entrar, perfil, usuario):
    app, con, valores = cuatro
    c = como(app, entrar, usuario)
    t = _token(c, "/mi-contrasena")
    persona = permisos.persona_propia(con, usuario)
    for modulo, (ruta, datos) in POST_POR_MODULO.items():
        datos = {k: v.format(**valores) for k, v in datos.items()}
        if modulo == "horas" and persona:
            datos["persona_id"] = persona
        r = c.post(ruta.format(**valores), data={"_token": t, **datos})
        assert r.status_code != 500, ruta
        if ESPERADO[perfil].get(modulo, 0) >= 2:
            assert r.status_code != 403, (perfil, ruta, r.status_code)   # (puede dar 404 si falta la plantilla)
        else:
            assert r.status_code == 403, (perfil, ruta, r.status_code)
    # administrar copias y exportar: solo socios
    r = c.post("/copias/ahora", data={"_token": t})
    assert (r.status_code == 403) == (perfil != "socio")


def test_colaborador_en_el_seguimiento_de_su_encargo(colaborador, entrar):
    """P9 (criterio de aceptación): el colaborador con E26_001 asignado escribe en su diario y ve pasos y plazos; no ve
    honorarios, clientes, contabilidad ni otros expedientes."""
    from cerengest import obra

    app, con = colaborador[0], colaborador[1]
    e1 = con.execute("SELECT id FROM expedientes WHERE codigo = 'E26_001'").fetchone()[0]
    e2 = con.execute("SELECT id FROM expedientes WHERE codigo = 'E26_002'").fetchone()[0]
    c = como(app, entrar, "colab")
    t = _token(c, f"/encargos/{e1}/diario")
    r = c.post(f"/encargos/{e1}/diario", data={"_token": t, "clase": "visita", "texto": "Visita del colaborador"})
    assert r.status_code == 302 and obra.diario(con, e1)[0]["texto"] == "Visita del colaborador"
    html = c.get(f"/expedientes/{e1}?bloque=seguimiento").get_data(as_text=True)
    assert "Pasos (" in html and "Plazos (" in html and "Facturar al hacer un paso" not in html
    html = c.get("/encargos").get_data(as_text=True)
    assert "E26_001" in html and "E26_002" not in html
    assert c.get(f"/encargos/{e2}/diario").status_code in (403, 404)
    assert c.post(f"/encargos/{e2}/diario", data={"_token": t, "clase": "nota", "texto": "x"}).status_code in (403, 404)
    for ruta in ("/contabilidad", "/terceros", "/presupuestos"):
        assert c.get(ruta).status_code in (302, 403), ruta
    assert "Presupuestos y facturación" not in c.get(f"/expedientes/{e1}").get_data(as_text=True)
