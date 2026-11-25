"""Equipo con acceso limitado (P6 · B1–B3, lado del colaborador).

1. **Pedir acceso** (pantalla de entidades): claves nuevas de firma y de recepción (al almacén de Windows),
   solicitud en la carpeta de intercambio y código de comprobación para leerlo por teléfono.
2. **Crear la copia** cuando llega el primer paquete: el primero se acepta tras comprobar por teléfono el código
   del equipo del socio que lo firma; los siguientes solo valen si los firma un equipo de socio ya conocido.
3. **Sincronizar**: paquete más reciente (claves, permisos, datos comunes), envío de lo propio (solo a sus
   compartimentos) y recepción de lo que le reenvían los socios.

Este equipo no tiene la maestra: no hace fotos ni copias con ella (su copia diaria va con su clave local) y, si se
pierde, se le da de alta otro equipo.
"""

from __future__ import annotations

from pathlib import Path

from . import claves, entidad, equipo
from . import sincronizacion as sync
from . import sync_diario as diario
from . import sync_paquetes as paquetes
from .bd import ahora, nuevo_id, transaccion
from .terceros import DatoInvalido

SECCION = "accesos_pedidos"          # en equipo.json: solicitudes de este equipo aún sin copia


# --- 1. Pedir acceso --------------------------------------------------------------------------------

def pedir_acceso(carpeta_datos: Path | str, carpeta_intercambio: Path | str, id_entidad: str, usuario: str,
                 nombre_equipo: str = "", *, invitacion: str | None = None) -> dict:
    """P24: con `invitacion` (el código que da el administrador), la solicitud lleva un MAC con su verificador y
    sirve también para un socio (en la carpeta de sincronización de la entidad, no en una de intercambio)."""
    import os

    from . import sync_invitaciones

    id_entidad, usuario = (id_entidad or "").strip().lower(), (usuario or "").strip().lower()
    if not entidad._ID_VALIDO.match(id_entidad):
        raise DatoInvalido("Escribe el identificador de la entidad que te ha dado el estudio (p. ej. «ceren»).",
                           campo="id")
    if not sync._NOMBRE_VALIDO.match(usuario):
        raise DatoInvalido("Escribe tu usuario en minúsculas y sin espacios (el que te ha dado el estudio).",
                           campo="usuario")
    if invitacion is not None and len(sync_invitaciones.limpiar(invitacion)) != 12:
        raise DatoInvalido("El código de invitación tiene 12 letras y cifras (p. ej. ABCD-EFGH-JKLM): revísalo.",
                           campo="invitacion")
    carpeta = Path((str(carpeta_intercambio) or "").strip())
    if not str(carpeta_intercambio).strip() or not carpeta.is_dir():
        raise DatoInvalido("No se encuentra esa carpeta de intercambio: ¿está bien escrita y está Dropbox en "
                           "marcha?", campo="carpeta")
    if entidad.ruta_entidad(carpeta_datos, id_entidad).exists():
        raise DatoInvalido(f"Este equipo ya tiene la entidad «{id_entidad}».", campo="id")
    dispositivo = nuevo_id()
    firma, recepcion = diario.nueva_clave_firma(), paquetes.nueva_clave_recepcion()
    claves.guardar_firma(id_entidad, dispositivo, firma)
    claves.guardar_recepcion(id_entidad, dispositivo, recepcion)
    nombre = (nombre_equipo or "").strip() or os.environ.get("COMPUTERNAME", "equipo")
    publica_firma, publica_recepcion = diario.publica_de(firma), paquetes.publica_recepcion(recepcion)
    extra = {}
    if invitacion is not None:
        clave_inv = sync_invitaciones.verificador(invitacion, id_entidad, usuario)
        claves.guardar_invitacion(id_entidad, dispositivo, clave_inv)
        extra["invitacion_mac"] = sync_invitaciones.mac_solicitud(
            clave_inv, entidad=id_entidad, usuario=usuario, dispositivo=dispositivo, clave_firma=publica_firma,
            clave_recepcion=publica_recepcion)
    paquetes.escribir_solicitud(carpeta / id_entidad, entidad=id_entidad, usuario=usuario, dispositivo=dispositivo,
                                nombre=nombre, clave_firma=publica_firma, clave_recepcion=publica_recepcion, **extra)
    pedidos = equipo.leer_seccion(SECCION)
    pedidos[id_entidad] = {"carpeta": str(carpeta), "usuario": usuario, "dispositivo": dispositivo,
                           "nombre": nombre, "fecha": ahora(), "invitacion": invitacion is not None}
    equipo.guardar_seccion(SECCION, pedidos)
    return {**pedidos[id_entidad], "id": id_entidad, "codigo": paquetes.codigo(publica_firma, publica_recepcion)}


