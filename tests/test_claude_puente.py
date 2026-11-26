"""P22, tarea 6: el puente entre Claude y el CerenGEST abierto (protocolo MCP por entrada y salida estándar).

Claude va simulado: las pruebas escriben los mensajes que mandaría y leen lo que el puente contesta. No se llama a
ningún servicio de fuera."""

from __future__ import annotations

import io
import json
import subprocess
import sys
import threading

import pytest

from cerengest import claude_entrada as ce
from cerengest import claude_herramientas as ch
from cerengest import claude_puente as cp
from test_claude_entrada import (VISITA, _cuentas, _id, _propuestas, encendida,  # noqa: F401 (fixtures)
                                 estudio)
from test_permisos import _token, como


def _pedir(id_, metodo, **parametros) -> dict:
    return {"jsonrpc": "2.0", "id": id_, "method": metodo, "params": parametros}


def _por_la_web(app):
    """El transporte del puente, contra la aplicación de pruebas en vez de contra un puerto."""
    def enviar(herramienta, argumentos, clave, puerto):
        r = app.test_client().post(f"/api/claude/{herramienta}", json=argumentos, headers={ch.CABECERA: clave})
        return r.status_code, r.get_data()

    return enviar


def _nadie(*_a):
    raise AssertionError("No tenía que llamar a CerenGEST")


# --- El protocolo -----------------------------------------------------------------------------------------------------------

def test_saludo_y_versiones():
    puente = cp.Puente(enviar=_nadie, clave=_nadie)
    r = puente.atender(json.dumps(_pedir(1, "initialize", protocolVersion="2025-06-18", capabilities={},
                                         clientInfo={"name": "claude-simulado", "version": "1"})))
    assert r["jsonrpc"] == "2.0" and r["id"] == 1
    assert r["result"]["protocolVersion"] == "2025-06-18"
    assert r["result"]["capabilities"] == {"tools": {"listChanged": False}}          # solo herramientas
    assert r["result"]["serverInfo"]["name"] == "cerengest" and r["result"]["serverInfo"]["version"]
    assert "PROPUESTAS" in r["result"]["instructions"] and "no puedes confirmar" in r["result"]["instructions"]
    # Una versión antigua que entiende, la misma; una que no conoce, la más nueva de las suyas.
    assert puente.atender(json.dumps(_pedir(2, "initialize", protocolVersion="2024-11-05")))["result"][
        "protocolVersion"] == "2024-11-05"
    assert puente.atender(json.dumps(_pedir(3, "initialize", protocolVersion="2999-01-01")))["result"][
        "protocolVersion"] == cp.VERSIONES[0]
    # Los avisos no llevan respuesta; el «ping», una vacía.
    assert puente.atender('{"jsonrpc": "2.0", "method": "notifications/initialized"}') is None
    assert puente.atender('{"jsonrpc": "2.0", "method": "notifications/cancelled", "params": {"requestId": 9}}') is None
    assert puente.atender(json.dumps(_pedir("a", "ping"))) == {"jsonrpc": "2.0", "id": "a", "result": {}}


def test_lista_de_herramientas():
    r = cp.Puente(enviar=_nadie, clave=_nadie).atender(json.dumps(_pedir(2, "tools/list")))
    herramientas = r["result"]["tools"]
    assert [h["name"] for h in herramientas] == list(ch.NOMBRES) and len(herramientas) == 9      # P18: + tarea
    for h in herramientas:
        assert h["description"] and h["inputSchema"]["type"] == "object"
        assert h["inputSchema"]["additionalProperties"] is False
        assert set(h["inputSchema"]["required"]) <= set(h["inputSchema"]["properties"])
        if h["name"].startswith("proponer_"):
            assert {"peticion", "de_documento"} <= set(h["inputSchema"]["properties"])
            assert "no queda apuntado hasta que la persona lo confirma" in h["description"]
            assert h["annotations"]["readOnlyHint"] is False
        else:
            assert h["annotations"]["readOnlyHint"] is True
        assert h["annotations"]["destructiveHint"] is False
    json.dumps(r, ensure_ascii=False)                               # todo se puede escribir como JSON


