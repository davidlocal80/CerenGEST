"""Copias de seguridad, exportaciones y restauración de una entidad.

- Copia automática: archivo cifrado con la clave maestra de la entidad (la de recuperación, P5), en
  `<carpeta_copias>/<entidad>/<entidad>_AAAA-MM-DD_HHMMSS.cgdb`. Se verifica
  al terminar. Se conservan 7 diarias, 4 semanales y 12 mensuales. Así se puede
  restaurar en cualquier equipo con solo la clave de recuperación.
- Exportación con contraseña: copia portable para llevar la entidad a otro
  sitio o entregarla; no lleva la configuración de sincronización.
- Exportación en abierto: Excel con todas las tablas, legible sin CerenGEST.
- Restaurar: sustituye la base local por una copia, guardando antes la actual.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import uuid
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path

import sqlcipher3

from . import claves, entidad, sincronizacion

DIARIAS, SEMANALES, MENSUALES = 7, 4, 12
_NOMBRE_COPIA = re.compile(r"^(?P<id>[a-z0-9_-]+)_(?P<f>\d{4}-\d{2}-\d{2}_\d{6})\.cgdb$")


class ErrorCopia(ValueError):
    pass


@dataclass(frozen=True)
class Copia:
    ruta: Path
    momento: datetime

    @property
    def tamano(self) -> int:
        return self.ruta.stat().st_size


def _clave_sql(clave: bytes) -> str:
    return f"\"x'{clave.hex()}'\""


def _verificar(ruta: Path, clave_sql: str | None) -> None:
    con = sqlcipher3.connect(str(ruta))
    try:
        if clave_sql is not None:   # None: archivo sin cifrar
            con.execute(f"PRAGMA key = {clave_sql}")
        resultado = con.execute("PRAGMA quick_check").fetchone()[0]
        if resultado != "ok":
            raise ErrorCopia(f"La copia {ruta.name} no supera la verificación: {resultado}")
        if not con.execute("SELECT valor FROM metadatos WHERE clave = 'id'").fetchone():
            raise ErrorCopia(f"La copia {ruta.name} no contiene una entidad de CerenGEST.")
    except sqlcipher3.DatabaseError as exc:
        raise ErrorCopia(f"La copia {ruta.name} no se puede leer: {exc}") from exc
    finally:
        con.close()


# --- Copias automáticas ----------------------------------------------------------

def carpeta_de(carpeta_copias: Path | str, id_entidad: str) -> Path:
    return Path(carpeta_copias) / id_entidad


def listar(carpeta_copias: Path | str, id_entidad: str) -> list[Copia]:
    """Copias existentes, de la más reciente a la más antigua."""
    carpeta = carpeta_de(carpeta_copias, id_entidad)
    copias = []
    if carpeta.exists():
        for ruta in carpeta.iterdir():
            m = _NOMBRE_COPIA.match(ruta.name)
            if m and m["id"] == id_entidad:
                copias.append(Copia(ruta, datetime.strptime(m["f"], "%Y-%m-%d_%H%M%S")))
    return sorted(copias, key=lambda c: c.momento, reverse=True)


def hacer_copia(con, carpeta_copias: Path | str, clave: bytes, momento: datetime | None = None) -> Copia:
    """Copia cifrada con `clave` (la maestra) y verificada de la entidad abierta, que va con la clave local: la API
    de copia de SQLite vuelve a cifrar cada página con la clave del destino."""
    id_entidad = entidad.info(con).id
    momento = (momento or datetime.now()).replace(microsecond=0)
    carpeta = carpeta_de(carpeta_copias, id_entidad)
    carpeta.mkdir(parents=True, exist_ok=True)
    final = carpeta / f"{id_entidad}_{momento:%Y-%m-%d_%H%M%S}.cgdb"
    temporal = final.with_suffix(".tmp")
    temporal.unlink(missing_ok=True)

    destino = sqlcipher3.connect(str(temporal))
    try:
        destino.execute(f"PRAGMA key = {_clave_sql(clave)}")
        con.backup(destino)  # copia coherente aunque la base esté en uso (WAL)
    finally:
        destino.close()
    try:
        _verificar(temporal, _clave_sql(clave))
    except Exception:
        temporal.unlink(missing_ok=True)
        raise
    os.replace(temporal, final)
    return Copia(final, momento)


def que_conservar(copias: list[Copia]) -> set[Path]:
    """Esquema abuelo-padre-hijo: la última de cada uno de los 7 días, 4 semanas
    y 12 meses más recientes que tengan copia."""
    conservar: set[Path] = set()
    for limite, clave in (
        (DIARIAS, lambda c: c.momento.date()),
        (SEMANALES, lambda c: c.momento.isocalendar()[:2]),
        (MENSUALES, lambda c: (c.momento.year, c.momento.month)),
    ):
        vistos = []
        for c in sorted(copias, key=lambda c: c.momento, reverse=True):
            k = clave(c)
            if k not in vistos:
                vistos.append(k)
                if len(vistos) > limite:
                    break
                conservar.add(c.ruta)
    return conservar


def rotar(carpeta_copias: Path | str, id_entidad: str) -> list[Path]:
    """Borra las copias que ya no hace falta conservar. Devuelve las borradas."""
    copias = listar(carpeta_copias, id_entidad)
    conservar = que_conservar(copias)
    borradas = []
    for c in copias:
        if c.ruta not in conservar:
            c.ruta.unlink()
            borradas.append(c.ruta)
    return borradas


def copia_si_toca(con, carpeta_copias: Path | str, clave: bytes, hoy: date | None = None) -> Copia | None:
    """Hace la copia del día si aún no existe y aplica la rotación."""
    hoy = hoy or date.today()
    id_entidad = entidad.info(con).id
    existentes = listar(carpeta_copias, id_entidad)
    if existentes and existentes[0].momento.date() >= hoy:
        return None
    copia = hacer_copia(con, carpeta_copias, clave)
    rotar(carpeta_copias, id_entidad)
    return copia


# --- Segunda carpeta y avisos (P5) ------------------------------------------------------

DIAS_SIN_COPIA = 7
MESES_SIN_PROBAR = 12
CLAVE_PROBADA = "copia_probada"   # en `metadatos`, propia de este equipo (no se sincroniza)


def duplicar_ultima(carpeta_copias: Path | str, carpeta2: Path | str | None, id_entidad: str) -> str | None:
    """Deja la última copia también en la segunda carpeta (si aún no está) y rota allí. Devuelve un aviso si la
    segunda carpeta no está disponible; nunca impide la copia principal."""
    if not carpeta2:
        return None
    existentes = listar(carpeta_copias, id_entidad)
    if not existentes:
        return None
    ultima = existentes[0]
    carpeta2 = Path(carpeta2)
    if not carpeta2.is_dir():
        return (f"La segunda carpeta de copias ({carpeta2}) no está disponible (¿disco externo desenchufado?): "
                "la copia solo está en la primera.")
    try:
        destino = carpeta_de(carpeta2, id_entidad)
        destino.mkdir(parents=True, exist_ok=True)
        final = destino / ultima.ruta.name
        if not final.exists():
            temporal = final.with_suffix(".tmp")
            shutil.copy2(ultima.ruta, temporal)
            os.replace(temporal, final)
        rotar(carpeta2, id_entidad)
    except OSError as exc:
        return f"No se ha podido duplicar la copia en {carpeta2} ({exc}): la copia solo está en la primera carpeta."
    return None


def _unidad(ruta: Path | str) -> str:
    try:
        ruta = Path(ruta).resolve()
    except OSError:
        ruta = Path(ruta)
    return (ruta.drive or ruta.anchor).upper()


def aviso_mismo_disco(carpeta_datos: Path | str | None, carpeta_copias: Path | str | None,
                      carpeta2: Path | str | None) -> str | None:
    if not (carpeta_datos and carpeta_copias) or carpeta2:
        return None
    if _unidad(carpeta_datos) != _unidad(carpeta_copias):
        return None
    return (f"Las copias están en el mismo disco que los datos ({_unidad(carpeta_datos)}): si ese disco falla, se "
            "pierden los dos. Pon la carpeta de copias en otro disco o añade una segunda carpeta de copias.")


def fecha_probada(con) -> date | None:
    fila = con.execute("SELECT valor FROM metadatos WHERE clave = ?", (CLAVE_PROBADA,)).fetchone()
    try:
        return date.fromisoformat(fila[0]) if fila else None
    except ValueError:
        return None


def avisos(con, carpeta_copias: Path | str | None, carpeta2: Path | str | None = None,
           hoy: date | None = None) -> list[str]:
    """Avisos de Inicio sobre las copias de esta entidad (solo los ven los socios)."""
    if not carpeta_copias:
        return []
    hoy = hoy or date.today()
    resultado = []
    existentes = listar(carpeta_copias, entidad.info(con).id)
    if not existentes:
        resultado.append("Todavía no hay ninguna copia de seguridad de esta entidad.")
    elif (dias := (hoy - existentes[0].momento.date()).days) > DIAS_SIN_COPIA:
        resultado.append(f"La última copia de seguridad es de hace {dias} días.")
    if carpeta2 and not Path(carpeta2).is_dir():
        resultado.append(f"La segunda carpeta de copias ({carpeta2}) no está disponible (¿disco externo "
                         "desenchufado?).")
    probada = fecha_probada(con)
    if probada is None:
        resultado.append("Nunca se ha probado a restaurar una copia de esta entidad.")
    elif (hoy.year - probada.year) * 12 + hoy.month - probada.month > MESES_SIN_PROBAR:
        resultado.append(f"Hace más de {MESES_SIN_PROBAR} meses que no se prueba a restaurar una copia "
                         f"(la última vez, el {probada:%d/%m/%Y}).")
    return resultado


# --- Probar una copia (P5) --------------------------------------------------------------

def probar(ruta_copia: Path | str, clave: bytes, carpeta_temporal: Path | str) -> dict:
    """Restaura la copia en una carpeta temporal y la comprueba: se abre con la clave maestra, pasa `quick_check` y
    `foreign_key_check`, y todos los asientos cuadran. Cuenta expedientes, clientes y asientos. Borra la carpeta al
    terminar. No toca la base en uso."""
    from . import esquema

    ruta_copia = Path(ruta_copia)
    if not ruta_copia.exists():
        raise ErrorCopia(f"No existe la copia {ruta_copia.name}.")
    temporal = Path(carpeta_temporal) / f".probando-copia-{uuid.uuid4().hex[:8]}"
    temporal.mkdir(parents=True)
    try:
        destino = temporal / ruta_copia.name
        shutil.copy2(ruta_copia, destino)
        try:
            prueba = entidad._conectar(destino, clave)
        except entidad.ClaveIncorrecta as exc:
            raise ErrorCopia(f"La copia {ruta_copia.name} no se abre con la clave de la entidad.") from exc
        try:
            def n(sql):
                return prueba.execute(sql).fetchone()[0]

            resultado = {
                "copia": ruta_copia.name,
                "quick_check": n("PRAGMA quick_check"),
                "claves_ajenas": len(prueba.execute("PRAGMA foreign_key_check").fetchall()),
                "version": esquema.version(prueba),
                "expedientes": n("SELECT count(*) FROM expedientes"),
                "clientes": n("SELECT count(*) FROM terceros WHERE es_cliente = 1"),
                "asientos": n("SELECT count(*) FROM asientos"),
                "descuadrados": n("SELECT count(*) FROM (SELECT asiento_id FROM apuntes GROUP BY asiento_id"
                                  " HAVING sum(debe_cent) <> sum(haber_cent))"),
            }
        finally:
            prueba.close()
    finally:
        shutil.rmtree(temporal, ignore_errors=True)
    resultado["bien"] = (resultado["quick_check"] == "ok" and not resultado["claves_ajenas"]
                         and not resultado["descuadrados"])
    return resultado


def texto_prueba(r: dict) -> str:
    if r["bien"]:
        return (f"La copia {r['copia']} se restaura bien: {r['expedientes']} expedientes, {r['clientes']} clientes y "
                f"{r['asientos']} asientos, todos cuadrados.")
    problemas = []
    if r["quick_check"] != "ok":
        problemas.append(f"la comprobación del archivo dice «{r['quick_check']}»")
    if r["claves_ajenas"]:
        problemas.append(f"{r['claves_ajenas']} referencias rotas entre tablas")
    if r["descuadrados"]:
        problemas.append(f"{r['descuadrados']} asientos descuadrados")
    return f"La copia {r['copia']} tiene problemas: {'; '.join(problemas)}. Prueba con otra más antigua."


def marcar_probada(con, hoy: date | None = None) -> None:
    from .bd import transaccion

    with transaccion(con):
        con.execute("INSERT OR REPLACE INTO metadatos (clave, valor) VALUES (?, ?)",
                    (CLAVE_PROBADA, (hoy or date.today()).isoformat()))


# --- Restaurar en el siguiente arranque (P5) ----------------------------------------------
# Con la entidad abierta no se puede sustituir su archivo: se deja anotado y `web/__main__.py` lo hace antes de
# abrirla la próxima vez.

def _archivo_pendiente(id_entidad: str) -> Path:
    from . import equipo

    return equipo.archivo().parent / f"pendiente-{id_entidad}.json"


def dejar_pendiente(id_entidad: str, copia: Path | str) -> None:
    copia = Path(copia)
    m = _NOMBRE_COPIA.match(copia.name)
    if not m or m["id"] != id_entidad or not copia.exists():
        raise ErrorCopia("Esa copia no es de esta entidad.")
    destino = _archivo_pendiente(id_entidad)
    destino.parent.mkdir(parents=True, exist_ok=True)
    destino.write_text(json.dumps({"restaurar": str(copia), "pedida": datetime.now().isoformat(timespec="seconds")},
                                  ensure_ascii=False), encoding="utf-8")


def pendiente(id_entidad: str) -> dict | None:
    ruta = _archivo_pendiente(id_entidad)
    try:
        return json.loads(ruta.read_text(encoding="utf-8")) if ruta.exists() else None
    except (OSError, ValueError):
        return None


def anular_pendiente(id_entidad: str) -> None:
    _archivo_pendiente(id_entidad).unlink(missing_ok=True)


def ejecutar_pendiente(id_entidad: str, carpeta_datos: Path | str) -> str | None:
    """Si hay una restauración pedida para esta entidad, la hace (con la entidad aún cerrada). Devuelve el texto
    para la persona, o None si no había nada. Se intenta una sola vez: si falla, se dice y no se repite."""
    p = pendiente(id_entidad)
    if not p:
        return None
    anular_pendiente(id_entidad)
    clave = claves.leer_de_almacen(id_entidad)
    try:
        if clave is None:
            raise ErrorCopia("este equipo no tiene la clave maestra de la entidad")
        restaurar(p["restaurar"], carpeta_datos, clave)
    except Exception as exc:  # se informa y se abre lo que haya
        return f"No se ha podido restaurar la copia {Path(p['restaurar']).name}: {exc}"
    return (f"Restaurada la copia {Path(p['restaurar']).name}. La base anterior queda apartada en la carpeta de "
            "datos (…antes-de-restaurar-…).")


# --- Exportación con contraseña ----------------------------------------------------

def _texto_sql(texto: str) -> str:
    return "'" + texto.replace("'", "''") + "'"


def exportar_con_contrasena(con, destino: Path | str, contrasena: str) -> Path:
    """Exporta la entidad a un archivo protegido con contraseña, sin la
    configuración de sincronización de este equipo."""
    if len(contrasena) < 10:
        raise ErrorCopia("La contraseña de exportación debe tener al menos 10 caracteres.")
    destino = Path(destino)
    if destino.exists():
        raise ErrorCopia(f"Ya existe {destino}.")
    destino.parent.mkdir(parents=True, exist_ok=True)
    con.execute(f"ATTACH DATABASE ? AS exportacion KEY {_texto_sql(contrasena)}", (str(destino),))
    try:
        con.execute("SELECT sqlcipher_export('exportacion')")
    finally:
        con.execute("DETACH DATABASE exportacion")
    _limpiar_estado_local(destino, _texto_sql(contrasena))
    _verificar(destino, _texto_sql(contrasena))
    return destino


def _limpiar_estado_local(ruta: Path, clave_sql: str | None) -> None:
    """Quita lo que es propio de un equipo: carpeta de Dropbox, diarios leídos... (`clave_sql` None: sin cifrar)"""
    exp = sqlcipher3.connect(str(ruta), isolation_level=None)
    try:
        if clave_sql is not None:
            exp.execute(f"PRAGMA key = {clave_sql}")
        exp.execute("BEGIN")
        exp.execute("UPDATE sync_control SET aplicando = 1")  # no capturar estos borrados
        exp.execute("DELETE FROM metadatos WHERE clave LIKE 'sync\\_%' ESCAPE '\\'")
        for tabla in ("sync_cambios", "sync_versiones", "sync_lecturas", "sync_avisos"):
            exp.execute(f"DELETE FROM {tabla}")
        exp.execute("UPDATE sync_control SET aplicando = 0")
        exp.execute("COMMIT")
        exp.execute("VACUUM")
    finally:
        exp.close()


def importar_exportacion(origen: Path | str, contrasena: str, carpeta_local: Path | str) -> tuple:
    """Crea la entidad en este equipo a partir de una exportación con contraseña.

    La entidad importada recibe una clave nueva. Devuelve (conexión, clave de recuperación).
    """
    origen = Path(origen)
    src = sqlcipher3.connect(str(origen), isolation_level=None)
    try:
        src.execute(f"PRAGMA key = {_texto_sql(contrasena)}")
        try:
            id_entidad = src.execute("SELECT valor FROM metadatos WHERE clave = 'id'").fetchone()[0]
        except sqlcipher3.DatabaseError as exc:
            raise ErrorCopia("Contraseña incorrecta o archivo dañado.") from exc
        ruta = entidad.ruta_entidad(carpeta_local, id_entidad)
        if ruta.exists():
            raise ErrorCopia(f"Ya existe la entidad «{id_entidad}» en este equipo.")
        claves.comprobar_libre(id_entidad)
        ruta.parent.mkdir(parents=True, exist_ok=True)
        maestra, local = claves.generar_clave(), claves.generar_clave()
        src.execute(f"ATTACH DATABASE ? AS nueva KEY {_clave_sql(local)}", (str(ruta),))
        try:
            src.execute("SELECT sqlcipher_export('nueva')")
        finally:
            src.execute("DETACH DATABASE nueva")
    finally:
        src.close()
    claves.guardar_local(id_entidad, local)
    claves.guardar_en_almacen(id_entidad, maestra)
    con = entidad.abrir_entidad(ruta)
    entidad._fijar_huella(con, maestra)
    return con, claves.a_recuperacion(maestra)


# --- Exportación en abierto -----------------------------------------------------------

def exportar_sin_cifrar(con, destino: Path | str) -> Path:
    """La entidad entera en un archivo SQLite sin cifrar (legible con cualquier programa de SQLite), sin la
    configuración de sincronización de este equipo. ¡Guárdalo con cuidado!"""
    destino = Path(destino)
    if destino.exists():
        raise ErrorCopia(f"Ya existe {destino}.")
    destino.parent.mkdir(parents=True, exist_ok=True)
    con.execute("ATTACH DATABASE ? AS abierto KEY ''", (str(destino),))
    try:
        con.execute("SELECT sqlcipher_export('abierto')")
    finally:
        con.execute("DETACH DATABASE abierto")
    _limpiar_estado_local(destino, None)
    _verificar(destino, None)
    return destino


def exportar_excel(con, destino: Path | str) -> Path:
    """Todas las tablas de negocio en un Excel, sin cifrar. ¡Guárdalo con cuidado!"""
    from openpyxl import Workbook

    from .excel import anadir_fila
    from openpyxl.utils import get_column_letter

    destino = Path(destino)
    libro = Workbook()
    libro.remove(libro.active)
    for tabla in sincronizacion.tablas_sincronizadas(con):
        hoja = libro.create_sheet(tabla[:31])
        cur = con.execute(f"SELECT * FROM {tabla}")
        columnas = [d[0] for d in cur.description]
        anadir_fila(hoja, columnas)
        for fila in cur:
            anadir_fila(hoja, [fila[c] for c in columnas])
        hoja.freeze_panes = "A2"
        for i, col in enumerate(columnas, start=1):
            hoja.column_dimensions[get_column_letter(i)].width = max(10, min(40, len(col) + 4))
    destino.parent.mkdir(parents=True, exist_ok=True)
    libro.save(destino)
    return destino


# --- Restaurar -------------------------------------------------------------------------

def restaurar(copia: Path | str, carpeta_local: Path | str, clave: bytes) -> Path:
    """Sustituye la base local por la copia. La conexión a la entidad debe estar cerrada.

    `clave` es la maestra (la de recuperación): sirve en cualquier equipo. La base restaurada queda cifrada con la
    clave local de este equipo (la que ya tuviera o una nueva) y la maestra queda en su almacén.
    La base actual no se borra: se renombra a `<id>.cgdb.antes-de-restaurar-<fecha>`.
    Si la entidad está sincronizada, este equipo estrena nombre en la sincronización y al sincronizar después
    recupera de los diarios (también del suyo anterior) lo posterior a la copia que ya estuviera enviado.
    """
    copia = Path(copia)
    _verificar(copia, _clave_sql(clave))
    m = _NOMBRE_COPIA.match(copia.name)
    if not m:
        raise ErrorCopia("El archivo no tiene el nombre de una copia de CerenGEST.")
    claves.comprobar_libre(m["id"], clave, local=False)  # no pisar la maestra de otra base con ese id
    ruta = entidad.ruta_entidad(carpeta_local, m["id"])
    if ruta.exists():
        apartado = ruta.with_name(f"{ruta.name}.antes-de-restaurar-{datetime.now():%Y%m%d-%H%M%S}")
        os.replace(ruta, apartado)
        # El -wal puede tener cambios aún no volcados: se aparta junto a la base.
        for sufijo in ("-wal", "-shm"):
            auxiliar = Path(str(ruta) + sufijo)
            if auxiliar.exists():
                os.replace(auxiliar, Path(str(apartado) + sufijo))
    for sufijo in ("-wal", "-shm"):
        Path(str(ruta) + sufijo).unlink(missing_ok=True)
    ruta.parent.mkdir(parents=True, exist_ok=True)
    temporal = ruta.with_name(ruta.name + ".restaurando")
    shutil.copy2(copia, temporal)
    # De la maestra a la clave local de este equipo, sobre un temporal: si algo se corta, la copia sigue intacta.
    con = entidad._conectar(temporal, clave)
    try:
        local = claves.leer_local(m["id"]) or claves.generar_clave()
        claves.guardar_local(m["id"], local)
        entidad._rekey(con, local)
        entidad._fijar_huella(con, clave)
        # Sincronizada: su diario ya va más allá de la copia; este equipo sigue con otro nombre (P6).
        sincronizacion.estrenar_equipo(con)
        con.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        con.execute("PRAGMA journal_mode = DELETE")  # todo en un solo archivo antes de renombrarlo
    finally:
        con.close()
    for sufijo in ("-wal", "-shm"):
        Path(str(temporal) + sufijo).unlink(missing_ok=True)
    os.replace(temporal, ruta)
    claves.guardar_en_almacen(m["id"], clave)
    entidad.abrir_entidad(ruta).close()  # comprueba que este equipo ya la abre
    return ruta
