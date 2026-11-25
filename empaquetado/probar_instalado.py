r"""Prueba de punta a punta de un CerenGEST instalado (P16):

    .venv\Scripts\python.exe empaquetado\probar_instalado.py --programa <carpeta con CerenGEST.exe> --trabajo <carpeta vacía>

Arranca el programa instalado con su configuración y sus carpetas dentro de `--trabajo` (no toca las de este
equipo) y hace lo que pide la fase: comprobar las piezas, abrir, crear una entidad, generar un PDF con Word,
leer un QR y cerrar. La entidad de prueba lleva un identificador único y sus claves se borran del almacén de
Windows al acabar. No imprime el contenido de ninguna pantalla (la de la entidad nueva enseña su clave de
recuperación).
"""

from __future__ import annotations

import argparse
import http.cookiejar
import json
import os
import re
import secrets
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

QR = ("https://prewww2.aeat.es/wlpl/TIKE-CONT/ValidarQR?nif=89890001K&numserie=12345678%26G33"
      "&fecha=01-09-2024&importe=241.4")
CABECERA = "X-CerenGEST-Reentrada"


class Fallo(Exception):
    pass


def paso(texto: str) -> None:
    print(f"  bien · {texto}", flush=True)


def _pdf_con_qr(ruta: Path) -> None:
    import zxingcpp
    from PIL import Image

    codigo = zxingcpp.create_barcode(QR, zxingcpp.BarcodeFormat.QRCode).to_image(scale=6, add_quiet_zones=True)
    vista = memoryview(codigo)
    Image.frombuffer("L", (vista.shape[1], vista.shape[0]), vista.tobytes(), "raw", "L", 0, 1).convert("RGB").save(ruta)


