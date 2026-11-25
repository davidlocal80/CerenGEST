"""P25, tarea 7: proyectos (un viaje, una reforma) de una persona o de una pareja o familia, con su presupuesto."""

from __future__ import annotations

import re
from datetime import date

import pytest

from cerengest import agenda, grupo_reparto, persona
from cerengest import operaciones as op
from cerengest import proyectos as pr
from cerengest import sync_mapa
from cerengest.bd import id_fijo
from cerengest.terceros import DatoInvalido
from cerengest.web import crear_app

CAT = lambda clave: id_fijo("categoria_personal", clave)      # noqa: E731


def _token(html: str) -> str:
    return re.search(r'name="_token" value="([^"]+)"', html).group(1)


def _gasto(con, importe, destino, banco="banco", fecha="2026-07-10", **extra):
    return op.apuntar(con, "gasto_personal", {"fecha": fecha, "importe": importe, "categoria": CAT("vacaciones"),
                                              "banco": banco, "proyecto": destino, **extra})


@pytest.fixture
def pareja(con_grupo):
    op.nuevo_socio(con_grupo, "Ana", "50")
    op.nuevo_socio(con_grupo, "Luis", "50")
    return con_grupo


@pytest.fixture
def viaje(pareja):
    id_p = pr.crear(pareja, "Viaje a Roma", "viaje", "2026-07-10", "2026-07-17")
    hotel = pr.anadir_partida(pareja, id_p, "Alojamiento", "800")
    vuelos = pr.anadir_partida(pareja, id_p, "Transporte", "400,00")
    return pareja, id_p, hotel, vuelos


def test_un_viaje_con_su_presupuesto(viaje):
    """Criterio de aceptación: una pareja sin NIF lleva un viaje como proyecto con presupuesto y gastos, sin que salga
    ningún modelo de impuestos."""
    from cerengest import modelos as md

    con, id_p, hotel, vuelos = viaje
    assert pr.obtener(con, id_p)["codigo"] == "PR26_001"
    _gasto(con, "650", f"{id_p}|{hotel}")
    _gasto(con, "180", f"{id_p}|{vuelos}", banco="socio_luis")
    _gasto(con, "120", id_p)                                                          # sin partida
    op.apuntar(con, "ingreso_personal", {"fecha": "2026-07-20", "importe": "50", "categoria": CAT("otros_ingresos"),
                                         "banco": "banco", "proyecto": f"{id_p}|{hotel}"})      # devolución
    _gasto(con, "999", "")                                                            # de otra cosa
    r = pr.resumen(con, id_p)
    por = {x["partida"]["nombre"]: x for x in r["partidas"]}
    assert (por["Alojamiento"]["previsto"], por["Alojamiento"]["gastado"], por["Alojamiento"]["queda"]) == (
        80000, 60000, 20000)
    assert (por["Transporte"]["gastado"], r["sin_partida"]) == (18000, 12000)
    assert (r["previsto"], r["gastado"], r["queda"]) == (120000, 90000, 30000)
    assert md.modelos_de(con) == {}
    # quién paga qué: Luis pagó 180 de su bolsillo; a cada uno le toca la mitad de 900
    quien = {(q["miembro"]["nombre"] if q["miembro"] else "común"): q for q in r["quien_paga"]}
    assert (quien["Luis"]["pagado"], quien["Luis"]["toca"], quien["Ana"]["toca"]) == (18000, 45000, 45000)
    assert quien["común"]["pagado"] == 72000
    # deshacer un gasto lo saca del proyecto
    id_op = _gasto(con, "100", id_p)
    assert pr.resumen(con, id_p)["gastado"] == 100000
    op.deshacer(con, id_op, "error")
    assert pr.resumen(con, id_p)["gastado"] == 90000
    assert [p["codigo"] for p in pr.lista(con)] == ["PR26_001"]