def test_mensajes_que_no_valen():
    puente = cp.Puente(enviar=_nadie, clave=_nadie)
    assert puente.atender(b"esto no es JSON")["error"]["code"] == -32700
    assert puente.atender('{"id": 1, "method": "ping"}')["error"]["code"] == -32600            # sin «jsonrpc»
    assert puente.atender('"hola"')["error"]["code"] == -32600
    assert puente.atender('{"jsonrpc": "2.0", "id": 4, "result": {}}') is None                 # una respuesta suelta
    for metodo in ("resources/list", "prompts/list", "tools/borrar", "sampling/createMessage"):
        r = puente.atender(json.dumps(_pedir(5, metodo)))
        assert r["id"] == 5 and r["error"]["code"] == -32601
    r = puente.atender(json.dumps(_pedir(6, "tools/call", name="borrar_expediente", arguments={})))
    assert r["error"]["code"] == -32602 and "desconocida" in r["error"]["message"]             # y no llama a nadie
    r = puente.atender(json.dumps(_pedir(7, "tools/call", name="tipos_de_trabajo", arguments=[1])))
    assert r["error"]["code"] == -32602
    # Varios mensajes juntos: una respuesta por cada petición, ninguna por los avisos.
    r = puente.atender(json.dumps([_pedir(8, "ping"), {"jsonrpc": "2.0", "method": "notifications/initialized"},
                                   _pedir(9, "ping")]))
    assert [x["id"] for x in r] == [8, 9]


@pytest.mark.parametrize("clave,codigo,cuerpo,texto,fallo", [
    (None, None, b"", cp.NO_ENCENDIDA, True),
    ("k", 0, b"", cp.NO_ABIERTO.format(puerto=8765), True),
    ("k", 404, b"", cp.APAGADA, True),
    ("k", 401, b"", cp.CLAVE_MALA, True),
    ("k", 422, '{"error": "Falta «texto»."}'.encode(), "Falta «texto».", True),
    ("k", 400, '{"error": "Esa herramienta no existe en CerenGEST."}'.encode(), "Esa herramienta no existe en CerenGEST.", True),
    ("k", 500, b"<html>error</html>", "CerenGEST ha contestado algo que no se esperaba (código 500).", True),
    ("k", 200, '{"expedientes": [{"codigo": "E26_001"}]}'.encode(), '{\n "expedientes": [\n  {\n   "codigo": "E26_001"\n  }\n ]\n}', False),
])
def test_lo_que_contesta_cerengest_se_le_cuenta_a_claude(clave, codigo, cuerpo, texto, fallo):
    llamadas = []

    def enviar(herramienta, argumentos, clave_enviada, puerto):
        llamadas.append((herramienta, argumentos, clave_enviada, puerto))
        return codigo, cuerpo

    puente = cp.Puente(enviar=enviar if clave else _nadie, clave=lambda: clave)
    r = puente.atender(json.dumps(_pedir(3, "tools/call", name="expedientes_abiertos", arguments={"buscar": "obra"})))
    assert r["result"] == {"content": [{"type": "text", "text": texto}], "isError": fallo}
    assert llamadas == ([("expedientes_abiertos", {"buscar": "obra"}, "k", 8765)] if clave else [])


