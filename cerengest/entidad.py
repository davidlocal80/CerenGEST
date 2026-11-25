"""Base de datos cifrada (SQLCipher) de una entidad.

Una entidad = un archivo `<id>.cgdb` autocontenido y portable. Desde P5 la base de cada equipo va cifrada con la
clave local de ese equipo; la clave maestra (la de recuperación) cifra las copias y los diarios. Las dos están en el
almacén de credenciales de Windows (ver `claves`). Si este equipo no tiene la maestra (otro PC, reinstalación), se
introduce con la clave de recuperación.
"""

from __future__ import annotations

import hmac
import os
import re
import shutil
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import sqlcipher3

from . import claves, esquema
from .bd import ahora, transaccion

EXTENSION = ".cgdb"
TIPOS_ENTIDAD = ("comunidad_bienes", "persona_fisica", "grupo")     # P25: pareja, familia o grupo sin NIF
_ID_VALIDO = re.compile(r"^[a-z0-9][a-z0-9_-]{1,39}$")


class ErrorEntidad(ValueError):
    """Errores de la entidad que se enseñan a la persona tal cual (por eso es ValueError: `ejecutar` los recoge)."""


class ClaveIncorrecta(ErrorEntidad):
    """La clave no abre la base (o el archivo no es una base de CerenGEST)."""


class ClaveNoDisponible(ErrorEntidad):
    """No hay clave en el almacén de Windows para esta entidad."""


@dataclass(frozen=True)
class InfoEntidad:
    id: str
    nombre: str
    tipo: str
    creada: str
    version_esquema: int


def ruta_entidad(carpeta: Path | str, id_entidad: str) -> Path:
    return Path(carpeta) / f"{id_entidad}{EXTENSION}"


def _conectar(ruta: Path, clave: bytes) -> sqlcipher3.Connection:
    # check_same_thread=False: la base se abre al arrancar y las peticiones las atiende el único hilo de trabajo de
    # waitress (P5). Nunca hay dos hilos usándola a la vez (`threads=1`).
    con = sqlcipher3.connect(str(ruta), isolation_level=None, check_same_thread=False)
    # Clave en bruto (32 bytes): sin derivación PBKDF2, porque ya es aleatoria.
    con.execute(f"PRAGMA key = \"x'{clave.hex()}'\"")
    try:
        con.execute("SELECT count(*) FROM sqlite_master").fetchone()
    except sqlcipher3.DatabaseError as exc:
        con.close()
        raise ClaveIncorrecta(f"No se puede abrir {ruta.name}: clave incorrecta o archivo dañado.") from exc
    con.execute("PRAGMA foreign_keys = ON")
    # La sincronización en segundo plano (P6) abre otra conexión: si una está escribiendo, la otra espera.
    con.execute("PRAGMA busy_timeout = 5000")
    # WAL: escrituras rápidas y seguras ante cortes de luz. Crea dos archivos
    # auxiliares (-wal, -shm) junto a la base, cifrados igualmente.
    con.execute("PRAGMA journal_mode = WAL")
    con.execute("PRAGMA synchronous = NORMAL")
    con.row_factory = sqlcipher3.Row
    return con


def crear_entidad(
    carpeta: Path | str, id_entidad: str, nombre: str, tipo: str
) -> tuple[sqlcipher3.Connection, str]:
    """Crea una entidad nueva. Devuelve la conexión y la clave de recuperación (la maestra).

    La clave de recuperación solo se muestra aquí: hay que imprimirla y guardarla.
    """
    if not _ID_VALIDO.match(id_entidad):
        raise ErrorEntidad("El identificador debe ir en minúsculas, sin espacios (p. ej. «ceren», «david»).")
    if tipo not in TIPOS_ENTIDAD:
        raise ErrorEntidad(f"Tipo de entidad desconocido: {tipo}. Válidos: {', '.join(TIPOS_ENTIDAD)}.")
    maestra = claves.generar_clave()
    con = _crear_base(carpeta, id_entidad, [("nombre", nombre), ("tipo", tipo), ("creada", ahora()),
                                            (HUELLA, claves.huella(maestra))])
    if tipo == "persona_fisica":
        from . import persona       # P15: sus bolsas de partida (lo personal, sin socios)

        persona.preparar(con)
    elif tipo == "grupo":
        from . import grupo         # P25: lo común, sus categorías y el identificador que hace de NIF

        grupo.preparar(con)
    claves.guardar_en_almacen(id_entidad, maestra)
    return con, claves.a_recuperacion(maestra)


