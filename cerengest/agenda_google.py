"""P17 (David, 18/11/2026): la agenda de cada usuario en un calendario «CerenGEST» de su cuenta de Google.

De un solo sentido (de CerenGEST a Google): nunca se lee nada de Google ni se toca otro calendario. Google se encarga
de los recordatorios, porque es un calendario del propio usuario.

- **Permiso mínimo:** `calendar.app.created` (crear calendarios y cambiar solo los que crea CerenGEST).
- **Credenciales:** el cliente OAuth («aplicación de escritorio» de un proyecto de Google Cloud del estudio) va en el
  almacén de Windows de este equipo; el permiso de cada usuario (token de renovación), también, por entidad y
  usuario. Nada de eso va a la base ni a Dropbox.
- **Qué sale:** lo que el usuario ve en su agenda (o solo lo suyo), de hace 30 días a un año vista: título, fechas y
  horas, clase y código del expediente. Lugar y notas, solo si el usuario lo marca. Sale **sin el cifrado de
  CerenGEST**: lo guarda Google en su cuenta. La pantalla lo avisa antes de conectar.
- **Cuándo:** con «Enviar ahora» y, si el usuario lo deja marcado, solo cada pocos minutos (`Enviador`), mandando
  únicamente lo que ha cambiado desde el último envío (lo enviado se recuerda en este equipo).
- Las peticiones pasan por `pedir`, que las pruebas sustituyen (no salen a la red).
"""

from __future__ import annotations

import base64
import hashlib
import json
import secrets
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone

from . import agenda, equipo
from .terceros import DatoInvalido

AUTORIZAR = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN = "https://oauth2.googleapis.com/token"
REVOCAR = "https://oauth2.googleapis.com/revoke"
API = "https://www.googleapis.com/calendar/v3"
ALCANCE = "https://www.googleapis.com/auth/calendar.app.created"
NOMBRE_CALENDARIO = "CerenGEST"
ZONA = "Europe/Madrid"
SERVICIO = "CerenGEST"              # almacén de credenciales de Windows
DIAS_ATRAS, DIAS_ADELANTE = 30, 365
INTERVALO = 300                     # segundos entre envíos automáticos
MINUTOS_AVISO = 30                  # aviso de partida en lo que tiene hora
AVISO_TODO_EL_DIA = 15 * 60         # en lo de todo el día: el día anterior a las 9:00
SIN_AVISO = ("festivo", "fin_previsto")
OPCIONES_DE_PARTIDA = {"enviar_sola": True, "solo_mio": True, "detalles": False, "minutos": MINUTOS_AVISO}


class ErrorGoogle(DatoInvalido):
    pass


# --- Red --------------------------------------------------------------------------------------------------------

def _http(metodo: str, url: str, *, json_=None, formulario=None, token: str | None = None) -> tuple[int, dict]:
    cabeceras = {"User-Agent": "CerenGEST", "Accept": "application/json"}
    datos = None
    if json_ is not None:
        datos = json.dumps(json_).encode("utf-8")
        cabeceras["Content-Type"] = "application/json"
    elif formulario is not None:
        datos = urllib.parse.urlencode(formulario).encode("ascii")
        cabeceras["Content-Type"] = "application/x-www-form-urlencoded"
    if token:
        cabeceras["Authorization"] = f"Bearer {token}"
    peticion = urllib.request.Request(url, data=datos, method=metodo, headers=cabeceras)
    try:
        with urllib.request.urlopen(peticion, timeout=30) as r:
            cuerpo = r.read()
            return r.status, (json.loads(cuerpo) if cuerpo else {})
    except urllib.error.HTTPError as exc:
        cuerpo = exc.read()
        try:
            return exc.code, json.loads(cuerpo) if cuerpo else {}
        except ValueError:
            return exc.code, {}
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise ErrorGoogle("No se ha podido hablar con Google (¿hay conexión a internet?).") from exc


pedir = _http           # las pruebas lo sustituyen


# --- Credenciales (almacén de Windows) ----------------------------------------------------------------------------

def _almacen_leer(nombre: str) -> dict | None:
    import keyring

    valor = keyring.get_password(SERVICIO, nombre)
    try:
        return json.loads(valor) if valor else None
    except ValueError:
        return None


