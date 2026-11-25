"""Solicitudes de acceso y paquetes de acceso (P6 · B1, B2).

**Solicitud.** Un equipo nuevo de un colaborador genera sus claves (firma Ed25519 y recepción X25519; las
privadas, al almacén de Windows) y escribe en su carpeta de intercambio
``<intercambio>/<entidad>/_solicitudes/<usuario>-<equipo>.json`` con sus claves públicas. Enseña un **código de
comprobación** de 8 cifras sacado de esas claves; el socio lo comprueba por teléfono antes de aprobar.

**Paquete de acceso.** ``<carpeta de la entidad>/g<generación>/_accesos/<destino>.<emisor>.cgacc``: JSON con el
contenido cifrado para la clave de recepción del destino (X25519 efímera + HKDF-SHA256 + AES-256-GCM) y firmado
con la clave Ed25519 del equipo emisor. Lleva, para un equipo limitado, las claves de sus compartimentos, sus
permisos, sus expedientes, los datos comunes y las claves públicas de los equipos de socio; para un equipo de
socio, solo la maestra nueva tras una rotación (B5).
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import re
from pathlib import Path

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey, X25519PublicKey
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from cryptography.hazmat.primitives.serialization import Encoding, NoEncryption, PrivateFormat, PublicFormat

from . import sync_mapa as mapa
from .bd import ahora, transaccion
from .terceros import DatoInvalido

EXTENSION = ".cgacc"
_NOMBRE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")


class ErrorPaquete(Exception):
    pass


def _b64(datos: bytes) -> str:
    return base64.b64encode(datos).decode()


def _de64(texto: str) -> bytes:
    return base64.b64decode(texto, validate=True)


# --- Claves de recepción ---------------------------------------------------------------------------

def nueva_clave_recepcion() -> bytes:
    return X25519PrivateKey.generate().private_bytes(Encoding.Raw, PrivateFormat.Raw, NoEncryption())


def publica_recepcion(privada: bytes) -> str:
    return _b64(X25519PrivateKey.from_private_bytes(privada).public_key().public_bytes(Encoding.Raw,
                                                                                         PublicFormat.Raw))


def codigo(*publicas: str) -> str:
    """Código de comprobación de 8 cifras («1234 5678») de unas claves públicas."""
    n = int(hashlib.sha256(("CerenGEST código|" + "|".join(publicas)).encode()).hexdigest(), 16) % 10 ** 8
    return f"{n:08d}"[:4] + " " + f"{n:08d}"[4:]


def _limpiar_codigo(texto: str) -> str:
    cifras = "".join(c for c in texto or "" if c.isdigit())
    return cifras[:4] + " " + cifras[4:] if len(cifras) == 8 else ""


# --- Cifrar para un equipo y firmar ----------------------------------------------------------------

def _aad(entidad: str, emisor: str, destino: str) -> bytes:
    return f"CerenGEST paquete|{entidad}|{emisor}|{destino}".encode()


def _clave_sobre(compartido: bytes, efimera: bytes, destino: bytes, aad: bytes) -> bytes:
    return HKDF(algorithm=hashes.SHA256(), length=32, salt=efimera + destino, info=aad).derive(compartido)


def _cuerpo_firmado(sobre: dict) -> bytes:
    return json.dumps({k: v for k, v in sobre.items() if k != "firma"}, sort_keys=True,
                      separators=(",", ":")).encode()


def cerrar(contenido: dict, *, entidad: str, emisor: str, destino: str, recepcion_destino: str,
           firma_emisor: bytes) -> dict:
    """Sobre cifrado para `recepcion_destino` y firmado por el emisor."""
    publica_destino = _de64(recepcion_destino)
    efimera = X25519PrivateKey.generate()
    efimera_pub = efimera.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)
    aad = _aad(entidad, emisor, destino)
    clave = _clave_sobre(efimera.exchange(X25519PublicKey.from_public_bytes(publica_destino)), efimera_pub,
                         publica_destino, aad)
    nonce = os.urandom(12)
    datos = json.dumps(contenido, ensure_ascii=False, separators=(",", ":")).encode()
    sobre = {"v": 1, "entidad": entidad, "emisor": emisor, "destino": destino, "efimera": _b64(efimera_pub),
             "nonce": _b64(nonce), "cifrado": _b64(AESGCM(clave).encrypt(nonce, datos, aad))}
    sobre["firma"] = _b64(Ed25519PrivateKey.from_private_bytes(firma_emisor).sign(_cuerpo_firmado(sobre)))
    return sobre


def abrir(sobre: dict, privada_recepcion: bytes) -> dict:
    """Descifra el contenido (sin comprobar la firma: ver `firma_valida`)."""
    try:
        priv = X25519PrivateKey.from_private_bytes(privada_recepcion)
        mia = priv.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)
        efimera = _de64(sobre["efimera"])
        aad = _aad(sobre["entidad"], sobre["emisor"], sobre["destino"])
        clave = _clave_sobre(priv.exchange(X25519PublicKey.from_public_bytes(efimera)), efimera, mia, aad)
        contenido = json.loads(AESGCM(clave).decrypt(_de64(sobre["nonce"]), _de64(sobre["cifrado"]), aad))
    except Exception as exc:
        raise ErrorPaquete("el paquete de acceso no se puede abrir con la clave de este equipo") from exc
    if (contenido.get("entidad"), contenido.get("emisor"), contenido.get("destino")) != (
            sobre["entidad"], sobre["emisor"], sobre["destino"]):
        raise ErrorPaquete("el paquete de acceso no corresponde a su sobre")
    return contenido


def firma_valida(sobre: dict, publica_firma: str) -> bool:
    try:
        Ed25519PublicKey.from_public_bytes(_de64(publica_firma)).verify(_de64(sobre["firma"]),
                                                                        _cuerpo_firmado(sobre))
        return True
    except (InvalidSignature, ValueError, KeyError):
        return False


def ruta_paquete(carpeta_entidad: Path, generacion: int, destino: str, emisor: str) -> Path:
    return Path(carpeta_entidad) / f"g{generacion}" / "_accesos" / f"{destino}.{emisor}{EXTENSION}"


def escribir(ruta: Path, sobre: dict) -> None:
    ruta.parent.mkdir(parents=True, exist_ok=True)
    temporal = ruta.with_name(ruta.name + ".tmp")
    temporal.write_text(json.dumps(sobre, ensure_ascii=False), encoding="utf-8")
    os.replace(temporal, ruta)


def leer_sobres(carpeta_entidad: Path, destino: str) -> list[tuple[Path, dict]]:
    """Sobres dirigidos a `destino` en cualquier generación (los que se pueden leer como JSON)."""
    resultado = []
    for ruta in sorted(Path(carpeta_entidad).glob(f"g*/_accesos/{destino}.*{EXTENSION}")):
        try:
            sobre = json.loads(ruta.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(sobre, dict) and sobre.get("destino") == destino and _NOMBRE.match(str(sobre.get("emisor"))):
            resultado.append((ruta, sobre))
    return resultado


# --- Solicitudes (en la carpeta de intercambio) -------------------------------------------------------

def carpeta_solicitudes(carpeta_entidad: Path) -> Path:
    return Path(carpeta_entidad) / "_solicitudes"


def escribir_solicitud(carpeta_entidad: Path, *, entidad: str, usuario: str, dispositivo: str, nombre: str,
                       clave_firma: str, clave_recepcion: str, invitacion_mac: str | None = None) -> Path:
    destino = carpeta_solicitudes(carpeta_entidad) / f"{usuario}-{dispositivo}.json"
    destino.parent.mkdir(parents=True, exist_ok=True)
    datos = {"version": 1, "entidad": entidad, "usuario": usuario, "dispositivo": dispositivo, "nombre": nombre,
             "clave_firma": clave_firma, "clave_recepcion": clave_recepcion, "fecha": ahora()}
    if invitacion_mac:
        datos["invitacion_mac"] = invitacion_mac        # P24: ata la solicitud al código de invitación
    destino.write_text(json.dumps(datos, ensure_ascii=False, indent=1), encoding="utf-8")
    return destino


def leer_solicitudes(carpeta_entidad: Path, entidad: str) -> list[dict]:
    resultado = []
    carpeta = carpeta_solicitudes(carpeta_entidad)
    for ruta in sorted(carpeta.glob("*.json")) if carpeta.is_dir() else []:
        try:
            datos = json.loads(ruta.read_text(encoding="utf-8"))
            if (datos.get("entidad") != entidad or not _NOMBRE.match(datos["usuario"])
                    or not _NOMBRE.match(datos["dispositivo"])):
                continue
            Ed25519PublicKey.from_public_bytes(_de64(datos["clave_firma"]))
            X25519PublicKey.from_public_bytes(_de64(datos["clave_recepcion"]))
        except Exception:
            continue
        datos["codigo"] = codigo(datos["clave_firma"], datos["clave_recepcion"])
        datos["nombre"] = str(datos.get("nombre") or "equipo")[:80]
        resultado.append(datos)
    return resultado


# --- Lado del socio: solicitudes pendientes y aprobación ------------------------------------------------

def pendientes(con, cfg) -> list[dict]:
    """Solicitudes cuyo equipo aún no está dado de alta: las de las carpetas de intercambio y (P24) las de los
    socios invitados, en la carpeta de sincronización de la entidad. Cada una dice si trae una invitación válida."""
    from . import sync_accesos, sync_invitaciones

    if cfg is None:
        return []
    conocidos = {f[0] for f in con.execute("SELECT id FROM dispositivos")}
    resultado = []
    origenes = [(usuario, carpeta / cfg.entidad) for usuario, carpeta in sync_accesos.intercambios(con, cfg.carpeta)]
    origenes.append((None, cfg.carpeta_entidad))
    for usuario, carpeta in origenes:
        for s in leer_solicitudes(carpeta, cfg.entidad):
            if s["dispositivo"] in conocidos:
                continue
            s["carpeta_de"] = usuario
            invitacion = sync_invitaciones.comprobar_solicitud(con, s)
            s["invitacion"] = ("valida" if invitacion is not None
                               else "no_valida" if s.get("invitacion_mac") else "sin")
            resultado.append(s)
    return resultado


def aprobar(con, cfg, dispositivo: str, codigo_tecleado: str, *, quien: str | None = None) -> dict:
    """Da de alta el equipo de una solicitud si el código coincide. El paquete se escribe al sincronizar."""
    from . import sync_accesos, usuarios

    usuarios._exigir_socio(con, quien)
    solicitud = next((s for s in pendientes(con, cfg) if s["dispositivo"] == dispositivo), None)
    if solicitud is None:
        raise DatoInvalido("Esa solicitud ya no está (¿se ha aprobado ya o se ha borrado?).")
    tecleado = _limpiar_codigo(codigo_tecleado)
    if not tecleado:
        raise DatoInvalido("Escribe las 8 cifras del código que ve la persona en su pantalla.", campo="codigo")
    if tecleado != solicitud["codigo"]:
        raise DatoInvalido("El código no coincide: no apruebes esta solicitud. Pide a la persona que vuelva a "
                           "pedir el acceso y comprobad el código otra vez por teléfono.", campo="codigo")
    usuario = solicitud["usuario"]
    if solicitud["carpeta_de"] is not None and usuario != solicitud["carpeta_de"]:
        raise DatoInvalido(f"La solicitud dice ser de «{usuario}», pero está en la carpeta de intercambio de "
                           f"«{solicitud['carpeta_de']}». No se aprueba.")
    fila = usuarios.obtener(con, usuario)
    if fila is None or not fila["activo"]:
        raise DatoInvalido(f"No hay ningún usuario activo «{usuario}».")
    from . import sync_invitaciones

    invitacion = sync_invitaciones.comprobar_solicitud(con, solicitud)
    if solicitud.get("invitacion_mac") and invitacion is None:
        raise DatoInvalido("La invitación de esta solicitud no vale: ha caducado, ya se ha usado, se ha anulado o el "
                           "código no era el bueno. Haz una invitación nueva.")
    socio = fila["perfil"] == "socio"
    if solicitud["carpeta_de"] is None and not socio:
        raise DatoInvalido("Esta solicitud está en la carpeta de la entidad, que es solo de los socios: quien no es "
                           "socio pide desde su carpeta de intercambio.")
    if socio and invitacion is None:
        raise DatoInvalido("Un equipo de un socio solo se aprueba con una invitación válida (Usuarios → el socio → "
                           "Invitar).")
    with transaccion(con):
        con.execute("INSERT INTO dispositivos (id, usuario_id, nombre, creado, clave_firma, clave_recepcion, activo,"
                    " aprobado_por, aprobado) VALUES (?, ?, ?, ?, ?, ?, 1, ?, ?)",
                    (dispositivo, usuario, solicitud["nombre"], ahora(), solicitud["clave_firma"],
                     solicitud["clave_recepcion"], quien or usuarios.USUARIO_SISTEMA, ahora()))
        if invitacion is not None:
            sync_invitaciones.marcar_usada(con, invitacion, dispositivo)
        if socio:
            sync_invitaciones.escribir_paquete_socio(con, cfg, invitacion, solicitud)
        else:
            sync_accesos.anunciar(con, sync_accesos.compartimentos_de(con, usuario))
    return solicitud


# --- Contenido del paquete de un equipo limitado (B2) --------------------------------------------------

# Datos comunes que necesita un colaborador para trabajar (copia de solo lectura). Columnas que no viajan: None.
COMUNES = {
    "categorias_encargo": (), "campos_ficha": (), "tipos_encargo": (), "fases_facturacion": (), "actividades": (),
    "personas_equipo": ("coste_hora_cent",),
    "festivos": (),     # P17: la agenda los sombrea; las ausencias no viajan (llevan el motivo)
    "entidad_modulos": (),      # P24: el equipo limitado esconde los mismos módulos que los demás
}
METADATOS_DEL_PAQUETE = ("id", "nombre", "tipo", "creada", "de_prueba")


def _filas(con, sql: str, args=()) -> list[dict]:
    return [dict(f) for f in con.execute(sql, args).fetchall()]


def contenido_limitado(con, cfg, maestra: bytes, destino: str) -> dict:
    """Lo que recibe el equipo `destino` (de un usuario que no es socio), sin el sello."""
    from . import sync_accesos, usuarios

    disp = con.execute("SELECT * FROM dispositivos WHERE id = ?", (destino,)).fetchone()
    usuario = disp["usuario_id"]
    fila_u = usuarios.obtener(con, usuario)
    activo = bool(disp["activo"] and fila_u and fila_u["activo"])
    claves = []
    if activo:
        for comp in sorted(sync_accesos.compartimentos_de(con, usuario)):
            for epoca in sync_accesos.epocas(con, comp):
                claves.append([comp, epoca, _b64(mapa.clave(maestra, comp, epoca))])
    datos: dict[str, list[dict]] = {}
    for tabla, fuera in COMUNES.items():
        filas = _filas(con, f"SELECT * FROM {tabla}")
        for f in filas:
            for c in fuera:
                f[c] = None
        datos[tabla] = filas
    datos["usuarios"] = [{**f, "email": None, "contrasena": f["contrasena"] if f["id"] == usuario else None}
                         for f in _filas(con, "SELECT * FROM usuarios")]
    datos["usuario_permisos"] = _filas(con, "SELECT * FROM usuario_permisos WHERE usuario_id = ?", (usuario,))
    datos["usuario_expedientes"] = _filas(con, "SELECT * FROM usuario_expedientes WHERE usuario_id = ?", (usuario,))
    datos["dispositivos"] = [
        {**f, "clave_recepcion": f["clave_recepcion"] if f["id"] == destino else None}
        for f in _filas(con, "SELECT d.* FROM dispositivos d JOIN usuarios u ON u.id = d.usuario_id"
                             " WHERE d.id = ? OR (u.perfil = 'socio' AND u.activo = 1 AND d.activo = 1"
                             " AND d.clave_firma IS NOT NULL) ORDER BY d.id", (destino,))]
    datos["metadatos"] = _filas(con, f"SELECT * FROM metadatos WHERE clave IN "
                                     f"({', '.join('?' for _ in METADATOS_DEL_PAQUETE)})", METADATOS_DEL_PAQUETE)
    return {"tipo": "acceso", "entidad": cfg.entidad, "generacion": cfg.generacion, "destino": destino,
            "emisor": cfg.dispositivo, "usuario": usuario, "activo": activo, "claves": claves, "datos": datos}


def huella(contenido: dict) -> str:
    return hashlib.sha256(json.dumps({k: v for k, v in contenido.items() if k != "sello"}, sort_keys=True,
                                     ensure_ascii=False).encode()).hexdigest()


def escribir_paquetes(con, cfg, maestra: bytes, firma: bytes) -> int:
    """Rehace los paquetes de los equipos limitados que han cambiado (en la carpeta de intercambio de su
    usuario). Devuelve cuántos ha escrito."""
    from . import sincronizacion as sync
    from . import sync_accesos

    carpetas = dict(sync_accesos.intercambios(con, cfg.carpeta))
    escritos = 0
    for disp in con.execute("SELECT d.* FROM dispositivos d JOIN usuarios u ON u.id = d.usuario_id"
                            " WHERE u.perfil <> 'socio' AND d.clave_recepcion IS NOT NULL").fetchall():
        carpeta = carpetas.get(disp["usuario_id"])
        if carpeta is None or not carpeta.is_dir():
            continue
        sync_accesos.anunciar(con, sync_accesos.compartimentos_de(con, disp["usuario_id"]))
        contenido = contenido_limitado(con, cfg, maestra, disp["id"])
        h = huella(contenido)
        ruta = ruta_paquete(carpeta / cfg.entidad, cfg.generacion, disp["id"], cfg.dispositivo)
        previa = con.execute("SELECT huella FROM sync_paquetes WHERE destino = ?", (disp["id"],)).fetchone()
        if previa and previa[0] == f"{cfg.generacion}:{h}" and ruta.exists():
            continue
        contenido["sello"] = sync._siguiente_hlc(con, cfg.dispositivo)
        escribir(ruta, cerrar(contenido, entidad=cfg.entidad, emisor=cfg.dispositivo, destino=disp["id"],
                              recepcion_destino=disp["clave_recepcion"], firma_emisor=firma))
        with transaccion(con):
            con.execute("INSERT INTO sync_paquetes (destino, huella) VALUES (?, ?) ON CONFLICT(destino)"
                        " DO UPDATE SET huella = excluded.huella", (disp["id"], f"{cfg.generacion}:{h}"))
        escritos += 1
    return escritos