def test_el_puente_no_importa_nada_del_programa_y_no_sabe_la_clave():
    """Solo la lista de herramientas: ni la base, ni la web, ni la entrada. La clave la lee del almacén cada vez."""
    import ast
    from pathlib import Path

    arbol = ast.parse(Path(cp.__file__).read_text(encoding="utf-8"))
    propios = {a.name for n in ast.walk(arbol) if isinstance(n, ast.ImportFrom) and n.level for a in n.names}
    assert propios == {"__version__", "claude_herramientas"}
    assert not [n for n in ast.walk(ast.parse(Path(ch.__file__).read_text(encoding="utf-8")))
                if isinstance(n, (ast.Import, ast.ImportFrom)) and getattr(n, "module", "") != "__future__"]
    assert (ch.SERVICIO_CLAVE, ch.NOMBRE_CLAVE, ch.CABECERA) == (ce.SERVICIO_CLAVE, ce.NOMBRE_CLAVE, ce.CABECERA)
    assert cp.clave_del_equipo() is None
    ce._guardar(ce.NOMBRE_CLAVE, "la-del-almacen")
    assert cp.clave_del_equipo() == "la-del-almacen" == ce.clave_del_equipo()


# --- De punta a punta, con Claude simulado -------------------------------------------------------------------------------------

def _conversacion(puente, *mensajes) -> list:
    """Lo que Claude escribiría, línea a línea, y lo que lee de vuelta."""
    entrada = io.BytesIO(b"".join(json.dumps(m, ensure_ascii=False).encode("utf-8") + b"\n" for m in mensajes))
    salida = io.BytesIO()
    cp.servir(puente, entrada, salida)
    lineas = salida.getvalue().split(b"\n")
    assert lineas[-1] == b"" and all(lineas[:-1])                   # una línea por mensaje, sin líneas vacías
    return [json.loads(x) for x in lineas[:-1]]


def test_de_claude_a_la_bandeja_y_de_la_bandeja_al_diario(encendida, entrar):
    app, con = encendida
    puente = cp.Puente(enviar=_por_la_web(app))                     # la clave, la del almacén de este «equipo»
    antes = _cuentas(con)
    texto = "Se ha hormigonado el forjado.\nFalta curar la losa: «no pisar» hasta el lunes."
    saludo, lista, expedientes, propuesta, repetida, prohibida = _conversacion(
        puente,
        _pedir(1, "initialize", protocolVersion="2025-06-18", capabilities={}, clientInfo={"name": "claude-simulado"}),
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        _pedir(2, "tools/list"),
        _pedir(3, "tools/call", name="expedientes_abiertos", arguments={"buscar": "ogíjares"}),
        _pedir(4, "tools/call", name="proponer_entrada_diario_obra", arguments={**VISITA, "texto": texto}),
        _pedir(5, "tools/call", name="proponer_entrada_diario_obra", arguments={**VISITA, "texto": texto}),
        _pedir(6, "tools/call", name="proponer_entrada_diario_obra", arguments={**VISITA, "clase": "orden"}))
    assert [m["id"] for m in (saludo, lista, expedientes, propuesta, repetida, prohibida)] == [1, 2, 3, 4, 5, 6]
    assert json.loads(expedientes["result"]["content"][0]["text"]) == {"expedientes": [
        {"codigo": "E26_001", "titulo": "Vivienda unifamiliar aislada en Ogíjares", "cliente": "María López García",
         "estado": "encargo en curso"}]}
    assert propuesta["result"]["isError"] is False
    assert json.loads(propuesta["result"]["content"][0]["text"])["estado"] == "pendiente de confirmar"
    assert "No está apuntado" in propuesta["result"]["content"][0]["text"]
    assert repetida["result"]["isError"] and "ya está en la bandeja" in repetida["result"]["content"][0]["text"]
    assert prohibida["result"]["isError"] and "visita, incidencia, nota" in prohibida["result"]["content"][0]["text"]
    # Hasta aquí, nada apuntado: una propuesta en la bandeja y una lectura anotada.
    assert _cuentas(con) == antes
    (p,) = _propuestas(con)
    assert p["estado"] == "pendiente" and p["datos"]["texto"] == texto and p["pedido_por"] == "david"
    assert con.execute("SELECT consulta, detalle, filas FROM claude_lecturas").fetchall()[0][:] == \
        ("expedientes_abiertos", "ogíjares", 1)
    # La persona la confirma en pantalla y entonces sí está en el diario.
    c = como(app, entrar, "david")
    assert c.post(f"/claude/{p['id']}/confirmar", data={"_token": _token(c, f"/claude/{p['id']}")}).status_code == 302
    assert con.execute("SELECT texto FROM obra_diario WHERE id = (SELECT id_creado FROM claude_propuestas WHERE id = ?)",
                       (p["id"],)).fetchone()[0] == texto


