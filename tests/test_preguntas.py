"""P19, tarea 7: preguntar a los datos. Claude, simulado: solo recibe la pregunta y la descripción de las vistas, y lo
que devuelve se comprueba y se ejecuta en solo lectura sobre las vistas permitidas."""

import json
import re

import pytest

from cerengest import preguntas as pq
from cerengest import usuarios as us
from cerengest.bd import transaccion
from cerengest.terceros import DatoInvalido
from cerengest.web import crear_app
from test_permisos import como

TODO = {m: 2 for m in us.MODULOS}


@pytest.fixture
def demo(tmp_path, copia_demo, monkeypatch):
    con, _ = copia_demo(tmp_path / "datos")
    monkeypatch.setattr(pq, "disponible", lambda: None)
    yield con
    con.close()


def _claude(monkeypatch, consulta, explicacion="Lo que calcula"):
    """Claude de mentira: apunta lo que le llega y devuelve la consulta dada."""
    enviado = []

    def falso(con, instrucciones, texto, referencia):
        enviado.append(texto)
        return json.dumps({"consulta": consulta, "explicacion": explicacion})

    monkeypatch.setattr(pq, "_claude", falso)
    return enviado


def test_consulta_valida_sin_que_salga_ningun_dato(demo, monkeypatch):
    con = demo
    enviado = _claude(monkeypatch, "SELECT tipo_cliente, SUM(total_cent) AS total_cent FROM vista_facturas_emitidas "
                                   "WHERE substr(fecha, 1, 4) = '2026' GROUP BY tipo_cliente",
                      "Suma de las facturas emitidas en 2026 por tipo de cliente")
    r = pq.preguntar(con, "¿Cuánto facturamos en 2026 por tipo de cliente?", TODO, "david")
    esperado = con.execute("""SELECT SUM(importe_cent) FROM operaciones WHERE tipo = 'factura_emitida'
                              AND estado = 'activa' AND substr(fecha, 1, 4) = '2026'""").fetchone()[0]
    assert r["error"] is None and sum(f[1] for f in r["filas"]) == esperado
    # A Claude solo le llegó la pregunta y la descripción: ni nombres de clientes, ni importes, ni códigos.
    (texto,) = enviado
    assert "¿Cuánto facturamos en 2026" in texto and "vista_facturas_emitidas" in texto
    for dato in [n for (n,) in con.execute("SELECT nombre FROM terceros")] + [str(esperado), "E26_001"]:
        assert dato not in texto
    fila = con.execute("SELECT * FROM preguntas_datos WHERE id = ?", (r["id"],)).fetchone()
    assert (fila["estado"], fila["filas"], fila["usuario_id"]) == ("ejecutada", len(r["filas"]), "david")
    # Las celdas de importes, en euros al céntimo; el Excel se hace sin red.
    assert any("€" in t for linea in pq.celdas(r) for t, _ in linea)
    assert pq.excel(r)[:2] == b"PK"


@pytest.mark.parametrize("consulta,motivo", [
    ("DELETE FROM vista_horas", "lectura"),
    ("UPDATE terceros SET nombre = 'x'", "lectura"),
    ("SELECT 1; DROP TABLE terceros", "más de una sentencia"),
    ("SELECT nif FROM terceros", "terceros"),
    ("SELECT * FROM sqlite_master", "sqlite_master"),
    ("WITH x AS (SELECT nif FROM terceros) SELECT * FROM x", "terceros"),
    ("WITH vista_horas AS (SELECT nif AS a FROM terceros) SELECT * FROM vista_horas", "nombre de una vista"),
    ("WITH RECURSIVE n(i) AS (SELECT 1 UNION ALL SELECT i + 1 FROM n) SELECT * FROM n", "recursivas"),
    ("SELECT load_extension('x')", "load_extension"),
    ("SELECT * FROM vista_horas -- y algo más", "comentarios"),
    ("PRAGMA table_info(terceros)", "lectura"),
    ("ATTACH DATABASE 'x.db' AS x", "lectura"),
])
def test_nada_que_no_sea_leer_las_vistas(demo, monkeypatch, consulta, motivo):
    con = demo
    antes = con.execute("SELECT count(*) FROM terceros").fetchone()[0]
    _claude(monkeypatch, consulta)
    r = pq.preguntar(con, "Algo", TODO, "david")
    assert r["error"] and motivo in r["error"] and r["filas"] == []
    assert con.execute("SELECT estado FROM preguntas_datos WHERE id = ?", (r["id"],)).fetchone()[0] == "rechazada"
    assert con.execute("SELECT count(*) FROM terceros").fetchone()[0] == antes
    # La conexión sigue escribiendo con normalidad después (solo lectura únicamente durante la consulta).
    with transaccion(con):
        con.execute("INSERT INTO metadatos (clave, valor) VALUES ('prueba_p19', '1')")


