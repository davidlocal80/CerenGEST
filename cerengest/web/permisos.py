"""Autorización de la web por módulo, cerrada por defecto (P2).

Cada *endpoint* pertenece a un módulo (`usuarios.MODULOS`), resuelto por el prefijo más largo de
`MODULO_DE_PREFIJO`. Ver (`GET`) exige nivel 1 y cambiar (cualquier otro método), nivel 2. **Un endpoint sin módulo
declarado da 403**: quien añada una ruta está obligado a decidir su módulo (lo comprueba una prueba).

Fuera de la comprobación: lo estático, la entrada y la salida, «¿Quién eres?», Inicio (enseña solo lo permitido) y
la API de la extensión (usa su propia clave). Lo marcado en `SOLO_SOCIOS` exige además el perfil de socio.
"""

from __future__ import annotations

import html
import re
from urllib.parse import urlsplit

from .. import usuarios as us

# «buscar» (P4) es de todos los módulos: cada resultado se filtra por su módulo y por los expedientes visibles.
LIBRES = ("static", "entrar", "entrar_nuevo", "salir", "quien", "inicio", "api_aeat_", "mi_contrasena", "buscar",
          # P20: la guía «Desde el móvil» solo tiene pasos (ningún dato); cada apartado sale si se tiene su módulo
          "movil_guia",
          # P16: la ayuda de cada área son textos, sin ningún dato
          "ayuda_",
          # P22: la entrada del puente de Claude usa la clave de este equipo, como la extensión
          "api_claude_",
          # P24: quitar la entidad de este equipo (cualquier usuario, con su contraseña)
          "quitar_entidad_")

# Administrar usuarios, copias, exportaciones y claves: solo socios.
SOLO_SOCIOS = ("usuario", "copia", "exportar", "clave_de_recuperacion", "actividad", "expediente_acceso",
               "sincronizacion", "tareas_anio",
               # P12: los informes en archivo llevan todas las cifras del estudio y salen sin cifrar
               "panel_informes_hacer", "este_equipo_informes",
               # P22: encender, apagar y cambiar la clave de la entrada para Claude
               "claude_entrada",
               # P15: vincular esta entidad con otra (la comunidad con la de un socio) y anular el vínculo
               "modelo_imputaciones_vincular", "modelo_imputaciones_anular",
               # P15: llevar la vivienda de un socio a su entidad
               "vivienda_traspasar",
               # P18: dar el visto bueno a una ausencia y encender o apagar que haga falta
               "agenda_ausencia_resolver", "estudio_ausencias",
               # P26: los días de vacaciones de cada persona
               "agenda_ausencias_vacaciones",
               # P26: el precio del kilómetro del estudio para las nóminas
               "estudio_km_nominas",
               # P19: la lista para boletines lleva nombres y correos y sale sin cifrar
               "proteccion_datos_boletin",
               # P24: qué módulos usa la entidad
               "estudio_modulos", "estudio_de_prueba",
               # P24: eliminar la entidad para todos
               "eliminar_entidad",
               # P25: vincular esta entidad con otras, anular el vínculo y publicar lo de cada miembro
               "vinculos_vincular", "vinculos_crear", "vinculos_anular", "vinculos_publicar")

