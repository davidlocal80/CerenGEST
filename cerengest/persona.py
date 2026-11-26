"""Persona física (P15): lo que cambia cuando la entidad es de una persona y no de la comunidad.

Una persona lleva en su entidad su actividad como autónoma y, si quiere, la economía de su casa, separadas por el
**ámbito** de cada apunte («actividad» o «personal»). No tiene socios: no hay reparto del resultado ni cuentas de
socio. Lo personal pasa por la cuenta 550 («Titular de la explotación»), así que nunca toca los gastos ni los
ingresos de la actividad, que son los que van a sus modelos.

Aquí está lo común: saber si la entidad es de una persona, sus opciones, sus bolsas de partida y qué tipos de
operación y qué opciones del menú le corresponden. Los modelos, la imputación desde la comunidad y la economía
personal van en sus propios módulos.
"""

from __future__ import annotations

from . import operaciones as op
from .bd import ahora, transaccion
from .terceros import DatoInvalido

TIPO = op.TIPO_PERSONA
NOMBRES_TIPO = {"comunidad_bienes": "Comunidad de bienes",
                TIPO: "Persona física (su actividad y su economía personal)",
                op.TIPO_GRUPO: "Pareja, familia o grupo (sin NIF)"}

CUENTA_PERSONAL = "550"          # PGC: «Titular de la explotación»
CUENTA_COMPARTIDOS = "552"       # PGC: «Cuenta corriente con otras personas»: lo que me deben de gastos compartidos
BOLSA_PERSONAL = "personal"
BOLSA_COMPARTIDOS = "compartidos"
_FONDO_DE_PARTIDA = "Fondo de la comunidad y resultados"

# Opciones de la persona: clave → (valor de partida, lo que se lee en pantalla). Todas son sí («1») o no («0»).
AJUSTES = {
    "simplificada": ("1", "Mi actividad va en estimación directa simplificada (aplica los gastos de difícil "
                          "justificación)"),
    "ligados_en_130": ("1", "Los gastos míos ligados a la comunidad (vivienda, colegio, responsabilidad civil) "
                            "restan en mi 130. A confirmar con la asesoría"),
}

# Tipos de operación que solo tienen sentido con socios (comunidad) o solo en la entidad de una persona.
TIPOS_SOLO_COMUNIDAD = ("socio_retira", "socio_aporta")
TIPOS_SOLO_PERSONA = ("impuesto_130", "es_de_la_comunidad", "de_la_comunidad")
# Los de la economía personal: solo si la persona la lleva en esta entidad.
TIPOS_ECONOMIA = ("gasto_personal", "ingreso_personal", "gasto_compartido_cobro",
                  "inversion_aporta", "inversion_retira")                     # P25: inversiones
# P24: lo que se apunta en una entidad sin contabilidad (bancos con palabras de casa). Por dentro es la misma
# contabilidad; solo cambia lo que se ofrece.
TIPOS_DE_CASA = TIPOS_ECONOMIA + ("traspaso", "es_de_la_comunidad")
# P25: lo que se apunta en una pareja o familia: lo de casa (sin «me deben»: lo que pone cada miembro ya es su
# cuenta) y lo que mete o se lleva cada miembro.
TIPOS_GRUPO = ("gasto_personal", "ingreso_personal", "traspaso", "socio_aporta", "socio_retira",
               "inversion_aporta", "inversion_retira")
# P27 (David, 26/11/2026): las operaciones habituales, a la vista en Contabilidad → Operaciones; las demás, debajo, en
# «Más operaciones». En la entidad de una persona (y en una pareja o familia), las de casa.
HABITUALES_COMUNIDAD = ("factura_emitida", "gasto_factura", "gasto_sin_factura", "cobro", "traspaso", "socio_retira")
HABITUALES_PERSONA = ("gasto_personal", "ingreso_personal", "traspaso", "es_de_la_comunidad")


