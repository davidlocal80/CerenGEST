"""P24: unirse a una entidad con una invitación (socio y colaborador), con dos «equipos» y una carpeta de
sincronización de prueba. Cada equipo tiene su propio almacén de claves."""

from datetime import datetime, timedelta

import keyring
import pytest

from cerengest import claves, entidad, equipo
from cerengest import sincronizacion as sync
from cerengest import sync_invitaciones as inv
from cerengest import sync_limitado
from cerengest import sync_paquetes as paquetes
from cerengest import terceros as ter
from cerengest import usuarios as us
from cerengest.terceros import DatoInvalido
from conftest import AlmacenMemoria

CONTRASENA = "contraseña del administrador"


class Dos:
    """Dos equipos: A (el del administrador) y B (el nuevo), cada uno con su almacén y su carpeta de datos."""

    def __init__(self, tmp_path):
        self.almacen = {"A": AlmacenMemoria(), "B": AlmacenMemoria()}
        self.datos = {"A": tmp_path / "pcA", "B": tmp_path / "pcB"}
        self.dropbox = tmp_path / "dropbox"
        self.dropbox.mkdir()

    def en(self, cual):
        keyring.set_keyring(self.almacen[cual])


@pytest.fixture
def dos(tmp_path, almacen_memoria):
    d = Dos(tmp_path)
    d.en("A")
    a, _ = entidad.crear_con_administrador(d.datos["A"], "ceren", "CEREN", "comunidad_bienes", usuario="david",
                                           nombre_usuario="David", contrasena=CONTRASENA, repetida=CONTRASENA)
    ter.crear_tercero(a, codigo="C_001", nombre="Del estudio")
    sync.vincular(a, d.dropbox, "david")
    sync.sincronizar(a, claves.leer_de_almacen("ceren"))
    d.a = a
    yield d
    d.en("A")
    a.close()


def _aprobar(d, solicitud_codigo):
    d.en("A")
    cfg = sync.configuracion(d.a)
    pend = paquetes.pendientes(d.a, cfg)
    assert len(pend) == 1
    return pend[0], paquetes.aprobar(d.a, cfg, pend[0]["dispositivo"], solicitud_codigo, quien="david")


def test_un_socio_se_une_con_una_invitacion_sin_la_clave_de_recuperacion(dos):
    d = dos
    us.crear(d.a, "miguel", "Miguel", "socio")
    _, codigo = inv.crear(d.a, "miguel", quien="david")
    assert len(inv.limpiar(codigo)) == 12
    # en la base no está el código, solo su verificador
    assert codigo not in str(d.a.execute("SELECT * FROM invitaciones").fetchall())
    # el equipo de Miguel pide unirse en la carpeta de la entidad
    d.en("B")
    pedido = sync_limitado.pedir_acceso(d.datos["B"], d.dropbox, "ceren", "miguel", "PC de Miguel", invitacion=codigo)
    assert [p["socio_listo"] for p in sync_limitado.pedidos()] == [False]
    # el administrador la ve con su invitación válida y la aprueba con las 8 cifras
    d.en("A")
    pend = paquetes.pendientes(d.a, sync.configuracion(d.a))
    assert pend[0]["invitacion"] == "valida" and pend[0]["usuario"] == "miguel"
    with pytest.raises(DatoInvalido, match="no coincide"):
        paquetes.aprobar(d.a, sync.configuracion(d.a), pend[0]["dispositivo"], "0000 0000", quien="david")
    _aprobar(d, pedido["codigo"])
    assert inv.de_usuario(d.a, "miguel")[0]["estado"] == "usada"
    # el equipo de Miguel recibe la clave de la entidad y se une
    d.en("B")
    assert [p["socio_listo"] for p in sync_limitado.pedidos()] == [True]
    b = inv.unirse(d.datos["B"], "ceren")
    try:
        assert b.execute("SELECT nombre FROM terceros WHERE codigo = 'C_001'").fetchone()[0] == "Del estudio"
        maestra_b = claves.leer_de_almacen("ceren")
        d.en("A")
        assert maestra_b is not None and maestra_b == claves.leer_de_almacen("ceren")   # la misma, sin dictarla
        d.en("B")
        cfg_b = sync.configuracion(b)
        assert cfg_b.dispositivo == pedido["dispositivo"] and cfg_b.usuario == "miguel"
        assert sync_limitado.pedidos() == [] and claves.leer_invitacion("ceren", pedido["dispositivo"]) is None
        # Miguel aún no tiene contraseña: la pone él, en su equipo
        assert us.puede_poner_la_primera(b, "miguel") and not us.puede_poner_la_primera(b, "david")
        # sincronizan en los dos sentidos
        ter.crear_tercero(b, codigo="C_002", nombre="Desde el PC de Miguel")
        sync.sincronizar(b, claves.leer_de_almacen("ceren"))
        d.en("A")
        informe = sync.sincronizar(d.a, claves.leer_de_almacen("ceren"))
        assert not informe.avisos, informe.avisos
        assert d.a.execute("SELECT nombre FROM terceros WHERE codigo = 'C_002'").fetchone()[0] == "Desde el PC de Miguel"
    finally:
        b.close()