def pedidos() -> list[dict]:
    """Solicitudes de este equipo pendientes de crear su copia, con su código y si ya hay paquete."""
    resultado = []
    for id_entidad, p in sorted(equipo.leer_seccion(SECCION).items()):
        firma = claves.leer_firma(id_entidad, p["dispositivo"])
        recepcion = claves.leer_recepcion(id_entidad, p["dispositivo"])
        if firma is None or recepcion is None:
            continue
        dato = {**p, "id": id_entidad,
                "codigo": paquetes.codigo(diario.publica_de(firma), paquetes.publica_recepcion(recepcion)),
                "paquete": None, "socio_listo": False}
        clave_inv = claves.leer_invitacion(id_entidad, p["dispositivo"]) if p.get("invitacion") else None
        if clave_inv is not None:
            from . import sync_invitaciones

            # P24: un socio invitado recibe la clave de la entidad (la comprueba el MAC de la invitación)
            if sync_invitaciones.paquete_de_socio(Path(p["carpeta"]) / id_entidad, p["dispositivo"], recepcion,
                                                  clave_inv):
                dato["socio_listo"] = True
                resultado.append(dato)
                continue
        try:
            contenido, codigo_socio = primer_paquete(Path(p["carpeta"]) / id_entidad, p["dispositivo"], recepcion)
            dato["paquete"] = {"codigo_socio": codigo_socio, "emisor": contenido["emisor"],
                               "socio": _socio_emisor(contenido)}
        except paquetes.ErrorPaquete:
            pass
        resultado.append(dato)
    return resultado


def anular_pedido(id_entidad: str) -> None:
    todos = equipo.leer_seccion(SECCION)
    p = todos.pop(id_entidad, None)
    equipo.guardar_seccion(SECCION, todos)
    if p:
        claves.borrar_firma(id_entidad, p["dispositivo"])
        claves.borrar_recepcion(id_entidad, p["dispositivo"])
        claves.borrar_invitacion(id_entidad, p["dispositivo"])


# --- 2. Primer paquete y copia ----------------------------------------------------------------------

def _dispositivo_en(contenido: dict, id_: str) -> dict | None:
    return next((d for d in contenido.get("datos", {}).get("dispositivos", []) if d.get("id") == id_), None)


def _socio_emisor(contenido: dict) -> str:
    d = _dispositivo_en(contenido, contenido["emisor"]) or {}
    nombres = {u["id"]: u["nombre"] for u in contenido.get("datos", {}).get("usuarios", [])}
    return f"{nombres.get(d.get('usuario_id'), d.get('usuario_id', '?'))} ({d.get('nombre', 'equipo')})"


def _valido(contenido: dict, destino: str) -> bool:
    return contenido.get("tipo") == "acceso" and contenido.get("destino") == destino


def primer_paquete(carpeta_entidad: Path, destino: str, recepcion: bytes) -> tuple[dict, str]:
    """El paquete más reciente, firmado por el equipo de socio que dice ser (aún no hay ninguno conocido: se
    confía en él tras comprobar por teléfono su código). Devuelve (contenido, código del equipo del socio)."""
    mejor = None
    for _, sobre in paquetes.leer_sobres(carpeta_entidad, destino):
        try:
            contenido = paquetes.abrir(sobre, recepcion)
        except paquetes.ErrorPaquete:
            continue
        emisor = _dispositivo_en(contenido, sobre["emisor"])
        if not _valido(contenido, destino) or not emisor or not emisor.get("clave_firma"):
            continue
        if not paquetes.firma_valida(sobre, emisor["clave_firma"]):
            continue
        if mejor is None or contenido.get("sello", "") > mejor[0].get("sello", ""):
            mejor = (contenido, paquetes.codigo(emisor["clave_firma"]))
    if mejor is None:
        raise paquetes.ErrorPaquete("todavía no hay ningún paquete de acceso para este equipo")
    return mejor