def _almacen_guardar(nombre: str, valor: dict) -> None:
    import keyring

    keyring.set_password(SERVICIO, nombre, json.dumps(valor))


def _almacen_borrar(nombre: str) -> None:
    import keyring

    try:
        keyring.delete_password(SERVICIO, nombre)
    except keyring.errors.PasswordDeleteError:
        pass


def guardar_cliente(id_cliente: str, secreto: str) -> None:
    id_cliente, secreto = (id_cliente or "").strip(), (secreto or "").strip()
    if not id_cliente.endswith(".apps.googleusercontent.com"):
        raise DatoInvalido("El id de cliente de Google acaba en «.apps.googleusercontent.com».", campo="id_cliente")
    if not secreto:
        raise DatoInvalido("Escribe el secreto del cliente.", campo="secreto")
    _almacen_guardar("google-cliente", {"id": id_cliente, "secreto": secreto})


def cliente() -> dict | None:
    return _almacen_leer("google-cliente")


def _nombre_permiso(id_entidad: str, usuario: str) -> str:
    return f"google:{id_entidad}:{usuario}"


def conectado(id_entidad: str, usuario: str) -> bool:
    return _almacen_leer(_nombre_permiso(id_entidad, usuario)) is not None


# --- Ajustes y lo enviado (en este equipo) ------------------------------------------------------------------------

def _clave_ajustes(id_entidad: str, usuario: str) -> str:
    return f"{id_entidad}:{usuario}"


def ajustes(id_entidad: str, usuario: str) -> dict:
    guardados = equipo.leer_seccion("google").get(_clave_ajustes(id_entidad, usuario), {})
    return {**OPCIONES_DE_PARTIDA, "calendario": None, "enviados": {}, "ultimo": None, "error": None, **guardados}


def _guardar_ajustes(id_entidad: str, usuario: str, valores: dict) -> None:
    todo = equipo.leer_seccion("google")
    todo[_clave_ajustes(id_entidad, usuario)] = valores
    equipo.guardar_seccion("google", todo)


def cambiar_opciones(id_entidad: str, usuario: str, *, enviar_sola: bool, solo_mio: bool, detalles: bool,
                     minutos) -> None:
    try:
        minutos = int(str(minutos).strip() or MINUTOS_AVISO)
    except ValueError as exc:
        raise DatoInvalido("El aviso va en minutos (un número).", campo="minutos") from exc
    if not 0 <= minutos <= 40320:
        raise DatoInvalido("El aviso va de 0 a 40.320 minutos (cuatro semanas).", campo="minutos")
    a = ajustes(id_entidad, usuario)
    cambia_contenido = (a["solo_mio"], a["detalles"], a["minutos"]) != (solo_mio, detalles, minutos)
    a.update(enviar_sola=enviar_sola, solo_mio=solo_mio, detalles=detalles, minutos=minutos)
    if cambia_contenido:
        a["enviados"] = {k: ["", v[1]] for k, v in a["enviados"].items()}   # se reenvía todo en el próximo envío
    _guardar_ajustes(id_entidad, usuario, a)


def usuarios_conectados(id_entidad: str) -> list[str]:
    prefijo = f"{id_entidad}:"
    return [k[len(prefijo):] for k in equipo.leer_seccion("google") if k.startswith(prefijo)
            and conectado(id_entidad, k[len(prefijo):])]


# --- Conectar (OAuth para aplicaciones de escritorio, con PKCE y vuelta a 127.0.0.1) ------------------------------

_pendientes: dict[str, dict] = {}          # estado → datos de la conexión a medias (en memoria, 15 minutos)


