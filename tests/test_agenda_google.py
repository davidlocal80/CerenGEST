"""P17: la agenda en un calendario «CerenGEST» de Google, con un Google de mentira (sin red)."""

import re
from datetime import date
from urllib.parse import parse_qs, urlsplit

import pytest

from cerengest import agenda_google as gg
from cerengest import expedientes as exp
from cerengest.terceros import DatoInvalido

from test_agenda_fuentes import HOY, anotar, estudio  # noqa: F401  (fixture)
from test_permisos import _token


class GoogleFalso:
    """Lo justo de la API: token, calendarios y eventos. Apunta cada petición."""

    def __init__(self):
        self.peticiones = []
        self.eventos = {}
        self.calendarios = {}
        self.tokens_validos = {"acceso-1"}

    def __call__(self, metodo, url, *, json_=None, formulario=None, token=None):
        self.peticiones.append((metodo, url, json_ or formulario))
        if url == gg.TOKEN:
            if formulario.get("grant_type") == "authorization_code":
                assert formulario["code"] == "codigo-bueno" and formulario["code_verifier"]
                return 200, {"access_token": "acceso-1", "refresh_token": "renovacion-1", "expires_in": 3600}
            assert formulario["refresh_token"] == "renovacion-1"
            self.tokens_validos.add("acceso-2")
            return 200, {"access_token": "acceso-2", "expires_in": 3600}
        if url == gg.REVOCAR:
            return 200, {}
        if token not in self.tokens_validos:
            return 401, {}
        if url.endswith("/calendars") and metodo == "POST":
            self.calendarios["cal1"] = json_
            return 200, {"id": "cal1"}
        m = re.match(r".*/calendars/([^/]+)/events(?:/(\w+))?$", url)
        assert m, url
        if m.group(1) not in self.calendarios:
            return 404, {}
        gid = m.group(2)
        if metodo == "POST":
            if json_["id"] in self.eventos:
                return 409, {}
            self.eventos[json_["id"]] = json_
            return 200, json_
        if metodo == "PUT":
            if gid not in self.eventos:
                return 404, {}
            self.eventos[gid] = json_
            return 200, json_
        if metodo == "DELETE":
            return (204, {}) if self.eventos.pop(gid, None) else (410, {})
        raise AssertionError(metodo)

    def cuenta(self, metodo):
        return len([p for p in self.peticiones if p[0] == metodo and gg.API in p[1]])


@pytest.fixture
def google(monkeypatch):
    falso = GoogleFalso()
    monkeypatch.setattr(gg, "pedir", falso)
    gg._tokens.clear()
    gg._pendientes.clear()
    from cerengest import equipo

    equipo.guardar_seccion("google", {})          # el archivo de este equipo es el mismo en toda la sesión
    return falso


def _conectar(google, usuario="david"):
    gg.guardar_cliente("123-abc.apps.googleusercontent.com", "secreto")
    url = gg.empezar("prueba", usuario, "http://127.0.0.1:8768/agenda/google/vuelta")
    q = parse_qs(urlsplit(url).query)
    assert q["scope"] == [gg.ALCANCE] and q["code_challenge_method"] == ["S256"] and q["access_type"] == ["offline"]
    gg.terminar("prueba", usuario, q["state"][0], "codigo-bueno")
    return q


def test_conectar_guarda_el_permiso_en_el_almacen_y_crea_el_calendario(estudio, google, almacen_memoria):
    _conectar(google)
    assert gg.conectado("prueba", "david") and not gg.conectado("prueba", "ana")
    assert google.calendarios["cal1"]["summary"] == "CerenGEST"
    assert gg.ajustes("prueba", "david")["calendario"] == "cal1"
    # el permiso no va a la base
    con = estudio["con"]
    for (tabla,) in con.execute("SELECT name FROM sqlite_master WHERE type = 'table'"):
        for fila in con.execute(f"SELECT * FROM {tabla}"):
            assert "renovacion-1" not in str(tuple(fila)), tabla


