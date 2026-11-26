"""P27: menú reordenado (agenda con ausencias, obras juntas, paneles con lo que se mira y un área de importación de
datos) y operaciones habituales a la vista. Cambiar de sitio una pantalla no cambia su dirección, su módulo ni sus
permisos: solo por dónde se llega."""

import re

import pytest

from cerengest import modulos, persona
from cerengest import usuarios as us
from cerengest.web import AREAS, area_de, crear_app, menu_para, opcion_activa
from cerengest.web.permisos import modulo_de
from test_permisos import como

H = {"Host": "127.0.0.1"}


@pytest.fixture
def web(tmp_path, copia_demo, entrar):
    con, rec = copia_demo(tmp_path / "datos")
    app = crear_app(con, rec, carpeta_recibidos=tmp_path / "recibidos")
    yield app, con, entrar
    con.close()


def _menu(con, usuario, entidad=True) -> dict:
    return {area: [o[0] for o in ops] for area, ops in menu_para(us.permisos(con, usuario), con if entidad else None)}


def test_menu_de_un_socio(web):
    _, con, _ = web
    menu = _menu(con, "david")
    assert list(menu) == ["Gestión", "Encargos", "Importación de datos", "Contabilidad", "Paneles", "Configuración"]
    assert menu["Gestión"] == ["Inicio", "Agenda", "Expedientes", "Presupuestos", "Clientes y proveedores", "Horas",
                               "Personal y nóminas", "Ayuda"]
    assert menu["Encargos"] == ["Control de encargos", "Tareas", "Planificación", "Obras", "Ayuda"]
    assert menu["Importación de datos"] == ["Desde el móvil", "Correos", "Chats de WhatsApp", "Extractos del banco",
                                            "Facturas y tickets recibidos", "Propuestas de Claude", "Ayuda"]
    assert menu["Contabilidad"][:5] == ["Operaciones", "Movimientos", "IVA por tipos y libros",
                                        "Bienes y amortizaciones", "Libros para el asesor"]
    assert "Cierre del ejercicio" not in menu["Contabilidad"] and "Gastos de la vivienda" not in menu["Contabilidad"]
    assert menu["Paneles"] == ["Panel del estudio", "Resumen de la contabilidad", "Rentabilidad", "Comercial",
                               "Currículum de proyectos", "Preguntar a los datos", "Informes en archivo", "Ayuda"]
    assert "Calibración" in menu["Configuración"] and "Personal y nóminas" not in menu["Configuración"]


def test_menu_de_un_colaborador(web):
    """Agenda, expedientes, horas y seguimiento de sus encargos: ni contabilidad, ni clientes, ni personal, ni
    importación de correos o bancos."""
    _, con, _ = web
    us.crear(con, "colab", "Colaborador", "colaborador")
    menu = _menu(con, "colab")
    assert menu["Gestión"] == ["Inicio", "Agenda", "Expedientes", "Horas", "Ayuda"]
    assert menu["Encargos"] == ["Control de encargos", "Tareas", "Planificación", "Obras", "Ayuda"]
    assert menu["Importación de datos"] == ["Desde el móvil", "Ayuda"]          # la guía es de todos
    assert "Contabilidad" not in menu and "Configuración" not in menu
    assert "Comercial" not in menu.get("Paneles", []) and "Resumen de la contabilidad" not in menu.get("Paneles", [])


def test_menu_de_una_persona_fisica(con_persona):
    con = con_persona
    from cerengest.web import crear_app

    crear_app(con)                      # crea el primer usuario
    socio = con.execute("SELECT id FROM usuarios WHERE perfil = 'socio' LIMIT 1").fetchone()[0]
    menu = _menu(con, socio)
    assert "Gastos de la vivienda" in menu["Contabilidad"] and menu["Contabilidad"][0] == "Operaciones"
    assert "Economía personal" in menu and "Encargos" in menu
    assert "Extractos del banco" in menu["Importación de datos"]
    # Solo economía personal (P24): ni expedientes ni encargos; el banco y los tickets, en Importación de datos.
    modulos.guardar(con, modulos.de_partida("economia"))
    menu = _menu(con, socio)
    assert "Encargos" not in menu and "Expedientes" not in menu["Gestión"]
    assert {"Extractos del banco", "Facturas y tickets recibidos"} <= set(menu["Importación de datos"])


