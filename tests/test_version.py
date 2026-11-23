"""P16: número de versión del programa, visible en «Este equipo», y versión de cada equipo en «Sincronización»."""

import re

import cerengest
from cerengest import sincronizacion as sync
from cerengest import terceros as ter
from cerengest import version
from test_permisos import como
from test_sincronizacion import entorno, sinc  # noqa: F401  (fixture de dos equipos con su «Dropbox»)


def test_la_version_va_por_fecha_y_esta_en_un_solo_sitio():
    assert re.fullmatch(r"20\d\d\.(1[0-2]|[1-9])\.\d+", cerengest.__version__)
    assert version.PROGRAMA == cerengest.__version__
    texto = (version.descripcion()["carpeta"] / "pyproject.toml").read_text(encoding="utf-8")
    assert 'dynamic = ["version"]' in texto and not re.search(r'^version\s*=\s*"', texto, re.M)


def test_orden_de_versiones():
    assert version.orden("2026.11.1") < version.orden("2026.11.2") < version.orden("2026.12.1") < version.orden("2027.1.1")
    assert version.orden("2026.9.3") < version.orden("2026.11.1")          # por números, no por letras
    assert version.orden(None) == version.orden("lo que sea") == () < version.orden("0.1")


def test_descripcion_del_programa():
    d = version.descripcion()
    from cerengest import esquema

    assert d["programa"] == cerengest.__version__ and d["esquema"] == esquema.VERSION_ACTUAL >= 63
    assert d["instalado"] is False                                          # las pruebas corren sobre el código


def test_migracion_m63(tmp_path, monkeypatch):
    from cerengest import entidad, esquema

    monkeypatch.setattr(esquema, "VERSION_ACTUAL", 62)
    con, _ = entidad.crear_entidad(tmp_path, "m63", "M63", "comunidad_bienes")
    ter.crear_tercero(con, codigo="C_001", nombre="Ana Ruiz")
    assert not con.execute("SELECT 1 FROM sqlite_master WHERE name = 'sync_equipos'").fetchone()
    monkeypatch.setattr(esquema, "VERSION_ACTUAL", len(esquema.MIGRACIONES))
    assert esquema.migrar(con) >= 63
    assert con.execute("SELECT count(*) FROM sync_equipos").fetchone()[0] == 0
    assert con.execute("SELECT count(*) FROM terceros").fetchone()[0] == 1          # lo que había sigue
    assert "sync_equipos" not in sync.tablas_sincronizadas(con)                     # es de cada equipo
    con.close()


def _por_nombre(con):
    return {e["nombre"]: e for e in sync.equipos(con)}


def test_cada_equipo_sabe_la_version_de_los_demas(entorno):  # noqa: F811
    a, b = entorno["a"], entorno["b"]
    ter.crear_tercero(a, codigo="C_010", nombre="Luis Mora")
    sinc(a); sinc(b); sinc(a)
    en_b, en_a = _por_nombre(b), _por_nombre(a)
    assert en_b["PC estudio"]["version"] == version.PROGRAMA and en_b["PC estudio"]["estado"] == "igual"
    assert en_b["Portátil"]["este"] and en_b["Portátil"]["version"] == version.PROGRAMA
    assert en_a["Portátil"]["estado"] == "igual"                 # su alta llegó en su propio diario
    assert sync.equipos_sin_actualizar(a) == sync.equipos_sin_actualizar(b) == {"anteriores": [], "posteriores": []}


def test_avisa_de_los_equipos_sin_actualizar_y_del_que_va_por_detras(entorno, monkeypatch):  # noqa: F811
    a, b = entorno["a"], entorno["b"]
    monkeypatch.setattr(sync, "PROGRAMA", "2026.10.4")           # el portátil sigue con la versión del mes pasado
    ter.crear_tercero(b, codigo="C_020", nombre="Eva Gil")
    sinc(b)
    monkeypatch.setattr(sync, "PROGRAMA", version.PROGRAMA)
    sinc(a)
    assert _por_nombre(a)["Portátil"]["version"] == "2026.10.4"
    assert sync.equipos_sin_actualizar(a) == {"anteriores": ["Portátil"], "posteriores": []}

    monkeypatch.setattr(sync, "PROGRAMA", "2099.1.1")            # y ahora se adelanta a todos
    ter.crear_tercero(b, codigo="C_021", nombre="Ivo Paz")
    sinc(b)
    monkeypatch.setattr(sync, "PROGRAMA", version.PROGRAMA)
    sinc(a)
    assert sync.equipos_sin_actualizar(a) == {"anteriores": [], "posteriores": ["Portátil"]}


def test_un_equipo_de_antes_de_p16_cuenta_como_sin_actualizar(entorno):  # noqa: F811
    """Sus cambios no traen versión: se sabe que es anterior, pero no cuál."""
    a, b = entorno["a"], entorno["b"]
    sinc(b); sinc(a)                                             # el alta del portátil llega al PC del estudio
    portatil = next(e["id"] for e in sync.equipos(a) if e["nombre"] == "Portátil")
    version.anotar_recibida(a, portatil, None, "2099-01-02T10:00:00+00:00")
    fila = _por_nombre(a)["Portátil"]
    assert fila["version"] is None and fila["estado"] == "anterior"
    assert sync.equipos_sin_actualizar(a)["anteriores"] == ["Portátil"]
    # Un cambio más antiguo que lo anotado no deshace lo sabido; uno más nuevo, sí.
    version.anotar_recibida(a, portatil, "2099.1.1", "2099-01-01T10:00:00+00:00")
    assert _por_nombre(a)["Portátil"]["estado"] == "anterior"
    version.anotar_recibida(a, portatil, version.PROGRAMA, "2099-01-03T10:00:00+00:00")
    assert _por_nombre(a)["Portátil"]["estado"] == "igual"
    # Un equipo dado de baja no cuenta en el aviso.
    version.anotar_recibida(a, portatil, None, "2099-01-04T10:00:00+00:00")
    a.execute("UPDATE dispositivos SET activo = 0 WHERE id = ?", (portatil,))
    assert sync.equipos_sin_actualizar(a)["anteriores"] == []
    assert b is not None


def test_pantallas_ensenan_la_version(entorno, entrar, monkeypatch):  # noqa: F811
    from cerengest import claves
    from cerengest.web import crear_app

    a, b = entorno["a"], entorno["b"]
    monkeypatch.setattr(sync, "PROGRAMA", "2026.10.4")
    ter.crear_tercero(b, codigo="C_030", nombre="Sol Rey")
    sinc(b)
    monkeypatch.setattr(sync, "PROGRAMA", version.PROGRAMA)
    sinc(a)
    c = como(crear_app(a, clave=claves.leer_de_almacen("ceren")), entrar, "david")
    html = c.get("/sincronizacion").get_data(as_text=True)
    assert "Hay equipos sin actualizar: Portátil" in html and "2026.10.4" in html and "el mismo día" in html
    html = c.get("/este-equipo").get_data(as_text=True)
    assert f"CerenGEST {version.PROGRAMA}" in html and f"M{version.descripcion()['esquema']}" in html
