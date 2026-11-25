"""P6 · B1, B3, B5 en la web: Usuarios → Equipos, pedir acceso desde la pantalla de entidades, las pantallas del
colaborador sobre su copia parcial y el cambio de la clave maestra desde Copias y claves."""

import re

import pytest
from werkzeug.test import Client

from cerengest import claves, entidad
from cerengest import sincronizacion as sync
from cerengest import sync_limitado as limitado
from cerengest import usuarios as us
from cerengest.web import crear_app, permisos
from cerengest.web.lanzador import Lanzador
from test_permisos import _gets, como
from test_sync_colaboradores import Escenario

H = {"Host": "127.0.0.1"}


def _token(c, url):
    return re.search(r'name="_token" value="([^"]+)"', c.get(url).get_data(as_text=True)).group(1)


@pytest.fixture
def esc(tmp_path):
    e = Escenario(tmp_path)
    yield e
    e.cerrar()


def test_equipos_aprobar_con_codigo_y_dar_de_baja(esc, entrar, tmp_path):
    app = crear_app(esc.a, clave=esc.maestra)
    c = como(app, entrar, "david")
    html = c.get("/usuarios/equipos").get_data(as_text=True)
    assert "Portátil de Carla" in html and "Código de este equipo" in html
    assert esc.pedido["codigo"] not in html                 # el código lo lee la persona, no sale aquí
    t = _token(c, "/usuarios/equipos")
    malo = "1111 1111" if esc.pedido["codigo"] != "1111 1111" else "2222 2222"
    c.post("/usuarios/equipos/aprobar", data={"_token": t, "dispositivo": esc.pedido["dispositivo"], "codigo": malo})
    assert not esc.a.execute("SELECT 1 FROM dispositivos WHERE id = ?", (esc.pedido["dispositivo"],)).fetchone()
    r = c.post("/usuarios/equipos/aprobar", data={"_token": t, "dispositivo": esc.pedido["dispositivo"],
                                                  "codigo": esc.pedido["codigo"].replace(" ", "")})
    assert r.status_code == 302
    assert esc.a.execute("SELECT aprobado_por FROM dispositivos WHERE id = ?",
                         (esc.pedido["dispositivo"],)).fetchone()[0] == "david"
    # carpeta de intercambio
    r = c.post("/usuarios/carla/intercambio", data={"_token": t, "carpeta": "Otra carpeta"})
    assert esc.a.execute("SELECT carpeta FROM intercambios WHERE usuario_id = 'carla'").fetchone()[0] == "Otra carpeta"
    c.post("/usuarios/carla/intercambio", data={"_token": t, "carpeta": "..\\fuera"})
    assert esc.a.execute("SELECT carpeta FROM intercambios WHERE usuario_id = 'carla'").fetchone()[0] == "Otra carpeta"
    # baja
    r = c.post(f"/usuarios/equipos/{esc.pedido['dispositivo']}/baja", data={"_token": t})
    assert esc.a.execute("SELECT activo FROM dispositivos WHERE id = ?", (esc.pedido["dispositivo"],)).fetchone()[0] == 0
    # solo socios
    carla = como(app, entrar, "carla")
    assert carla.get("/usuarios/equipos").status_code == 403


def test_pedir_acceso_y_crear_la_copia_desde_la_pantalla_de_entidades(esc, tmp_path):
    limitado.anular_pedido("ceren")
    rutas = {k: tmp_path / "pcC2" / k for k in ("datos", "copias", "exportaciones", "plantillas", "expedientes",
                                                "recibidos", "sincronizacion")}
    rutas["copias2"] = None
    lz = Lanzador(rutas, avisar=lambda _t: None)
    try:
        c = Client(lz)
        assert c.get(f"/entrar?c={lz.codigo_entrada()}", headers=H).status_code == 302
        r = c.post("/entidades/pedir-acceso", headers=H, data={
            "_token": lz.puerta.token, "carpeta": str(esc.intercambio), "id": "ceren", "usuario": "carla",
            "equipo": "Portátil de Carla"})
        assert r.status_code == 302
        [pedido] = limitado.pedidos()
        html = c.get("/entidades", headers=H).get_data(as_text=True)
        assert pedido["codigo"] in html and "Crear mi copia" not in html
        from cerengest import sync_paquetes as paquetes

        paquetes.aprobar(esc.a, sync.configuracion(esc.a), pedido["dispositivo"], pedido["codigo"])
        esc.sinc(esc.a)
        html = c.get("/entidades", headers=H).get_data(as_text=True)
        [pedido] = limitado.pedidos()
        codigo_socio = pedido["paquete"]["codigo_socio"]
        assert "Crear mi copia" in html and codigo_socio in html and "David" in html
        r = c.post("/entidades/acceso/ceren/crear", headers=H, data={"_token": lz.puerta.token,
                                                                       "codigo": codigo_socio})
        assert r.status_code == 302 and r.headers["Location"].endswith("/"), r.get_data(as_text=True)
        con = lz.actual["con"]
        assert entidad.es_limitada(con)
        assert [f[0] for f in con.execute("SELECT id FROM expedientes")] == [esc.e1]
        assert lz.actual["sincronizador"] is not None and lz.actual["sincronizador"].activo
        assert limitado.pedidos() == []
    finally:
        lz.cerrar()