@pytest.mark.parametrize("url, area, opcion, modulo", [
    ("/agenda/ausencias", "Gestión", "Agenda", "agenda"),
    ("/horas", "Gestión", "Horas", "horas"),
    ("/horas/jornada", "Gestión", "Horas", "horas"),
    ("/personal", "Gestión", "Personal y nóminas", "personal"),
    ("/personal/tablas", "Gestión", "Personal y nóminas", "personal"),
    ("/encargos/obras", "Encargos", "Obras", "obra"),
    ("/encargos/rc", "Encargos", "Obras", "obra"),
    ("/fotos", "Encargos", "Obras", "documentos"),
    ("/movil", "Importación de datos", "Desde el móvil", None),
    ("/correos", "Importación de datos", "Correos", "documentos"),
    ("/whatsapp", "Importación de datos", "Chats de WhatsApp", "documentos"),
    ("/contabilidad/bancos", "Importación de datos", "Extractos del banco", "bancos"),
    ("/recibidos", "Importación de datos", "Facturas y tickets recibidos", "recibidas"),
    ("/claude", "Importación de datos", "Propuestas de Claude", "claude"),
    ("/contabilidad", "Contabilidad", "Operaciones", "contabilidad"),
    ("/contabilidad/cierre", "Contabilidad", "Libros para el asesor", "contabilidad"),
    ("/contabilidad/resumen", "Paneles", "Resumen de la contabilidad", "contabilidad"),
    ("/oportunidades", "Paneles", "Comercial", "honorarios"),
    ("/panel/comercial", "Paneles", "Comercial", "paneles"),
    ("/curriculum", "Paneles", "Currículum de proyectos", "expedientes"),
    ("/calibracion", "Configuración", "Calibración", "honorarios"),
])
def test_cada_pantalla_en_su_direccion_de_siempre_y_en_su_sitio_nuevo(web, url, area, opcion, modulo):
    app, _, entrar = web
    c = como(app, entrar, "david")
    r = c.get(url, headers=H)
    assert r.status_code == 200, url
    endpoint = app.url_map.bind("127.0.0.1").match(url)[0]
    assert (area_de(endpoint), opcion_activa(endpoint)) == (area, opcion)
    assert modulo_de(endpoint) == modulo                                     # el módulo de siempre
    html = r.get_data(as_text=True).replace("\n", "")
    assert f'class="activo">{area}</a>' in html and f'class="activo">{opcion}</a>' in html


def test_las_pestanas_nuevas(web):
    app, _, entrar = web
    c = como(app, entrar, "david")

    def pestanas(url):
        nav = re.search(r'<nav class="pestanas pestanas-menu".*?</nav>', c.get(url).get_data(as_text=True), re.S)
        return re.findall(r">([^<]+)</a>", nav.group(0)) if nav else []

    assert pestanas("/agenda/ausencias") == ["Calendario", "Hoja del día", "Ausencias y vacaciones"]
    assert pestanas("/horas/jornada") == ["Partes de horas", "Registro de jornada"]
    assert pestanas("/fotos") == ["Diario de obra", "Obras para el seguro de RC", "Fotos de obra"]
    assert pestanas("/contabilidad/cierre") == ["Libro diario", "Mayor, sumas y saldos", "Cierre del ejercicio"]


def test_un_colaborador_no_abre_lo_que_no_tenia(web):
    """Los permisos no cambian: lo que no veía antes sigue dando 403 desde su sitio nuevo."""
    app, con, entrar = web
    us.crear(con, "colab", "Colaborador", "colaborador")
    c = como(app, entrar, "colab")
    for url in ("/contabilidad/resumen", "/contabilidad/bancos", "/correos", "/personal", "/calibracion", "/oportunidades"):
        assert c.get(url, headers=H).status_code == 403, url
    assert c.get("/encargos/obras", headers=H).status_code == 200


# --- Operaciones habituales -------------------------------------------------------------------------------------------

def _habituales_y_mas(html):
    habituales = re.search(r'<div class="operaciones habituales">(.*?)</div>', html, re.S).group(1)
    mas = re.search(r'<details class="mas-operaciones".*?</details>', html, re.S).group(0)
    nombres = lambda trozo: re.findall(r'class="op"[^>]*>([^<]+)</a>', trozo)
    return nombres(habituales), nombres(mas)


def test_operaciones_habituales_y_mas_operaciones(web):
    app, con, entrar = web
    html = como(app, entrar, "david").get("/contabilidad", headers=H).get_data(as_text=True)
    habituales, mas = _habituales_y_mas(html)
    assert habituales == ["Factura emitida", "Gasto con factura", "Gasto sin factura", "Cobro de una factura",
                          "Traspaso entre bancos", "Reparto o retirada de un socio"]
    assert "<summary>Más operaciones</summary>" in html and 'class="mas-operaciones" open' not in html
    assert not set(habituales) & set(mas)
    assert {"Pago del IVA (modelo 303)", "Nómina del mes", "Préstamo recibido", "Aportación de un socio"} <= set(mas)
    ofrecidas = {t["nombre"] for t in persona.tipos_operacion(con).values() if t.get("pantalla") != "internacional"}
    assert set(habituales) | set(mas) == ofrecidas                      # ninguna se pierde
    # El resumen ya no está aquí: está en Paneles.
    assert "Bolsas en" not in html and "Cobros esperados" not in html


def test_operaciones_habituales_de_una_persona(con_persona, entrar):
    c = entrar(crear_app(con_persona))
    habituales, mas = _habituales_y_mas(c.get("/contabilidad", headers=H).get_data(as_text=True))
    tipos = persona.tipos_operacion(con_persona)
    assert persona.habituales(con_persona) == ("gasto_personal", "ingreso_personal", "traspaso", "es_de_la_comunidad")
    assert habituales == [tipos[t]["nombre"] for t in persona.habituales(con_persona)]
    assert "Factura emitida" in mas and "Reparto o retirada de un socio" not in mas + habituales


def test_resumen_de_la_contabilidad_en_paneles(web):
    app, con, entrar = web
    c = como(app, entrar, "david")
    html = c.get("/contabilidad/resumen?anio=2026", headers=H).get_data(as_text=True)
    assert "Resumen de la contabilidad" in html and "Bolsas en" in html and "Cobros esperados" in html
    assert c.get("/contabilidad/resumen?anio=x", headers=H).status_code == 404
    # La asesoría (contabilidad, sin paneles) lo sigue viendo, como antes en «Resumen y operaciones».
    us.crear(con, "gestoria", "Asesoría", "asesoria")
    assert como(app, entrar, "gestoria").get("/contabilidad/resumen", headers=H).status_code == 200
