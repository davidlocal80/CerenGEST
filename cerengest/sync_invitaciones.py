"""Invitaciones para unirse a una entidad (P24).

**Lado del administrador.** Da de alta a la persona (Usuarios) y genera un **código de invitación** de un solo uso
que caduca a los 7 días. No se guarda el código: solo su **verificador** (clave HMAC derivada del código, de la
entidad y del usuario). Se lo pasa a la persona como quiera (en mano, por teléfono).

**Lado del equipo nuevo.** «Unirme a una entidad»: carpeta compartida, código de la entidad, usuario y código de
invitación. Hace lo mismo que la solicitud de acceso de P6 B (claves de firma y de recepción nuevas, solicitud en
`<carpeta>/<entidad>/_solicitudes/`, código de 8 cifras para leerlo por teléfono) y añade a la solicitud un MAC con
el verificador: así el administrador sabe que quien pide tiene la invitación. Un socio pide en la carpeta de
sincronización de la entidad; un colaborador, en su carpeta de intercambio, como hasta ahora.

**Al aprobar** (Usuarios → Equipos, con las 8 cifras): la invitación queda usada y el equipo, dado de alta con sus
claves públicas. Un colaborador recibe su paquete de acceso de siempre en la siguiente sincronización. **Un socio
recibe un paquete con la clave de la entidad** (contenido «invitacion», cifrado para la clave de recepción de su
equipo y firmado por el equipo del administrador, en el mismo sobre y el mismo sitio que los de P6 B: no cambia
ningún formato). Lleva un MAC con el verificador, con el que el equipo nuevo comprueba que viene de quien dio la
invitación. Con esa clave abre la foto de la entidad como al unirse con la clave de recuperación, pero sin que
nadie se la dicte, y sigue con las mismas claves de firma y de recepción que pidió.

Contra qué protege: quien vea la carpeta de Dropbox no puede aprovechar una solicitud ajena (el MAC la ata a sus
claves) ni darse de alta sin el código y sin que el administrador compruebe las 8 cifras por teléfono.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
from datetime import datetime, timedelta
from pathlib import Path

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from .bd import ahora, nuevo_id, transaccion
from .terceros import DatoInvalido

DIAS_DE_VALIDEZ = 7
_ALFABETO = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"     # sin O, 0, I ni 1, que se confunden
TIPO_PAQUETE = "invitacion"


# --- Código y verificador ------------------------------------------------------------------------------------

def _nuevo_codigo() -> str:
    letras = "".join(secrets.choice(_ALFABETO) for _ in range(12))
    return "-".join(letras[i:i + 4] for i in range(0, 12, 4))


def limpiar(codigo: str) -> str:
    return "".join(c for c in (codigo or "").upper() if c.isalnum())


def verificador(codigo: str, entidad: str, usuario: str) -> bytes:
    """Clave HMAC que sale del código de invitación (el código no se guarda en ningún sitio)."""
    return HKDF(algorithm=hashes.SHA256(), length=32, salt=b"CerenGEST invitacion",
                info=f"{entidad}|{usuario}".encode()).derive(limpiar(codigo).encode())


def _mac(clave: bytes, *partes: str) -> str:
    return hmac.new(clave, "|".join(("CerenGEST invitacion",) + partes).encode(), hashlib.sha256).hexdigest()


def mac_solicitud(clave: bytes, *, entidad: str, usuario: str, dispositivo: str, clave_firma: str,
                  clave_recepcion: str) -> str:
    return _mac(clave, "solicitud", entidad, usuario, dispositivo, clave_firma, clave_recepcion)


def mac_paquete(clave: bytes, contenido: dict) -> str:
    return _mac(clave, "paquete", contenido["entidad"], contenido["emisor"], contenido["destino"],
                contenido["usuario"], contenido["maestra"], str(contenido["generacion"]))


# --- Administrador: crear, anular y listar ---------------------------------------------------------------------

def crear(con, usuario: str, *, quien: str | None, hoy: datetime | None = None) -> tuple[str, str]:
    """Nueva invitación para un usuario ya dado de alta. Devuelve (id, código). El código se enseña una sola vez."""
    from . import usuarios

    usuarios._exigir_socio(con, quien)
    fila = usuarios.obtener(con, usuario)
    if fila is None or not fila["activo"]:
        raise DatoInvalido("Da de alta antes al usuario (y que esté activo).")
    entidad = con.execute("SELECT valor FROM metadatos WHERE clave = 'id'").fetchone()[0]
    codigo = _nuevo_codigo()
    momento = hoy or datetime.now()
    id_inv = nuevo_id()
    with transaccion(con):
        con.execute("INSERT INTO invitaciones (id, usuario_id, verificador, creada, caduca, creada_por, modificado)"
                    " VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (id_inv, usuario, verificador(codigo, entidad, usuario).hex(),
                     momento.isoformat(timespec="seconds"),
                     (momento + timedelta(days=DIAS_DE_VALIDEZ)).isoformat(timespec="seconds"), quien, ahora()))
    return id_inv, codigo


def anular(con, id_invitacion: str, *, quien: str | None) -> None:
    from . import usuarios

    usuarios._exigir_socio(con, quien)
    with transaccion(con):
        cambiadas = con.execute("UPDATE invitaciones SET estado = 'anulada', modificado = ? WHERE id = ?"
                                " AND estado = 'pendiente'", (ahora(), id_invitacion)).rowcount
    if not cambiadas:
        raise DatoInvalido("Esa invitación ya no está pendiente.")


def de_usuario(con, usuario: str, *, hoy: datetime | None = None) -> list[dict]:
    """Invitaciones de un usuario, con su estado en llano (sin el verificador)."""
    ahora_ = (hoy or datetime.now()).isoformat(timespec="seconds")
    resultado = []
    for f in con.execute("SELECT id, creada, caduca, estado, dispositivo_id, usada FROM invitaciones"
                         " WHERE usuario_id = ? ORDER BY creada DESC", (usuario,)).fetchall():
        estado = "caducada" if f["estado"] == "pendiente" and f["caduca"] < ahora_ else f["estado"]
        resultado.append({**dict(f), "estado": estado})
    return resultado


def comprobar_solicitud(con, solicitud: dict, *, hoy: datetime | None = None):
    """La invitación pendiente y sin caducar con cuyo verificador cuadra el MAC de la solicitud; None si no hay."""
    mac = solicitud.get("invitacion_mac")
    if not mac:
        return None
    ahora_ = (hoy or datetime.now()).isoformat(timespec="seconds")
    for f in con.execute("SELECT * FROM invitaciones WHERE usuario_id = ? AND estado = 'pendiente' AND caduca >= ?",
                         (solicitud["usuario"], ahora_)).fetchall():
        esperado = mac_solicitud(bytes.fromhex(f["verificador"]), entidad=solicitud["entidad"],
                                 usuario=solicitud["usuario"], dispositivo=solicitud["dispositivo"],
                                 clave_firma=solicitud["clave_firma"], clave_recepcion=solicitud["clave_recepcion"])
        if hmac.compare_digest(esperado, str(mac)):
            return f
    return None


def marcar_usada(con, invitacion, dispositivo: str) -> None:
    con.execute("UPDATE invitaciones SET estado = 'usada', dispositivo_id = ?, usada = ?, modificado = ?"
                " WHERE id = ?", (dispositivo, ahora(), ahora(), invitacion["id"]))


def escribir_paquete_socio(con, cfg, invitacion, solicitud: dict) -> Path:
    """Paquete con la clave de la entidad para el equipo de un socio invitado (cifrado para su clave de
    recepción y firmado por este equipo). Se escribe al aprobar."""
    from . import claves
    from . import sync_paquetes as paquetes

    maestra = claves.leer_de_almacen(cfg.entidad)
    firma = claves.leer_firma(cfg.entidad, cfg.dispositivo)
    if maestra is None or firma is None:
        raise DatoInvalido("Este equipo no tiene la clave de la entidad o su clave de firma: aprueba desde el equipo "
                           "de otro socio.")
    contenido = {"tipo": TIPO_PAQUETE, "entidad": cfg.entidad, "emisor": cfg.dispositivo,
                 "destino": solicitud["dispositivo"], "usuario": solicitud["usuario"],
                 "maestra": base64.b64encode(maestra).decode(), "generacion": cfg.generacion, "sello": ahora()}
    contenido["mac"] = mac_paquete(bytes.fromhex(invitacion["verificador"]), contenido)
    sobre = paquetes.cerrar(contenido, entidad=cfg.entidad, emisor=cfg.dispositivo, destino=solicitud["dispositivo"],
                            recepcion_destino=solicitud["clave_recepcion"], firma_emisor=firma)
    ruta = paquetes.ruta_paquete(cfg.carpeta_entidad, cfg.generacion, solicitud["dispositivo"], cfg.dispositivo)
    paquetes.escribir(ruta, sobre)
    return ruta


# --- Equipo nuevo: el paquete del socio y unirse -------------------------------------------------------------

def paquete_de_socio(carpeta_entidad: Path, destino: str, recepcion: bytes, clave_invitacion: bytes) -> dict | None:
    """El paquete con la clave de la entidad para este equipo, si ya está y su MAC cuadra con la invitación."""
    from . import sync_paquetes as paquetes

    mejor = None
    for _, sobre in paquetes.leer_sobres(carpeta_entidad, destino):
        try:
            contenido = paquetes.abrir(sobre, recepcion)
        except paquetes.ErrorPaquete:
            continue
        if contenido.get("tipo") != TIPO_PAQUETE or contenido.get("destino") != destino:
            continue
        try:
            bueno = hmac.compare_digest(mac_paquete(clave_invitacion, contenido), str(contenido.get("mac", "")))
        except (KeyError, TypeError):
            continue
        if bueno and (mejor is None or contenido.get("sello", "") > mejor.get("sello", "")):
            mejor = contenido
    return mejor


def unirse(carpeta_datos: Path | str, id_entidad: str):
    """Crea en este equipo la copia de la entidad con la clave que trae el paquete de la invitación."""
    from . import claves, entidad, equipo
    from . import sync_limitado

    pedido = equipo.leer_seccion(sync_limitado.SECCION).get(id_entidad)
    if not pedido or not pedido.get("invitacion"):
        raise DatoInvalido("Este equipo no ha pedido unirse a esa entidad con una invitación.")
    recepcion = claves.leer_recepcion(id_entidad, pedido["dispositivo"])
    clave_inv = claves.leer_invitacion(id_entidad, pedido["dispositivo"])
    if recepcion is None or clave_inv is None:
        raise DatoInvalido("Faltan en este equipo las claves con las que pidió unirse: vuelve a pedirlo.")
    contenido = paquete_de_socio(Path(pedido["carpeta"]) / id_entidad, pedido["dispositivo"], recepcion, clave_inv)
    if contenido is None:
        raise DatoInvalido("Todavía no ha llegado la aprobación: espera a que el administrador apruebe este equipo y "
                           "a que Dropbox lo traiga.")
    con = entidad.unirse_con_maestra(carpeta_datos, pedido["carpeta"], id_entidad,
                                     base64.b64decode(contenido["maestra"]), pedido["usuario"],
                                     nombre_dispositivo=pedido.get("nombre", ""), dispositivo=pedido["dispositivo"])
    todos = equipo.leer_seccion(sync_limitado.SECCION)
    todos.pop(id_entidad, None)
    equipo.guardar_seccion(sync_limitado.SECCION, todos)
    claves.borrar_invitacion(id_entidad, pedido["dispositivo"])
    return con