MODULO_DE_PREFIJO = {
    # expedientes
    "expediente": "expedientes",
    "lugares": "expedientes",
    "curriculum": "expedientes",              # P19: currículum de proyectos
    # clientes
    "tercero": "clientes",
    # honorarios
    "presupuesto": "honorarios",
    "pem_": "honorarios",
    "proforma": "honorarios",
    "costes_obras": "honorarios",
    "calibracion": "honorarios",
    "autopromocion": "honorarios",
    "subcontrato": "honorarios",              # P18: subcontratos y pedidos
    "oportunidad": "honorarios",              # P19: oportunidades e informe de pérdidas
    "planificacion": "horas",
    "agenda": "agenda",
    # horas
    "horas": "horas",
    # documentos
    "documento": "documentos",
    "correo": "documentos",
    "fotos": "documentos",
    "whatsapp": "documentos",
    "entregas": "documentos",
    # seguimiento de encargos (P9)
    "encargos": "obra",
    # contabilidad
    "contabilidad": "contabilidad",
    "asiento": "contabilidad",
    # P24: bancos y facturas recibidas, con permiso propio
    "bancos": "bancos",
    "recibido": "recibidas",
    "internacional": "contabilidad",
    "vivienda": "contabilidad",
    # impuestos
    "modelo": "impuestos",
    # paneles e informes (P12): da la pantalla; cada bloque exige además el módulo de sus datos (`panel.datos`)
    "panel": "paneles",
    # configuración
    "contabilidad_bolsas": "configuracion",
    # P18: la producción del mes es de los honorarios, aunque esté en el área de Contabilidad
    "contabilidad_produccion": "honorarios",
    # P23: expedir, rectificar y anular facturas, sus documentos y sus ajustes (ver lo expedido es de contabilidad)
    "contabilidad_facturas_expedir": "facturacion",
    # personal y protección de datos (P13)
    "personal": "personal",
    "proteccion_datos": "configuracion",
    "calculadora": "configuracion",
    "categorias": "configuracion",
    "procedencias": "configuracion",
    "tecnico": "configuracion",
    "equipo": "configuracion",
    "personas": "configuracion",
    "este_equipo": "configuracion",
    "tareas_anio": "configuracion",
    "estudio": "configuracion",
    "usuario": "configuracion",
    "actividad": "configuracion",
    "copia": "configuracion",
    "sincronizacion": "configuracion",
    "exportar": "configuracion",
    "clave_de_recuperacion": "configuracion",
    # P22: propuestas de Claude (la bandeja y encender la entrada en «Este equipo»)
    "claude": "claude",
    # P15: opciones de una persona física y su economía personal (solo existen en su entidad)
    "titular": "configuracion",
    "titular_vivienda": "contabilidad",
    "economia": "economia",
    # P25: vínculos con otras entidades (en la de una persona y en una pareja o familia)
    "vinculos": "configuracion",
    # P25: proyectos (viajes, reformas, inversiones) de una persona o de una pareja o familia
    "proyecto": "proyectos",
    # P24: eliminar la entidad para todos (solo socios)
    "eliminar_entidad": "configuracion",
}


# P24: pantallas de un módulo que solo tienen sentido si la entidad usa además otro (los paneles de presupuestos y de
# rentabilidad sin presupuestos). Solo afecta a si existen, no a los permisos de cada usuario.
REQUIERE = {"panel_comercial": ("honorarios",), "panel_rentabilidad": ("honorarios", "horas")}


def existe(con, endpoint: str | None) -> bool:
    """P24: ¿existe esta pantalla en esta entidad? No, si su módulo no está activo (`modulos`) o si es propia de una
    persona y esto es la comunidad (`persona.endpoint_permitido`). Lo que no existe no sale en el menú ni en la ayuda
    y da 404, para todos los usuarios."""
    from .. import modulos, persona

    if not persona.endpoint_permitido(con, endpoint):
        return False
    if libre(endpoint):
        return True
    modulo = modulo_de(endpoint)
    if modulo is not None and not modulos.activo(con, modulo):
        return False
    extra = next((m for p, m in REQUIERE.items() if (endpoint or "").startswith(p)), ())
    return all(modulos.activo(con, m) for m in extra)


def exigir(con, usuario: str | None, modulo: str, nivel: int = 1) -> None:
    """Para una ruta que, además de su módulo, toca datos de otro: sin ese otro módulo, 403."""
    from flask import abort

    if us.permiso(con, usuario, modulo) < nivel:
        abort(403)


def libre(endpoint: str | None) -> bool:
    e = endpoint or ""
    return any(e == p or (p.endswith("_") and e.startswith(p)) for p in LIBRES)