def test_con_la_entrada_apagada_el_puente_lo_dice_y_no_pasa_nada(estudio):
    app, con = estudio
    antes = _cuentas(con)
    llamar = _pedir(1, "tools/call", name="proponer_nota_expediente", arguments={"expediente": "E26_010", "texto": "x"})
    (sin_clave,) = _conversacion(cp.Puente(enviar=_por_la_web(app)), llamar)                    # nunca se encendió
    assert sin_clave["result"] == {"content": [{"type": "text", "text": cp.NO_ENCENDIDA}], "isError": True}
    ce.encender(con, "david")
    ce.apagar(con)                                                                              # hay clave, pero apagada
    (apagada,) = _conversacion(cp.Puente(enviar=_por_la_web(app)), llamar)
    assert apagada["result"]["content"][0]["text"] == cp.APAGADA
    ce.encender(con, "david")
    (otra,) = _conversacion(cp.Puente(enviar=_por_la_web(app), clave=lambda: "una-clave-vieja"), llamar)
    assert otra["result"]["content"][0]["text"] == cp.CLAVE_MALA
    assert _propuestas(con) == [] and _cuentas(con) == antes


def test_cada_dato_que_anuncia_una_herramienta_lo_admite_la_entrada(encendida):
    """Lo que se le enseña a Claude y lo que atiende CerenGEST son la misma lista: ni un dato de más ni de menos."""
    app, con = encendida
    enviar = _por_la_web(app)
    for h in ch.HERRAMIENTAS:
        for dato in h["inputSchema"]["properties"]:
            valor = {"de_documento": True, "peticion": "lo que pidió"}.get(dato)
            codigo, cuerpo = enviar(h["name"], {dato: valor, "dato_inventado": 1}, ce.clave_del_equipo(), 0)
            mensaje = json.loads(cuerpo)["error"]
            assert codigo == 422 and "no admite: dato_inventado" in mensaje, (h["name"], dato, mensaje)


def test_por_un_puerto_de_verdad(encendida):
    """El envío real (HTTP a 127.0.0.1), contra la aplicación servida en un puerto libre de este equipo."""
    from werkzeug.serving import make_server

    app, con = encendida
    servidor = make_server("127.0.0.1", 0, app, threaded=False)
    hilo = threading.Thread(target=servidor.serve_forever, daemon=True)
    hilo.start()
    try:
        puerto = servidor.server_port
        codigo, cuerpo = cp.enviar_a_cerengest("tipos_de_trabajo", {}, ce.clave_del_equipo(), puerto)
        assert codigo == 200 and [t["codigo"] for t in json.loads(cuerpo)["tipos_en_un_expediente"]] == [
            "TECNICO", "IMPREVISTO", "VIAJE"]
        assert cp.enviar_a_cerengest("tipos_de_trabajo", {}, "otra-clave", puerto) == (401, b"")
        texto, fallo = cp.Puente(puerto).llamar("hitos_por_facturar", {"expediente": "E26_004"})
        assert not fallo and len(json.loads(texto)["hitos_por_facturar"]) == 5
    finally:
        servidor.shutdown()
        hilo.join(timeout=5)
        servidor.server_close()
    assert cp.enviar_a_cerengest("tipos_de_trabajo", {}, "k", puerto) == (0, b"")               # ya no hay nadie
    assert cp.Puente(puerto).llamar("tipos_de_trabajo", {}) == (cp.NO_ABIERTO.format(puerto=puerto), True)