def mejor_paquete(con, cfg: sync.Config, recepcion: bytes) -> dict | None:
    """El paquete más reciente con firma válida de un equipo de socio ya conocido."""
    from . import usuarios

    conocidos = {f["id"]: f["clave_firma"] for f in con.execute(
        "SELECT * FROM dispositivos WHERE activo = 1 AND clave_firma IS NOT NULL").fetchall()
        if usuarios.es_socio(con, f["usuario_id"])}
    mejor = None
    for _, sobre in paquetes.leer_sobres(cfg.carpeta_entidad, cfg.dispositivo):
        publica = conocidos.get(sobre.get("emisor"))
        if not publica or not paquetes.firma_valida(sobre, publica):
            continue
        try:
            contenido = paquetes.abrir(sobre, recepcion)
        except paquetes.ErrorPaquete:
            continue
        if _valido(contenido, cfg.dispositivo) and contenido.get("entidad") == cfg.entidad and (
                mejor is None or contenido.get("sello", "") > mejor.get("sello", "")):
            mejor = contenido
    return mejor


def aplicar_paquete(con, contenido: dict) -> None:
    """Sustituye los datos comunes, usuarios, permisos y equipos por los del paquete (sin pasar al diario)."""
    columnas_de = {}
    # P24: la contraseña de quien usa este equipo vale solo aquí (la pone al entrar): el paquete no la pisa
    yo = con.execute("SELECT valor FROM metadatos WHERE clave = 'sync_usuario'").fetchone()
    local = con.execute("SELECT contrasena FROM usuarios WHERE id = ?", (yo[0],)).fetchone() if yo else None
    con.execute("PRAGMA foreign_keys = OFF")
    try:
        with transaccion(con):
            con.execute("UPDATE sync_control SET aplicando = 1 WHERE id = 1")
            for tabla, filas in contenido.get("datos", {}).items():
                if tabla not in paquetes.COMUNES and tabla not in (
                        "usuarios", "usuario_permisos", "usuario_expedientes", "dispositivos", "metadatos"):
                    continue
                columnas_de[tabla] = set(sync._columnas(con, tabla))
                if tabla == "metadatos":
                    for f in filas:
                        if f["clave"] in paquetes.METADATOS_DEL_PAQUETE:
                            sync._fijar_meta(con, f["clave"], f["valor"])
                    continue
                con.execute(f"DELETE FROM {tabla}")
                for f in filas:
                    cols = [c for c in f if c in columnas_de[tabla]]
                    con.execute(f"INSERT INTO {tabla} ({', '.join(cols)}) VALUES ({', '.join('?' for _ in cols)})",
                                [f[c] for c in cols])
            if local and local[0]:
                con.execute("UPDATE usuarios SET contrasena = ? WHERE id = ?", (local[0], yo[0]))
            sync._fijar_meta(con, "paquete_sello", contenido.get("sello", ""))
            con.execute("UPDATE sync_control SET aplicando = 0 WHERE id = 1")
    finally:
        con.execute("PRAGMA foreign_keys = ON")


