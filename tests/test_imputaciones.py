"""P15, tarea 2: la comunidad publica la imputación de cada socio y la entidad del socio la trae (solo lectura)."""

from __future__ import annotations

import io
import re

import pytest
from sqlcipher3 import dbapi2 as sqlcipher

from cerengest import documentos as docs
from cerengest import imputaciones as imp
from cerengest import modelos as md
from cerengest import operaciones as op
from cerengest import terceros as ter
from cerengest import usuarios as us
from cerengest.terceros import DatoInvalido
from cerengest.web import crear_app

NIF_COMUNIDAD, NIF_DAVID, NIF_MIGUEL = "B12345674", "12345678Z", "X1234567L"


def _token(html: str) -> str:
    return re.search(r'name="_token" value="([^"]+)"', html).group(1)


@pytest.fixture
def comunidad(con):
    docs.guardar_datos_estudio(con, nombre="Estudio de prueba C.B.", nif=NIF_COMUNIDAD)
    op.nuevo_banco(con, "Arquia")
    for nombre, nif in (("David", NIF_DAVID), ("Miguel", NIF_MIGUEL)):
        codigo = op.nuevo_socio(con, nombre, 50)
        op.cambiar_bolsa(con, codigo, nif=nif, nombre_fiscal=f"Apellido Apellido {nombre}")
    cliente = ter.crear_tercero(con, nombre="Cliente", es_cliente=1)
    op.apuntar(con, "factura_emitida", {"fecha": "2026-05-04", "numero": "F26_001", "base": "2.000,00",
                                        "iva_pct": "21", "ret_pct": "15", "tercero": cliente})
    op.apuntar(con, "factura_emitida", {"fecha": "2026-02-10", "numero": "F26_002", "base": "1.000,00",
                                        "iva_pct": "21", "ret_pct": "0", "tercero": cliente})
    _gasto(con, "2026-03-01", "400,00")
    op.apuntar(con, "socio_retira", {"fecha": "2026-06-01", "socio": "socio_david", "importe": "300,00",
                                     "banco": "banco_arquia"})
    return con


def _gasto(con, fecha, base):
    op.apuntar(con, "gasto_sin_factura", {"fecha": fecha, "concepto": "Cuota", "total": base, "tipo_gasto": "629",
                                          "grupo": "comunes", "banco": "banco_arquia"})


@pytest.fixture
def socio(con_persona):
    docs.guardar_datos_estudio(con_persona, nombre="David Apellido", nif=NIF_DAVID)
    return con_persona


def _vincular(comunidad, socio, bolsa="socio_david"):
    codigo = imp.crear_vinculo(comunidad, bolsa)
    imp.vincular_con_comunidad(socio, "Estudio de prueba C.B.", NIF_COMUNIDAD, codigo)
    return codigo


def test_lo_atribuido_es_lo_mismo_que_los_datos_del_130(comunidad):
    d = imp.datos_imputacion(comunidad, "socio_david", 2026, "2T")
    del_130 = next(s for s in md.datos_130(comunidad, 2026, "2T") if s["socio"] == "David")
    assert (d["ingresos"], d["gastos"] + d["dificil_justificacion"], d["rendimiento"], d["retenciones"]) == (
        del_130["01"], del_130["02"], del_130["03"], del_130["06"])
    # 3.000 de ingresos y 400 de gastos, a medias; el 5 % de la mitad de 2.600; la retención del 15 % de 2.000
    assert (d["ingresos"], d["gastos"], d["dificil_justificacion"], d["rendimiento"], d["retenciones"]) == (
        150000, 20000, 6500, 123500, 15000)
    assert d["pagos_a_cuenta"] == 30000 and d["ingresos_con_retencion"] == 100000
    assert d["desde"] == "2026-01-01" and d["hasta"] == "2026-06-30" and d["participacion"] == "50"
    assert d["comunidad"]["nif"] == NIF_COMUNIDAD and d["socio"]["nif"] == NIF_DAVID
    # el primer trimestre no lleva lo de mayo ni lo de junio
    t1 = imp.datos_imputacion(comunidad, "socio_david", 2026, "1T")
    assert (t1["ingresos"], t1["retenciones"], t1["pagos_a_cuenta"]) == (50000, 0, 0)
    anual = imp.datos_imputacion(comunidad, "socio_david", 2026, "0A")
    assert anual["hasta"] == "2026-12-31" and anual["rendimiento"] == d["rendimiento"]


