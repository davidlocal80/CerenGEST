"""Comprobación de la instalación (P16): `CerenGEST.exe --comprobar [ARCHIVO] [--con-word]`.

Prueba, una a una, las piezas que el programa necesita en este equipo, sobre todo las que traen parte nativa
(base cifrada, lector de PDF, lector de QR, almacén de claves de Windows, Word): son las que pueden faltar o
fallar en un programa empaquetado. Trabaja en una carpeta temporal que borra al acabar; no toca los datos ni las
carpetas de este equipo. Lo único que escribe fuera es una clave de prueba en el almacén de Windows, con un
nombre único, que borra a continuación.
"""

from __future__ import annotations

import secrets
import tempfile
from dataclasses import dataclass
from pathlib import Path

TEXTO_QR = "https://ejemplo.invalid/comprobacion?n=12345"


@dataclass(frozen=True)
class Resultado:
    pieza: str
    bien: bool
    detalle: str


def _base_cifrada(carpeta: Path) -> str:
    import sqlcipher3

    ruta = carpeta / "prueba.db"
    clave = secrets.token_hex(32)
    con = sqlcipher3.connect(str(ruta))
    con.execute(f"PRAGMA key = \"x'{clave}'\"")
    con.execute("CREATE TABLE t (n INTEGER)")
    con.execute("INSERT INTO t VALUES (42)")
    version = con.execute("PRAGMA cipher_version").fetchone()[0]
    con.commit()
    con.close()
    if b"SQLite format 3" in ruta.read_bytes()[:32]:
        raise RuntimeError("la base no ha quedado cifrada")
    con = sqlcipher3.connect(str(ruta))
    con.execute(f"PRAGMA key = \"x'{clave}'\"")
    valor = con.execute("SELECT n FROM t").fetchone()[0]
    con.close()
    if valor != 42:
        raise RuntimeError("lo guardado no se lee igual")
    return f"SQLCipher {version}"


def _almacen_de_claves(carpeta: Path) -> str:
    import keyring

    from .claves import SERVICIO

    almacen = keyring.get_keyring()
    nombre = f"comprobacion:{secrets.token_hex(6)}"
    valor = secrets.token_hex(16)
    keyring.set_password(SERVICIO, nombre, valor)
    try:
        if keyring.get_password(SERVICIO, nombre) != valor:
            raise RuntimeError("la clave guardada no se lee igual")
    finally:
        keyring.delete_password(SERVICIO, nombre)
    if keyring.get_password(SERVICIO, nombre) is not None:
        raise RuntimeError("la clave de prueba no se ha borrado")
    return type(almacen).__name__


def _cifrado(carpeta: Path) -> str:
    import cryptography
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    clave, nonce = AESGCM.generate_key(256), secrets.token_bytes(12)
    if AESGCM(clave).decrypt(nonce, AESGCM(clave).encrypt(nonce, b"diario", None), None) != b"diario":
        raise RuntimeError("lo cifrado no se descifra igual")
    privada = Ed25519PrivateKey.generate()
    privada.public_key().verify(privada.sign(b"linea"), b"linea")
    return f"cryptography {cryptography.__version__}"


def _qr_en_pdf(carpeta: Path) -> str:
    """La cadena del lector de recibidos: un QR dentro de un PDF, pasado a imagen y leído."""
    import pypdfium2 as pdfium
    import zxingcpp
    from PIL import Image

    codigo = zxingcpp.create_barcode(TEXTO_QR, zxingcpp.BarcodeFormat.QRCode).to_image(scale=6, add_quiet_zones=True)
    vista = memoryview(codigo)
    imagen = Image.frombuffer("L", (vista.shape[1], vista.shape[0]), vista.tobytes(), "raw", "L", 0, 1)
    pdf = carpeta / "qr.pdf"
    imagen.convert("RGB").save(pdf)
    documento = pdfium.PdfDocument(str(pdf))
    try:
        pagina = documento[0].render(scale=3).to_pil()
    finally:
        documento.close()
    leidos = [c.text for c in zxingcpp.read_barcodes(pagina.convert("RGB"))]
    if leidos != [TEXTO_QR]:
        raise RuntimeError("el QR del PDF no se ha leído")
    return f"pypdfium2 y zxing-cpp {zxingcpp.__version__}" if hasattr(zxingcpp, "__version__") else "pypdfium2 y zxing-cpp"


