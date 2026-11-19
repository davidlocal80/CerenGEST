# Requisitos de CerenGEST (copia local del 16/11/2026)

Copia en texto del documento de requisitos del 13/11/2026 (el original está en línea: ver `CLAUDE.md`), para
poder leerlo sin salir de la carpeta. **Es el punto de partida, no el estado actual:** varias decisiones
cambiaron después (por ejemplo, la interfaz es una aplicación web local y la calculadora vive en CerenGEST, no
en Excel). Donde este documento y `docs/decisiones.md` no coincidan, manda `docs/decisiones.md`.


## Objetivo y alcance

Un sistema propio de gestión y contabilidad, al estilo de Holded, que sustituya los Excel actuales sin copias en conflicto, con los datos solo en manos de los socios. La primera entidad será CEREN Arquitectura C.B.; el diseño será multientidad desde el principio.

Qué cubre:
- Presupuestos, expedientes, planificación y control horario del estudio.
- Facturas emitidas (desde la aplicación Verifactu de la AEAT) y recibidas (desde foto, PDF o QR).
- Bancos, contabilidad automática, tesorería y cuentas de los socios.
- Modelos fiscales listos para presentar y paneles de consulta.
- Otras contabilidades que lleva David (personales, empresa, familiares), cada una como entidad separada.

Qué no cubre: emitir facturas. Las facturas se emiten siempre en un sistema adaptado a Verifactu, para que el nuevo sistema no sea un sistema informático de facturación.

## Decisiones tomadas

| Tema | Decisión | Motivo |
|---|---|---|
| Arquitectura | B: base de datos + scripts en Python + Excel como pantalla e informes | Robusto, privado y sin cuotas; seguimos en Excel |
| Equipos | PCs con Windows y móviles Android | Lo que usan los socios |
| Almacenamiento | Dropbox, con los datos cifrados | Ya lo usan; acceso desde todos los equipos |
| Uso simultáneo | Los dos socios trabajan a la vez | Hoy obliga a consolidar copias en conflicto del Excel a mano |
| Entidades | Multientidad desde el principio | David lleva varias contabilidades |
| Emisión de facturas | Aplicación gratuita Verifactu de la AEAT (web, también desde el navegador del móvil) | Gratis, sin límite de facturas ni clientes |
| Facturas a administraciones | Facturae generado a partir de la factura ya emitida, firmado con AutoFirma y subido a FACe | Pendiente de validar el encaje legal (ver Preguntas abiertas) |
| Lectura de facturas recibidas | Cadena de fuentes: factura electrónica XML, consulta como destinatario en la AEAT, QR Verifactu, lector local y, solo para lo que quede, Claude por API | Lo gratuito y exacto primero; el lector externo es intercambiable y tiene tope de gasto mensual, para no depender de un proveedor |
| Impuestos | David revisa y presenta; el sistema prepara ficheros para importar en la Sede | Lleva la contabilidad desde hace años |

## Arquitectura técnica

Ningún fichero de Dropbox lo escriben dos equipos: cada PC escribe solo en su propio diario de cambios y lee los de los demás. Así Dropbox nunca tiene que elegir entre dos versiones y desaparecen las copias en conflicto.
- Diario por usuario. Cada alta, cambio o validación se guarda como un apunte cifrado en la carpeta de su usuario, en un archivo propio de cada dispositivo (así un mismo usuario puede trabajar desde el estudio y desde casa sin conflictos). No hay límite de usuarios por entidad. Nunca se modifica un apunte anterior: solo se añaden.
- Copia local. Cada PC rehace su base cifrada a partir de todos los diarios al abrir el sistema y cada pocos minutos. Excel lee y escribe a través de esa copia.
- Mismo dato a la vez. Si los dos cambian el mismo registro sin haber sincronizado, gana el cambio más reciente y el sistema muestra un aviso con los dos valores para revisarlo.
- Carpeta de entrada. Lo que llega del móvil o de fuera (fotos, partes, extractos) se procesa una sola vez; el fichero se marca como procesado para que el otro PC no lo duplique.
- Servicios externos. AEAT, Claude y bancos se consultan desde cualquiera de los dos PCs; el resultado entra en el diario de ese PC.