def test_el_estado_no_vale_dos_veces_ni_para_otro_usuario(estudio, google):
    gg.guardar_cliente("123-abc.apps.googleusercontent.com", "secreto")
    estado = parse_qs(urlsplit(gg.empezar("prueba", "david", "http://127.0.0.1/v")).query)["state"][0]
    with pytest.raises(DatoInvalido):
        gg.terminar("prueba", "ana", estado, "codigo-bueno")
    with pytest.raises(DatoInvalido):
        gg.terminar("prueba", "david", estado, "codigo-bueno")       # ya se gastó


def test_cliente_que_no_es_de_google(estudio):
    with pytest.raises(DatoInvalido):
        gg.guardar_cliente("cualquier-cosa", "x")


def test_enviar_solo_lo_que_cambia_y_quitar_lo_que_ya_no_esta(estudio, google):
    con, e1 = estudio["con"], estudio["e1"]
    _conectar(google)
    anotar(con, "Reunión", "2026-05-06", hora="10:00", participantes=[estudio["david"]], expediente=e1)
    anotar(con, "Curso", "2026-05-11", fecha_fin="2026-05-13", clase="formacion", participantes=[estudio["david"]])
    informe = gg.enviar(con, "prueba", "david", hoy=HOY)
    n = informe.enviados
    assert n >= 2 and len(google.eventos) == n
    reunion = next(e for e in google.eventos.values() if e["summary"] == "Reunión")
    assert reunion["start"] == {"dateTime": "2026-05-06T10:00:00", "timeZone": "Europe/Madrid"}
    assert reunion["end"]["dateTime"] == "2026-05-06T11:00:00"
    assert reunion["reminders"] == {"useDefault": False, "overrides": [{"method": "popup", "minutes": 30}]}
    assert reunion["description"] == "Reunión\nExpediente E26_001"
    curso = next(e for e in google.eventos.values() if e["summary"] == "Curso")
    assert curso["start"] == {"date": "2026-05-11"} and curso["end"] == {"date": "2026-05-14"}
    # segunda vez: nada que mandar
    antes = len(google.peticiones)
    informe = gg.enviar(con, "prueba", "david", hoy=HOY)
    assert informe.enviados == 0 and informe.iguales == n and len(google.peticiones) == antes
    # cambia una, se anula otra
    con.execute("UPDATE agenda_eventos SET titulo = 'Reunión de obra' WHERE id = 'a-Reunión'")
    con.execute("UPDATE agenda_eventos SET estado = 'anulada' WHERE id = 'a-Curso'")
    informe = gg.enviar(con, "prueba", "david", hoy=HOY)
    assert (informe.enviados, informe.quitados) == (1, 1)
    assert "Curso" not in {e["summary"] for e in google.eventos.values()}
    assert "Reunión de obra" in {e["summary"] for e in google.eventos.values()}


def test_lo_privado_de_otros_y_los_detalles_no_salen(estudio, google):
    con = estudio["con"]
    _conectar(google, "ana")
    anotar(con, "Privada de David", "2026-05-06", visibilidad="privado", participantes=[estudio["ana"]])
    anotar(con, "Con Ana", "2026-05-07", participantes=[estudio["ana"]])
    con.execute("UPDATE agenda_eventos SET nota = 'Teléfono del cliente 600000000', aviso_dias = 2"
                " WHERE id = 'a-Con Ana'")
    gg.enviar(con, "prueba", "ana", hoy=HOY)
    titulos = {e["summary"] for e in google.eventos.values()}
    assert "Privada de David" not in titulos and "Con Ana" in titulos
    con_ana = next(e for e in google.eventos.values() if e["summary"] == "Con Ana")
    assert "600000000" not in str(con_ana)
    assert [r["minutes"] for r in con_ana["reminders"]["overrides"]] == [900, 2340]   # día antes y dos días antes
    gg.cambiar_opciones("prueba", "ana", enviar_sola=True, solo_mio=True, detalles=True, minutos="15")
    gg.enviar(con, "prueba", "ana", hoy=HOY)
    con_ana = next(e for e in google.eventos.values() if e["summary"] == "Con Ana")
    assert "600000000" in con_ana["description"]


