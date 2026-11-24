"""P15, tarea 4: la vivienda afecta en la entidad de la persona, repartida entre la comunidad y su actividad, y su
traspaso desde la comunidad (una vez)."""

from __future__ import annotations

import io
import re

import pytest

from cerengest import documentos as docs
from cerengest import imputaciones as imp
from cerengest import modelos as md
from cerengest import operaciones as op
from cerengest import recibidos as rec
from cerengest import renta
from cerengest import terceros as ter
from cerengest import vivienda_traspaso as traspaso
from cerengest.terceros import DatoInvalido
from cerengest.web import crear_app, menu_para

NIF_COMUNIDAD, NIF_DAVID, NIF_MIGUEL = "B12345674", "12345678Z", "X1234567L"
YO = traspaso.TITULAR


def _token(html: str) -> str:
    return re.search(r'name="_token" value="([^"]+)"', html).group(1)


@pytest.fixture
def comunidad(con):
    docs.guardar_datos_estudio(con, nombre="Estudio de prueba C.B.", nif=NIF_COMUNIDAD)
    for nombre, nif in (("David", NIF_DAVID), ("Miguel", NIF_MIGUEL)):
        op.cambiar_bolsa(con, op.nuevo_socio(con, nombre, 50), nif=nif)
    rec.afectar_vivienda(con, "socio_david", "100", "20", "2026-01-01")
    rec.anotar_gasto_vivienda(con, "socio_david", "2026-02-01", "Luz enero", "suministro", 10000)     # deducible: 6 €
    rec.anotar_gasto_vivienda(con, "socio_david", "2026-03-01", "IBI", "inmueble", 50000)             # 100 €
    return con


@pytest.fixture
def yo(con_persona):
    docs.guardar_datos_estudio(con_persona, nombre="David Apellido", nif=NIF_DAVID)
    return con_persona


def _vincular(comunidad, persona, socio="socio_david"):
    imp.vincular_con_comunidad(persona, "Estudio de prueba C.B.", NIF_COMUNIDAD, imp.crear_vinculo(comunidad, socio))


# --- En la entidad de la persona ---------------------------------------------------------------------------------------

def test_reparto_del_despacho_entre_la_comunidad_y_la_actividad_propia(yo):
    rec.afectar_vivienda(yo, YO, "100", "20", "2026-01-01", None, "75")
    rec.anotar_gasto_vivienda(yo, YO, "2026-02-01", "Luz", "suministro", 10000)     # 20 % afecto × 30 %: 6 €
    rec.anotar_gasto_vivienda(yo, YO, "2026-03-01", "IBI", "inmueble", 50000)       # 20 %: 100 €
    filas = yo.execute("SELECT deducible_cent, deducible_comunidad_cent FROM gastos_vivienda ORDER BY fecha").fetchall()
    assert [tuple(f) for f in filas] == [(600, 450), (10000, 7500)]              # el 75 % para la comunidad
    [resumen] = rec.resumen_vivienda(yo, 2026)
    assert (resumen["deducible"], resumen["comunidad"]) == (10600, 7950)
    # nunca más que lo deducible: la misma superficie no se deduce dos veces
    assert all(f[1] <= f[0] for f in filas)
    # una afectación nueva cambia el reparto de los recibos siguientes, no de los ya anotados
    rec.afectar_vivienda(yo, YO, "100", "20", "2026-07-01", None, "0")
    rec.anotar_gasto_vivienda(yo, YO, "2026-08-01", "Luz", "suministro", 10000)
    assert yo.execute("SELECT deducible_comunidad_cent FROM gastos_vivienda WHERE fecha = '2026-08-01'"
                      ).fetchone()[0] == 0
    assert rec.resumen_vivienda(yo, 2026)[0]["comunidad"] == 7950


def test_datos_que_no_valen_en_la_entidad_de_la_persona(yo):
    with pytest.raises(DatoInvalido, match="de 0 a 100"):
        rec.afectar_vivienda(yo, YO, "100", "20", "2026-01-01", None, "120")
    with pytest.raises(DatoInvalido, match="de 0 a 100"):
        rec.afectar_vivienda(yo, YO, "100", "20", "2026-01-01", None, "mucho")
    with pytest.raises(DatoInvalido, match="la vivienda es la suya"):
        rec.afectar_vivienda(yo, "socio_david", "100", "20", "2026-01-01")
    rec.afectar_vivienda(yo, YO, "100", "20", "2026-01-01")                 # sin decir nada: todo para su actividad
    assert yo.execute("SELECT pct_comunidad FROM viviendas_afectas").fetchone()[0] == "0"