def empezar(id_entidad: str, usuario: str, vuelta: str) -> str:
    """Dirección de Google donde el usuario da permiso. `vuelta`: la de esta aplicación en 127.0.0.1."""
    c = cliente()
    if c is None:
        raise DatoInvalido("Falta el cliente de Google de este equipo (id y secreto).")
    estado = secrets.token_urlsafe(24)
    verificador = secrets.token_urlsafe(48)
    reto = base64.urlsafe_b64encode(hashlib.sha256(verificador.encode()).digest()).rstrip(b"=").decode()
    ahora = time.monotonic()
    for k in [k for k, v in _pendientes.items() if v["caduca"] < ahora]:
        del _pendientes[k]
    _pendientes[estado] = {"entidad": id_entidad, "usuario": usuario, "verificador": verificador, "vuelta": vuelta,
                           "caduca": ahora + 900}
    return AUTORIZAR + "?" + urllib.parse.urlencode({
        "client_id": c["id"], "redirect_uri": vuelta, "response_type": "code", "scope": ALCANCE,
        "access_type": "offline", "prompt": "consent", "state": estado, "code_challenge": reto,
        "code_challenge_method": "S256"})


def terminar(id_entidad: str, usuario: str, estado: str, codigo: str) -> str:
    """Cambia el código por el permiso, crea el calendario «CerenGEST» y devuelve su id."""
    p = _pendientes.pop(estado or "", None)
    if p is None or p["caduca"] < time.monotonic() or (p["entidad"], p["usuario"]) != (id_entidad, usuario):
        raise DatoInvalido("Esta conexión con Google ha caducado o no es tuya: vuelve a empezar.")
    c = cliente()
    if c is None or not codigo:
        raise DatoInvalido("Google no ha dado permiso: vuelve a empezar.")
    estado_http, r = pedir("POST", TOKEN, formulario={
        "client_id": c["id"], "client_secret": c["secreto"], "code": codigo, "code_verifier": p["verificador"],
        "grant_type": "authorization_code", "redirect_uri": p["vuelta"]})
    if estado_http != 200 or not r.get("refresh_token"):
        raise ErrorGoogle("Google no ha aceptado el permiso. Vuelve a empezar la conexión.")
    _almacen_guardar(_nombre_permiso(id_entidad, usuario), {"renovacion": r["refresh_token"]})
    _tokens[(id_entidad, usuario)] = (r["access_token"], time.monotonic() + int(r.get("expires_in", 3600)) - 60)
    estado_http, cal = pedir("POST", f"{API}/calendars", json_={
        "summary": NOMBRE_CALENDARIO, "timeZone": ZONA,
        "description": "Agenda de CerenGEST (se rellena sola desde CerenGEST; lo que se cambie aquí se pierde)."},
        token=r["access_token"])
    if estado_http not in (200, 201) or not cal.get("id"):
        raise ErrorGoogle("No se ha podido crear el calendario «CerenGEST» en Google.")
    a = ajustes(id_entidad, usuario)
    a.update(calendario=cal["id"], enviados={}, error=None, ultimo=None)
    _guardar_ajustes(id_entidad, usuario, a)
    return cal["id"]


def desconectar(id_entidad: str, usuario: str) -> None:
    """Quita el permiso de este equipo (y lo revoca en Google si se puede). El calendario se queda en Google."""
    permiso = _almacen_leer(_nombre_permiso(id_entidad, usuario))
    if permiso:
        try:
            pedir("POST", REVOCAR, formulario={"token": permiso["renovacion"]})
        except ErrorGoogle:
            pass
    _almacen_borrar(_nombre_permiso(id_entidad, usuario))
    _tokens.pop((id_entidad, usuario), None)
    todo = equipo.leer_seccion("google")
    todo.pop(_clave_ajustes(id_entidad, usuario), None)
    equipo.guardar_seccion("google", todo)


_tokens: dict[tuple[str, str], tuple[str, float]] = {}


def _token(id_entidad: str, usuario: str) -> str:
    guardado = _tokens.get((id_entidad, usuario))
    if guardado and guardado[1] > time.monotonic():
        return guardado[0]
    permiso, c = _almacen_leer(_nombre_permiso(id_entidad, usuario)), cliente()
    if not permiso or not c:
        raise ErrorGoogle("Este equipo no está conectado con Google para este usuario.")
    estado_http, r = pedir("POST", TOKEN, formulario={"client_id": c["id"], "client_secret": c["secreto"],
                                                      "refresh_token": permiso["renovacion"],
                                                      "grant_type": "refresh_token"})
    if estado_http != 200 or not r.get("access_token"):
        raise ErrorGoogle("Google ya no acepta el permiso de CerenGEST: desconecta y vuelve a conectar.")
    _tokens[(id_entidad, usuario)] = (r["access_token"], time.monotonic() + int(r.get("expires_in", 3600)) - 60)
    return r["access_token"]


