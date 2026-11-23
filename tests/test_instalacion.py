"""P16: instalar, actualizar y quitar el programa; comprobación de las piezas; arranque sin consola."""

import json
import threading
import zipfile
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

import cerengest
from cerengest import comprobacion, equipo, instalacion
from cerengest.instalacion import ErrorInstalacion


def _paquete(carpeta, version="2026.11.1", extra=None):
    """Un zip como el que trae el instalador: el ejecutable, su versión y la carpeta de librerías."""
    carpeta.mkdir(parents=True, exist_ok=True)
    ruta = carpeta / f"CerenGEST-{version}.zip"
    with zipfile.ZipFile(ruta, "w") as z:
        z.writestr("CerenGEST.exe", b"MZ programa " + version.encode())
        z.writestr("version.txt", version + "\n")
        z.writestr("_internal/base_library.zip", b"librerias " + version.encode())
        for nombre, contenido in (extra or {}).items():
            z.writestr(nombre, contenido)
    return ruta


@pytest.fixture
def windows(tmp_path, monkeypatch):
    """Un usuario de Windows inventado: sus accesos directos van a `tmp_path` y «Aplicaciones instaladas» es una
    lista en memoria. Nada de esto toca el equipo de verdad."""
    apuntado = []
    monkeypatch.setenv("CERENGEST_EQUIPO", str(tmp_path / "appdata" / "equipo.json"))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))
    monkeypatch.setattr(instalacion, "carpetas_de_accesos", lambda: [tmp_path / "menu", tmp_path / "escritorio"])
    monkeypatch.setattr(instalacion, "anotar_desinstalacion", lambda destino, version: apuntado.append((destino, version)))
    monkeypatch.setattr(instalacion, "borrar_desinstalacion", lambda: apuntado.clear())
    return {"tmp": tmp_path, "apuntado": apuntado, "destino": tmp_path / "local" / "Programs" / "CerenGEST"}


def test_instalar_deja_el_programa_los_accesos_y_la_entrada_de_windows(windows):
    tmp, destino = windows["tmp"], windows["destino"]
    assert instalacion.carpeta_por_defecto() == destino
    exe = instalacion.instalar(_paquete(tmp / "origen"), destino)
    assert exe == destino / "CerenGEST.exe" and exe.read_bytes().startswith(b"MZ")
    assert (destino / "_internal" / "base_library.zip").is_file()
    assert instalacion.es_instalacion(destino) and instalacion.version_instalada(destino) == "2026.11.1"
    for carpeta in ("menu", "escritorio"):
        assert instalacion.destino_de_acceso(tmp / carpeta / "CerenGEST.lnk") == exe
    assert windows["apuntado"] == [(destino, "2026.11.1")]
    assert not destino.with_name("CerenGEST.nuevo").exists() and not destino.with_name("CerenGEST.anterior").exists()


def test_actualizar_es_instalar_encima_y_no_toca_los_datos(windows):
    tmp, destino = windows["tmp"], windows["destino"]
    datos = tmp / "local" / "CerenGEST" / "datos"
    datos.mkdir(parents=True)
    (datos / "ceren.cgdb").write_bytes(b"base cifrada")
    instalacion.instalar(_paquete(tmp / "v1", "2026.11.1", {"_internal/solo_en_la_vieja.txt": "x"}), destino)
    instalacion.instalar(_paquete(tmp / "v2", "2026.12.1"), destino)
    assert instalacion.version_instalada(destino) == "2026.12.1"
    assert (destino / "CerenGEST.exe").read_bytes().endswith(b"2026.12.1")
    assert not (destino / "_internal" / "solo_en_la_vieja.txt").exists()        # no quedan restos de la anterior
    assert (datos / "ceren.cgdb").read_bytes() == b"base cifrada"
    assert windows["apuntado"][-1] == (destino, "2026.12.1")


def test_restos_de_una_instalacion_anterior_se_limpian(windows, monkeypatch):
    """Si el programa recién cerrado no soltó a tiempo algún archivo, su carpeta vieja queda al lado: no estorba
    y la quita la siguiente instalación."""
    tmp, destino = windows["tmp"], windows["destino"]
    instalacion.instalar(_paquete(tmp / "v1"), destino)
    monkeypatch.setattr(instalacion, "_borrar_esperando", lambda carpeta, espera: None)      # «no se dejó borrar»
    instalacion.instalar(_paquete(tmp / "v2", "2026.12.1"), destino)
    resto = destino.with_name("CerenGEST.anterior")
    assert resto.exists() and instalacion.version_instalada(destino) == "2026.12.1"
    monkeypatch.undo()
    monkeypatch.setattr(instalacion, "carpetas_de_accesos", lambda: [])
    monkeypatch.setattr(instalacion, "anotar_desinstalacion", lambda destino, version: None)
    instalacion.instalar(_paquete(tmp / "v3", "2027.1.1"), destino)
    assert not resto.exists() and instalacion.version_instalada(destino) == "2027.1.1"


