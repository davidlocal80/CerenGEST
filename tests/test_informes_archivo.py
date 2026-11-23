"""P12, tarea 4: informes en archivo (HTML sin conexión y Excel), a mano por un socio o una vez al día si se activa."""

import json
from datetime import date

import pytest
from openpyxl import load_workbook

from cerengest import entidad, equipo
from cerengest import informes_archivo as ia
from cerengest import seguimiento as seg
from cerengest import usuarios as us
from cerengest.terceros import DatoInvalido
from cerengest.web import crear_app
from test_agenda_fuentes import HOY, con_dinero, estudio  # noqa: F401  (fixtures)
from test_permisos import _token, como


@pytest.fixture(autouse=True)
def equipo_propio(tmp_path, monkeypatch):
    """Cada prueba con su `equipo.json`: el ajuste de los informes es de cada equipo."""
    monkeypatch.setenv("CERENGEST_EQUIPO", str(tmp_path / "equipo.json"))


def test_seis_html_sin_nada_de_fuera_y_un_excel(con_dinero, tmp_path):  # noqa: F811
    con, e1 = con_dinero["con"], con_dinero["e1"]
    seg.guardar_rc(con, e1, {"anio": "2026", "pem_cent": 245000, "municipio": "Segovia", "coautoria_pct": "50",
                             "superficie": "186,40", "uso": "Residencial"})
    destino = ia.generar(con, tmp_path / "exportaciones", hoy=HOY)
    assert destino == tmp_path / "exportaciones" / "Informes" / entidad.info(con).id
    assert sorted(p.name for p in destino.iterdir()) == sorted([*(f"{k}.html" for k in ia.INFORMES), "informes.xlsx"])
    for informe, titulo in ia.INFORMES.items():
        html = (destino / f"{informe}.html").read_text(encoding="utf-8")
        # Se abre sin conexión: estilos dentro, ningún programa, imagen, enlace ni dirección de fuera.
        assert "<style>" in html and 'name="viewport"' in html and f"<h1>{titulo}</h1>" in html
        for prohibido in ("<script", "<link", "<img", "<iframe", "<a ", "src=", "href=", "http://", "https://", "url(",
                          "@import"):
            assert prohibido not in html, (informe, prohibido)
        assert "sin el cifrado de CerenGEST" in html and "04/05/2026" in html
    panel = (destino / "panel_del_estudio.html").read_text(encoding="utf-8")
    assert "2.420,00 €" in panel and "<svg" in panel and "Carga de trabajo" in panel       # pendiente de cobro
    cobros = (destino / "pendiente_de_cobro.html").read_text(encoding="utf-8")
    assert "F26_001" in cobros and "F26_002" in cobros and "Comunidad Calle Ancha 3" in cobros and "F26_003" not in cobros
    tesoreria = (destino / "prevision_de_tesoreria.html").read_text(encoding="utf-8")
    assert "Próximas 12 semanas" in tesoreria and "Facturas por cobrar" in tesoreria
    assert "Modelo 303" in (destino / "iva_del_trimestre.html").read_text(encoding="utf-8")
    rc = (destino / "obras_para_la_rc.html").read_text(encoding="utf-8")
    assert "Segovia" in rc and "2.450,00 €" in rc and "186,40" in rc and "Obras de 2025" in rc
    # El Excel: una hoja por informe, con los importes al céntimo.
    libro = load_workbook(destino / "informes.xlsx")
    assert libro.sheetnames == ["Panel del estudio", "Pendiente de cobro", "Previsión de tesorería", "IVA del trimestre",
                                "Carga de trabajo", "Obras RC 2026", "Obras RC 2025"]
    valores = {f[0]: f[1] for f in libro["Panel del estudio"].iter_rows(values_only=True)}
    assert valores["Pendiente de cobro (€)"] == 2420 and valores["De ello, vencido (€)"] == 1210
    filas = list(libro["Pendiente de cobro"].iter_rows(values_only=True))
    assert [f[1] for f in filas[1:-1]] == ["F26_002", "F26_001"] and filas[-1] == ("Total", None, None, None, None, 2420)
    assert libro["Obras RC 2026"]["C2"].value == "Segovia"
    # Rehacerlos sustituye a los anteriores y no deja restos.
    ia.generar(con, tmp_path / "exportaciones", hoy=HOY)
    assert len(list(destino.iterdir())) == 7 and not list(destino.glob("*.tmp"))


def test_lo_escrito_a_mano_va_escapado(con_dinero, tmp_path):  # noqa: F811
    con = con_dinero["con"]
    con.execute("UPDATE terceros SET nombre = '<b>Cliente</b> & hijos' WHERE es_cliente = 1")
    html = ia.html("pendiente_de_cobro", ia.datos(con, HOY))
    assert "&lt;b&gt;Cliente&lt;/b&gt; &amp; hijos" in html and "<b>Cliente" not in html
    with pytest.raises(DatoInvalido):
        ia.html("otro", ia.datos(con, HOY))
    with pytest.raises(DatoInvalido, match="exportaciones"):
        ia.generar(con, None, hoy=HOY)