def test_reparto_propio_del_proyecto(viaje):
    con, id_p, hotel, _ = viaje
    _gasto(con, "600", f"{id_p}|{hotel}")
    _gasto(con, "100", "")
    with pytest.raises(DatoInvalido, match="100 %"):
        pr.fijar_reparto(con, id_p, {"socio_ana": "70", "socio_luis": "20"})
    pr.fijar_reparto(con, id_p, {"socio_ana": "100", "socio_luis": ""})           # el viaje lo paga Ana
    assert pr.porcentajes(con, id_p) == {"socio_ana": op.D(100)}
    filas = {f["miembro"]["codigo"]: f for f in grupo_reparto.reparto(con, "2026-01-01", "2026-12-31")["miembros"]}
    assert (filas["socio_ana"]["toca"], filas["socio_luis"]["toca"]) == (60000 + 5000, 5000)
    pr.fijar_reparto(con, id_p, None)
    filas = {f["miembro"]["codigo"]: f for f in grupo_reparto.reparto(con, "2026-01-01", "2026-12-31")["miembros"]}
    assert filas["socio_ana"]["toca"] == filas["socio_luis"]["toca"] == 35000


def test_en_la_entidad_de_una_persona_cuenta_su_parte(con_persona):
    id_p = pr.crear(con_persona, "Reforma del baño", "reforma", "2026-03-01")
    _gasto(con_persona, "1.000", id_p, mi_parte_pct="50")
    assert pr.resumen(con_persona, id_p)["gastado"] == 50000
    assert "quien_paga" not in pr.resumen(con_persona, id_p)
    with pytest.raises(DatoInvalido, match="pareja o familia"):
        pr.fijar_reparto(con_persona, id_p, {})


def test_destinos_que_no_valen(viaje, con):
    pareja, id_p, hotel, _ = viaje
    otro = pr.crear(pareja, "Reforma", "reforma")
    with pytest.raises(DatoInvalido, match="no es de ese proyecto"):
        _gasto(pareja, "10", f"{otro}|{hotel}")
    with pytest.raises(DatoInvalido, match="no existe"):
        _gasto(pareja, "10", "no-existe")
    pr.cambiar(pareja, otro, "Reforma", "reforma", None, None, None, "anulado")
    with pytest.raises(DatoInvalido, match="anulado"):
        _gasto(pareja, "10", otro)
    assert otro not in pr.opciones(pareja) and id_p in pr.opciones(pareja)
    with pytest.raises(DatoInvalido, match="Ya hay una partida"):
        pr.anadir_partida(pareja, id_p, "alojamiento", "")
    with pytest.raises(DatoInvalido, match="antes del principio"):
        pr.crear(pareja, "Mal", "viaje", "2026-05-02", "2026-05-01")
    with pytest.raises(DatoInvalido, match="persona o de una pareja"):
        pr.crear(con, "En la comunidad", "viaje")


def test_el_campo_proyecto_sale_solo_con_proyectos(pareja, con_persona):
    assert "proyecto" not in {c.nombre for c in persona.tipos_operacion(pareja)["gasto_personal"]["campos"]}
    id_p = pr.crear(pareja, "Viaje", "viaje")
    campo = next(c for c in persona.tipos_operacion(pareja)["gasto_personal"]["campos"] if c.nombre == "proyecto")
    assert id_p in campo.opciones
    pr.crear(con_persona, "Viaje", "viaje")
    assert "proyecto" in {c.nombre for c in persona.tipos_operacion(con_persona)["ingreso_personal"]["campos"]}


def test_tareas_y_agenda(viaje):
    con, id_p, _, _ = viaje
    id_t = pr.anadir_tarea(con, id_p, "Reservar el hotel", "2026-06-01")
    pr.anadir_tarea(con, id_p, "Mirar museos")
    from cerengest import usuarios as us

    us.crear(con, "ana", "Ana", "socio")
    ev = agenda.eventos(con, date(2026, 6, 1), date(2026, 7, 31), "ana")
    nuestros = [e for e in ev if e.modulo == "proyectos"]
    assert {e.titulo for e in nuestros} == {"PR26_001 · Viaje a Roma", "PR26_001 · Reservar el hotel"}
    viaje_ev = next(e for e in nuestros if e.origen == "proyecto")
    assert (viaje_ev.fecha, viaje_ev.fecha_fin, viaje_ev.letra) == ("2026-07-10", "2026-07-17", "J")
    pr.marcar_tarea(con, id_t, True)
    assert pr.tareas(con, id_p)[-1]["hecha"]


