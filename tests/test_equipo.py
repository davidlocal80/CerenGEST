"""P16: carpetas de partida de este equipo, en desarrollo y en una instalación."""

from pathlib import Path

import pytest

from cerengest import equipo


@pytest.fixture
def instalado(tmp_path, monkeypatch):
    """Como si CerenGEST estuviera instalado: sin `pyproject.toml` junto al paquete y con las carpetas de Windows
    de un usuario inventado dentro de `tmp_path`."""
    monkeypatch.setenv("CERENGEST_EQUIPO", str(tmp_path / "appdata" / "equipo.json"))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))
    for variable in ("OneDrive", "OneDriveConsumer", "OneDriveCommercial"):
        monkeypatch.delenv(variable, raising=False)
    monkeypatch.setattr(equipo, "en_desarrollo", lambda: False)
    monkeypatch.setattr(equipo, "_documentos_de_windows", lambda: tmp_path / "Documentos")
    return tmp_path


def test_en_desarrollo_las_carpetas_cuelgan_del_programa(tmp_path, monkeypatch):
    monkeypatch.setenv("CERENGEST_EQUIPO", str(tmp_path / "equipo.json"))
    assert equipo.en_desarrollo()
    rutas = equipo.leer()
    assert rutas["datos"] == equipo.RAIZ / "datos" and rutas["plantillas"] == equipo.RAIZ / "plantillas"
    assert rutas["expedientes"] == equipo.RAIZ / "exportaciones" / "documentos" and rutas["copias2"] is None
    assert equipo.avisos() == [] and equipo.raiz_anterior() is None


def test_instalado_las_carpetas_quedan_fuera_del_programa(instalado):
    rutas = equipo.leer()
    local, documentos = instalado / "local" / "CerenGEST", instalado / "Documentos" / "CerenGEST"
    assert rutas["datos"] == local / "datos" and rutas["copias"] == local / "copias"
    assert rutas["plantillas"] == documentos / "plantillas"
    assert rutas["exportaciones"] == documentos / "exportaciones"
    assert rutas["expedientes"] == documentos / "expedientes"     # ya no cuelga de las exportaciones
    assert rutas["sincronizacion"] == documentos / "sincronizacion" and rutas["recibidos"] == documentos / "recibidos"
    assert rutas["personal"] == documentos / "personal" and rutas["copias2"] is None
    assert not any(rutas[r.clave] == equipo.RAIZ / r.en_programa for r in equipo.RUTAS if not r.opcional)
    assert equipo.avisos() == []
    assert not local.exists() and not documentos.exists()         # leer no crea nada


def test_instalado_con_documentos_en_onedrive_lo_abierto_no_sube_a_la_nube(instalado, monkeypatch):
    nube = instalado / "OneDrive" / "Documentos"
    monkeypatch.setattr(equipo, "_documentos_de_windows", lambda: nube)
    rutas = equipo.leer()
    local = instalado / "local" / "CerenGEST"
    assert rutas["exportaciones"] == local / "exportaciones" and rutas["personal"] == local / "personal"
    assert rutas["plantillas"] == nube / "CerenGEST" / "plantillas"       # las plantillas sí pueden ir
    [aviso] = equipo.avisos()
    assert "OneDrive" in aviso and str(local) in aviso


def test_avisa_si_una_carpeta_elegida_esta_en_onedrive(instalado, monkeypatch):
    monkeypatch.setenv("OneDrive", str(instalado / "Nube"))
    equipo.guardar({"exportaciones": str(instalado / "Nube" / "Informes")})
    [aviso] = equipo.avisos()
    assert "Exportaciones e informes" in aviso and "sube" in aviso
    assert equipo.dentro_de_onedrive(Path("C:/Users/ana/OneDrive - Estudio/Documentos"))
    assert not equipo.dentro_de_onedrive(Path("C:/Users/ana/Documents"))


def test_datos_en_la_carpeta_del_codigo_de_antes_se_usan_y_se_avisa(instalado):
    codigo = instalado / "CerenGEST1"
    (codigo / "datos").mkdir(parents=True)
    (codigo / "datos" / "ceren.cgdb").write_bytes(b"x")
    (codigo / "plantillas").mkdir()                               # vacía: no cuenta
    equipo.guardar_seccion("programa", {"raiz_desarrollo": str(codigo)})

    rutas = equipo.leer()
    assert rutas["datos"] == codigo / "datos"                     # se usan donde están
    assert rutas["plantillas"] == instalado / "Documentos" / "CerenGEST" / "plantillas"
    assert (codigo / "datos" / "ceren.cgdb").exists()             # nada se ha movido
    [aviso] = equipo.avisos()
    assert "ubicación anterior" in aviso and str(codigo / "datos") in aviso

    # En cuanto la persona escribe la ruta, manda lo que ha escrito y desaparece el aviso.
    equipo.guardar({"datos": str(instalado / "nueva")})
    assert equipo.leer()["datos"] == instalado / "nueva" and equipo.avisos() == []


def test_arrancar_desde_el_codigo_deja_dicho_donde_esta(tmp_path, monkeypatch):
    monkeypatch.setenv("CERENGEST_EQUIPO", str(tmp_path / "equipo.json"))
    equipo.anotar_raiz_desarrollo()
    assert equipo.leer_seccion("programa") == {"raiz_desarrollo": str(equipo.RAIZ)}
    assert not equipo.configurado()                               # eso no es haber elegido las carpetas
    marca = (tmp_path / "equipo.json").stat().st_mtime_ns
    equipo.anotar_raiz_desarrollo()                               # la segunda vez no escribe
    assert (tmp_path / "equipo.json").stat().st_mtime_ns == marca

    monkeypatch.setattr(equipo, "en_desarrollo", lambda: False)   # una instalación no anota nada
    monkeypatch.setenv("CERENGEST_EQUIPO", str(tmp_path / "otro.json"))
    equipo.anotar_raiz_desarrollo()
    assert not (tmp_path / "otro.json").exists()


def test_documentos_de_windows_es_una_carpeta_completa():
    assert equipo._documentos_de_windows().is_absolute()


def test_este_equipo_ensena_los_avisos_de_las_carpetas(con, tmp_path, entrar, monkeypatch):
    from cerengest.web import crear_app

    monkeypatch.setenv("CERENGEST_EQUIPO", str(tmp_path / "equipo.json"))
    monkeypatch.setattr(equipo, "avisos", lambda: ["«Datos» sigue en la ubicación anterior (X:\\viejo\\datos)."])
    html = entrar(crear_app(con)).get("/este-equipo").get_data(as_text=True)
    assert "sigue en la ubicación anterior" in html and "aún no tiene sus carpetas configuradas" in html