DE_PRUEBA = "de_prueba"     # P24: en `metadatos` (se sincroniza): «1» de prueba, «0» real; sin fila, sin marcar


def de_prueba(con: sqlcipher3.Connection) -> bool | None:
    """P24: True si la entidad es de prueba, False si es real, None si es de antes y aún no se ha marcado."""
    fila = con.execute("SELECT valor FROM metadatos WHERE clave = ?", (DE_PRUEBA,)).fetchone()
    return None if fila is None else fila[0] == "1"


def marcar_de_prueba(con: sqlcipher3.Connection, valor: bool) -> None:
    with transaccion(con):
        con.execute("INSERT INTO metadatos (clave, valor) VALUES (?, ?)"
                    " ON CONFLICT(clave) DO UPDATE SET valor = excluded.valor", (DE_PRUEBA, "1" if valor else "0"))


def crear_con_administrador(carpeta: Path | str, id_entidad: str, nombre: str, tipo: str, *, usuario: str,
                            nombre_usuario: str, contrasena: str, repetida: str, clase: str | None = None,
                            prueba: bool = False) -> tuple[sqlcipher3.Connection, str]:
    """P24: crea la entidad con su administrador (un socio con su contraseña), sus módulos de partida y la marca de
    prueba. Todo se comprueba antes de crear nada. Devuelve la conexión y la clave de recuperación."""
    from . import modulos
    from . import usuarios as us
    from .terceros import DatoInvalido

    nombre = (nombre or "").strip()
    usuario = (usuario or "").strip().lower()
    nombre_usuario = (nombre_usuario or "").strip()
    if not nombre:
        raise DatoInvalido("Escribe el nombre de la entidad.", campo="nombre")
    if not _ID_VALIDO.match(id_entidad or ""):
        raise ErrorEntidad("El código de la entidad debe ir en minúsculas, sin espacios (p. ej. «ceren», «david»).")
    if tipo not in TIPOS_ENTIDAD:
        raise ErrorEntidad(f"Tipo de entidad desconocido: {tipo}.")
    if not us._ID_VALIDO.match(usuario) or usuario == us.USUARIO_SISTEMA:
        raise DatoInvalido("El usuario va en minúsculas, sin espacios (p. ej. «david»).", campo="usuario")
    if not nombre_usuario:
        raise DatoInvalido("Escribe el nombre del administrador.", campo="nombre_usuario")
    if contrasena != repetida:
        raise DatoInvalido("Las dos contraseñas no coinciden.", campo="contrasena")
    if len(contrasena or "") < us.LARGO_MINIMO_CONTRASENA:
        raise DatoInvalido(f"La contraseña debe tener al menos {us.LARGO_MINIMO_CONTRASENA} caracteres.",
                           campo="contrasena")
    usados = modulos.de_partida(clase or modulos.clase_de_partida(tipo))
    con, recuperacion = crear_entidad(carpeta, id_entidad, nombre, tipo)
    try:
        with transaccion(con):
            us.crear(con, usuario, nombre_usuario, "socio")
            us.fijar_contrasena(con, usuario, contrasena)
            modulos.guardar(con, usados, antes=set())
            marcar_de_prueba(con, prueba)
    except Exception:
        ruta = ruta_de(con)
        con.close()
        borrar_entidad_local(ruta, id_entidad)
        raise
    return con, recuperacion


def borrar_entidad_local(ruta: Path, id_entidad: str) -> None:
    """Borra los archivos de la base y sus claves de este equipo (una entidad recién creada que no ha salido bien)."""
    for sufijo in ("", "-wal", "-shm"):
        Path(str(ruta) + sufijo).unlink(missing_ok=True)
    claves.borrar_de_almacen(id_entidad)
    claves.borrar_local(id_entidad)


def _crear_base(carpeta: Path | str, id_entidad: str, metadatos: list[tuple[str, str]]) -> sqlcipher3.Connection:
    """Base nueva con clave local, el esquema y sus datos iniciales."""
    ruta = ruta_entidad(carpeta, id_entidad)
    if ruta.exists():
        raise ErrorEntidad(f"Ya existe la entidad {ruta}.")
    claves.comprobar_libre(id_entidad)  # otra base con el mismo id en este equipo: no se pisa su clave
    ruta.parent.mkdir(parents=True, exist_ok=True)
    local = claves.generar_clave()
    con = _conectar(ruta, local)
    try:
        with transaccion(con):
            con.execute("CREATE TABLE metadatos (clave TEXT PRIMARY KEY, valor TEXT NOT NULL)")
            con.executemany("INSERT INTO metadatos (clave, valor) VALUES (?, ?)",
                            [("id", id_entidad), ("version_esquema", "0"), *metadatos])
        esquema.migrar(con)
    except Exception:
        con.close()
        ruta.unlink(missing_ok=True)
        raise
    claves.guardar_local(id_entidad, local)
    return con


