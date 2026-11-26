"""Interfaz web local de CerenGEST.

Solo escucha en 127.0.0.1 (nunca en la red) y protege los formularios con un
token por sesión, para que ninguna web externa pueda enviar órdenes al programa.
"""

from __future__ import annotations

import secrets
from datetime import date
from decimal import Decimal
from pathlib import Path

from flask import Flask, abort, flash, g, jsonify, redirect, render_template, request, url_for
from werkzeug.exceptions import HTTPException

from .. import categorias as cat
from .. import contabilidad as cont
from .. import copias, salud, entidad, historial, registro
from .. import sincronizacion as sync
from .. import sync_codigos, sync_invitaciones, sync_recepcion
from .. import horas as horas_mod
from .. import personas as personas_mod
from .. import presupuestos as presupuestos_mod
from .. import proformas as proformas_mod
from .. import recurrentes, tareas_anuales
from .. import expedientes as exp
from .. import nif as nifmod
from .. import terceros as ter
from ..bd import transaccion
from ..contabilidad import Linea
from ..formato import euros, fecha, importe, numero
from ..terceros import DatoInvalido


def _centros_dir3():
    """Centros administrativos de la ficha de un cliente que es una administración (P14)."""
    from .. import facturae

    return facturae.CENTROS


def _estados_facturae():
    from .. import facturae

    return facturae.ESTADOS

ETIQUETAS_ESTADO = {
    "presupuesto": "Presupuesto", "encargo": "Encargo", "terminado": "Terminado",
    "rechazado": "Rechazado", "archivado": "Archivado",
}
ETIQUETAS_PAPEL = {
    "promotor": "Promotor", "representante": "Representante",
    "proyectista": "Proyectista", "director_obra": "Director de obra",
    "director_ejecucion": "Director de ejecución", "coordinador_seguridad": "Coordinador de seguridad",
    "otro": "Otro",
}
ETIQUETAS_FASE = {"": "General", "basico": "Básico", "ejecucion": "Ejecución", "final_obra": "Final de obra"}
ETIQUETAS_BLOQUE = {"emplazamiento": "Emplazamiento", "obra": "Datos de la obra",
                    "urbanismo": "Urbanismo", "propio": "Campos propios"}


# --- Formatos a la española (los importes, números y fechas, en `formato`) ----------------------------------


def momento(texto) -> str:
    """Marca de tiempo UTC (`bd.ahora`) en la hora de este equipo: «18/11/2026 10:42»."""
    from datetime import datetime

    if not texto:
        return ""
    try:
        return datetime.fromisoformat(str(texto)).astimezone().strftime("%d/%m/%Y %H:%M")
    except ValueError:
        return str(texto)


def hora(texto) -> str:
    """Solo la hora si es de hoy; si no, el día y la hora."""
    from datetime import datetime

    if not texto:
        return ""
    try:
        local = datetime.fromisoformat(str(texto)).astimezone()
    except ValueError:
        return str(texto)
    return local.strftime("%H:%M") if local.date() == datetime.now().date() else local.strftime("%d/%m %H:%M")


def opcion(texto) -> str:
    return (texto or "").replace("_", " ").capitalize()


# --- Aplicación -------------------------------------------------------------------

# Pantallas que van juntas, como pestañas de una sola entrada del menú (repaso de noviembre, decidido por David el
# 24/11/2026). Cada pestaña conserva su dirección, su módulo, sus permisos y su ayuda: solo cambia cómo se llega a ella.
# grupo → [(etiqueta de la pestaña, endpoint, prefijos que la marcan)]. La entrada del menú lleva a la primera
# pestaña que puede ver quien mira y la barra de pestañas solo enseña las que puede abrir.
PESTANAS = {
    # P27: las ausencias, como pestaña de la agenda
    "agenda": [("Calendario", "agenda_pantalla", ("agenda_pantalla", "agenda_anotacion", "agenda_dia")),
               ("Hoja del día", "agenda_hoja", ("agenda_hoja",)),
               ("Ausencias y vacaciones", "agenda_ausencias", ("agenda_ausencia",))],
    # P27: los partes de horas y el registro de jornada, en una entrada
    "horas": [("Partes de horas", "horas_pantalla", ("horas_pantalla", "horas_registrar", "horas_borrar")),
              ("Registro de jornada", "horas_jornada", ("horas_jornada", "horas_fichar"))],
    "comercial": [("Oportunidades", "oportunidades_pantalla", ("oportunidades_pantalla", "oportunidad_")),
                  ("Aceptación de presupuestos", "panel_comercial", ("panel_comercial",)),
                  ("Pérdidas", "oportunidades_perdidas", ("oportunidades_perdidas",))],
    "movil": [("Cómo se hace", "movil_guia", ("movil_guia",)),
              ("Horas", "horas_movil", ("horas_movil",)),
              ("Visitas de obra", "encargos_visitas_movil", ("encargos_visitas_movil",))],
    "control": [("Encargos en curso", "encargos_pantalla", ("encargos_pantalla",)),
                ("Plazos y trámites", "encargos_plazos", ("encargos_plazos",))],
    "tareas": [("Tablero", "encargos_tareas_tablero", ("encargos_tarea",)),
               ("Plan de la semana", "encargos_semana", ("encargos_semana",))],
    # P27: lo de las obras, junto
    "obras": [("Diario de obra", "encargos_obras", ("encargos_obras", "encargos_diario", "encargos_libro")),
              ("Obras para el seguro de RC", "encargos_rc", ("encargos_rc",)),
              ("Fotos de obra", "fotos_pantalla", ("fotos",))],
    "tesoreria": [("Cobros pendientes", "contabilidad_cobros", ("contabilidad_cobros",)),
                  ("Remesas de cobro", "contabilidad_remesas", ("contabilidad_remesas",)),
                  ("Pagos pendientes", "contabilidad_pagos", ("contabilidad_pagos",)),
                  ("Previsión de tesorería", "contabilidad_prevision", ("contabilidad_prevision",))],
    # P23: lo expedido por CerenGEST, junto a las facturas del año
    "facturas": [("Facturas del año", "contabilidad_facturas", ("contabilidad_facturas",)),
                 ("Registro de facturación", "contabilidad_facturas_registro", ("contabilidad_facturas_registro",))],
    # P27: el cierre del ejercicio, con los libros
    "asesor": [("Libro diario", "contabilidad_diario", ("contabilidad_diario", "asiento")),
               ("Mayor, sumas y saldos", "contabilidad_libros", ("contabilidad_libros",)),
               ("Cierre del ejercicio", "contabilidad_cierre", ("contabilidad_cierre",))],
    "equipo": [("Este equipo", "este_equipo", ("este_equipo",)),
               ("Copias y claves", "copias_pantalla", ("copia", "exportar", "clave_de")),
               ("Sincronización", "sincronizacion_pantalla", ("sincronizacion",))],
    "usuarios": [("Usuarios y permisos", "usuarios_pantalla", ("usuario",)),
                 ("Actividad (historial)", "actividad", ("actividad",))],
    "personal": [("Personal", "personal_pantalla", ("personal_pantalla", "personal_ficha", "personal_nomina")),
                 ("Tablas de nóminas", "personal_tablas", ("personal_tablas",))],
}


def _prefijos(grupo: str) -> tuple:
    return tuple(p for _, _, prefijos in PESTANAS[grupo] for p in prefijos)


