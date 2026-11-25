"""Imputación de la comunidad a sus socios (P15).

La comunidad publica, por socio y periodo, lo que le atribuye: los mismos datos del 184 y de los «datos para el 130»,
acumulados del 1 de enero al final del periodo. Sale como un archivo cifrado en la carpeta de exportaciones que solo
abre la entidad de ese socio. La entidad del socio lo trae como apunte de **solo lectura** que alimenta su 130 y su
resumen para la renta. Una publicación nueva del mismo periodo sustituye a la anterior y deja historial.

Entre entidades no se mezclan datos: lo único que pasa de una a otra es ese archivo, y solo cuando una persona lo
pide (publicar en una, traer en la otra).

El vínculo se acuerda una vez: la comunidad enseña un código y el socio lo escribe en su entidad junto con el NIF de
la comunidad. La clave del archivo sale de ese código y de los dos NIF, así que el archivo de un socio no se abre
desde la entidad de otro.

P25: una persona puede estar ligada a varias entidades (una comunidad, una pareja o familia), cada una con su motivo.
Una pareja o familia no tiene NIF: su **identificador** (`grupo.identificador`) hace de NIF en la clave. Cada
imputación dice de **qué tipo** es lo que atribuye (`TIPOS`): el rendimiento de una actividad (la comunidad; va al 130
de la persona) o los intereses y dividendos de las cuentas comunes de una pareja o familia (capital mobiliario; solo
para la renta). Las de antes de P25 no lo dicen: son de actividad.
"""

from __future__ import annotations

import base64
import hashlib
import json
import re
import secrets
from pathlib import Path

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from . import operaciones as op
from .bd import ahora, nuevo_id, transaccion, usuario_actual
from .terceros import DatoInvalido

EXTENSION = ".cgimp"
SUBCARPETA = "imputaciones"
PERIODOS = ("1T", "2T", "3T", "4T", "0A")
NOMBRE_PERIODO = {"1T": "1.er trimestre", "2T": "2.º trimestre", "3T": "3.er trimestre", "4T": "4.º trimestre",
                  "0A": "Año completo"}
_FORMATO = "cerengest-entre-entidades"
_VERSION = 1
_ALFABETO = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"        # sin 0/O ni 1/I: el código se lee y se teclea
_LARGO_CODIGO = 20
# P25: motivo de un vínculo y tipo de lo que se atribuye por él
MOTIVOS = {"empresa": "Empresa", "pareja": "Pareja", "familia": "Familia", "otro": "Otro"}
TIPOS = {"actividad": "Rendimiento de la actividad", "capital_mobiliario": "Intereses, dividendos y ganancias"}
CUENTA_BASE = "5521"            # en la entidad de la persona: su cuenta con otra entidad (y sus subcuentas)


# --- Datos de la entidad --------------------------------------------------------------------------------------------

def _meta(con) -> dict:
    return dict(con.execute("SELECT clave, valor FROM metadatos WHERE clave IN ('nif', 'nombre')").fetchall())


def _nif_propio(con, de_quien: str) -> str:
    nif = (_meta(con).get("nif") or "").strip().upper()
    if not nif:
        raise DatoInvalido(f"Falta el NIF de {de_quien}: ponlo en Configuración → Datos del estudio.")
    return nif


def _nif_de_esta(con, de_quien: str) -> str:
    """El NIF de esta entidad o, en una pareja o familia sin NIF, su identificador (P25)."""
    from . import grupo

    if op.es_grupo(con):
        ident = grupo.identificador(con)
        if not ident:
            raise DatoInvalido("Falta el identificador de la pareja o familia.")
        return ident
    return _nif_propio(con, de_quien)


def _nif(texto: str, de_quien: str) -> str:
    from . import grupo
    from . import nif as nifmod

    if grupo.es_identificador(texto):                   # P25: una pareja o familia, sin NIF
        return texto.strip().upper()

    try:
        return nifmod.validar(texto or "").valor
    except nifmod.NifInvalido as exc:
        raise DatoInvalido(f"NIF de {de_quien}: {exc}", campo="nif") from exc