def modulo_de(endpoint: str | None) -> str | None:
    endpoint = endpoint or ""
    mejor, largo = None, 0
    for prefijo, modulo in MODULO_DE_PREFIJO.items():
        if endpoint.startswith(prefijo) and len(prefijo) > largo:
            mejor, largo = modulo, len(prefijo)
    return mejor


def solo_socios(endpoint: str | None) -> bool:
    return (endpoint or "").startswith(SOLO_SOCIOS)


# `POST` que solo leen: abrir un documento en este equipo con su programa (no cambia nada en la base).
LECTURA_POR_POST = ("documento_abrir",
                    # P23: el libro registro de facturas expedidas a Excel solo lee (escribe en exportaciones)
                    "contabilidad_facturas_registro_libro",
                    # P7: exportar los libros y las bolsas a Excel solo lee la contabilidad (escribe en exportaciones)
                    "contabilidad_libros_exportar", "contabilidad_libros_bolsas",
                    # P20: la hoja del día solo lee la agenda de quien la hace (escribe un archivo en exportaciones)
                    "agenda_hoja_hacer",
                    # P12: exportar la rentabilidad solo lee (escribe un Excel en exportaciones)
                    "panel_rentabilidad_exportar")


def nivel_exigido(metodo: str, endpoint: str | None = None) -> int:
    return 1 if metodo in ("GET", "HEAD") or endpoint in LECTURA_POR_POST else 2


def permitido(con, usuario: str | None, endpoint: str | None, metodo: str) -> bool:
    if libre(endpoint):
        return True
    modulo = modulo_de(endpoint)
    if modulo is None or usuario is None:
        return False
    if solo_socios(endpoint) and not us.es_socio(con, usuario):
        return False
    return us.permiso(con, usuario, modulo) >= nivel_exigido(metodo, endpoint)


# --- Formularios que no se pueden enviar -------------------------------------------------------------
# Quien solo tiene consulta ve los datos pero no los formularios de cambio: en cada `<form method="post">` cuyo
# destino no le está permitido se envuelve el contenido en `<fieldset disabled class="consulta">` (casillas
# deshabilitadas y botones ocultos por CSS). Lo decide el destino de cada formulario, así una pantalla con partes
# de varios módulos (la ficha del expediente) deja enviar solo las suyas. El servidor lo vuelve a comprobar.

_FORM = re.compile(r"(<form\b[^>]*>)(.*?)(</form>)", re.S | re.I)
_ATRIBUTO = re.compile(r'\b(method|action)\s*=\s*"([^"]*)"', re.I)


def desactivar_formularios(cuerpo: str, ruta_actual: str, resolver, puede_enviar) -> str:
    """`resolver(ruta) -> endpoint | None`; `puede_enviar(endpoint) -> bool`."""

    def sustituir(m: re.Match) -> str:
        apertura, contenido, cierre = m.groups()
        atributos = {k.lower(): html.unescape(v) for k, v in _ATRIBUTO.findall(apertura)}
        if atributos.get("method", "get").lower() != "post":
            return m.group(0)
        ruta = urlsplit(atributos.get("action") or ruta_actual).path or ruta_actual
        if puede_enviar(resolver(ruta)):
            return m.group(0)
        return f'{apertura}<fieldset disabled class="consulta">{contenido}</fieldset>{cierre}'

    return _FORM.sub(sustituir, cuerpo)


# --- Alcance por expediente -------------------------------------------------------------------------
# Para quien solo ve sus expedientes asignados: toda ruta que cite un expediente (en la dirección, o un objeto que
# cuelga de uno, o en un campo del formulario) comprueba que es visible; si no, 404 (no se confirma que exista).

