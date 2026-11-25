"""Lector con Claude: configuración por equipo, Claude Code y API (simulados), tope mensual y lectura."""

import json
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

from cerengest import equipo
from cerengest import lector_claude as lc
from cerengest import recibidos as rec
from cerengest.terceros import DatoInvalido

RESPUESTA = {"nif": "B-12345674", "nombre": "Bar Ejemplo S.L.", "numero": "T-0042", "fecha": "12/10/2026",
             "total": "22,00", "iva_pct": "10", "lineas": "20,00:10", "ret_pct": "0", "concepto": "Comida",
             "destinatario_nif": "", "dudas": ""}


@pytest.fixture
def entorno(con, tmp_path, monkeypatch):
    monkeypatch.setenv("CERENGEST_EQUIPO", str(tmp_path / "equipo.json"))
    (tmp_path / "temporal").mkdir()
    monkeypatch.setattr(lc.tempfile, "tempdir", str(tmp_path / "temporal"))   # la carpeta aislada, dentro de la prueba
    claves = {}
    monkeypatch.setattr(lc, "guardar_clave", lambda c: claves.__setitem__("api", c))
    monkeypatch.setattr(lc, "_clave", lambda: claves.get("api"))
    raiz = tmp_path / "recibidos"
    id_d = rec.anadir(con, raiz, "ticket.jpg", b"\xff\xd8 foto de un ticket")
    return con, raiz, id_d, tmp_path


def test_interpretar_respuesta():
    l = lc.interpretar(RESPUESTA, "B98765432")
    assert l["nif"] == "B12345674" and l["fecha"] == "2026-10-12" and l["total"] == "22,00"
    assert l["lineas"] == "20,00:10" and l["iva_pct"] == "10" and l["avisos"] == []
    # El NIF propio nunca se toma como proveedor; si las bases no suman, se avisa.
    l = lc.interpretar({**RESPUESTA, "nif": "B98765432", "total": "30,00", "dudas": "fecha borrosa"}, "B98765432")
    assert "nif" not in l
    assert any("NIF de CEREN" in a for a in l["avisos"]) and any("no suman" in a for a in l["avisos"])
    assert "Claude: fecha borrosa" in l["avisos"]


def test_configuracion_por_equipo_sin_perder_las_rutas(entorno, tmp_path):
    con, raiz, id_d, _ = entorno
    equipo.guardar({"datos": str(tmp_path / "datos")})
    assert lc.config()["forma"] == "ninguno" and "no está activado" in lc.disponible()
    with pytest.raises(DatoInvalido, match="clave"):
        lc.guardar_config("api", tope="3")
    lc.guardar_config("api", tope="3", clave_api="sk-ant-prueba")
    assert lc.config() == {"forma": "api", "claude": "", "tope": 3} and lc.disponible() is None
    assert equipo.leer()["datos"] == tmp_path / "datos"
    # Guardar las rutas no borra el lector.
    equipo.guardar({"datos": str(tmp_path / "datos2")})
    assert lc.config()["forma"] == "api"
    assert "sk-ant" not in (tmp_path / "equipo.json").read_text(encoding="utf-8")
    with pytest.raises(DatoInvalido, match="No se encuentra Claude Code"):
        lc.guardar_config("claude_code", ruta_claude=str(tmp_path / "no_existe.exe"))


@pytest.mark.lenta
def test_leer_por_api_con_tope(entorno, monkeypatch):
    con, raiz, id_d, _ = entorno
    lc.guardar_config("api", tope="1", clave_api="sk-ant-prueba")
    enviado = {}

    class Mensajes:
        def create(self, **kw):
            enviado.update(kw)
            return SimpleNamespace(stop_reason="end_turn", content=[SimpleNamespace(type="text", text=json.dumps(RESPUESTA))],
                                   usage=SimpleNamespace(input_tokens=2000, output_tokens=300))

    import anthropic
    monkeypatch.setattr(anthropic, "Anthropic", lambda api_key: SimpleNamespace(messages=Mensajes()))
    lectura = rec.leer_con_claude(con, raiz, id_d)
    assert lectura["fuente"] == "análisis con Claude" and lectura["total"] == "22,00"
    assert enviado["model"] == lc.MODELO and enviado["messages"][0]["content"][0]["type"] == "image"
    assert json.loads(rec.obtener(con, id_d)["lectura"])["numero"] == "T-0042"
    # 2000 × 4 + 300 × 20 = 14.000 µ$
    assert float(lc.gasto_mes(con)) == pytest.approx(0.014)
    con.execute("UPDATE uso_lector SET coste_micro = 1500000")
    with pytest.raises(DatoInvalido, match="tope"):
        rec.leer_con_claude(con, raiz, id_d)


