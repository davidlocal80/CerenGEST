"""Rotación de la clave maestra (P6 · B5): baja de un socio o pérdida de un equipo de socio.

Un socio la lanza desde «Configuración → Copias y claves», en dos pasos: `preparar` genera la maestra nueva y
enseña su clave de recuperación (queda en el almacén con nombre provisional); `confirmar` exige teclear su grupo de
control (prueba de que se ha impreso o copiado) y entonces:

1. sincroniza en la generación actual (lo pendiente sale con la maestra de siempre);
2. escribe un paquete con la maestra nueva para cada equipo de socio activo, en ``g<N>/_accesos/`` (los equipos
   de los socios dados de baja no lo reciben);
3. guarda la maestra anterior en `claves_anteriores` (para restaurar copias antiguas), pasa a la generación
   ``g<N+1>`` y vuelve a subir todo, como la primera vez, con su foto.

Los demás equipos de socio encuentran su paquete al sincronizar (`revisar`), terminan lo que tenían en la
generación vieja y pasan a la nueva. Los equipos limitados reciben sus claves nuevas en su paquete. La carpeta de
la generación anterior se deja de leer y se puede archivar.
"""

from __future__ import annotations

import base64

from . import claves, entidad
from . import sincronizacion as sync
from . import sync_diario as diario
from . import sync_paquetes as paquetes
from .bd import ahora, transaccion
from .terceros import DatoInvalido


def _exigir(con, quien: str | None) -> sync.Config:
    from . import usuarios

    usuarios._exigir_socio(con, quien)
    cfg = sync.configuracion(con)
    if cfg is None:
        raise DatoInvalido("La entidad no está vinculada a la carpeta de sincronización: no hace falta cambiar la "
                           "clave de los diarios (basta con no dar la clave de recuperación anterior).")
    return cfg


def preparar(con, *, quien: str | None = None) -> str:
    """Genera la maestra nueva (provisional) y devuelve su clave de recuperación para imprimirla."""
    _exigir(con, quien)
    nueva = claves.generar_clave()
    claves.guardar_maestra_nueva(entidad.info(con).id, nueva)
    return claves.a_recuperacion(nueva)


def pendiente(con) -> str | None:
    """Clave de recuperación de una rotación preparada y sin confirmar (o None)."""
    nueva = claves.leer_maestra_nueva(entidad.info(con).id)
    return claves.a_recuperacion(nueva) if nueva else None


def anular(con) -> None:
    claves.borrar_maestra_nueva(entidad.info(con).id)


def _a_generacion(con, generacion: int, anterior: bytes, nueva: bytes) -> None:
    """Pasa este equipo a otra generación (dentro de una transacción)."""
    con.execute("INSERT OR IGNORE INTO claves_anteriores (generacion, huella, clave, hasta) VALUES (?, ?, ?, ?)",
                (generacion - 1, claves.huella(anterior), anterior.hex(), ahora()))
    sync._fijar_meta(con, "sync_generacion", str(generacion))
    sync._fijar_meta(con, "sync_seq", "0")
    sync._fijar_meta(con, "sync_hash", diario.HASH_CERO)
    sync._fijar_meta(con, entidad.HUELLA, claves.huella(nueva))
    for tabla in ("sync_lecturas", "sync_reenvios", "sync_reenvio_compartimentos", "sync_paquetes"):
        con.execute(f"DELETE FROM {tabla}")


