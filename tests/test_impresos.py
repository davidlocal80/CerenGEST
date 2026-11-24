"""Impresos rellenados desde la ficha (P8, tarea 5). Los PDF reales no se versionan: aquí se fabrica uno con campos."""

import json
import re
from datetime import date

import pytest
from pypdf import PdfReader, PdfWriter
from pypdf.generic import (ArrayObject, DecodedStreamObject, DictionaryObject, FloatObject, NameObject,
                           NumberObject, TextStringObject)

from cerengest import expedientes as exp

from cerengest import impresos
from cerengest import terceros as ter
from cerengest.terceros import DatoInvalido

H = {"Host": "127.0.0.1"}


def pdf_con_campos(ruta, textos, casillas=()):
    """Un PDF de una página con campos de texto y casillas (estado activo «/Sí», como los del COACYLE)."""
    w = PdfWriter()
    pagina = w.add_blank_page(595, 842)
    campos, anotaciones = ArrayObject(), ArrayObject()
    for i, nombre in enumerate(list(textos) + list(casillas)):
        d = DictionaryObject({
            NameObject("/Type"): NameObject("/Annot"), NameObject("/Subtype"): NameObject("/Widget"),
            NameObject("/T"): TextStringObject(nombre), NameObject("/F"): NumberObject(4),
            NameObject("/Rect"): ArrayObject([FloatObject(50), FloatObject(800 - 20 * i), FloatObject(300),
                                              FloatObject(815 - 20 * i)]),
            NameObject("/FT"): NameObject("/Tx" if nombre in textos else "/Btn")})
        if nombre not in textos:
            estados = DictionaryObject({NameObject("/Sí"): w._add_object(DecodedStreamObject()),
                                        NameObject("/Off"): w._add_object(DecodedStreamObject())})
            d[NameObject("/AP")] = DictionaryObject({NameObject("/N"): estados})
            d[NameObject("/AS")] = NameObject("/Off")
        ref = w._add_object(d)
        campos.append(ref)
        anotaciones.append(ref)
    pagina[NameObject("/Annots")] = anotaciones
    w._root_object[NameObject("/AcroForm")] = DictionaryObject({NameObject("/Fields"): campos})
    with open(ruta, "wb") as f:
        w.write(f)


@pytest.fixture
def base(con, tmp_path):
    plantillas = tmp_path / "plantillas"
    carpeta = plantillas / "Impresos"
    carpeta.mkdir(parents=True)
    pdf_con_campos(carpeta / "01_CFO.pdf", ["Tipo de Obra", "Emplazamiento", "Localidad", "PROMOTOR", "CONSTRUCTOR",
                                            "Nombre DO", "DO Colegiado N", "Día", "Mes", "Año"])
    pdf_con_campos(carpeta / "comunicacion-de-encargo-coacyle.pdf", ["1", "2", "9", "34"],
                   ["Casilla de verificación5", "Casilla de verificación6"])
    pdf_con_campos(carpeta / "sin_campos.pdf", [])
    pdf_con_campos(carpeta / "otro_colegio.pdf", ["Campo"])
    prom = ter.crear_tercero(con, nombre="Construcciones Inventadas SL", nif="B12345674", es_cliente=1)
    e = exp.crear_expediente(con, "E26_031", "Vivienda unifamiliar en Cabrerizos", categoria="EDIFICACION")
    exp.asignar_persona(con, e, prom, "promotor")
    con.execute("INSERT INTO expediente_datos (expediente_id, campo, fase, valor, modificado) VALUES"
                " (?, 'emplazamiento.direccion', '', 'Calle Inventada 1', ''),"
                " (?, 'emplazamiento.municipio', '', 'Cabrerizos', '')", (e, e))
    return con, e, prom, plantillas, tmp_path / "E26_031"


def test_catalogo(base):
    _, _, _, plantillas, _ = base
    estados = {i["pdf"]: i["estado"] for i in impresos.catalogo(plantillas)}
    assert estados == {"01_CFO.pdf": "listo", "comunicacion-de-encargo-coacyle.pdf": "listo",
                       "sin_campos.pdf": "sin_campos", "otro_colegio.pdf": "sin_mapa"}
    assert [i["pdf"] for i in impresos.para_categoria(plantillas, "EDIFICACION")] == [
        "01_CFO.pdf", "comunicacion-de-encargo-coacyle.pdf"]
    assert [i["pdf"] for i in impresos.para_categoria(plantillas, "CEE")] == ["comunicacion-de-encargo-coacyle.pdf"]
    assert impresos.catalogo(None) == [] and impresos.catalogo(plantillas / "no") == []


def test_valores():
    d = {"a": "A", "b": "", "c": "C", "emplazamiento.municipio": "Cabrerizos", "emplazamiento.provincia": ""}
    assert impresos.valor("{b|a}", d) == "A" and impresos.valor("{si:a:c}", d) == "C"
    assert impresos.valor("{si:b:c}", d) == "" and impresos.valor("{no:b:c}", d) == "C"
    assert impresos.valor("{emplazamiento.municipio} ({emplazamiento.provincia})", d) == "Cabrerizos"
    assert impresos.valor("{b}, {a}", d) == "A"