def test_documentos(viaje, tmp_path):
    con, id_p, _, _ = viaje
    with pytest.raises(DatoInvalido, match="carpeta de documentos"):
        pr.subir(con, id_p, "billete.pdf", b"%PDF-1.4", None)
    with pytest.raises(DatoInvalido, match="Solo fotos"):
        pr.subir(con, id_p, "virus.exe", b"MZ", tmp_path)
    id_d = pr.subir(con, id_p, "billete.pdf", b"%PDF-1.4", tmp_path)
    ruta = pr.ruta_documento(con, id_d, tmp_path)
    assert ruta.read_bytes() == b"%PDF-1.4" and ruta.parent == tmp_path / "Proyectos" / "PR26_001"
    assert pr.documentos(con, id_p)[0]["nombre"] == "billete.pdf"


def test_las_tablas_van_en_su_modulo():
    for tabla in ("proyectos", "proyecto_partidas", "proyecto_tareas", "proyecto_documentos"):
        assert sync_mapa.sitio(tabla).modulo == "proyectos"


def test_migracion_m84(tmp_path, monkeypatch, almacen_memoria):
    from cerengest import entidad, esquema

    monkeypatch.setattr(esquema, "VERSION_ACTUAL", 83)
    con, _ = entidad.crear_entidad(tmp_path, "m84", "M84", "persona_fisica")
    monkeypatch.setattr(esquema, "VERSION_ACTUAL", len(esquema.MIGRACIONES))
    assert esquema.migrar(con) >= 84
    id_p = pr.crear(con, "Viaje", "viaje")
    assert pr.obtener(con, id_p)["estado"] == "abierto"
    assert con.execute("SELECT 1 FROM sqlite_master WHERE type = 'trigger' AND name = 'sync_proyectos_alta'").fetchone()
    con.close()


# --- Pantallas ------------------------------------------------------------------------------------------------------

def test_pantallas_de_proyectos(pareja, entrar, tmp_path):
    c = entrar(crear_app(pareja, carpeta_documentos=tmp_path / "docs"))
    html = c.get("/proyectos").get_data(as_text=True)
    assert "Aún no hay ningún proyecto" in html
    r = c.post("/proyectos/nuevo", data={"_token": _token(html), "nombre": "Viaje a Roma", "tipo": "viaje",
                                         "desde": "2026-07-10", "hasta": "2026-07-17"})
    assert r.status_code == 302
    id_p = pr.lista(pareja)[0]["id"]
    url = f"/proyectos/{id_p}"
    html = c.get(url).get_data(as_text=True)
    assert "Quién paga qué" in html and "Apuntar un gasto del proyecto" in html
    t = _token(html)
    c.post(f"{url}/partida", data={"_token": t, "partida": "Alojamiento", "previsto": "800"})
    [x] = pr.partidas(pareja, id_p)
    c.post(f"{url}/previsto", data={"_token": t, f"previsto:{x['id']}": "900,00"})
    assert pr.partidas(pareja, id_p)[0]["previsto_cent"] == 90000
    c.post(f"{url}/tarea", data={"_token": t, "texto": "Reservar", "fecha": "2026-06-01"})
    [tarea] = pr.tareas(pareja, id_p)
    c.post(f"/proyectos/tarea/{tarea['id']}", data={"_token": t, "hecha": "1"})
    assert pr.tareas(pareja, id_p)[0]["hecha"]
    c.post(f"{url}/reparto", data={"_token": t, "pct:socio_ana": "60", "pct:socio_luis": "40"})
    assert pr.porcentajes(pareja, id_p)["socio_luis"] == op.D(40)
    c.post(f"{url}/documento", data={"_token": t, "archivo": (__import__("io").BytesIO(b"%PDF-1.4"), "billete.pdf")},
           content_type="multipart/form-data")
    [d] = pr.documentos(pareja, id_p)
    r = c.get(f"/proyectos/documento/{d['id']}")
    assert r.status_code == 200 and r.headers["Content-Security-Policy"] == "sandbox"
    html = c.get(f"/contabilidad/operacion/gasto_personal?proyecto={id_p}").get_data(as_text=True)
    assert "Viaje a Roma" in html and f'value="{id_p}" selected' in html
    for u in ("/proyectos?todos=1", url, "/agenda", "/ayuda/economia"):
        assert c.get(u).status_code == 200, u
    assert c.get("/proyectos/no-existe").status_code == 404


def test_en_la_comunidad_no_hay_proyectos(con, entrar):
    c = entrar(crear_app(con))
    assert c.get("/proyectos").status_code == 404
