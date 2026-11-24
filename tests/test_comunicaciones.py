"""P19, tarea 4: lista para boletines (solo con consentimiento) y petición de consentimiento (borrador en Outlook)."""

import csv
import re
from datetime import date

import pytest

from cerengest import comunicaciones as com
from cerengest import correo
from cerengest import proteccion_datos as pd
from cerengest import terceros as ter
from cerengest import usuarios as us
from cerengest.bd import transaccion
from cerengest.terceros import DatoInvalido
from cerengest.web import crear_app
from test_permisos import como

HOY = date(2026, 11, 24)


@pytest.fixture
def borradores(monkeypatch):
    """Outlook de mentira: apunta los borradores en vez de abrir nada."""
    hechos = []
    monkeypatch.setattr(correo, "borrador", lambda para, asunto, cuerpo, adjuntos=(): hechos.append((para, asunto, cuerpo)))
    return hechos


def _contactos(con):
    a = ter.crear_tercero(con, nombre="Ana Ejemplo", email="ana@example.com", es_cliente=1)
    b = ter.crear_tercero(con, nombre="=Fórmula SL", email="b@example.com", es_proveedor=1)
    sin_permiso = ter.crear_tercero(con, nombre="Sin Permiso", email="c@example.com", es_cliente=1)
    sin_correo = ter.crear_tercero(con, nombre="Sin Correo", es_cliente=1)
    de_baja = ter.crear_tercero(con, nombre="De Baja", email="d@example.com", es_cliente=1)
    for t in (a, b, sin_correo, de_baja):
        pd.anotar_consentimiento(con, t, "2026-01-10", "comunicaciones")
    pd.anotar_consentimiento(con, sin_permiso, "2026-01-10", "imagenes")      # otra clase: no vale
    with transaccion(con):
        con.execute("UPDATE terceros SET baja = 1 WHERE id = ?", (de_baja,))
    return a, b


def test_lista_para_boletines_solo_con_consentimiento(con, tmp_path):
    _contactos(con)
    assert [(x["nombre"], x["email"]) for x in com.lista_boletin(con)] == [
        ("=Fórmula SL", "b@example.com"), ("Ana Ejemplo", "ana@example.com")]
    destino, n = com.exportar_boletin(con, tmp_path)
    assert n == 2 and destino.parent == tmp_path / "Boletines"
    with open(destino, encoding="utf-8-sig", newline="") as f:
        filas = list(csv.reader(f))
    assert filas[0] == ["Nombre", "Correo", "Clase de contacto"]
    assert filas[1] == ["'=Fórmula SL", "b@example.com", "Proveedor"]          # nunca como fórmula
    assert filas[2] == ["Ana Ejemplo", "ana@example.com", "Antiguo cliente"]
    with pytest.raises(DatoInvalido, match="exportaciones"):
        com.exportar_boletin(con, None)


def test_sin_nadie_no_sale_nada(con, tmp_path):
    with pytest.raises(DatoInvalido, match="Nadie"):
        com.exportar_boletin(con, tmp_path)
    assert not (tmp_path / "Boletines").exists()


def test_peticion_borrador_y_respuesta(con, borradores):
    a, _ = _contactos(con)
    id_p = com.pedir(con, a, ["publicacion", "imagenes"], "david", hoy=HOY)
    ((para, asunto, cuerpo),) = borradores
    assert para == "ana@example.com" and "Hola, Ana Ejemplo" in cuerpo
    assert "usar fotografías de la obra en nuestro material y publicar el proyecto" in cuerpo
    assert "Protección de datos. Responsable" in cuerpo                       # la cláusula informativa
    p = con.execute("SELECT * FROM peticiones_consentimiento WHERE id = ?", (id_p,)).fetchone()
    assert (p["clases"], p["estado"], p["fecha"]) == ("imagenes,publicacion", "pendiente", "2026-11-24")
    assert [x["id"] for x in com.pendientes(con, HOY)] == [id_p]
    # Un consentimiento anterior a la petición no la contesta; uno posterior de lo pedido, sí.
    pd.anotar_consentimiento(con, a, "2026-11-01", "imagenes")
    assert com.pendientes(con, HOY) != []
    pd.anotar_consentimiento(con, a, "2026-11-30", "publicacion")
    assert com.pendientes(con, HOY) == [] and com.de_tercero(con, a)[0]["respondida"] is True