def test_leer_con_claude_code(entorno, monkeypatch):
    con, raiz, id_d, tmp_path = entorno
    exe = tmp_path / "claude.exe"
    exe.write_bytes(b"")
    lc.guardar_config("claude_code", ruta_claude=str(exe))
    llamada = {}

    def ejecutar(args, **kw):
        # Lo que ve Claude Code: su carpeta de trabajo y lo que hay en ella.
        llamada.update(args=args, cwd=kw["cwd"], contenido=sorted(p.name for p in Path(kw["cwd"]).iterdir()))
        salida = {"type": "result", "is_error": False, "total_cost_usd": 0.02,
                  "result": "Aquí están los datos:\n```json\n" + json.dumps(RESPUESTA) + "\n```"}
        return subprocess.CompletedProcess(args, 0, stdout=json.dumps(salida), stderr="")

    monkeypatch.setattr(subprocess, "run", ejecutar)
    lectura = rec.leer_con_claude(con, raiz, id_d)
    assert lectura["nif"] == "B12345674"
    assert llamada["args"][0] == str(exe) and "--allowedTools" in llamada["args"]
    archivo = rec.archivo_de(raiz, rec.obtener(con, id_d))
    assert "ticket.jpg" in llamada["args"][2]
    # Trabaja en una carpeta temporal con una copia del documento y nada más, que se borra al terminar.
    assert Path(llamada["cwd"]).parent == tmp_path / "temporal" and llamada["contenido"] == [archivo.name]
    assert not Path(llamada["cwd"]).exists() and archivo.exists()


def test_claude_code_que_falla_no_deja_carpeta(entorno, monkeypatch):
    con, raiz, id_d, tmp_path = entorno
    exe = tmp_path / "claude.exe"
    exe.write_bytes(b"")
    lc.guardar_config("claude_code", ruta_claude=str(exe))
    carpetas = []

    def falla(args, **kw):
        carpetas.append(Path(kw["cwd"]))
        raise subprocess.TimeoutExpired(args, 300)

    monkeypatch.setattr(subprocess, "run", falla)
    with pytest.raises(DatoInvalido, match="Claude Code"):
        rec.leer_con_claude(con, raiz, id_d)
    assert carpetas and not carpetas[0].exists()
    assert lc.gasto_mes(con) == 0        # con la suscripción no cuenta para el tope de la API


def test_formato_no_admitido_y_documento_revisado(entorno):
    con, raiz, id_d, _ = entorno
    lc.guardar_config("api", clave_api="sk-ant-prueba")
    id_x = rec.anadir(con, raiz, "factura.xml", b"<x/>")
    with pytest.raises(DatoInvalido, match="no lee archivos .xml"):
        rec.leer_con_claude(con, raiz, id_x)
    rec.descartar(con, id_d, "prueba")
    with pytest.raises(DatoInvalido, match="ya está revisado"):
        rec.leer_con_claude(con, raiz, id_d)


def test_sin_claude_code_dice_que_hacer_y_donde_lo_encuentra(entorno, tmp_path, monkeypatch, entrar):
    """P26: sin Claude Code, el mensaje da las tres salidas; con él, la pantalla dice cuál y de dónde sale. El de la
    aplicación de escritorio no se busca."""
    import shutil

    from cerengest.web import crear_app

    con, raiz, id_d, _ = entorno
    monkeypatch.setattr(shutil, "which", lambda nombre: None)
    monkeypatch.setattr(Path, "home", lambda: tmp_path / "casa")
    monkeypatch.setenv("APPDATA", str(tmp_path / "appdata"))
    assert lc.buscar_claude() is None
    with pytest.raises(DatoInvalido) as error:
        lc.guardar_config("claude_code")
    texto = str(error.value)
    assert lc.ORDEN_INSTALAR in texto and "ruta de claude.exe" in texto and "API de Anthropic" in texto
    assert "aplicación de escritorio" in texto
    with pytest.raises(DatoInvalido, match="en la ruta escrita"):
        lc.guardar_config("claude_code", ruta_claude=str(tmp_path / "no_existe.exe"))
    cliente = entrar(crear_app(con))
    html = cliente.get("/este-equipo").get_data(as_text=True)
    assert 'id="sin-claude"' in html and lc.ORDEN_INSTALAR in html
    # instalado aparte, en ~/.local/bin
    exe = tmp_path / "casa" / ".local" / "bin" / "claude.exe"
    exe.parent.mkdir(parents=True)
    exe.write_bytes(b"")
    assert lc.buscar_claude() == {"ruta": str(exe), "donde": "la instalación aparte"}
    lc.guardar_config("claude_code")
    html = cliente.get("/este-equipo").get_data(as_text=True)
    assert f"Se usará {exe} (la instalación aparte)" in html and 'id="sin-claude"' not in html
    # con la ruta escrita, solo esa
    otra = tmp_path / "otra" / "claude.exe"
    otra.parent.mkdir()
    otra.write_bytes(b"")
    assert lc.buscar_claude(str(otra)) == {"ruta": str(otra), "donde": "la ruta escrita"}
