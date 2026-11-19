"""Datos para el cajetín de los planos (P8, tarea 6). La rutina AutoLISP no se prueba aquí (hace falta AutoCAD)."""

import re
from datetime import date

from cerengest import cajetin
from cerengest import expedientes as exp
from cerengest import terceros as ter

H = {"Host": "127.0.0.1"}


def test_exportar(con, tmp_path):
    prom = ter.crear_tercero(con, nombre="Íñigo Peña Inventado", es_cliente=1)
    e = exp.crear_expediente(con, "E26_031", "Vivienda unifamiliar", categoria="EDIFICACION")
    exp.asignar_persona(con, e, prom, "promotor")
    con.execute("INSERT INTO expediente_datos (expediente_id, campo, fase, valor, modificado)"
                " VALUES (?, 'obra.pem', '', '185000', '')", (e,))
    ruta = cajetin.exportar(con, e, tmp_path / "E26_031", hoy=date(2026, 11, 19))
    assert ruta.name == "E26_031_cajetin.txt"
    datos = cajetin.leer(ruta)
    assert datos["PROMOTOR_NOMBRE"] == "Íñigo Peña Inventado" and datos["EXPEDIENTE_CODIGO"] == "E26_031"
    assert datos["OBRA_PEM"].startswith("185.000") and datos["HOY_ANIO"] == "2026"
    assert not [k for k in datos if k.startswith("PRESUPUESTO_")]
    assert ruta.read_bytes().count(b"\r\n") >= len(datos)          # líneas de Windows, en ANSI
    assert cajetin.etiqueta("director_obra.num_colegiado") == "DIRECTOR_OBRA_NUM_COLEGIADO"


def test_rutina_lisp_en_ansi():
    texto = cajetin.RUTINA.read_bytes()
    assert b"(defun c:CAJETIN" in texto
    texto.decode("cp1252")
    assert b"\xc3\xad" not in texto            # no es UTF-8 («í» en UTF-8): AutoLISP lee ANSI


def test_pantalla(tmp_path, copia_demo, entrar):
    from cerengest.web import crear_app

    con, rec = copia_demo(tmp_path / "e")
    carpeta = tmp_path / "1_ACTIVIDAD"
    carpeta.mkdir()
    c = entrar(crear_app(con, rec, carpeta_documentos=carpeta))
    (id_e, codigo) = con.execute("SELECT id, codigo FROM expedientes ORDER BY codigo LIMIT 1").fetchone()
    html = c.get(f"/expedientes/{id_e}", headers=H).get_data(as_text=True)
    assert "Exportar datos para el cajetín" in html
    token = re.search(r'name="_token" value="([^"]+)"', html).group(1)
    r = c.post(f"/expedientes/{id_e}/cajetin", data={"_token": token}, headers=H)
    assert r.status_code == 302 and (carpeta / codigo / f"{codigo}_cajetin.txt").exists()