def test_vincular_publicar_y_traer(comunidad, socio, tmp_path):
    carpeta = tmp_path / "exportaciones"
    _vincular(comunidad, socio)
    r = imp.publicar(comunidad, "socio_david", 2026, "2T", carpeta)
    assert r["ruta"] == carpeta / "imputaciones" / "imputacion_david_2026_2T.cgimp" and not r["sin_cambios"]
    crudo = r["ruta"].read_bytes()
    assert b"rendimiento" not in crudo and NIF_DAVID.encode() not in crudo           # va cifrado
    [archivo] = imp.en_carpeta(socio, carpeta)
    assert archivo["periodo"] == "2T" and archivo["comunidad"] == "Estudio de prueba C.B." and not archivo["traida"]
    traida = imp.traer_de_carpeta(socio, carpeta, archivo["archivo"])
    assert traida["sustituye"] is None
    del_periodo = imp.del_periodo(socio, 2026, "2T")
    assert del_periodo["n"] == 1 and del_periodo["rendimiento"] == 123500 and del_periodo["retenciones"] == 15000
    assert del_periodo["ingresos"] == 150000 and del_periodo["dificil_justificacion"] == 6500
    assert imp.en_carpeta(socio, carpeta)[0]["traida"]
    with pytest.raises(DatoInvalido, match="ya está traída"):
        imp.traer(socio, crudo)
    assert imp.del_periodo(socio, 2026, "1T")["n"] == 0


def test_volver_a_publicar_sustituye_y_deja_historial(comunidad, socio, tmp_path):
    carpeta = tmp_path / "exportaciones"
    _vincular(comunidad, socio)
    primera = imp.publicar(comunidad, "socio_david", 2026, "2T", carpeta)
    imp.traer(socio, primera["ruta"].read_bytes())
    # sin cambios: no hay publicación nueva, solo se rehace el archivo
    repetida = imp.publicar(comunidad, "socio_david", 2026, "2T", carpeta)
    assert repetida["sin_cambios"] and repetida["id"] == primera["id"]
    assert not imp.ha_cambiado(comunidad, imp.obtener(comunidad, primera["id"]))
    _gasto(comunidad, "2026-06-15", "200,00")                # cambia un dato en la comunidad
    assert imp.ha_cambiado(comunidad, imp.obtener(comunidad, primera["id"]))
    segunda = imp.publicar(comunidad, "socio_david", 2026, "2T", carpeta)
    assert segunda["id"] != primera["id"] and not segunda["sin_cambios"]
    estados = {f["id"]: f["estado"] for f in imp.publicadas(comunidad, 2026)}
    assert estados == {primera["id"]: "sustituida", segunda["id"]: "vigente"}
    traida = imp.traer(socio, segunda["ruta"].read_bytes())
    assert traida["sustituye"] is not None
    assert imp.del_periodo(socio, 2026, "2T")["rendimiento"] == 123500 - 9500     # 100 € menos, y su 5 %
    todas = imp.recibidas(socio, 2026, todas=True)
    assert sorted(f["estado"] for f in todas) == ["sustituida", "vigente"]
    # la anterior ya no se puede traer encima de la nueva
    vieja = imp.obtener(comunidad, primera["id"])
    archivo_viejo = imp.cifrar(dict(imp.vinculo_de_socio(comunidad, "socio_david")),
                               {"clase": "imputacion", "datos": vieja["datos"], "huella": vieja["huella"],
                                "publicada_en": vieja["publicada_en"]})
    with pytest.raises(DatoInvalido, match="más reciente"):
        imp.traer(socio, archivo_viejo)


def test_una_imputacion_es_de_solo_lectura(comunidad, socio, tmp_path):
    _vincular(comunidad, socio)
    r = imp.publicar(comunidad, "socio_david", 2026, "2T", tmp_path)
    id_traida = imp.traer(socio, r["ruta"].read_bytes())["id"]
    for conexion, id_i in ((comunidad, r["id"]), (socio, id_traida)):
        with pytest.raises(sqlcipher.Error, match="no se cambia"):
            conexion.execute("UPDATE imputaciones SET datos = '{}' WHERE id = ?", (id_i,))
        with pytest.raises(sqlcipher.Error, match="no se borra"):
            conexion.execute("DELETE FROM imputaciones WHERE id = ?", (id_i,))


def test_la_imputacion_de_un_socio_no_se_abre_desde_la_entidad_de_otro(comunidad, socio, tmp_path, _plantillas):
    from conftest import _abrir_copia

    otro, _ = _abrir_copia(_plantillas, "prueba_persona", tmp_path / "otro")
    try:
        docs.guardar_datos_estudio(otro, nombre="Miguel Apellido", nif=NIF_MIGUEL)
        _vincular(comunidad, socio)
        codigo_miguel = _vincular(comunidad, otro, "socio_miguel")
        de_david = imp.publicar(comunidad, "socio_david", 2026, "2T", tmp_path)["ruta"]
        de_miguel = imp.publicar(comunidad, "socio_miguel", 2026, "2T", tmp_path)["ruta"]
        with pytest.raises(DatoInvalido, match="no es para esta entidad"):
            imp.traer(otro, de_david.read_bytes())
        assert [a["archivo"] for a in imp.en_carpeta(otro, tmp_path)] == [de_miguel.name]
        assert imp.traer(otro, de_miguel.read_bytes())["datos"]["socio"]["nif"] == NIF_MIGUEL
        # ni con el código del otro socio escrito en la entidad equivocada: la clave lleva también su NIF
        imp.vincular_con_comunidad(socio, "Estudio de prueba C.B.", NIF_COMUNIDAD, codigo_miguel)
        for archivo in (de_david, de_miguel):
            with pytest.raises(DatoInvalido, match="no es para esta entidad"):
                imp.traer(socio, archivo.read_bytes())
    finally:
        otro.close()