# --- Qué se envía ----------------------------------------------------------------------------------------------

def id_google(ev: agenda.Evento) -> str:
    """Id del evento en Google: estable (de `Evento.clave`) y con las letras que admite Google (base32hex)."""
    return "cg" + hashlib.sha256(ev.clave.encode("utf-8")).hexdigest()[:40]


def _avisos(ev: agenda.Evento, opciones: dict) -> dict:
    if ev.clase in SIN_AVISO or ev.tachado or ev.estado == "hecha" or (ev.clase == "ausencia" and not ev.editable):
        return {"useDefault": False, "overrides": []}
    minutos = [int(opciones["minutos"]) if ev.hora_inicio and not ev.fecha_fin else AVISO_TODO_EL_DIA]
    if ev.aviso_dias:
        # con hora: los días de aviso antes a la misma hora; todo el día: ese día de antes a las 9:00
        antes = ev.aviso_dias * 1440 if ev.hora_inicio and not ev.fecha_fin else (ev.aviso_dias - 1) * 1440 + AVISO_TODO_EL_DIA
        minutos.append(min(antes, 40320))
    return {"useDefault": False, "overrides": [{"method": "popup", "minutes": m} for m in sorted(set(minutos))]}


def cuerpo(ev: agenda.Evento, opciones: dict) -> dict:
    hecho = ev.tachado or ev.estado == "hecha"
    descripcion = [ev.nombre_clase] + ([f"Expediente {ev.codigo}"] if ev.codigo else [])
    if opciones.get("detalles") and ev.detalle:
        descripcion.append(ev.detalle)
    c = {"id": id_google(ev), "summary": ("✓ " if hecho else "") + ev.titulo, "description": "\n".join(descripcion),
         "reminders": _avisos(ev, opciones),
         "extendedProperties": {"private": {"cerengest": ev.clave}}}
    if ev.hora_inicio and not ev.fecha_fin:
        inicio = datetime.fromisoformat(f"{ev.fecha}T{ev.hora_inicio}")
        fin = datetime.fromisoformat(f"{ev.fecha}T{ev.hora_fin}") if ev.hora_fin else inicio + timedelta(hours=1)
        c["start"] = {"dateTime": inicio.isoformat(timespec="seconds"), "timeZone": ZONA}
        c["end"] = {"dateTime": fin.isoformat(timespec="seconds"), "timeZone": ZONA}
    else:
        c["start"] = {"date": ev.fecha}
        c["end"] = {"date": (date.fromisoformat(ev.ultimo_dia) + timedelta(days=1)).isoformat()}
        c["transparency"] = "transparent"
    if opciones.get("detalles") and ev.lugar:
        c["location"] = ev.lugar
    return c