ACCESO_LIMITADO = "acceso_limitado"   # en `metadatos`, propio de este equipo (no se sincroniza)


def crear_copia_limitada(carpeta: Path | str, id_entidad: str, nombre: str, tipo: str) -> sqlcipher3.Connection:
    """Base de un equipo con acceso limitado (P6 · B3): mismo esquema y datos iniciales, clave local y **sin
    maestra**. Los datos comunes y los de sus expedientes llegan con el paquete de acceso y los diarios."""
    if not _ID_VALIDO.match(id_entidad):
        raise ErrorEntidad("El identificador de la entidad no es válido.")
    return _crear_base(carpeta, id_entidad, [("nombre", nombre or id_entidad),
                                             ("tipo", tipo if tipo in TIPOS_ENTIDAD else TIPOS_ENTIDAD[0]),
                                             ("creada", ahora()), (ACCESO_LIMITADO, "1")])


def es_limitada(con: sqlcipher3.Connection) -> bool:
    fila = con.execute("SELECT valor FROM metadatos WHERE clave = ?", (ACCESO_LIMITADO,)).fetchone()
    return bool(fila and fila[0] == "1")


def _id_desde_ruta(ruta: Path) -> str:
    return ruta.stem


HUELLA = "huella_maestra"  # en `metadatos`, propia de cada equipo (no se sincroniza)
ANTES_DE_MIGRAR = "antes-de-migrar"
CONSERVAR_ANTES_DE_MIGRAR = 5


def es_su_recuperacion(con: sqlcipher3.Connection, texto_recuperacion: str) -> bool:
    """P24: ¿es esta la clave de recuperación de la entidad abierta? Se compara por su huella (la de este equipo o,
    si no la tiene, la de la clave guardada en el almacén). Una clave mal escrita da False, no un error."""
    try:
        maestra = claves.desde_recuperacion(texto_recuperacion)
    except claves.ClaveRecuperacionInvalida:
        return False
    fila = con.execute("SELECT valor FROM metadatos WHERE clave = ?", (HUELLA,)).fetchone()
    if fila and fila[0]:
        return hmac.compare_digest(fila[0], claves.huella(maestra))
    id_entidad = con.execute("SELECT valor FROM metadatos WHERE clave = 'id'").fetchone()[0]
    guardada = claves.leer_de_almacen(id_entidad)
    return guardada is not None and hmac.compare_digest(guardada, maestra)


def copiar_antes_de_migrar(con: sqlcipher3.Connection, ruta: Path, version: int) -> Path:
    """Copia tal cual los archivos de la base (`.cgdb`, `-wal`, `-shm`) a
    `<datos>/antes-de-migrar/<id>_M<nn>_<fecha>/`. Se conservan las 5 últimas de cada entidad."""
    id_entidad = _id_desde_ruta(ruta)
    raiz = ruta.parent / ANTES_DE_MIGRAR
    destino = raiz / f"{id_entidad}_M{version:02d}_{datetime.now():%Y-%m-%d_%H%M%S}"
    destino.mkdir(parents=True, exist_ok=True)
    con.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    for sufijo in ("", "-wal", "-shm"):
        origen = Path(str(ruta) + sufijo)
        if origen.exists():
            shutil.copy2(origen, destino / origen.name)
    anteriores = sorted((c for c in raiz.iterdir() if c.is_dir() and c.name.startswith(f"{id_entidad}_M")),
                        key=lambda c: c.name[len(id_entidad) + 5:])  # por fecha, sin contar el número de versión
    for vieja in anteriores[:-CONSERVAR_ANTES_DE_MIGRAR]:
        shutil.rmtree(vieja, ignore_errors=True)
    return destino


