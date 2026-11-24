"""P19, tarea 3: currículum de proyectos (datos de la ficha, cliente según consentimiento, filtros, fotos y documento)."""

import re
from decimal import Decimal as D
from pathlib import Path

import pytest

from cerengest import curriculum as cv
from cerengest import expedientes as exp
from cerengest import proteccion_datos as pd
from cerengest import terceros as ter
from cerengest.bd import transaccion
from cerengest.plantillas_ejemplo import crear_si_faltan
from cerengest.terceros import DatoInvalido
from cerengest.web import crear_app


def _foto(ruta: Path, color=(200, 120, 40)) -> Path:
    from PIL import Image

    ruta.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (2400, 1600), color).save(ruta, "JPEG")
    return ruta


@pytest.fixture
def proyectos(con):
    """Tres expedientes: vivienda de una particular sin consentimiento, oficinas de una empresa y un colegio de un
    ayuntamiento, cada uno con su ficha."""
    particular = ter.crear_tercero(con, nombre="María Ejemplo Particular", nif="12345678Z", es_cliente=1)
    empresa = ter.crear_tercero(con, nombre="Oficinas Ejemplo SL", nif="B12345674", es_cliente=1)
    ayto = ter.crear_tercero(con, nombre="Ayuntamiento de Ejemplo", nif="P1800000J", es_cliente=1)
    with transaccion(con):
        con.execute("UPDATE terceros SET es_administracion = 1 WHERE id = ?", (ayto,))
    e = {}
    for codigo, titulo, cliente, fin, municipio, provincia, uso, sup, pem in (
            ("E24_010", "Vivienda unifamiliar", particular, "2024-06-30", "Ogíjares", "Granada", "residencial",
             "186.40", "245000"),
            ("E25_020", "Oficinas en nave", empresa, "2025-03-15", "Armilla", "Granada", "oficinas", "820", "610000"),
            ("E26_030", "Colegio público", ayto, "2026-09-01", "Úbeda", "Jaén", "dotacional", "2400", "1800000")):
        id_e = exp.crear_expediente(con, codigo, titulo, cliente_id=cliente)
        with transaccion(con):
            con.execute("UPDATE expedientes SET estado = 'terminado', fecha_fin = ? WHERE id = ?", (fin, id_e))
        for campo, valor in (("emplazamiento.municipio", municipio), ("emplazamiento.provincia", provincia),
                             ("emplazamiento.direccion", "C/ Secreta 1"), ("obra.uso", uso),
                             ("obra.sup_construida", sup), ("obra.pem", pem)):
            exp.fijar_dato(con, id_e, campo, valor)
        cv.guardar(con, id_e, {}, True)
        e[codigo] = id_e
    return con, e, {"particular": particular, "empresa": empresa, "ayto": ayto}


def test_m74_consentimiento_de_publicacion(tmp_path, monkeypatch):
    from cerengest import entidad, esquema

    monkeypatch.setattr(esquema, "VERSION_ACTUAL", 73)
    con, _ = entidad.crear_entidad(tmp_path, "m74", "M74", "comunidad_bienes")
    t = ter.crear_tercero(con, nombre="Cliente")
    id_c = pd.anotar_consentimiento(con, t, "2026-01-10", "imagenes", nota="Firmado")
    monkeypatch.setattr(esquema, "VERSION_ACTUAL", len(esquema.MIGRACIONES))
    assert esquema.migrar(con) >= 74
    fila = con.execute("SELECT * FROM consentimientos WHERE id = ?", (id_c,)).fetchone()
    assert (fila["clase"], fila["nota"]) == ("imagenes", "Firmado")
    pd.anotar_consentimiento(con, t, "2026-02-01", "publicacion")
    assert con.execute("SELECT 1 FROM sqlite_master WHERE type = 'trigger' AND name = 'sync_consentimientos_alta'"
                       ).fetchone()
    con.close()