def test_no_instala_en_una_carpeta_que_no_es_suya(windows):
    tmp = windows["tmp"]
    ajena = tmp / "Documentos"
    ajena.mkdir()
    (ajena / "contrato.docx").write_bytes(b"importante")
    with pytest.raises(ErrorInstalacion, match="no está vacía"):
        instalacion.instalar(_paquete(tmp / "origen"), ajena)
    assert [p.name for p in ajena.iterdir()] == ["contrato.docx"]
    with pytest.raises(ErrorInstalacion, match="ruta completa"):
        instalacion.instalar(_paquete(tmp / "origen"), "CerenGEST")
    vacia = tmp / "vacia"
    vacia.mkdir()
    assert instalacion.instalar(_paquete(tmp / "origen"), vacia, accesos=False, registro=False).is_file()
    assert not (tmp / "menu").exists() and windows["apuntado"] == []          # sin accesos ni entrada, si se pide


def test_si_el_instalador_esta_roto_lo_instalado_sigue_como_estaba(windows):
    tmp, destino = windows["tmp"], windows["destino"]
    instalacion.instalar(_paquete(tmp / "v1"), destino)
    roto = tmp / "roto.zip"
    roto.write_bytes(b"esto no es un zip")
    with pytest.raises(ErrorInstalacion, match="descomprimir"):
        instalacion.instalar(roto, destino)
    incompleto = tmp / "incompleto.zip"
    with zipfile.ZipFile(incompleto, "w") as z:
        z.writestr("leeme.txt", "sin programa")
    with pytest.raises(ErrorInstalacion, match="incompleto"):
        instalacion.instalar(incompleto, destino)
    assert instalacion.version_instalada(destino) == "2026.11.1"
    assert not destino.with_name("CerenGEST.nuevo").exists()


def test_si_cerengest_sigue_abierto_no_se_cambia_nada(windows, monkeypatch):
    tmp, destino = windows["tmp"], windows["destino"]
    instalacion.instalar(_paquete(tmp / "v1"), destino)

    def en_uso(origen, destino_, espera):
        raise PermissionError("en uso")

    monkeypatch.setattr(instalacion, "_mover_esperando", en_uso)
    with pytest.raises(ErrorInstalacion, match="sigue abierto"):
        instalacion.instalar(_paquete(tmp / "v2", "2026.12.1"), destino)
    assert instalacion.version_instalada(destino) == "2026.11.1"
    assert not destino.with_name("CerenGEST.nuevo").exists()


def test_quitar_el_programa_no_borra_los_datos_ni_accesos_ajenos(windows):
    tmp, destino = windows["tmp"], windows["destino"]
    datos = tmp / "local" / "CerenGEST" / "datos"
    datos.mkdir(parents=True)
    (datos / "ceren.cgdb").write_bytes(b"base cifrada")
    instalacion.instalar(_paquete(tmp / "v1"), destino)
    # El acceso del Escritorio lo ha cambiado la persona para que apunte a otro programa: no es nuestro.
    otro = tmp / "otro" / "CerenGEST.exe"
    otro.parent.mkdir()
    otro.write_bytes(b"MZ")
    instalacion.crear_acceso_directo(tmp / "escritorio" / "CerenGEST.lnk", otro)

    with pytest.raises(ErrorInstalacion, match="no es una instalación"):
        instalacion.desinstalar(tmp / "otro")
    instalacion.desinstalar(destino)
    assert not destino.exists() and windows["apuntado"] == []
    assert not (tmp / "menu" / "CerenGEST.lnk").exists() and (tmp / "escritorio" / "CerenGEST.lnk").exists()
    assert (datos / "ceren.cgdb").read_bytes() == b"base cifrada" and otro.exists()


@pytest.mark.lenta
def test_el_programa_instalado_se_quita_a_si_mismo_unos_segundos_despues(windows):
    """Un programa no puede borrar su carpeta mientras se ejecuta: se borra sola al poco de terminar."""
    import time

    tmp = windows["tmp"]
    destino = tmp / "con espacios" / "CerenGEST"
    instalacion.instalar(_paquete(tmp / "v1"), destino)
    instalacion.desinstalar(destino, ahora=False)
    assert destino.exists()                                   # todavía: el programa aún estaría cerrándose
    limite = time.monotonic() + 20
    while destino.exists() and time.monotonic() < limite:
        time.sleep(0.5)
    assert not destino.exists() and (tmp / "con espacios").exists()