Una base por entidad, no por usuario:
- Cada entidad (CEREN, David, cada familiar…) tiene su carpeta en Dropbox, su clave de cifrado y una subcarpeta de diario por cada persona con acceso. Solo quien tiene la clave de una entidad puede leerla.
- La consolidación dentro de una entidad es continua: cada PC rehace su copia con los diarios de todos al abrir y cada pocos minutos.
- Cada mes se guarda una foto consolidada de la entidad para que reconstruir sea rápido, y al cerrar el ejercicio el año queda bloqueado.
- Entre entidades no se mezclan datos: una CB, o una UTE si algún día la hay, publica al cierre de cada trimestre y del año una imputación por socio según su porcentaje. La entidad de cada socio la recibe como un apunte de solo lectura que alimenta su 130 y su 100. Si un socio no lleva su contabilidad en el sistema, recibe la imputación como informe.

Altas y bajas de usuarios: dar acceso a alguien es entregarle la clave de la entidad y crear su carpeta de diario. Al retirar el acceso (un socio que sale, un empleado que se va), el sistema genera una clave nueva, vuelve a cifrar la entidad y se la reparte solo a quienes siguen; sus apuntes anteriores se conservan con su autoría.

## Módulos y requisitos funcionales

Catorce módulos, como un ERP completo del estudio, que comparten una sola base de datos por entidad; cada uno se define en detalle en su propia ronda.

| # | Módulo | Qué hace | Entra | Sale |
|---|---|---|---|---|
| 1 | Presupuestos | Calcula honorarios por horas y factores de complejidad, registra cada presupuesto | Datos del encargo | Presupuesto, PDF para el cliente, registro y tasa de aceptación |
| 2 | Expedientes y planificación | Pasa de presupuesto aceptado a expediente; Gantt por responsable y aviso de plazos | Estado del presupuesto, deadline | Carga semanal, fechas previstas, retrasos |
| 3 | Control horario | Partes por persona, día y expediente (o gestión, comercial, formación) | Partes desde PC o Android | Horas reales, desviación, coste y margen por expediente |
| 4 | Facturas emitidas | Importa las facturas emitidas en la AEAT por el servicio web de consulta; enlaza cada una con su expediente; genera Facturae para administraciones | Registros Verifactu de la AEAT | Libro de facturas emitidas, pendientes de cobro |
| 5 | Facturas recibidas | Lee foto o PDF con Claude; comprueba el QR Verifactu del proveedor cuando lo lleve; propone categoría; el socio valida | Fotos y PDF en la carpeta de entrada | Libro de facturas recibidas, gastos clasificados |
| 6 | Bancos | Importa extractos de Arquia y BBVA (Norma 43 o Excel); casa cada movimiento con facturas, cobros y pagos | Ficheros del banco | Movimientos conciliados, propuestas para lo que no casa |
| 7 | Contabilidad | Asientos automáticos desde facturas y bancos; prorrata de IVA por la docencia exenta; amortizaciones; cuentas de socios | Módulos 4, 5 y 6 | Diario, mayor, balance, resultados |
| 8 | Clasificación fiscal | Un plan de categorías de gasto e ingreso que encaja con las casillas de 130/100, 184, 303/390 y 347 | Catálogo por tipo de entidad | Totales por casilla |
| 9 | Modelos fiscales | 303, 390, 111, 115, 180, 190, 347 y 184 de la CB; 130 y datos del 100 de cada socio | Contabilidad + clasificación | Ficheros para importar en la Sede y borradores con casillas |
| 10 | Paneles e informes | Tesorería, IVA pendiente, beneficio por socio, rentabilidad por tipo de encargo, cobros pendientes | Todo lo anterior | Excel y PDF en Dropbox, legibles desde el móvil |
| 11 | Personal y nóminas | Fichas de empleados y becarios, contratos y convenios de prácticas, altas y bajas, vacaciones, nóminas; registro de jornada desde el control horario | Datos del contrato, nóminas de la gestoría o de un programa de nóminas, partes de horas | Coste de personal por expediente, asientos de nómina y Seguridad Social, retenciones para 111 y 190 |
| 12 | Clientes, proveedores y documentos | Ficha única de cada cliente y proveedor (con códigos DIR3 en las administraciones), historial de presupuestos, facturas y cobros, archivo de documentos por expediente | Altas manuales e importación desde CLIENTES | Vista completa de cada cliente, avisos de cobros pendientes |
| 13 | Archivo y documentos | Crea y mueve las carpetas de cada expediente en Dropbox, archiva correos de Outlook y fotos de obra, controla nombres y versiones, genera PDF de presupuesto, hoja de encargo e impresos colegiales | Cambios de estado del expediente, correos, fotos, plantillas | Carpetas ordenadas por expediente, documentos rellenos listos para firmar |
| 14 | Seguimiento de proyecto y obra | Checklist por tipo de encargo, plazos de licencias y visados, estado de trámites, actas de visita, avisos de facturación por hitos, registro de obras firmadas para la RC | Fases del expediente, notas de voz y fotos de visita | Calendario de plazos en Outlook, actas en PDF, avisos de hitos |