def confirmar(con, maestra: bytes, control: str, *, quien: str | None = None) -> dict:
    """Cambia la maestra. `control`: el último grupo de la clave de recuperación nueva, tecleado."""
    cfg = _exigir(con, quien)
    id_entidad = cfg.entidad
    nueva = claves.leer_maestra_nueva(id_entidad)
    if nueva is None:
        raise DatoInvalido("No hay ninguna clave nueva preparada: vuelve a empezar.")
    esperado = claves.a_recuperacion(nueva).rsplit("-", 1)[1]
    if "".join(c for c in (control or "").upper() if c.isalnum()) != esperado:
        raise DatoInvalido("Ese no es el último grupo de la clave de recuperación nueva. Imprímela o cópiala y "
                           "escribe su último grupo de 4 caracteres.", campo="control")
    firma = claves.leer_firma(id_entidad, cfg.dispositivo)
    sync.sincronizar(con, maestra)                    # lo pendiente, con la maestra de siempre
    cfg = sync.configuracion(con)
    generacion = cfg.generacion + 1
    sin_paquete = []
    for d in con.execute("SELECT d.*, u.nombre AS persona FROM dispositivos d JOIN usuarios u ON u.id = d.usuario_id"
                         " WHERE d.activo = 1 AND u.activo = 1 AND u.perfil = 'socio' AND d.id <> ?",
                         (cfg.dispositivo,)).fetchall():
        if not d["clave_recepcion"]:
            sin_paquete.append(f"{d['persona']} ({d['nombre']})")
            continue
        contenido = {"tipo": "maestra", "entidad": id_entidad, "generacion": generacion, "destino": d["id"],
                     "emisor": cfg.dispositivo, "sello": sync._siguiente_hlc(con, cfg.dispositivo),
                     "maestra": base64.b64encode(nueva).decode()}
        paquetes.escribir(paquetes.ruta_paquete(cfg.carpeta_entidad, cfg.generacion, d["id"], cfg.dispositivo),
                          paquetes.cerrar(contenido, entidad=id_entidad, emisor=cfg.dispositivo, destino=d["id"],
                                          recepcion_destino=d["clave_recepcion"], firma_emisor=firma))
    with transaccion(con):
        _a_generacion(con, generacion, maestra, nueva)
        sync.todo_como_altas(con)
    claves.guardar_en_almacen(id_entidad, nueva, sustituir=True)
    claves.borrar_maestra_nueva(id_entidad)
    informe = sync.sincronizar(con, nueva)
    return {"generacion": generacion, "sin_paquete": sin_paquete, "informe": informe}


def revisar(con, cfg: sync.Config, maestra: bytes, firma: bytes, informe) -> tuple[bytes, sync.Config]:
    """Si otro socio ha cambiado la maestra, termina la generación actual y pasa a la nueva. Devuelve la maestra
    y la configuración con las que seguir."""
    from . import sync_recepcion, usuarios

    recepcion = claves.leer_recepcion(cfg.entidad, cfg.dispositivo)
    if recepcion is None:
        return maestra, cfg
    mejor = None
    for _, sobre in paquetes.leer_sobres(cfg.carpeta_entidad, cfg.dispositivo):
        emisor = con.execute("SELECT * FROM dispositivos WHERE id = ? AND activo = 1", (sobre["emisor"],)).fetchone()
        if (not emisor or emisor["id"] == cfg.dispositivo or not emisor["clave_firma"]
                or not usuarios.es_socio(con, emisor["usuario_id"])
                or not paquetes.firma_valida(sobre, emisor["clave_firma"])):
            continue
        try:
            contenido = paquetes.abrir(sobre, recepcion)
        except paquetes.ErrorPaquete:
            continue
        if (contenido.get("tipo") == "maestra" and contenido.get("entidad") == cfg.entidad
                and int(contenido.get("generacion", 0)) > cfg.generacion
                and (mejor is None or int(contenido["generacion"]) > int(mejor["generacion"]))):
            mejor = contenido
    if mejor is None:
        return maestra, cfg
    # Lo último de la generación actual, con la maestra de siempre.
    llavero = diario.llavero_de_socio(con, maestra)
    sync._enviar(con, cfg, llavero, firma)
    sync_recepcion.recibir(con, cfg, llavero)
    nueva = base64.b64decode(mejor["maestra"])
    generacion = int(mejor["generacion"])
    with transaccion(con):
        _a_generacion(con, generacion, maestra, nueva)
    claves.guardar_en_almacen(cfg.entidad, nueva, sustituir=True)
    informe.generacion_nueva = generacion
    informe.avisos.append(f"Un socio ha cambiado la clave de la entidad: este equipo ha pasado a la generación "
                          f"{generacion}. Pide la clave de recuperación nueva impresa.")
    return nueva, sync.configuracion(con)