def test_pide_al_cerengest_abierto_que_se_cierre(windows):
    """Lo conoce por su archivo de instancia; un archivo huérfano (nadie escucha) no estorba."""
    recibidas = []

    class Falso(BaseHTTPRequestHandler):
        def do_POST(self):
            recibidas.append((self.path, self.headers.get(instalacion.CABECERA_REENTRADA)))
            self.send_response(200)
            self.end_headers()

        def log_message(self, *a):
            pass

    servidor = HTTPServer(("127.0.0.1", 0), Falso)
    hilo = threading.Thread(target=servidor.serve_forever, daemon=True)
    hilo.start()
    try:
        carpeta = equipo.archivo().parent
        carpeta.mkdir(parents=True)
        (carpeta / "instancia-puerto-8765.json").write_text(json.dumps(
            {"puerto": servidor.server_address[1], "pid": 1, "clave_reentrada": "secreto"}), encoding="utf-8")
        (carpeta / "instancia-puerto-9999.json").write_text(json.dumps(
            {"puerto": 9, "pid": 2, "clave_reentrada": "x"}), encoding="utf-8")
        (carpeta / "instancia-rota.json").write_text("no es json", encoding="utf-8")
        assert instalacion.pedir_cierre() == 1
    finally:
        servidor.shutdown()
        servidor.server_close()
    assert recibidas == [("/entidades/apagar", "secreto")]


def test_la_cabecera_de_reentrada_es_la_de_la_web():
    from cerengest.web import sesion

    assert instalacion.CABECERA_REENTRADA == sesion.CABECERA_REENTRADA


def test_instalador_con_la_persona_delante(windows, monkeypatch):
    tmp, destino = windows["tmp"], windows["destino"]
    paquete = _paquete(tmp / "origen", cerengest.__version__)
    abiertos, dichos = [], []
    monkeypatch.setattr(instalacion.subprocess, "Popen", lambda orden, **kw: abiertos.append(orden))

    def cancela(texto, botones=0, icono=0):
        dichos.append(texto)
        return 2

    assert instalacion.principal_instalador(paquete, [], ventana=cancela) == 1
    assert not destino.exists() and "Se va a instalar" in dichos[0] and str(destino) in dichos[0]

    def acepta(texto, botones=0, icono=0):
        dichos.append(texto)
        return 6 if botones == 4 else 1

    assert instalacion.principal_instalador(paquete, [], ventana=acepta) == 0
    assert instalacion.version_instalada(destino) == cerengest.__version__
    assert "está instalado" in dichos[-1] and abiertos == [[str(destino / "CerenGEST.exe")]]

    # Encima de una más nueva avisa antes; encima de la misma o de una anterior, dice que actualiza.
    (destino / "version.txt").write_text("2099.1.1\n", encoding="utf-8")
    assert instalacion.principal_instalador(paquete, [], ventana=cancela) == 1
    assert "MÁS NUEVA" in dichos[-1] and instalacion.version_instalada(destino) == "2099.1.1"
    (destino / "version.txt").write_text("2026.10.4\n", encoding="utf-8")
    assert instalacion.principal_instalador(paquete, [], ventana=acepta) == 0
    assert any("actualizar CerenGEST de la versión 2026.10.4" in t for t in dichos) and "está actualizado" in dichos[-1]


def test_instalador_silencioso_en_otra_carpeta(windows):
    tmp = windows["tmp"]
    paquete = _paquete(tmp / "origen", cerengest.__version__)

    def ninguna(*a, **kw):
        raise AssertionError("en silencio no se pregunta nada")

    destino = tmp / "prueba" / "CerenGEST"
    assert instalacion.principal_instalador(paquete, ["--silencioso", "--sin-accesos", "--destino", str(destino)],
                                            ventana=ninguna) == 0
    assert instalacion.es_instalacion(destino) and windows["apuntado"] == [] and not (tmp / "menu").exists()
    roto = tmp / "roto.zip"
    roto.write_bytes(b"x")
    assert instalacion.principal_instalador(roto, ["--silencioso", "--destino", str(destino)], ventana=ninguna) == 1