_EXPEDIENTE_DE = {
    "id_presupuesto": "SELECT expediente_id FROM presupuestos WHERE id = ?",
    "id_proforma": "SELECT expediente_id FROM proformas WHERE id = ?",
    "id_documento": "SELECT expediente_id FROM documentos WHERE id = ?",
    "id_parte": "SELECT expediente_id FROM partes_horas WHERE id = ?",
    "id_nota": "SELECT expediente_id FROM notas_expediente WHERE id = ?",
    "id_cuadro": "SELECT expediente_id FROM autopromocion WHERE id = ?",
    "id_correo": "SELECT expediente_id FROM correos WHERE id = ?",
    "id_paso": "SELECT expediente_id FROM expediente_pasos WHERE id = ?",
    "id_plazo": "SELECT expediente_id FROM plazos WHERE id = ?",
    "id_tramite": "SELECT expediente_id FROM tramites WHERE id = ?",
    "id_entrada": "SELECT expediente_id FROM obra_diario WHERE id = ?",
    "id_hito": "SELECT expediente_id FROM hitos_facturacion WHERE id = ?",
    "id_rc": "SELECT expediente_id FROM obras_rc WHERE id = ?",
    "id_acta": "SELECT expediente_id FROM obra_actas WHERE id = ?",
    "id_certificacion": "SELECT expediente_id FROM certificaciones WHERE id = ?",
    "id_adjunto_obra": "SELECT d.expediente_id FROM obra_adjuntos a JOIN obra_diario d ON d.id = a.entrada_id"
                       " WHERE a.id = ?",
    "id_evento": "SELECT expediente_id FROM agenda_eventos WHERE id = ?",
    "id_adjunto": "SELECT n.expediente_id FROM notas_adjuntos a JOIN notas_expediente n ON n.id = a.nota_id"
                  " WHERE a.id = ?",
    # P18: una tarea sin expediente no existe para quien solo ve lo asignado (no está en la lista de excepciones)
    "id_tarea": "SELECT expediente_id FROM tareas WHERE id = ?",
    "id_subcontrato": "SELECT expediente_id FROM subcontratos WHERE id = ?",
}
_CAMPOS_EXPEDIENTE = ("expediente", "expediente_id")


def expedientes_citados(con, peticion) -> list[str | None]:
    """Expedientes a los que se refiere la petición. None = un objeto que no existe o no cuelga de ninguno."""
    citados: list[str | None] = []
    for arg, valor in (peticion.view_args or {}).items():
        if arg == "id_expediente":
            citados.append(valor)
        elif arg in _EXPEDIENTE_DE:
            fila = con.execute(_EXPEDIENTE_DE[arg], (valor,)).fetchone()
            if fila is None:
                citados.append(None)
            elif fila[0] is not None or arg not in ("id_parte", "id_evento"):   # pueden no ser de un expediente
                citados.append(fila[0])
    for origen in (peticion.args, peticion.form):
        for campo in _CAMPOS_EXPEDIENTE:
            if origen.get(campo):
                citados.append(origen[campo])
        destino = origen.get("destino") or ""
        if destino.startswith("e:") and destino[2:]:       # horas: «e:<id del expediente>»
            citados.append(destino[2:])
    return citados


def persona_propia(con, usuario: str | None) -> str | None:
    """La persona del estudio (`personas_equipo`) que es este usuario, si la hay."""
    return us.persona_id_de(con, usuario)


def horas_ajenas(con, usuario: str | None, peticion) -> bool:
    """Quien solo ve lo asignado, en horas, solo ve y toca sus propios partes."""
    propia = persona_propia(con, usuario)
    if peticion.form.get("persona_id") and peticion.form["persona_id"] != propia:
        return True
    if peticion.args.get("persona") and peticion.args["persona"] != propia:
        return True
    id_parte = (peticion.view_args or {}).get("id_parte")
    if id_parte:
        fila = con.execute("SELECT persona_id FROM partes_horas WHERE id = ?", (id_parte,)).fetchone()
        return fila is None or fila[0] != propia
    return False