def _migrar(con: sqlcipher3.Connection, ruta: Path) -> None:
    """Migra el esquema si hace falta, con una copia de la base antes de tocar nada."""
    actual = esquema.version(con)
    if actual >= esquema.VERSION_ACTUAL:
        esquema.migrar(con)  # da el aviso si la base es de un programa más nuevo
        return
    copia = copiar_antes_de_migrar(con, ruta, actual)
    try:
        esquema.migrar(con)
    except Exception as exc:
        raise ErrorEntidad(
            f"No se ha podido poner al día la base de «{_id_desde_ruta(ruta)}» ({exc}). No se ha cambiado nada; "
            f"hay una copia de la base de antes en {copia}."
        ) from exc


def _rekey(con: sqlcipher3.Connection, clave: bytes) -> None:
    con.execute(f"PRAGMA rekey = \"x'{clave.hex()}'\"")


def _intentar(ruta: Path, clave: bytes | None) -> sqlcipher3.Connection | None:
    if clave is None:
        return None
    try:
        return _conectar(ruta, clave)
    except ClaveIncorrecta:
        return None


def _fijar_huella(con: sqlcipher3.Connection, maestra: bytes) -> None:
    with transaccion(con):
        con.execute("INSERT OR REPLACE INTO metadatos (clave, valor) VALUES (?, ?)", (HUELLA, claves.huella(maestra)))


def _pasar_a_clave_local(con: sqlcipher3.Connection, ruta: Path, id_entidad: str,
                         maestra: bytes) -> sqlcipher3.Connection:
    """Base anterior a P5, cifrada con la maestra: pasa a la clave local de este equipo.

    Orden pensado para que un corte en cualquier punto deje una base que se abre: primero se guarda la clave local
    en el almacén (si ya había una de un intento anterior, se usa esa), después `rekey`, se cierra y se vuelve a
    abrir con la local para comprobarlo. Si el corte llega antes del `rekey`, la base sigue con la maestra y el
    siguiente arranque repite; si llega después, ya se abre con la local."""
    local = claves.leer_local(id_entidad) or claves.generar_clave()
    claves.guardar_local(id_entidad, local)
    _rekey(con, local)
    con.close()
    con = _conectar(ruta, local)
    _fijar_huella(con, maestra)
    return con


def abrir_entidad(ruta: Path | str, clave: bytes | None = None) -> sqlcipher3.Connection:
    """Abre una entidad existente con las claves del almacén de Windows (o con la indicada, sin convertir nada).

    Prueba, por este orden: la clave local; la local nueva de un cambio de clave que se cortó (y lo termina); la
    maestra, si la base es anterior a P5 (y entonces la pasa a la clave local)."""
    ruta = Path(ruta)
    if not ruta.exists():
        raise ErrorEntidad(f"No existe {ruta}.")
    if clave is not None:
        con = _conectar(ruta, clave)
        _migrar(con, ruta)
        return con
    id_entidad = _id_desde_ruta(ruta)
    local, provisional = claves.leer_local(id_entidad), claves.leer_local_provisional(id_entidad)
    maestra = claves.leer_de_almacen(id_entidad)
    if local is None and provisional is None and maestra is None:
        raise ClaveNoDisponible(
            f"Este equipo no tiene la clave de «{id_entidad}». Introdúcela con la clave de recuperación."
        )
    con = _intentar(ruta, local)
    if con is not None:
        if provisional is not None:
            claves.borrar_local_provisional(id_entidad)  # cambio de clave que se cortó al final: ya da igual
    elif (con := _intentar(ruta, provisional)) is not None:
        claves.guardar_local(id_entidad, provisional, sustituir=True)  # termina el cambio de clave cortado
        claves.borrar_local_provisional(id_entidad)
    elif (con := _intentar(ruta, maestra)) is not None:
        con = _pasar_a_clave_local(con, ruta, id_entidad, maestra)
    else:
        raise ClaveIncorrecta(
            f"No se puede abrir {ruta.name} con las claves de este equipo: restaura una copia de seguridad "
            "(con la clave de recuperación) o rehaz la base desde los diarios de sincronización."
        )
    _migrar(con, ruta)
    return con


