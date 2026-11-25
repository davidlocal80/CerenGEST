"""P24: módulos activos de cada entidad, sus dependencias, y bancos y facturas recibidas con permiso propio."""

import re

import pytest

from cerengest import esquema, modulos, sync_accesos
from cerengest import usuarios as us
from cerengest.terceros import DatoInvalido
from cerengest.web import crear_app, menu_para, permisos


def _token(html):
    return re.search(r'name="_token" value="([^"]+)"', html).group(1)


def test_sin_filas_estan_todos_activos(con):
    assert modulos.activos(con) == set(us.MODULOS)
    assert not modulos.revisados(con) and not modulos.por_revisar(con)      # la comunidad no tiene que revisar


def test_dependencias_al_quitar_y_al_poner():
    todos = set(us.MODULOS)
    # quitar contabilidad quita también lo que la necesita
    final, avisos = modulos.resolver(todos, todos - {"contabilidad"})
    assert not {"contabilidad", "facturacion", "impuestos", "personal"} & final
    assert any("se quitan los dos" in a for a in avisos)
    # poner presupuestos (honorarios) en una entidad sin expedientes pone expedientes y clientes
    antes = modulos.de_partida("economia")
    final, avisos = modulos.resolver(antes, antes | {"honorarios"})
    assert {"honorarios", "expedientes", "clientes"} <= final
    assert any("se activa también" in a for a in avisos)
    # configuración siempre
    assert "configuracion" in modulos.resolver(todos, set())[0]


def test_listas_de_partida():
    assert modulos.de_partida("estudio") == set(us.MODULOS)
    actividad = modulos.de_partida("actividad")
    assert {"facturacion", "agenda", "honorarios", "expedientes", "clientes", "claude", "paneles"} <= actividad
    assert not {"obra", "personal", "horas", "documentos"} & actividad
    economia = modulos.de_partida("economia")
    # P25 (David, 25/11/2026): los proyectos, de partida también en la persona
    assert economia == {"economia", "bancos", "recibidas", "agenda", "claude", "paneles", "configuracion", "proyectos"}
    assert "proyectos" in actividad
    # las listas de partida ya cumplen sus dependencias
    for clase in modulos.CLASES:
        assert modulos.resolver(set(), modulos.de_partida(clase))[1] == [], clase
    with pytest.raises(DatoInvalido):
        modulos.de_partida("otra")
    assert modulos.clase_de_partida("persona_fisica") == "actividad"
    assert modulos.clase_de_partida("comunidad_bienes") == "estudio"


def test_esconder_un_modulo_no_cambia_los_permisos_guardados_ni_las_claves(con):
    us.asegurar_primero(con)
    us.crear(con, "colab", "Colaborador", "colaborador")
    from cerengest import expedientes as exp

    e = exp.crear_expediente(con, "E26_001", "Uno")
    us.asignar_expediente(con, "colab", e)
    compartimentos = sync_accesos.compartimentos_de(con, "colab")
    modulos.guardar(con, modulos.activos(con) - {"obra"})
    assert us.permisos(con, "colab")["obra"] == 0 and us.permisos(con, "david")["obra"] == 0
    assert us.permisos(con, "colab", efectivos=False)["obra"] == 2
    assert sync_accesos.compartimentos_de(con, "colab") == compartimentos
    # volver a ponerlo lo enseña tal cual
    modulos.guardar(con, modulos.activos(con) | {"obra"})
    assert us.permisos(con, "colab")["obra"] == 2


def test_m80_reparte_contabilidad_en_bancos_y_recibidas(con):
    us.asegurar_primero(con)
    us.crear(con, "gestoria", "Asesoría", "empleado")
    con.execute("DELETE FROM usuario_permisos WHERE usuario_id = 'gestoria' AND modulo IN ('bancos', 'recibidas')")
    con.execute("INSERT OR REPLACE INTO usuario_permisos (usuario_id, modulo, nivel) VALUES"
                " ('gestoria', 'contabilidad', 1)")
    for sentencia in esquema._dividir(esquema._M80):
        if sentencia.startswith("INSERT"):
            con.execute(sentencia)
    assert us.permiso(con, "gestoria", "bancos") == 1 and us.permiso(con, "gestoria", "recibidas") == 1
    assert us.PERMISOS_DE_PERFIL["asesoria"][0]["bancos"] == 1


def test_m80_pasa_la_opcion_de_economia_al_modulo(con_persona):
    con_persona.execute("INSERT INTO persona_ajustes (clave, valor, modificado) VALUES"
                        " ('economia_personal', '0', '2026-01-01')")
    con_persona.execute("DELETE FROM entidad_modulos")
    for sentencia in esquema._dividir(esquema._M80):
        if sentencia.startswith("INSERT OR IGNORE INTO entidad_modulos"):
            con_persona.execute(sentencia)
    assert not modulos.activo(con_persona, "economia")
    assert modulos.por_revisar(con_persona)          # aún sin revisar: el resto sigue puesto