def test_sin_vinculo_se_publica_sin_archivo_y_cada_cosa_en_su_entidad(comunidad, socio, tmp_path):
    r = imp.publicar(comunidad, "socio_miguel", 2026, "2T", tmp_path)
    assert r["ruta"] is None and not (tmp_path / "imputaciones").exists()
    assert imp.obtener(comunidad, r["id"])["datos"]["socio"]["nif"] == NIF_MIGUEL
    with pytest.raises(DatoInvalido, match="la publica la comunidad"):
        imp.datos_imputacion(socio, "socio_david", 2026, "2T")
    with pytest.raises(DatoInvalido, match="se crea en la comunidad"):
        imp.crear_vinculo(socio, "socio_david")
    with pytest.raises(DatoInvalido, match="entidad de la persona"):
        imp.vincular_con_comunidad(comunidad, "X", NIF_COMUNIDAD, "AAAAA-AAAAA-AAAAA-AAAAA")
    with pytest.raises(DatoInvalido, match="entidad del socio"):
        imp.traer(comunidad, b"{}")
    with pytest.raises(DatoInvalido, match="20 letras"):
        imp.vincular_con_comunidad(socio, "Estudio", NIF_COMUNIDAD, "corto")
    with pytest.raises(DatoInvalido, match="no es de CerenGEST"):
        imp.traer(socio, b"cualquier cosa")
    assert imp.en_carpeta(socio, tmp_path / "no-existe") == []


def test_el_secreto_del_vinculo_no_queda_en_el_historial_ni_se_ensena(comunidad, socio, entrar):
    codigo = _vincular(comunidad, socio)
    secreto = comunidad.execute("SELECT secreto FROM vinculos_entidad").fetchone()[0]
    assert codigo.replace("-", "") not in secreto and len(secreto) == 64         # se guarda un resumen, no el código
    for conexion in (comunidad, socio):
        historial = " ".join(str(f[0]) + str(f[1]) for f in conexion.execute(
            "SELECT antes, despues FROM sync_historial WHERE tabla = 'vinculos_entidad'"))
        assert "vinculos_entidad" in [f[0] for f in conexion.execute("SELECT DISTINCT tabla FROM sync_historial")]
        assert secreto not in historial and "nif_socio" in historial
    c = entrar(crear_app(comunidad))
    for url in ("/contabilidad/modelos/imputaciones", "/actividad?tabla=vinculos_entidad"):
        html = c.get(url).get_data(as_text=True)
        assert secreto not in html and codigo not in html


def test_falta_el_nif_del_socio_o_de_la_comunidad(con):
    op.nuevo_socio(con, "David", 100)
    with pytest.raises(DatoInvalido, match="Falta el NIF de David"):
        imp.crear_vinculo(con, "socio_david")
    op.cambiar_bolsa(con, "socio_david", nif=NIF_DAVID)
    with pytest.raises(DatoInvalido, match="Falta el NIF de la comunidad"):
        imp.crear_vinculo(con, "socio_david")


# --- Pantallas -------------------------------------------------------------------------------------------------------

