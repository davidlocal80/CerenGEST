"""Ayuda dentro de la aplicación (P16): una página por área del menú, con lo imprescindible.

Qué hace cada pantalla (por su opción del menú) y qué no hace el programa. Son textos, sin datos: la ve cualquier
usuario con sesión. Una opción nueva del menú tiene que traer aquí su línea: lo comprueba
`test_cada_opcion_del_menu_tiene_su_ayuda`.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Area:
    slug: str                 # parte de la dirección y del nombre de la ruta: /ayuda/<slug>, «ayuda_<slug>»
    para_que: str
    no_hace: tuple[str, ...]  # lo propio del área, además de `NO_HACE`


# Lo que CerenGEST no hace en ningún sitio (decisiones de partida del proyecto).
NO_HACE = (
    "No expide facturas por su cuenta ni las manda a Hacienda. Una factura la expide una persona con permiso, desde "
    "la proforma y en pantalla; Claude no puede. No envía nada a la AEAT, no lleva código QR ni la leyenda "
    "VERI*FACTU y no firma. Una factura expedida no se cambia ni se borra: se corrige con una rectificativa o se "
    "anula, y su número no se vuelve a usar.",
    "No presenta impuestos. Prepara el borrador y el fichero de cada modelo; lo presentas tú en la sede de la AEAT y "
    "anotas aquí el justificante.",
    "No paga ni cobra, y no se conecta al banco. Prepara los archivos de transferencias y de recibos para que los "
    "subas a la banca electrónica, y lee los extractos que tú descargas.",
    "No envía nada por su cuenta. Los correos se abren como borrador en Outlook y nada sale del ordenador (lector "
    "con Claude, comprobación de un NIF-IVA, consulta al Catastro) si no lo pides en ese momento.",
    "No decide por ti. Lo automático (lectura de facturas, propuestas del banco, asientos, estimaciones, lo que "
    "prepara Claude) es siempre una propuesta que alguien revisa antes de guardarla.",
    "No borra la contabilidad. Lo que está mal se deshace con el asiento contrario; lo presentado y lo cerrado ya no "
    "se cambia.",
)

AREAS = {
    "Gestión": Area(
        "gestion",
        "El día a día del estudio: la agenda, los expedientes con su cliente, sus presupuestos y sus documentos, "
        "los clientes y proveedores con sus correos y chats, las horas de cada persona y el personal.",
        ("La calculadora propone los honorarios; el precio del presupuesto lo decides tú.",)),
    "Encargos": Area(
        "encargos",
        "El seguimiento de los trabajos encargados: qué toca hacer en cada uno, sus plazos y trámites y, en las "
        "obras, el diario, las fotos y las visitas.",
        ("No transcribe las notas de voz de las visitas: guarda el audio tal cual.",
         "No manda nada al seguro, al colegio ni al ayuntamiento: prepara las listas y los documentos.")),
    # P27: lo que entra de fuera, para revisarlo antes de apuntarlo o archivarlo
    "Importación de datos": Area(
        "importacion",
        "Lo que llega de fuera para meterlo en CerenGEST: lo que se deja desde el móvil, los correos y los chats de "
        "WhatsApp de los clientes y proveedores, los extractos del banco, las facturas y los tickets recibidos y lo "
        "que prepara Claude. Nada entra solo: cada cosa la revisa una persona y la apunta o la archiva.",
        ("No lee por su cuenta el correo ni los chats: se archiva lo que tú eliges, en el cliente o el proveedor y, "
         "si quieres, en uno de sus expedientes.",
         "No enseña los correos de direcciones desconocidas: solo los de clientes, proveedores y contactos de los "
         "expedientes, y los que les has enviado tú.",
         "No se conecta al banco: lee los extractos que tú descargas.")),
    "Contabilidad": Area(
        "contabilidad",
        "Las cuentas del estudio contadas en llano: eliges qué ha pasado (un gasto, un cobro, un impuesto…) y "
        "CerenGEST hace el asiento, lleva el IVA y prepara los modelos.",
        ("No sustituye a la asesoría: lo marcado «a confirmar con la asesoría» sigue pendiente de su respuesta.",)),
    "Paneles": Area(
        "paneles",
        "Cómo va el estudio de un vistazo: el dinero, el trabajo y la rentabilidad, con las cifras de las demás "
        "pantallas reunidas. Cada bloque exige, además, tener acceso al módulo del que salen sus datos.",
        ("No cambia nada: los paneles solo leen. Cada cifra se corrige en la pantalla de la que sale.",
         "No se configuran por usuario: todos ven los mismos bloques, cada uno los de sus módulos.")),
    "Economía personal": Area(
        "economia",
        "Solo en la entidad de una persona física: el dinero de casa, aparte de su actividad. En qué se gasta, lo "
        "que entra fuera de la actividad, el presupuesto y el ahorro del año.",
        ("No va a ningún modelo de impuestos: lo personal no toca los gastos ni los ingresos de la actividad.",
         "No decide el tratamiento en la renta de un ingreso personal: lo propone y lo eliges tú.")),
    "Configuración": Area(
        "configuracion",
        "Los datos del estudio, las tarifas del año, quién entra y a qué, y lo propio de este ordenador: carpetas, "
        "copias, claves y sincronización.",
        ("No guarda las claves en archivos: están en el almacén de credenciales de Windows de cada equipo.",
         "No sube las bases de datos a Dropbox: por Dropbox solo viajan los diarios de cambios, cifrados.",
         "No se descarga ni se actualiza solo: actualizar es instalar encima la versión nueva en cada equipo.")),
}

# Opción del menú (por el nombre de su ruta) → qué hace esa pantalla.
PANTALLAS = {
    # Gestión
    "inicio": "Lo primero que se ve al abrir: los avisos (copias, tareas del año, facturas vencidas, documentos por "
              "revisar…) y un resumen de lo pendiente. Cada aviso lleva a la pantalla donde se resuelve.",
    "agenda_pantalla": "Las fechas de todo el estudio en un calendario: entregas, visitas, hitos de facturación, "
                       "plazos, impuestos, cobros y pagos, vacaciones y festivos, más las reuniones y recordatorios "
                       "que anotes. Cada usuario ve solo lo de sus módulos y sus expedientes.",
    "agenda_hoja": "Un único archivo con la agenda de hoy y de la semana, lo atrasado, los plazos y los encargos en "
                   "curso, para abrirlo en el móvil también sin conexión. Es una copia del momento en que se hace.",
    "claude_propuestas": "Lo que Claude ha preparado cuando se lo has pedido con tus palabras (una visita de obra, unas "
                         "horas, una nota, una proforma, una anotación de agenda). Nada está apuntado hasta que lo "
                         "revisas y lo confirmas aquí; también puedes corregirlo o descartarlo.",
    "expedientes": "Cada encargo es un expediente: su ficha, su cliente, sus presupuestos, sus documentos y su "
                   "seguimiento, por bloques. Quien tiene acceso limitado solo ve los expedientes que tiene asignados.",
    "correos_pantalla": "Los mensajes recientes de Outlook de los clientes, proveedores y contactos de los "
                        "expedientes, y los que les has enviado; los de direcciones desconocidas no salen (una línea "
                        "dice cuántos). Se archivan con sus adjuntos en el cliente o el proveedor y, si eliges uno, "
                        "en la carpeta de su expediente. No envía ni borra nada en Outlook.",
    "whatsapp_pantalla": "Para archivar un chat exportado desde el móvil en el cliente o el proveedor y, si eliges "
                         "uno, en su expediente, con sus fotos. WhatsApp no deja leer los chats a otro programa: hay "
                         "que exportarlos.",
    "presupuestos": "Todos los presupuestos y su estado. Se hacen dentro del expediente con la calculadora de "
                    "honorarios; el presupuesto enviado conserva su cálculo y el documento que se mandó.",
    "oportunidades_pantalla": "Los expedientes en presupuesto como posibles encargos, por etapas (contacto, visita, "
                              "presupuesto enviado, en negociación): importe, probabilidad, importe ponderado y "
                              "próxima acción de la agenda. Avisa de las que no tienen próxima acción o llevan más de "
                              "30 días sin contacto.",
    "oportunidades_perdidas": "Los presupuestos que no salieron (expedientes rechazados), por motivo, por procedencia "
                              "y por tipo de encargo, con su importe. El motivo se anota al rechazar el presupuesto.",
    "curriculum_pantalla": "Los proyectos marcados «para el currículum» en su expediente: se filtran (uso, años, "
                           "superficie, PEM, provincia, tipo de cliente), se ordenan y se eligen, y sale un Word (y "
                           "PDF) con una ficha por proyecto y sus fotos o un listado en tabla. El nombre de un cliente "
                           "particular solo sale con su consentimiento; si no, «Promotor privado».",
    "terceros": "Clientes, proveedores y demás personas y empresas; avisa si el NIF está mal escrito. Una misma ficha puede "
                "ser cliente y proveedor. Su ficha enseña sus correos y chats archivados.",
    "horas_pantalla": "Las horas trabajadas: una línea por persona, día y expediente o actividad de gestión. De "
                      "ellas salen la calibración y la planificación.",
    "horas_jornada": "El registro de jornada de los empleados: se ficha con «Entrar» y «Salir». No se borra nada; "
                     "las correcciones las hace un socio y dejan la versión anterior y el motivo.",
    "horas_movil": "Recoge las horas que cada persona apunta en un archivo de texto desde el móvil. Se revisa cada "
                   "línea y no se apunta nada hasta que lo confirmas.",
    "calibracion_pantalla": "Compara, en los expedientes terminados, las horas presupuestadas con las apuntadas. "
                            "Solo informa: las tareas de la calculadora se ajustan a mano.",
    "planificacion_pantalla": "Reparte las horas pendientes de cada encargo en la capacidad de su responsable y "
                              "dice cuándo acabaría cada uno. Es una previsión: no cambia ninguna fecha.",
    "movil_guia": "Los pasos para hacer desde el móvil lo que se puede: dejar fotos, tickets, horas y visitas en "
                  "las carpetas de Dropbox. CerenGEST los recoge en el PC y alguien los confirma.",
    # Encargos
    "encargos_pantalla": "Los expedientes en encargo con su próxima acción: paso pendiente, plazo más cercano, "
                         "trámite por revisar y última visita. Arriba, los que tienen algo vencido.",
    "encargos_plazos": "Los plazos pendientes y vencidos y los trámites abiertos de todos los encargos. También "
                       "salen en la agenda.",
    "agenda_ausencias": "El único sitio de las vacaciones y ausencias: apuntarlas o pedirlas (cada uno las suyas; los "
                        "socios, las de cualquiera), quitarlas, el visto bueno de un socio (si está encendido en Datos "
                        "del estudio), las del año con su estado y el saldo de vacaciones en días laborables, con los "
                        "días que le tocan a cada persona (los cambia un socio). Quien no es socio ve las suyas.",
    "encargos_tareas_tablero": "Lo que hay que hacer, en cuatro columnas (pendiente, en curso, en espera y hecha), "
                               "con filtros por persona y expediente. Se mueven con los botones de cada tarjeta o "
                               "arrastrándolas. Las tareas se anulan, no se borran. Las que tienen día salen en la "
                               "agenda.",
    "encargos_semana": "Una fila por persona y una columna por día, con las tareas de su día previsto y sus horas "
                       "frente a lo que puede ese día (sin festivos, ausencias ni lo que ya tiene en la agenda con "
                       "hora). Avisa de los días sobrecargados y de quien no tiene nada. Detalla la planificación por "
                       "encargos; no la cambia.",
    "encargos_obras": "Las obras con su diario: visitas, órdenes, incidencias, actas y certificaciones. Lo anotado "
                      "en el diario no se modifica: se corrige con otra anotación.",
    "encargos_rc": "Las obras que se declaran cada año al seguro de responsabilidad civil, con los datos que pide. "
                   "CerenGEST las propone; revísalas antes de enviarlas tú.",
    "fotos_pantalla": "Lleva las fotos de obra a la carpeta de su expediente, ordenadas por el día en que se "
                      "hicieron.",
    "encargos_visitas_movil": "Recoge las fotos y las notas de voz que se dejan desde el móvil y las guarda como "
                              "una visita en el diario de la obra que elijas.",
    # Contabilidad
    "contabilidad": "El sitio donde se apunta todo: eliges qué ha pasado (las operaciones habituales a la vista y "
                    "las demás en «Más operaciones»), rellenas el formulario y CerenGEST desglosa el IVA y las "
                    "retenciones y hace el asiento.",
    "contabilidad_movimientos": "Lo que entra y sale de cada banco, de la caja y de cada socio, como un extracto. "
                                "Desde aquí se deshace una operación mal apuntada.",
    "contabilidad_iva": "El IVA cobrado y pagado, separado como lo piden el 303 y el 390, y los libros registro "
                        "de facturas emitidas y recibidas.",
    "contabilidad_bienes": "Ordenadores, programas, muebles y demás bienes que duran varios años, y su "
                           "amortización de cada año. Se dan de alta solos al apuntar el gasto como inversión.",
    "contabilidad_cierre": "Cerrar un año: pasa el resultado a los socios según su participación. Todos los años "
                           "están en la misma base; un año cerrado se puede reabrir, dejando escrito por qué.",
    "contabilidad_diario": "Los asientos en partida doble que generan las operaciones, para la asesoría. No se "
                           "modifican ni se borran.",
    "contabilidad_libros": "El mayor de cada cuenta y el balance de sumas y saldos, para la asesoría. Se pueden "
                           "llevar a Excel.",
    "contabilidad_facturas": "Las facturas del año, lo cobrado de cada una y las proformas que faltan por "
                             "facturar. Desde el número que fije un socio, la factura se expide aquí desde su "
                             "proforma («Expedir»): CerenGEST pone el número y la fecha del día, la apunta y guarda "
                             "su documento. Las anteriores se expidieron en la aplicación de la AEAT y se apuntaron "
                             "a mano. Si el cliente es una administración que exige factura electrónica, se puede "
                             "pasar a formato Facturae (enlace «Facturae» de su fila): el archivo se firma con "
                             "AutoFirma y se sube a FACe a mano.",
    "contabilidad_facturas_registro": "Lo expedido por CerenGEST: la primera factura del programa (la fija un socio y "
                                      "no se cambia cuando ya hay alguna), la comprobación de la cadena de registros "
                                      "(si alguien ha tocado algo por fuera, lo dice), los números repetidos por dos "
                                      "equipos sin conexión, el libro registro en Excel y el interruptor de la "
                                      "extensión de Chrome.",
    "contabilidad_cobros": "Lo que deben los clientes, por antigüedad. Las reclamaciones se preparan como un "
                           "borrador de correo en Outlook: nunca se envían solas.",
    "recibidos": "La bandeja de facturas y tickets de proveedores: se suben o se dejan en la carpeta de entrada, "
                 "CerenGEST lee lo que puede (XML, QR, texto) y, al validar cada uno, se apunta su gasto.",
    "internacional": "Compras a proveedores de otros países: van aparte del gasto corriente, con sus casillas "
                     "en el 303 y el 390 y, las de la Unión Europea, en el modelo 349.",
    "bancos_pantalla": "Importa los extractos que descargas del banco y propone qué es cada movimiento. Tú "
                       "revisas, apuntas y concilias; lo apuntado así lo recuerda para la próxima vez.",
    "contabilidad_remesas": "Prepara el archivo de recibos domiciliados (SEPA) de las facturas de clientes con "
                            "mandato firmado, para subirlo tú a la banca electrónica.",
    "contabilidad_pagos": "Los gastos pendientes de pagar, con su vencimiento. Prepara el archivo de "
                          "transferencias (SEPA) para la banca electrónica; no paga nada.",
    "contabilidad_produccion": "El avance real de cada hito del estudio al final de cada mes, con una propuesta "
                               "sacada de las horas que nunca se guarda sola, y el informe de producido, facturado, "
                               "cobrado y coste de las horas, con la obra en curso y lo facturado por adelantado. "
                               "No apunta nada en la contabilidad.",
    "contabilidad_prevision": "El saldo previsto de los bancos en las próximas semanas y meses, con lo que se "
                              "espera cobrar y pagar y los impuestos que vienen. Solo informa.",
    "contabilidad_presupuesto": "Los ingresos y gastos previstos del año frente a lo real a hoy y la proyección "
                                "a final de año.",
    "titular_vivienda": "Solo en la entidad de una persona física: la parte de su casa en la que trabaja, repartida "
                        "entre la comunidad y su actividad propia, y los recibos de los que sale lo deducible.",
    "modelos_pantalla": "Los modelos de impuestos (303, 111, 349, 390, 190, 184, 347) preparados con la "
                        "contabilidad: borrador, autorización y fichero para la sede de la AEAT. Lo presentas tú.",
    # Paneles
    "contabilidad_resumen": "Las cuentas de un vistazo: lo que hay en cada bolsa (bancos, clientes, Hacienda, socios), "
                            "el resultado y el balance, el IVA de cada trimestre, lo pendiente de cobrar y de pagar, "
                            "los cobros esperados de los encargos y los últimos movimientos. Solo lee: se apunta en "
                            "Contabilidad → Operaciones.",
    "panel_estudio": "Tesorería, cobros pendientes, carga de trabajo, IVA, resultado del año, socios, presupuestos "
                     "y obras, cada bloque con su gráfico y su tabla. Cada uno lleva a la pantalla de la que sale.",
    "panel_rentabilidad": "Lo facturado de cada expediente frente a lo que ha costado: horas apuntadas por el coste "
                          "hora de cada persona y gastos del expediente. Agrupada por tipo de encargo, cliente y "
                          "procedencia. Pide además acceso a contabilidad y a horas.",
    "panel_preguntar": "Una pregunta en llano sobre los datos del estudio. A Claude solo le llega la pregunta y la "
                       "descripción de lo que se puede consultar (sin ningún dato); la consulta que propone se "
                       "comprueba (solo lectura, solo tus módulos, tope de filas) y se hace aquí. Con el mismo aviso "
                       "y tope de gasto que el lector con Claude. Cada pregunta queda anotada.",
    "panel_comercial":"Cuántos presupuestos se aceptan: por años, por procedencia y por tipo de encargo, con el "
                       "importe medio y el tiempo que tarda el cliente en contestar. Pide además acceso a honorarios.",
    "panel_informes": "El panel y cinco informes (cobros, tesorería, IVA, carga de trabajo y obras para el seguro) en "
                      "archivos para consultar desde el móvil. Los rehace un socio; salen sin el cifrado de CerenGEST.",
    # Economía personal (P15)
    "economia_panel": "El año de un vistazo: lo gastado en casa por categoría y por mes, con su media mensual y la "
                      "estimación del año frente al presupuesto, lo que entra fuera de la actividad y el ahorro.",
    "economia_movimientos": "Los gastos e ingresos personales apuntados, por mes y por categoría. Se deshacen como "
                            "cualquier operación; los traspasos entre cuentas propias no salen aquí.",
    "economia_presupuesto": "Lo que prevés gastar al mes en cada categoría. El panel lo compara con la estimación "
                            "del año.",
    "economia_categorias": "Las categorías de gastos (fijos, variables, compartidos y ocasionales) y de ingresos "
                           "personales, con el tratamiento en la renta que propone cada una.",
    "economia_renta": "Solo en la entidad de una persona: lo que hace falta para su renta, con lo de su actividad, lo "
                      "que le atribuye su comunidad y lo que le atribuyen su pareja o su familia, cada cosa con su "
                      "origen. Es la misma página que en Modelos de impuestos, para quien no lleva ese módulo.",
    "proyectos_pantalla": "Viajes, reformas, inversiones… con su presupuesto por partidas y lo gastado frente a lo "
                          "previsto. Un gasto es del proyecto si al apuntarlo se elige en «Proyecto». En una pareja o "
                          "familia, quién paga qué y el reparto propio del proyecto. Tareas con fecha (salen en la "
                          "agenda) y documentos. No son los expedientes del estudio.",
    "economia_inversiones": "Un depósito, un fondo, acciones, un plan de pensiones… Lo que metes y lo que sacas se "
                            "apunta como cualquier movimiento del banco; la ganancia o la pérdida de lo que sacas la "
                            "escribes tú con el dato del banco. El valor se anota cuando quieras. CerenGEST no "
                            "recomienda nada.",
    "economia_reparto": "Solo en una pareja o familia: lo que ha puesto cada miembro (en el banco común o de su "
                        "bolsillo) frente a lo que le toca de lo común por su porcentaje, y quién debe a quién.",
    # Configuración
    "estudio": "El nombre, el NIF, la dirección y demás datos del estudio que aparecen en los documentos, las "
               "categorías y tipos de encargo y las plantillas.",
    "calculadora_config": "Los precios y parámetros de cada año, los tipos de encargo y el catálogo de tareas de "
                          "la calculadora de honorarios. Los presupuestos ya enviados conservan su cálculo.",
    "contabilidad_bolsas": "Las cuentas de la contabilidad: bancos y caja, socios y el resto. Los bancos y los "
                           "socios son las «bolsas» entre las que se mueve el dinero.",
    "estudio_modulos": "Qué módulos usa esta entidad. Uno quitado no sale en el menú ni en la ayuda, para nadie, y "
                       "sus pantallas no se abren; sus datos no se borran. Si uno necesita otro (facturación necesita "
                       "contabilidad; presupuestos, horas, obra y documentos necesitan expedientes), van juntos.",
    "quitar_entidad_pantalla": "Quitar la entidad de este equipo (sigue en los demás y en Dropbox; las copias de "
                               "seguridad se quedan) o, un administrador, eliminarla para todos: con su contraseña, "
                               "la clave de recuperación y, si es real, exportándola antes.",
    "vinculos_pantalla": "En la entidad de una persona o de una pareja o familia: con qué otras entidades está "
                         "ligada (su comunidad, su pareja, su familia), el motivo y la cuenta con cada una. Desde aquí "
                         "se vincula, se trae lo que mandan y, en una pareja o familia, se publica a cada miembro lo "
                         "que va a su renta.",
    "titular_opciones": "Solo en la entidad de una persona física: si su actividad va en estimación directa "
                        "simplificada y cómo cuentan sus gastos ligados a la comunidad. La economía de su casa es "
                        "el módulo «Economía personal», en Módulos de la entidad.",
    "personas_estudio": "Quién trabaja en el estudio y apunta horas, quién firma, los colaboradores externos y los "
                        "festivos. Sus vacaciones y ausencias, en Gestión → Agenda › Ausencias y vacaciones.",
    "costes_obras": "Lo que han costado de verdad vuestras obras (ofertas, adjudicaciones, liquidaciones). Cada "
                    "una mejora la estimación del presupuesto de obra de los expedientes nuevos.",
    "este_equipo": "La versión del programa y las carpetas de este ordenador (datos, Dropbox, plantillas, "
                   "copias), el lector con Claude y la seguridad de la sesión. No se sincroniza: es de cada equipo.",
    "copias_pantalla": "Las copias de seguridad cifradas: hacer una, probarla, restaurarla y exportar la "
                       "entidad. También la clave de recuperación. Solo socios.",
    "sincronizacion_pantalla": "Cómo comparte esta entidad sus cambios con los demás equipos por la carpeta de "
                               "Dropbox, los avisos y la versión del programa de cada equipo. Solo socios.",
    "tareas_anio_pantalla": "Lo que hay que repetir cada enero (series de la AEAT, precios, festivos, límites "
                            "fiscales…), para marcarlo cuando está hecho. Solo socios.",
    "usuarios_pantalla": "Quién entra y qué ve: cada usuario tiene sus módulos y, si su acceso es limitado, solo "
                         "sus expedientes. También los equipos dados de alta. Solo socios.",
    "actividad": "El historial de todos los cambios guardados, con quién y cuándo. No se puede borrar ni "
                 "modificar. Solo socios.",
    "personal_pantalla": "Los empleados y becarios, sus contratos y sus nóminas. La nómina del mes se rellena con "
                         "horas extra, kilómetros y días de dieta y de teletrabajo, y enseña la cuenta de cada importe "
                         "con los precios del convenio; un importe cambiado a mano pide el motivo. Solo lo ven los "
                         "socios y nunca llega al equipo de un colaborador.",
    "personal_tablas": "Las tablas con las que se calculan las nóminas cada año: cotización, retención, convenios "
                       "y sus precios (hora extra, kilómetro, dietas y teletrabajo), cada dato con su fuente.",
    "proteccion_datos": "Lo que pide la protección de datos: la cláusula informativa, los consentimientos, los "
                        "plazos de conservación y los derechos de acceso y supresión de cada persona.",
}


def slug_de(area: str) -> str:
    return AREAS[area].slug


def ruta_de(area: str) -> str:
    """Nombre de la ruta de la ayuda de un área («ayuda_gestion»)."""
    return f"ayuda_{AREAS[area].slug}"


def de_area(area: str, opciones: list) -> dict:
    """Lo que enseña la página de ayuda de `area`. `opciones`: las del menú de esa área (etiqueta, ruta, …)."""
    datos = AREAS[area]
    pantallas = [{"etiqueta": o[0], "ruta": o[1], "texto": PANTALLAS[o[1]]}
                 for o in opciones if o[1] and not o[1].startswith("ayuda_")]
    return {"area": area, "para_que": datos.para_que, "pantallas": pantallas, "no_hace": NO_HACE,
            "no_hace_aqui": datos.no_hace}