def habituales(con) -> tuple[str, ...]:
    """Las operaciones habituales de esta entidad, solo las que se ofrecen en ella (`tipos_operacion`)."""
    lista = HABITUALES_PERSONA if es_persona(con) or op.es_grupo(con) else HABITUALES_COMUNIDAD
    tipos = tipos_operacion(con)
    return tuple(t for t in lista if t in tipos)


def tipos_de_casa(con) -> tuple[str, ...]:
    """Lo que se apunta sin contabilidad (P24). En una pareja o familia (P25), además, lo que mete o se lleva cada
    miembro."""
    return TIPOS_DE_CASA + (("socio_aporta", "socio_retira") if op.es_grupo(con) else ())


def puede_contabilidad(con, usuario: str | None) -> bool:
    """¿Se apunta por Contabilidad? Si no (la entidad no la usa o quien apunta no tiene permiso), por la economía
    personal, con los tipos de casa (P24)."""
    from . import usuarios as us
    from .modulos import activo as modulo_activo

    return modulo_activo(con, "contabilidad") and us.puede(con, usuario, "contabilidad", 2)


# Casillas de un formulario que hablan de socios (en la entidad de una persona no salen) y al revés.
CAMPOS_SOLO_COMUNIDAD = ("asume_socio", "socio_imputado")
CAMPOS_SOLO_PERSONA = ("ligado_comunidad",)
# Cuentas que solo usa una persona: el pago fraccionado del 130 y sus gastos propios (operaciones.TIPOS_GASTO_PERSONA)
CUENTAS_DE_PERSONA = [
    (op.CUENTA_PAGO_130, "Pagos fraccionados del IRPF (modelo 130)", "activo"),
    *((cuenta, nombre, "gasto") for cuenta, nombre in op.TIPOS_GASTO_PERSONA.items()),
]

# Pantallas (por el principio de su endpoint) que solo existen en la entidad de una persona. Ojo: «persona…» son
# las personas del estudio y el personal, que no tienen que ver con esto.
ENDPOINTS_SOLO_PERSONA = ("economia", "titular")


def es_persona(con) -> bool:
    return op.es_persona(con)


def nombre_tipo(tipo: str | None) -> str:
    return NOMBRES_TIPO.get(tipo or "", (tipo or "").replace("_", " "))


# --- Opciones ----------------------------------------------------------------------------------------------------------

def activo(con, clave: str) -> bool:
    """Una opción de la persona (sí o no). Sin guardar, vale su valor de partida."""
    if clave not in AJUSTES:
        raise KeyError(clave)
    fila = con.execute("SELECT valor FROM persona_ajustes WHERE clave = ?", (clave,)).fetchone()
    return (fila[0] if fila else AJUSTES[clave][0]) == "1"


def ajustes(con) -> list[dict]:
    return [{"clave": c, "texto": texto, "activo": activo(con, c)} for c, (_, texto) in AJUSTES.items()]


def guardar_ajustes(con, marcados) -> None:
    """Deja activas las opciones de `marcados` y apagadas las demás."""
    # «economia_personal» era una opción hasta P24; ahora es el módulo «economia» (se ignora si llega de antes)
    marcados = set(marcados or ()) - {"economia_personal"}
    desconocidas = marcados - set(AJUSTES)
    if desconocidas:
        raise DatoInvalido("Opción desconocida: " + ", ".join(sorted(desconocidas)) + ".")
    if not es_persona(con):
        raise DatoInvalido("Estas opciones son de la entidad de una persona física.")
    with transaccion(con):
        for clave in AJUSTES:
            con.execute("INSERT INTO persona_ajustes (clave, valor, modificado) VALUES (?, ?, ?)"
                        " ON CONFLICT(clave) DO UPDATE SET valor = excluded.valor, modificado = excluded.modificado"
                        " WHERE valor <> excluded.valor", (clave, "1" if clave in marcados else "0", ahora()))