def test_desinstalar_solo_vale_para_el_programa_instalado(capsys):
    assert instalacion.desinstalar_preguntando() == 2          # las pruebas corren sobre el código
    assert "instalado" in capsys.readouterr().out


# --- Comprobación de las piezas (`CerenGEST.exe --comprobar`) ---

def test_comprobacion_de_las_piezas_en_orden(tmp_path, monkeypatch):
    monkeypatch.setenv("CERENGEST_EQUIPO", str(tmp_path / "equipo.json"))
    resultados = comprobacion.comprobar()
    assert [r.pieza for r in resultados if not r.bien] == []
    assert len(resultados) == len(comprobacion.PIEZAS) >= 12
    texto = comprobacion.informe(resultados)
    assert f"CerenGEST {cerengest.__version__}" in texto and "Todo en orden." in texto and "datos:" in texto


def test_una_pieza_que_falla_no_impide_probar_las_demas(tmp_path, monkeypatch):
    monkeypatch.setenv("CERENGEST_EQUIPO", str(tmp_path / "equipo.json"))

    def falta(carpeta):
        raise ImportError("DLL load failed")

    piezas = [("Lector de QR", falta), ("Hojas de cálculo", comprobacion._hojas_de_calculo)]
    resultados = comprobacion.comprobar(piezas=piezas)
    assert [(r.pieza, r.bien) for r in resultados] == [("Lector de QR", False), ("Hojas de cálculo", True)]
    assert "ImportError" in resultados[0].detalle
    assert "[FALLA] Lector de QR" in comprobacion.informe(resultados) and "1 pieza(s) fallan" in comprobacion.informe(resultados)

    monkeypatch.setattr(comprobacion, "PIEZAS", piezas)
    dicho = []
    assert comprobacion.principal(None, decir=dicho.append) == 1 and "[FALLA]" in dicho[0]
    assert comprobacion.principal(str(tmp_path / "informe.txt"), decir=dicho.append) == 1
    assert "[bien] Hojas de cálculo" in (tmp_path / "informe.txt").read_text(encoding="utf-8") and len(dicho) == 1


# --- Arranque sin consola ---

def test_arranque_comprobar_y_errores_sin_consola(tmp_path, monkeypatch):
    from cerengest.web import __main__ as arranque

    monkeypatch.setenv("CERENGEST_EQUIPO", str(tmp_path / "equipo.json"))
    monkeypatch.setenv("CERENGEST_REGISTRO", str(tmp_path / "registro.log"))
    monkeypatch.setattr(comprobacion, "PIEZAS", [("Hojas de cálculo", comprobacion._hojas_de_calculo)])
    assert arranque.main(["--comprobar", str(tmp_path / "informe.txt")]) == 0
    assert "Todo en orden." in (tmp_path / "informe.txt").read_text(encoding="utf-8")

    # Instalado no hay consola: un fallo al arrancar se enseña en una ventana y queda en el registro, sin datos.
    dicho = []
    monkeypatch.setattr(arranque, "sin_consola", lambda: True)
    monkeypatch.setattr(arranque, "decir", lambda texto, error=False: dicho.append((texto, error)))

    def falla(args):
        raise RuntimeError(f"clave secreta {1000 + 234}")      # el mensaje puede llevar datos: no se anota

    monkeypatch.setattr(arranque, "_arrancar", falla)
    assert arranque.main(["--sin-navegador"]) == 1
    assert "no ha podido arrancar" in dicho[0][0] and dicho[0][1] is True and "1234" not in dicho[0][0]
    registro = (tmp_path / "registro.log").read_text(encoding="utf-8")
    assert "RuntimeError" in registro and "1234" not in registro

    def puerto_ocupado(args):
        error = OSError("ocupado")
        error.winerror = 10048
        raise error

    monkeypatch.setattr(arranque, "_arrancar", puerto_ocupado)
    assert arranque.main(["--puerto", "8765"]) == 1 and "puerto 8765" in dicho[-1][0]

    # Con consola (desarrollo) el error sale tal cual, como siempre.
    monkeypatch.setattr(arranque, "sin_consola", lambda: False)
    monkeypatch.setattr(arranque, "_arrancar", falla)
    with pytest.raises(RuntimeError):
        arranque.main([])
    # El programa instalado nunca deja salir la traza (Windows la enseñaría en una ventana que no dice nada a
    # nadie), tampoco si lo arranca otro programa que sí recoge lo que imprime.
    monkeypatch.setattr(arranque.sys, "frozen", True, raising=False)
    dicho.clear()
    assert arranque.main([]) == 1 and "no ha podido arrancar" in dicho[0][0]
