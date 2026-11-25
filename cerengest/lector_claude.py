"""Lectura de facturas y tickets con Claude (último recurso, cuando el lector local no basta).

El lector local (XML, QR y texto del PDF) va primero y no saca nada del ordenador. Una foto
de un ticket sin QR o un PDF escaneado no se pueden leer así: entonces se puede pedir a Claude.

Dos formas, intercambiables, que se eligen en «Este equipo»:
  · «claude_code»: Claude Code instalado en este equipo (usa la suscripción del socio; sin coste
    añadido). Se lanza «claude -p» sin conversación y con solo la herramienta de leer archivos.
  · «api»: la API de Anthropic con una clave guardada en el almacén de credenciales de Windows,
    nunca en la base ni en archivos. Tiene un tope de gasto al mes.

El documento sale del ordenador, así que solo se lee con Claude cuando un socio lo pide en
ese documento («Leer con Claude»), nunca de forma automática. Lo leído es una propuesta que
se revisa siempre antes de apuntar el gasto, igual que la del lector local.
"""

from __future__ import annotations

import base64
import json
import os
import shutil
import subprocess
import tempfile
from datetime import date
from decimal import Decimal
from pathlib import Path

from . import equipo
from .bd import ahora, nuevo_id, transaccion
from .terceros import DatoInvalido

SERVICIO_CLAVE = "CerenGEST"          # almacén de credenciales de Windows
USUARIO_CLAVE = "anthropic_api_key"
MODELO = "claude-opus-5-5"
# Precio de la API (dólares por millón de tokens) para calcular el gasto y aplicar el tope.
PRECIO_ENTRADA = Decimal("4")
PRECIO_SALIDA = Decimal("20")
TOPE_DEFECTO = 5                      # euros al mes
FORMAS = {"ninguno": "No usar Claude", "claude_code": "Claude Code instalado en este equipo",
          "api": "API de Anthropic (clave propia, con tope mensual)"}
TIPOS_MEDIO = {".pdf": "application/pdf", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png",
               ".webp": "image/webp", ".gif": "image/gif"}

# P26: qué hacer si no se encuentra Claude Code. El de la aplicación de escritorio de Claude no se busca: está en una
# carpeta que cambia con cada versión y no está claro que funcione fuera de la aplicación.
ORDEN_INSTALAR = "irm https://claude.ai/install.ps1 | iex"     # documentación oficial de Claude Code, en PowerShell
SALIDAS_SIN_CLAUDE = (
    f"Instálalo aparte con la orden de la documentación oficial (en PowerShell: {ORDEN_INSTALAR}) y abre una vez "
    "una terminal con «claude» para iniciar sesión con tu cuenta.",
    "O escribe aquí la ruta de claude.exe, si lo tienes instalado en otra carpeta.",
    "O elige «API de Anthropic» y guarda su clave (con tope de gasto al mes).",
)
SIN_CLAUDE = ("No se encuentra Claude Code en este equipo (el que va dentro de la aplicación de escritorio de Claude "
              "no sirve: cambia de carpeta con cada versión). " + " ".join(SALIDAS_SIN_CLAUDE))

CAMPOS = {
    "nif": "NIF del emisor (el proveedor), sin espacios ni guiones. Nunca el del cliente/destinatario",
    "nombre": "nombre o razón social del emisor",
    "numero": "número de la factura o del ticket",
    "fecha": "fecha de expedición en formato AAAA-MM-DD",
    "total": "total a pagar con coma decimal, p. ej. 121,00",
    "iva_pct": "tipo de IVA principal (21, 10, 4, 0)",
    "lineas": "bases por tipo de IVA como «base:tipo» separadas por «;», p. ej. «100,00:21;20,00:10»; vacío si no se ve",
    "ret_pct": "porcentaje de retención de IRPF (0 si no hay)",
    "concepto": "concepto breve de lo comprado o del servicio (máximo 80 caracteres)",
    "destinatario_nif": "NIF del destinatario si figura; vacío si es un ticket sin destinatario",
    "dudas": "lo que no se lee bien o no está claro; vacío si nada",
}
ESQUEMA = {"type": "object", "properties": {k: {"type": "string"} for k in CAMPOS},
           "required": list(CAMPOS), "additionalProperties": False}