def _texto_de_pdf(carpeta: Path) -> str:
    import pypdf

    pdf = carpeta / "qr.pdf"
    if not pdf.exists():
        raise RuntimeError("no hay PDF de prueba (ha fallado la pieza anterior)")
    paginas = len(pypdf.PdfReader(str(pdf)).pages)
    if paginas != 1:
        raise RuntimeError("el PDF de prueba no se lee bien")
    return f"pypdf {pypdf.__version__}"


def _plantilla_word(carpeta: Path) -> str:
    """Rellenar una plantilla Word (sin abrir Word)."""
    import docx
    from docxtpl import DocxTemplate

    plantilla = carpeta / "plantilla.docx"
    documento = docx.Document()
    documento.add_paragraph("Presupuesto para {{ cliente }}")
    documento.save(str(plantilla))
    relleno = DocxTemplate(str(plantilla))
    relleno.render({"cliente": "Cliente de Prueba"})
    relleno.save(str(carpeta / "relleno.docx"))
    texto = " ".join(p.text for p in docx.Document(str(carpeta / "relleno.docx")).paragraphs)
    if "Cliente de Prueba" not in texto:
        raise RuntimeError("la plantilla no se ha rellenado")
    return "docxtpl y python-docx"


def _word_a_pdf(carpeta: Path) -> str:
    """Guardar en PDF con el Word de este equipo (lo abre en segundo plano y lo cierra)."""
    import pypdf

    from . import documentos

    origen = carpeta / "relleno.docx"
    if not origen.exists():
        raise RuntimeError("no hay documento de prueba (ha fallado la pieza anterior)")
    pdf = documentos.a_pdf(origen, carpeta / "relleno.pdf")
    texto = pypdf.PdfReader(str(pdf)).pages[0].extract_text()
    if "Cliente de Prueba" not in texto:
        raise RuntimeError("el PDF que ha hecho Word no trae el texto")
    return "Word ha hecho el PDF"


def _com_de_windows(carpeta: Path) -> str:
    import pythoncom
    import win32com.client  # noqa: F401
    import win32timezone  # noqa: F401

    pythoncom.CoInitialize()
    pythoncom.CoUninitialize()
    return "pywin32"


def _hojas_de_calculo(carpeta: Path) -> str:
    import openpyxl

    libro = openpyxl.Workbook()
    libro.active.append(["Concepto", 12.5])
    libro.save(str(carpeta / "libro.xlsx"))
    if openpyxl.load_workbook(str(carpeta / "libro.xlsx")).active["B1"].value != 12.5:
        raise RuntimeError("el Excel guardado no se lee igual")
    return f"openpyxl {openpyxl.__version__}"


def _xml(carpeta: Path) -> str:
    import defusedxml.ElementTree as seguro
    from lxml import etree

    from .remesas import ESQUEMAS

    esquemas = sorted(ESQUEMAS.glob("*.xsd"))
    if not esquemas:
        raise RuntimeError(f"faltan los esquemas SEPA en {ESQUEMAS}")
    for ruta in esquemas:
        etree.XMLSchema(etree.parse(str(ruta)))
    if seguro.fromstring("<a><b>1</b></a>").find("b").text != "1":
        raise RuntimeError("no se lee un XML sencillo")
    return f"lxml {etree.__version__}, {len(esquemas)} esquemas SEPA"


def _archivos_del_programa(carpeta: Path) -> str:
    from . import cajetin, costes, equipo, facturae, impresos, pem, plan_cuentas
    from .modelos import comun

    web = Path(__file__).parent / "web"
    necesarios = [web / "templates" / "base.html", web / "templates" / "inicio.html", web / "static" / "estilo.css",
                  web / "static" / "formularios.js", web / "static" / "panel.css", costes.ARCHIVO, pem.CSV_CATASTRO, plan_cuentas.CSV_PGC,
                  impresos.REFERENCIAS, cajetin.RUTINA, Path(comun.__file__).parent.parent / "disenos" / "aeat_390.json",
                  facturae.ESQUEMAS / "Facturaev3_2_2.xsd", facturae.ESQUEMAS / "xmldsig-core-schema.xsd",
                  # P23: el formato oficial del registro de cada factura expedida
                  Path(__file__).parent / "registros_aeat" / "esquemas" / "SuministroInformacion.xsd"]
    if not equipo.en_desarrollo():
        necesarios.append(equipo.RAIZ / "extension_chrome" / "manifest.json")
    faltan = [str(r) for r in necesarios if not r.exists()]
    if faltan:
        raise RuntimeError("faltan archivos del programa: " + "; ".join(faltan))
    return f"{len(necesarios)} archivos de referencia en su sitio"


