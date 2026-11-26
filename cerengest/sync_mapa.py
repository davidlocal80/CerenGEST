"""Compartimentos de la sincronización: a qué módulo (y expediente) pertenece cada fila, y sus claves.

Un **compartimento** es la unidad que se cifra con una misma clave (P6):

- ``admin``: usuarios, permisos, asignaciones, equipos y datos de la entidad;
- ``mod:<módulo>``: datos de un módulo que no cuelgan de un expediente (``mod:contabilidad``);
- ``exp:<id de expediente>:<módulo>``: datos de un módulo que cuelgan de un expediente.

La clave de un compartimento se deriva de la maestra y de su época (la parte B sube la época al quitar un
acceso). Quien añada una tabla tiene que darle aquí su sitio: la prueba `test_toda_tabla_tiene_compartimento`
falla si falta.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

ADMIN = "admin"


@dataclass(frozen=True)
class Sitio:
    """Dónde va una tabla.

    modulo: «admin» o un código de `usuarios.MODULOS`.
    expediente: None si la tabla no cuelga de un expediente; si cuelga, la columna propia con el id del
        expediente («expediente_id», o «id» en `expedientes`) o «<columna>→<tabla padre>» para tomarlo del
        registro padre (el padre debe tener `expediente_id`).
    opcional: el expediente puede venir vacío (p. ej. un parte de horas sin expediente): entonces va a
        ``mod:<módulo>``.
    """
    modulo: str
    expediente: str | None = None
    opcional: bool = False


_EXP = "expediente_id"

MAPA: dict[str, Sitio] = {
    # admin
    "usuarios": Sitio(ADMIN), "usuario_permisos": Sitio(ADMIN), "usuario_expedientes": Sitio(ADMIN),
    "dispositivos": Sitio(ADMIN), "metadatos": Sitio(ADMIN), "compartimento_epocas": Sitio(ADMIN),
    "intercambios": Sitio(ADMIN), "accesos_periodos": Sitio(ADMIN), "claves_anteriores": Sitio(ADMIN),
    # P24: módulos que usa la entidad (también va en el paquete limitado) e invitaciones
    "entidad_modulos": Sitio(ADMIN), "invitaciones": Sitio(ADMIN),
    # configuración (datos comunes del estudio)
    "categorias_encargo": Sitio("configuracion"), "campos_ficha": Sitio("configuracion"),
    "tipos_encargo": Sitio("configuracion"), "fases_facturacion": Sitio("configuracion"),
    "calc_parametros": Sitio("configuracion"), "calc_coste_personal": Sitio("configuracion"),
    "calc_coste_indirecto": Sitio("configuracion"), "calc_precios": Sitio("configuracion"),
    "catalogo_tareas": Sitio("configuracion"), "tareas_sugeridas": Sitio("configuracion"),
    "actividades": Sitio("configuracion"), "personas_equipo": Sitio("configuracion"),
    "tecnicos": Sitio("configuracion"), "festivos": Sitio("configuracion"), "ausencias": Sitio("configuracion"),
    "personas_coste": Sitio("configuracion"), "procedencias": Sitio("configuracion"),
    "actividades_estudio": Sitio("configuracion"), "tipologias_edificio": Sitio("configuracion"),
    "pem_modulos": Sitio("configuracion"), "estructuras_carpeta": Sitio("configuracion"),
    "plantillas_correo": Sitio("configuracion"), "pasos_plantilla": Sitio("configuracion"),
    "tareas_anuales": Sitio("configuracion"),          # P16: tareas de cada enero (lo marcado)
    # clientes y proveedores
    "terceros": Sitio("clientes"), "comprobaciones_vies": Sitio("clientes"),
    # expedientes (por expediente)
    "expedientes": Sitio("expedientes", "id"), "expediente_personas": Sitio("expedientes", _EXP),
    "expediente_tecnicos": Sitio("expedientes", _EXP), "expediente_datos": Sitio("expedientes", _EXP),
    "expediente_superficies": Sitio("expedientes", _EXP), "ficha_versiones": Sitio("expedientes", _EXP),
    "notas_expediente": Sitio("expedientes", _EXP), "expediente_contactos": Sitio("expedientes", _EXP),
    "notas_adjuntos": Sitio("expedientes", "nota_id→notas_expediente"),
    # honorarios
    "presupuestos": Sitio("honorarios", _EXP), "hitos_facturacion": Sitio("honorarios", _EXP),
    "proformas": Sitio("honorarios", _EXP), "pem_estimaciones": Sitio("honorarios", _EXP),
    "autopromocion": Sitio("honorarios", _EXP), "obras_coste": Sitio("honorarios"),
    # horas
    "partes_horas": Sitio("horas", _EXP, opcional=True),
    # documentos
    "documentos": Sitio("documentos", _EXP), "entregas": Sitio("documentos", _EXP),
    # P27: los correos y los chats van con el cliente o el proveedor; con expediente, en el de su expediente; sin él,
    # en el del módulo, que no llega a los equipos con acceso limitado (`sync_accesos.SOLO_POR_EXPEDIENTE`)
    "correos": Sitio("documentos", _EXP, opcional=True), "whatsapp_chats": Sitio("documentos", _EXP, opcional=True),
    # seguimiento de encargos (P9): módulo «obra», por expediente
    "expediente_pasos": Sitio("obra", _EXP), "plazos": Sitio("obra", _EXP), "tramites": Sitio("obra", _EXP),
    "obras": Sitio("obra", _EXP), "obra_diario": Sitio("obra", _EXP),
    "obra_adjuntos": Sitio("obra", "entrada_id→obra_diario"),
    "obra_actas": Sitio("obra", _EXP), "certificaciones": Sitio("obra", _EXP),
    "obras_rc": Sitio("obra", _EXP),
    # contabilidad (no por expediente, aunque algunas filas lo citen)
    "cuentas": Sitio("contabilidad"), "bolsas": Sitio("contabilidad"), "asientos": Sitio("contabilidad"),
    "apuntes": Sitio("contabilidad"), "operaciones": Sitio("contabilidad"), "iva_lineas": Sitio("contabilidad"),
    "bienes": Sitio("contabilidad"), "ejercicios": Sitio("contabilidad"),
    "ejercicios_historial": Sitio("contabilidad"), "documentos_recibidos": Sitio("contabilidad"),
    "viviendas_afectas": Sitio("contabilidad"), "gastos_vivienda": Sitio("contabilidad"),
    "avisos_ignorados": Sitio("contabilidad"), "uso_lector": Sitio("contabilidad"),
    "extractos": Sitio("contabilidad"), "movimientos_banco": Sitio("contabilidad"),
    "movimiento_operaciones": Sitio("contabilidad"), "reglas_banco": Sitio("contabilidad"),
    "prestamos": Sitio("contabilidad"), "remesas": Sitio("contabilidad"), "remesa_lineas": Sitio("contabilidad"),
    "reclamaciones": Sitio("contabilidad"), "reclamacion_plantillas": Sitio("contabilidad"),
    "facturae": Sitio("contabilidad"),                 # P14: Facturae generado desde una factura emitida
    # P23: facturas expedidas por CerenGEST, su cadena de registros, sus documentos y entregas, y desde qué número
    # numera el programa. Con la contabilidad: no llegan a un equipo sin ese módulo.
    "facturas_expedidas": Sitio("contabilidad"), "registros_facturacion": Sitio("contabilidad"),
    "facturas_documentos": Sitio("contabilidad"), "facturas_entregas": Sitio("contabilidad"),
    "facturacion_ajustes": Sitio("contabilidad"),
    "tesoreria_ajustes": Sitio("contabilidad"), "presupuesto_anual": Sitio("contabilidad"),
    # personal (P13): compartimento propio, que nunca llega a un usuario sin el módulo «personal»
    "empleados": Sitio("personal"), "practicas_dias": Sitio("personal"),
    # cálculo de nóminas (P13B): tablas por año y convenios
    "nomina_parametros": Sitio("personal"), "convenios": Sitio("personal"), "convenio_tablas": Sitio("personal"),
    # P26: precios del convenio por año (hora extra, kilómetro, dietas y teletrabajo)
    "convenio_precios": Sitio("personal"),
    # registro de jornada (P13, corregido): con las horas, para fichar desde cada equipo sin la clave de personal
    "jornadas": Sitio("horas"),
    # P20: líneas ya apuntadas de los archivos del móvil (horas y fichajes); sin expediente, como los fichajes
    "importaciones_movil": Sitio("horas"),
    # protección de datos (P13)
    "consentimientos": Sitio("clientes"), "conservacion_plazos": Sitio("configuracion"),
    # impuestos
    "presentaciones": Sitio("impuestos"),
    # agenda (P17): las anotaciones con expediente, en el de su expediente; las demás y lo de cada usuario, en el
    # del módulo
    "agenda_eventos": Sitio("agenda", _EXP, opcional=True),
    "agenda_participantes": Sitio("agenda", "evento_id→agenda_eventos"),
    "agenda_excepciones": Sitio("agenda", "evento_id→agenda_eventos"),
    "agenda_notas_dia": Sitio("agenda"), "agenda_preferencias": Sitio("agenda"),
    "agenda_calendario_fiscal": Sitio("agenda"),
    # P22: propuestas de Claude y registro de lo que lee. Compartimento propio, que de partida solo tienen los
    # socios: una propuesta puede llevar texto de cualquier módulo y no se reparte por expediente.
    "claude_propuestas": Sitio("claude"), "claude_lecturas": Sitio("claude"),
    # P15: personas físicas. El vínculo con la otra entidad, lo publicado y lo traído, con los impuestos; las
    # opciones de la persona, con la configuración; las categorías y el presupuesto de casa, en su propio módulo.
    "movimientos_entre": Sitio("contabilidad"),        # P24: movimientos llegados de la otra entidad
    "vinculos_entidad": Sitio("impuestos"), "imputaciones": Sitio("impuestos"), "modelo_datos": Sitio("impuestos"),
    "persona_ajustes": Sitio("configuracion"),
    "categorias_personales": Sitio("economia"), "presupuesto_personal": Sitio("economia"),
    # P25: proyectos de una persona o de una pareja o familia
    "proyectos": Sitio("proyectos"), "proyecto_partidas": Sitio("proyectos"), "proyecto_tareas": Sitio("proyectos"),
    "proyecto_documentos": Sitio("proyectos"),
    # P25: inversiones (con la economía personal)
    "inversiones": Sitio("economia"), "inversion_valores": Sitio("economia"),
    # P18: tareas, como los partes de horas: con expediente, en el de su expediente; sin él, en el del módulo, que
    # no llega a los equipos con acceso limitado (`sync_accesos.SOLO_POR_EXPEDIENTE`). Los comentarios, con su tarea.
    "tareas": Sitio("obra", _EXP, opcional=True),
    "tarea_comentarios": Sitio("obra", "tarea_id→tareas"),
    # P18: avance de cada hito por mes (producción), con los honorarios de su expediente
    "produccion": Sitio("honorarios", _EXP),
    # P18: subcontratos y las facturas del proveedor ligadas a cada uno
    "subcontratos": Sitio("honorarios", _EXP),
    "subcontrato_gastos": Sitio("honorarios", "subcontrato_id→subcontratos"),
    # P19: lo comercial de un expediente en presupuesto, con sus honorarios; la lista de motivos, con la configuración
    "oportunidades": Sitio("honorarios", _EXP), "motivos_perdida": Sitio("configuracion"),
    # P19: currículum de proyectos, con su expediente; las selecciones guardadas no son de ninguno (`mod:expedientes`,
    # que solo reciben los socios)
    "curriculum_proyectos": Sitio("expedientes", _EXP), "curriculum_fotos": Sitio("expedientes", _EXP),
    "curriculum_selecciones": Sitio("expedientes"),
    # P19: peticiones de consentimiento, con los consentimientos (clientes)
    "peticiones_consentimiento": Sitio("clientes"),
    # P19: registro de «Preguntar a los datos» (la pregunta y la consulta; nunca las filas)
    "preguntas_datos": Sitio("paneles"),
}

# Columnas que solo tienen sentido juntas: si cambia una, el evento lleva todas y ganan o pierden a la vez.
# Evita, por ejemplo, una línea de IVA con la base de un equipo y la cuota de otro.
GRUPOS: dict[str, tuple[frozenset[str], ...]] = {
    "presupuestos": (frozenset({"entrada", "resultado", "horas_total", "base_cent", "iva_cent", "suplidos_cent",
                                "total_cent"}),),
    "proformas": (frozenset({"base_cent", "iva_pct", "iva_cent", "suplidos_cent", "total_cent", "ret_pct",
                             "ret_cent", "lineas"}),),
    "iva_lineas": (frozenset({"base_cent", "pct", "cuota_cent"}),),
    "pem_estimaciones": (frozenset({"entrada", "resultado", "pem_cent"}),),
    "hitos_facturacion": (frozenset({"pct", "importe_cent"}),),
    "operaciones": (frozenset({"importe_cent", "datos"}),),
    "obras_coste": (frozenset({"superficie", "importe_cent", "tipo_importe", "iva_pct"}),),
}


def ampliar_con_grupos(tabla: str, columnas) -> set[str]:
    """Las columnas dadas más las de cualquier grupo que toquen."""
    resultado = set(columnas)
    for grupo in GRUPOS.get(tabla, ()):
        if resultado & grupo:
            resultado |= grupo
    return resultado


# --- Compartimento de una fila -------------------------------------------------------------------

def nombre(modulo: str, expediente: str | None = None) -> str:
    if modulo == ADMIN:
        return ADMIN
    return f"exp:{expediente}:{modulo}" if expediente else f"mod:{modulo}"


def partes(compartimento: str) -> tuple[str, str | None]:
    """(módulo, expediente) de un nombre de compartimento."""
    if compartimento == ADMIN:
        return ADMIN, None
    if compartimento.startswith("mod:"):
        return compartimento[4:], None
    if compartimento.startswith("exp:"):
        expediente, modulo = compartimento[4:].rsplit(":", 1)
        return modulo, expediente
    raise ValueError(f"Compartimento desconocido: {compartimento}")


class SinCompartimento(KeyError):
    pass


def sitio(tabla: str) -> Sitio:
    try:
        return MAPA[tabla]
    except KeyError:
        raise SinCompartimento(f"La tabla {tabla} no tiene compartimento en sync_mapa.MAPA.") from None


def expediente_de(con, tabla: str, fila: dict, borrados: dict | None = None) -> tuple[bool, str | None]:
    """(se sabe, id del expediente) de una fila completa. Sin expediente en el mapa: (True, None).

    `borrados`: {(tabla, id): fila} de registros padre que ya no están en la base (borrados en el mismo lote).
    """
    s = sitio(tabla)
    if s.expediente is None:
        return True, None
    if "→" in s.expediente:
        columna, padre = s.expediente.split("→")
        valor = fila.get(columna)
        if valor is None:
            return False, None
        dato = con.execute(f"SELECT expediente_id FROM {padre} WHERE id = ?", (valor,)).fetchone()
        if dato:
            return True, dato[0]
        fila_padre = (borrados or {}).get((padre, valor))
        return (True, fila_padre["expediente_id"]) if fila_padre else (False, None)
    valor = fila.get(s.expediente)
    if valor is None and not s.opcional:
        return False, None
    return True, valor


def compartimento_de(con, tabla: str, fila: dict, borrados: dict | None = None) -> str | None:
    """Compartimento de una fila completa, o None si no se puede saber (falta el registro padre)."""
    s = sitio(tabla)
    sabido, expediente = expediente_de(con, tabla, fila, borrados)
    if not sabido:
        return None
    return nombre(s.modulo, expediente)


def tablas_del_modulo(modulo: str) -> list[str]:
    return sorted(t for t, s in MAPA.items() if s.modulo == modulo)


# --- Claves --------------------------------------------------------------------------------------

def clave(maestra: bytes, compartimento: str, epoca: int = 1) -> bytes:
    """Clave de un compartimento: HKDF-SHA256 de la maestra con su época y su nombre."""
    return HKDF(algorithm=hashes.SHA256(), length=32, salt=None,
                info=f"CerenGEST v2|{epoca}|{compartimento}".encode()).derive(maestra)


def etiqueta(clave_compartimento: bytes) -> str:
    """16 hex que dicen qué clave descifra una línea sin revelar de qué compartimento es."""
    return hashlib.sha256(clave_compartimento + b"etiqueta").hexdigest()[:16]