# --- El código y la clave -------------------------------------------------------------------------------------------

def _codigo_nuevo() -> str:
    letras = "".join(secrets.choice(_ALFABETO) for _ in range(_LARGO_CODIGO))
    return "-".join(letras[i:i + 5] for i in range(0, _LARGO_CODIGO, 5))


def _secreto(codigo: str) -> str:
    """Lo que guarda cada entidad del código acordado (el código en sí no se guarda)."""
    limpio = re.sub(r"[^A-Z0-9]", "", (codigo or "").upper())
    if len(limpio) != _LARGO_CODIGO or set(limpio) - set(_ALFABETO):
        raise DatoInvalido("El código del vínculo son 20 letras y números, en cuatro grupos de cinco.", campo="codigo")
    return hashlib.sha256(b"CerenGEST vinculo|" + limpio.encode()).hexdigest()


def _clave(vinculo) -> bytes:
    info = f"CerenGEST entre entidades|{vinculo['nif_comunidad']}|{vinculo['nif_socio']}".encode()
    return HKDF(algorithm=hashes.SHA256(), length=32, salt=None, info=info).derive(bytes.fromhex(vinculo["secreto"]))


def _b64(datos: bytes) -> str:
    return base64.b64encode(datos).decode("ascii")


def cifrar(vinculo, contenido: dict) -> bytes:
    """El archivo que pasa de una entidad a otra: solo lo abre quien tiene el mismo vínculo."""
    nonce = secrets.token_bytes(12)
    claro = json.dumps(contenido, ensure_ascii=False, sort_keys=True).encode("utf-8")
    aad = f"{_FORMATO}|{_VERSION}".encode()
    sobre = {"formato": _FORMATO, "version": _VERSION, "nonce": _b64(nonce),
             "cifrado": _b64(AESGCM(_clave(vinculo)).encrypt(nonce, claro, aad))}
    return json.dumps(sobre).encode("ascii")


def descifrar(con, crudo: bytes, papel: str) -> tuple[dict, dict]:
    """(vínculo, contenido) del archivo, probando los vínculos activos de esta entidad con ese papel."""
    try:
        sobre = json.loads(crudo.decode("ascii"))
        if sobre.get("formato") != _FORMATO:
            raise ValueError
        nonce, cifrado = base64.b64decode(sobre["nonce"]), base64.b64decode(sobre["cifrado"])
        version = int(sobre["version"])
    except (ValueError, KeyError, TypeError, UnicodeDecodeError) as exc:
        raise DatoInvalido("Ese archivo no es de CerenGEST para pasar datos entre entidades.") from exc
    if version > _VERSION:
        raise DatoInvalido("Ese archivo lo ha hecho una versión más nueva de CerenGEST: actualiza el programa.")
    aad = f"{_FORMATO}|{version}".encode()
    for v in vinculos(con, papel):
        try:
            claro = AESGCM(_clave(v)).decrypt(nonce, cifrado, aad)
        except InvalidTag:
            continue
        return dict(v), json.loads(claro.decode("utf-8"))
    raise DatoInvalido("Ese archivo no es para esta entidad: no se abre con ninguno de sus vínculos.")


# --- Vínculos -------------------------------------------------------------------------------------------------------

def vinculos(con, papel: str | None = None) -> list:
    sql, params = "SELECT * FROM vinculos_entidad WHERE estado = 'activo'", []
    if papel:
        sql += " AND papel = ?"
        params.append(papel)
    return con.execute(sql + " ORDER BY creado", params).fetchall()


def vinculo_de_socio(con, socio: str):
    return con.execute("SELECT * FROM vinculos_entidad WHERE papel = 'comunidad' AND socio = ? AND estado = 'activo'",
                       (socio,)).fetchone()


def _motivo(motivo: str | None, defecto: str) -> str:
    motivo = (motivo or "").strip() or defecto
    if motivo not in MOTIVOS:
        raise DatoInvalido("Elige el motivo del vínculo.", campo="motivo")
    return motivo