def restaurar_con_recuperacion(ruta: Path | str, texto_recuperacion: str,
                               sustituir: bool = False) -> sqlcipher3.Connection:
    """Guarda en este equipo la clave maestra (de recuperación) de la entidad y la abre.

    - Base anterior a P5 (cifrada con la maestra): se abre con ella y pasa a clave local.
    - Base con clave local en este equipo: se abre con la local y se comprueba que la clave de recuperación es la
      de esta entidad (por su huella).
    - Base cuya clave local se perdió: no se puede abrir (la maestra no la descifra). Hay que restaurar una copia
      o rehacerla desde los diarios.

    Si el almacén ya guarda otra clave maestra con ese id, no se pisa salvo `sustituir` (la persona lo confirma)."""
    ruta = Path(ruta)
    if not ruta.exists():
        raise ErrorEntidad(f"No existe {ruta}.")
    id_entidad = _id_desde_ruta(ruta)
    maestra = claves.desde_recuperacion(texto_recuperacion)
    if not sustituir:
        claves.comprobar_libre(id_entidad, maestra, local=False)
    con = _intentar(ruta, claves.leer_local(id_entidad))
    if con is not None:
        guardada = (con.execute("SELECT valor FROM metadatos WHERE clave = ?", (HUELLA,)).fetchone() or [None])[0]
        if guardada and guardada != claves.huella(maestra):
            con.close()
            raise ClaveIncorrecta("Esa clave de recuperación no es la de esta entidad.")
    elif (con := _intentar(ruta, maestra)) is not None:
        con = _pasar_a_clave_local(con, ruta, id_entidad, maestra)
    else:
        raise ClaveIncorrecta(
            f"La clave de recuperación no abre {ruta.name}. Si es la correcta, la base estaba cifrada con la clave "
            "de un equipo que ya no está: restaura una copia de seguridad o rehaz la base desde los diarios."
        )
    try:
        claves.guardar_en_almacen(id_entidad, maestra, sustituir=sustituir)
        _fijar_huella(con, maestra)
        _migrar(con, ruta)
    except Exception:
        con.close()
        raise
    return con


def unirse_a_entidad(
    carpeta_local: Path | str,
    carpeta_sync: Path | str,
    id_entidad: str,
    texto_recuperacion: str,
    usuario: str,
    nombre_dispositivo: str = "",
) -> sqlcipher3.Connection:
    """Crea en este equipo la copia local de una entidad que ya existe en la carpeta de sincronización: parte de
    la foto más reciente (P6), le aplica las migraciones que falten y después lo posterior de los diarios.

    P24: con la clave de recuperación queda solo como recuperación; lo normal es la invitación
    (`sync_invitaciones.unirse`, que llama a `unirse_con_maestra`)."""
    if not (Path(carpeta_sync) / id_entidad).is_dir():
        raise ErrorEntidad(f"No hay ninguna entidad «{id_entidad}» en {carpeta_sync}.")
    return unirse_con_maestra(carpeta_local, carpeta_sync, id_entidad, claves.desde_recuperacion(texto_recuperacion),
                              usuario, nombre_dispositivo)


def unirse_con_maestra(carpeta_local: Path | str, carpeta_sync: Path | str, id_entidad: str, maestra: bytes,
                       usuario: str, nombre_dispositivo: str = "", *, dispositivo: str | None = None
                       ) -> sqlcipher3.Connection:
    """Como `unirse_a_entidad`, con la maestra ya en la mano. Con `dispositivo` (P24, invitación), este equipo sigue
    con el identificador y la clave de firma con los que pidió unirse, que el administrador ya dio de alta."""
    from . import sincronizacion, sync_fotos

    carpeta_entidad = Path(carpeta_sync) / id_entidad
    if not carpeta_entidad.is_dir():
        raise ErrorEntidad(f"No hay ninguna entidad «{id_entidad}» en {carpeta_sync}.")
    ruta = ruta_entidad(carpeta_local, id_entidad)
    if ruta.exists():
        raise ErrorEntidad(f"Ya existe {ruta} en este equipo.")
    claves.comprobar_libre(id_entidad, maestra)
    generacion = sync_fotos.generacion_actual(carpeta_entidad)
    fotos = sync_fotos.mas_recientes(carpeta_entidad / f"g{generacion}")
    if not fotos:
        raise ErrorEntidad("Todavía no hay ninguna foto de la entidad en la carpeta de sincronización. Abre "
                           "CerenGEST en un equipo que ya tenga la entidad y sincroniza.")
    ruta.parent.mkdir(parents=True, exist_ok=True)
    local = claves.generar_clave()
    temporal = ruta.with_name(ruta.name + ".uniendo")
    con = None
    try:
        for foto in fotos:                 # si la más reciente no se lee (a medio bajar), la anterior
            shutil.copy2(foto, temporal)
            try:
                con = _conectar(temporal, maestra)
                break
            except ClaveIncorrecta:
                temporal.unlink(missing_ok=True)
        if con is None:
            raise ErrorEntidad("Las fotos de la entidad no se abren con esa clave de recuperación: ¿es la de esta "
                               "entidad?")
        datos = dict(con.execute("SELECT clave, valor FROM metadatos").fetchall())
        if datos.get("id") != id_entidad or datos.get(HUELLA) != claves.huella(maestra):
            raise ErrorEntidad("La foto no es de esta entidad.")
        _rekey(con, local)
        con.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        con.execute("PRAGMA journal_mode = DELETE")
        con.close()
        con = None
        for sufijo in ("-wal", "-shm"):
            Path(str(temporal) + sufijo).unlink(missing_ok=True)
        os.replace(temporal, ruta)
        con = _conectar(ruta, local)
        esquema.migrar(con)
        sincronizacion.vincular(con, carpeta_sync, usuario, nombre_dispositivo=nombre_dispositivo, primera_vez=False,
                                generacion=generacion, dispositivo=dispositivo)
        sincronizacion.sincronizar(con, maestra)
    except Exception:
        if con is not None:
            con.close()
        temporal.unlink(missing_ok=True)
        ruta.unlink(missing_ok=True)
        raise
    claves.guardar_local(id_entidad, local)
    claves.guardar_en_almacen(id_entidad, maestra)
    return con