def test_datos_propuestos_desde_la_ficha_y_corregidos(proyectos):
    con, e, _ = proyectos
    d = cv.datos(con, e["E24_010"])
    assert (d["titulo"], d["anio"], d["municipio"], d["provincia"], d["uso"]) == (
        "Vivienda unifamiliar", 2024, "Ogíjares", "Granada", "residencial")
    assert (d["superficie"], d["pem"], d["escrito"]) == (D("186.4"), 24500000, set())
    cv.guardar(con, e["E24_010"], {"titulo": "Casa en la vega", "pem": "250.000,50", "superficie": "190,5",
                                   "descripcion": "Vivienda bioclimática."}, True)
    d = cv.datos(con, e["E24_010"])
    assert (d["titulo"], d["pem"], d["superficie"], d["descripcion"]) == ("Casa en la vega", 25000050, D("190.5"),
                                                                          "Vivienda bioclimática.")
    assert d["escrito"] == {"titulo", "pem", "superficie", "descripcion"}
    # Lo que se deja vacío vuelve a ser lo de la ficha, y sigue a la ficha si cambia.
    exp.fijar_dato(con, e["E24_010"], "emplazamiento.municipio", "Gójar")
    cv.guardar(con, e["E24_010"], {"titulo": ""}, True)
    d = cv.datos(con, e["E24_010"])
    assert (d["titulo"], d["municipio"]) == ("Vivienda unifamiliar", "Gójar")
    with pytest.raises(DatoInvalido, match="año"):
        cv.guardar(con, e["E24_010"], {"anio": "26"}, True)
    with pytest.raises(DatoInvalido, match="superficie"):
        cv.guardar(con, e["E24_010"], {"superficie": "mucha"}, True)


def test_nombre_del_cliente_segun_consentimiento(proyectos):
    con, e, t = proyectos
    assert cv.nombre_publico(con, e["E24_010"]) == cv.PROMOTOR_PRIVADO
    assert cv.nombre_publico(con, e["E25_020"]) == "Oficinas Ejemplo SL"
    assert cv.nombre_publico(con, e["E26_030"]) == "Ayuntamiento de Ejemplo"
    pd.anotar_consentimiento(con, t["particular"], "2026-01-10", "comunicaciones")      # no vale para publicar
    assert cv.nombre_publico(con, e["E24_010"]) == cv.PROMOTOR_PRIVADO
    pd.anotar_consentimiento(con, t["particular"], "2026-01-10", "publicacion")
    assert cv.nombre_publico(con, e["E24_010"]) == "María Ejemplo Particular"


def test_filtros_y_orden(proyectos):
    con, e, _ = proyectos
    codigos = lambda f, **k: [p["codigo"] for p in cv.proyectos(con, f, **k)]
    assert codigos({}) == ["E26_030", "E25_020", "E24_010"]
    assert codigos({}, orden="pem") == ["E26_030", "E25_020", "E24_010"]
    assert codigos({}, orden="titulo") == ["E26_030", "E25_020", "E24_010"]
    assert codigos({"uso": "residencial"}) == ["E24_010"]
    assert codigos({"desde": "2025", "hasta": "2025"}) == ["E25_020"]
    assert codigos({"sup_min": "500", "sup_max": "1000"}) == ["E25_020"]
    assert codigos({"pem_min": "1.000.000"}) == ["E26_030"]
    assert codigos({"provincia": "Granada"}) == ["E25_020", "E24_010"]
    assert codigos({"tipo_cliente": "particular"}) == ["E24_010"]
    assert codigos({"tipo_cliente": "administracion"}) == ["E26_030"]
    # Uno desmarcado deja de salir; el alcance de quien mira también cuenta.
    cv.guardar(con, e["E25_020"], {}, False)
    assert codigos({}) == ["E26_030", "E24_010"]
    assert [p["codigo"] for p in cv.proyectos(con, {}, " AND e.id = ?", [e["E24_010"]])] == ["E24_010"]
    assert cv.opciones(con) == {"usos": ["dotacional", "residencial"], "provincias": ["Granada", "Jaén"]}


def test_fotos_elegidas_del_expediente(proyectos, tmp_path):
    con, e, _ = proyectos
    carpeta = tmp_path / "expedientes"
    raiz = carpeta / "E24_010"
    for i in range(1, 9):
        _foto(raiz / "Fotos" / "2024-05-01" / f"20240501_E24_010_{i:02d}.jpg")
    (raiz / "Fotos" / "notas.txt").write_text("no es una foto")
    disponibles = [f["ruta"] for f in cv.fotos_disponibles(con, e["E24_010"], carpeta)]
    assert len(disponibles) == 8 and disponibles[0] == "Fotos/2024-05-01/20240501_E24_010_08.jpg"
    elegidas = disponibles[2:4]
    cv.guardar(con, e["E24_010"], {}, True, elegidas, carpeta)
    assert cv.fotos_elegidas(con, e["E24_010"]) == elegidas
    with pytest.raises(DatoInvalido, match="Como mucho 6"):
        cv.guardar(con, e["E24_010"], {}, True, disponibles[:7], carpeta)
    for mala in ("../E25_020/Fotos/x.jpg", "Fotos/notas.txt", "C:/Windows/x.jpg"):
        with pytest.raises(DatoInvalido):
            cv.guardar(con, e["E24_010"], {}, True, [mala], carpeta)
    with pytest.raises(DatoInvalido):
        cv.ruta_foto(con, e["E24_010"], "../../fuera.jpg", carpeta)
    # Sin darlas, las elegidas se conservan.
    cv.guardar(con, e["E24_010"], {"titulo": "Otro"}, True)
    assert cv.fotos_elegidas(con, e["E24_010"]) == elegidas