Requisitos comunes a todos los módulos:
- Nada se borra: cada cambio queda registrado con fecha y autor.
- Lo automático es siempre una propuesta hasta que un socio la valida (lecturas de facturas, conciliación, asientos).
- Cada entidad tiene su propio plan de categorías, sus modelos y su ejercicio fiscal.

Puntos de partida del módulo de personal:
- Becarios: desde el 1 de enero de 2024 todas las prácticas formativas cotizan a la Seguridad Social, remuneradas o no. El sistema llevará altas, bajas y días de prácticas.
- Convenio: el estatal de empresas de ingeniería y oficinas de estudios técnicos incluye la arquitectura en su ámbito; hay que confirmar si en Salamanca o Valladolid aplica uno provincial.
- Registro de jornada: el control horario servirá también de registro de jornada, con hora de entrada y salida, además del reparto por expediente.
- Nóminas: al principio se importan las que calcule la gestoría o un programa de nóminas; calcularlas dentro del sistema queda como opción futura.

## Automatizaciones del día a día

Lo elegido en el cuestionario del 13/11/2026, ordenado por tiempo ahorrado: hoy se van unas 5 horas a la semana en tareas repetitivas. Ninguna automatización envía nada a terceros sin revisión: prepara borradores y avisa.

| # | Automatización | Cómo funcionaría |
|---|---|---|
| 1 | Carpeta al presupuestar | Al guardar un presupuesto se crea Presupuestos/E26_xxx_Cliente con el PDF y la ficha del encargo |
| 2 | Al aceptar, a Encargos | La carpeta pasa a Encargos/ y recibe la estructura de directorios de su tipo (CEE, IEE, proyecto y DO, licencia…), definida en una plantilla editable |
| 3 | PDF de presupuesto | La calculadora genera el PDF con la plantilla del estudio |
| 4 | Hoja de encargo | Se rellena sola desde el presupuesto aceptado, incluida la cláusula de protección de datos |
| 5 | Impresos colegiales por fase | Se rellenan con los datos del expediente al marcar cada fase de proyecto u obra (necesito los modelos de COACYLE) |
| 6 | Correos al expediente | Botón en Outlook clásico que guarda el correo y sus adjuntos en la carpeta del expediente; automático si el asunto lleva la referencia (E26_xxx) |
| 7 | Fotos de obra al proyecto | El móvil sube las fotos a la carpeta de entrada; el sistema las asigna por ubicación de la obra y fecha de visita, las renombra (AAAAMMDD_E26_xxx_01.jpg) y pregunta solo si hay duda |
| 8 | Actas de visita de obra | Nota de voz en el móvil + fotos → Claude redacta el acta → la revisáis → PDF en la carpeta de obra |
| 9 | Nombres y versiones | Convención de nombres para planos y entregas; cada nueva entrega numera la versión y archiva la anterior |
| 10 | Checklist por tipo de encargo | Lista de documentación y pasos por tipo, marcada en la ficha del expediente |
| 11 | Plazos de licencias, visados y caducidades | Fechas en el expediente que se publican como calendario en Outlook, con aviso previo |
| 12 | Estado de trámites | Ayuntamiento, colegio y otros organismos: estado, fecha y próxima revisión |
| 13 | Facturar por hitos | Al cerrar una fase, aviso con el importe que toca facturar según el presupuesto; la factura se emite en la AEAT |
| 14 | Presupuestos sin respuesta | A los X días, borrador de correo de seguimiento en Outlook |
| 15 | Cobros pendientes | Avisos por vencimiento y borrador de reclamación |
| 16 | Previsión de tesorería e impuestos | Saldo previsto y lo que tocará pagar en el próximo trimestre |
| 17 | Obras firmadas para la RC | Registro de obras con PEM, fechas y % de coautoría, listo para la declaración anual al seguro |
| 18 | Protección de datos | Cláusulas en presupuestos y hojas de encargo, registro de consentimientos y plazos de conservación |
| 19 | Rentabilidad y estadísticas | Margen por tipo de encargo y por cliente; aceptación por procedencia y tipo |