def crear_vinculo(con, socio: str, motivo: str | None = None) -> str:
    """En la comunidad (o en una pareja o familia, P25): vínculo con la entidad de un socio o miembro. Devuelve el
    código, que solo se enseña ahora: el socio lo escribe en su entidad. Un vínculo nuevo anula el anterior de ese
    socio."""
    if op.es_persona(con):
        raise DatoInvalido("El vínculo se crea en la comunidad y se completa en la entidad del socio.")
    motivo = _motivo(motivo, "pareja" if op.es_grupo(con) else "empresa")
    bolsa = op._bolsa(con, socio)
    if bolsa["clase"] != "socio":
        raise DatoInvalido("Elige un socio.", campo="socio")
    if not bolsa["nif"]:
        raise DatoInvalido(f"Falta el NIF de {bolsa['nombre']}: ponlo en Configuración → Plan de cuentas.",
                           campo="socio")
    nif_comunidad = _nif_de_esta(con, "la comunidad")
    codigo = _codigo_nuevo()
    with transaccion(con):
        con.execute("UPDATE vinculos_entidad SET estado = 'anulado' WHERE papel = 'comunidad' AND socio = ?"
                    " AND estado = 'activo'", (socio,))
        con.execute("INSERT INTO vinculos_entidad (id, papel, socio, nif_comunidad, nif_socio, nombre, secreto, motivo,"
                    " creado) VALUES (?, 'comunidad', ?, ?, ?, ?, ?, ?, ?)",
                    (nuevo_id(), socio, nif_comunidad, bolsa["nif"].upper(), bolsa["nombre"], _secreto(codigo),
                     motivo, ahora()))
    return codigo


def vincular_con_comunidad(con, nombre: str, nif_comunidad: str, codigo: str, motivo: str | None = None) -> str:
    """En la entidad del socio: completa el vínculo con el código que enseñó la comunidad (o la pareja o familia,
    con su identificador en lugar del NIF). Cada entidad vinculada tiene su propia cuenta con la persona (P25): la
    5521 la primera y sus subcuentas las demás; volver a vincular la misma entidad conserva su cuenta."""
    from . import grupo

    if not op.es_persona(con):
        raise DatoInvalido("Esto se hace en la entidad de la persona, no en la comunidad.")
    nombre = (nombre or "").strip()
    if not nombre:
        raise DatoInvalido("Escribe el nombre de la entidad.", campo="nombre")
    nif_comunidad = _nif(nif_comunidad, "la entidad")
    motivo = _motivo(motivo, "pareja" if grupo.es_identificador(nif_comunidad) else "empresa")
    secreto = _secreto(codigo)
    nif_socio = _nif_propio(con, "la persona")
    id_v = nuevo_id()
    with transaccion(con):
        cuenta = _cuenta_para(con, nif_comunidad, nombre)
        con.execute("UPDATE vinculos_entidad SET estado = 'anulado' WHERE papel = 'socio' AND nif_comunidad = ?"
                    " AND estado = 'activo'", (nif_comunidad,))
        con.execute("INSERT INTO vinculos_entidad (id, papel, nif_comunidad, nif_socio, nombre, secreto, motivo, cuenta,"
                    " creado) VALUES (?, 'socio', ?, ?, ?, ?, ?, ?, ?)",
                    (id_v, nif_comunidad, nif_socio, nombre, secreto, motivo, cuenta, ahora()))
    return id_v


def cuenta_de(vinculo) -> str:
    """En la entidad de la persona: su cuenta con la entidad de ese vínculo (sin dato, la 5521, como en P24)."""
    return (vinculo["cuenta"] if "cuenta" in vinculo.keys() else None) or CUENTA_BASE