def rotar_clave_local(con: sqlcipher3.Connection, ruta: Path | str) -> None:
    """Cambia la clave local de este equipo (la maestra y la clave de recuperación no cambian).

    La conexión sigue abierta y válida. Orden: la nueva se guarda con nombre provisional; `rekey`; se comprueba
    abriendo una segunda conexión con ella; se promueve al nombre de siempre y se borra la provisional. Un corte en
    cualquier punto deja una base que `abrir_entidad` abre (y termina el cambio si hace falta)."""
    ruta = Path(ruta)
    id_entidad = info(con).id
    nueva = claves.generar_clave()
    claves.guardar_local_provisional(id_entidad, nueva)
    _rekey(con, nueva)
    prueba = _conectar(ruta, nueva)  # lanza ClaveIncorrecta si el rekey no se ha hecho bien
    prueba.close()
    claves.guardar_local(id_entidad, nueva, sustituir=True)
    claves.borrar_local_provisional(id_entidad)


@dataclass(frozen=True)
class BaseEnCarpeta:
    id: str
    ruta: Path
    nombre: str | None      # None si este equipo no tiene ninguna clave que la abra
    tipo: str | None
    de_prueba: bool | None = None       # P24: True de prueba, False real, None sin marcar (o sin clave)


def bases_en(carpeta: Path | str) -> list[BaseEnCarpeta]:
    """Las bases `.cgdb` de la carpeta de datos, con su nombre si este equipo tiene una clave que las abra (solo
    lee `metadatos`: no convierte ni migra nada)."""
    carpeta = Path(carpeta)
    resultado = []
    for ruta in sorted(carpeta.glob(f"*{EXTENSION}")) if carpeta.is_dir() else []:
        id_entidad = ruta.stem
        if not _ID_VALIDO.match(id_entidad):
            continue
        nombre = tipo = prueba = None
        for clave in (claves.leer_local(id_entidad), claves.leer_local_provisional(id_entidad),
                      claves.leer_de_almacen(id_entidad)):
            con = _intentar(ruta, clave)
            if con is not None:
                try:
                    datos = dict(con.execute("SELECT clave, valor FROM metadatos").fetchall())
                finally:
                    con.close()
                nombre, tipo = datos.get("nombre") or id_entidad, datos.get("tipo")
                prueba = None if DE_PRUEBA not in datos else datos[DE_PRUEBA] == "1"
                break
        resultado.append(BaseEnCarpeta(id_entidad, ruta, nombre, tipo, prueba))
    return resultado


def ruta_de(con: sqlcipher3.Connection) -> Path:
    """Archivo de la base abierta."""
    return Path(con.execute("PRAGMA database_list").fetchone()[2])


def info(con: sqlcipher3.Connection) -> InfoEntidad:
    datos = dict(con.execute("SELECT clave, valor FROM metadatos").fetchall())
    return InfoEntidad(
        id=datos["id"],
        nombre=datos["nombre"],
        tipo=datos["tipo"],
        creada=datos["creada"],
        version_esquema=int(datos["version_esquema"]),
    )