Riesgo a vigilar: el botón de Outlook depende de Outlook clásico. Si Microsoft obliga a pasar al nuevo Outlook, que no admite macros, habría que cambiarlo por un complemento o por una carpeta de Outlook que el sistema vacía sola.

## Tipos de entidad

El sistema maneja tres tipos de entidad. Como hoy en CUENTAS_David_2025, una persona física lleva su actividad y su economía personal en la misma entidad, separadas por ámbito.

| Tipo | Ejemplo | Modelos | Particularidades |
|---|---|---|---|
| Comunidad de bienes | CEREN Arquitectura C.B. | 303, 390, 111, 115, 180, 190, 347, 184 | Atribución de rentas a los comuneros; prorrata de IVA por la docencia exenta |
| Persona física con actividad | David, arquitecto en estimación directa | 303, 130 y 111 si factura por su cuenta; datos para el 100 | Recibe sola su parte de la CB; mutualidad (HNA salud y SPP) y colegiación como gastos de la actividad |
| Economía personal (ámbito dentro de la persona física) | Gastos fijos, variables, compartidos y ocasionales de casa | Ninguno | Presupuesto y ahorro, gastos compartidos y su reparto, trasvases entre cuentas propias |
| Sociedad | Ninguna por ahora | Los de sociedad, cuando haga falta | La contabilidad será de partida doble desde el principio, así que se podrá activar el Plan General Contable cuando haga falta |

Lo que se mantiene del formato actual de autónomo:
- Un apunte por movimiento con cuenta, grupo, tipo, IVA, marca de deducible y retención.
- Varias cuentas por persona (efectivo y varios bancos); los trasvases entre cuentas propias no son ingreso ni gasto.
- Los tipos de gasto de EMPRESA ya siguen las partidas de gastos de la actividad del modelo 100 (arrendamientos, reparaciones, suministros, servicios profesionales, seguros, tributos, amortizaciones…): son la base del plan de categorías.
- La vista anual con media y estimación mensual pasa a ser el panel personal.

La mejora principal: la parte de la CB que hoy se teclea a mano en el 130 (fila COMUNIDAD BIENES) se calculará sola desde la entidad CEREN, trimestre a trimestre, para cada socio.

Por confirmar: el límite deducible de la mutualidad de cada año, y si la economía personal se activa en todas las personas físicas o solo en algunas.

## Reglas fiscales por apunte

Cada apunte lleva su tratamiento de IVA y de IRPF por separado, como ya hacen las fórmulas de los dos Excel. La categoría propone el tratamiento y se puede cambiar en el apunte.

| Caso | IVA | IRPF (130 / 100) | Tesorería | Origen en los Excel |
|---|---|---|---|---|
| Gasto con factura | Deducible 100 % | Deducible 100 % | Sí | CON_FACTURA; columna AEAT = SI |
| Gasolina y vehículo | Deducible 50 % | No deducible | Sí | GASOLINA: 50 % de la cuota en BASE DED, fuera de 02-GASTOS |
| Gasto sin factura | No | No | Sí | SIN_FACTURA, columna NO IRPF |
| Gasto de la actividad exenta (docencia) | No deducible | Deducible | Sí | GASTOS ACTIVIDAD EXENTA |
| Gasto común a actividad exenta y sujeta | Según prorrata | Deducible | Sí | Nuevo: cálculo automático de la prorrata |
| Suplidos y tasas pagados en nombre del cliente | No | No | Sí, contra la cuenta del cliente | TASAS y SUPLIDOS |
| Cobro que no es ingreso (suplido, devolución, préstamo, aportación de socio) | No | No | Sí | Cobros fuera de las columnas fiscales |
| Trasvase entre cuentas propias | No | No | Solo mueve saldo | TRASVASE, «A …» |
| Comisión a un intermediario (% sobre factura) | Según su factura | Deducible | Obligación de pago | COMIS. |
| Formación de los socios | Según su factura (a menudo exenta) | Deducible en quien la paga: la CB o el socio autónomo; se anota el socio que la recibe | Sí | Nuevo: categoría propia |
| Compra de equipos e inmovilizado | Deducible al comprar | Por amortización, año a año | Sí, al pagar | INMOVILIZADO: INVERS y AMORTIZ |