def _instrucciones(nombre_archivo: str | None = None) -> str:
    origen = f"el archivo «{nombre_archivo}» de la carpeta actual" if nombre_archivo else "el documento adjunto"
    campos = "\n".join(f"- {k}: {v}" for k, v in CAMPOS.items())
    return (f"Lee {origen}: es una factura o un ticket recibido por un estudio de arquitectura español. "
            "Extrae los datos tal como aparecen en el documento, sin inventar: si un dato no se ve, déjalo vacío "
            "y explícalo en «dudas».\n\n"
            f"Devuelve solo un objeto JSON con estas claves (todas texto):\n{campos}")


# --- Configuración de este equipo ---------------------------------------------------------------------

def config() -> dict:
    datos = equipo.leer_seccion("lector")
    forma = datos.get("forma") if datos.get("forma") in FORMAS else "ninguno"
    try:
        tope = int(datos.get("tope", TOPE_DEFECTO))
    except (TypeError, ValueError):
        tope = TOPE_DEFECTO
    return {"forma": forma, "claude": datos.get("claude", ""), "tope": tope}


def guardar_config(forma: str, ruta_claude: str = "", tope="", clave_api: str = "") -> dict:
    if forma not in FORMAS:
        raise DatoInvalido("Elige cómo leer con Claude.")
    try:
        tope = int(str(tope).strip() or TOPE_DEFECTO)
    except ValueError as exc:
        raise DatoInvalido("El tope mensual es un número de euros.") from exc
    if tope < 0:
        raise DatoInvalido("El tope mensual no puede ser negativo.")
    ruta_claude = ruta_claude.strip().strip('"')
    if forma == "claude_code" and not ejecutable_claude(ruta_claude):
        if ruta_claude:
            raise DatoInvalido(f"No se encuentra Claude Code en la ruta escrita ({ruta_claude}). " +
                               " ".join(SALIDAS_SIN_CLAUDE), campo="claude")
        raise DatoInvalido(SIN_CLAUDE, campo="claude")
    if clave_api.strip():
        guardar_clave(clave_api.strip())
    if forma == "api" and not hay_clave():
        raise DatoInvalido("Para usar la API hay que guardar antes la clave.")
    equipo.guardar_seccion("lector", {"forma": forma, "claude": ruta_claude, "tope": tope})
    return config()


def buscar_claude(ruta: str | None = None) -> dict | None:
    """Qué Claude Code se usará y de dónde sale: {"ruta", "donde"}, o None si no hay ninguno. Con una ruta escrita,
    solo esa. Si no, el del PATH, el instalado aparte (`~/.local/bin`) y el de npm, por ese orden."""
    if ruta:
        return {"ruta": ruta, "donde": "la ruta escrita"} if Path(ruta).is_file() else None
    encontrado = shutil.which("claude")
    if encontrado:
        return {"ruta": encontrado, "donde": "el PATH de Windows"}
    # Instalación habitual en Windows (fuera del PATH si no se ha reiniciado la sesión).
    for candidato, donde in ((Path.home() / ".local" / "bin" / "claude.exe", "la instalación aparte"),
                             (Path(os.environ.get("APPDATA", "")) / "npm" / "claude.cmd", "la instalación con npm")):
        if candidato.is_file():
            return {"ruta": str(candidato), "donde": donde}
    return None


def ejecutable_claude(ruta: str | None = None) -> str | None:
    encontrado = buscar_claude(ruta)
    return encontrado["ruta"] if encontrado else None


def guardar_clave(clave: str) -> None:
    import keyring
    keyring.set_password(SERVICIO_CLAVE, USUARIO_CLAVE, clave)


def borrar_clave() -> None:
    import keyring
    try:
        keyring.delete_password(SERVICIO_CLAVE, USUARIO_CLAVE)
    except keyring.errors.PasswordDeleteError:
        pass