def test_la_vivienda_entra_en_el_130_y_en_la_renta(yo):
    cliente = ter.crear_tercero(yo, nombre="Cliente", es_cliente=1)
    op.apuntar(yo, "factura_emitida", {"fecha": "2026-02-10", "numero": "F26_001", "base": "10.000,00",
                                       "iva_pct": "21", "ret_pct": "0", "tercero": cliente})
    sin_vivienda = md.borrador(yo, "130", 2026, "1T").casillas["02"]
    rec.afectar_vivienda(yo, YO, "100", "20", "2026-01-01", None, "75")
    rec.anotar_gasto_vivienda(yo, YO, "2026-03-01", "IBI", "inmueble", 50000)       # 100 €: 75 comunidad, 25 propia
    con_vivienda = md.borrador(yo, "130", 2026, "1T").casillas["02"]
    # entran los 100 €, y la difícil justificación baja el 5 % de esos 100
    assert con_vivienda == sin_vivienda + 10000 - 500
    r = renta.resumen(yo, 2026)
    assert r["propia"]["vivienda"] == 2500 and r["atribuido"]["vivienda"] == 7500


def test_en_la_comunidad_no_cambia_nada_si_no_se_lleva(comunidad):
    filas = comunidad.execute("SELECT deducible_cent, deducible_comunidad_cent FROM gastos_vivienda ORDER BY fecha"
                              ).fetchall()
    assert [tuple(f) for f in filas] == [(600, 0), (10000, 0)]
    assert comunidad.execute("SELECT pct_comunidad FROM viviendas_afectas").fetchone()[0] is None
    assert traspaso.traspasada(comunidad, "socio_david") is None


# --- Traspaso desde la comunidad, una sola vez -------------------------------------------------------------------------

def test_llevar_la_vivienda_de_la_comunidad_a_la_entidad_del_socio(comunidad, yo, tmp_path):
    with pytest.raises(DatoInvalido, match="vincular la entidad"):
        traspaso.exportar(comunidad, "socio_david", tmp_path)
    _vincular(comunidad, yo)
    r = traspaso.exportar(comunidad, "socio_david", tmp_path)
    assert r["ruta"] == tmp_path / "imputaciones" / "vivienda_david.cgimp"
    assert (r["afectaciones"], r["gastos"]) == (1, 2) and b"IBI" not in r["ruta"].read_bytes()
    assert traspaso.traspasada(comunidad, "socio_david") is not None
    # en la comunidad ya no se anotan los suyos; los de otro socio, sí
    with pytest.raises(DatoInvalido, match="se lleva en su propia entidad"):
        rec.anotar_gasto_vivienda(comunidad, "socio_david", "2026-04-01", "Luz", "suministro", 5000)
    with pytest.raises(DatoInvalido, match="se lleva en su propia entidad"):
        rec.afectar_vivienda(comunidad, "socio_david", "100", "25", "2026-04-01")
    rec.afectar_vivienda(comunidad, "socio_miguel", "80", "10", "2026-01-01")
    assert comunidad.execute("SELECT count(*) FROM gastos_vivienda WHERE socio = 'socio_david'").fetchone()[0] == 2

    [archivo] = traspaso.en_carpeta(yo, tmp_path)
    assert (archivo["afectaciones"], archivo["gastos"], archivo["traida"]) == (1, 2, False)
    assert traspaso.importar_de_carpeta(yo, tmp_path, archivo["archivo"]) == {"afectaciones": 1, "gastos": 2}
    filas = yo.execute("SELECT socio, concepto, deducible_cent, deducible_comunidad_cent FROM gastos_vivienda"
                       " ORDER BY fecha").fetchall()
    assert [tuple(f) for f in filas] == [(YO, "Luz enero", 600, 600), (YO, "IBI", 10000, 10000)]
    assert yo.execute("SELECT socio, pct_comunidad FROM viviendas_afectas").fetchone()[:] == (YO, "100")
    # una sola vez: traerlo de nuevo no duplica nada
    assert traspaso.importar(yo, r["ruta"].read_bytes()) == {"afectaciones": 0, "gastos": 0}
    assert traspaso.en_carpeta(yo, tmp_path)[0]["traida"]
    assert yo.execute("SELECT count(*) FROM gastos_vivienda").fetchone()[0] == 2
    # y desde su entidad sigue anotando, con el reparto que tenga
    rec.anotar_gasto_vivienda(yo, YO, "2026-04-01", "Luz", "suministro", 10000)
    assert rec.resumen_vivienda(yo, 2026)[0]["deducible"] == 600 + 10000 + 600


