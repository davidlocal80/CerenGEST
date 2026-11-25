"""P6 · A5.1–A5.2: pantalla de sincronización, unirse desde la pantalla de entidades e hilo en segundo plano."""

import re
import threading
import time

import pytest
from werkzeug.test import Client

from cerengest import claves, entidad
from cerengest import sincronizacion as sync
from cerengest import sync_recepcion as recepcion
from cerengest import terceros as ter
from cerengest import usuarios as us
from cerengest.sync_hilo import Sincronizador
from cerengest.web import crear_app
from cerengest.web.lanzador import Lanzador
from conftest import equipo_nuevo

H = {"Host": "127.0.0.1"}


def _token(html):
    return re.search(r'name="_token" value="([^"]+)"', html).group(1)


@pytest.fixture
def web(tmp_path, entrar):
    con, recuperacion = entidad.crear_entidad(tmp_path / "pcA", "ceren", "CEREN", "comunidad_bienes")
    app = crear_app(con, clave=claves.desde_recuperacion(recuperacion))
    c = entrar(app)
    yield {"c": c, "con": con, "tmp": tmp_path, "recuperacion": recuperacion}
    con.close()


def _post(c, url, datos=None):
    t = _token(c.get("/sincronizacion").get_data(as_text=True))
    return c.post(url, data={"_token": t, **(datos or {})}, follow_redirects=True)


def test_vincular_desde_la_pantalla(web):
    c, con, tmp = web["c"], web["con"], web["tmp"]
    html = c.get("/sincronizacion").get_data(as_text=True)
    assert "no está vinculada" in html
    assert "no está vinculada a la carpeta de sincronización" in c.get("/").get_data(as_text=True)
    r = _post(c, "/sincronizacion/vincular", {"carpeta": str(tmp / "Dropbox"), "usuario": "david", "equipo": "PC"})
    html = r.get_data(as_text=True)
    assert "Entidad vinculada" in html
    assert "Todo al día" in c.get("/sincronizacion").get_data(as_text=True)
    cfg = sync.configuracion(con)
    assert cfg.usuario == "david" and cfg.diario_propio.exists()
    assert list((cfg.carpeta_generacion / "_fotos").glob("*.cgfoto"))
    assert 'class="punto-sync bien"' in c.get("/").get_data(as_text=True)       # cabecera e Inicio
    # «Sincronizar ahora»
    ter.crear_tercero(con, codigo="C_001", nombre="Nuevo")
    html = _post(c, "/sincronizacion/ahora").get_data(as_text=True)
    assert "1 cambio(s) enviado(s)" in html


def test_sin_carpeta_queda_el_error_y_se_ve(web):
    c, con, tmp = web["c"], web["con"], web["tmp"]
    _post(c, "/sincronizacion/vincular", {"carpeta": str(tmp / "Dropbox"), "usuario": "david"})
    (tmp / "Dropbox").rename(tmp / "Dropbox-fuera")                      # Dropbox parado o disco quitado
    html = _post(c, "/sincronizacion/ahora").get_data(as_text=True)
    assert "No se ha podido sincronizar" in html
    assert sync.estado(con)["color"] == "mal"
    assert 'class="punto-sync mal"' in html
    (tmp / "Dropbox-fuera").rename(tmp / "Dropbox")                      # vuelve: sincroniza
    _post(c, "/sincronizacion/ahora")
    assert sync.estado(con)["color"] == "bien"


def test_avisos_se_ven_y_se_dan_por_vistos(web):
    c, con = web["c"], web["con"]
    recepcion.avisar(con, "archivo", "No se ha aplicado el diario x: prueba.", archivo="otro/x.cglog")
    _post(c, "/sincronizacion/vincular", {"carpeta": str(web["tmp"] / "Dropbox"), "usuario": "david"})
    html = c.get("/sincronizacion").get_data(as_text=True)
    assert "prueba." in html
    (aviso,) = recepcion.avisos(con)
    _post(c, f"/sincronizacion/avisos/{aviso['id']}/visto")
    assert recepcion.avisos(con) == []
    assert "aviso(s) de la sincronización" not in c.get("/").get_data(as_text=True)


def test_solo_socios(web, entrar):
    from test_permisos import como

    con = web["con"]
    us.crear(con, "ana", "Ana", "empleado")
    app = crear_app(con, clave=None)
    c = como(app, entrar, "ana")
    assert c.get("/sincronizacion").status_code == 403


# --- Lanzador: unirse y el hilo ----------------------------------------------------------------------------