def test_recordar_a_los_15_dias_y_cerrar(con, borradores):
    a, b = _contactos(con)
    id_p = com.pedir(con, a, ["comunicaciones"], hoy=date(2026, 11, 1))
    assert com.pendientes(con, date(2026, 11, 15))[0]["toca_recordar"] is False
    assert com.pendientes(con, date(2026, 11, 16))[0]["toca_recordar"] is True
    com.recordar(con, id_p, hoy=date(2026, 11, 16))
    assert borradores[-1][1].startswith("Recordatorio: ")
    p = com.pendientes(con, date(2026, 11, 20))[0]
    assert (p["recordada"], p["toca_recordar"], p["dias"]) == ("2026-11-16", False, 19)
    com.cerrar(con, id_p, "No contesta")
    assert com.pendientes(con, HOY) == []
    with pytest.raises(DatoInvalido):
        com.cerrar(con, id_p)
    with pytest.raises(DatoInvalido, match="Elige"):
        com.pedir(con, b, [])


def test_sin_outlook_no_se_anota_la_peticion(con):
    a, _ = _contactos(con)
    with pytest.raises(DatoInvalido):                   # conftest: Outlook no está
        com.pedir(con, a, ["comunicaciones"])
    assert con.execute("SELECT count(*) FROM peticiones_consentimiento").fetchone()[0] == 0


def test_plantilla_editable(con, borradores):
    a, _ = _contactos(con)
    with pytest.raises(DatoInvalido, match="Hueco"):
        com.guardar_plantilla(con, "Permiso", "Hola {nombre}")
    com.guardar_plantilla(con, "Tu permiso, {cliente}", "Te pedimos {que_pedimos}. {estudio}")
    com.pedir(con, a, ["comunicaciones"])
    assert borradores[-1][1:] == ("Tu permiso, Ana Ejemplo",
                                  "Te pedimos enviarte de vez en cuando noticias del estudio. Entidad de prueba")


# --- Web -----------------------------------------------------------------------------------------------------------

@pytest.fixture
def web(tmp_path, copia_demo, entrar):
    con, _ = copia_demo(tmp_path / "datos")
    app = crear_app(con, carpeta_recibidos=tmp_path / "recibidos", carpeta_exportaciones=tmp_path / "exportaciones")
    c = entrar(app)
    yield app, c, con, tmp_path
    con.close()


def _token(c, url="/configuracion/proteccion-datos"):
    return re.search(r'name="_token" value="([^"]+)"', c.get(url).get_data(as_text=True)).group(1)


def test_web_alta_con_peticion_y_lista(web, borradores, entrar):
    app, c, con, tmp = web
    r = c.post("/terceros/nuevo", data={"_token": _token(c), "nombre": "Nuevo Contacto", "email": "n@example.com",
                                        "es_cliente": "on", "pedir_consentimiento": "on"})
    assert r.status_code == 302 and len(borradores) == 1
    t = con.execute("SELECT id FROM terceros WHERE nombre = 'Nuevo Contacto'").fetchone()[0]
    html = c.get("/configuracion/proteccion-datos").get_data(as_text=True)
    assert "Nuevo Contacto" in html and "Lista para boletines" in html
    assert "sin respuesta" in c.get(f"/terceros/{t}").get_data(as_text=True)
    pd.anotar_consentimiento(con, t, date.today().isoformat(), "comunicaciones")
    r = c.post("/configuracion/proteccion-datos/boletin", data={"_token": _token(c)})
    assert r.status_code == 302
    assert len(list((tmp / "exportaciones" / "Boletines").glob("*.csv"))) == 1
    # Sacar la lista es solo de socios.
    us.crear(con, "ana", "Ana", "empleado")
    with transaccion(con):
        con.execute("INSERT OR REPLACE INTO usuario_permisos (usuario_id, modulo, nivel) VALUES ('ana', 'configuracion', 2)")
    c2 = como(app, entrar, "ana")
    assert c2.post("/configuracion/proteccion-datos/boletin", data={"_token": _token(c2, "/")}).status_code == 403
