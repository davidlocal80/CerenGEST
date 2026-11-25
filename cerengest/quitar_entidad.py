"""Quitar una entidad de este equipo y eliminarla para todos (P24).

**Quitar de este equipo** (cualquier usuario, con su contraseña): sincroniza antes y, si queda algo sin enviar, no
sigue sin confirmarlo. Puede dejar una copia final en la carpeta de copias. Borra la base local, sus copias de antes
de migrar, todas sus claves de este equipo en el almacén de Windows y sus entradas en `equipo.json`. Las copias de
seguridad se quedan (se abren con la clave de recuperación). La entidad sigue en los demás equipos y en Dropbox.
Una entidad que no se sincroniza solo está aquí: quitarla es eliminarla, y una real exige exportarla antes.

**Eliminar para todos** (solo un administrador, con su contraseña y la clave de recuperación; una entidad real,
además, con una exportación completa, cifrada y en Excel, en la carpeta de exportaciones): en la carpeta de la
entidad en Dropbox se borra todo y se deja solo una **marca firmada** (`ELIMINADA.json`) por este equipo. Así los
demás equipos distinguen «eliminada» de «Dropbox parado»: al sincronizar la ven, comprueban la firma con la clave
de un equipo de socio que ya conocen, no escriben nada más y se les ofrece quitarla. También se borra la carpeta de
la entidad en las carpetas de intercambio de los colaboradores. Después se quita de este equipo; las copias de
seguridad se quedan, salvo en una entidad de prueba.

Contra qué no protege: un equipo con una versión de antes de P24 no entiende la marca y podría volver a escribir su
diario en esa carpeta (lo que escriba no se aplica en ningún equipo que ya la haya quitado).
"""

from __future__ import annotations

import base64
import json
import shutil
from pathlib import Path

from .bd import ahora
from .terceros import DatoInvalido

MARCA = "ELIMINADA.json"
SERVICIO = "CerenGEST"


# --- Lo que hay de la entidad en este equipo ----------------------------------------------------------------------

def nombres_en_el_almacen(con) -> list[str]:
    """Todas las claves que esta entidad puede tener en el almacén de Windows de este equipo (no se puede listar
    el almacén: se borran por su nombre)."""
    id_entidad = con.execute("SELECT valor FROM metadatos WHERE clave = 'id'").fetchone()[0]
    nombres = [f"entidad:{id_entidad}", f"local:{id_entidad}", f"local-nueva:{id_entidad}",
               f"maestra-nueva:{id_entidad}", f"sesion:{id_entidad}"]
    for (disp,) in con.execute("SELECT id FROM dispositivos").fetchall():
        nombres += [f"firma:{id_entidad}:{disp}", f"recepcion:{id_entidad}:{disp}", f"invitacion:{id_entidad}:{disp}"]
    for (usuario,) in con.execute("SELECT id FROM usuarios").fetchall():
        nombres.append(f"google:{id_entidad}:{usuario}")
    return nombres


def sin_enviar(con) -> int:
    """Cambios de este equipo que aún no han salido a la carpeta de sincronización."""
    try:
        return con.execute("SELECT COUNT(*) FROM sync_cambios").fetchone()[0]
    except Exception:       # noqa: BLE001  (base sin sincronización)
        return 0


def borrar_del_equipo(carpeta_datos: Path | str, id_entidad: str, nombres_almacen: list[str], *,
                      carpeta_copias: Path | str | None = None, borrar_copias: bool = False) -> list[str]:
    """Borra de este equipo la base (cerrada), sus copias de antes de migrar, sus claves del almacén y sus entradas
    en la configuración de este equipo. Con `borrar_copias`, también sus copias de seguridad. Devuelve lo hecho."""
    import keyring

    from . import copias, entidad, equipo, sync_limitado
    from .web import sesion

    hecho = []
    ruta = entidad.ruta_entidad(carpeta_datos, id_entidad)
    for sufijo in ("", "-wal", "-shm", ".uniendo"):
        Path(str(ruta) + sufijo).unlink(missing_ok=True)
    hecho.append("la base de este equipo")
    antes = Path(carpeta_datos) / entidad.ANTES_DE_MIGRAR
    for carpeta in sorted(antes.glob(f"{id_entidad}_M*")) if antes.is_dir() else []:
        shutil.rmtree(carpeta, ignore_errors=True)
    for nombre in nombres_almacen:
        try:
            keyring.delete_password(SERVICIO, nombre)
        except Exception:       # noqa: BLE001  (no estaba)
            pass
    hecho.append("sus claves del almacén de Windows")
    datos = equipo.leer_seccion("entidades")
    usos = dict(datos.get("usos", {}))
    usos.pop(id_entidad, None)
    datos["usos"] = usos
    if datos.get("ultima_entidad") == id_entidad:
        datos.pop("ultima_entidad")
    equipo.guardar_seccion("entidades", datos)
    pedidos = equipo.leer_seccion(sync_limitado.SECCION)
    if pedidos.pop(id_entidad, None) is not None:
        equipo.guardar_seccion(sync_limitado.SECCION, pedidos)
    copias.anular_pendiente(id_entidad)
    sesion.archivo_instancia(id_entidad).unlink(missing_ok=True)
    if borrar_copias and carpeta_copias:
        shutil.rmtree(copias.carpeta_de(carpeta_copias, id_entidad), ignore_errors=True)
        hecho.append("sus copias de seguridad")
    return hecho