@pytest.fixture
def lanzador(tmp_path):
    rutas = {c: tmp_path / c for c in ("datos", "copias", "exportaciones", "plantillas", "expedientes", "recibidos",
                                       "sincronizacion")}
    rutas["copias2"] = None
    lz = Lanzador(rutas, avisar=lambda _t: None)
    yield lz
    lz.cerrar()


def test_unirse_desde_la_pantalla_de_entidades_y_el_hilo(tmp_path, lanzador):
    dropbox = tmp_path / "sincronizacion"
    a, recuperacion = entidad.crear_entidad(tmp_path / "pcA", "ceren", "CEREN", "comunidad_bienes")
    ter.crear_tercero(a, codigo="C_001", nombre="Del estudio")
    sync.vincular(a, dropbox, "david")
    sync.sincronizar(a, claves.leer_de_almacen("ceren"))
    equipo_nuevo()
    c = Client(lanzador)
    assert c.get(f"/entrar?c={lanzador.codigo_entrada()}", headers=H).status_code == 302
    html = c.get("/entidades?paso=otras", headers=H).get_data(as_text=True)      # P24: es solo para recuperar
    assert "Unirme con la clave de recuperación" in html and str(dropbox) in html
    r = c.post("/entidades/unirse", headers=H, data={
        "_token": lanzador.puerta.token, "carpeta": str(dropbox), "id": "ceren", "usuario": "socio",
        "equipo": "Portátil", "recuperacion": recuperacion})
    assert r.status_code == 302 and r.headers["Location"].endswith("/"), r.get_data(as_text=True)
    b = lanzador.actual["con"]
    assert b.execute("SELECT nombre FROM terceros WHERE codigo = 'C_001'").fetchone()[0] == "Del estudio"
    hilo = lanzador.actual["sincronizador"]
    assert hilo.activo                                         # vinculada: sincroniza sola
    # lo que se escribe en la web sale al cerrar (última vuelta)
    ter.crear_tercero(b, codigo="C_002", nombre="Desde el portátil")
    lanzador.cerrar()
    assert not hilo.activo
    sync.sincronizar(a, claves.desde_recuperacion(recuperacion))
    assert a.execute("SELECT nombre FROM terceros WHERE codigo = 'C_002'").fetchone()[0] == "Desde el portátil"
    a.close()


def test_unirse_con_datos_mal_no_deja_nada(tmp_path, lanzador):
    c = Client(lanzador)
    c.get(f"/entrar?c={lanzador.codigo_entrada()}", headers=H)
    r = c.post("/entidades/unirse", headers=H, data={
        "_token": lanzador.puerta.token, "carpeta": str(tmp_path / "no-existe"), "id": "ceren", "usuario": "socio",
        "recuperacion": "x"}, follow_redirects=True)
    assert "No hay ninguna entidad" in r.get_data(as_text=True)
    assert lanzador.actual is None


def test_hilo_en_segundo_plano_mientras_la_web_escribe(tmp_path):
    """El hilo sincroniza con su propia conexión mientras otra conexión (la de la web) escribe."""
    dropbox = tmp_path / "Dropbox"
    a, recuperacion = entidad.crear_entidad(tmp_path / "pcA", "ceren", "CEREN", "comunidad_bienes")
    maestra = claves.desde_recuperacion(recuperacion)
    sync.vincular(a, dropbox, "david")
    hilo = Sincronizador(entidad.ruta_de(a), "ceren", maestra, intervalo=0.05, avisar=lambda _t: None)
    hilo.arrancar()
    errores = []

    def escribir():
        try:
            for i in range(40):
                ter.crear_tercero(a, codigo=f"C_{i:03d}", nombre=f"Cliente {i}")
                time.sleep(0.005)
        except Exception as exc:          # pragma: no cover - lo que se comprueba es que no pase
            errores.append(exc)

    w = threading.Thread(target=escribir)
    w.start()
    w.join()
    hilo.parar()
    assert errores == []
    assert a.execute("SELECT count(*) FROM sync_cambios").fetchone()[0] == 0     # todo enviado
    assert sync.estado(a)["color"] == "bien"
    equipo_nuevo()
    b = entidad.unirse_a_entidad(tmp_path / "pcB", dropbox, "ceren", recuperacion, "socio")
    assert b.execute("SELECT count(*) FROM terceros WHERE codigo LIKE 'C_0%'").fetchone()[0] == 40
    a.close()
    b.close()