def con_economia(con) -> bool:
    """La entidad es de una persona (o, desde P25, de una pareja o familia) y lleva también su economía personal
    (P24: el módulo «economia» activo; antes, la casilla «economia_personal» de las opciones, que M80 pasó al
    módulo)."""
    from .modulos import activo as modulo_activo

    return (es_persona(con) or op.es_grupo(con)) and modulo_activo(con, "economia")


# --- Al crear la entidad -------------------------------------------------------------------------------------------------

def preparar(con) -> None:
    """Bolsas y cuentas de partida de una persona física: lo personal y lo compartido, y el fondo con su nombre.
    Se puede repetir: no duplica nada ni pisa un nombre que la persona haya cambiado."""
    with transaccion(con):
        con.executemany("INSERT OR IGNORE INTO cuentas (codigo, nombre, tipo) VALUES (?, ?, ?)", [
            (CUENTA_PERSONAL, "Titular: lo personal", "patrimonio"), ("5521", "Cuenta con la comunidad", "activo"),
            (CUENTA_COMPARTIDOS, "Gastos compartidos: lo que me deben", "activo"), *CUENTAS_DE_PERSONA])
        con.executemany("INSERT OR IGNORE INTO bolsas (codigo, nombre, clase, cuentas, orden) VALUES (?, ?, ?, ?, ?)", [
            (BOLSA_PERSONAL, "Lo personal", "titular", CUENTA_PERSONAL, 55),
            (BOLSA_COMPARTIDOS, "Gastos compartidos", "compartidos", CUENTA_COMPARTIDOS, 56)])
        con.execute("UPDATE bolsas SET nombre = 'Patrimonio y resultados' WHERE codigo = 'fondo' AND nombre = ?",
                    (_FONDO_DE_PARTIDA,))
    from . import economia

    economia.sembrar(con)       # las categorías de la economía personal, por si la lleva
    from . import inversiones

    inversiones.preparar(con)   # P25: la cuenta y la bolsa de las inversiones


# --- Tipos de operación y menú según la entidad -----------------------------------------------------------------

def tipos_operacion(con) -> dict:
    """`operaciones.TIPOS` tal como se ofrece en esta entidad: una persona no tiene operaciones de socios ni las
    casillas que hablan de ellos; la comunidad no tiene las personales. Una pareja o familia (P25), solo lo de casa
    y lo de sus miembros."""
    if op.es_grupo(con):
        return _tipos_grupo(con)
    if not es_persona(con):
        return {k: {**t, "campos": [c for c in t["campos"] if c.nombre not in CAMPOS_SOLO_PERSONA]}
                for k, t in op.TIPOS.items() if k not in TIPOS_SOLO_PERSONA + TIPOS_ECONOMIA}
    personal = con_economia(con)
    tipos = {}
    for codigo, t in op.TIPOS.items():
        if codigo in TIPOS_SOLO_COMUNIDAD or (codigo in TIPOS_ECONOMIA and not personal):
            continue
        campos = [_dinamico(con, c) for c in t["campos"] if c.nombre not in CAMPOS_SOLO_COMUNIDAD]
        campos = [c for c in campos if c is not None]
        tipos[codigo] = {**t, "campos": campos, "grupo": "Bancos" if t["grupo"] == "Bancos y socios" else t["grupo"]}
    return tipos


def _dinamico(con, campo):
    """P25: los desplegables que dependen de los datos de la entidad («Con qué entidad», «Proyecto»). None: el campo
    no sale (sin proyectos abiertos o sin el módulo)."""
    if campo.nombre == "proyecto":
        return _con_proyectos(con, campo)
    if campo.nombre == "vinculo":
        return _con_vinculos(con, campo)
    if campo.nombre == "inversion":
        return _con_inversiones(con, campo)
    return campo