# --- La marca de «eliminada para todos» ------------------------------------------------------------------------

def _cuerpo(marca: dict) -> bytes:
    return json.dumps({k: v for k, v in marca.items() if k != "firma"}, sort_keys=True, separators=(",", ":")).encode()


def marcar_eliminada(con, cfg, usuario: str) -> Path:
    """Deja la marca firmada en la carpeta de la entidad y borra todo lo demás de esa carpeta (y lo de la entidad
    en las carpetas de intercambio, donde queda también la marca)."""
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

    from . import claves, sync_accesos

    firma = claves.leer_firma(cfg.entidad, cfg.dispositivo)
    if firma is None:
        raise DatoInvalido("Falta en este equipo su clave de firma de la sincronización: elimina la entidad desde el "
                           "equipo de otro socio.")
    marca = {"v": 1, "entidad": cfg.entidad, "dispositivo": cfg.dispositivo, "usuario": usuario, "fecha": ahora()}
    marca["firma"] = base64.b64encode(Ed25519PrivateKey.from_private_bytes(firma).sign(_cuerpo(marca))).decode()
    carpeta = cfg.carpeta_entidad
    carpeta.mkdir(parents=True, exist_ok=True)
    ruta = carpeta / MARCA
    ruta.write_text(json.dumps(marca, ensure_ascii=False, indent=1), encoding="utf-8")
    for hijo in carpeta.iterdir():
        if hijo.name == MARCA:
            continue
        if hijo.is_dir():
            shutil.rmtree(hijo, ignore_errors=True)
        else:
            hijo.unlink(missing_ok=True)
    for _, intercambio in sync_accesos.intercambios(con, cfg.carpeta):
        # la de cada colaborador se vacía y lleva la misma marca (su equipo no ve la carpeta de la entidad)
        destino = Path(intercambio) / cfg.entidad
        shutil.rmtree(destino, ignore_errors=True)
        if Path(intercambio).is_dir():
            destino.mkdir(parents=True, exist_ok=True)
            (destino / MARCA).write_text(json.dumps(marca, ensure_ascii=False, indent=1), encoding="utf-8")
    return ruta


def leer_marca(con, carpeta_entidad: Path) -> dict | None:
    """La marca de «eliminada para todos», si está y la firma un equipo de socio que esta base conoce."""
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

    from . import usuarios

    ruta = Path(carpeta_entidad) / MARCA
    if not ruta.exists():
        return None
    try:
        marca = json.loads(ruta.read_text(encoding="utf-8"))
        fila = con.execute("SELECT * FROM dispositivos WHERE id = ?", (marca["dispositivo"],)).fetchone()
        if fila is None or not fila["clave_firma"] or not usuarios.es_socio(con, fila["usuario_id"]):
            return None
        Ed25519PublicKey.from_public_bytes(base64.b64decode(fila["clave_firma"])).verify(
            base64.b64decode(marca["firma"]), _cuerpo(marca))
    except (OSError, ValueError, KeyError, TypeError, InvalidSignature):
        return None
    return marca if marca.get("entidad") == con.execute("SELECT valor FROM metadatos WHERE clave = 'id'"
                                                        ).fetchone()[0] else None


def texto_marca(marca: dict) -> str:
    return (f"Esta entidad la eliminó para todos «{marca.get('usuario')}» el {str(marca.get('fecha'))[:10]}. Ya no "
            "se sincroniza: quítala de este equipo (Configuración → Quitar o eliminar la entidad).")