def test_el_archivo_de_la_vivienda_de_un_socio_no_lo_abre_otro(comunidad, yo, tmp_path, _plantillas):
    from conftest import _abrir_copia

    otro, _ = _abrir_copia(_plantillas, "prueba_persona", tmp_path / "otro")
    try:
        docs.guardar_datos_estudio(otro, nombre="Miguel Apellido", nif=NIF_MIGUEL)
        _vincular(comunidad, yo)
        _vincular(comunidad, otro, "socio_miguel")
        r = traspaso.exportar(comunidad, "socio_david", tmp_path)
        with pytest.raises(DatoInvalido, match="no es para esta entidad"):
            traspaso.importar(otro, r["ruta"].read_bytes())
        assert traspaso.en_carpeta(otro, tmp_path) == []
        with pytest.raises(DatoInvalido, match="no hay nada que llevar"):
            traspaso.exportar(comunidad, "socio_miguel", tmp_path)
    finally:
        otro.close()


def test_cada_cosa_en_su_entidad(comunidad, yo, tmp_path):
    with pytest.raises(DatoInvalido, match="en la comunidad"):
        traspaso.exportar(yo, YO, tmp_path)
    with pytest.raises(DatoInvalido, match="entidad del socio"):
        traspaso.importar(comunidad, b"{}")
    _vincular(comunidad, yo)
    de_imputacion = imp.publicar(comunidad, "socio_david", 2026, "1T", tmp_path)["ruta"]
    with pytest.raises(DatoInvalido, match="no es el de la vivienda"):
        traspaso.importar(yo, de_imputacion.read_bytes())


# --- Pantallas -----------------------------------------------------------------------------------------------------------

def test_pantalla_de_la_vivienda_en_la_entidad_de_la_persona(yo, entrar):
    c = entrar(crear_app(yo))
    etiquetas = {o[0] for _, ops in menu_para({"contabilidad": 2, "configuracion": 2}, yo) for o in ops}
    assert "Gastos de la vivienda" in etiquetas
    r = c.get("/vivienda")
    assert r.status_code == 302 and r.headers["Location"].endswith("/persona/vivienda")
    html = c.get("/persona/vivienda").get_data(as_text=True)
    assert "Del despacho, para la comunidad" in html and "Aún no has dado de alta" in html
    t = _token(html)
    r = c.post("/persona/vivienda", data={"_token": t, "accion": "afectar", "m2_total": "100", "m2_afectos": "20",
                                          "pct_comunidad": "75", "desde": "2026-01-01"}, follow_redirects=True)
    assert "Vivienda afecta guardada" in r.get_data(as_text=True)
    r = c.post("/persona/vivienda", data={"_token": t, "accion": "gasto", "fecha": "2026-03-01", "concepto": "IBI",
                                          "clase": "inmueble", "importe": "500,00", "anio": "2026"},
               follow_redirects=True)
    html = r.get_data(as_text=True)
    assert "Recibo anotado" in html and "100,00 €" in html and "75,00 €" in html and "25,00 €" in html
    id_g = yo.execute("SELECT id FROM gastos_vivienda").fetchone()[0]
    r = c.post("/persona/vivienda", data={"_token": t, "accion": "anular", "gasto": id_g, "anio": "2026"},
               follow_redirects=True)
    assert "Recibo anulado" in r.get_data(as_text=True) and "Sin recibos en 2026" in r.get_data(as_text=True)
    assert c.post("/vivienda", data={"_token": t, "accion": "afectar"}).status_code == 404