def _cuenta_para(con, nif_otra: str, nombre: str) -> str:
    """La cuenta de la persona con otra entidad: la que ya tenía con ella o, si es nueva, la 5521 si está libre y si
    no una subcuenta suya."""
    previa = con.execute("SELECT cuenta FROM vinculos_entidad WHERE papel = 'socio' AND nif_comunidad = ?"
                         " ORDER BY creado DESC LIMIT 1", (nif_otra,)).fetchone()
    if previa is not None:
        return previa[0] or CUENTA_BASE
    usadas = {f[0] or CUENTA_BASE for f in con.execute("SELECT cuenta FROM vinculos_entidad WHERE papel = 'socio'")}
    if CUENTA_BASE not in usadas:
        con.execute("INSERT OR IGNORE INTO cuentas (codigo, nombre, tipo) VALUES (?, ?, 'activo')",
                    (CUENTA_BASE, "Cuenta con la comunidad"))
        if usadas == set():
            con.execute("UPDATE cuentas SET nombre = ? WHERE codigo = ? AND nombre = 'Cuenta con la comunidad'",
                        (f"Cuenta con {nombre}"[:80], CUENTA_BASE))
        return CUENTA_BASE
    return op._nueva_subcuenta(con, CUENTA_BASE, f"Cuenta con {nombre}"[:80], "activo")


def vinculo(con, id_v: str):
    """Un vínculo activo de esta entidad, o None."""
    return con.execute("SELECT * FROM vinculos_entidad WHERE id = ? AND estado = 'activo'", (id_v,)).fetchone()


def anular_vinculo(con, id_v: str) -> None:
    with transaccion(con):
        con.execute("UPDATE vinculos_entidad SET estado = 'anulado' WHERE id = ?", (id_v,))


# --- En la comunidad: calcular y publicar ----------------------------------------------------------------------------

def _fechas(ejercicio: int, periodo: str) -> tuple[str, str]:
    if periodo not in PERIODOS:
        raise DatoInvalido("Periodo no válido.", campo="periodo")
    if periodo == "0A":
        return f"{ejercicio}-01-01", f"{ejercicio}-12-31"
    return f"{ejercicio}-01-01", op.trimestre_fechas(f"{ejercicio}-{periodo}")[1]


def _instante() -> str:
    """Momento de una publicación, con microsegundos: ordena dos publicaciones seguidas del mismo periodo."""
    from datetime import datetime, timezone

    return datetime.now(timezone.utc).isoformat(timespec="microseconds")


