"""P20, parte 1 (tarea 4): hoja del día para el móvil, un solo archivo y, de partida, sin cifras económicas."""

import re
from datetime import date

import pytest

from cerengest import entidad, hoja_dia
from cerengest import expedientes as exp
from cerengest import seguimiento as seg
from cerengest.terceros import DatoInvalido
from cerengest.web import crear_app
from test_agenda_fuentes import HOY, anotar, con_dinero, estudio, hito  # noqa: F401  (fixtures y ayudas)
from test_permisos import como


@pytest.fixture
def lleno(con_dinero):  # noqa: F811
    """Agenda con algo de cada clase alrededor del lunes 4/05/2026, más facturas, gastos y un hito con importe."""
    d = con_dinero
    con, e1, e2 = d["con"], d["e1"], d["e2"]
    exp.cambiar_planificacion(con, e1, fecha_entrega="2026-05-06", responsable_id=d["ana"])
    exp.cambiar_planificacion(con, e2, fecha_entrega="2026-06-20")
    anotar(con, "Reunión con el promotor", "2026-05-04", hora="10:00", expediente=e1)
    anotar(con, "Visita a la nave", "2026-05-07", clase="visita", expediente=e2)
    anotar(con, "Pedir el geotécnico", "2026-05-12", clase="tarea", expediente=e1)
    anotar(con, "Tarea ya hecha", "2026-05-02", clase="tarea", estado="hecha")
    anotar(con, "Llamar al notario", "2026-04-28", clase="llamada")                  # atrasada
    anotar(con, "Recordatorio privado de David", "2026-05-04", clase="recordatorio", visibilidad="privado")
    seg.crear_plazo(con, e1, "licencia", "Caduca la licencia de obras", "2026-06-10")
    seg.crear_plazo(con, e2, "visado", "Visado del proyecto de la nave", "2026-05-25")
    hito(con, e1, "Proyecto básico", 320000, "2026-05-05")
    return d


def _hoja(d, usuario, **kw):
    return hoja_dia.html(hoja_dia.datos(d["con"], usuario, hoy=HOY, **kw))


def test_un_solo_archivo_sin_nada_de_fuera_y_sin_cifras(lleno, tmp_path):
    con = lleno["con"]
    ruta = hoja_dia.generar(con, "david", tmp_path / "exportaciones", hoy=HOY)
    assert ruta == tmp_path / "exportaciones" / "Informes" / entidad.info(con).id / "hoja_del_dia_david.html"
    html = ruta.read_text(encoding="utf-8")
    # Funciona sin conexión: estilos dentro, ningún programa, imagen ni dirección de fuera.
    assert "<style>" in html and 'name="viewport"' in html
    for prohibido in ("<script", "<link", "<img", "<iframe", "src=", "href=", "http://", "https://", "url(", "@import"):
        assert prohibido not in html, prohibido
    # Lo de hoy, la semana, lo atrasado, tareas, plazos y encargos en curso.
    assert "lunes 4 de mayo de 2026" in html and "Reunión con el promotor" in html and "10:00" in html
    assert "Recordatorio privado de David" in html
    assert "Visita a la nave" in html and "jueves 7 de mayo de 2026" in html
    assert "Entrega · E26_001 Vivienda en Segovia" in html
    assert "Llamar al notario" in html and "atrasado" in html
    assert "Pedir el geotécnico" in html and "Tarea ya hecha" not in html.split("<h2>Tareas</h2>")[1]
    assert "Caduca la licencia de obras" in html and "Visado del proyecto de la nave" in html
    encargos = html.split("<h2>Encargos en curso</h2>")[1]
    assert "E26_001" in encargos and "Entrega: 06/05/2026" in encargos and "E26_002" in encargos
    # Ninguna cifra económica: ni importes, ni el hito, ni cobros, ni pagos, ni saldos.
    assert "€" not in html and "Proyecto básico" not in html and "F26_001" not in html
    assert "Comunidad Calle Ancha 3" not in html and "Aparejadora" not in html and "Saldo" not in html
    assert "no lleva cifras económicas" in html and "sin el cifrado de CerenGEST" in html
    # Se rehace con el botón: sustituye a la anterior y no deja restos.
    anotar(con, "Añadida después", "2026-05-04")
    assert hoja_dia.generar(con, "david", tmp_path / "exportaciones", hoy=HOY) == ruta
    assert "Añadida después" in ruta.read_text(encoding="utf-8")
    assert [p.name for p in ruta.parent.iterdir()] == ["hoja_del_dia_david.html"]