def _texto_docx(ruta: Path) -> str:
    from docx import Document

    doc = Document(str(ruta))
    partes = [p.text for p in doc.paragraphs]
    for t in doc.tables:
        for fila in t.rows:
            partes.extend(c.text for c in fila.cells)
    return "\n".join(partes)


def test_word_por_fichas_con_fotos_y_sin_datos_privados(proyectos, tmp_path):
    from docx import Document

    con, e, _ = proyectos
    carpeta = tmp_path / "expedientes"
    fotos = [_foto(carpeta / "E24_010" / "Fotos" / f"20240501_E24_010_0{i}.jpg").relative_to(carpeta / "E24_010").as_posix()
             for i in (1, 2)]
    cv.guardar(con, e["E24_010"], {"premios": "Mención en un premio de ejemplo"}, True, fotos, carpeta)
    plantillas = tmp_path / "plantillas"
    crear_si_faltan(plantillas)
    (docx,) = cv.generar(con, [e["E24_010"], e["E26_030"]], carpeta_plantillas=plantillas,
                         carpeta_salida=tmp_path / "exportaciones", carpeta_expedientes=carpeta,
                         titulo="Concurso de ejemplo", presentacion="Somos un estudio.\nHacemos proyectos.", pdf=False)
    assert docx.parent == tmp_path / "exportaciones" / "Curriculum" and docx.suffix == ".docx"
    texto = _texto_docx(docx)
    for esperado in ("CURRÍCULUM DE PROYECTOS", "Concurso de ejemplo", "Somos un estudio.", "Vivienda unifamiliar",
                     "Colegio público", cv.PROMOTOR_PRIVADO, "Ayuntamiento de Ejemplo", "245.000,00 €", "186,4 m²",
                     "Mención en un premio de ejemplo", "Ogíjares, Granada"):
        assert esperado in texto, esperado
    for privado in ("María Ejemplo Particular", "12345678Z", "C/ Secreta 1"):
        assert privado not in texto
    assert len(Document(str(docx)).inline_shapes) == 2                     # las dos fotos, reducidas
    assert docx.stat().st_size < 1_500_000


def test_word_en_tabla_y_errores(proyectos, tmp_path):
    con, e, _ = proyectos
    plantillas = tmp_path / "plantillas"
    (docx,) = cv.generar(con, [e["E26_030"], e["E25_020"], e["E24_010"]], carpeta_plantillas=plantillas,
                         carpeta_salida=tmp_path / "exp", formato="tabla", pdf=False)
    from docx import Document

    tabla = Document(str(docx)).tables[0]
    assert [f.cells[1].text for f in tabla.rows] == ["PROYECTO", "Colegio público", "Oficinas en nave",
                                                     "Vivienda unifamiliar"]
    with pytest.raises(DatoInvalido, match="al menos"):
        cv.generar(con, [], carpeta_plantillas=plantillas, carpeta_salida=tmp_path / "exp", pdf=False)
    cv.guardar(con, e["E25_020"], {}, False)
    with pytest.raises(DatoInvalido, match="no está marcado"):
        cv.generar(con, [e["E25_020"]], carpeta_plantillas=plantillas, carpeta_salida=tmp_path / "exp", pdf=False)


def test_selecciones_guardadas(proyectos):
    con, e, _ = proyectos
    id_s = cv.guardar_seleccion(con, "Concurso de vivienda pública", {"uso": "residencial", "raro": "x"},
                                [e["E24_010"]], "fichas", "Texto")
    s = cv.seleccion(con, id_s)
    assert (s["nombre"], s["filtros"], s["formato"]) == ("Concurso de vivienda pública", '{"uso": "residencial"}',
                                                         "fichas")
    assert cv.guardar_seleccion(con, "concurso de vivienda pública", {}, [], "tabla", "") == id_s     # se sustituye
    assert cv.seleccion(con, id_s)["formato"] == "tabla"
    cv.borrar_seleccion(con, id_s)
    assert cv.selecciones(con) == []
    with pytest.raises(DatoInvalido):
        cv.guardar_seleccion(con, " ", {}, [], "fichas", "")


