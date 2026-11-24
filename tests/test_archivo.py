"""Carpeta del expediente con su estructura por categoría (P8, tarea 1)."""

import re

import pytest

from cerengest import archivo
from cerengest import expedientes as exp
from cerengest import presupuestos as pres
from cerengest.terceros import DatoInvalido

H = {"Host": "127.0.0.1"}


def _exp(con, codigo="E26_031", titulo="Casa en Cabrerizos", categoria="EDIFICACION", fecha="2026-11-19"):
    e = exp.crear_expediente(con, codigo, titulo)
    con.execute("UPDATE expedientes SET categoria = ?, fecha_encargo = ? WHERE id = ?", (categoria, fecha, e))
    return e


def test_estructuras_de_partida(con):
    edif = archivo.estructura(con, "EDIFICACION")
    assert edif["raiz"] == "102_EDIFICACIÓN" and edif["carpeta_fotos"] == "05_OBRA/02_FOTOS"
    subs = archivo.subcarpetas(edif)
    assert "02_PROYECTO/08_PLANOS" in subs and "04_EJECUCIÓN DE OBRA/CFO" in subs and len(subs) == 24
    assert archivo.estructura(con, "CEE")["raiz"] == "104_CERTIFICACIONES/*_{anio}_CERTIS"
    assert archivo.estructura(con, "NO_EXISTE")["raiz"] == "108_OTROS"      # sin fila: la de «Otros»


def test_sin_carpeta_definitiva_usa_la_provisional(con, tmp_path):
    e = _exp(con)
    assert archivo.relativa(con, e) == "E26_031"
    assert archivo.carpeta_de(con, e, tmp_path) == (tmp_path / "E26_031").resolve()
    assert archivo.propuesta(con, e, tmp_path) == "102_EDIFICACIÓN/E26_031_Casa en Cabrerizos"


def test_crear_mueve_la_provisional_y_crea_la_estructura(con, tmp_path):
    e = _exp(con)
    (tmp_path / "E26_031").mkdir()
    (tmp_path / "E26_031" / "presupuesto.pdf").write_bytes(b"%PDF")
    ruta, avisos = archivo.crear_carpeta(con, e, tmp_path)
    assert not avisos and not (tmp_path / "E26_031").exists()
    assert ruta == (tmp_path / "102_EDIFICACIÓN" / "E26_031_Casa en Cabrerizos").resolve()
    assert (ruta / "presupuesto.pdf").read_bytes() == b"%PDF"
    assert (ruta / "05_OBRA" / "02_FOTOS").is_dir() and (ruta / "02_PROYECTO" / "08_PLANOS").is_dir()
    assert archivo.relativa(con, e) == "102_EDIFICACIÓN/E26_031_Casa en Cabrerizos"
    # Otra vez: solo completa lo que falte, no mueve nada.
    (ruta / "03_GESTIÓN").rmdir()
    ruta2, _ = archivo.crear_carpeta(con, e, tmp_path)
    assert ruta2 == ruta and (ruta / "03_GESTIÓN").is_dir()


def test_si_el_destino_existe_se_adopta_y_no_se_mueve(con, tmp_path):
    e = _exp(con, categoria="INFORMES", titulo="Informe: humedades?")
    (tmp_path / "E26_031").mkdir()
    (tmp_path / "105_INFORMES" / "E26_031_Informe_ humedades_").mkdir(parents=True)
    ruta, avisos = archivo.crear_carpeta(con, e, tmp_path)
    assert ruta.name == "E26_031_Informe_ humedades_" and (tmp_path / "E26_031").is_dir()
    assert avisos and "sigue allí" in avisos[0]
    assert (ruta / "Encargo").is_dir()


def test_si_no_se_puede_mover_no_cambia_nada(con, tmp_path, monkeypatch):
    e = _exp(con)
    (tmp_path / "E26_031").mkdir()

    def falla(self, destino):
        raise PermissionError(13, "El archivo está en uso")

    monkeypatch.setattr(type(tmp_path), "rename", falla)
    with pytest.raises(DatoInvalido, match="No se ha cambiado nada"):
        archivo.crear_carpeta(con, e, tmp_path)
    assert archivo.relativa(con, e) == "E26_031" and (tmp_path / "E26_031").is_dir()


def test_cee_en_la_carpeta_del_anio(con, tmp_path):
    certis = tmp_path / "104_CERTIFICACIONES"
    (certis / "1050_2024_CERTIS").mkdir(parents=True)
    (certis / "1051_2025_CERTIS").mkdir()
    e = _exp(con, "E26_040", "CEE piso", categoria="CEE")
    assert archivo.propuesta(con, e, tmp_path) == "104_CERTIFICACIONES/1052_2026_CERTIS/E26_040_CEE piso"
    (certis / "1052_2026_CERTIS").mkdir()
    ruta, _ = archivo.crear_carpeta(con, e, tmp_path)
    assert ruta.parent.name == "1052_2026_CERTIS" and (ruta / "FOTOS").is_dir()
    assert archivo.carpeta_fotos(con, e) == "FOTOS"