def test_como_programa_aparte_por_la_entrada_y_la_salida_estandar():
    """Como lo arranca Claude: un proceso que lee de su entrada estándar y contesta por la salida, y nada más sale
    por ella. (Saludo y lista: sin CerenGEST abierto y sin tocar el almacén de claves.)"""
    mensajes = [_pedir(1, "initialize", protocolVersion="2025-06-18", capabilities={}, clientInfo={"name": "prueba"}),
                {"jsonrpc": "2.0", "method": "notifications/initialized"}, _pedir(2, "tools/list")]
    r = subprocess.run([sys.executable, "-m", "cerengest.claude_puente"], capture_output=True, timeout=60,
                       input=b"".join(json.dumps(m).encode("utf-8") + b"\n" for m in mensajes))
    assert r.returncode == 0 and r.stderr == b""
    lineas = r.stdout.split(b"\n")
    assert len(lineas) == 3 and lineas[2] == b"" and b"\r" not in r.stdout
    saludo, lista = (json.loads(x.decode("utf-8")) for x in lineas[:2])
    assert saludo["result"]["serverInfo"]["title"] == "CerenGEST"
    assert [h["name"] for h in lista["result"]["tools"]] == list(ch.NOMBRES)
    assert "«expedientes_abiertos»" in saludo["result"]["instructions"]                         # UTF-8 de ida y vuelta


def test_la_ayuda_explica_y_da_la_orden_de_este_equipo(estudio, entrar, monkeypatch):
    """Tarea 7: lo que se le puede pedir, lo que no, qué sale del ordenador y cómo se conecta. Sin ninguna clave."""
    app, con = estudio
    ce.encender(con, "david")
    c = como(app, entrar, "david")
    html = c.get("/ayuda/claude").get_data(as_text=True)
    for texto in ("Qué se le puede pedir", "Lo que Claude no puede hacer", "Qué sale de este ordenador",
                  "Mientras no lo confirmes, no está apuntado", "Expedir ni anular facturas", "sin importes",
                  "claude_desktop_config.json", "claude mcp add --transport stdio --scope user cerengest --",
                  "cierra del todo la aplicación de Claude", "no va ninguna clave"):
        assert texto in html, texto
    assert "mcpServers" in html and "cerengest.claude_puente" in html          # en desarrollo: el módulo
    assert ce.clave_del_equipo() not in html and ce.id_equipo() not in html
    assert cp.orden() == [sys.executable, "-m", "cerengest.claude_puente"]
    monkeypatch.setattr(sys, "frozen", True, raising=False)                     # instalado: el programa con «--claude»
    assert cp.orden(8799) == [sys.executable, "--claude", "--puerto", "8799"]
    html = c.get("/ayuda/claude").get_data(as_text=True)
    assert "--claude" in html and "cerengest.claude_puente" not in html
    # Es una ayuda: la ve cualquiera con sesión, y se llega desde la ayuda de Importación de datos (P27), la bandeja y
    # «Este equipo».
    for desde in ("/ayuda/importacion", "/claude", "/este-equipo"):
        assert "/ayuda/claude" in c.get(desde).get_data(as_text=True), desde
    from cerengest import usuarios as us

    us.crear(con, "ana", "Ana", "empleado")
    assert como(app, entrar, "ana").get("/ayuda/claude").status_code == 200


def test_cerengest_exe_con_claude_arranca_el_puente_y_no_el_programa(monkeypatch):
    from cerengest.web import __main__ as arranque

    llamadas = []
    monkeypatch.setattr(cp, "principal", lambda argumentos=None: llamadas.append(argumentos) or 0)
    monkeypatch.setattr(arranque, "_arrancar", lambda *_a: pytest.fail("No tenía que abrir CerenGEST"))
    assert arranque.main(["--claude", "--puerto", "8799"]) == 0
    assert llamadas == [["--claude", "--puerto", "8799"]]