def _clave() -> str | None:
    import keyring
    return keyring.get_password(SERVICIO_CLAVE, USUARIO_CLAVE)


def hay_clave() -> bool:
    return bool(_clave())


# --- Gasto ---------------------------------------------------------------------------------------------

def coste_microdolares(tokens_entrada: int, tokens_salida: int) -> int:
    return int(tokens_entrada * PRECIO_ENTRADA + tokens_salida * PRECIO_SALIDA)   # $/M tokens = µ$/token


def gasto_mes(con, hoy: date | None = None) -> Decimal:
    """Lo gastado este mes con la API, en dólares (Claude Code va con la suscripción: no cuenta)."""
    mes = (hoy or date.today()).isoformat()[:7]
    fila = con.execute("SELECT COALESCE(SUM(coste_micro), 0) FROM uso_lector WHERE forma = 'api'"
                       " AND substr(fecha, 1, 7) = ?", (mes,)).fetchone()
    return Decimal(fila[0]) / 1_000_000


def _anotar_uso(con, id_doc: str, forma: str, entrada: int, salida: int, coste_micro: int) -> None:
    with transaccion(con):
        con.execute("INSERT INTO uso_lector (id, fecha, documento_id, forma, tokens_entrada, tokens_salida, coste_micro)"
                    " VALUES (?, ?, ?, ?, ?, ?, ?)", (nuevo_id(), ahora(), id_doc, forma, entrada, salida, coste_micro))


# --- Lectura ----------------------------------------------------------------------------------------

def disponible() -> str | None:
    """Por qué no se puede leer con Claude en este equipo, o None si se puede."""
    c = config()
    if c["forma"] == "ninguno":
        return "Leer con Claude no está activado en este equipo (Este equipo → Lector con Claude)."
    if c["forma"] == "claude_code" and not ejecutable_claude(c["claude"]):
        return SIN_CLAUDE
    if c["forma"] == "api" and not hay_clave():
        return "Falta la clave de la API en este equipo."
    return None


def leer(con, ruta: Path, id_doc: str, nif_propio: str | None = None) -> dict:
    """Lee el documento con Claude y devuelve la lectura con las claves del lector local."""
    motivo = disponible()
    if motivo:
        raise DatoInvalido(motivo)
    if ruta.suffix.lower() not in TIPOS_MEDIO:
        raise DatoInvalido(f"Claude no lee archivos {ruta.suffix}: convierte el documento a PDF o JPG.")
    c = config()
    if c["forma"] == "api":
        if gasto_mes(con) >= c["tope"]:
            raise DatoInvalido(f"Alcanzado el tope de {c['tope']} € de este mes para leer con Claude.")
        datos, entrada, salida = _por_api(ruta)
        _anotar_uso(con, id_doc, "api", entrada, salida, coste_microdolares(entrada, salida))
    else:
        datos, coste = _por_claude_code(ruta, c["claude"])
        _anotar_uso(con, id_doc, "claude_code", 0, 0, coste)
    return interpretar(datos, nif_propio)


def _por_api(ruta: Path) -> tuple[dict, int, int]:
    import anthropic

    medio = TIPOS_MEDIO[ruta.suffix.lower()]
    bloque = {"type": "document" if medio == "application/pdf" else "image",
              "source": {"type": "base64", "media_type": medio,
                         "data": base64.standard_b64encode(ruta.read_bytes()).decode("ascii")}}
    cliente = anthropic.Anthropic(api_key=_clave())
    try:
        respuesta = cliente.messages.create(
            model=MODELO, max_tokens=4000, output_config={"effort": "low", "format": {"type": "json_schema",
                                                                                      "schema": ESQUEMA}},
            messages=[{"role": "user", "content": [bloque, {"type": "text", "text": _instrucciones()}]}])
    except anthropic.AuthenticationError as exc:
        raise DatoInvalido("La clave de la API no es válida.") from exc
    except anthropic.RateLimitError as exc:
        raise DatoInvalido("La API está ocupada: prueba dentro de un rato.") from exc
    except anthropic.APIStatusError as exc:
        raise DatoInvalido(f"La API ha devuelto un error ({exc.status_code}).") from exc
    except anthropic.APIConnectionError as exc:
        raise DatoInvalido("No hay conexión con la API de Anthropic.") from exc
    if respuesta.stop_reason == "refusal":
        raise DatoInvalido("Claude no ha querido leer este documento.")
    texto = next((b.text for b in respuesta.content if b.type == "text"), "")
    return _json(texto), respuesta.usage.input_tokens, respuesta.usage.output_tokens