def test_una_vez_al_dia_solo_si_esta_activado(con_dinero, tmp_path):  # noqa: F811
    con = con_dinero["con"]
    carpeta = tmp_path / "exportaciones"
    assert ia.hacer_si_toca(con, carpeta, HOY) is None and not carpeta.exists()          # de partida, apagado
    ia.activar_diarios(con, True)
    assert ia.diarios_activos(con) and ia.estado(con, carpeta)["diarios"]
    destino = ia.hacer_si_toca(con, carpeta, HOY)
    panel = destino / "panel_del_estudio.html"
    assert panel.is_file()
    panel.unlink()
    assert ia.hacer_si_toca(con, carpeta, HOY) is None and not panel.exists()            # hoy ya se hicieron
    assert ia.hacer_si_toca(con, carpeta, date(2026, 5, 5)) == destino and panel.is_file()   # al día siguiente, sí
    assert ia.hacer_si_toca(con, None, date(2026, 5, 6)) is None                         # sin carpeta, nada
    # Un equipo con acceso limitado no tiene los datos del estudio entero: nunca.
    con.execute("INSERT OR REPLACE INTO metadatos (clave, valor) VALUES (?, '1')", (entidad.ACCESO_LIMITADO,))
    assert ia.hacer_si_toca(con, carpeta, date(2026, 5, 6)) is None
    con.execute("DELETE FROM metadatos WHERE clave = ?", (entidad.ACCESO_LIMITADO,))
    # Es un ajuste de este equipo (equipo.json), por entidad; no va a la base ni se sincroniza.
    guardado = json.loads(equipo.archivo().read_text(encoding="utf-8"))["informes"]
    assert guardado["diarios"] == [entidad.info(con).id] and guardado["hechos"][entidad.info(con).id] == "2026-05-05"
    ia.activar_diarios(con, False)
    assert not ia.diarios_activos(con) and ia.hacer_si_toca(con, carpeta, date(2026, 5, 7)) is None


def test_al_abrir_la_entidad_un_fallo_no_impide_entrar(con_dinero, tmp_path, monkeypatch):  # noqa: F811
    from cerengest.web.lanzador import Lanzador

    con = con_dinero["con"]
    avisos = []
    lanzador = Lanzador({"datos": tmp_path / "datos", "copias": None, "copias2": None,
                         "exportaciones": tmp_path / "exportaciones"}, avisar=avisos.append)
    ia.activar_diarios(con, True)
    lanzador._informes_del_dia(con)
    assert (tmp_path / "exportaciones" / "Informes" / entidad.info(con).id / "informes.xlsx").is_file()
    assert avisos and avisos[0].startswith("Informes en archivo del día")
    monkeypatch.setattr(ia, "hacer_si_toca", lambda *a, **k: 1 / 0)
    lanzador._informes_del_dia(con)                                                      # no lanza
    assert "No se han podido rehacer" in avisos[-1]


@pytest.fixture
def web(tmp_path, copia_demo):
    con, _ = copia_demo(tmp_path / "datos")
    yield crear_app(con, carpeta_exportaciones=tmp_path / "exportaciones"), con, tmp_path
    con.close()


def test_pantalla_boton_y_solo_socios(web, entrar):
    app, con, tmp_path = web
    c = como(app, entrar, "david")
    cambios = con.execute("SELECT count(*) FROM sync_cambios").fetchone()[0]
    html = c.get("/panel/informes").get_data(as_text=True)
    assert "todavía no" in html and "sin el cifrado de CerenGEST" in html and "solo se rehacen con el botón" in html
    r = c.post("/panel/informes", data={"_token": _token(c, "/panel/informes")})
    assert r.status_code == 302
    destino = tmp_path / "exportaciones" / "Informes" / "demo"
    assert len(list(destino.glob("*.html"))) == 6 and (destino / "informes.xlsx").is_file()
    assert "todavía no" not in c.get("/panel/informes").get_data(as_text=True)
    # Activarlo en «Este equipo», con el aviso delante.
    equipo_html = c.get("/este-equipo").get_data(as_text=True)
    assert "Informes en archivo" in equipo_html and "sin el cifrado de CerenGEST" in equipo_html
    r = c.post("/este-equipo/informes", data={"_token": _token(c, "/este-equipo"), "diarios": "1"})
    assert r.status_code == 302 and ia.diarios_activos(con)
    assert "se rehacen solos una vez al día" in c.get("/panel/informes").get_data(as_text=True)
    c.post("/este-equipo/informes", data={"_token": _token(c, "/este-equipo")})
    assert not ia.diarios_activos(con)
    assert con.execute("SELECT count(*) FROM sync_cambios").fetchone()[0] == cambios     # nada de esto toca la base
    # Quien no es socio ve el estado, pero ni los hace ni los activa (aunque tenga «paneles» y «configuración» en edición).
    us.crear(con, "ana", "Ana", "empleado", niveles={"paneles": 2, "configuracion": 2})
    ana = como(app, entrar, "ana")
    html = ana.get("/panel/informes").get_data(as_text=True)
    assert 'fieldset disabled class="consulta"' in html
    t = _token(ana, "/panel/informes")
    assert ana.post("/panel/informes", data={"_token": t}).status_code == 403
    assert ana.post("/este-equipo/informes", data={"_token": t, "diarios": "1"}).status_code == 403
    assert not ia.diarios_activos(con)
    assert ">Informes en archivo</h2>" not in ana.get("/este-equipo").get_data(as_text=True)