def test_vista_de_un_modulo_que_no_tiene(demo, monkeypatch):
    con = demo
    enviado = _claude(monkeypatch, "SELECT SUM(horas) FROM vista_horas")
    sin_horas = {"paneles": 1, "expedientes": 1, "honorarios": 1}
    r = pq.preguntar(con, "¿Cuántas horas?", sin_horas, "david")
    assert "vista_horas" in r["error"] and "módulo" in r["error"]
    assert "vista_horas" not in enviado[0] and "vista_presupuestos" in enviado[0]
    with pytest.raises(DatoInvalido, match="ninguno de los módulos"):
        pq.preguntar(con, "Algo", {"paneles": 1}, "david")


def test_tope_de_filas_y_sin_consulta(demo, monkeypatch):
    con = demo
    r = pq.ejecutar(con, "SELECT codigo FROM vista_expedientes", pq.VISTAS, tope=3)
    assert len(r["filas"]) == 3 and r["recortado"] is True
    _claude(monkeypatch, "", "Eso no se puede saber con estas vistas.")
    r = pq.preguntar(con, "¿Qué tiempo hará?", TODO, "david")
    assert r["error"] == "Eso no se puede saber con estas vistas."
    assert con.execute("SELECT estado FROM preguntas_datos WHERE id = ?", (r["id"],)).fetchone()[0] == "error"


def test_consulta_que_tarda_demasiado_se_para(demo, monkeypatch):
    con = demo
    monkeypatch.setattr(pq, "TOPE_PASOS", 5)
    with pytest.raises(DatoInvalido, match="tarda demasiado"):
        pq.ejecutar(con, "SELECT count(*) FROM vista_expedientes a, vista_expedientes b, vista_expedientes c",
                    pq.VISTAS)


def test_sin_claude_configurado(demo, monkeypatch):
    con = demo
    monkeypatch.setattr(pq, "disponible", lambda: "Usar Claude no está activado en este equipo.")
    with pytest.raises(DatoInvalido, match="no está activado"):
        pq.preguntar(con, "Algo", TODO, "david")
    assert con.execute("SELECT count(*) FROM preguntas_datos").fetchone()[0] == 0


# --- Web -----------------------------------------------------------------------------------------------------------

def test_web_preguntar_ver_y_excel(demo, monkeypatch, entrar, tmp_path):
    con = demo
    app = crear_app(con, carpeta_recibidos=tmp_path / "recibidos")
    c = entrar(app)
    html = c.get("/panel/preguntar").get_data(as_text=True)
    assert "Lo que se puede consultar" in html
    token = re.search(r'name="_token" value="([^"]+)"', html).group(1)
    _claude(monkeypatch, "SELECT codigo, estado FROM vista_expedientes ORDER BY codigo", "Expedientes y su estado")
    r = c.post("/panel/preguntar", data={"_token": token, "pregunta": "¿Qué expedientes hay?"})
    assert r.status_code == 302 and "ver=" in r.headers["Location"]
    html = c.get(r.headers["Location"]).get_data(as_text=True)
    assert "Expedientes y su estado" in html and "E26_001" in html
    id_p = r.headers["Location"].split("ver=")[1]
    x = c.get(f"/panel/preguntar/{id_p}/excel")
    assert x.status_code == 200 and x.data[:2] == b"PK"


def test_web_sin_paneles_o_con_alcance_limitado(demo, entrar, tmp_path):
    con = demo
    app = crear_app(con, carpeta_recibidos=tmp_path / "recibidos")
    us.crear(con, "ana", "Ana", "empleado")
    assert como(app, entrar, "ana").get("/panel/preguntar").status_code == 403
    us.crear(con, "colab", "Colaborador", "colaborador")
    with transaccion(con):
        con.execute("INSERT OR REPLACE INTO usuario_permisos (usuario_id, modulo, nivel) VALUES ('colab', 'paneles', 1)")
    assert como(app, entrar, "colab").get("/panel/preguntar").status_code == 403


@pytest.mark.parametrize("nombre", list(pq.VISTAS))
def test_las_preguntas_de_cuantos_hay_funcionan_en_cada_vista(demo, nombre):
    """Repaso de noviembre (m7): «¿cuántos hay?» se ejecuta en todas las vistas. El autorizador solo deja leer lo
    que lee cada vista; con una vista de una sola tabla, SQLite cuenta las filas leyendo la tabla directamente y la
    pregunta se rechazaría por error. Si una vista nueva cae en eso, esta prueba lo dice."""
    for consulta in (f"SELECT count(*) FROM {nombre}", f"SELECT 1 FROM {nombre} LIMIT 1",
                     f"SELECT count(*) FROM (SELECT * FROM {nombre})"):
        pq.ejecutar(demo, consulta, pq.VISTAS)