# Menú lateral por áreas: (área, [(etiqueta, endpoint o None si aún no existe, prefijos que la marcan, nota)]).
# El área activa se deduce de la pantalla en la que se está; solo se ven sus opciones. Una opción con pestañas
# (`PESTANAS`) lleva como endpoint el de su primera pestaña y como prefijos los de todas.
# P27 (David, 26/11/2026): el menú agrupa las pantallas como las usa el estudio. Cambiar de sitio una pantalla no
# cambia su dirección, su módulo ni sus permisos: solo por dónde se llega.
AREAS = [
    ("Gestión", [
        ("Inicio", "inicio", ("inicio",), ""),
        ("Agenda", "agenda_pantalla", ("agenda",) + _prefijos("agenda"), ""),
        ("Expedientes", "expedientes", ("expediente", "pem_", "proforma", "documento", "entregas"), ""),
        ("Presupuestos", "presupuestos", ("presupuesto",), ""),
        ("Clientes y proveedores", "terceros", ("tercero",), ""),
        ("Horas", "horas_pantalla", ("horas",) + _prefijos("horas"), ""),
        ("Personal y nóminas", "personal_pantalla", ("personal",) + _prefijos("personal"), ""),
        ("Ayuda", "ayuda_gestion", ("ayuda_gestion",), ""),
    ]),
    # P9 (David): el seguimiento es de todos los encargos, no solo de las obras: bloque propio.
    ("Encargos", [
        ("Control de encargos", "encargos_pantalla", ("encargos",) + _prefijos("control"), ""),
        ("Tareas", "encargos_tareas_tablero", _prefijos("tareas"), ""),
        # Repaso de noviembre: junto a las tareas (cuándo acabaría cada encargo con la gente que hay)
        ("Planificación", "planificacion_pantalla", ("planificacion",), ""),
        ("Obras", "encargos_obras", _prefijos("obras"), ""),
        ("Ayuda", "ayuda_encargos", ("ayuda_encargos",), ""),
    ]),
    # P27: lo que entra de fuera (el móvil, el correo, los chats, el banco, las facturas y lo que prepara Claude), para
    # revisarlo y apuntarlo o archivarlo.
    ("Importación de datos", [
        ("Desde el móvil", "movil_guia", _prefijos("movil"), ""),
        ("Correos", "correos_pantalla", ("correo",), ""),
        ("Chats de WhatsApp", "whatsapp_pantalla", ("whatsapp",), ""),
        ("Extractos del banco", "bancos_pantalla", ("bancos",), ""),
        ("Facturas y tickets recibidos", "recibidos", ("recibido",), ""),
        ("Propuestas de Claude", "claude_propuestas", ("claude_propuesta",), ""),
        ("Ayuda", "ayuda_importacion", ("ayuda_importacion",), ""),
    ]),
    ("Contabilidad", [
        ("Operaciones", "contabilidad", ("contabilidad",), ""),
        ("Movimientos", "contabilidad_movimientos", ("contabilidad_movimientos",), ""),
        ("IVA por tipos y libros", "contabilidad_iva", ("contabilidad_iva",), ""),
        ("Bienes y amortizaciones", "contabilidad_bienes", ("contabilidad_bienes",), ""),
        ("Libros para el asesor", "contabilidad_diario", _prefijos("asesor"), ""),
        ("Facturas emitidas", "contabilidad_facturas", _prefijos("facturas"), ""),
        ("Cobros, pagos y tesorería", "contabilidad_cobros", _prefijos("tesoreria"), ""),
        ("Operaciones internacionales", "internacional", ("internacional",), ""),
        ("Presupuesto anual", "contabilidad_presupuesto", ("contabilidad_presupuesto",), ""),
        # P18: información de gestión (módulo honorarios); no genera asientos
        ("Producción del mes", "contabilidad_produccion", ("contabilidad_produccion",), ""),
        ("Modelos de impuestos", "modelos_pantalla", ("modelo",), ""),
        # P15: solo en la entidad de una persona física (en la comunidad cuelga de cada socio del plan de cuentas)
        ("Gastos de la vivienda", "titular_vivienda", ("titular_vivienda",), ""),
        ("Ayuda", "ayuda_contabilidad", ("ayuda_contabilidad",), ""),
    ]),
    # P12: cómo va el estudio. El módulo `paneles` da la pantalla; cada bloque exige además el módulo de sus datos.
    # P27: también lo que solo se mira (el resumen de la contabilidad, lo comercial y el currículum), cada pantalla con
    # su módulo de siempre.
    ("Paneles", [
        ("Panel del estudio", "panel_estudio", ("panel_estudio",), ""),
        ("Resumen de la contabilidad", "contabilidad_resumen", ("contabilidad_resumen",), ""),
        ("Rentabilidad", "panel_rentabilidad", ("panel_rentabilidad",), ""),
        ("Comercial", "oportunidades_pantalla", ("oportunidad",) + _prefijos("comercial"), ""),
        ("Currículum de proyectos", "curriculum_pantalla", ("curriculum",), ""),
        ("Preguntar a los datos", "panel_preguntar", ("panel_preguntar",), ""),
        ("Informes en archivo", "panel_informes", ("panel_informes",), ""),
        ("Ayuda", "ayuda_paneles", ("ayuda_paneles",), ""),
    ]),
    # P15: solo en la entidad de una persona física que lleve su economía personal
    ("Economía personal", [
        ("Panel anual", "economia_panel", ("economia_panel",), ""),
        # P25: solo en una pareja o familia
        ("Reparto entre los miembros", "economia_reparto", ("economia_reparto",), ""),
        # P25: viajes, reformas e inversiones (módulo «proyectos», que pide la economía; no en la comunidad)
        ("Proyectos", "proyectos_pantalla", ("proyecto",), ""),
        ("Inversiones", "economia_inversiones", ("economia_inversion",), ""),
        # P25: solo en la entidad de una persona (lo mismo que Modelos de impuestos → Resumen para la renta)
        ("Resumen para la renta", "economia_renta", ("economia_renta",), ""),
        ("Movimientos personales", "economia_movimientos", ("economia_movimientos",), ""),
        ("Presupuesto", "economia_presupuesto", ("economia_presupuesto",), ""),
        ("Categorías", "economia_categorias", ("economia_categorias",), ""),
        ("Ayuda", "ayuda_economia", ("ayuda_economia",), ""),
    ]),
    ("Configuración", [
        ("Datos del estudio", "estudio", ("estudio", "categorias", "procedencias"), ""),
        # P24: qué módulos usa esta entidad
        ("Módulos de la entidad", "estudio_modulos", ("estudio_modulos",), ""),
        ("Calculadora y tarifas anuales", "calculadora_config", ("calculadora",), ""),
        # P7: la vivienda de los socios no es de CEREN; se llega desde cada socio del plan de cuentas (hasta P15)
        ("Plan de cuentas", "contabilidad_bolsas", ("contabilidad_bolsas", "vivienda"), ""),
        # P15: solo en la entidad de una persona física
        ("Opciones de la persona", "titular_opciones", ("titular",), ""),
        # P25: en la entidad de una persona y en una pareja o familia (en la comunidad, en Modelos de impuestos)
        ("Vínculos con otras entidades", "vinculos_pantalla", ("vinculos",), ""),
        ("Personas del estudio", "personas_estudio", ("personas", "tecnico", "equipo"), ""),
        ("Costes de obras", "costes_obras", ("costes_obras",), ""),
        # P27: compara las horas presupuestadas con las apuntadas, para ajustar la calculadora
        ("Calibración", "calibracion_pantalla", ("calibracion",), ""),
        ("Este equipo, copias y sincronización", "este_equipo", _prefijos("equipo"), ""),
        ("Tareas del año", "tareas_anio_pantalla", ("tareas_anio",), ""),
        ("Usuarios y permisos", "usuarios_pantalla", _prefijos("usuarios"), ""),
        # P24: cualquier usuario puede quitarla de su equipo; eliminarla para todos, solo un socio
        ("Quitar o eliminar la entidad", "quitar_entidad_pantalla", ("quitar_entidad", "eliminar_entidad"), ""),
        ("Protección de datos", "proteccion_datos", ("proteccion_datos",), ""),
        ("Ayuda", "ayuda_configuracion", ("ayuda_configuracion",), ""),
    ]),
]

# endpoint de la primera pestaña de un grupo → grupo (para el menú)
_GRUPO_DE_ENTRADA = {pestanas[0][1]: grupo for grupo, pestanas in PESTANAS.items()}


def grupo_de(endpoint: str | None) -> str | None:
    """El grupo de pestañas de la pantalla en la que se está (por el prefijo más largo), o None."""
    endpoint = endpoint or ""
    mejor, largo = None, 0
    for grupo, pestanas in PESTANAS.items():
        for _, _, prefijos in pestanas:
            for p in prefijos:
                if endpoint.startswith(p) and len(p) > largo:
                    mejor, largo = grupo, len(p)
    return mejor


def pestana_activa(grupo: str, endpoint: str | None) -> str | None:
    endpoint = endpoint or ""
    activa, largo = None, 0
    for _, ep, prefijos in PESTANAS[grupo]:
        for p in prefijos:
            if endpoint.startswith(p) and len(p) > largo:
                activa, largo = ep, len(p)
    return activa


def opciones_para_ayuda() -> list:
    """AREAS con cada grupo de pestañas abierto: una línea de ayuda por pestaña («Comercial › Pérdidas»)."""
    salida = []
    for area, opciones in AREAS:
        lista = []
        for etiqueta, ep, prefijos, nota in opciones:
            grupo = _GRUPO_DE_ENTRADA.get(ep)
            if grupo:
                lista += [(f"{etiqueta} › {e}", ep_p, pre, nota) for e, ep_p, pre in PESTANAS[grupo]]
            else:
                lista.append((etiqueta, ep, prefijos, nota))
        salida.append((area, lista))
    return salida


def area_de(endpoint: str | None) -> str:
    endpoint = endpoint or ""
    mejor, largo = AREAS[0][0], 0
    for area, opciones in AREAS:
        for _, _, prefijos, _ in opciones:
            for p in prefijos:
                if endpoint.startswith(p) and len(p) > largo:
                    mejor, largo = area, len(p)
    return mejor


def opcion_activa(endpoint: str | None) -> str | None:
    endpoint = endpoint or ""
    activa, largo = None, 0
    for _, opciones in AREAS:
        for etiqueta, _, prefijos, _ in opciones:
            for p in prefijos:
                if endpoint.startswith(p) and len(p) > largo:
                    activa, largo = etiqueta, len(p)
    return activa


def menu_para(niveles: dict[str, int], con=None) -> list:
    """AREAS con solo las opciones que el usuario puede ver (nivel ≥ 1); sin las áreas que se quedan vacías.
    Con `con`, tampoco salen las pantallas que no existen en esta entidad (P15: las de una persona física; P24: las
    de un módulo que la entidad no usa)."""
    from .permisos import existe, libre, modulo_de

    def puede_ver(ep):
        return (ep is None or libre(ep) or niveles.get(modulo_de(ep) or "", 0) >= 1) and (
            con is None or existe(con, ep))

    menu = []
    for area, opciones in AREAS:
        visibles = []
        for o in opciones:
            grupo = _GRUPO_DE_ENTRADA.get(o[1])
            if grupo:                       # con pestañas: lleva a la primera que puede ver; sin ninguna, no sale
                primera = next((x[1] for x in PESTANAS[grupo] if puede_ver(x[1])), None)
                if primera:
                    visibles.append((o[0], primera, o[2], o[3]))
            elif puede_ver(o[1]):
                visibles.append(o)
        # La ayuda de un área (P16) no cuenta: sin ninguna otra pantalla suya, el área no sale. P24: «Quitar o
        # eliminar la entidad» tampoco (cualquiera la tiene; quien no ve Configuración llega desde «Mi contraseña»).
        if any(o[1] and not o[1].startswith(("ayuda_", "quitar_entidad_")) for o in visibles):
            menu.append((area, visibles))
    return menu