def _por_claude_code(ruta: Path, ruta_claude: str) -> tuple[dict, int]:
    exe = ejecutable_claude(ruta_claude)
    # Claude Code trabaja en una carpeta temporal con una copia del documento y nada más: no ve los demás
    # documentos de la bandeja. La carpeta se borra al terminar, también si falla.
    aislada = Path(tempfile.mkdtemp(prefix="cerengest_lector_"))
    try:
        shutil.copy2(ruta, aislada / ruta.name)
        r = subprocess.run([exe, "-p", _instrucciones(ruta.name), "--output-format", "json",
                            "--allowedTools", "Read"],
                           cwd=aislada, capture_output=True, text=True, encoding="utf-8", timeout=300)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise DatoInvalido(f"No se ha podido ejecutar Claude Code ({exc}).") from exc
    finally:
        shutil.rmtree(aislada, ignore_errors=True)
    try:
        salida = json.loads(r.stdout)
    except json.JSONDecodeError as exc:
        raise DatoInvalido("Claude Code no ha devuelto una respuesta válida: " + (r.stderr or r.stdout)[:300]) from exc
    if salida.get("is_error"):
        raise DatoInvalido("Claude Code no ha podido leer el documento: " + str(salida.get("result", ""))[:300])
    coste = int(Decimal(str(salida.get("total_cost_usd") or 0)) * 1_000_000)
    return _json(salida.get("result", "")), coste


def redactar(con, instrucciones: str, texto: str, referencia: str) -> str:
    """P9: propone un texto corto (el cuerpo de un acta) con la misma configuración, aviso y tope que el lector.

    Solo sale `texto` (lo escrito por el usuario); lo que vuelve es una propuesta que una persona revisa."""
    motivo = disponible()
    if motivo:
        raise DatoInvalido(motivo.replace("Leer con Claude", "Usar Claude"))
    c = config()
    if c["forma"] == "api":
        if gasto_mes(con) >= c["tope"]:
            raise DatoInvalido(f"Alcanzado el tope de {c['tope']} € de este mes para usar Claude.")
        import anthropic

        cliente = anthropic.Anthropic(api_key=_clave())
        try:
            respuesta = cliente.messages.create(
                model=MODELO, max_tokens=4000, output_config={"effort": "low"}, system=instrucciones,
                messages=[{"role": "user", "content": texto}])
        except anthropic.AuthenticationError as exc:
            raise DatoInvalido("La clave de la API no es válida.") from exc
        except anthropic.RateLimitError as exc:
            raise DatoInvalido("La API está ocupada: prueba dentro de un rato.") from exc
        except anthropic.APIStatusError as exc:
            raise DatoInvalido(f"La API ha devuelto un error ({exc.status_code}).") from exc
        except anthropic.APIConnectionError as exc:
            raise DatoInvalido("No hay conexión con la API de Anthropic.") from exc
        if respuesta.stop_reason == "refusal":
            raise DatoInvalido("Claude no ha querido redactar este texto.")
        _anotar_uso(con, referencia, "api", respuesta.usage.input_tokens, respuesta.usage.output_tokens,
                    coste_microdolares(respuesta.usage.input_tokens, respuesta.usage.output_tokens))
        return "".join(b.text for b in respuesta.content if b.type == "text").strip()
    exe = ejecutable_claude(c["claude"])
    aislada = Path(tempfile.mkdtemp(prefix="cerengest_redactar_"))      # sin acceso a ningún archivo del estudio
    try:
        r = subprocess.run([exe, "-p", f"{instrucciones}\n\n---\n{texto}", "--output-format", "json"],
                           cwd=aislada, capture_output=True, text=True, encoding="utf-8", timeout=300)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise DatoInvalido(f"No se ha podido ejecutar Claude Code ({exc}).") from exc
    finally:
        shutil.rmtree(aislada, ignore_errors=True)
    try:
        salida = json.loads(r.stdout)
    except json.JSONDecodeError as exc:
        raise DatoInvalido("Claude Code no ha devuelto una respuesta válida: " + (r.stderr or r.stdout)[:300]) from exc
    if salida.get("is_error"):
        raise DatoInvalido("Claude Code no ha podido redactar el texto: " + str(salida.get("result", ""))[:300])
    _anotar_uso(con, referencia, "claude_code", 0, 0, int(Decimal(str(salida.get("total_cost_usd") or 0)) * 1_000_000))
    return str(salida.get("result", "")).strip()


