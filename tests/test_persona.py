"""P15: la entidad de una persona física (su actividad y su economía personal), sin socios."""

from __future__ import annotations

import re
from datetime import date

import pytest

from cerengest import contabilidad as cont
from cerengest import ejercicios as ej
from cerengest import operaciones as op
from cerengest import persona
from cerengest import terceros as ter
from cerengest.terceros import DatoInvalido
from cerengest.web import crear_app, menu_para


def _token(html: str) -> str:
    return re.search(r'name="_token" value="([^"]+)"', html).group(1)


@pytest.fixture
def web_persona(con_persona, entrar):
    app = crear_app(con_persona)
    return entrar(app), con_persona


# --- Tarea 1: esquema M67, bolsas de partida, tipos de operación y menú ------------------------------------------------

def test_migracion_m67_conserva_lo_apuntado_y_le_pone_ambito(tmp_path, monkeypatch):
    from cerengest import entidad, esquema
    from cerengest import sincronizacion as sync
    from cerengest import sync_mapa as mapa

    monkeypatch.setattr(esquema, "VERSION_ACTUAL", 66)
    con, _ = entidad.crear_entidad(tmp_path, "m67", "M67", "comunidad_bienes")
    # una operación de antes de la migración (el programa de entonces no conocía el ámbito)
    from cerengest.bd import ahora, nuevo_id, transaccion
    from cerengest.contabilidad import Linea

    id_op = nuevo_id()
    with transaccion(con):
        id_asiento = cont.registrar_asiento(con, "2026-03-01", "Comisión", [Linea("626", debe_cent=1200),
                                                                          Linea("572", haber_cent=1200)])
        con.execute("INSERT INTO operaciones (id, tipo, fecha, concepto, importe_cent, datos, asiento_id, creado)"
                    " VALUES (?, 'gasto_sin_factura', '2026-03-01', 'Comisión', 1200, '{}', ?, ?)",
                    (id_op, id_asiento, ahora()))
    assert not con.execute("SELECT 1 FROM sqlite_master WHERE name = 'imputaciones'").fetchone()
    monkeypatch.setattr(esquema, "VERSION_ACTUAL", len(esquema.MIGRACIONES))
    assert esquema.migrar(con) >= 67
    assert con.execute("SELECT ambito, importe_cent FROM operaciones WHERE id = ?", (id_op,)).fetchone()[:] == (
        "actividad", 1200)
    modulos = {"vinculos_entidad": "impuestos", "imputaciones": "impuestos", "modelo_datos": "impuestos",
               "persona_ajustes": "configuracion", "categorias_personales": "economia",
               "presupuesto_personal": "economia"}
    for tabla, modulo in modulos.items():
        assert con.execute(f"SELECT count(*) FROM {tabla}").fetchone()[0] == 0
        assert tabla in sync.tablas_sincronizadas(con)
        assert mapa.sitio(tabla).modulo == modulo and mapa.sitio(tabla).expediente is None
    assert {"pct_comunidad"} <= {c[1] for c in con.execute("PRAGMA table_info(viviendas_afectas)")}
    assert {"deducible_comunidad_cent"} <= {c[1] for c in con.execute("PRAGMA table_info(gastos_vivienda)")}
    con.close()


def test_una_persona_fisica_nace_sin_socios_y_con_lo_personal(con_persona):
    con = con_persona
    assert persona.es_persona(con)
    bolsas = {b["codigo"]: b for b in op.bolsas(con, todas=True)}
    assert bolsas["personal"]["clase"] == "titular" and bolsas["personal"]["cuentas"] == "550"
    assert bolsas["compartidos"]["cuentas"] == "552"
    assert bolsas["fondo"]["nombre"] == "Patrimonio y resultados"
    assert op.bolsas(con, "socio") == []
    with pytest.raises(DatoInvalido, match="no tiene socios"):
        op.nuevo_socio(con, "Alguien", 50)
    # preparar otra vez no duplica nada ni pisa un nombre cambiado a mano
    op.cambiar_bolsa(con, "fondo", nombre="Mi patrimonio")
    persona.preparar(con)
    assert con.execute("SELECT count(*) FROM bolsas WHERE codigo IN ('personal', 'compartidos')").fetchone()[0] == 2
    assert op._bolsa(con, "fondo")["nombre"] == "Mi patrimonio"


def test_la_comunidad_no_es_una_persona(con):
    assert not persona.es_persona(con)
    assert not con.execute("SELECT 1 FROM bolsas WHERE codigo = 'personal'").fetchone()
    assert op._bolsa(con, "fondo")["nombre"] == "Fondo de la comunidad y resultados"


def test_tipos_de_operacion_segun_la_entidad(con, con_persona):
    comunidad, de_persona = persona.tipos_operacion(con), persona.tipos_operacion(con_persona)
    assert "socio_retira" in comunidad and "socio_aporta" in comunidad
    assert "socio_retira" not in de_persona and "socio_aporta" not in de_persona
    campos = lambda tipos: {c.nombre for c in tipos["gasto_factura"]["campos"]}     # noqa: E731
    assert {"asume_socio", "socio_imputado"} <= campos(comunidad)
    assert not {"asume_socio", "socio_imputado"} & campos(de_persona)
    assert "tipo_gasto" in campos(de_persona)
    # la lista de siempre no se toca
    assert {"asume_socio", "socio_imputado"} <= {c.nombre for c in op.TIPOS["gasto_factura"]["campos"]}