def test_invitacion_mala_caducada_o_usada(dos):
    d = dos
    us.crear(d.a, "miguel", "Miguel", "socio")
    _, codigo = inv.crear(d.a, "miguel", quien="david")
    # con un código que no es
    d.en("B")
    otro = "ABCD-EFGH-JKLM" if inv.limpiar(codigo) != "ABCDEFGHJKLM" else "MNPQ-RSTU-VWXY"
    pedido = sync_limitado.pedir_acceso(d.datos["B"], d.dropbox, "ceren", "miguel", "PC", invitacion=otro)
    d.en("A")
    pend = paquetes.pendientes(d.a, sync.configuracion(d.a))
    assert pend[0]["invitacion"] == "no_valida"
    with pytest.raises(DatoInvalido, match="no vale"):
        paquetes.aprobar(d.a, sync.configuracion(d.a), pend[0]["dispositivo"], pedido["codigo"], quien="david")
    # caducada: la misma solicitud con el código bueno, pero la invitación es de hace 8 días
    d.en("B")
    sync_limitado.anular_pedido("ceren")
    d.en("A")
    viejo, codigo_viejo = inv.crear(d.a, "miguel", quien="david", hoy=datetime.now() - timedelta(days=8))
    assert next(i for i in inv.de_usuario(d.a, "miguel") if i["id"] == viejo)["estado"] == "caducada"
    d.en("B")
    for ruta in (d.dropbox / "ceren" / "_solicitudes").glob("*.json"):
        ruta.unlink()
    pedido = sync_limitado.pedir_acceso(d.datos["B"], d.dropbox, "ceren", "miguel", "PC", invitacion=codigo_viejo)
    d.en("A")
    with pytest.raises(DatoInvalido, match="no vale"):
        paquetes.aprobar(d.a, sync.configuracion(d.a), paquetes.pendientes(d.a, sync.configuracion(d.a))[0]
                         ["dispositivo"], pedido["codigo"], quien="david")
    # usada: se aprueba una vez con la buena y una segunda solicitud con el mismo código ya no vale
    d.en("B")
    sync_limitado.anular_pedido("ceren")
    for ruta in (d.dropbox / "ceren" / "_solicitudes").glob("*.json"):
        ruta.unlink()
    pedido = sync_limitado.pedir_acceso(d.datos["B"], d.dropbox, "ceren", "miguel", "PC", invitacion=codigo)
    _aprobar(d, pedido["codigo"])
    d.en("B")
    sync_limitado.anular_pedido("ceren")
    pedido = sync_limitado.pedir_acceso(d.datos["B"], d.dropbox, "ceren", "miguel", "Otro PC", invitacion=codigo)
    d.en("A")
    pend = paquetes.pendientes(d.a, sync.configuracion(d.a))
    assert [p["invitacion"] for p in pend] == ["no_valida"]
    # anular
    id_inv, _ = inv.crear(d.a, "miguel", quien="david")
    inv.anular(d.a, id_inv, quien="david")
    with pytest.raises(DatoInvalido, match="ya no está pendiente"):
        inv.anular(d.a, id_inv, quien="david")


def test_un_socio_no_se_aprueba_sin_invitacion(dos):
    d = dos
    us.crear(d.a, "miguel", "Miguel", "socio")
    d.en("B")
    pedido = sync_limitado.pedir_acceso(d.datos["B"], d.dropbox, "ceren", "miguel", "PC")
    d.en("A")
    with pytest.raises(DatoInvalido, match="invitación válida"):
        _aprobar(d, pedido["codigo"])
    with pytest.raises(DatoInvalido, match="socio"):
        inv.crear(d.a, "miguel", quien="miguel_no_es")


def test_un_colaborador_se_une_con_su_invitacion(dos):
    from cerengest import sync_accesos

    d = dos
    us.crear(d.a, "colab", "Colaborador", "colaborador")
    intercambio = d.dropbox.parent / "CerenGEST colab"
    intercambio.mkdir()
    sync_accesos.fijar_intercambio(d.a, "colab", intercambio.name, quien="david")
    _, codigo = inv.crear(d.a, "colab", quien="david")
    d.en("B")
    pedido = sync_limitado.pedir_acceso(d.datos["B"], intercambio, "ceren", "colab", "Portátil", invitacion=codigo)
    _, solicitud = _aprobar(d, pedido["codigo"])
    assert solicitud["invitacion"] == "valida" and inv.de_usuario(d.a, "colab")[0]["estado"] == "usada"
    # un colaborador no recibe la clave de la entidad: su paquete de siempre, al sincronizar
    assert not list(d.dropbox.glob("ceren/g*/_accesos/*.cgacc"))
    sync.sincronizar(d.a, claves.leer_de_almacen("ceren"))
    d.en("B")
    [p] = sync_limitado.pedidos()
    assert not p["socio_listo"] and p["paquete"] is not None
    b = sync_limitado.crear_copia(d.datos["B"], "ceren", p["paquete"]["codigo_socio"])
    try:
        assert entidad.es_limitada(b) and claves.leer_de_almacen("ceren") is None
        # su contraseña vale solo en su equipo: el paquete siguiente no la pisa
        assert us.puede_poner_la_primera(b, "colab")
        us.fijar_contrasena(b, "colab", "contraseña del colaborador")
        d.en("A")
        ter.crear_tercero(d.a, codigo="C_003", nombre="Otro cliente")
        sync.sincronizar(d.a, claves.leer_de_almacen("ceren"))
        d.en("B")
        sync.sincronizar(b, None)
        assert us.comprobar_contrasena(b, "colab", "contraseña del colaborador")
    finally:
        b.close()