class Navegador:
    def __init__(self, puerto: int):
        self.base = f"http://127.0.0.1:{puerto}"
        self.abridor = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
        self.token = ""

    def _abrir(self, peticion) -> tuple[str, str]:
        try:
            with self.abridor.open(peticion, timeout=180) as r:
                html, url = r.read().decode("utf-8", "replace"), r.geturl()
        except urllib.error.HTTPError as exc:
            raise Fallo(f"{peticion.get_method()} {peticion.full_url.split('?')[0]} → {exc.code}") from exc
        m = re.search(r'name="_token" value="([^"]+)"', html)
        if m:
            self.token = m.group(1)
        return html, url

    def ver(self, ruta: str) -> tuple[str, str]:
        return self._abrir(urllib.request.Request(self.base + ruta))

    def enviar(self, ruta: str, datos: dict) -> tuple[str, str]:
        cuerpo = urllib.parse.urlencode({"_token": self.token, **datos}).encode()
        return self._abrir(urllib.request.Request(self.base + ruta, data=cuerpo, method="POST",
                                                  headers={"Origin": self.base}))

    def subir(self, ruta: str, datos: dict, campo: str, nombre: str, contenido: bytes) -> tuple[str, str]:
        limite = "----cerengest" + secrets.token_hex(8)
        partes = []
        for k, v in {"_token": self.token, **datos}.items():
            partes.append(f'--{limite}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode())
        partes.append(f'--{limite}\r\nContent-Disposition: form-data; name="{campo}"; filename="{nombre}"\r\n'
                      f"Content-Type: application/pdf\r\n\r\n".encode() + contenido + b"\r\n")
        partes.append(f"--{limite}--\r\n".encode())
        return self._abrir(urllib.request.Request(
            self.base + ruta, data=b"".join(partes), method="POST",
            headers={"Content-Type": f"multipart/form-data; boundary={limite}", "Origin": self.base}))


def _borrar_claves(id_entidad: str) -> int:
    """Quita del almacén de Windows todo lo que la entidad de prueba haya guardado."""
    import keyring
    import win32cred

    borradas = 0
    for credencial in win32cred.CredEnumerate(None, 0):
        usuario = credencial.get("UserName") or ""
        if "CerenGEST" in credencial.get("TargetName", "") and id_entidad in usuario:
            try:
                keyring.delete_password("CerenGEST", usuario)
                borradas += 1
            except Exception:
                pass
    return borradas


def puente_de_claude(exe: Path, entorno: dict | None = None) -> None:
    """P22: `CerenGEST.exe --claude` habla por su entrada y su salida estándar, aunque el programa no tenga consola.
    Solo el saludo y la lista de herramientas: no hace falta CerenGEST abierto ni se toca el almacén de claves."""
    mensajes = [{"jsonrpc": "2.0", "id": 1, "method": "initialize",
                 "params": {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "prueba"}}},
                {"jsonrpc": "2.0", "method": "notifications/initialized"},
                {"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}}]
    r = subprocess.run([str(exe), "--claude"], env=entorno, capture_output=True, timeout=120,
                       input=b"".join(json.dumps(m).encode("utf-8") + b"\n" for m in mensajes))
    lineas = [x for x in r.stdout.split(b"\n") if x.strip()]
    if r.returncode != 0 or len(lineas) != 2:
        raise Fallo(f"El puente para Claude no contesta (código {r.returncode}, {len(lineas)} líneas): "
                    f"{r.stdout[:300]!r} {r.stderr[:300]!r}")
    saludo, lista = (json.loads(x.decode("utf-8")) for x in lineas)
    herramientas = [h["name"] for h in lista["result"]["tools"]]
    if saludo["result"]["serverInfo"]["name"] != "cerengest" or "expedientes_abiertos" not in herramientas:
        raise Fallo(f"El puente para Claude contesta otra cosa: {saludo} {herramientas}")
    paso(f"puente para Claude (--claude): saluda y enseña {len(herramientas)} herramientas")


def probar(programa: Path, trabajo: Path, puerto: int, con_word: bool) -> None:
    exe = programa / "CerenGEST.exe"
    if not exe.is_file():
        raise Fallo(f"No está {exe}")
    trabajo.mkdir(parents=True, exist_ok=True)
    if any(trabajo.iterdir()):
        raise Fallo(f"{trabajo} no está vacía: usa una carpeta nueva.")
    config = trabajo / "config"
    config.mkdir()
    carpetas = {c: str(trabajo / "carpetas" / c) for c in ("datos", "sincronizacion", "recibidos", "expedientes",
                                                             "plantillas", "copias", "exportaciones", "personal")}
    (config / "equipo.json").write_text(json.dumps({"rutas": carpetas}), encoding="utf-8")
    entorno = {**os.environ, "CERENGEST_EQUIPO": str(config / "equipo.json"),
               "CERENGEST_REGISTRO": str(config / "registro.log")}
    id_entidad = "instalador" + secrets.token_hex(4)

    informe = trabajo / "comprobacion.txt"
    orden = [str(exe), "--comprobar", str(informe)] + (["--con-word"] if con_word else [])
    codigo = subprocess.run(orden, env=entorno, timeout=600).returncode
    texto = informe.read_text(encoding="utf-8") if informe.exists() else "(sin informe)"
    if codigo != 0:
        raise Fallo("La comprobación de piezas falla:\n" + texto)
    paso(f"comprobación de las {texto.count('[bien]')} piezas" + (" (con Word)" if con_word else ""))
    puente_de_claude(exe, entorno)

    proceso = subprocess.Popen([str(exe), "--sin-navegador", "--puerto", str(puerto)], env=entorno)
    instancia = config / f"instancia-puerto-{puerto}.json"
    try:
        limite = time.monotonic() + 90
        while not instancia.exists():
            if proceso.poll() is not None:
                raise Fallo(f"El programa ha terminado al arrancar (código {proceso.returncode}).")
            if time.monotonic() > limite:
                raise Fallo("El programa no ha arrancado en 90 segundos.")
            time.sleep(0.5)
        datos = json.loads(instancia.read_text(encoding="utf-8"))
        nav = Navegador(puerto)
        peticion = urllib.request.Request(nav.base + "/entrar/nuevo", data=b"", method="POST",
                                          headers={CABECERA: datos["clave_reentrada"]})
        for _ in range(40):                      # el archivo de instancia se escribe justo antes de escuchar
            try:
                with urllib.request.urlopen(peticion, timeout=10) as r:
                    entrada = json.loads(r.read())["codigo"]
                break
            except urllib.error.URLError:
                time.sleep(0.5)
        else:
            raise Fallo("El programa no responde en su puerto.")
        html, _ = nav.ver(f"/entrar?c={entrada}")
        if "Crear una entidad" not in html or "Unirme a una entidad" not in html:
            raise Fallo("No sale la pantalla de entidades.")
        paso("arranca sin consola y abre la pantalla de entidades")

        # P24: la entidad nace con su administrador (usuario y contraseña) y se marca de prueba; después se
        # enseña la clave de recuperación y no se sigue hasta decir que está guardada. La contraseña es de un
        # solo uso y no se guarda en ningún sitio.
        nav.ver("/entidades?paso=crear")
        contrasena = secrets.token_urlsafe(18)
        html, url = nav.enviar("/entidades/crear", {
            "id": id_entidad, "nombre": "Prueba del instalador", "tipo": "comunidad_bienes", "prueba": "1",
            "nombre_usuario": "Administrador de prueba", "usuario": "admin",
            "contrasena": contrasena, "repetida": contrasena})
        if ("Clave de recuperación" not in html
                or not (Path(carpetas["datos"]) / f"{id_entidad}.cgdb").exists()):
            raise Fallo("No se ha creado la entidad.")
        html, _ = nav.enviar("/clave-de-recuperacion", {})
        if "Prueba del instalador" not in html:
            raise Fallo("Tras guardar la clave de recuperación no se entra en la entidad.")
        paso("crea una entidad con su administrador (base cifrada y claves en el almacén de Windows)")

        html, _ = nav.ver("/este-equipo")
        if "instalado en" not in html or str(programa) not in html:
            raise Fallo("«Este equipo» no dice que el programa está instalado.")
        paso("«Este equipo» enseña la versión y que está instalado")

        html, _ = nav.ver("/expedientes")
        html, url = nav.enviar("/expedientes/nuevo", {
            "codigo": "E26_900", "titulo": "Vivienda de prueba", "cliente_nuevo": "1",
            "nuevo_nombre": "Cliente de Prueba", "nuevo_nif": "12345678Z"})
        m = re.search(r"/expedientes/([0-9a-f-]{20,})", url)
        if not m:
            raise Fallo("No se ha creado el expediente.")
        id_expediente = m.group(1)
        html, _ = nav.enviar(f"/expedientes/{id_expediente}/documento", {"plantilla": "hoja_encargo.docx",
                                                                        **({"pdf": "1"} if con_word else {})})
        hechos = sorted(p.name for p in Path(carpetas["expedientes"]).rglob("*") if p.suffix in (".docx", ".pdf"))
        if not any(n.endswith(".docx") for n in hechos) or (con_word and not any(n.endswith(".pdf") for n in hechos)):
            raise Fallo(f"No se ha generado el documento ({hechos}).")
        paso("genera la hoja de encargo" + (" y su PDF con Word" if con_word else " (sin PDF: no se ha pedido Word)"))

        pdf = trabajo / "factura_qr.pdf"
        _pdf_con_qr(pdf)
        nav.ver("/recibidos")
        html, _ = nav.subir("/recibidos/subir", {"tipo": "factura"}, "archivos", "factura_qr.pdf", pdf.read_bytes())
        m = re.search(r'href="(/recibidos/[0-9a-f-]{20,})"', html)
        if not m:
            raise Fallo("El PDF no ha entrado en la bandeja de recibidos.")
        html, _ = nav.ver(m.group(1))
        if "QR de VERI*FACTU" not in html or "89890001K" not in html:
            raise Fallo("No se ha leído el QR de la factura.")
        paso("lee el QR de una factura en PDF")

        cierre = urllib.request.Request(nav.base + "/entidades/apagar", data=b"", method="POST",
                                        headers={CABECERA: datos["clave_reentrada"]})
        with urllib.request.urlopen(cierre, timeout=120) as r:
            if "CerenGEST está cerrado" not in r.read().decode("utf-8", "replace"):
                raise Fallo("«Cerrar CerenGEST» no responde lo esperado.")
        proceso.wait(timeout=60)
        if instancia.exists():
            raise Fallo("Al cerrar no se ha borrado el archivo de instancia.")
        paso(f"«Cerrar CerenGEST» para el programa (código de salida {proceso.returncode})")
    finally:
        if proceso.poll() is None:
            proceso.kill()
        print(f"  claves de prueba borradas del almacén de Windows: {_borrar_claves(id_entidad)}", flush=True)


def main() -> int:
    p = argparse.ArgumentParser(description="Prueba de punta a punta de un CerenGEST instalado")
    p.add_argument("--programa", required=True, help="carpeta donde está CerenGEST.exe")
    p.add_argument("--trabajo", required=True, help="carpeta vacía para la configuración y los datos de la prueba")
    p.add_argument("--puerto", type=int, default=8791)
    p.add_argument("--sin-word", action="store_true", help="no probar el PDF con Word")
    args = p.parse_args()
    try:
        probar(Path(args.programa).resolve(), Path(args.trabajo).resolve(), args.puerto, not args.sin_word)
    except Fallo as exc:
        print(f"FALLA: {exc}")
        return 1
    print("Todo en orden.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