Gastos por cuenta del socio:
- Si la CB paga algo que asume un socio, no es gasto de la CB: se carga en la cuenta corriente de ese socio (hoy, columnas g david / g miguel) y reduce lo que se le reparte.
- Si es un gasto de su propia actividad (mutualidad, colegiación…), el sistema crea el apunte en la entidad del socio, deducible allí si la factura está a su nombre.
- Al revés, si el socio paga un gasto de la CB, queda como deuda de la CB con el socio (hoy, columnas DAVID / MIGUEL).

Controles automáticos:
- Aviso cuando entra dinero de un cliente sin factura asociada, para clasificarlo (suplido, anticipo pendiente de facturar, devolución…).
- Provisión del 20 % del rendimiento para el 130 de cada socio, como la columna 20 % (01-02).

Inmovilizado y amortizaciones:
- Cuadro de amortización por entidad con cada bien: descripción, factura, fecha de puesta en uso, coste, coeficiente, cuota anual, amortización acumulada y valor pendiente.
- Al leer una factura recibida clasificada como equipo o inmovilizado, el sistema propone dar el bien de alta en el cuadro.
- Las cuotas se apuntan solas cada trimestre y llegan al 130, al 100 y a la contabilidad. Coeficientes según la tabla oficial de cada método, a confirmar en la fase de clasificación fiscal, incluido el tratamiento de los bienes de poco valor.
- Venta o baja de un bien: calcula la ganancia o pérdida y lo saca del cuadro.

Ingresos sin factura en el ámbito personal (no son de la actividad, pero algunos sí van al 100):

| Ingreso | Tratamiento que propondrá el sistema |
|---|---|
| Dividendos e intereses | Rendimiento del capital mobiliario, base del ahorro; registra la retención practicada |
| Ganancias del juego | Ganancia patrimonial o gravamen especial según el tipo de juego; se marca para revisarlo en la renta |
| Venta de objetos personales | Posible ganancia o pérdida patrimonial; se guarda precio de compra y de venta |
| Donaciones recibidas | Fuera del IRPF; pueden tributar en el Impuesto sobre Sucesiones y Donaciones de la comunidad autónoma |
| Propinas | Ingreso de la actividad si vienen de un trabajo; si no, solo tesorería |
| Ahorros en metálico ingresados en el banco | Trasvase desde efectivo, sin efecto fiscal |

Estas reglas son una propuesta de partida: el sistema clasifica y marca, y David decide el tratamiento final en cada caso.

## Android: captura y consulta

El móvil captura datos y consulta informes; no edita la contabilidad. Para eso haría falta una aplicación web (arquitectura C), que queda como evolución posible.

| Necesidad | Cómo se hace en Android |
|---|---|
| Fotografiar facturas recibidas | Escáner de documentos de la app de Dropbox, guardando en la carpeta de entrada de la entidad |
| Control horario | Formulario sencillo que deja un fichero de partes en Dropbox (herramienta por decidir: formulario propio o app de notas estructuradas) |
| Consultar ingresos, gastos y facturas | Informes PDF y Excel que el sistema regenera en Dropbox tras cada actualización |
| Emitir una factura | Aplicación de la AEAT desde el navegador del móvil, con Cl@ve Móvil o certificado; no hay app nativa |

## Seguridad y privacidad

Aunque alguien entrara en el Dropbox, solo vería ficheros cifrados.
- Todo lo que se guarda en Dropbox va cifrado con una clave que solo conocen los socios de cada entidad; cada entidad tiene la suya.
- Las bases de trabajo locales de cada PC también van cifradas.
- El certificado electrónico se queda en el almacén de Windows; ningún script guarda su contraseña.
- La clave de la API de Claude se guarda en el gestor de credenciales de Windows, no en ficheros.
- A Claude solo viajan las fotos y PDF de facturas recibidas; revisar antes las condiciones de tratamiento de datos de la API.
- Copia de seguridad automática fuera de Dropbox (disco externo o segunda nube), con restauración probada una vez al año.
- Registro de cambios: quién, cuándo y qué se modificó, sin posibilidad de borrarlo.