def test_las_cifras_solo_si_un_socio_las_pide(lleno):
    html = _hoja(lleno, "david", con_cifras=True)
    cifras = html.split("<h2>Cifras</h2>")[1]
    assert re.search(r"Saldo en bancos<strong>1\.210,00 €</strong>", cifras)
    assert re.search(r"Pendiente de cobro<strong>2\.420,00 €</strong>", cifras)
    assert re.search(r'De ello, vencido<strong class="rojo">1\.210,00 €</strong>', cifras)
    assert "F26_001 · Comunidad Calle Ancha 3" in cifras and "Vence el 10/05/2026" in cifras
    assert "F26_002" in cifras and "Venció el 20/04/2026" in cifras and "F26_003" not in cifras     # la cobrada
    assert "lleva cifras económicas y no va cifrada" in html
    assert "Facturar hito: Proyecto básico (3.200 €)" in html and "Vence la factura F26_001" in html
    for usuario in ("ana", "colab"):
        with pytest.raises(DatoInvalido, match="Solo un socio"):
            hoja_dia.datos(lleno["con"], usuario, con_cifras=True, hoy=HOY)


def test_cada_uno_solo_lo_que_ve(lleno):
    ana = _hoja(lleno, "ana")
    assert "Reunión con el promotor" in ana and "Recordatorio privado de David" not in ana and "€" not in ana
    colab = _hoja(lleno, "colab")                      # solo E26_001 (y lo general del estudio, como en su agenda)
    assert "Reunión con el promotor" in colab and "Caduca la licencia de obras" in colab
    for ajeno in ("Visita a la nave", "E26_002", "Nave en Ávila", "Visado del proyecto de la nave",
                  "Recordatorio privado", "€", "Proyecto básico"):
        assert ajeno not in colab, ajeno
    with pytest.raises(DatoInvalido):
        hoja_dia.datos(lleno["con"], "nadie", hoy=HOY)


def test_lo_escrito_por_las_personas_va_escapado_y_la_ruta_no_se_sale(lleno, tmp_path):
    con = lleno["con"]
    anotar(con, "<script>alert('x')</script><img src=x>", "2026-05-04")
    html = _hoja(lleno, "david")
    assert "<script" not in html and "<img" not in html and "&lt;script&gt;" in html
    for malo in ("../david", "David", "", "a/b"):
        with pytest.raises(DatoInvalido):
            hoja_dia.ruta(con, tmp_path, malo)
    with pytest.raises(DatoInvalido, match="carpeta de exportaciones"):
        hoja_dia.generar(con, "david", None, hoy=HOY)


def _token(html: str) -> str:
    return re.search(r'name="_token" value="([^"]+)"', html).group(1)


def test_pantalla_y_boton(lleno, tmp_path, entrar):
    con = lleno["con"]
    exportaciones = tmp_path / "exportaciones"
    app = crear_app(con, carpeta_exportaciones=exportaciones, carpeta_recibidos=tmp_path / "recibidos")
    s = como(app, entrar, "david")
    html = s.get("/agenda/hoja").get_data(as_text=True)
    assert "Todavía no se ha hecho" in html and 'name="cifras"' in html and "sin el cifrado de CerenGEST" in html
    assert not exportaciones.exists()                                     # el GET no escribe
    t = _token(html)
    assert s.post("/agenda/hoja", data={}).status_code == 403            # sin _token
    assert s.post("/agenda/hoja", data={"_token": t}).status_code == 302
    ruta = hoja_dia.ruta(con, exportaciones, "david")
    assert "€" not in ruta.read_text(encoding="utf-8")                    # sin marcar la casilla, sin cifras
    html = s.get("/agenda/hoja").get_data(as_text=True)
    assert "Hoja del día hecha" in html and "Rehacer la hoja del día" in html and "Hecha por última vez" in html
    assert s.post("/agenda/hoja", data={"_token": t, "cifras": "1"}).status_code == 302
    assert "Saldo en bancos" in ruta.read_text(encoding="utf-8")
    assert s.post("/agenda/hoja", data={"_token": t}).status_code == 302  # la casilla no se queda puesta
    assert "Saldo en bancos" not in ruta.read_text(encoding="utf-8")
    # La empleada y el colaborador (agenda en consulta) hacen la suya; nunca con cifras.
    for usuario in ("ana", "colab"):
        c = como(app, entrar, usuario)
        html = c.get("/agenda/hoja").get_data(as_text=True)
        assert 'name="cifras"' not in html and "fieldset disabled" not in html
        assert c.post("/agenda/hoja", data={"_token": t, "cifras": "1"}).status_code == 403
        assert not hoja_dia.ruta(con, exportaciones, usuario).exists()
        assert c.post("/agenda/hoja", data={"_token": t}).status_code == 302
        propia = hoja_dia.ruta(con, exportaciones, usuario).read_text(encoding="utf-8")
        assert "€" not in propia and "Saldo" not in propia
    assert "Saldo en bancos" not in ruta.read_text(encoding="utf-8")      # y no tocan la del socio


def test_dinero_sin_float():
    assert hoja_dia._euros(121000) == "1.210,00 €" and hoja_dia._euros(-5) == "-0,05 €"
    assert hoja_dia._euros(123456789) == "1.234.567,89 €" and hoja_dia._dia_largo(date(2026, 5, 4)).startswith("lunes")