def test_pantallas_del_colaborador_en_su_copia(esc, entrar, tmp_path):
    con = esc.aprobar_y_crear()
    app = crear_app(con, clave=None, carpeta_recibidos=tmp_path / "recibidos",
                    carpeta_documentos=tmp_path / "expedientes", carpeta_plantillas=tmp_path / "plantillas")
    c = como(app, entrar, "carla")
    valores = {"id_expediente": esc.e1, "id_usuario": "carla", "id_presupuesto": "x", "id_tercero": "x",
               "id_op": "x", "id_doc": "x", "id_p": "x", "id_r": "x", "id_e": "x", "id_adjunto": "x", "modelo": "303", "anio": 2026,
               "periodo": "2T", "tipo": "gasto_factura", "id_evento": "x", "id_tarea": "x", "id_adjunto_obra": "x", "id_entrada": "x",
               "id_acta": "x", "id_hito": "x", "id_rc": "x", "id_propuesta": "x", "id_i": "x",
               "nombre": "x.docx", "id_pregunta": "x",
               "id_proforma": "x", "id_factura": "x", "id_operacion": "x", "id_documento": "x", "accion": "x"}
    abiertas = 0
    for endpoint, url in _gets(app, valores):
        r = c.get(url)
        assert r.status_code != 500, url
        if r.status_code == 200:
            abiertas += 1
    assert abiertas >= 5
    for url in ("/", "/expedientes", f"/expedientes/{esc.e1}", "/horas", "/agenda", "/agenda?vista=lista"):
        assert c.get(url).status_code == 200, url
    ficha = c.get(f"/expedientes/{esc.e1}").get_data(as_text=True)
    assert "Contactos" in ficha and "958000001" in ficha
    # y apunta sus horas desde la web
    t = _token(c, "/horas")
    hoy = __import__("datetime").date.today().isoformat()
    r = c.post("/horas", data={"_token": t, "fecha": hoy, "horas": "2", "tipo": "TECNICO", "nota": "desde su equipo",
                               "persona_id": esc.persona, "destino": f"e:{esc.e1}"})
    assert r.status_code == 302
    sync.sincronizar(con, None)
    sync.sincronizar(esc.a, esc.maestra)
    assert esc.a.execute("SELECT count(*) FROM partes_horas WHERE nota = 'desde su equipo'").fetchone()[0] == 1


def test_cambiar_la_clave_maestra_desde_copias_y_claves(esc, entrar):
    app = crear_app(esc.a, clave=esc.maestra)
    c = como(app, entrar, "david")
    us.fijar_contrasena(esc.a, "david", "una contraseña larga")
    assert "Preparar una clave nueva" in c.get("/copias").get_data(as_text=True)
    t = _token(c, "/copias")
    r = c.post("/copias/clave-maestra/preparar", data={"_token": t, "contrasena": "mal"})
    assert r.status_code == 302 and claves.leer_maestra_nueva("ceren") is None
    html = c.post("/copias/clave-maestra/preparar", data={"_token": t, "contrasena": "una contraseña larga"}
                  ).get_data(as_text=True)
    texto = re.search(r"[A-Z2-7]{4}(?:-[A-Z2-7]{4}){13}", html).group(0)
    assert claves.desde_recuperacion(texto) == claves.leer_maestra_nueva("ceren")
    html = c.post("/copias/clave-maestra/confirmar", data={"_token": t, "control": "XXXX"}).get_data(as_text=True)
    assert texto in html and sync.configuracion(esc.a).generacion == 1
    r = c.post("/copias/clave-maestra/confirmar", data={"_token": t, "control": texto.rsplit("-", 1)[1].lower()})
    assert r.status_code == 302
    assert sync.configuracion(esc.a).generacion == 2
    assert claves.leer_de_almacen("ceren") == claves.desde_recuperacion(texto)
    assert permisos.solo_socios("copia_maestra_confirmar")