def test_pantallas_publicar_en_la_comunidad_y_traer_en_la_del_socio(comunidad, socio, entrar, tmp_path):
    carpeta = tmp_path / "exportaciones"
    c = entrar(crear_app(comunidad, carpeta_exportaciones=carpeta))
    url = "/contabilidad/modelos/imputaciones?anio=2026"
    html = c.get(url).get_data(as_text=True)
    assert "Imputación a los socios" in html and "David" in html and "Sin vincular" in html
    assert "1.235,00 €" in html                                   # el rendimiento del 2T de cada socio
    t = _token(html)
    r = c.post("/contabilidad/modelos/imputaciones/vincular", data={"_token": t, "socio": "socio_david"},
               headers={"Referer": f"http://127.0.0.1{url}"}, follow_redirects=True)
    codigo = re.search(r"<code[^>]*>([A-Z0-9-]{23})</code>", r.get_data(as_text=True)).group(1)
    assert codigo not in c.get(url).get_data(as_text=True)        # el código solo se enseña una vez
    r = c.post("/contabilidad/modelos/imputaciones/publicar",
               data={"_token": t, "socio": "socio_david", "anio": "2026", "periodo": "2T"},
               headers={"Referer": f"http://127.0.0.1{url}"}, follow_redirects=True)
    html = r.get_data(as_text=True)
    assert "Publicada. El archivo para su entidad está en" in html and "Publicar de nuevo" in html
    archivo = carpeta / "imputaciones" / "imputacion_david_2026_2T.cgimp"
    assert archivo.is_file()
    id_i = imp.publicadas(comunidad, 2026)[0]["id"]
    informe = c.get(f"/contabilidad/modelos/imputaciones/informe/{id_i}").get_data(as_text=True)
    assert "Rendimiento atribuido por Estudio de prueba C.B." in informe and "1.235,00 €" in informe
    assert c.get("/contabilidad/modelos/imputaciones/informe/no-existe").status_code == 404
    # traer no es de la comunidad
    r = c.post("/contabilidad/modelos/imputaciones/traer", data={"_token": t, "de_carpeta": archivo.name},
               headers={"Referer": f"http://127.0.0.1{url}"}, follow_redirects=True)
    assert "se trae en la entidad del socio" in r.get_data(as_text=True)

    # en la entidad del socio
    cs = entrar(crear_app(socio, carpeta_exportaciones=carpeta))
    html = cs.get(url).get_data(as_text=True)
    assert "Imputación de la comunidad" in html and "Aún no has vinculado ninguna comunidad" in html
    ts = _token(html)
    r = cs.post("/contabilidad/modelos/imputaciones/vincular",
                data={"_token": ts, "nombre": "Estudio de prueba C.B.", "nif": NIF_COMUNIDAD, "codigo": codigo},
                headers={"Referer": f"http://127.0.0.1{url}"}, follow_redirects=True)
    html = r.get_data(as_text=True)
    assert "Vinculada" in html and "2.º trimestre de 2026" in html and ">Traer</button>" in html
    r = cs.post("/contabilidad/modelos/imputaciones/traer", data={"_token": ts, "de_carpeta": archivo.name},
                headers={"Referer": f"http://127.0.0.1{url}"}, follow_redirects=True)
    html = r.get_data(as_text=True)
    assert "Traída la imputación de 2.º trimestre de 2026" in html and "ya traída" in html and "1.235,00 €" in html
    # y desde un archivo que le han pasado (el mismo: ya está)
    r = cs.post("/contabilidad/modelos/imputaciones/traer", content_type="multipart/form-data",
                data={"_token": ts, "archivo": (io.BytesIO(archivo.read_bytes()), "imputacion.cgimp")},
                headers={"Referer": f"http://127.0.0.1{url}"}, follow_redirects=True)
    assert "ya está traída" in r.get_data(as_text=True)
    r = cs.post("/contabilidad/modelos/imputaciones/traer", content_type="multipart/form-data",
                data={"_token": ts, "archivo": (io.BytesIO(b"x"), "otra-cosa.txt")},
                headers={"Referer": f"http://127.0.0.1{url}"}, follow_redirects=True)
    assert "Elige un archivo de imputación" in r.get_data(as_text=True)


def test_vincular_es_cosa_de_socios_y_la_asesoria_solo_mira(comunidad, entrar):
    from test_permisos import como

    us.crear(comunidad, "gestoria", "Asesoría", "asesoria")
    us.crear(comunidad, "otro", "Otro socio", "socio")       # con dos usuarios hay que elegir en «¿Quién eres?»
    app = crear_app(comunidad)
    c = como(app, entrar, "gestoria")
    assert c.get("/contabilidad/modelos/imputaciones").status_code == 200
    t = _token(c.get("/mi-contrasena").get_data(as_text=True))
    for ruta in ("vincular", "publicar", "anular-vinculo"):
        assert c.post(f"/contabilidad/modelos/imputaciones/{ruta}", data={"_token": t}).status_code == 403
    us.cambiar(comunidad, "gestoria", niveles={"contabilidad": 1, "impuestos": 2})
    assert c.post("/contabilidad/modelos/imputaciones/vincular",
                  data={"_token": t, "socio": "socio_david"}).status_code == 403     # ni con edición: solo socios
    assert imp.vinculos(comunidad) == []


def test_una_rectificativa_resta_de_lo_que_llevo_retencion(comunidad):
    """Repaso de noviembre (m5): para el aviso del 70 % del 130, abonar 500 € de la factura con retención la baja."""
    f1 = comunidad.execute("SELECT id FROM operaciones WHERE referencia = 'F26_001'").fetchone()[0]
    op.apuntar(comunidad, "rectificativa_emitida", {"fecha": "2026-05-20", "factura": f1, "numero": "R26_001",
                                                    "base": "500,00"})
    assert imp.datos_imputacion(comunidad, "socio_david", 2026, "2T")["ingresos_con_retencion"] == 75000