# --- Web -----------------------------------------------------------------------------------------------------------

@pytest.fixture
def web(tmp_path, copia_demo, entrar):
    con, _ = copia_demo(tmp_path / "datos")
    crear_si_faltan(tmp_path / "plantillas")
    app = crear_app(con, carpeta_recibidos=tmp_path / "recibidos", carpeta_documentos=tmp_path / "expedientes",
                    carpeta_plantillas=tmp_path / "plantillas", carpeta_exportaciones=tmp_path / "exportaciones")
    c = entrar(app)
    yield c, con, tmp_path
    con.close()


def _token(c, url="/curriculum"):
    return re.search(r'name="_token" value="([^"]+)"', c.get(url).get_data(as_text=True)).group(1)


def test_web_marcar_generar_y_descargar(web):
    c, con, tmp = web
    id_e = con.execute("SELECT id FROM expedientes WHERE codigo = 'E26_001'").fetchone()[0]
    assert "Para el currículum" in c.get(f"/expedientes/{id_e}").get_data(as_text=True)
    r = c.post(f"/curriculum/{id_e}", data={"_token": _token(c), "incluir": "1", "titulo": "Casa en Ogíjares"})
    assert r.status_code == 302
    assert cv.datos(con, id_e)["incluir"] is True
    html = c.get("/curriculum").get_data(as_text=True)
    assert "Casa en Ogíjares" in html
    r = c.post("/curriculum/generar", data={"_token": _token(c), "proyecto": id_e, "formato": "tabla",
                                            "presentacion": "Hola"})
    assert r.status_code == 302
    (archivo,) = list((tmp / "exportaciones" / "Curriculum").glob("*.docx"))
    r = c.get(f"/curriculum/archivos/{archivo.name}")
    assert r.status_code == 200 and r.headers["Content-Security-Policy"] == "sandbox"
    assert c.get("/curriculum/archivos/..%5Cdatos.docx").status_code == 404
    r = c.post("/curriculum/selecciones", data={"_token": _token(c), "proyecto": id_e, "formato": "fichas",
                                                "nombre_seleccion": "Viviendas", "filtro_uso": "residencial"})
    assert r.status_code == 302
    s = cv.selecciones(con)[0]
    assert s["nombre"] == "Viviendas" and "Viviendas" in c.get(f"/curriculum?seleccion={s['id']}").get_data(as_text=True)


def test_web_foto_solo_de_su_carpeta(web):
    c, con, tmp = web
    id_e = con.execute("SELECT id FROM expedientes WHERE codigo = 'E26_002'").fetchone()[0]
    from cerengest import archivo

    rel = archivo.relativa(con, id_e)
    _foto(tmp / "expedientes" / rel / "Fotos" / "f.jpg")
    _foto(tmp / "fuera.jpg")
    r = c.get(f"/curriculum/{id_e}/foto?ruta=Fotos/f.jpg")
    assert r.status_code == 200 and r.headers["Content-Security-Policy"] == "sandbox"
    assert c.get(f"/curriculum/{id_e}/foto?ruta=../../fuera.jpg").status_code == 404


def test_web_los_generados_solo_para_quien_ve_todos_los_expedientes(web, entrar):
    """Repaso de noviembre (m4): lo generado en el equipo puede llevar proyectos de otros expedientes."""
    from test_permisos import como

    from cerengest import usuarios as us

    c, con, tmp = web
    carpeta = tmp / "exportaciones" / cv.CARPETA
    carpeta.mkdir(parents=True, exist_ok=True)
    (carpeta / "curriculum_de_todos.docx").write_bytes(b"x")
    assert "curriculum_de_todos.docx" in c.get("/curriculum").get_data(as_text=True)
    us.crear(con, "colab", "Colaborador", "colaborador")
    us.asignar_expediente(con, "colab", con.execute("SELECT id FROM expedientes WHERE codigo = 'E26_001'").fetchone()[0])
    colab = como(c.application, entrar, "colab")
    assert "curriculum_de_todos.docx" not in colab.get("/curriculum").get_data(as_text=True)
    assert colab.get("/curriculum/archivos/curriculum_de_todos.docx").status_code == 404