def test_sin_carpeta_de_expedientes(con, tmp_path):
    e = _exp(con)
    with pytest.raises(DatoInvalido, match="configurada"):
        archivo.crear_carpeta(con, e, None)
    with pytest.raises(DatoInvalido, match="No se encuentra"):
        archivo.crear_carpeta(con, e, tmp_path / "no_existe")


def test_carpeta_de_la_base_no_sale_de_su_sitio(con, tmp_path):
    e = _exp(con)
    con.execute("UPDATE expedientes SET carpeta = '../fuera' WHERE id = ?", (e,))
    with pytest.raises(DatoInvalido):
        archivo.carpeta_de(con, e, tmp_path)


def test_guardar_estructura(con):
    archivo.guardar_estructura(con, "CEE", "104_CERTIFICACIONES\\{anio}", "FOTOS\n  \nDocs/Firmados", "FOTOS")
    s = archivo.estructura(con, "CEE")
    assert s["raiz"] == "104_CERTIFICACIONES/{anio}" and archivo.subcarpetas(s) == ["FOTOS", "Docs/Firmados"]
    for raiz, subs, campo in (("../fuera", "", "raiz"), ("a/*/*", "", "raiz"), ("ok", "a?b", "subcarpetas"),
                              ("ok", "x/*", "subcarpetas"), ("", "", "raiz")):
        with pytest.raises(DatoInvalido) as ex:
            archivo.guardar_estructura(con, "CEE", raiz, subs, "FOTOS")
        assert ex.value.campo == campo
    with pytest.raises(DatoInvalido):
        archivo.guardar_estructura(con, "NO_EXISTE", "x", "", "Fotos")


def test_migracion_m53(tmp_path, monkeypatch):
    from cerengest import entidad, esquema

    monkeypatch.setattr(esquema, "VERSION_ACTUAL", 52)
    con, _ = entidad.crear_entidad(tmp_path, "m53", "M53", "comunidad_bienes")
    e = exp.crear_expediente(con, "E25_001", "Antiguo")
    monkeypatch.setattr(esquema, "VERSION_ACTUAL", len(esquema.MIGRACIONES))
    esquema.migrar(con)
    assert con.execute("SELECT carpeta FROM expedientes WHERE id = ?", (e,)).fetchone()[0] is None
    assert con.execute("SELECT count(*) FROM estructuras_carpeta").fetchone()[0] == 10
    con.close()


# --- Web ---------------------------------------------------------------------------------------------------------

def _token(html):
    return re.search(r'name="_token" value="([^"]+)"', html).group(1)


def test_aceptar_crea_la_carpeta(tmp_path, copia_demo, entrar):
    from cerengest.web import crear_app

    con, rec = copia_demo(tmp_path / "e")
    carpeta = tmp_path / "1_ACTIVIDAD"
    carpeta.mkdir()
    c = entrar(crear_app(con, rec, carpeta_documentos=carpeta))
    p = con.execute("SELECT p.id, p.expediente_id FROM presupuestos p WHERE p.estado = 'enviado'").fetchone()
    html = c.get(f"/expedientes/{p['expediente_id']}", headers=H).get_data(as_text=True)
    assert "(provisional)" in html and "Al aceptar el presupuesto" in html
    r = c.post(f"/presupuestos/{p['id']}/aceptar", data={"_token": _token(html)}, headers=H)
    assert r.status_code == 302
    rel = archivo.relativa(con, p["expediente_id"])
    assert "/" in rel and (carpeta / rel).is_dir()
    html = c.get(f"/expedientes/{p['expediente_id']}", headers=H).get_data(as_text=True)
    assert "(provisional)" not in html and "Abrir la carpeta" in html
    # La configuración se ve y se guarda.
    html = c.get("/estudio?seccion=encargos", headers=H).get_data(as_text=True)
    assert "Carpetas de los encargos" in html and "102_EDIFICACIÓN" in html
    r = c.post("/estudio/carpetas", data={"_token": _token(html), "categoria": "OTROS", "raiz": "108_OTROS",
                                          "subcarpetas": "Encargo\nFotos", "carpeta_fotos": "Fotos"}, headers=H)
    assert r.status_code == 302 and archivo.subcarpetas(archivo.estructura(con, "OTROS")) == ["Encargo", "Fotos"]
    con.close()


def test_aceptar_sin_carpeta_no_falla(tmp_path, copia_demo):
    """Sin carpeta de expedientes en el equipo, aceptar sigue funcionando y no crea nada."""
    con, _ = copia_demo(tmp_path / "e")
    p = con.execute("SELECT id, expediente_id FROM presupuestos WHERE estado = 'enviado'").fetchone()
    pres.aceptar(con, p["id"])
    assert archivo.relativa(con, p["expediente_id"]) == con.execute(
        "SELECT codigo FROM expedientes WHERE id = ?", (p["expediente_id"],)).fetchone()[0]
    con.close()