def test_recibo_de_mi_vivienda_desde_la_bandeja(yo, entrar, tmp_path):
    raiz = tmp_path / "recibidos"
    c = entrar(crear_app(yo, carpeta_recibidos=raiz))
    rec.afectar_vivienda(yo, YO, "100", "20", "2026-01-01", None, "50")
    id_d = rec.anadir(yo, raiz, "luz.pdf", b"%PDF-1.4 recibo de la luz")
    html = c.get(f"/recibidos/{id_d}").get_data(as_text=True)
    assert "Recibo de mi vivienda" in html and "no es de CEREN" not in html
    rec.cambiar_tipo(yo, id_d, "vivienda", YO)
    html = c.get(f"/recibidos/{id_d}").get_data(as_text=True)
    assert "La mía" in html and "/persona/vivienda" in html
    r = c.post(f"/recibidos/{id_d}", data={"_token": _token(html), "accion": "vivienda", "socio": YO,
                                           "fecha": "2026-05-01", "concepto": "Luz mayo", "clase": "suministro",
                                           "importe": "100,00"}, follow_redirects=True)
    assert "Recibo anotado en los gastos de la vivienda" in r.get_data(as_text=True)
    assert yo.execute("SELECT deducible_cent, deducible_comunidad_cent FROM gastos_vivienda").fetchone()[:] == (600, 300)
    assert "Recibo de mi vivienda" in c.get("/recibidos?estado=validado").get_data(as_text=True)


def test_pantalla_de_la_comunidad_llevar_y_traer(comunidad, yo, entrar, tmp_path):
    carpeta = tmp_path / "exportaciones"
    c = entrar(crear_app(comunidad, carpeta_exportaciones=carpeta))
    html = c.get("/vivienda?socio=socio_david").get_data(as_text=True)
    assert "Llevar a su entidad" not in html                       # sin vincular no se ofrece
    _vincular(comunidad, yo)
    html = c.get("/vivienda?socio=socio_david").get_data(as_text=True)
    assert "Llevar a su entidad" in html
    r = c.post("/vivienda/llevar", data={"_token": _token(html), "socio": "socio_david"}, follow_redirects=True)
    html = r.get_data(as_text=True)
    assert "Archivo para su entidad en" in html and "se lleva en su propia entidad desde el" in html
    assert "Rehacer el archivo" in html
    r = c.post("/vivienda?socio=socio_david", data={"_token": _token(html), "accion": "gasto", "socio": "socio_david",
                                                    "fecha": "2026-06-01", "concepto": "Luz", "clase": "suministro",
                                                    "importe": "50"}, follow_redirects=True)
    assert "anótalo allí" in r.get_data(as_text=True)
    # el recibo de vivienda de ese socio ya no se ofrece en la bandeja de la comunidad
    id_d = rec.anadir(comunidad, tmp_path / "recibidos", "luz.pdf", b"%PDF-1.4 recibo de la luz")
    bandeja = entrar(crear_app(comunidad, carpeta_recibidos=tmp_path / "recibidos"))
    documento = bandeja.get(f"/recibidos/{id_d}").get_data(as_text=True)
    assert "Recibo de la vivienda de Miguel" in documento and "Recibo de la vivienda de David" not in documento

    cs = entrar(crear_app(yo, carpeta_exportaciones=carpeta))
    html = cs.get("/persona/vivienda").get_data(as_text=True)
    assert "Traer lo que se anotó en la comunidad" in html and "1 afectación(es) y 2 recibo(s)" in html
    r = cs.post("/persona/vivienda", data={"_token": _token(html), "accion": "traer",
                                           "de_carpeta": "vivienda_david.cgimp"}, follow_redirects=True)
    html = r.get_data(as_text=True)
    assert "Traído de la comunidad: 1 afectación(es) y 2 recibo(s)" in html and "ya traído" in html
    archivo = (carpeta / "imputaciones" / "vivienda_david.cgimp").read_bytes()
    r = cs.post("/persona/vivienda", content_type="multipart/form-data",
                data={"_token": _token(html), "accion": "traer", "archivo": (io.BytesIO(archivo), "vivienda.cgimp")},
                follow_redirects=True)
    assert "Ya estaba todo traído" in r.get_data(as_text=True)


def test_llevar_la_vivienda_es_cosa_de_socios(comunidad, entrar):
    from cerengest import usuarios as us
    from test_permisos import como

    us.crear(comunidad, "gestoria", "Asesoría", "asesoria")
    us.crear(comunidad, "otro", "Otro socio", "socio")
    us.cambiar(comunidad, "gestoria", niveles={"contabilidad": 2, "impuestos": 1})
    c = como(crear_app(comunidad), entrar, "gestoria")
    t = _token(c.get("/mi-contrasena").get_data(as_text=True))
    assert c.post("/vivienda/llevar", data={"_token": t, "socio": "socio_david"}).status_code == 403