def _pantallas(carpeta: Path) -> str:
    """Que la web arranca y pinta: la pantalla de entidades, sin abrir ninguna."""
    from werkzeug.test import Client

    from .web.lanzador import Lanzador

    lanzador = Lanzador({"datos": carpeta / "datos", "copias": carpeta / "copias", "copias2": None},
                        avisar=lambda _texto: None)
    cliente = Client(lanzador)
    cabeceras = {"Host": "127.0.0.1"}
    if cliente.get(f"/entrar?c={lanzador.codigo_entrada()}", headers=cabeceras).status_code != 302:
        raise RuntimeError("no se puede entrar")
    respuesta = cliente.get("/entidades", headers=cabeceras)
    if respuesta.status_code != 200 or "Crear una entidad nueva" not in respuesta.get_data(as_text=True):
        raise RuntimeError("la pantalla de entidades no se pinta")
    if cliente.get("/static/estilo.css", headers=cabeceras).status_code != 200:
        raise RuntimeError("no se sirven los archivos de estilo")
    import waitress  # noqa: F401

    return "Flask y waitress"


def _lector_con_claude(carpeta: Path) -> str:
    import anthropic

    return f"anthropic {anthropic.__version__} (no se ha enviado nada)"


PIEZAS = [
    ("Base de datos cifrada", _base_cifrada),
    ("Almacén de claves de Windows", _almacen_de_claves),
    ("Cifrado y firma de los diarios", _cifrado),
    ("Leer un QR dentro de un PDF", _qr_en_pdf),
    ("Leer el texto de un PDF", _texto_de_pdf),
    ("Rellenar una plantilla Word", _plantilla_word),
    ("Conexión con Word y Outlook", _com_de_windows),
    ("Hojas de cálculo", _hojas_de_calculo),
    ("XML y esquemas SEPA", _xml),
    ("Archivos del programa", _archivos_del_programa),
    ("Pantallas", _pantallas),
    ("Lector con Claude", _lector_con_claude),
]
PIEZA_WORD = ("Guardar en PDF con Word", _word_a_pdf)


def comprobar(*, con_word: bool = False, piezas=None) -> list[Resultado]:
    """Prueba cada pieza por separado: el fallo de una no impide probar las demás."""
    piezas = list(piezas if piezas is not None else PIEZAS)
    if con_word:
        piezas.insert(next((i + 1 for i, (n, _) in enumerate(piezas) if n == "Rellenar una plantilla Word"),
                           len(piezas)), PIEZA_WORD)
    resultados = []
    with tempfile.TemporaryDirectory(prefix="cerengest-comprobacion-", ignore_cleanup_errors=True) as temporal:
        carpeta = Path(temporal)
        for nombre, funcion in piezas:
            try:
                resultados.append(Resultado(nombre, True, funcion(carpeta)))
            except BaseException as exc:     # también ImportError de una pieza nativa que falte
                if isinstance(exc, KeyboardInterrupt):
                    raise
                resultados.append(Resultado(nombre, False, f"{type(exc).__name__}: {exc}"))
    return resultados


def informe(resultados: list[Resultado]) -> str:
    import platform
    import sys

    from . import equipo, version

    d = version.descripcion()
    rutas = equipo.leer()
    fallos = sum(not r.bien for r in resultados)
    lineas = [f"CerenGEST {d['programa']} · esquema M{d['esquema']} · "
              f"{'instalado' if d['instalado'] else 'en desarrollo'} en {d['carpeta']}",
              f"Windows {platform.release()} ({platform.version()}) · Python {sys.version.split()[0]}", ""]
    lineas += [f"[{'bien' if r.bien else 'FALLA'}] {r.pieza}: {r.detalle}" for r in resultados]
    lineas += ["", "Carpetas de este equipo:"]
    lineas += [f"  {clave}: {ruta if ruta else '(ninguna)'}" for clave, ruta in rutas.items()]
    lineas += ["", "Todo en orden." if not fallos else f"{fallos} pieza(s) fallan: CerenGEST no funcionará bien "
               "en este equipo hasta arreglarlo."]
    return "\n".join(lineas)


def principal(archivo: str | None, *, con_word: bool = False, decir=print) -> int:
    resultados = comprobar(con_word=con_word)
    texto = informe(resultados)
    if archivo:
        Path(archivo).write_text(texto + "\n", encoding="utf-8")
    else:
        decir(texto)
    return 0 if all(r.bien for r in resultados) else 1