def test_opciones_de_la_persona(con, con_persona):
    from cerengest import modulos

    assert persona.con_economia(con_persona) and persona.activo(con_persona, "simplificada")
    persona.guardar_ajustes(con_persona, ["simplificada"])
    assert not persona.activo(con_persona, "ligados_en_130") and persona.activo(con_persona, "simplificada")
    # P24: la economía personal es un módulo, no una opción
    assert persona.con_economia(con_persona)
    modulos.guardar(con_persona, modulos.activos(con_persona) - {"economia"})
    assert not persona.con_economia(con_persona)
    with pytest.raises(DatoInvalido, match="desconocida"):
        persona.guardar_ajustes(con_persona, ["no_existe"])
    with pytest.raises(DatoInvalido, match="persona física"):
        persona.guardar_ajustes(con, ["simplificada"])
    assert not persona.con_economia(con)


def test_lo_apuntado_lleva_su_ambito_y_el_cierre_no_reparte(con_persona):
    con = con_persona
    cliente = ter.crear_tercero(con, nombre="Cliente", es_cliente=1)
    id_f = op.apuntar(con, "factura_emitida", {"fecha": "2026-03-01", "numero": "F26_001", "base": "1.000,00",
                                               "iva_pct": "21", "ret_pct": "15", "tercero": cliente})
    assert con.execute("SELECT ambito FROM operaciones WHERE id = ?", (id_f,)).fetchone()[0] == "actividad"
    p = ej.cerrar(con, 2026, hoy=date(2027, 2, 15))
    assert p["resultado"] == 100000 and p["reparto"] == [] and p["lineas_reparto"] == []
    assert cont.saldo(con, "7") == 0 and cont.saldo(con, "129") == -100000
    frases = {s["codigo"]: s["frase"] for s in op.saldos(con, 2026)}
    assert frases["fondo"] == "patrimonio y resultados acumulados"


def test_pantallas_de_la_persona(web_persona):
    c, con = web_persona
    html = c.get("/persona/opciones").get_data(as_text=True)
    assert "Opciones de la persona" in html and "economía personal" in html
    r = c.post("/persona/opciones", data={"_token": _token(html), "ajuste": ["simplificada", "ligados_en_130"]})
    assert r.status_code == 302 and persona.activo(con, "ligados_en_130") and persona.con_economia(con)
    resumen = c.get("/contabilidad").get_data(as_text=True)
    assert "Gasto con factura" in resumen and "Reparto o retirada de un socio" not in resumen
    assert c.get("/contabilidad/operacion/socio_retira").status_code == 404
    formulario = c.get("/contabilidad/operacion/gasto_factura").get_data(as_text=True)
    assert "A nombre de un socio" not in formulario and "Tipo de gasto" in formulario
    plan = c.get("/configuracion/plan-de-cuentas").get_data(as_text=True)
    assert "Nuevo socio" not in plan and "Nuevo banco o tarjeta" in plan and "Lo personal" in plan
    assert c.get("/contabilidad/cierre").status_code == 200
    assert "Opciones de la persona" in c.get("/ayuda/configuracion").get_data(as_text=True)


def test_en_la_comunidad_no_existen_las_pantallas_de_la_persona(con, entrar):
    c = entrar(crear_app(con))
    assert c.get("/persona/opciones").status_code == 404
    assert c.post("/persona/opciones", data={"_token": _token(c.get("/estudio").get_data(as_text=True))}
                  ).status_code == 404
    assert "Opciones de la persona" not in c.get("/estudio").get_data(as_text=True)
    assert "Opciones de la persona" not in c.get("/ayuda/configuracion").get_data(as_text=True)
    assert "Nuevo socio" in c.get("/configuracion/plan-de-cuentas").get_data(as_text=True)


def test_el_menu_segun_la_entidad(con, con_persona):
    todo = {m: 2 for m in ("configuracion", "contabilidad", "impuestos", "economia")}
    etiquetas = lambda conexion: {o[0] for _, ops in menu_para(todo, conexion) for o in ops}     # noqa: E731
    assert "Opciones de la persona" in etiquetas(con_persona)
    assert "Opciones de la persona" not in etiquetas(con)
    assert "Plan de cuentas" in etiquetas(con) and "Plan de cuentas" in etiquetas(con_persona)


def test_crear_una_persona_fisica_desde_la_pantalla_de_entidades(tmp_path):
    from werkzeug.test import Client

    from cerengest import entidad
    from cerengest.web.lanzador import Lanzador

    rutas = {c: tmp_path / c for c in ("datos", "copias", "exportaciones", "plantillas", "expedientes", "recibidos")}
    rutas["copias2"] = None
    lz = Lanzador(rutas, avisar=lambda _t: None)
    try:
        c = Client(lz)
        cabecera = {"Host": "127.0.0.1"}
        assert c.get(f"/entrar?c={lz.codigo_entrada()}", headers=cabecera).status_code == 302
        assert "Persona física" in c.get("/entidades?paso=crear", headers=cabecera).get_data(as_text=True)
        r = c.post("/entidades/crear", headers=cabecera, data={
            "_token": lz.puerta.token, "id": "titular", "nombre": "Persona de prueba", "tipo": "persona_fisica",
            "usuario": "titular", "nombre_usuario": "Titular", "contrasena": "contraseña de prueba",
            "repetida": "contraseña de prueba"})
        assert r.status_code == 302
        assert entidad.info(lz.actual["con"]).tipo == "persona_fisica"
        assert persona.es_persona(lz.actual["con"]) and op._bolsa(lz.actual["con"], "personal")
    finally:
        lz.cerrar()
