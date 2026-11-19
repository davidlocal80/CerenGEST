"""Entregas con versiones (P8, tarea 4)."""

import re

import pytest

from cerengest import entregas
from cerengest import expedientes as exp
from cerengest.terceros import DatoInvalido

H = {"Host": "127.0.0.1"}


@pytest.fixture
def base(con, tmp_path):
    e = exp.crear_expediente(con, "E26_031", "Casa")
    raiz = tmp_path / "E26_031"
    (raiz / "02_PROYECTO" / "08_PLANOS").mkdir(parents=True)
    (raiz / "02_PROYECTO" / "08_PLANOS" / "01_Situacion.pdf").write_bytes(b"%PDF uno")
    (raiz / "02_PROYECTO" / "08_PLANOS" / "01_Situacion.dwg").write_bytes(b"DWG")
    (raiz / "03_GESTION").mkdir()
    (raiz / "03_GESTION" / "01_Situacion.pdf").write_bytes(b"%PDF otro")
    (raiz / "02_PROYECTO" / "~$memoria.docx").write_bytes(b"temporal de Word")
    (raiz / "Correos").mkdir()
    (raiz / "Correos" / "fra.pdf").write_bytes(b"%PDF")
    (raiz / "notas.txt").write_text("x")
    return con, e, tmp_path


def test_archivos_entregables(base):
    con, e, carpeta = base
    rutas = {a["ruta"] for a in entregas.archivos_entregables(con, e, carpeta)}
    assert rutas == {"02_PROYECTO/08_PLANOS/01_Situacion.pdf", "02_PROYECTO/08_PLANOS/01_Situacion.dwg",
                     "03_GESTION/01_Situacion.pdf"}


def test_nueva_entrega_y_versiones(base):
    con, e, carpeta = base
    entregas.nueva(con, e, carpeta, ["02_PROYECTO/08_PLANOS/01_Situacion.pdf", "03_GESTION/01_Situacion.pdf"],
                   "Básico al Ayuntamiento", "2026-11-19")
    v1 = carpeta / "E26_031" / "Entregas" / "v01_2026-11-19"
    assert (v1 / "01_Situacion.pdf").read_bytes() == b"%PDF uno" and (v1 / "01_Situacion_2.pdf").read_bytes() == b"%PDF otro"
    assert (carpeta / "E26_031" / "02_PROYECTO" / "08_PLANOS" / "01_Situacion.pdf").exists()     # el original sigue
    entregas.nueva(con, e, carpeta, ["02_PROYECTO/08_PLANOS/01_Situacion.dwg"], "DWG al cliente", "2026-11-20")
    (x2, x1) = entregas.de_expediente(con, e)
    assert (x1["version"], x2["version"], x2["carpeta"]) == (1, 2, "Entregas/v02_2026-11-20")
    assert x1["archivos"].splitlines() == ["01_Situacion.pdf", "01_Situacion_2.pdf"]
    # Lo ya entregado no se ofrece otra vez como archivo de la carpeta.
    assert not [a for a in entregas.archivos_entregables(con, e, carpeta) if a["ruta"].startswith("Entregas")]


def test_errores_y_nada_a_medias(base, monkeypatch):
    con, e, carpeta = base
    for archivos, descripcion, campo in (([], "x", "archivos"), (["03_GESTION/01_Situacion.pdf"], " ", "descripcion")):
        with pytest.raises(DatoInvalido) as ex:
            entregas.nueva(con, e, carpeta, archivos, descripcion)
        assert ex.value.campo == campo
    for malo in ("Correos/fra.pdf", "notas.txt", "../fuera.pdf", "no_existe.pdf"):
        with pytest.raises(DatoInvalido):
            entregas.nueva(con, e, carpeta, [malo], "x")
    import shutil

    copia = shutil.copy2
    llamadas = []

    def falla(a, b):
        llamadas.append(a)
        if len(llamadas) == 2:
            raise OSError("disco lleno")
        return copia(a, b)

    monkeypatch.setattr(shutil, "copy2", falla)
    with pytest.raises(OSError):
        entregas.nueva(con, e, carpeta, ["03_GESTION/01_Situacion.pdf", "02_PROYECTO/08_PLANOS/01_Situacion.dwg"], "x",
                       "2026-11-19")
    assert not entregas.de_expediente(con, e) and not (carpeta / "E26_031" / "Entregas" / "v01_2026-11-19").exists()


def test_migracion_m56(tmp_path, monkeypatch):
    from cerengest import entidad, esquema

    monkeypatch.setattr(esquema, "VERSION_ACTUAL", 55)
    con, _ = entidad.crear_entidad(tmp_path, "m56", "M56", "comunidad_bienes")
    monkeypatch.setattr(esquema, "VERSION_ACTUAL", len(esquema.MIGRACIONES))
    esquema.migrar(con)
    assert con.execute("SELECT count(*) FROM entregas").fetchone()[0] == 0
    con.close()


def test_pantalla(tmp_path, copia_demo, entrar):
    from cerengest.web import crear_app

    con, rec = copia_demo(tmp_path / "e")
    carpeta = tmp_path / "1_ACTIVIDAD"
    (id_e, codigo) = con.execute("SELECT id, codigo FROM expedientes ORDER BY codigo LIMIT 1").fetchone()
    (carpeta / codigo).mkdir(parents=True)
    (carpeta / codigo / "plano.pdf").write_bytes(b"%PDF")
    c = entrar(crear_app(con, rec, carpeta_documentos=carpeta))
    html = c.get(f"/entregas/{id_e}", headers=H).get_data(as_text=True)
    assert "plano.pdf" in html and "Ninguna todavía" in html
    token = re.search(r'name="_token" value="([^"]+)"', html).group(1)
    r = c.post(f"/entregas/{id_e}/nueva", data={"_token": token, "archivo": "plano.pdf", "descripcion": "Al cliente",
                                                "fecha": "2026-11-19"}, headers=H)
    assert r.status_code == 302 and (carpeta / codigo / "Entregas" / "v01_2026-11-19" / "plano.pdf").exists()
    html = c.get(f"/expedientes/{id_e}", headers=H).get_data(as_text=True)
    assert "Entregas (1)" in html and "v01 · 19/11/2026 · Al cliente" in html