def test_rellenar_cfo(base):
    con, e, _, plantillas, salida = base
    ruta, vacios = impresos.rellenar(con, e, "01_CFO.pdf", plantillas, salida, hoy=date(2026, 11, 19))
    assert ruta.name == "E26_031_01_CFO_2026-11-19.pdf"
    v = {k: c.get("/V") for k, c in PdfReader(str(ruta)).get_fields().items()}
    assert v["Tipo de Obra"] == "Vivienda unifamiliar en Cabrerizos" and v["Localidad"] == "Cabrerizos"
    assert v["PROMOTOR"] == "Construcciones Inventadas SL" and v["Emplazamiento"] == "Calle Inventada 1"
    assert (v["Día"], v["Mes"], v["Año"]) == ("19", "noviembre", "2026")
    assert v.get("CONSTRUCTOR") in (None, "")                 # a mano
    assert "Nombre DO" in vacios                                # sin director de obra en la ficha
    (doc,) = con.execute("SELECT plantilla, archivo FROM documentos WHERE expediente_id = ?", (e,)).fetchall()
    assert tuple(doc) == ("01_CFO.pdf", ruta.name)
    # El original no se toca; otra vez el mismo día: otro archivo.
    assert not PdfReader(str(plantillas / "Impresos" / "01_CFO.pdf")).get_fields()["PROMOTOR"].get("/V")
    ruta2, _ = impresos.rellenar(con, e, "01_CFO.pdf", plantillas, salida, hoy=date(2026, 11, 19))
    assert ruta2.name == "E26_031_01_CFO_2026-11-19_2.pdf"


def test_casillas_y_representante(base):
    con, e, prom, plantillas, salida = base
    ruta, _ = impresos.rellenar(con, e, "comunicacion-de-encargo-coacyle.pdf", plantillas, salida)
    v = {k: c.get("/V") for k, c in PdfReader(str(ruta)).get_fields().items()}
    assert v["1"] == "Construcciones Inventadas SL" and v["Casilla de verificación5"] == "/Sí"
    assert v.get("Casilla de verificación6") in (None, "/Off") and not v.get("9")
    rep = ter.crear_tercero(con, nombre="Ana Inventada")
    exp.asignar_persona(con, e, rep, "representante")
    ruta, _ = impresos.rellenar(con, e, "comunicacion-de-encargo-coacyle.pdf", plantillas, salida)
    v = {k: c.get("/V") for k, c in PdfReader(str(ruta)).get_fields().items()}
    assert v["1"] == "Ana Inventada" and v["9"] == "Construcciones Inventadas SL"
    assert v["Casilla de verificación6"] == "/Sí" and v.get("Casilla de verificación5") in (None, "/Off")


def test_correspondencia_propia_manda(base):
    con, e, _, plantillas, salida = base
    (plantillas / "Impresos" / "otro_colegio.campos.json").write_text(
        json.dumps({"titulo": "Otro", "campos": {"Campo": "{expediente.codigo}"}}), encoding="utf-8")
    ruta, _ = impresos.rellenar(con, e, "otro_colegio.pdf", plantillas, salida)
    assert PdfReader(str(ruta)).get_fields()["Campo"]["/V"] == "E26_031"
    (plantillas / "Impresos" / "otro_colegio.campos.json").write_text("{mal", encoding="utf-8")
    assert {i["pdf"]: i["estado"] for i in impresos.catalogo(plantillas)}["otro_colegio.pdf"] == "error"


def test_errores(base):
    con, e, _, plantillas, salida = base
    with pytest.raises(DatoInvalido, match="no tiene campos"):
        impresos.rellenar(con, e, "sin_campos.pdf", plantillas, salida)
    with pytest.raises(DatoInvalido, match="aún no tiene correspondencias"):
        impresos.rellenar(con, e, "otro_colegio.pdf", plantillas, salida)
    with pytest.raises(DatoInvalido, match="No está el impreso"):
        impresos.rellenar(con, e, "no_existe.pdf", plantillas, salida)
    with pytest.raises(DatoInvalido):
        impresos.rellenar(con, e, "../fuera.pdf", plantillas, salida)


def test_correspondencias_de_partida_bien_escritas():
    """Las 19 de partida: JSON válido, huecos con datos que existen y casillas de marcar con su condición."""
    conocidos = re.compile(r"^(si:|no:)?[\w.|:]+$")
    for f in impresos.REFERENCIAS.glob("*.campos.json"):
        m = json.loads(f.read_text(encoding="utf-8"))
        assert m["pdf"] and m["titulo"] and "campos" in m and isinstance(m.get("categorias", []), list), f.name
        for campo, valor in m["campos"].items():
            for hueco in re.findall(r"\{([^{}]+)\}", valor):
                assert conocidos.match(hueco), (f.name, campo, hueco)
    assert len(list(impresos.REFERENCIAS.glob("*.campos.json"))) == 19


def test_pantalla(tmp_path, copia_demo, entrar):
    from cerengest.web import crear_app

    con, rec = copia_demo(tmp_path / "e")
    plantillas = tmp_path / "plantillas"
    (plantillas / "Impresos").mkdir(parents=True)
    pdf_con_campos(plantillas / "Impresos" / "01_CFO.pdf", ["Tipo de Obra", "PROMOTOR"])
    carpeta = tmp_path / "1_ACTIVIDAD"
    carpeta.mkdir()
    c = entrar(crear_app(con, rec, carpeta_plantillas=plantillas, carpeta_documentos=carpeta))
    id_e = con.execute("SELECT id FROM expedientes WHERE categoria = 'EDIFICACION' LIMIT 1").fetchone()[0]
    html = c.get(f"/expedientes/{id_e}", headers=H).get_data(as_text=True)
    assert "Impresos de colegios y ayuntamientos" in html and "Certificado final de obra" in html
    token = re.search(r'name="_token" value="([^"]+)"', html).group(1)
    r = c.post(f"/expedientes/{id_e}/impreso", data={"_token": token, "impreso": "01_CFO.pdf"}, headers=H)
    assert r.status_code == 302 and list(carpeta.rglob("*_01_CFO_*.pdf"))
    html = c.get("/estudio?seccion=plantillas", headers=H).get_data(as_text=True)
    assert "Se rellena desde la ficha" in html

