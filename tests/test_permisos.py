"""Autorización de la web por módulo y por expediente (P2)."""

import re

import pytest

from cerengest import usuarios as us
from cerengest.web import crear_app, permisos


def _token(cliente, url="/quien"):
    return re.search(r'name="_token" value="([^"]+)"', cliente.get(url).get_data(as_text=True)).group(1)


@pytest.fixture
def demo(tmp_path, copia_demo):
    con, _ = copia_demo(tmp_path / "datos")
    app = crear_app(con, carpeta_recibidos=tmp_path / "recibidos", carpeta_documentos=tmp_path / "expedientes",
                    carpeta_plantillas=tmp_path / "plantillas")   # crea «david» (socio)
    app.testing = True
    yield app, con
    con.close()


def como(app, entrar, usuario):
    """Cliente con la sesión abierta y el usuario elegido en «¿Quién eres?»."""
    app.testing = True
    app.config["SERVER_NAME"] = "127.0.0.1"
    c = app.test_client()
    assert c.get(f"/entrar?c={app.config['NUEVO_CODIGO']()}").status_code == 302
    r = c.post("/quien", data={"_token": _token(c), "usuario": usuario})
    assert r.status_code == 302, r.status_code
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
    assert c.post(f"/documentos/{d['doc_ajeno']}/abrir", data={"_token": t}).status_code == 404
    presupuesto_ajeno = con.execute("SELECT id FROM presupuestos WHERE expediente_id = ?", (d["e2"],)).fetchone()[0]
    assert c.get(f"/presupuestos/{presupuesto_ajeno}").status_code == 403      # sin honorarios
    # fuera de su módulo: nada de contabilidad, configuración ni clientes, ni por dirección escrita
    for url in ["/contabilidad", "/terceros", "/terceros/buscar?q=a", "/estudio", "/equipo", "/presupuestos",
                "/contabilidad/modelos", "/recibidos", "/este-equipo", "/tecnicos"]:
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
    c = entrar(app)     # David, el único socio
    c.post("/quien", data={"_token": _token(c), "usuario": "david"})
    ficha = c.get(f"/expedientes/{d['e2']}").get_data(as_text=True)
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