Decisión del 13/11/2026: Dropbox para la base de datos y para los archivos de los expedientes, descartando Drive, OneDrive, Proton Drive y un servidor en IONOS. La base va cifrada por el sistema, así que Dropbox no puede leerla; los archivos de expedientes quedan con el cifrado propio de Dropbox. Obligatorio: verificación en dos pasos en las cuentas de los dos socios.

Portabilidad y copias de seguridad de cada entidad:
- Cada entidad es una carpeta autocontenida (diarios, fotos consolidadas mensuales y clave protegida con contraseña). Copiada a otro ordenador con el programa instalado, se abre con su contraseña.
- Una entidad puede vivir fuera de Dropbox: solo en un PC, en un disco externo o en un pendrive, con el programa en modo portátil.
- Botón «Exportar entidad»: un único archivo cifrado con todos sus datos, que se restaura en cualquier PC.
- Copias automáticas cifradas a un segundo destino (disco externo o NAS), con conservación de 7 diarias, 4 semanales y 12 mensuales, y aviso si la última copia tiene más de una semana.
- Exportación en abierto (Excel, CSV o SQLite sin cifrar) para no depender nunca del programa; el archivo resultante ya no está protegido.
- Clave de recuperación por entidad, impresa y guardada fuera del ordenador: si se pierden la contraseña y la clave de recuperación, los datos no se pueden recuperar.

## Punto de partida: Excel actuales

Los dos libros ya contienen casi toda la lógica; el trabajo es pasar sus datos a la base común y dejar en Excel solo lo que es cálculo o pantalla.

| Libro y hoja | Qué hace hoy | En el nuevo sistema |
|---|---|---|
| CUENTAS_CEREN_2025 · FACTURAS, CLIENTES, EXPEDIENTES | Registro de facturas, clientes y expedientes con numeración y cálculo de impuestos | Datos a la base; las facturas llegan importadas de la AEAT |
| CUENTAS_CEREN_2025 · FACT CEE, FACT OTROS | Plantillas para imprimir facturas | Desaparecen (las emite la AEAT) |
| CUENTAS_CEREN_2025 · CONTABILIDAD, GRUPOS | Libro de caja por columnas: tesorería, IVA, IRPF, socios, resultados | Sustituido por la contabilidad automática; GRUPOS se convierte en el plan de categorías |
| CUENTAS_CEREN_2025 · CONTAB 2013(1) | Hoja antigua | Archivo histórico |
| HONORARIOS_2026 · CALCULADORA, PLANTILLAS, PARAMETROS, COSTE HORA | Calculadora de honorarios por horas, plantillas por tipo de encargo, coste hora y contraste con la estimación alta | Se queda en Excel como herramienta; guarda el presupuesto en la base en lugar de copiar filas con macro |
| HONORARIOS_2026 · REGISTRO 2026, PLANIFICACION | Registro de presupuestos, calibración por tipo, Gantt por responsable | Datos a la base; el Gantt pasa a ser un informe |
| HONORARIOS_2026 · PARTES HORAS, RESUMEN HORAS, EQUIPO | Partes por persona y expediente, resumen mensual, capacidad y festivos | Partes a la base (también desde Android); resumen como informe |
| HONORARIOS_2026 · DROU_LIC, PROY Y DO, CEE_IEE_GR, OTROS, COEFICIENTES, Coste referencia y visado, Historico presupuestos, Hoja1 | Calculadoras antiguas, tablas de colegios e histórico desde 2013 | Revisar una a una: integrar en la calculadora, archivar o eliminar |
| CUENTAS_David_2025 · MENSUAL, ANUAL, AEAT, GRUPOS | Libro mensual de actividad y economía personal, resumen anual, cálculo de 303, 130 y 111, catálogo de grupos y cuentas | Modelo para las personas físicas: movimientos a la base, GRUPOS al plan de categorías, AEAT a los modelos |

Pulido pendiente del libro de honorarios, a detallar en su ronda: quitar los ejemplos (E26_EJEMPLO_PROY, colaborador de ejemplo), cortar el vínculo a 01_2014_EXPEDIENTES.xlsx y sustituir el botón con macro por el guardado en la base.