def _con_inversiones(con, campo):
    """P25: las inversiones abiertas. En un ingreso (opcional) no sale si no hay ninguna."""
    from dataclasses import replace

    from . import inversiones

    abiertas = {i["id"]: i["nombre"] for i in inversiones.abiertas(con)}
    if campo.opcional and not abiertas:
        return None
    vacio = "Ninguna" if campo.opcional else ("Elige…" if abiertas else "Crea antes la inversión en Economía → Inversiones")
    return replace(campo, opciones={"": vacio, **abiertas})


def _con_proyectos(con, campo):
    from dataclasses import replace

    from . import proyectos
    from .modulos import activo as modulo_activo

    if not modulo_activo(con, "proyectos"):
        return None
    opciones = proyectos.opciones(con)
    if not opciones:
        return None
    return replace(campo, opciones={"": "Ninguno", **opciones})


def _con_vinculos(con, campo):
    """P25: el desplegable «Con qué entidad», con las entidades vinculadas de esta persona."""
    from dataclasses import replace

    from . import imputaciones

    activos = imputaciones.vinculos(con, "socio")
    opciones = {v["id"]: v["nombre"] for v in activos}
    if len(activos) != 1:
        opciones = {"": "Elige…" if activos else "La comunidad", **opciones}
    return replace(campo, opciones=opciones, defecto=activos[0]["id"] if len(activos) == 1 else "")


def _tipos_grupo(con) -> dict:
    """P25: en una pareja o familia, los socios son sus miembros, un gasto o un ingreso lo puede pagar o cobrar un
    miembro de su bolsillo y no hay «mi parte» (el reparto sale de los porcentajes de cada miembro)."""
    from dataclasses import replace

    if not con_economia(con):
        return {k: op.TIPOS[k] for k in ("traspaso", "socio_aporta", "socio_retira")}
    tipos = {}
    for codigo in TIPOS_GRUPO:
        t = op.TIPOS[codigo]
        campos = []
        for c in t["campos"]:
            if c.nombre in ("mi_parte_pct", "corriente"):      # en un grupo, todo va a la cuenta del miembro
                continue
            c = _dinamico(con, c)
            if c is None:
                continue
            if codigo == "gasto_personal" and c.nombre == "banco":
                c = replace(c, etiqueta="Quién paga", clase="pagador")
            elif codigo == "ingreso_personal" and c.nombre == "banco":
                c = replace(c, etiqueta="Dónde entra", clase="cobrador")
            elif c.clase == "socio":
                c = replace(c, etiqueta="Miembro")
            campos.append(c)
        nombre = {"socio_aporta": "Aportación de un miembro",
                  "socio_retira": "Un miembro se lleva dinero de lo común"}.get(codigo, t["nombre"])
        grupo = "Bancos y miembros" if t["grupo"] == "Bancos y socios" else t["grupo"]
        tipos[codigo] = {**t, "nombre": nombre, "grupo": grupo, "campos": campos}
    return tipos


def endpoint_permitido(con, endpoint: str | None) -> bool:
    """Las pantallas propias de una persona no existen en la comunidad (y las de la economía personal, solo si la
    lleva)."""
    endpoint = endpoint or ""
    if endpoint.startswith("economia_inversion"):          # P25: en la persona y en una pareja o familia
        return con_economia(con)
    if endpoint.startswith("economia_reparto"):            # P25: solo en una pareja o familia
        return op.es_grupo(con) and con_economia(con)
    if endpoint.startswith("economia_renta"):              # P25: el resumen para la renta es de una persona
        return es_persona(con) and con_economia(con)
    if endpoint.startswith("economia"):
        return con_economia(con)
    if endpoint.startswith("vinculos"):                    # P25: en la comunidad sigue la pantalla de P15
        return es_persona(con) or op.es_grupo(con)
    if endpoint.startswith("modelo") and op.es_grupo(con):   # P25: una pareja o familia no tiene ningún modelo
        return False
    if endpoint.startswith("proyecto"):                    # P25: no son los expedientes del estudio
        return con_economia(con)
    if endpoint.startswith(ENDPOINTS_SOLO_PERSONA):
        return es_persona(con)
    return True