def _huella(c: dict) -> str:
    return hashlib.sha256(json.dumps(c, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()[:16]


@dataclass
class Envio:
    enviados: int = 0
    quitados: int = 0
    iguales: int = 0


def enviar(con, id_entidad: str, usuario: str, hoy: date | None = None) -> Envio:
    """Pone el calendario «CerenGEST» de Google igual que la agenda del usuario, mandando solo lo que ha cambiado."""
    hoy = hoy or date.today()
    a = ajustes(id_entidad, usuario)
    if not a["calendario"] or not conectado(id_entidad, usuario):
        raise ErrorGoogle("Este equipo no está conectado con Google para este usuario.")
    desde, hasta = hoy - timedelta(days=DIAS_ATRAS), hoy + timedelta(days=DIAS_ADELANTE)
    lista = agenda.eventos(con, desde, hasta, usuario, {"solo_mio": a["solo_mio"]}, hoy=hoy)
    deseados = {}
    for ev in lista:
        if ev.estado == "anulada":
            continue
        c = cuerpo(ev, a)
        deseados[c["id"]] = (c, ev.ultimo_dia)
    enviados: dict = dict(a["enviados"])
    informe = Envio()
    token = None
    cal = urllib.parse.quote(a["calendario"], safe="")

    def llamar(metodo, url, json_=None):
        nonlocal token
        token = token or _token(id_entidad, usuario)
        estado_http, r = pedir(metodo, url, json_=json_, token=token)
        if estado_http == 401:
            _tokens.pop((id_entidad, usuario), None)
            token = _token(id_entidad, usuario)
            estado_http, r = pedir(metodo, url, json_=json_, token=token)
        return estado_http, r

    try:
        for gid, (c, ultimo) in deseados.items():
            huella = _huella(c)
            if enviados.get(gid, [None])[0] == huella:
                informe.iguales += 1
                continue
            url = f"{API}/calendars/{cal}/events/{gid}"
            estado_http, _ = llamar("PUT", url, c)
            if estado_http == 404:
                estado_http, _ = llamar("POST", f"{API}/calendars/{cal}/events", c)
                if estado_http == 409:          # ya estaba (borrado en Google): se repone
                    estado_http, _ = llamar("PUT", url, {**c, "status": "confirmed"})
            if estado_http == 404:
                raise ErrorGoogle("El calendario «CerenGEST» ya no está en Google: desconecta y vuelve a conectar.")
            if estado_http not in (200, 201):
                raise ErrorGoogle(f"Google no ha aceptado un evento (código {estado_http}). Se reintentará.")
            enviados[gid] = [huella, ultimo]
            informe.enviados += 1
        for gid, (_, ultimo) in list(enviados.items()):
            if gid in deseados:
                continue
            if ultimo < desde.isoformat():
                del enviados[gid]               # ya pasado: se queda en Google como estaba
                continue
            estado_http, _ = llamar("DELETE", f"{API}/calendars/{cal}/events/{gid}")
            if estado_http not in (200, 204, 404, 410):
                raise ErrorGoogle(f"Google no ha dejado quitar un evento (código {estado_http}). Se reintentará.")
            del enviados[gid]
            informe.quitados += 1
    except ErrorGoogle as exc:
        a.update(enviados=enviados, error=str(exc))
        _guardar_ajustes(id_entidad, usuario, a)
        raise
    a.update(enviados=enviados, error=None, ultimo=datetime.now(timezone.utc).isoformat(timespec="seconds"))
    _guardar_ajustes(id_entidad, usuario, a)
    return informe


# --- Envío automático -----------------------------------------------------------------------------------------

class Enviador:
    """Hilo que, cada `INTERVALO` segundos, manda a Google lo que ha cambiado en la agenda de cada usuario de esta
    entidad que se conectó desde este equipo y dejó marcado «enviar sola». Con su propia conexión a la base."""

    def __init__(self, abrir, id_entidad: str, *, intervalo: float = INTERVALO, avisar=print) -> None:
        self.abrir, self.id, self.intervalo, self.avisar = abrir, id_entidad, intervalo, avisar
        self._despertar = threading.Event()
        self._parar = False
        self._hilo: threading.Thread | None = None

    def arrancar(self) -> None:
        if self._hilo is None or not self._hilo.is_alive():
            self._parar = False
            self._hilo = threading.Thread(target=self._bucle, name=f"google-{self.id}", daemon=True)
            self._hilo.start()

    def despertar(self) -> None:
        self._despertar.set()

    def _bucle(self) -> None:
        while not self._parar:
            self._despertar.wait(self.intervalo)
            self._despertar.clear()
            if not self._parar:
                self.una_vez()

    def una_vez(self) -> int:
        usuarios = [u for u in usuarios_conectados(self.id) if ajustes(self.id, u)["enviar_sola"]]
        if not usuarios:
            return 0
        con = self.abrir()
        try:
            hechos = 0
            for u in usuarios:
                try:
                    enviar(con, self.id, u)
                    hechos += 1
                except ErrorGoogle as exc:
                    self.avisar(f"Google Calendar ({u}): {exc}")
            return hechos
        finally:
            con.close()

    def parar(self) -> None:
        self._parar = True
        self._despertar.set()
        if self._hilo is not None:
            self._hilo.join(timeout=60)
            self._hilo = None