## Preguntas abiertas
- Entidades: además de CEREN y David, lista del resto (hermana, empresa, cuñado…) y tipo de cada una.
- Personas con acceso a cada entidad: ¿solo David en las ajenas a CEREN?
- Validar con la AEAT o por consulta escrita que generar el Facturae desde una factura ya emitida en la aplicación Verifactu no es una segunda expedición.
- ¿Está obligada la CB a factura electrónica con las administraciones? Confirmar con el Ayuntamiento de Cabrerizos.
- Comprobar que las facturas emitidas con la aplicación gratuita aparecen en el servicio web de consulta (prueba con una factura real).
- Certificado para consultas y firma: el de la CB o el de un socio con apoderamiento.
- Bancos: ¿Arquia y BBVA permiten descargar Norma 43? ¿Hay más cuentas o tarjetas?
- Herramienta para el parte de horas y el registro de jornada en Android. Nóminas: ¿las calcula hoy una gestoría? ¿Qué convenio aplicáis?
- Revisar las condiciones de tratamiento de datos de la API de Claude antes de activarla.
- Volumen de facturas recibidas al año por entidad, para estimar el coste de lectura.

## Orden de construcción

Primero la base que elimina las copias en conflicto; después, cada módulo sobre ella, empezando por lo que más tiempo ahorra.
- Núcleo: base de datos por entidad, diarios por equipo en Dropbox, cifrado, registro de cambios y migración de clientes y expedientes desde los Excel.
- Presupuestos, expedientes y control horario: el libro de honorarios pulido y conectado a la base, partes desde Android, carpetas automáticas, PDF de presupuesto y hoja de encargo.
- Archivo: correos de Outlook, fotos de obra, nombres y versiones, impresos colegiales.
- Seguimiento de proyecto y obra: checklists, plazos en Outlook, trámites, actas de visita, avisos de hitos.
- Facturas emitidas: importación desde la AEAT y enlace con expedientes.
- Facturas recibidas: lectura con Claude desde la carpeta de entrada.
- Bancos y contabilidad automática.
- Clasificación fiscal y modelos (303 y 130 primero, por ser trimestrales).
- Paneles e informes para PC y móvil: cobros, tesorería, rentabilidad, RC.
- Personal y nóminas: fichas, becarios, registro de jornada e importación de nóminas, antes de la primera contratación.
- Facturae para administraciones, una vez resuelta la duda legal.
- Resto de entidades.

Cada fase se define en detalle, se construye y se prueba con datos reales antes de pasar a la siguiente. El objetivo es tenerlo funcionando antes de que Verifactu sea obligatorio (hoy, julio de 2027; octubre de 2028 si se publica el aplazamiento anunciado).

## Añadidos posteriores al documento original

Lo que sigue no estaba en el documento del 13/11/2026. Se añade aquí para que los requisitos estén completos; el
detalle de cada punto está en `docs/decisiones.md` y en `docs/plan/`.

### Módulo 15 · Agenda y dietario (16/11/2026)

| # | Módulo | Qué hace | Entra | Sale |
|---|---|---|---|---|
| 15 | Agenda y dietario | Reúne en un calendario todas las fechas del estudio y permite apuntar reuniones, llamadas, tareas y recordatorios; el dietario enseña qué había previsto y qué se hizo cada día | Fechas de los demás módulos (entregas, hitos, plazos, trámites, visitas, impuestos, cobros y pagos, vacaciones, festivos) y anotaciones a mano | Vistas de mes, semana, lista y día; avisos en Inicio; hoja para imprimir y archivo de calendario para Outlook y el móvil |

Requisitos:
- **Una sola fecha para cada cosa.** La agenda no copia las fechas de los demás módulos: las lee de su origen. Desde
  la agenda se abre el origen y, con permiso, se cambia allí.
- **Conectada a los expedientes:** fecha de entrega y responsable, fin previsto según la planificación, hitos de
  facturación (que pasan a tener fecha prevista), presupuestos sin respuesta o que caducan, visitas, y, cuando
  existan, plazos de licencias y visados, trámites por revisar y visitas de obra.
- **Conectada a la contabilidad**, solo para quien tenga permiso: impuestos del trimestre y anuales, cobros que
  vencen, pagos previstos y facturas recurrentes que no han llegado.