def _json(texto: str) -> dict:
    """El JSON de la respuesta (Claude Code puede envolverlo en un bloque de código)."""
    inicio, fin = texto.find("{"), texto.rfind("}")
    if inicio < 0 or fin < inicio:
        raise DatoInvalido("Claude no ha devuelto los datos del documento.")
    try:
        return json.loads(texto[inicio:fin + 1])
    except json.JSONDecodeError as exc:
        raise DatoInvalido("Claude no ha devuelto los datos del documento.") from exc


def interpretar(datos: dict, nif_propio: str | None = None) -> dict:
    """Respuesta de Claude → lectura con el formato del lector local (y sus mismas comprobaciones)."""
    from . import lector
    from . import nif as nifmod

    avisos = []
    nif = nifmod.normalizar(datos.get("nif") or "") if datos.get("nif") else ""
    propio = nifmod.normalizar(nif_propio) if nif_propio else None
    if nif and propio and nif == propio:
        avisos.append("Claude ha tomado como proveedor el NIF de CEREN: revisa el emisor.")
        nif = ""
    fecha = lector._fecha(datos.get("fecha")) if datos.get("fecha") else None
    total = lector._importe(datos.get("total"))
    tramos = []
    for parte in (datos.get("lineas") or "").split(";"):
        if ":" in parte:
            base, pct = parte.split(":", 1)
            b, p = lector._importe(base), lector._importe(pct)
            if b is not None and p is not None:
                tramos.append((b, p))
    if tramos and total is not None:
        calculado = sum(b * (1 + p / 100) for b, p in tramos)
        ret = lector._importe(datos.get("ret_pct")) or Decimal(0)
        calculado -= sum(b for b, _ in tramos) * ret / 100
        if abs(calculado - total) > Decimal("0.05"):
            avisos.append("Las bases y el IVA leídos no suman el total: revisa las líneas.")
    if propio and datos.get("destinatario_nif") and nifmod.normalizar(datos["destinatario_nif"]) != propio:
        avisos.append("El destinatario de la factura no es CEREN.")
    if datos.get("dudas"):
        avisos.append("Claude: " + datos["dudas"])
    resultado = {"fuente": "análisis con Claude", "avisos": avisos, "nif": nif or None,
                 "nombre": (datos.get("nombre") or "").strip() or None, "numero": (datos.get("numero") or "").strip() or None,
                 "fecha": fecha, "total": lector._coma(total) if total is not None else None,
                 "iva_pct": lector._pct(lector._importe(datos.get("iva_pct"))) if lector._importe(datos.get("iva_pct")) is not None else None,
                 "lineas": lector._lineas(tramos) if tramos else None,
                 "ret_pct": lector._pct(lector._importe(datos.get("ret_pct"))) if lector._importe(datos.get("ret_pct")) else None,
                 "concepto": (datos.get("concepto") or "").strip()[:120] or None}
    return {k: v for k, v in resultado.items() if v not in (None, "")} | {"fuente": resultado["fuente"], "avisos": avisos}