def test_token_caducado_se_renueva(estudio, google):
    con = estudio["con"]
    _conectar(google)
    google.tokens_validos = {"acceso-2"}           # el de la conexión ya no vale
    anotar(con, "Algo", "2026-05-06", participantes=[estudio["david"]])
    gg.enviar(con, "prueba", "david", hoy=HOY)
    assert "Algo" in {e["summary"] for e in google.eventos.values()}


def test_calendario_borrado_en_google(estudio, google):
    con = estudio["con"]
    _conectar(google)
    google.calendarios.clear()
    anotar(con, "Algo", "2026-05-06", participantes=[estudio["david"]])
    with pytest.raises(gg.ErrorGoogle, match="ya no está"):
        gg.enviar(con, "prueba", "david", hoy=HOY)
    assert "ya no está" in gg.ajustes("prueba", "david")["error"]


def test_envio_automatico_solo_de_los_que_lo_dejan_marcado(estudio, google):
    con = estudio["con"]
    _conectar(google, "david")
    _conectar(google, "ana")
    gg.cambiar_opciones("prueba", "ana", enviar_sola=False, solo_mio=True, detalles=False, minutos="30")
    anotar(con, "Algo", date.today().isoformat(), participantes=[estudio["david"], estudio["ana"]])

    class Conexion:
        def __getattr__(self, nombre):
            return getattr(con, nombre)

        def close(self):
            pass

    enviador = gg.Enviador(Conexion, "prueba", avisar=lambda t: None)
    assert enviador.una_vez() == 1
    assert gg.ajustes("prueba", "david")["ultimo"] and not gg.ajustes("prueba", "ana")["ultimo"]


def test_desconectar(estudio, google):
    _conectar(google)
    gg.desconectar("prueba", "david")
    assert not gg.conectado("prueba", "david") and gg.ajustes("prueba", "david")["calendario"] is None
    assert any(p[1] == gg.REVOCAR for p in google.peticiones)


def test_pantallas_de_google(tmp_path, copia_demo, entrar, google):
    from cerengest.web import crear_app

    con, _ = copia_demo(tmp_path / "datos")
    app = crear_app(con, carpeta_recibidos=tmp_path / "r", carpeta_documentos=tmp_path / "e",
                    carpeta_plantillas=tmp_path / "p")
    c = entrar(app)
    assert "Cliente de Google de este equipo" in c.get("/agenda/google").get_data(as_text=True)
    t = _token(c, "/agenda")
    c.post("/agenda/google/cliente", data={"_token": t, "id_cliente": "1-a.apps.googleusercontent.com",
                                           "secreto": "s"})
    html = c.post("/agenda/google/conectar", data={"_token": t}).get_data(as_text=True)
    enlace = re.search(r'href="(https://accounts\.google\.com[^"]+)"', html).group(1).replace("&amp;", "&")
    q = parse_qs(urlsplit(enlace).query)
    assert q["redirect_uri"] == ["http://127.0.0.1/agenda/google/vuelta"]
    # la vuelta (GET) no guarda nada: enseña el botón
    html = c.get(f"/agenda/google/vuelta?state={q['state'][0]}&code=codigo-bueno").get_data(as_text=True)
    assert "Terminar la conexión" in html and not gg.conectado("demo", "david")
    r = c.post("/agenda/google/terminar", data={"_token": t, "estado": q["state"][0], "codigo": "codigo-bueno"})
    assert r.status_code == 302 and gg.conectado("demo", "david") and google.eventos
    assert "Conectado" in c.get("/agenda/google").get_data(as_text=True)
    c.post("/agenda/google/enviar", data={"_token": t})
    c.post("/agenda/google/desconectar", data={"_token": t})
    assert not gg.conectado("demo", "david")
    con.close()