def _huella(datos: dict) -> str:
    return hashlib.sha256(json.dumps(datos, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()


def _con_retencion(con, desde: str, hasta: str) -> int:
    """Honorarios facturados con retención en el periodo (para la regla del 70 % del 130 de cada socio). Una
    rectificativa de una factura con retención resta (en su asiento la retención va al revés)."""
    return -con.execute(
        """SELECT COALESCE(SUM(ap.debe_cent - ap.haber_cent), 0) FROM operaciones o
           JOIN apuntes ap ON ap.asiento_id = o.asiento_id
           WHERE o.tipo IN ('factura_emitida', 'rectificativa_emitida') AND o.estado = 'activa'
             AND o.fecha BETWEEN ? AND ? AND ap.cuenta LIKE '705%'
             AND EXISTS (SELECT 1 FROM apuntes r WHERE r.asiento_id = o.asiento_id AND r.cuenta LIKE '473%'
                         AND (r.debe_cent > 0 OR r.haber_cent > 0))""", (desde, hasta)).fetchone()[0]


def _pagos_a_cuenta(con, socio: str, desde: str, hasta: str) -> int:
    return con.execute(
        """SELECT COALESCE(SUM(importe_cent), 0) FROM operaciones
           WHERE tipo = 'socio_retira' AND estado = 'activa' AND fecha BETWEEN ? AND ?
             AND json_extract(datos, '$.socio') = ? AND COALESCE(json_extract(datos, '$.corriente'), '') = ''""",
        (desde, hasta, socio)).fetchone()[0]


def datos_imputacion(con, socio: str, ejercicio: int, periodo: str) -> dict:
    """Lo que la comunidad atribuye a un socio, acumulado del 1 de enero al final del periodo. Importes en céntimos.
    En una pareja o familia (P25), lo de cada miembro para su renta (`grupo_reparto.datos_imputacion`)."""
    from . import ejercicios, modelos

    if op.es_persona(con):
        raise DatoInvalido("La imputación la publica la comunidad.")
    if op.es_grupo(con):
        from . import grupo_reparto

        return grupo_reparto.datos_imputacion(con, socio, ejercicio, periodo)
    ejercicio = int(ejercicio)
    desde, hasta = _fechas(ejercicio, periodo)
    bolsa = op._bolsa(con, socio)
    atribucion = modelos.atribucion(con, desde, hasta)
    suyo = next((s for s in atribucion["socios"] if s["socio"]["codigo"] == socio), None)
    if suyo is None:
        raise DatoInvalido(f"{bolsa['nombre']} no tiene participación en la comunidad.", campo="socio")
    meta = _meta(con)
    parte = op.D(suyo["participacion"]) / 100
    return {
        "clase": "imputacion", "version": _VERSION, "tipo": "actividad",
        "comunidad": {"nif": (meta.get("nif") or "").upper(), "nombre": meta.get("nombre") or ""},
        "socio": {"nif": (bolsa["nif"] or "").upper(), "nombre": bolsa["nombre_fiscal"] or bolsa["nombre"]},
        "ejercicio": ejercicio, "periodo": periodo, "desde": desde, "hasta": hasta,
        "participacion": str(suyo["participacion"]),
        "ingresos": suyo["ingresos"], "gastos": suyo["gastos"], "dificil_justificacion": suyo["provision"],
        "rendimiento": suyo["rendimiento"], "retenciones": suyo["retenciones"],
        "pagos_a_cuenta": _pagos_a_cuenta(con, socio, desde, hasta),
        "ingresos_con_retencion": op._r(op.D(_con_retencion(con, desde, hasta)) * parte),
        "ejercicio_cerrado": ejercicios.estado(con, ejercicio) == "cerrado",
    }


def nombre_archivo(socio: str, ejercicio: int, periodo: str, de: str | None = None) -> str:
    """Nombre del archivo publicado. Lo de una pareja o familia (P25) lleva además su identificador (`de`): su
    miembro puede llamarse igual que un socio de la comunidad y los dos archivos van a la misma carpeta."""
    quien = re.sub(r"[^a-z0-9_]", "", socio.removeprefix("socio_")) or "socio"
    sufijo = "_" + re.sub(r"[^A-Z0-9-]", "", de.upper()) if de else ""
    return f"imputacion_{quien}_{ejercicio}_{periodo}{sufijo}{EXTENSION}"


def publicar(con, socio: str, ejercicio: int, periodo: str, carpeta: Path | str | None,
             usuario: str | None = None) -> dict:
    """Guarda lo atribuido al socio en ese periodo y, si su entidad está vinculada, escribe el archivo cifrado.

    Devuelve {"id", "ruta" (None sin vínculo o sin carpeta), "sin_cambios"}. Publicar otra vez el mismo periodo
    sustituye a la anterior (queda en el historial); si los datos no han cambiado, solo rehace el archivo.
    """
    datos = datos_imputacion(con, socio, ejercicio, periodo)
    huella = _huella(datos)
    vinculo = vinculo_de_socio(con, socio)
    anterior = con.execute("SELECT * FROM imputaciones WHERE sentido = 'publicada' AND socio = ? AND ejercicio = ?"
                           " AND periodo = ? AND estado = 'vigente'", (socio, int(ejercicio), periodo)).fetchone()
    sin_cambios = anterior is not None and anterior["huella"] == huella
    if sin_cambios:
        id_i, publicada_en = anterior["id"], anterior["publicada_en"]
    else:
        id_i, publicada_en = nuevo_id(), _instante()
        with transaccion(con):
            con.execute("UPDATE imputaciones SET estado = 'sustituida' WHERE sentido = 'publicada' AND socio = ?"
                        " AND ejercicio = ? AND periodo = ? AND estado = 'vigente'", (socio, int(ejercicio), periodo))
            con.execute("INSERT INTO imputaciones (id, vinculo_id, sentido, socio, ejercicio, periodo, datos, huella,"
                        " publicada_en, publicada_por, creado) VALUES (?, ?, 'publicada', ?, ?, ?, ?, ?, ?, ?, ?)",
                        (id_i, vinculo["id"] if vinculo else None, socio, int(ejercicio), periodo,
                         json.dumps(datos, ensure_ascii=False), huella, publicada_en,
                         usuario or usuario_actual.get(), ahora()))
    ruta = None
    if vinculo is not None and carpeta:
        destino = Path(carpeta) / SUBCARPETA
        destino.mkdir(parents=True, exist_ok=True)
        de = datos["comunidad"]["nif"] if op.es_grupo(con) else None
        ruta = destino / nombre_archivo(socio, int(ejercicio), periodo, de)
        ruta.write_bytes(cifrar(vinculo, {"clase": "imputacion", "datos": datos, "huella": huella,
                                          "publicada_en": publicada_en}))
    return {"id": id_i, "ruta": ruta, "sin_cambios": sin_cambios}


def publicadas(con, ejercicio: int | None = None) -> list[dict]:
    """Lo publicado por la comunidad (vigente y sustituido), lo más reciente primero."""
    sql, params = "SELECT * FROM imputaciones WHERE sentido = 'publicada'", []
    if ejercicio:
        sql += " AND ejercicio = ?"
        params.append(int(ejercicio))
    return [_fila(f) for f in con.execute(sql + " ORDER BY publicada_en DESC", params)]


def ha_cambiado(con, fila: dict) -> bool:
    """Lo publicado ya no coincide con la contabilidad de la comunidad (hay que volver a publicar)."""
    try:
        return _huella(datos_imputacion(con, fila["socio"], fila["ejercicio"], fila["periodo"])) != fila["huella"]
    except DatoInvalido:
        return True


def _fila(f) -> dict:
    return {**dict(f), "datos": json.loads(f["datos"])}


def obtener(con, id_i: str) -> dict:
    f = con.execute("SELECT * FROM imputaciones WHERE id = ?", (id_i,)).fetchone()
    if f is None:
        raise DatoInvalido("No existe esa imputación.")
    return _fila(f)


# --- En la entidad del socio: traer ---------------------------------------------------------------------------------

def traer(con, crudo: bytes) -> dict:
    """Trae la imputación de un archivo publicado por la comunidad. Devuelve {"id", "sustituye", "datos"}."""
    if not op.es_persona(con):
        raise DatoInvalido("La imputación se trae en la entidad del socio.")
    vinculo, contenido = descifrar(con, crudo, "socio")
    if contenido.get("clase") != "imputacion":
        raise DatoInvalido("Ese archivo no es una imputación.")
    datos, huella = contenido["datos"], contenido["huella"]
    if _huella(datos) != huella:
        raise DatoInvalido("El archivo está dañado: su contenido no coincide con su huella.")
    if datos["socio"]["nif"] != vinculo["nif_socio"] or datos["comunidad"]["nif"] != vinculo["nif_comunidad"]:
        raise DatoInvalido("La imputación es de otro socio o de otra comunidad.")
    if datos["periodo"] not in PERIODOS:
        raise DatoInvalido("Periodo no válido.")
    vigente = con.execute("SELECT * FROM imputaciones WHERE sentido = 'recibida' AND vinculo_id = ? AND ejercicio = ?"
                          " AND periodo = ? AND estado = 'vigente'",
                          (vinculo["id"], datos["ejercicio"], datos["periodo"])).fetchone()
    if vigente is not None and vigente["huella"] == huella:
        raise DatoInvalido(f"Esa imputación ya está traída ({datos['periodo']} de {datos['ejercicio']}), sin cambios.")
    if vigente is not None and vigente["publicada_en"] > contenido["publicada_en"]:
        raise DatoInvalido("Ya tienes una imputación más reciente de ese periodo.")
    id_i = nuevo_id()
    with transaccion(con):
        if vigente is not None:
            con.execute("UPDATE imputaciones SET estado = 'sustituida' WHERE id = ?", (vigente["id"],))
        con.execute("INSERT INTO imputaciones (id, vinculo_id, sentido, ejercicio, periodo, datos, huella, publicada_en,"
                    " recibida_en, creado) VALUES (?, ?, 'recibida', ?, ?, ?, ?, ?, ?, ?)",
                    (id_i, vinculo["id"], int(datos["ejercicio"]), datos["periodo"],
                     json.dumps(datos, ensure_ascii=False), huella, contenido["publicada_en"], ahora(), ahora()))
    return {"id": id_i, "sustituye": vigente["id"] if vigente is not None else None, "datos": datos}


def en_carpeta(con, carpeta: Path | str | None) -> list[dict]:
    """Archivos de imputación de la carpeta de exportaciones que son para esta entidad, con si ya están traídos.
    Solo lee."""
    if not carpeta or not (Path(carpeta) / SUBCARPETA).is_dir():
        return []
    salida = []
    for ruta in sorted((Path(carpeta) / SUBCARPETA).glob(f"*{EXTENSION}")):
        try:
            vinculo, contenido = descifrar(con, ruta.read_bytes(), "socio")
        except (DatoInvalido, OSError):
            continue
        if contenido.get("clase") != "imputacion":
            continue
        d = contenido["datos"]
        traida = con.execute("SELECT 1 FROM imputaciones WHERE sentido = 'recibida' AND vinculo_id = ? AND huella = ?",
                             (vinculo["id"], contenido["huella"])).fetchone() is not None
        salida.append({"archivo": ruta.name, "comunidad": vinculo["nombre"], "ejercicio": d["ejercicio"],
                       "periodo": d["periodo"], "publicada_en": contenido["publicada_en"], "traida": traida})
    return salida


def traer_de_carpeta(con, carpeta: Path | str | None, archivo: str) -> dict:
    from . import rutas

    if not carpeta:
        raise DatoInvalido("Este equipo no tiene carpeta de exportaciones.")
    nombre = rutas.nombre_simple(archivo, {EXTENSION})
    ruta = rutas.dentro_de(Path(carpeta) / SUBCARPETA, nombre)
    if not ruta.is_file():
        raise DatoInvalido("Ese archivo ya no está en la carpeta de exportaciones.")
    return traer(con, ruta.read_bytes())


def tipo_de(datos: dict) -> str:
    """De qué tipo es lo que atribuye una imputación (P25). Las de antes no lo dicen: son de actividad."""
    return datos.get("tipo") or "actividad"


def recibidas(con, ejercicio: int | None = None, *, todas: bool = False, tipo: str | None = None) -> list[dict]:
    """Imputaciones traídas (las vigentes; con `todas`, también las sustituidas: el historial). Con `tipo`, solo las
    de ese tipo (P25)."""
    sql = ("SELECT i.*, v.nombre AS comunidad FROM imputaciones i JOIN vinculos_entidad v ON v.id = i.vinculo_id"
           " WHERE i.sentido = 'recibida'")
    params: list = []
    if not todas:
        sql += " AND i.estado = 'vigente'"
    if ejercicio:
        sql += " AND i.ejercicio = ?"
        params.append(int(ejercicio))
    filas = [_fila(f) for f in con.execute(sql + " ORDER BY i.ejercicio DESC, i.periodo DESC, i.recibida_en DESC",
                                           params)]
    return [f for f in filas if tipo is None or tipo_de(f["datos"]) == tipo]


CAMPOS_SUMA = ("ingresos", "gastos", "dificil_justificacion", "rendimiento", "retenciones", "pagos_a_cuenta",
               "ingresos_con_retencion")


def del_periodo(con, ejercicio: int, periodo: str) -> dict:
    """Suma de las imputaciones de actividad vigentes de ese periodo (una por comunidad) y de qué comunidades son.
    Lo que llega de una pareja o familia no es de una actividad: no entra aquí ni en el 130 (P25).
    {"n", "comunidades": [...], y cada importe de CAMPOS_SUMA}."""
    filas = [f for f in recibidas(con, ejercicio, tipo="actividad") if f["periodo"] == periodo]
    total = {c: sum(int(f["datos"].get(c) or 0) for f in filas) for c in CAMPOS_SUMA}
    return {"n": len(filas), "comunidades": [f["comunidad"] for f in filas], "filas": filas, **total}
