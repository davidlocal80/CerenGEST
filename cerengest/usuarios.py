"""Usuarios de una entidad: perfil, permisos por módulo, expedientes asignados y contraseña.

- Los **módulos** son la lista única que usan los permisos de la web (P2) y, en P6, las claves por compartimento.
- Nivel por módulo: 0 sin acceso · 1 consulta · 2 edición. Los socios tienen siempre todo en edición (no se mira
  `usuario_permisos`); para el resto, un módulo sin fila es 0.
- Alcance: `todos` los expedientes o solo los `asignados` (`usuario_expedientes`).
- Un usuario no se borra nunca: se desactiva y sus cambios conservan su autoría.
- El `id` es un nombre corto en minúsculas («david»), como exige la sincronización.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import os
import re
import secrets

from .bd import ahora, transaccion
from .terceros import DatoInvalido

MODULOS = {
    "expedientes": "Expedientes",
    "clientes": "Clientes y proveedores",
    "honorarios": "Honorarios y presupuestos",
    "horas": "Horas y planificación",
    "documentos": "Documentos",
    "obra": "Seguimiento de encargos",
    "agenda": "Agenda",
    "contabilidad": "Contabilidad",
    "impuestos": "Impuestos (modelos)",
    "personal": "Personal y nóminas",
    "paneles": "Paneles e informes",
    "configuracion": "Configuración",
    "claude": "Claude (propuestas)",          # P22: de partida solo los socios (lo tienen todo)
    "economia": "Economía personal",          # P15: solo en la entidad de una persona física
    # P23: expedir, rectificar y anular facturas (exige además contabilidad). En la comunidad, solo los socios.
    "facturacion": "Expedir facturas",
    # P24: salen de contabilidad (quien tenía contabilidad conserva el mismo nivel en los dos; M80). Sus tablas
    # siguen en el compartimento de contabilidad: la sincronización no cambia.
    "bancos": "Bancos",
    "recibidas": "Facturas recibidas",
    # P25: viajes, reformas e inversiones de una persona o de una pareja o familia (en la comunidad no existe)
    "proyectos": "Proyectos",
}
# Módulos cuyos datos no cuelgan de un expediente: quien solo ve sus expedientes asignados no puede tenerlos.
MODULOS_SIN_EXPEDIENTE = ("clientes", "contabilidad", "impuestos", "personal", "paneles", "configuracion",
                          "claude", "economia", "facturacion", "bancos", "recibidas", "proyectos")

NIVELES = {0: "Sin acceso", 1: "Consulta", 2: "Edición"}
ALCANCES = {"todos": "Todos los expedientes", "asignados": "Solo los expedientes asignados"}

PERFILES = {
    "socio": "Socio",
    "empleado": "Empleado",
    "colaborador": "Colaborador externo",
    "asesoria": "Asesoría",
}
# Plantillas de partida: rellenan los permisos al crear el usuario (o al cambiarle el perfil); luego se ajustan.
PERMISOS_DE_PERFIL = {
    "socio": ({m: 2 for m in MODULOS}, "todos"),
    # David, 17/11/2026: empleados y colaboradores ven del expediente solo los datos generales, las horas y la
    # planificación (y la agenda, P17); el empleado no genera plantillas ni ve los clientes.
    "empleado": ({"expedientes": 2, "horas": 2, "obra": 2, "agenda": 2}, "todos"),
    "colaborador": ({"expedientes": 1, "horas": 2, "obra": 2, "agenda": 1}, "asignados"),
    "asesoria": ({"contabilidad": 1, "impuestos": 1, "bancos": 1, "recibidas": 1}, "todos"),
}
# Perfiles de partida hasta P3B: M34 cambia a los nuevos los usuarios que seguían exactamente con estos.
PERMISOS_DE_PERFIL_ANTES_DE_P3B = {
    "empleado": {"expedientes": 2, "clientes": 2, "documentos": 2, "obra": 2, "horas": 2, "honorarios": 1},
    "colaborador": {"obra": 2, "expedientes": 1, "documentos": 1, "horas": 2},
}

USUARIO_SISTEMA = "sistema"     # migraciones y guiones de línea de órdenes
LARGO_MINIMO_CONTRASENA = 10
_ID_VALIDO = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")
_SCRYPT = {"n": 2 ** 15, "r": 8, "p": 1}


# --- Consulta -----------------------------------------------------------------------------------

def obtener(con, usuario: str):
    return con.execute("SELECT * FROM usuarios WHERE id = ?", (usuario,)).fetchone()


def lista(con, *, activos: bool = False) -> list:
    sql = "SELECT * FROM usuarios" + (" WHERE activo = 1" if activos else "")
    return con.execute(sql + " ORDER BY activo DESC, nombre COLLATE NOCASE").fetchall()


def es_socio(con, usuario: str | None) -> bool:
    fila = obtener(con, usuario) if usuario else None
    return bool(fila and fila["activo"] and fila["perfil"] == "socio")


def permisos(con, usuario: str, *, efectivos: bool = True) -> dict[str, int]:
    """Nivel de cada módulo para el usuario (0 si no tiene o está desactivado).

    P24: con `efectivos` (lo normal), también 0 en los módulos que la entidad no usa (`modulos.activos`). La
    sincronización pide los guardados (`efectivos=False`): esconder un módulo no cambia las claves de nadie."""
    fila = obtener(con, usuario)
    if not fila or not fila["activo"]:
        return {m: 0 for m in MODULOS}
    if fila["perfil"] == "socio":
        niveles = {m: 2 for m in MODULOS}
    else:
        guardados = dict(con.execute("SELECT modulo, nivel FROM usuario_permisos WHERE usuario_id = ?", (usuario,)))
        niveles = {m: int(guardados.get(m, 0)) for m in MODULOS}
    if efectivos:
        from .modulos import activos

        usados = activos(con)
        niveles = {m: (n if m in usados else 0) for m, n in niveles.items()}
    return niveles


def permiso(con, usuario: str | None, modulo: str) -> int:
    if not usuario:
        return 0
    if modulo not in MODULOS:
        raise ValueError(f"Módulo desconocido: {modulo}")
    return permisos(con, usuario)[modulo]


def puede(con, usuario: str | None, modulo: str, nivel: int = 1) -> bool:
    return permiso(con, usuario, modulo) >= nivel


def solo_asignados(con, usuario: str | None) -> bool:
    """El usuario solo ve los expedientes que tiene asignados (alcance «asignados»)."""
    return expedientes_visibles(con, usuario) is not None


def expedientes_visibles(con, usuario: str | None) -> set[str] | None:
    """None = todos; si no, el conjunto de ids de los expedientes asignados."""
    fila = obtener(con, usuario) if usuario else None
    if fila is None or not fila["activo"]:
        return set()
    if fila["alcance"] == "todos":
        return None
    return {f[0] for f in con.execute("SELECT expediente_id FROM usuario_expedientes WHERE usuario_id = ?",
                                      (usuario,))}


def ve_expediente(con, usuario: str | None, id_expediente: str | None) -> bool:
    visibles = expedientes_visibles(con, usuario)
    return visibles is None or id_expediente in visibles


def filtro_expedientes(con, usuario: str | None, columna: str = "e.id") -> tuple[str, list]:
    """Fragmento SQL («AND …») que limita una consulta a los expedientes que el usuario puede ver."""
    fila = obtener(con, usuario) if usuario else None
    if fila is not None and fila["activo"] and fila["alcance"] == "todos":
        return "", []
    return (f" AND {columna} IN (SELECT expediente_id FROM usuario_expedientes WHERE usuario_id = ?)",
            [usuario or ""])


def asignados(con, usuario: str) -> list:
    return con.execute(
        """SELECT e.id, e.codigo, e.titulo, ue.desde FROM usuario_expedientes ue
           JOIN expedientes e ON e.id = ue.expediente_id WHERE ue.usuario_id = ? ORDER BY e.codigo DESC""",
        (usuario,)).fetchall()


def con_acceso_a(con, id_expediente: str) -> list:
    """Usuarios que ven el expediente: los de alcance «todos» y los que lo tienen asignado."""
    return con.execute(
        """SELECT u.*, ue.desde AS asignado_desde FROM usuarios u
           LEFT JOIN usuario_expedientes ue ON ue.usuario_id = u.id AND ue.expediente_id = ?
           WHERE u.activo = 1 AND (u.alcance = 'todos' OR ue.usuario_id IS NOT NULL)
           ORDER BY u.alcance DESC, u.nombre COLLATE NOCASE""", (id_expediente,)).fetchall()


# --- Contraseñas ---------------------------------------------------------------------------------

def _b64(datos: bytes) -> str:
    return base64.b64encode(datos).decode()


def _derivar(contrasena: str, sal: bytes, n: int, r: int, p: int) -> bytes:
    return hashlib.scrypt(contrasena.encode("utf-8"), salt=sal, n=n, r=r, p=p, maxmem=256 * 1024 * 1024, dklen=32)


def resumen_contrasena(contrasena: str) -> str:
    """«scrypt$n$r$p$sal$hash» (sal y hash en base64)."""
    sal = os.urandom(16)
    h = _derivar(contrasena, sal, **_SCRYPT)
    return f"scrypt${_SCRYPT['n']}${_SCRYPT['r']}${_SCRYPT['p']}${_b64(sal)}${_b64(h)}"


def _coincide(contrasena: str, guardada: str) -> bool:
    try:
        tipo, n, r, p, sal, h = guardada.split("$")
        if tipo != "scrypt":
            return False
        calculado = _derivar(contrasena, base64.b64decode(sal), int(n), int(r), int(p))
        return hmac.compare_digest(calculado, base64.b64decode(h))
    except (ValueError, TypeError):
        return False


# Resumen fijo para comparar cuando el usuario no existe o no tiene contraseña: así tarda lo mismo.
_RESUMEN_FICTICIO = None


def comprobar_contrasena(con, usuario: str, contrasena: str) -> bool:
    """True si el usuario está activo, tiene contraseña y coincide. Tarda lo mismo en todos los casos."""
    global _RESUMEN_FICTICIO
    fila = obtener(con, usuario)
    guardada = fila["contrasena"] if fila and fila["activo"] else None
    if not guardada:
        if _RESUMEN_FICTICIO is None:
            _RESUMEN_FICTICIO = resumen_contrasena(secrets.token_hex(16))
        _coincide(contrasena, _RESUMEN_FICTICIO)
        return False
    return _coincide(contrasena, guardada)


def puede_poner_la_primera(con, usuario: str) -> bool:
    """P24: ¿puede este usuario, que aún no tiene contraseña, ponérsela al entrar desde este equipo?

    Sí si es el usuario de la sincronización de este equipo (su propio equipo, también el que se unió con una
    invitación) o si nadie en la entidad tiene contraseña todavía (una entidad de antes, en su único equipo). Así,
    en el equipo de otro nadie puede ponerle la contraseña a quien aún no la tiene."""
    fila = obtener(con, usuario)
    if fila is None or not fila["activo"] or fila["contrasena"]:
        return False
    sync = con.execute("SELECT valor FROM metadatos WHERE clave = 'sync_usuario'").fetchone()
    if sync and sync[0] == usuario:
        return True
    return not con.execute("SELECT 1 FROM usuarios WHERE activo = 1 AND contrasena IS NOT NULL"
                           " AND contrasena <> ''").fetchone()


def fijar_contrasena(con, usuario: str, contrasena: str | None) -> None:
    """Pone o quita (None o vacía) la contraseña. Anula las sesiones recordadas del usuario en este equipo."""
    if not obtener(con, usuario):
        raise DatoInvalido("Ese usuario no existe.")
    if contrasena:
        if len(contrasena) < LARGO_MINIMO_CONTRASENA:
            raise DatoInvalido(f"La contraseña debe tener al menos {LARGO_MINIMO_CONTRASENA} caracteres.",
                               campo="contrasena")
        valor = resumen_contrasena(contrasena)
    else:
        valor = None
    with transaccion(con):
        con.execute("UPDATE usuarios SET contrasena = ? WHERE id = ?", (valor, usuario))
        olvidar_sesiones(con, usuario)


# --- Altas y cambios -----------------------------------------------------------------------------

def _validar_permisos(perfil: str, alcance: str, niveles: dict[str, int]) -> None:
    if perfil not in PERFILES:
        raise DatoInvalido("Perfil desconocido.", campo="perfil")
    if alcance not in ALCANCES:
        raise DatoInvalido("Alcance desconocido.", campo="alcance")
    for m, n in niveles.items():
        if m not in MODULOS:
            raise DatoInvalido(f"Módulo desconocido: {m}.")
        if n not in NIVELES:
            raise DatoInvalido(f"Nivel no válido en {MODULOS[m]}.")
    if perfil == "socio" and alcance != "todos":
        raise DatoInvalido("Un socio ve siempre todos los expedientes.", campo="alcance")
    if alcance == "asignados":
        prohibidos = [MODULOS[m] for m in MODULOS_SIN_EXPEDIENTE if niveles.get(m, 0) > 0]
        if prohibidos:
            raise DatoInvalido("Quien solo ve sus expedientes asignados no puede entrar en: "
                               + ", ".join(prohibidos) + ".", campo="alcance")


def _guardar_permisos(con, usuario: str, perfil: str, niveles: dict[str, int]) -> None:
    con.execute("DELETE FROM usuario_permisos WHERE usuario_id = ?", (usuario,))
    if perfil == "socio":
        return
    con.executemany("INSERT INTO usuario_permisos (usuario_id, modulo, nivel) VALUES (?, ?, ?)",
                    [(usuario, m, niveles.get(m, 0)) for m in MODULOS])


def _accesos_antes(con, usuario: str) -> set[str]:
    """Compartimentos que tenía el usuario antes de un cambio (P6, parte B). Un socio tenía la maestra: si deja
    de serlo, lo que protege es la rotación de la maestra, no las épocas."""
    from . import sync_accesos

    fila = obtener(con, usuario)
    if fila is None or fila["perfil"] == "socio":
        return set()
    return sync_accesos.compartimentos_de(con, usuario)


def _accesos_despues(con, usuario: str, antes: set[str]) -> None:
    from . import sync_accesos

    if not con.execute("SELECT 1 FROM sqlite_master WHERE name = 'accesos_periodos'").fetchone():
        return          # base anterior a M40 (solo durante las migraciones)
    sync_accesos.tras_cambio(con, usuario, antes)


def _socios_activos(con) -> int:
    return con.execute("SELECT count(*) FROM usuarios WHERE activo = 1 AND perfil = 'socio'").fetchone()[0]


def _exigir_socio(con, quien: str | None) -> None:
    # Sin «quien» lo hace el propio programa (primera puesta en marcha, pruebas, guiones).
    if quien is not None and not es_socio(con, quien):
        raise DatoInvalido("Solo un socio puede administrar usuarios y permisos.")


def crear(con, usuario: str, nombre: str, perfil: str = "socio", *, email: str | None = None,
          niveles: dict[str, int] | None = None, alcance: str | None = None, quien: str | None = None) -> str:
    usuario = (usuario or "").strip().lower()
    nombre = (nombre or "").strip()
    if not _ID_VALIDO.match(usuario):
        raise DatoInvalido("El usuario va en minúsculas, sin espacios ni acentos (por ejemplo «miguel»).",
                           campo="usuario")
    if usuario == USUARIO_SISTEMA:
        raise DatoInvalido("Ese nombre de usuario está reservado.", campo="usuario")
    if not nombre:
        raise DatoInvalido("Falta el nombre.", campo="nombre")
    _exigir_socio(con, quien)
    if obtener(con, usuario):
        raise DatoInvalido(f"Ya existe el usuario «{usuario}».", campo="usuario")
    base, alcance_base = PERMISOS_DE_PERFIL.get(perfil, ({}, "todos"))
    niveles = {m: 0 for m in MODULOS} | dict(base) | dict(niveles or {})
    alcance = alcance or alcance_base
    _validar_permisos(perfil, alcance, niveles)
    with transaccion(con):
        con.execute("INSERT INTO usuarios (id, nombre, creado, perfil, alcance, activo, email)"
                    " VALUES (?, ?, ?, ?, ?, 1, ?)", (usuario, nombre, ahora(), perfil, alcance, email or None))
        _guardar_permisos(con, usuario, perfil, niveles)
        _accesos_despues(con, usuario, set())
    return usuario


def cambiar(con, usuario: str, *, quien: str | None = None, nombre: str | None = None, email: str | None = None,
            perfil: str | None = None, alcance: str | None = None, niveles: dict[str, int] | None = None) -> None:
    """Cambia datos y permisos. Si cambia el perfil y no se dan niveles, se aplican los del perfil nuevo."""
    fila = obtener(con, usuario)
    if not fila:
        raise DatoInvalido("Ese usuario no existe.")
    _exigir_socio(con, quien)
    perfil_nuevo = perfil or fila["perfil"]
    if niveles is None:
        if perfil and perfil != fila["perfil"]:
            niveles = dict(PERMISOS_DE_PERFIL.get(perfil_nuevo, ({}, "todos"))[0])
            alcance = alcance or PERMISOS_DE_PERFIL.get(perfil_nuevo, ({}, "todos"))[1]
        else:
            niveles = permisos(con, usuario) if fila["activo"] else dict(
                con.execute("SELECT modulo, nivel FROM usuario_permisos WHERE usuario_id = ?", (usuario,)))
    niveles = {m: 0 for m in MODULOS} | niveles
    alcance_nuevo = alcance or fila["alcance"]
    if perfil_nuevo == "socio":
        alcance_nuevo = "todos"
    _validar_permisos(perfil_nuevo, alcance_nuevo, niveles)
    if fila["perfil"] == "socio" and perfil_nuevo != "socio" and fila["activo"] and _socios_activos(con) <= 1:
        raise DatoInvalido("Tiene que quedar al menos un socio activo.", campo="perfil")
    if nombre is not None and not nombre.strip():
        raise DatoInvalido("Falta el nombre.", campo="nombre")
    antes = _accesos_antes(con, usuario)
    with transaccion(con):
        con.execute("UPDATE usuarios SET nombre = ?, email = ?, perfil = ?, alcance = ? WHERE id = ?",
                    ((nombre or fila["nombre"]).strip(), fila["email"] if email is None else (email.strip() or None),
                     perfil_nuevo, alcance_nuevo, usuario))
        _guardar_permisos(con, usuario, perfil_nuevo, niveles)
        if alcance_nuevo == "todos":
            con.execute("DELETE FROM usuario_expedientes WHERE usuario_id = ?", (usuario,))
        _accesos_despues(con, usuario, antes)


def desactivar(con, usuario: str, *, quien: str | None = None) -> None:
    fila = obtener(con, usuario)
    if not fila:
        raise DatoInvalido("Ese usuario no existe.")
    _exigir_socio(con, quien)
    if fila["perfil"] == "socio" and fila["activo"] and _socios_activos(con) <= 1:
        raise DatoInvalido("Tiene que quedar al menos un socio activo.")
    antes = _accesos_antes(con, usuario)
    with transaccion(con):
        con.execute("UPDATE usuarios SET activo = 0 WHERE id = ?", (usuario,))
        olvidar_sesiones(con, usuario)
        _accesos_despues(con, usuario, antes)


def activar(con, usuario: str, *, quien: str | None = None) -> None:
    if not obtener(con, usuario):
        raise DatoInvalido("Ese usuario no existe.")
    _exigir_socio(con, quien)
    with transaccion(con):
        con.execute("UPDATE usuarios SET activo = 1 WHERE id = ?", (usuario,))
        _accesos_despues(con, usuario, set())


def asignar_expediente(con, usuario: str, id_expediente: str, *, quien: str | None = None) -> None:
    fila = obtener(con, usuario)
    if not fila:
        raise DatoInvalido("Ese usuario no existe.")
    _exigir_socio(con, quien)
    if not con.execute("SELECT 1 FROM expedientes WHERE id = ?", (id_expediente,)).fetchone():
        raise DatoInvalido("Ese expediente no existe.")
    if fila["alcance"] != "asignados":
        raise DatoInvalido(f"{fila['nombre']} ya ve todos los expedientes.")
    with transaccion(con):
        con.execute("INSERT OR IGNORE INTO usuario_expedientes (usuario_id, expediente_id, desde) VALUES (?, ?, ?)",
                    (usuario, id_expediente, ahora()[:10]))
        _accesos_despues(con, usuario, set())


def quitar_expediente(con, usuario: str, id_expediente: str, *, quien: str | None = None) -> None:
    _exigir_socio(con, quien)
    antes = _accesos_antes(con, usuario)
    with transaccion(con):
        con.execute("DELETE FROM usuario_expedientes WHERE usuario_id = ? AND expediente_id = ?",
                    (usuario, id_expediente))
        _accesos_despues(con, usuario, antes)


def id_propuesto(nombre: str) -> str:
    """Id corto a partir de un nombre: «Miguel Ángel» → «miguel»."""
    import unicodedata

    primero = (nombre or "").strip().split(" ")[0].lower()
    sin_acentos = "".join(c for c in unicodedata.normalize("NFD", primero) if unicodedata.category(c) != "Mn")
    limpio = re.sub(r"[^a-z0-9_-]", "", sin_acentos)
    return limpio or "usuario"


def asegurar_primero(con) -> str | None:
    """Una entidad sin usuarios crea el primero (socio, sin contraseña). Devuelve su id si lo crea.

    El id es el usuario de la sincronización si la entidad está vinculada; si no, el de la sesión de Windows.
    """
    if con.execute("SELECT 1 FROM usuarios").fetchone():
        return None
    fila = con.execute("SELECT valor FROM metadatos WHERE clave = 'sync_usuario'").fetchone()
    candidato = fila[0] if fila and fila[0] else id_propuesto(os.environ.get("USERNAME", ""))
    if not _ID_VALIDO.match(candidato) or candidato == USUARIO_SISTEMA:
        candidato = "socio"
    return crear(con, candidato, candidato.capitalize(), "socio")


# --- Sesiones recordadas en este equipo ------------------------------------------------------------
# En el almacén de Windows queda un testigo aleatorio; en `metadatos` (clave local, no se sincroniza) solo su
# resumen y el usuario. Se anula al cambiar la contraseña, al desactivar al usuario o desde «Usuarios».

CLAVE_SESION_RECORDADA = "sesion_recordada"
SERVICIO_ALMACEN = "CerenGEST"


def _id_entidad(con) -> str:
    return con.execute("SELECT valor FROM metadatos WHERE clave = 'id'").fetchone()[0]


def _resumen_testigo(testigo: str) -> str:
    return hashlib.sha256(testigo.encode()).hexdigest()


def recordar_sesion(con, usuario: str) -> None:
    import keyring

    testigo = secrets.token_urlsafe(32)
    keyring.set_password(SERVICIO_ALMACEN, f"sesion:{_id_entidad(con)}", testigo)
    with transaccion(con):
        con.execute("INSERT INTO metadatos (clave, valor) VALUES (?, ?)"
                    " ON CONFLICT(clave) DO UPDATE SET valor = excluded.valor",
                    (CLAVE_SESION_RECORDADA, f"{usuario}:{_resumen_testigo(testigo)}"))


def sesion_recordada(con) -> str | None:
    """Usuario recordado en este equipo, si el testigo del almacén coincide y el usuario sigue activo."""
    import keyring

    fila = con.execute("SELECT valor FROM metadatos WHERE clave = ?", (CLAVE_SESION_RECORDADA,)).fetchone()
    if not fila or ":" not in fila[0]:
        return None
    usuario, resumen = fila[0].rsplit(":", 1)
    try:
        testigo = keyring.get_password(SERVICIO_ALMACEN, f"sesion:{_id_entidad(con)}")
    except Exception:
        return None
    if not testigo or not hmac.compare_digest(_resumen_testigo(testigo), resumen):
        return None
    u = obtener(con, usuario)
    # P24: una sesión recordada de un usuario sin contraseña ya no vale (se entra siempre con contraseña)
    return usuario if u and u["activo"] and u["contrasena"] else None


def usuario_recordado(con) -> str | None:
    """Usuario al que pertenece la sesión recordada de este equipo (aunque no se compruebe el testigo)."""
    fila = con.execute("SELECT valor FROM metadatos WHERE clave = ?", (CLAVE_SESION_RECORDADA,)).fetchone()
    return fila[0].rsplit(":", 1)[0] if fila and ":" in fila[0] else None


def olvidar_sesiones(con, usuario: str | None = None) -> None:
    """Anula la sesión recordada de este equipo (solo si es de `usuario`, si se da)."""
    import keyring

    if usuario is not None and usuario_recordado(con) != usuario:
        return
    with transaccion(con):
        con.execute("DELETE FROM metadatos WHERE clave = ?", (CLAVE_SESION_RECORDADA,))
    try:
        keyring.delete_password(SERVICIO_ALMACEN, f"sesion:{_id_entidad(con)}")
    except Exception:
        pass


# --- Persona del estudio -------------------------------------------------------------------------------

def persona_de(con, usuario: str | None):
    """La persona del estudio (`personas_equipo`) que es este usuario, si la hay (la activa antes que una de baja)."""
    return con.execute("SELECT * FROM personas_equipo WHERE usuario_id = ? ORDER BY activo DESC LIMIT 1",
                       (usuario or "",)).fetchone()


def persona_id_de(con, usuario: str | None) -> str | None:
    p = persona_de(con, usuario)
    return p["id"] if p else None


def expedientes_abiertos(con, usuario: str | None, *, descendente: bool = True) -> list:
    """Los expedientes abiertos (presupuesto o encargo) que ve ese usuario, con el nombre del cliente: los que ofrecen
    las pantallas de horas y tareas, los archivos del móvil y la entrada para Claude."""
    sql, params = filtro_expedientes(con, usuario)
    return con.execute(
        "SELECT e.id, e.codigo, e.titulo, e.estado, t.nombre AS cliente FROM expedientes e"
        " LEFT JOIN terceros t ON t.id = e.cliente_id WHERE e.estado IN ('presupuesto', 'encargo')" + sql
        + " ORDER BY e.codigo" + (" DESC" if descendente else ""), params).fetchall()


def ligar_persona(con, usuario: str, persona_id: str | None, *, quien: str | None = None) -> None:
    """Liga el usuario con su persona del estudio (sus partes de horas). None la desliga."""
    if not obtener(con, usuario):
        raise DatoInvalido("Ese usuario no existe.")
    _exigir_socio(con, quien)
    if persona_id:
        fila = con.execute("SELECT usuario_id FROM personas_equipo WHERE id = ?", (persona_id,)).fetchone()
        if fila is None:
            raise DatoInvalido("Esa persona del estudio no existe.", campo="persona_id")
        if fila[0] and fila[0] != usuario:
            raise DatoInvalido("Esa persona del estudio ya es de otro usuario.", campo="persona_id")
    with transaccion(con):
        con.execute("UPDATE personas_equipo SET usuario_id = NULL WHERE usuario_id = ? AND id IS NOT ?",
                    (usuario, persona_id))
        if persona_id:
            con.execute("UPDATE personas_equipo SET usuario_id = ? WHERE id = ?", (usuario, persona_id))


def actualizar_perfiles_de_partida(con) -> None:
    """M34: los empleados y colaboradores con los permisos de partida antiguos pasan a los nuevos (P3B).
    Los que se ajustaron a mano no se tocan."""
    for perfil, antes in PERMISOS_DE_PERFIL_ANTES_DE_P3B.items():
        nuevos = PERMISOS_DE_PERFIL[perfil][0]
        for usuario, in con.execute("SELECT id FROM usuarios WHERE perfil = ?", (perfil,)).fetchall():
            tiene = {m: n for m, n in con.execute("SELECT modulo, nivel FROM usuario_permisos WHERE usuario_id = ?",
                                                   (usuario,)) if n}
            if tiene != antes:
                continue
            con.execute("DELETE FROM usuario_permisos WHERE usuario_id = ?", (usuario,))
            con.executemany("INSERT INTO usuario_permisos (usuario_id, modulo, nivel) VALUES (?, ?, ?)",
                            [(usuario, m, n) for m, n in nuevos.items()])