def test_invitacion_de_punta_a_punta_en_las_pantallas(dos, entrar, cambiar_a, tmp_path):
    """El administrador invita desde la ficha, el equipo nuevo pide desde la pantalla de entidades, el
    administrador aprueba en Equipos y el equipo nuevo entra y elige su contraseña."""
    import re

    from werkzeug.test import Client

    from cerengest.web import crear_app
    from cerengest.web.lanzador import Lanzador

    d = dos
    us.crear(d.a, "miguel", "Miguel", "socio")
    app_a = crear_app(d.a)
    ca = cambiar_a(entrar(app_a), "david")
    ficha = ca.get("/usuarios/miguel").get_data(as_text=True)
    assert "Invitar" in ficha
    token = re.search(r'name="_token" value="([^"]+)"', ficha).group(1)
    html = ca.post("/usuarios/miguel/invitacion", data={"_token": token}).get_data(as_text=True)
    codigo = re.search(r'<code style="font-size:20px">([A-Z0-9-]+)</code>', html).group(1)
    assert str(d.dropbox) in html and "ceren" in html
    assert "pendiente" in ca.get("/usuarios/miguel").get_data(as_text=True)
    assert codigo not in ca.get("/usuarios/miguel").get_data(as_text=True)      # solo se enseña una vez
    # el equipo de Miguel
    d.en("B")
    rutas = {c: tmp_path / "B" / c for c in ("copias", "exportaciones", "plantillas", "expedientes", "recibidos")}
    rutas.update(datos=d.datos["B"], copias2=None)
    lz = Lanzador(rutas, avisar=lambda _t: None)
    H = {"Host": "127.0.0.1"}
    try:
        cb = Client(lz)
        cb.get(f"/entrar?c={lz.codigo_entrada()}", headers=H)
        assert "Código de invitación" in cb.get("/entidades?paso=unirse", headers=H).get_data(as_text=True)
        r = cb.post("/entidades/invitacion", headers=H, data={
            "_token": lz.puerta.token, "carpeta": str(d.dropbox), "id": "ceren", "usuario": "miguel",
            "invitacion": codigo.lower(), "equipo": "PC de Miguel"})
        assert r.status_code == 302
        html = cb.get("/entidades", headers=H).get_data(as_text=True)
        cifras = re.search(r'<code style="font-size:18px">(\d{4} \d{4})</code>', html).group(1)
        # el administrador aprueba en Equipos
        d.en("A")
        equipos = ca.get("/usuarios/equipos").get_data(as_text=True)
        assert "con invitación válida" in equipos and "PC de Miguel" in equipos
        disp = re.search(r'name="dispositivo" value="([^"]+)"', equipos).group(1)
        r = ca.post("/usuarios/equipos/aprobar", data={"_token": token, "dispositivo": disp, "codigo": cifras},
                    follow_redirects=True)
        assert "ya tiene su paquete" in r.get_data(as_text=True)
        # Miguel entra en la entidad y elige su contraseña
        d.en("B")
        html = cb.get("/entidades", headers=H).get_data(as_text=True)
        assert "Entrar en la entidad" in html
        r = cb.post("/entidades/acceso/ceren/crear", headers=H, data={"_token": lz.puerta.token, "socio": "1"})
        assert r.status_code == 302 and lz.actual["id"] == "ceren"
        r = cb.get("/", headers=H)
        assert r.status_code == 302 and r.headers["Location"].endswith("/quien")
        r = cb.post("/quien", headers=H, data={"_token": lz.puerta.token, "usuario": "miguel"})
        assert "Elige tu contraseña" in r.get_data(as_text=True)
        r = cb.post("/quien", headers=H, data={"_token": lz.puerta.token, "modo": "primera", "usuario": "miguel",
                                               "nueva": "contraseña de miguel", "repetida": "contraseña de miguel"})
        assert r.status_code == 302 and cb.get("/", headers=H).status_code == 200
    finally:
        lz.cerrar()
        d.en("A")