def crear_copia(carpeta_datos: Path | str, id_entidad: str, codigo_socio: str):
    """Crea la base de este equipo a partir del primer paquete, si su código es el que el socio ha dicho."""
    pedido = equipo.leer_seccion(SECCION).get(id_entidad)
    if not pedido:
        raise DatoInvalido("Este equipo no ha pedido acceso a esa entidad.")
    recepcion = claves.leer_recepcion(id_entidad, pedido["dispositivo"])
    if recepcion is None:
        raise DatoInvalido("Falta en este equipo la clave con la que pidió el acceso: vuelve a pedirlo.")
    try:
        contenido, codigo = primer_paquete(Path(pedido["carpeta"]) / id_entidad, pedido["dispositivo"], recepcion)
    except paquetes.ErrorPaquete as exc:
        raise DatoInvalido(f"No se puede crear la copia: {exc}. Espera a que un socio apruebe el acceso y "
                           "sincronice.") from exc
    if paquetes._limpiar_codigo(codigo_socio) != codigo:
        raise DatoInvalido("El código no coincide con el del socio: no sigas y avisa al estudio.", campo="codigo")
    if not contenido.get("activo"):
        raise DatoInvalido("El estudio ha retirado el acceso de este equipo.")
    meta = {f["clave"]: f["valor"] for f in contenido["datos"].get("metadatos", [])}
    con = entidad.crear_copia_limitada(carpeta_datos, id_entidad, meta.get("nombre", id_entidad), meta.get("tipo", ""))
    try:
        aplicar_paquete(con, contenido)
        with transaccion(con):
            for clave, valor in (("sync_carpeta", pedido["carpeta"]), ("sync_usuario", pedido["usuario"]),
                                 ("sync_dispositivo", pedido["dispositivo"]),
                                 ("sync_generacion", str(contenido["generacion"])), ("sync_seq", "0"),
                                 ("sync_hash", diario.HASH_CERO)):
                sync._fijar_meta(con, clave, valor)
        informe = sincronizar(con)
        sync.anotar_estado(con, informe=informe)
    except Exception:
        ruta = entidad.ruta_de(con)
        con.close()
        for sufijo in ("", "-wal", "-shm"):
            Path(str(ruta) + sufijo).unlink(missing_ok=True)
        claves.borrar_local(id_entidad)
        raise
    todos = equipo.leer_seccion(SECCION)
    todos.pop(id_entidad, None)
    equipo.guardar_seccion(SECCION, todos)
    return con


# --- 3. Sincronizar ---------------------------------------------------------------------------------

def _cambiar_generacion(con, generacion: int) -> None:
    with transaccion(con):
        sync._fijar_meta(con, "sync_generacion", str(generacion))
        sync._fijar_meta(con, "sync_seq", "0")
        sync._fijar_meta(con, "sync_hash", diario.HASH_CERO)
        con.execute("DELETE FROM sync_lecturas")


def sincronizar(con) -> sync.Informe:
    from . import sync_recepcion

    cfg = sync.configuracion(con)
    if cfg is None:
        raise sync.ErrorSincronizacion("Esta entidad no está vinculada a ninguna carpeta de intercambio.")
    if not cfg.carpeta.exists():
        raise sync.ErrorSincronizacion(f"No se encuentra la carpeta de intercambio {cfg.carpeta}.")
    sync.comprobar_si_eliminada(con, cfg)       # P24
    firma = claves.leer_firma(cfg.entidad, cfg.dispositivo)
    recepcion = claves.leer_recepcion(cfg.entidad, cfg.dispositivo)
    if firma is None or recepcion is None:
        raise sync.ErrorSincronizacion("Faltan en este equipo sus claves de la sincronización: pide al estudio que "
                                       "dé de alta este equipo otra vez.")
    contenido = mejor_paquete(con, cfg, recepcion)
    if contenido is None:
        raise sync.ErrorSincronizacion("No se encuentra el paquete de acceso de este equipo en la carpeta de "
                                       "intercambio.")
    informe = sync.Informe()
    if contenido.get("sello", "") > (sync._meta(con, "paquete_sello") or ""):
        aplicar_paquete(con, contenido)
    if int(contenido["generacion"]) > cfg.generacion:
        _cambiar_generacion(con, int(contenido["generacion"]))
        informe.generacion_nueva = int(contenido["generacion"])
        cfg = sync.configuracion(con)
    if not contenido.get("activo"):
        informe.avisos.append("El estudio ha retirado el acceso de este equipo: ya no se envía ni se recibe nada.")
        return informe
    llavero = diario.Llavero()
    for comp, epoca, clave in contenido.get("claves", []):
        llavero.anadir(comp, int(epoca), clave=paquetes._de64(clave))
    informe.enviados = sync._enviar(con, cfg, llavero, firma)
    informe.recibidos, informe.avisos = sync_recepcion.recibir(con, cfg, llavero, limitado=True)
    return informe