def crear_app(con, recuperacion_nueva: str | None = None, *, clave: bytes | None = None,
              carpeta_copias: Path | None = None, carpeta_exportaciones: Path | None = None,
              carpeta_plantillas: Path | None = None, carpeta_documentos: Path | None = None,
              carpeta_recibidos: Path | None = None, exigir_sesion: bool = True,
              carpeta_copias2: Path | None = None, puerta=None, con_lanzador: bool = False,
              sincronizador=None, carpeta_sincronizacion: Path | None = None, enviador_google=None,
              carpeta_personal: Path | None = None) -> Flask:
    from .. import persona
    from ..demo import ID_DEMO
    from . import permisos, seguridad, sesion

    if not exigir_sesion and entidad.info(con).id != ID_DEMO:
        raise ValueError("Solo la demo se puede abrir sin sesión (exigir_sesion=False).")
    from .. import bd
    from .. import usuarios as us

    us.asegurar_primero(con)     # una entidad sin usuarios crea el primero (socio)
    app = Flask(__name__)
    puerta = sesion.instalar(app, exigir_sesion, con, puerta)
    seguridad.instalar_cabeceras(app)
    seguridad.instalar_limite_de_subida(app)
    app.config["CARPETA_RECIBIDOS"] = carpeta_recibidos
    app.config["CARPETA_EXPORTACIONES"] = carpeta_exportaciones
    app.config["CARPETA_PERSONAL"] = carpeta_personal
    app.config["CARPETA_EXPEDIENTES"] = carpeta_documentos
    token = puerta.token
    estado = {"recuperacion": recuperacion_nueva}
    app.config["CON_LANZADOR"] = con_lanzador

    app.jinja_env.filters.update(euros=euros, importe=importe, numero=numero, fecha=fecha, opcion=opcion, momento=momento,
                                 hora=hora)
    def endpoint_apuntar() -> str:
        """P24/P25: dónde se apunta lo de casa (un gasto personal, una inversión…): por Contabilidad o, si la entidad
        no la usa o quien mira no tiene permiso, por la economía personal."""
        from .. import bd

        return "contabilidad_operacion" if persona.puede_contabilidad(con, bd.usuario_actual.get()) else "economia_apuntar"

    app.jinja_env.globals.update(
        endpoint_apuntar=endpoint_apuntar,
        ETIQUETAS_ESTADO=ETIQUETAS_ESTADO, ETIQUETAS_PAPEL=ETIQUETAS_PAPEL,
        CATEGORIAS=lambda todas=False: cat.lista(con, todas=todas),
        ETIQUETAS_FASE=ETIQUETAS_FASE, ETIQUETAS_BLOQUE=ETIQUETAS_BLOQUE,
        PERFILES=us.PERFILES, MODULOS=us.MODULOS, NIVELES=us.NIVELES, ALCANCES=us.ALCANCES,
        ETIQUETAS_OP_HISTORIAL=historial.ETIQUETAS_OP,
        CENTROS_DIR3=_centros_dir3(), ESTADOS_FACTURAE=_estados_facturae(),
    )

    @app.teardown_request
    def soltar_usuario(_error=None):
        # El usuario de una petición no se queda puesto para lo que venga después (otra petición, una prueba).
        bd.usuario_actual.set(None)

    @app.before_request
    def proteger():
        # Solo peticiones dirigidas a este equipo (evita «DNS rebinding»).
        host = (request.host or "").split(":")[0]
        if host not in ("127.0.0.1", "localhost"):
            abort(403)
        fuera = app.config["COMPROBAR_SESION"]()
        if fuera is not None:
            return fuera
        # Permisos por módulo (cerrado por defecto). Una ruta que no existe sigue su camino (404).
        usuario = bd.usuario_actual.get()
        # P24: con la clave de recuperación de una entidad recién creada sin guardar, no se sigue hasta confirmarlo.
        if (estado.get("recuperacion") and usuario and us.es_socio(con, usuario) and request.method == "GET"
                and entidad.info(con).id != ID_DEMO and request.endpoint not in (
                    "clave_de_recuperacion", "static", "ayuda_configuracion")):
            return redirect(url_for("clave_de_recuperacion"))
        # P15: las pantallas de una persona física no existen en la comunidad; P24: ni las de un módulo que la
        # entidad no usa (para todos los usuarios, antes de mirar los permisos de cada uno).
        if request.endpoint and not permisos.existe(con, request.endpoint):
            abort(404)
        if request.endpoint and not permisos.permitido(con, usuario, request.endpoint, request.method):
            abort(403)
        # Alcance por expediente: lo no asignado no existe para quien solo ve lo suyo.
        if usuario and request.endpoint and not permisos.libre(request.endpoint):
            visibles = us.expedientes_visibles(con, usuario)
            if visibles is not None:
                if any(e not in visibles for e in permisos.expedientes_citados(con, request)):
                    abort(404)
                if permisos.modulo_de(request.endpoint) == "horas" and permisos.horas_ajenas(con, usuario, request):
                    abort(404)
        if request.method == "POST":
            # Un formulario de otra página (aunque sea del mismo equipo) no puede enviar aquí.
            if not seguridad.origen_valido():
                abort(403)
            # La reentrada lleva su propia clave en una cabecera; la API de la extensión no tiene POST. La entrada
            # del puente de Claude (P22) tampoco lleva `_token`: la protege la clave de este equipo.
            if (request.path != "/entrar/nuevo" and not request.path.startswith("/api/claude/")
                    and request.form.get("_token") != token):
                abort(403)

    @app.errorhandler(Exception)
    def error_inesperado(exc):
        # Los errores HTTP (403, 404…) siguen su camino; el resto se anota y se enseña sin detalles internos.
        if isinstance(exc, HTTPException):
            return exc
        if con.in_transaction:
            con.rollback()
        hora = registro.anotar_error(request.method, request.path, exc)
        return render_template("error.html", hora=hora), 500

    @app.context_processor
    def comunes():
        usuario = bd.usuario_actual.get()
        niveles = us.permisos(con, usuario) if usuario else {m: 0 for m in us.MODULOS}
        modulo = permisos.modulo_de(request.endpoint)
        return {"token": token, "info": entidad.info(con), "usuario": us.obtener(con, usuario) if usuario else None,
                "con_lanzador": app.config["CON_LANZADOR"], "es_demo": entidad.info(con).id == ID_DEMO,
                "menu": menu_para(niveles, con), "niveles": niveles,
                "es_persona": persona.es_persona(con), "es_socio": us.es_socio(con, usuario),
                "puede": lambda m, nivel=2: niveles.get(m, 0) >= nivel,
                "puede_editar": modulo is None or niveles.get(modulo, 0) >= 2, "seccion": request.endpoint or "", "AREAS": AREAS,
                "area_activa": area_de(request.endpoint), "opcion_activa": opcion_activa(request.endpoint),
                "TIPOS_IDENTIFICADOR": nifmod.TIPOS_IDENTIFICADOR,
                # Lo escrito en un formulario que ha fallado (para no perderlo) y la casilla que hay que corregir
                "previo": g.get("previo") or {}, "campo_error": g.get("campo_error"),
                # Punto de la cabecera (P6): cómo va la sincronización de este equipo (None: sin vincular)
                "sync_estado": sync.estado(con) if usuario else None,
                # Repaso de noviembre: las pestañas de la entrada del menú en la que se está (si tiene más de una)
                "pestanas": pestanas_actuales(usuario)}

    def pestanas_actuales(usuario) -> list:
        grupo = grupo_de(request.endpoint)
        if not grupo or not usuario:
            return []
        activa = pestana_activa(grupo, request.endpoint)
        lista = [(etiqueta, ep, ep == activa) for etiqueta, ep, _ in PESTANAS[grupo]
                 if permisos.permitido(con, usuario, ep, "GET") and permisos.existe(con, ep)]
        return lista if len(lista) > 1 else []

    @app.after_request
    def formularios_solo_consulta(respuesta):
        usuario = bd.usuario_actual.get()
        if (not usuario or respuesta.direct_passthrough or respuesta.status_code != 200
                or not respuesta.mimetype == "text/html"):
            return respuesta
        adaptador = app.url_map.bind("127.0.0.1")

        def resolver(ruta):
            try:
                return adaptador.match(ruta, method="POST")[0]
            except HTTPException:
                return None

        cuerpo = respuesta.get_data(as_text=True)
        nuevo = permisos.desactivar_formularios(
            cuerpo, request.path, resolver, lambda ep: ep is None or permisos.permitido(con, usuario, ep, "POST"))
        if nuevo != cuerpo:
            respuesta.set_data(nuevo)
        return respuesta

    def volver(destino: str | None = None):
        if destino:
            return redirect(destino)
        # Solo se vuelve a la página anterior si es de esta misma aplicación.
        return redirect(request.referrer if seguridad.mismo_origen(request.referrer) else url_for("inicio"))

    def ejecutar(funcion, *args, ok: str | None = None, **kwargs):
        """Ejecuta una acción y muestra el error de negocio en pantalla si lo hay."""
        try:
            resultado = funcion(*args, **kwargs)
        except (DatoInvalido, ValueError) as exc:
            flash(str(exc), "error")
            g.campo_error = getattr(exc, "campo", None)
            if g.campo_error:
                flash(g.campo_error, "campo")     # la casilla que hay que corregir (ver formularios.js)
            return None, False
        if ok:
            flash(ok, "ok")
        return resultado, True

    def form(*campos, vacio_none=True) -> dict:
        datos = {}
        for c in campos:
            v = request.form.get(c, "").strip()
            datos[c] = (None if vacio_none and v == "" else v)
        return datos

    # --- Clave de recuperación de una entidad recién creada ---
    @app.get("/clave-de-recuperacion")
    def clave_de_recuperacion():
        return render_template("clave_recuperacion.html", recuperacion=estado.get("recuperacion"))

    @app.post("/clave-de-recuperacion")
    def clave_de_recuperacion_guardada():
        estado.pop("recuperacion", None)
        flash("La clave de recuperación ya no se puede volver a ver en este programa.", "ok")
        return redirect(url_for("inicio"))

    # --- Inicio ---
    @app.get("/")
    def inicio():
        # Solo lo de los módulos permitidos (un colaborador no ve saldos de bancos ni cobros pendientes).
        usuario = bd.usuario_actual.get()
        puede = us.permisos(con, usuario)
        filtro, params = us.filtro_expedientes(con, usuario)
        resumen = {}
        recientes = []
        if puede["expedientes"]:
            por_estado = dict(con.execute("SELECT estado, count(*) FROM expedientes e WHERE 1 = 1" + filtro
                                          + " GROUP BY estado", params).fetchall())
            resumen.update(expedientes=sum(por_estado.values()), por_estado=por_estado)
            recientes = con.execute(
                """SELECT e.*, t.nombre AS cliente FROM expedientes e LEFT JOIN terceros t ON t.id = e.cliente_id
                   WHERE 1 = 1""" + filtro + " ORDER BY e.creado DESC LIMIT 5", params).fetchall()
        if puede["clientes"]:
            resumen["clientes"] = con.execute("SELECT count(*) FROM terceros WHERE es_cliente = 1 AND baja = 0"
                                              ).fetchone()[0]
        if puede["honorarios"] or puede["contabilidad"]:
            from .. import seguimiento as _seg    # P9: «Toca facturar el hito X» al hacer su paso

            resumen["hitos_paso"] = _seg.hitos_por_facturar(con, filtro.replace("e.id", "h.expediente_id"), params)
        if puede["honorarios"]:
            visibles = us.expedientes_visibles(con, usuario)
            resumen["sin_respuesta"] = len([p for p in presupuestos_mod.pendientes_respuesta(con, 15)
                                            if visibles is None or p["expediente_id"] in visibles])
        if puede["contabilidad"]:
            resumen.update(
                bancos=cont.saldo(con, "572"), pendiente_cobro=cont.saldo(con, "430"),
                facturas_faltan=len(recurrentes.faltan(con)),
                recibidos_pendientes=con.execute("SELECT count(*) FROM documentos_recibidos"
                                                 " WHERE estado = 'pendiente'").fetchone()[0])
            from .. import cobros    # P10: lo vencido de los clientes

            vencidas = [p for p in cobros.pendientes_con_vencimiento(con) if p["dias"] > 0]
            resumen.update(vencidas=len(vencidas), vencido=sum(p["pendiente"] for p in vencidas))
            from .. import tesoreria    # P11: saldo previsto, impuestos cercanos y pagos vencidos

            resumen["avisos_tesoreria"] = tesoreria.avisos(con)
            from .. import facturas_expedidas    # P23: números repetidos, base que va por detrás, cambios rechazados

            resumen["avisos_expedidas"] = facturas_expedidas.avisos(con)
        socio = us.es_socio(con, usuario)
        return render_template("inicio.html", resumen=resumen, recientes=recientes,
                               recuperacion=bool(estado.get("recuperacion")) and socio,
                               avisos_copias=copias.avisos(con, carpeta_copias, carpeta_copias2) if socio else [],
                               avisos_salud=salud.avisos(con) if socio else [],
                               aviso_tareas=tareas_anuales.aviso(con) if socio else None,
                               modulos_por_revisar=socio and modulos.por_revisar(con),
                               sin_marcar_prueba=socio and entidad.de_prueba(con) is None
                               and entidad.info(con).id != ID_DEMO,
                               sync_cruzados=len(sync_recepcion.avisos(con, clase="cruzado")) if socio else 0,
                               sync_repetidos=len(sync_codigos.repetidos(con)) if socio else 0)

    from .. import modulos
    from ..cobros import historial as cobros_historial

    # --- Terceros ---
    @app.get("/terceros")
    def terceros():
        q = request.args.get("q", "").strip()
        # P7: por defecto, los clientes activos del año; al buscar, todos
        tipo = request.args.get("tipo", "todos" if q else "activos")
        try:
            anio = int(request.args.get("anio") or date.today().year)
        except ValueError:
            abort(404)
        activos = {t["id"] for t in ter.clientes_activos(con, anio)}
        prov_activos = {t["id"] for t in ter.proveedores_activos(con, anio)}
        sql = "SELECT * FROM terceros WHERE baja = 0"
        params: list = []
        if q:
            sql += " AND (nombre LIKE ? OR codigo LIKE ? OR nif LIKE ?)"
            params += [f"%{q}%"] * 3
        if tipo in ("clientes", "activos"):
            sql += " AND es_cliente = 1"
        elif tipo == "proveedores":
            sql += " AND es_proveedor = 1"
        filas = con.execute(sql + " ORDER BY nombre COLLATE NOCASE", params).fetchall()
        if tipo == "activos":
            filas = [t for t in filas if t["id"] in activos]
        elif tipo == "posibles":            # P19: posibles clientes, aún sin expediente
            from .. import clientes_comercial

            ids_posibles = {t["id"] for t in clientes_comercial.posibles(con)}
            filas = [t for t in filas if t["id"] in ids_posibles]
        return render_template("terceros.html", terceros=filas, q=q, tipo=tipo, anio=anio,
                               activos_clientes=activos, activos_proveedores=prov_activos)

    @app.get("/terceros/buscar")
    def terceros_buscar():
        return jsonify(ter.buscar(con, request.args.get("q", ""), tipo=request.args.get("tipo", "")))

    @app.post("/terceros/alta-rapida")
    def tercero_alta_rapida():
        try:
            return jsonify(ter.alta_rapida(con, request.form.get("nombre", ""), request.form.get("tipo", "")))
        except DatoInvalido as exc:
            return jsonify({"error": str(exc)}), 400

    _CAMPOS_TERCERO_FORM = ("codigo", "nombre", "nif", "tipo_identificador", "pais", "direccion", "cp", "municipio",
                            "provincia", "telefono", "email", "notas", "dias_pago")

    def _rellenar_con_lo_escrito():
        """Tras un error, la pantalla se vuelve a pintar con lo escrito en vez de redirigir y perderlo."""
        g.previo = {k: v for k, v in request.form.items() if k != "_token"}

    @app.post("/terceros/nuevo")
    def tercero_nuevo():
        datos = form(*_CAMPOS_TERCERO_FORM)
        datos = {k: v for k, v in datos.items() if v is not None}
        datos.setdefault("pais", "ES")
        datos["es_cliente"] = 1 if request.form.get("es_cliente") else 0
        datos["es_proveedor"] = 1 if request.form.get("es_proveedor") else 0
        datos["exige_pedido"] = 1 if request.form.get("exige_pedido") else 0
        if request.form.get("posible_cliente"):     # P19: aún sin encargo; pasa a cliente con su primer expediente
            datos.update(posible_cliente=1, es_cliente=0)
        id_t, ok = ejecutar(ter.crear_tercero, con, ok="Tercero dado de alta.", **datos)
        if ok:
            if request.form.get("pedir_consentimiento"):    # P19: borrador en Outlook; si falla, el alta ya está hecha
                from .. import comunicaciones

                ejecutar(comunicaciones.pedir, con, id_t, list(comunicaciones.CLASES_PEDIBLES), bd.usuario_actual.get(),
                         ok="Petición de consentimiento preparada en un borrador de Outlook: revísala y envíala tú.")
            return redirect(url_for("tercero", id_tercero=id_t))
        _rellenar_con_lo_escrito()
        return terceros()

    @app.post("/terceros/<id_tercero>/domiciliacion")
    def tercero_domiciliacion(id_tercero):
        from .. import remesas

        ejecutar(remesas.cambiar_domiciliacion, con, id_tercero, request.form.get("iban"),
                 request.form.get("mandato_ref"), request.form.get("mandato_fecha"), ok="Domiciliación guardada.")
        return volver()

    @app.post("/terceros/<id_tercero>/administracion")
    def tercero_administracion(id_tercero):
        from .. import facturae

        ejecutar(facturae.cambiar_administracion, con, id_tercero, bool(request.form.get("es_administracion")),
                 {campo: request.form.get(campo) for _, campo, _, _ in facturae.CENTROS},
                 ok="Datos de administración pública guardados.")
        return volver()

    @app.post("/terceros/<id_tercero>/iban")
    def tercero_iban(id_tercero):
        from .. import remesas

        ejecutar(remesas.cambiar_iban, con, id_tercero, request.form.get("iban"), ok="IBAN guardado.")
        return volver()

    @app.route("/terceros/<id_tercero>", methods=["GET", "POST"])
    def tercero(id_tercero):
        fila = con.execute("SELECT * FROM terceros WHERE id = ?", (id_tercero,)).fetchone() or abort(404)
        if request.method == "POST":
            datos = form(*_CAMPOS_TERCERO_FORM)
            datos["pais"] = datos["pais"] or "ES"
            datos["es_cliente"] = 1 if request.form.get("es_cliente") else 0
            datos["es_proveedor"] = 1 if request.form.get("es_proveedor") else 0
            datos["exige_pedido"] = 1 if request.form.get("exige_pedido") else 0
            datos["posible_cliente"] = 1 if request.form.get("posible_cliente") else 0
            _, ok = ejecutar(ter.modificar_tercero, con, id_tercero, ok="Cambios guardados.", **datos)
            if ok:
                return volver()
            fila = {**dict(fila), **{k: v or "" for k, v in datos.items()}, "nombre_guardado": fila["nombre"]}
        usuario = bd.usuario_actual.get()
        niveles = us.permisos(con, usuario) if usuario else {}
        sql_alcance, params_alcance = us.filtro_expedientes(con, usuario)
        expedientes_t = con.execute(
            """SELECT DISTINCT e.* FROM expedientes e
               LEFT JOIN expediente_personas p ON p.expediente_id = e.id
               WHERE (e.cliente_id = ? OR p.tercero_id = ?)""" + sql_alcance + " ORDER BY e.codigo DESC",
            (id_tercero, id_tercero, *params_alcance),
        ).fetchall() if niveles.get("expedientes", 0) >= 1 else []
        ids_e = [e["id"] for e in expedientes_t]
        marcas = ", ".join("?" for _ in ids_e) or "NULL"
        # P4: lo del cliente a la vista, cada bloque solo con su permiso
        presupuestos_t = con.execute(
            f"""SELECT p.*, e.codigo FROM presupuestos p JOIN expedientes e ON e.id = p.expediente_id
                WHERE p.expediente_id IN ({marcas}) ORDER BY p.fecha DESC, e.codigo DESC""", ids_e
        ).fetchall() if niveles.get("honorarios", 0) >= 1 else []
        proformas_t = con.execute(
            f"""SELECT pf.*, e.codigo FROM proformas pf JOIN expedientes e ON e.id = pf.expediente_id
                WHERE pf.expediente_id IN ({marcas}) ORDER BY pf.fecha DESC""", ids_e
        ).fetchall() if niveles.get("honorarios", 0) >= 1 else []
        facturas_t, gastos_t = [], []
        if niveles.get("contabilidad", 0) >= 1:
            from .. import operaciones as op

            for f in con.execute("""SELECT o.*, e.codigo AS expediente FROM operaciones o
                                    LEFT JOIN expedientes e ON e.id = o.expediente_id
                                    WHERE o.tercero_id = ? AND o.estado = 'activa' AND o.tipo = 'factura_emitida'
                                    ORDER BY o.fecha DESC""", (id_tercero,)):
                facturas_t.append((f, op.pendiente_de(con, f) if f["pendiente"] else 0))
            for f in con.execute(f"""SELECT o.* FROM operaciones o WHERE o.tercero_id = ? AND o.estado = 'activa'
                                     AND o.tipo IN ({', '.join('?' for _ in op.TIPOS_A_PAGAR)})
                                     ORDER BY o.fecha DESC LIMIT 50""", (id_tercero, *op.TIPOS_A_PAGAR)):
                gastos_t.append((f, op.pendiente_de(con, f) if f["pendiente"] else 0))
        saldo_cliente = con.execute(
            "SELECT COALESCE(SUM(debe_cent - haber_cent), 0) FROM apuntes WHERE cuenta = '430' AND tercero_id = ?",
            (id_tercero,),
        ).fetchone()[0] if niveles.get("contabilidad", 0) >= 1 else None
        from .. import agenda as _agenda
        from .. import clientes_comercial      # P19: estado comercial y acciones comerciales (estas, con la agenda)

        return render_template("tercero.html", t=fila, expedientes=expedientes_t, saldo_cliente=saldo_cliente,
                               estado_comercial=clientes_comercial.estado(con, id_tercero),
                               ESTADOS_COMERCIALES=clientes_comercial.ESTADOS,
                               CLASES_AGENDA_NOMBRE=lambda clase: _agenda.CLASES[clase][0],
                               acciones=clientes_comercial.acciones(con, id_tercero, usuario)
                               if niveles.get("agenda", 0) >= 1 else None,
                               presupuestos_t=presupuestos_t, proformas_t=proformas_t, facturas_t=facturas_t,
                               gastos_t=gastos_t, cambios=historial.de_fila(con, "terceros", id_tercero),
                               reclamaciones=cobros_historial(con, id_tercero)
                               if niveles.get("contabilidad", 0) >= 1 else [])

    # --- Técnicos ---
    @app.post("/tecnicos/nuevo")
    def tecnico_nuevo():
        datos = {k: v for k, v in form("nombre", "nif", "titulacion", "colegio", "num_colegiado").items() if v}
        datos["interno"] = 1 if request.form.get("interno") else 0
        ejecutar(ter.crear_tecnico, con, ok="Técnico añadido al catálogo.", **datos)
        return volver()

    # --- Expedientes ---
    @app.get("/expedientes")
    def expedientes():
        q = request.args.get("q", "").strip()
        filtro = request.args.get("estado", "")
        filtro_cat = request.args.get("categoria", "")
        sql = """SELECT e.*, t.nombre AS cliente, k.nombre AS categoria_nombre FROM expedientes e
                 LEFT JOIN terceros t ON t.id = e.cliente_id
                 LEFT JOIN categorias_encargo k ON k.codigo = e.categoria WHERE 1 = 1"""
        sql_alcance, params = us.filtro_expedientes(con, bd.usuario_actual.get())
        sql += sql_alcance
        if q:
            sql += " AND (e.codigo LIKE ? OR e.titulo LIKE ? OR t.nombre LIKE ?)"
            params += [f"%{q}%"] * 3
        if filtro:
            sql += " AND e.estado = ?"
            params.append(filtro)
        if filtro_cat:
            sql += " AND e.categoria = ?"
            params.append(filtro_cat)
        filas = con.execute(sql + " ORDER BY e.codigo DESC", params).fetchall()
        previo = g.get("previo") or {}
        cliente_previo = previo.get("cliente_id") and con.execute(
            "SELECT nombre FROM terceros WHERE id = ?", (previo["cliente_id"],)).fetchone()
        return render_template("expedientes.html", expedientes=filas, q=q, filtro=filtro, filtro_cat=filtro_cat,
                               categorias=cat.lista(con), todas_categorias=cat.lista(con, todas=True),
                               codigo_sugerido=exp.siguiente_codigo(con),
                               cliente_previo=cliente_previo[0] if cliente_previo else "")

    @app.post("/expedientes/nuevo")
    def expediente_nuevo():
        d = form("codigo", "titulo", "categoria", "tipo_encargo", "cliente_id", "procedencia", "importe")
        datos = {k: d[k] for k in ("categoria", "tipo_encargo", "cliente_id", "procedencia") if d[k]}
        if d["importe"]:
            importe, ok = ejecutar(cont.a_centimos, d["importe"])
            if not ok:
                _rellenar_con_lo_escrito()
                g.campo_error = "importe"
                return expedientes()
            datos["importe_cent"] = importe
        nuevo = request.form.get("cliente_nuevo") == "1"
        cliente = form("nuevo_nombre", "nuevo_nif", "nuevo_tipo_identificador", "nuevo_pais", "nuevo_telefono",
                       "nuevo_email", "nuevo_direccion", "nuevo_cp", "nuevo_municipio", "nuevo_provincia")

        def crear():
            from .. import procedencias as proc

            with transaccion(con):
                procedencia = proc.resolver(con, d["procedencia"], request.form.get("procedencia_otra"))
                if procedencia:
                    datos["procedencia"] = procedencia
                else:
                    datos.pop("procedencia", None)
                id_cliente = datos.get("cliente_id")
                if nuevo:
                    id_cliente = ter.crear_cliente_si_no_existe(
                        con, **{k.removeprefix("nuevo_"): v for k, v in cliente.items() if v})
                    datos["cliente_id"] = id_cliente
                id_exp = exp.crear_expediente(con, d["codigo"] or "", d["titulo"] or "", **datos)
                if id_cliente:
                    con.execute("UPDATE terceros SET es_cliente = 1 WHERE id = ? AND es_cliente = 0", (id_cliente,))
                    exp.asignar_persona(con, id_exp, id_cliente, "promotor")
                return id_exp

        id_e, ok = ejecutar(crear, ok="Expediente creado" + (" con su cliente nuevo." if nuevo else "."))
        if ok:
            return redirect(url_for("expediente", id_expediente=id_e))
        _rellenar_con_lo_escrito()
        if nuevo and g.campo_error:
            g.campo_error = {"codigo": "codigo"}.get(g.campo_error, "nuevo_" + g.campo_error)
        return expedientes()

    from .. import procedencias as _proc

    app.jinja_env.globals["PROCEDENCIAS"] = lambda todas=False: _proc.lista(con, todas)
    from .. import limites as _limites

    def _limite(clave: str, anio: int | None = None) -> str:
        """Un límite fiscal del año (por defecto, el actual) como se escribe (importes sin céntimos si son ceros)."""
        valor = getattr(_limites.del_anio(anio) if anio else _limites.vigentes(), clave)
        return _limites.euros(valor) if clave.endswith("_cent") else _limites.pct(valor)

    app.jinja_env.globals["LIMITE"] = _limite
    from .. import lugares as _lugares

    app.jinja_env.globals["LUGARES"] = _lugares

    BLOQUES_EXPEDIENTE = {"datos": "Datos", "seguimiento": "Seguimiento", "presupuestos": "Presupuestos y facturación",
                          "planificacion": "Planificación"}

    def _bloques_permitidos():
        """Pestañas del expediente que el usuario puede ver (P3B): Datos siempre (con el módulo de expedientes)."""
        permitidos = ["datos"]
        usuario = bd.usuario_actual.get()
        niveles = us.permisos(con, usuario) if usuario else {}
        if niveles.get("obra", 0) >= 1:
            permitidos.append("seguimiento")
        if niveles.get("honorarios", 0) >= 1 or niveles.get("contabilidad", 0) >= 1:
            permitidos.append("presupuestos")
        if niveles.get("horas", 0) >= 1:
            permitidos.append("planificacion")
        return permitidos

    @app.get("/expedientes/<id_expediente>")
    def expediente(id_expediente):
        from .. import ficha as ficha_mod

        e = con.execute(
            """SELECT e.*, t.nombre AS cliente, k.nombre AS categoria_nombre, pe.nombre AS responsable
               FROM expedientes e LEFT JOIN terceros t ON t.id = e.cliente_id
               LEFT JOIN categorias_encargo k ON k.codigo = e.categoria
               LEFT JOIN personas_equipo pe ON pe.id = e.responsable_id WHERE e.id = ?""", (id_expediente,)
        ).fetchone() or abort(404)
        permitidos = _bloques_permitidos()
        bloque = request.args.get("bloque") if request.args.get("bloque") in permitidos else "datos"
        usuario = bd.usuario_actual.get()
        socio = us.es_socio(con, usuario)
        visibles = ficha_mod.bloques_visibles(con, e["categoria"])
        bloques: dict[str, list] = {}
        for c in con.execute("SELECT * FROM campos_ficha WHERE activo = 1 ORDER BY bloque, orden"):
            if c["bloque"] in visibles:
                bloques.setdefault(c["bloque"], []).append(c)
        contexto = dict(
            e=e, bloque=bloque, bloques_permitidos=permitidos, BLOQUES_EXPEDIENTE=BLOQUES_EXPEDIENTE,
            casillas=ficha_mod.casillas(con, e["categoria"]), hoy=date.today().isoformat(),
            horas_exp=horas_mod.de_expediente(con, id_expediente),
            documentos=con.execute("SELECT * FROM documentos WHERE expediente_id = ? ORDER BY generado DESC LIMIT 30",
                                   (id_expediente,)).fetchall(),
            versiones_ficha=ficha_mod.versiones(con, id_expediente),
            cambios=historial.de_expediente(con, id_expediente),
            facturado=con.execute(
                "SELECT COALESCE(SUM(haber_cent - debe_cent), 0) FROM apuntes WHERE expediente_id = ?"
                " AND cuenta LIKE '705%'", (id_expediente,)).fetchone()[0],
            cobrado=con.execute(
                "SELECT COALESCE(SUM(haber_cent - debe_cent), 0) FROM apuntes WHERE expediente_id = ?"
                " AND cuenta LIKE '430%'", (id_expediente,)).fetchone()[0],
        )
        if bloque == "datos":
            id_version = request.args.get("version")
            vista = ficha_mod.version(con, id_version) if id_version else None
            if vista is not None and vista["expediente_id"] != id_expediente:
                vista = None
            contexto.update(
                bloques=bloques, valores=ficha_mod.vigentes(con, id_expediente),
                datos_plantilla=exp.ficha(con, id_expediente), todos_tecnicos=ter.tecnicos_activos(con),
                personas=con.execute(
                    """SELECT p.papel, t.* FROM expediente_personas p JOIN terceros t ON t.id = p.tercero_id
                       WHERE p.expediente_id = ? ORDER BY p.papel, p.orden""", (id_expediente,)).fetchall(),
                tecnicos_e=con.execute(
                    """SELECT et.papel, t.* FROM expediente_tecnicos et JOIN tecnicos t ON t.id = et.tecnico_id
                       WHERE et.expediente_id = ? ORDER BY et.papel""", (id_expediente,)).fetchall(),
                version_vista=vista, diferencias=ficha_mod.diferencias(con, vista["id"]) if vista else [],
                # P6 · B3: lo que ve quien no tiene clientes (en un equipo limitado no hay terceros ni técnicos)
                contactos_e=con.execute("SELECT * FROM expediente_contactos WHERE expediente_id = ? ORDER BY orden",
                                        (id_expediente,)).fetchall(),
            )
            from .. import notas as notas_mod
            from .. import superficies as sup_mod

            contexto["notas_e"] = notas_mod.lista(con, id_expediente)
            filas_sup = sup_mod.filas(con, id_expediente)
            totales: dict = {}
            for f in filas_sup:
                totales[f.clase] = totales.get(f.clase, 0) + f.m2
            contexto.update(
                superficies_e=filas_sup, tipologias_sup=sup_mod.tipologias(con, todas=True), totales_clase=totales,
                construida=sup_mod.superficie_construida(filas_sup),
                superficies_revisar=con.execute("SELECT 1 FROM expediente_superficies WHERE expediente_id = ?"
                                                " AND revisar = 1", (id_expediente,)).fetchone() is not None,
            )
        elif bloque == "presupuestos":
            contexto.update(
                datos_plantilla=exp.ficha(con, id_expediente),
                presupuestos=con.execute(
                    "SELECT p.*, d.archivo AS doc_archivo FROM presupuestos p LEFT JOIN documentos d"
                    " ON d.id = p.documento_enviado_id WHERE p.expediente_id = ? ORDER BY p.version DESC",
                    (id_expediente,)).fetchall(),
                proformas=proformas_mod.de_expediente(con, id_expediente),
                hitos=con.execute(
                    "SELECT * FROM hitos_facturacion WHERE expediente_id = ? AND estado <> 'anulado' ORDER BY orden",
                    (id_expediente,)).fetchall(),
                apuntes=con.execute(
                    """SELECT a.fecha, a.concepto, ap.cuenta, c.nombre AS nombre_cuenta, ap.debe_cent, ap.haber_cent
                       FROM apuntes ap JOIN asientos a ON a.id = ap.asiento_id JOIN cuentas c ON c.codigo = ap.cuenta
                       WHERE ap.expediente_id = ? ORDER BY a.fecha""", (id_expediente,)).fetchall(),
            )
        else:
            from .. import carga_trabajo as ct
            from .. import planificacion as pl

            # Quien solo ve lo asignado, en horas, solo se ve a sí mismo.
            solo_suyo = us.solo_asignados(con, usuario)
            propia = permisos.persona_propia(con, usuario) if solo_suyo else None
            plan = ct.plan(con, date.today())
            contexto.update(
                equipo=[p for p in horas_mod.equipo(con) if not solo_suyo or p["id"] == propia],
                partes_exp=[p for p in horas_mod.partes(con, expediente_id=id_expediente, limite=20)
                            if not solo_suyo or p["persona_id"] == propia],
                encargos_e=[x for x in plan.encargos if x.exp_id == id_expediente],
                columnas=pl.columnas(plan, "semanas"), horas_en=pl.horas_en,
                gente=personas_mod.del_estudio(con),
                quien_ve=us.con_acceso_a(con, id_expediente) if socio else [],
                para_asignar=[u for u in us.lista(con, activos=True) if u["alcance"] == "asignados"
                              and not con.execute("SELECT 1 FROM usuario_expedientes WHERE usuario_id = ?"
                                                  " AND expediente_id = ?", (u["id"], id_expediente)).fetchone()]
                if socio else [],
            )
        return render_template("expediente.html", **contexto)

    @app.post("/expedientes/<id_expediente>/ficha")
    def expediente_ficha(id_expediente):
        campos = con.execute("SELECT * FROM campos_ficha WHERE activo = 1").fetchall()
        errores = 0
        for c in campos:
            nombre = f"campo:{c['campo']}"
            if nombre not in request.form:
                continue
            _, ok = ejecutar(exp.fijar_dato, con, id_expediente, c["campo"], request.form[nombre])
            errores += not ok
        if not errores:
            flash("Ficha guardada.", "ok")
        return volver()

    @app.get("/lugares/municipios")
    def lugares_municipios():
        from .. import lugares

        return jsonify(lugares.municipios(request.args.get("provincia")))

    @app.get("/buscar")
    def buscar():
        from .. import buscador

        q = request.args.get("q", "").strip()
        grupos = buscador.buscar(con, q, bd.usuario_actual.get()) if q else None
        return render_template("buscar.html", q=q, grupos=grupos,
                               total=sum(len(v) for v in grupos.values()) if grupos else 0)

    # --- Traer del Catastro (P4) ---
    app.config.setdefault("CATASTRO_PEDIR", None)       # las pruebas lo sustituyen por una respuesta guardada

    @app.post("/expedientes/<id_expediente>/catastro")
    def expediente_catastro(id_expediente):
        from .. import catastro
        from .. import ficha as ficha_mod

        e = con.execute("SELECT * FROM expedientes WHERE id = ?", (id_expediente,)).fetchone() or abort(404)
        propuesta, ok = ejecutar(catastro.consultar, request.form.get("rc", ""), app.config["CATASTRO_PEDIR"])
        if not ok:
            return volver()
        actuales = ficha_mod.vigentes(con, id_expediente)
        etiquetas = {f["campo"]: f["etiqueta"] for f in con.execute("SELECT campo, etiqueta FROM campos_ficha")}
        return render_template("catastro.html", e=e, p=propuesta, actuales=actuales, etiquetas=etiquetas,
                               volver_a=request.referrer or url_for("expediente", id_expediente=id_expediente))

    @app.post("/expedientes/<id_expediente>/catastro/aceptar")
    def expediente_catastro_aceptar(id_expediente):
        from .. import catastro

        def aceptar():
            with transaccion(con):
                exp.fijar_dato(con, id_expediente, "emplazamiento.ref_catastral",
                               catastro.normalizar(request.form.get("rc", "")))
                for campo in request.form.getlist("aceptar"):
                    if campo.startswith("emplazamiento."):
                        exp.fijar_dato(con, id_expediente, campo, request.form.get(f"valor:{campo}", ""))

        ejecutar(aceptar, ok="Datos del Catastro guardados en la ficha.")
        return redirect(url_for("expediente", id_expediente=id_expediente, bloque="datos"))

    @app.post("/expedientes/<id_expediente>/procedencia")
    def expediente_procedencia(id_expediente):
        from .. import procedencias as proc

        ejecutar(proc.cambiar_de_expediente, con, id_expediente, request.form.get("procedencia"),
                 request.form.get("procedencia_otra"), ok="Procedencia cambiada.")
        return volver()

    @app.post("/procedencias")
    def procedencias_guardar():
        from .. import procedencias as proc

        if nombre := request.form.get("nueva", "").strip():
            ejecutar(proc.crear, con, nombre, ok=f"Procedencia «{nombre}» añadida.")
        else:
            def guardar():
                for p in proc.lista(con, todas=True):
                    nuevo = request.form.get(f"proc_nombre:{p['codigo']}")
                    if nuevo is not None:
                        proc.cambiar(con, p["codigo"], nombre=nuevo,
                                     activa=bool(request.form.get(f"proc_activa:{p['codigo']}")))
            ejecutar(guardar, ok="Procedencias guardadas.")
        return volver()

    @app.post("/expedientes/<id_expediente>/ficha/version")
    def expediente_ficha_version(id_expediente):
        from .. import ficha as ficha_mod

        ejecutar(ficha_mod.guardar_version, con, id_expediente, request.form.get("motivo", ""),
                 ok="Versión de la ficha guardada.")
        return volver()

    @app.post("/expedientes/<id_expediente>/estado")
    def expediente_estado(id_expediente):
        ejecutar(exp.cambiar_estado, con, id_expediente, request.form.get("estado", ""), ok="Estado cambiado.")
        return volver()

    @app.post("/expedientes/<id_expediente>/categoria")
    def expediente_categoria(id_expediente):
        ejecutar(exp.cambiar_categoria, con, id_expediente, request.form.get("categoria", ""), ok="Categoría cambiada.")
        return volver()

    @app.post("/categorias")
    def categorias_guardar():
        if nombre := request.form.get("nueva", "").strip():
            ejecutar(cat.crear, con, nombre, ok=f"Categoría «{nombre}» añadida.")
        else:
            def guardar():
                for k in cat.lista(con, todas=True):
                    nuevo = request.form.get(f"nombre:{k['codigo']}")
                    if nuevo is not None:
                        cat.cambiar(con, k["codigo"], nombre=nuevo, activa=bool(request.form.get(f"activa:{k['codigo']}")),
                                    casillas={c: bool(request.form.get(f"{c}:{k['codigo']}"))
                                              for c in ("promotor", "obra", "urbanismo")})
            ejecutar(guardar, ok="Categorías guardadas.")
        return volver()

    @app.post("/expedientes/<id_expediente>/persona")
    def expediente_persona(id_expediente):
        if request.form.get("quitar"):
            ejecutar(exp.quitar_persona, con, id_expediente, request.form["tercero_id"], request.form["papel"])
        else:
            ejecutar(exp.asignar_persona, con, id_expediente, request.form.get("tercero_id", ""),
                     request.form.get("papel", "promotor"), ok="Persona añadida.")
        return volver()

    @app.post("/expedientes/<id_expediente>/tecnico")
    def expediente_tecnico(id_expediente):
        if request.form.get("quitar"):
            ejecutar(exp.quitar_tecnico, con, id_expediente, request.form["tecnico_id"], request.form["papel"])
        else:
            ejecutar(exp.asignar_tecnico, con, id_expediente, request.form.get("tecnico_id", ""),
                     request.form.get("papel", ""), ok="Técnico asignado.")
        return volver()

    @app.get("/contabilidad/operaciones/<id_op>/historial")
    def contabilidad_operacion_historial(id_op):
        op = con.execute("SELECT * FROM operaciones WHERE id = ?", (id_op,)).fetchone() or abort(404)
        return render_template("operacion_historial.html", op=op, cambios=historial.de_fila(con, "operaciones", id_op))

    @app.get("/actividad")
    def actividad():
        """Configuración → Actividad: todos los cambios, con filtros (solo socios)."""
        f = {k: request.args.get(k, "").strip() or None for k in ("usuario", "desde", "hasta", "tabla")}
        return render_template("actividad.html", filtro=f, cambios=historial.actividad(con, **f),
                               usuarios=us.lista(con), tablas=historial.tablas_con_cambios(con))

    # --- Usuarios y permisos (solo socios) ---
    @app.get("/usuarios")
    def usuarios_pantalla():
        activos = us.lista(con, activos=True)
        sin_contrasena = [u for u in activos if not u["contrasena"]]
        return render_template("usuarios.html", usuarios=us.lista(con), sin_contrasena=sin_contrasena,
                               recordado=us.usuario_recordado(con),
                               personas=horas_mod.equipo(con, solo_activos=False))

    @app.post("/usuarios/nuevo")
    def usuario_nuevo():
        f = form("usuario", "nombre", "perfil", "email", "persona_id")

        def crear():
            with transaccion(con):
                nuevo = us.crear(con, f["usuario"] or "", f["nombre"] or "", f["perfil"] or "empleado",
                                 email=f["email"], quien=bd.usuario_actual.get())
                if f["persona_id"]:
                    us.ligar_persona(con, nuevo, f["persona_id"], quien=bd.usuario_actual.get())
                return nuevo   # P24: la contraseña la elige la persona al entrar (nadie conoce la de otro)

        nuevo, ok = ejecutar(crear, ok="Usuario dado de alta. Revisa sus permisos.")
        if ok:
            return redirect(url_for("usuario_ficha", id_usuario=nuevo))
        _rellenar_con_lo_escrito()
        return usuarios_pantalla()

    @app.get("/usuarios/<id_usuario>")
    def usuario_ficha(id_usuario):
        u = us.obtener(con, id_usuario) or abort(404)
        guardados = dict(con.execute("SELECT modulo, nivel FROM usuario_permisos WHERE usuario_id = ?",
                                     (id_usuario,)).fetchall())
        niveles = ({m: 2 for m in us.MODULOS} if u["perfil"] == "socio"
                   else {m: int(guardados.get(m, 0)) for m in us.MODULOS})
        sql_ya = "SELECT expediente_id FROM usuario_expedientes WHERE usuario_id = ?"
        return render_template(
            "usuario.html", u=u, niveles=niveles, asignados=us.asignados(con, id_usuario),
            sin_asignar=con.execute(f"SELECT id, codigo, titulo FROM expedientes WHERE id NOT IN ({sql_ya})"
                                    " AND estado <> 'archivado' ORDER BY codigo DESC", (id_usuario,)).fetchall(),
            persona=us.persona_de(con, id_usuario), personas=horas_mod.equipo(con, solo_activos=False),
            sin_expediente=us.MODULOS_SIN_EXPEDIENTE, recordado=us.usuario_recordado(con) == id_usuario,
            es_yo=id_usuario == bd.usuario_actual.get(), invitaciones=sync_invitaciones.de_usuario(con, id_usuario))

    @app.post("/usuarios/<id_usuario>")
    def usuario_guardar(id_usuario):
        u = us.obtener(con, id_usuario) or abort(404)
        f = form("nombre", "email", "perfil", "alcance", "persona_id", vacio_none=False)
        quien = bd.usuario_actual.get()

        def guardar():
            with transaccion(con):
                if f["perfil"] and f["perfil"] != u["perfil"]:
                    us.cambiar(con, id_usuario, quien=quien, nombre=f["nombre"], email=f["email"],
                               perfil=f["perfil"])
                    flash(f"Perfil cambiado: se le han puesto los permisos de «{us.PERFILES[f['perfil']]}».", "ok")
                else:
                    niveles = {}
                    for m in us.MODULOS:
                        try:
                            niveles[m] = int(request.form.get(f"nivel:{m}", 0))
                        except ValueError:
                            raise DatoInvalido("Nivel no válido.") from None
                    us.cambiar(con, id_usuario, quien=quien, nombre=f["nombre"], email=f["email"],
                               alcance=f["alcance"] or None, niveles=niveles)
                us.ligar_persona(con, id_usuario, f["persona_id"] or None, quien=quien)

        ejecutar(guardar, ok="Cambios guardados.")
        return volver()

    @app.post("/usuarios/<id_usuario>/contrasena")
    def usuario_contrasena(id_usuario):
        """P24: nadie conoce la contraseña de otro. Un socio quita la de otro (la pondrá él al entrar desde su
        equipo) o le pone una nueva con la clave de recuperación de la entidad. La propia, en «Mi contraseña»."""
        us.obtener(con, id_usuario) or abort(404)
        if id_usuario == bd.usuario_actual.get():
            return redirect(url_for("mi_contrasena"))
        nueva = request.form.get("contrasena", "")
        if request.form.get("quitar"):
            ejecutar(us.fijar_contrasena, con, id_usuario, None,
                     ok="Contraseña quitada: pondrá una nueva al entrar desde su equipo.")
        elif not entidad.es_su_recuperacion(con, request.form.get("recuperacion", "")):
            flash("Esa no es la clave de recuperación de esta entidad.", "error")
        elif nueva != request.form.get("repetida", ""):
            flash("Las dos contraseñas no coinciden.", "error")
        else:
            ejecutar(us.fijar_contrasena, con, id_usuario, nueva, ok="Contraseña cambiada.")
        return volver()

    @app.post("/usuarios/<id_usuario>/activo")
    def usuario_activo(id_usuario):
        us.obtener(con, id_usuario) or abort(404)
        if request.form.get("activar"):
            ejecutar(us.activar, con, id_usuario, quien=bd.usuario_actual.get(), ok="Usuario activado.")
        else:
            ejecutar(us.desactivar, con, id_usuario, quien=bd.usuario_actual.get(),
                     ok="Usuario desactivado: ya no puede entrar, y lo que hizo conserva su nombre.")
        return volver()

    @app.post("/usuarios/<id_usuario>/expediente")
    def usuario_expediente(id_usuario):
        id_e, quien = request.form.get("expediente_asignar", ""), bd.usuario_actual.get()
        if request.form.get("quitar"):
            ejecutar(us.quitar_expediente, con, id_usuario, id_e, quien=quien, ok="Expediente quitado.")
        else:
            ejecutar(us.asignar_expediente, con, id_usuario, id_e, quien=quien, ok="Expediente asignado.")
        return volver()

    @app.post("/usuarios/sesion-recordada")
    def usuario_olvidar_sesion():
        ejecutar(us.olvidar_sesiones, con, ok="Este equipo ya no recuerda a nadie: se pedirá quién eres.")
        return volver()

    @app.route("/mi-contrasena", methods=["GET", "POST"])
    def mi_contrasena():
        """Cada usuario cambia su propia contraseña (pide la actual si tiene)."""
        yo = us.obtener(con, bd.usuario_actual.get() or "") or abort(403)
        if request.method == "POST":
            nueva = request.form.get("contrasena", "")
            if yo["contrasena"] and not us.comprobar_contrasena(con, yo["id"], request.form.get("actual", "")):
                flash("La contraseña actual no es correcta.", "error")
                g.campo_error = "actual"
            elif nueva != request.form.get("repetida", ""):
                flash("Las dos contraseñas no coinciden.", "error")
                g.campo_error = "repetida"
            else:
                _, ok = ejecutar(us.fijar_contrasena, con, yo["id"], nueva, ok="Contraseña cambiada.")
                if ok:
                    return redirect(url_for("inicio"))
        return render_template("mi_contrasena.html", yo=us.obtener(con, yo["id"]))

    @app.post("/expedientes/<id_expediente>/acceso")
    def expediente_acceso(id_expediente):
        """Dar o quitar el acceso a este expediente a quien solo ve sus asignados (solo socios)."""
        otro, quien = request.form.get("usuario", ""), bd.usuario_actual.get()
        if request.form.get("quitar"):
            ejecutar(us.quitar_expediente, con, otro, id_expediente, quien=quien, ok="Acceso quitado.")
        else:
            ejecutar(us.asignar_expediente, con, otro, id_expediente, quien=quien, ok="Acceso dado.")
        return volver()

    # --- Contabilidad ---
    @app.get("/contabilidad/diario")
    def contabilidad_diario():
        saldos = con.execute(
            """SELECT c.codigo, c.nombre, SUM(ap.debe_cent) AS debe, SUM(ap.haber_cent) AS haber
               FROM apuntes ap JOIN cuentas c ON c.codigo = ap.cuenta
               GROUP BY c.codigo ORDER BY c.codigo"""
        ).fetchall()
        asientos = con.execute(
            """SELECT a.*, (SELECT 1 FROM asientos x WHERE x.anula_a = a.id) AS anulado
               FROM asientos a ORDER BY a.fecha DESC, a.creado DESC LIMIT 100"""
        ).fetchall()
        lineas = {}
        for ap in con.execute(
            """SELECT ap.*, c.nombre AS nombre_cuenta FROM apuntes ap JOIN cuentas c ON c.codigo = ap.cuenta
               ORDER BY ap.linea"""
        ):
            lineas.setdefault(ap["asiento_id"], []).append(ap)
        cuentas = con.execute("SELECT * FROM cuentas WHERE activa = 1 ORDER BY codigo").fetchall()
        from .. import libros

        numeros = {}                         # P7: número de asiento correlativo por ejercicio
        for anio in {int(a["fecha"][:4]) for a in asientos}:
            numeros.update(libros.numeros_asiento(con, anio))
        return render_template("diario.html", saldos=saldos, asientos=asientos, lineas=lineas, cuentas=cuentas,
                               numeros=numeros)

    @app.post("/contabilidad/asiento")
    def asiento_nuevo():
        d = form("fecha", "concepto")

        def lineas_del_formulario():
            lineas = []
            for cuenta, debe, haber in zip(request.form.getlist("cuenta"), request.form.getlist("debe"),
                                           request.form.getlist("haber")):
                cuenta, debe, haber = cuenta.strip(), debe.strip(), haber.strip()
                if not (debe or haber):
                    continue
                if not cuenta:
                    raise DatoInvalido("Hay un importe sin cuenta.")
                if debe and haber:
                    raise DatoInvalido(f"La cuenta {cuenta} tiene importe en el debe y en el haber: usa dos líneas.")
                lineas.append(Linea(cuenta, debe_cent=cont.a_centimos(debe) if debe else 0,
                                    haber_cent=cont.a_centimos(haber) if haber else 0))
            if len(lineas) < 2:
                raise DatoInvalido("Un asiento necesita al menos dos líneas con importe.")
            return lineas

        lineas, ok = ejecutar(lineas_del_formulario)
        if ok:
            ejecutar(cont.registrar_asiento, con, d["fecha"] or "", d["concepto"] or "", lineas,
                     ok="Asiento registrado.")
        return volver()

    @app.post("/contabilidad/<id_asiento>/anular")
    def asiento_anular(id_asiento):
        ejecutar(cont.anular_asiento, con, id_asiento, request.form.get("fecha", ""),
                 request.form.get("motivo", "").strip() or "sin motivo", ok="Asiento anulado.")
        return volver()

    from . import fase2

    fase2.registrar(app, con, ejecutar, volver)
    fase2.registrar_horas(app, con, ejecutar, volver)
    fase2.registrar_pem(app, con, ejecutar, volver)
    fase2.registrar_costes_obras(app, con, ejecutar, volver)
    fase2.registrar_documentos(app, con, ejecutar, volver, carpeta_plantillas, carpeta_documentos)
    fase2.registrar_actividades(app, con, ejecutar, volver)
    from . import autopromocion_web

    autopromocion_web.registrar(app, con, ejecutar, volver, carpeta_plantillas, carpeta_documentos)
    from . import notas_web

    notas_web.registrar(app, con, ejecutar, volver, carpeta_documentos)
    from . import archivo_web

    archivo_web.registrar(app, con, ejecutar, volver, carpeta_documentos)
    from . import correos_web

    correos_web.registrar(app, con, ejecutar, volver, carpeta_documentos)
    from . import fotos_web

    fotos_web.registrar(app, con, ejecutar, volver, carpeta_documentos)
    from . import movil_web

    movil_web.registrar(app, con, ejecutar, volver, carpeta_documentos)
    from . import whatsapp_web

    whatsapp_web.registrar(app, con, ejecutar, volver, carpeta_documentos)
    from . import entregas_web

    entregas_web.registrar(app, con, ejecutar, volver, carpeta_documentos)
    from . import seguimiento_web

    seguimiento_web.registrar(app, con, ejecutar, volver)
    from . import tareas_equipo_web      # P18: tareas del estudio, tablero y plan de la semana

    tareas_equipo_web.registrar(app, con, ejecutar, volver)
    from . import ausencias_web          # P18: ausencias con visto bueno y saldo de vacaciones

    ausencias_web.registrar(app, con, ejecutar, volver)
    from . import produccion_web         # P18: producción del mes

    produccion_web.registrar(app, con, ejecutar, volver)
    from . import subcontratos_web       # P18: subcontratos y pedidos

    subcontratos_web.registrar(app, con, ejecutar, volver, carpeta_plantillas, carpeta_documentos)
    from . import oportunidades_web      # P19: oportunidades

    oportunidades_web.registrar(app, con, ejecutar, volver)
    from . import curriculum_web         # P19: currículum de proyectos

    curriculum_web.registrar(app, con, ejecutar, volver, carpeta_plantillas, carpeta_documentos)
    from . import comunicaciones_web     # P19: lista para boletines y petición de consentimiento

    comunicaciones_web.registrar(app, con, ejecutar, volver)
    from . import informe_cliente_web    # P19: informe de estado para el cliente

    informe_cliente_web.registrar(app, con, ejecutar, volver, carpeta_plantillas, carpeta_documentos)
    from . import preguntas_web          # P19: preguntar a los datos

    preguntas_web.registrar(app, con, ejecutar, volver)
    seguimiento_web.registrar_hitos_y_rc(app, con, ejecutar, volver)
    from . import obra_web

    obra_web.registrar(app, con, ejecutar, volver, carpeta_documentos, carpeta_plantillas)
    from . import impresos_web

    impresos_web.registrar(app, con, ejecutar, volver, carpeta_plantillas, carpeta_documentos)
    fase2.registrar_proformas(app, con, ejecutar, volver, carpeta_plantillas, carpeta_documentos)
    from . import presupuestos_web

    presupuestos_web.registrar(app, con, ejecutar, volver, carpeta_exportaciones)
    from . import superficies_web

    superficies_web.registrar(app, con, ejecutar, volver)
    from . import gestion_web

    gestion_web.registrar(app, con, ejecutar, volver)
    from . import personas_web

    personas_web.registrar(app, con, ejecutar, volver)
    from . import contabilidad_web
    from . import persona_web

    persona_web.registrar(app, con, ejecutar, volver)
    from . import economia_web

    economia_web.registrar(app, con, ejecutar, volver)
    from . import modulos_web            # P24: módulos de la entidad

    modulos_web.registrar(app, con, ejecutar, volver)
    from . import quitar_web             # P24: quitar de este equipo y eliminar para todos

    quitar_web.registrar(app, con, ejecutar, volver, clave=clave, carpeta_copias=carpeta_copias,
                         carpeta_exportaciones=carpeta_exportaciones)
    contabilidad_web.registrar(app, con, ejecutar, volver)
    from . import paneles_web

    paneles_web.registrar(app, con, ejecutar, volver, carpeta_exportaciones)

    from . import tareas_web

    tareas_web.registrar(app, con, ejecutar, volver)
    from . import ayuda_web

    ayuda_web.registrar(app, opciones_para_ayuda(), lambda ruta: permisos.existe(con, ruta))
    from . import recibidos_web

    recibidos_web.registrar(app, con, ejecutar, volver, carpeta_recibidos)
    from . import claude_web

    claude_web.registrar(app, con, ejecutar, volver, carpeta_documentos, carpeta_recibidos)

    from . import internacional_web

    internacional_web.registrar(app, con, ejecutar, volver)

    from . import bancos_web

    bancos_web.registrar(app, con, ejecutar, volver)

    from . import modelos_web

    modelos_web.registrar(app, con, ejecutar, volver)
    from . import imputaciones_web      # P15: imputación de la comunidad a sus socios

    imputaciones_web.registrar(app, con, ejecutar, volver)
    from . import vinculos_web          # P25: vínculos de una persona con varias entidades y de un grupo

    vinculos_web.registrar(app, con, ejecutar, volver)
    from . import proyectos_web         # P25: proyectos de una persona o de una pareja o familia

    proyectos_web.registrar(app, con, ejecutar, volver)

    from . import copias_web

    copias_web.registrar(app, con, ejecutar, volver, clave=clave, carpeta_copias=carpeta_copias,
                         carpeta_copias2=carpeta_copias2, carpeta_exportaciones=carpeta_exportaciones,
                         sincronizador=sincronizador)
    from . import agenda_web

    agenda_web.registrar(app, con, ejecutar, volver, carpeta_exportaciones, enviador_google)
    from . import personal_web

    personal_web.registrar(app, con, ejecutar, volver)
    from . import jornada_web

    jornada_web.registrar(app, con, ejecutar, volver)
    from . import accesos_web

    accesos_web.registrar(app, con, ejecutar, volver)
    from . import sincronizacion_web

    sincronizacion_web.registrar(app, con, ejecutar, volver, clave=clave, sincronizador=sincronizador,
                                 carpeta_sincronizacion=carpeta_sincronizacion)
    from . import expedicion_web         # P23: expedir facturas y el registro de facturación

    expedicion_web.registrar(app, con, ejecutar, volver, carpeta_plantillas=carpeta_plantillas, clave=clave,
                             sincronizador=sincronizador)
    return app