def test_entidad_de_solo_economia_no_ensena_lo_del_estudio(con_persona, entrar, tmp_path):
    con = con_persona
    modulos.guardar(con, modulos.de_partida("economia"))
    c = entrar(crear_app(con, carpeta_recibidos=tmp_path / "recibidos"))
    areas = [a for a, _ in menu_para(us.permisos(con, "david"), con)]
    assert "Economía personal" in areas and "Encargos" not in areas
    opciones = [o[0] for _, ops in menu_para(us.permisos(con, "david"), con) for o in ops]
    assert "Expedientes" not in opciones and "Modelos de impuestos" not in opciones
    assert "Bancos: importar y apuntar" in opciones and "Facturas y tickets recibidos" in opciones
    for url in ("/expedientes", "/encargos", "/modelos", "/personal", "/horas", "/ayuda/encargos"):
        assert c.get(url).status_code == 404, url
    for url in ("/contabilidad/bancos", "/recibidos", "/economia", "/agenda", "/estudio/modulos"):
        assert c.get(url).status_code == 200, url
    ayuda = c.get("/ayuda/gestion").get_data(as_text=True)
    assert "Expedientes" not in ayuda


def test_pantalla_de_modulos(con_persona, entrar):
    con = con_persona
    c = entrar(crear_app(con))
    inicio = c.get("/").get_data(as_text=True)
    assert "modulos-por-revisar" in inicio
    html = c.get("/estudio/modulos").get_data(as_text=True)
    assert "Módulos de la entidad" in html and "viene de antes" in html
    t = _token(html)
    c.post("/estudio/modulos", data={"_token": t, "clase": "economia"})
    assert modulos.activos(con) == modulos.de_partida("economia")
    assert "modulos-por-revisar" not in c.get("/").get_data(as_text=True)
    # poner presupuestos pone también lo que necesita
    marcados = sorted(modulos.de_partida("economia") - {"configuracion"})
    r = c.post("/estudio/modulos", data={"_token": t, "modulo": marcados + ["honorarios"]}, follow_redirects=True)
    assert "se activa también" in r.get_data(as_text=True)
    assert modulos.activos(con) == modulos.de_partida("economia") | {"honorarios", "expedientes", "clientes"}
    # quitar expedientes dejando presupuestos quita los dos
    r = c.post("/estudio/modulos", data={"_token": t, "modulo": marcados + ["honorarios", "clientes"]},
               follow_redirects=True)
    assert "se quitan los dos" in r.get_data(as_text=True)
    assert modulos.activos(con) == modulos.de_partida("economia") | {"clientes"}


def test_solo_un_socio_cambia_los_modulos(con, entrar, cambiar_a):
    us.asegurar_primero(con)
    us.crear(con, "ana", "Ana", "empleado")
    app = crear_app(con)
    c = cambiar_a(entrar(app), "ana")
    assert c.get("/estudio/modulos").status_code == 403
    assert permisos.solo_socios("estudio_modulos")


def test_bancos_sin_contabilidad_importa_y_apunta_con_palabras_de_casa(con_persona, entrar, tmp_path):
    from cerengest import bancos, economia
    from cerengest import operaciones as op
    from test_bancos import _n43

    con = con_persona
    modulos.guardar(con, modulos.de_partida("economia"))
    banco = op.nuevo_banco(con, "Mi banco")
    r = bancos.importar(con, "n43.txt", _n43([("261103", -4550, "SUPERMERCADO")]), banco)
    assert r["nuevos"] == 1
    c = entrar(crear_app(con, carpeta_recibidos=tmp_path / "recibidos"))
    html = c.get("/contabilidad/bancos").get_data(as_text=True)
    assert "SUPERMERCADO" in html and "Gasto con factura" not in html
    assert "Traspaso entre bancos" in html
    t = _token(html)
    mov = bancos.lista(con)[0]
    r = c.post(f"/contabilidad/bancos/{mov['id']}", data={"_token": t, "accion": "otra", "tipo": "gasto_factura"})
    assert r.status_code == 404                                     # no se ofrece sin contabilidad
    r = c.post(f"/contabilidad/bancos/{mov['id']}", data={"_token": t, "accion": "otra", "tipo": "gasto_personal"})
    assert r.status_code == 302 and "/economia/apuntar/gasto_personal" in r.headers["Location"]
    assert c.get(r.headers["Location"]).status_code == 200
    assert c.get("/contabilidad/operacion/gasto_personal").status_code == 404
    assert c.get("/economia/apuntar/gasto_factura").status_code == 404
    categoria = economia.categorias(con, "gasto")[0]["id"]
    r = c.post("/economia/apuntar/gasto_personal", data={
        "_token": t, "accion": "apuntar", "_movimiento": mov["id"], "fecha": "2026-11-03", "importe": "45,50",
        "categoria": categoria, "banco": banco, "concepto": "Supermercado", "mi_parte_pct": "100"})
    assert r.status_code == 302 and r.headers["Location"].endswith("/contabilidad/bancos")
    assert bancos.obtener(con, mov["id"])["estado"] != "pendiente"