- **Editable:** reuniones, visitas, llamadas, tareas, recordatorios y formación, con hora o de día completo, lugar,
  participantes del estudio, expediente opcional, repetición sencilla y aviso previo. Cada anotación la ve solo su
  autor, sus participantes o todo el estudio. Se corrigen y se anulan; no se borran.
- **Vacaciones y ausencias de las personas del estudio** y festivos, apuntados desde la agenda. Cuentan en la
  capacidad de la planificación y avisan si retrasan una entrega.
- **Dietario:** por día, lo previsto, lo que quedó anotado en el programa (horas, notas de expedientes, diario de
  obra, documentos) y una nota personal del día.
- **Avisos**, nunca bloqueos: lo de hoy, lo atrasado, reunión en festivo o con un participante ausente, entrega con
  el responsable ausente, citas que se pisan.
- **Permisos:** cada fecha hereda el permiso del módulo del que sale y del expediente al que pertenece. Un
  colaborador ve la entrega, los plazos y las visitas de sus expedientes, y ninguna fecha económica.
- **Sin enviar nada a terceros:** no convoca reuniones por correo ni lee calendarios externos. Exporta un archivo de
  calendario, que sale sin el cifrado del programa.

### Permisos por módulo y por expediente (16/11/2026)

- Cada usuario entra solo a los módulos que tenga, con nivel de consulta o de edición. Ejemplo: un colaborador
  entra al diario de obras sin ver contabilidad ni configuración.
- Los usuarios con acceso limitado ven solo los expedientes que tienen asignados.
- Los colaboradores trabajan en su propio equipo, con una copia que solo contiene lo suyo y sin las claves de lo
  demás. Esto precisa lo dicho en «Altas y bajas de usuarios»: dar acceso ya no es siempre entregar la clave de la
  entidad; a un usuario limitado se le entregan solo las claves de sus módulos y expedientes.

### Módulos 16 y 17 · Tareas y equipo; comercial y relación con el cliente (19/11/2026)

Salen de comparar CerenGEST con un programa comercial de gestión de estudios. Detalle en
`docs/plan/P18_tareas_equipo.md` y `docs/plan/P19_comercial_cliente.md`.

| # | Módulo | Qué hace | Entra | Sale |
|---|---|---|---|---|
| 16 | Tareas, equipo y producción | Reparte el trabajo en tareas con responsable y vencimiento; ordena las ausencias que necesiten visto bueno; anota el avance real de cada trabajo y lo subcontratado | Pasos de los encargos, correos, notas, horas, presupuestos aceptados | Tablero y plan de la semana, saldo de vacaciones, producción del mes frente a lo facturado, seguimiento de subcontratos y hoja de pedido |
| 17 | Comercial y relación con el cliente | Sigue las oportunidades antes de que sean encargos, genera el currículum de proyectos, informa al cliente del estado de su encargo y responde preguntas sobre los datos del estudio | Expedientes en presupuesto, procedencias, fotos y entregas, consentimientos | Oportunidades por etapas con importe ponderado, currículum en Word y PDF, informe de estado para el cliente, listas para boletines, respuestas en tabla |

Requisitos:
- Las tareas, la producción y los subcontratos respetan los permisos por módulo y por expediente: un colaborador ve
  y mueve las tareas de sus expedientes y nada económico.
- La probabilidad de una oportunidad parte de la tasa de aceptación real del estudio para esa procedencia y tipo.
- El importe de las oportunidades se enseña aparte: nunca se suma al saldo previsto de tesorería.
- En documentos que salen del estudio (currículum, web), el nombre de un cliente particular solo aparece con su
  consentimiento anotado.
- Nada en línea: no hay portal de clientes ni de proveedores. Se sustituyen por un informe de estado que el estudio
  comparte por sus medios y por la entrada de facturas por correo.
- Las preguntas a los datos envían fuera solo la pregunta y los nombres de las columnas, no los datos; la consulta
  se comprueba y se ejecuta en el equipo, en modo de solo lectura y con los permisos del usuario.
- Siguen fuera, por decisión: emitir facturas, conexión directa con el banco y gestor de correo propio.
- El acceso desde el móvil no está fuera: es un requisito del documento original («Android: captura y consulta») y
  se desarrolla en `docs/plan/P20_movil.md`, incluida la «aplicación web» que aquel documento dejaba como evolución.
