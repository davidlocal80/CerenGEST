# P19 · Comercial, currículum de proyectos y relación con el cliente

**Objetivo:** seguir las oportunidades de trabajo antes de que sean encargos, sacar en segundos un currículum de
proyectos, informar al cliente del estado de su encargo sin escribirlo a mano y poder preguntar a los datos del
estudio en lenguaje llano.

**Origen:** comparación con un programa comercial de gestión de estudios (19/11/2026). Son las funciones de ese
programa que CerenGEST no tenía, **adaptadas** a sus reglas: sin servidor en internet, sin enviar nada a terceros
sin que una persona lo pida, y sin emitir facturas. Lo que no se puede adaptar está en «Descartado».

**Depende de:** P4 (procedencia, ficha del cliente), P8 (fotos, entregas, borradores de correo), P9 (pasos, plazos,
trámites), P13 (consentimientos) y P17 (agenda). Para la tarea 7, el lector con Claude de la fase 6.
**Desbloquea:** nada.

Leer antes: `docs/decisiones.md`, secciones de P4, P8, P9, P13 y «Fase 6» (lector con Claude: avisos y tope de
gasto); `cerengest/presupuestos.py` (`estadisticas`), `registro_presupuestos.py`, `proteccion_datos.py`,
`correo.py`, `fotos.py`, `lector_claude.py` y `usuarios.py`.

## Estado de partida (19/11/2026, esquema M61)

- Un posible encargo ya existe como **expediente en estado «presupuesto»**, con procedencia, visita, presupuestos y
  aviso de «sin respuesta» a los 15 días. Hay estadísticas de aceptación por procedencia y por tipo. No hay
  probabilidad, ni importe previsto ponderado, ni vista de conjunto por etapas.
- Clientes y proveedores con «activo / inactivo» calculado (P7). No hay posibles clientes sin expediente ni
  registro de acciones comerciales fuera de las notas del expediente.
- Consentimientos de protección de datos anotados a mano (`consentimientos`, P13), con clases información, hoja
  de encargo, comunicaciones, imágenes y otro.
- Fotos y entregas archivadas en la carpeta del expediente (P8). No hay selección de «fotos para enseñar».
- Borradores de correo en Outlook (`correo.borrador`, P8).
- Lector con Claude: a petición, con aviso, tope mensual y dos formas (API o Claude Code).

## Reglas de esta fase

- **Nada en línea.** CerenGEST no publica páginas en internet ni recibe respuestas de clientes por la web. Lo que
  en otros programas es un «portal», aquí es un documento o una carpeta que el estudio comparte por sus medios.
- **Nada sale sin pedirlo.** Exportaciones y borradores los lanza una persona y avisan de lo que sale.
- **Datos de clientes en documentos públicos**, solo con su consentimiento anotado.
- Permisos: lo comercial pertenece al módulo `honorarios` (por expediente) o `clientes` (sin expediente); un
  empleado o un colaborador no lo ve, como hasta ahora.

## Ronda de definición con David (antes del plan de la fase)

1. Etapas de una oportunidad. (Propuesta: contacto, visita, presupuesto enviado, en negociación.)
2. ¿Quiere apuntar posibles clientes que aún no tienen expediente? (Propuesta: sí, como contactos «posibles».)
3. Qué datos lleva el currículum de proyectos y cómo es el que usa hoy (un ejemplo real).
4. ¿Qué debe ver el cliente en el informe de estado? ¿También lo económico (facturas y pagos)?
5. Consultas con IA: ¿sale solo la pregunta, o también los datos para que los explique? (Propuesta: solo la
   pregunta.)

## Tareas (alcance por defecto)

1. **Oportunidades.**
   - Datos nuevos del expediente mientras está en «presupuesto»: `probabilidad` (%), `decision_prevista` (fecha) y
     `motivo_perdida` (lista editable: precio, plazo, otro estudio, no se hace la obra, sin respuesta, otro), que
     se pide al rechazar.
   - **Etapa calculada, no tecleada:** contacto (sin visita ni presupuesto), visita (con fecha de visita),
     presupuesto enviado, en negociación (enviado y con una nota o anotación posterior al envío). Se puede fijar a
     mano.
   - **Probabilidad de partida:** la tasa de aceptación histórica de esa procedencia y ese tipo de encargo
     (`presupuestos.estadisticas`); con menos de cinco casos, la general del estudio. Editable.
   - Pantalla «Gestión → Oportunidades»: una columna por etapa con tarjetas (cliente, título, importe del último
     presupuesto, probabilidad, días desde el último contacto, próxima acción). Arriba: importe total, importe
     ponderado e importe ponderado por mes de decisión prevista.
   - **Próxima acción:** la siguiente anotación de la agenda ligada al expediente. Aviso de oportunidades sin
     próxima acción y de las que llevan más de 30 días sin contacto.
   - La previsión de tesorería (P11) gana una línea aparte, «Probable (oportunidades)», con el importe ponderado
     repartido según los hitos del presupuesto; nunca se suma al saldo previsto.
   - Informe de pérdidas por motivo, procedencia y tipo.
2. **Posibles clientes y acciones comerciales.**
   - `terceros.estado_comercial`: posible, cliente, antiguo (los dos últimos se calculan como hoy; «posible» se
     marca a mano al darlo de alta sin expediente). Lista «Posibles clientes» en Clientes.
   - Acción comercial = anotación de la agenda de clase llamada, reunión o visita ligada a un cliente (el campo ya
     existe). En la ficha del cliente, bloque «Acciones comerciales» con las hechas y la próxima.
   - Al crear un expediente para un «posible», pasa a cliente por la regla de siempre.
3. **Currículum de proyectos.**
   - En el expediente, bloque «Para el currículum» (módulo `expedientes`): incluir sí/no, título público,
     descripción corta, año, emplazamiento público (municipio y provincia), uso, superficie y PEM (propuestos desde
     la ficha, corregibles), papel del estudio, premios o menciones, y hasta seis fotos elegidas entre las del
     expediente, con su orden.
   - **Nombre del cliente:** solo aparece si es una persona jurídica o una administración, o si tiene anotado el
     consentimiento de clase «imágenes» o uno nuevo, «publicación»; si no, «Promotor privado».
   - Pantalla «Gestión → Currículum»: filtros (categoría, uso, años, superficie, PEM, provincia, tipo de
     cliente), orden y selección; genera Word y PDF con la plantilla `curriculum.docx` (portada con el logo,
     presentación del estudio editable, y una ficha por proyecto con sus fotos, o un listado en tabla).
     Selecciones guardadas con nombre («Concurso de vivienda pública»).
   - **Datos para la web del estudio (opcional):** la misma selección exportada a una carpeta (un archivo de datos
     y las fotos reducidas) para que quien mantenga la web la cargue. CerenGEST no se conecta a la web.
4. **Comunicaciones.**
   - **Lista para boletines:** exportación a CSV (nombre, correo, clase de contacto) solo de quienes tienen el
     consentimiento «comunicaciones», a la carpeta de exportaciones, con el aviso de que sale sin cifrar. No hay
     conexión con ningún servicio de envío.
   - **Petición de consentimiento:** al dar de alta un contacto, opción «Preparar la petición de consentimiento»:
     borrador en Outlook con una plantilla editable. La respuesta se anota a mano en la ficha (no hay botón de
     aceptar en línea). Lista de peticiones sin respuesta, con su recordatorio.
5. **Informe de estado para el cliente** (sustituye al «portal del cliente»).
   - Desde el expediente, «Informe para el cliente»: documento Word y PDF con plantilla (`estado_encargo.docx`):
     fase en la que está, pasos hechos y siguientes, plazos y trámites con su estado, próximas fechas de la
     agenda, entregas realizadas y, si se marca, facturas emitidas y pagos pendientes.
   - Antes de generar, lista de lo que va a salir con casillas para quitar líneas. Nunca incluye horas, costes,
     márgenes ni notas internas.
   - Se guarda en la subcarpeta «Para el cliente» del expediente (que el estudio puede compartir por Dropbox) y se
     ofrece como adjunto de un borrador de correo.
6. **Entrada de facturas de proveedores** (sustituye al «portal del proveedor»). Ayuda en la bandeja de recibidos
   con el texto para pedir al proveedor el envío en PDF con el código del expediente en el asunto; los correos con
   ese código y adjunto PDF se proponen ya para la bandeja (P8). Sin desarrollo nuevo si P8 ya lo hace: comprobarlo
   y documentarlo.
7. **Preguntar a los datos.**
   - Pantalla «Preguntar» (módulo `paneles`): una pregunta en lenguaje llano («¿cuánto facturamos a ayuntamientos
     en 2026?», «encargos de CEE sin cobrar»).
   - **Cómo, sin que salgan los datos:** a Claude se le envía solo la pregunta y la descripción de un conjunto
     reducido de vistas (nombres de vistas y columnas, sin filas). Claude devuelve una consulta. CerenGEST la
     comprueba (una sola sentencia de lectura, solo sobre esas vistas, sin funciones peligrosas, con tope de filas),
     la ejecuta en una conexión de solo lectura y enseña el resultado en una tabla, junto a la consulta en llano
     («Suma de las facturas emitidas en 2026 a clientes que son administración»). Exportable a Excel.
   - **Vistas:** una por tema (expedientes, presupuestos, facturas emitidas, cobros, gastos, horas, tareas…), con
     nombres de columna en llano. Cada vista exige su módulo: al usuario solo se le ofrecen, y solo se le permiten,
     las de sus módulos y sus expedientes.
   - Aviso antes de enviar, tope de gasto compartido con el lector, y registro de cada pregunta (`uso_lector`).
     Si la consulta no pasa la comprobación, se dice y no se ejecuta.
   - «Explicar el resultado» (segundo botón, opcional): envía también las filas obtenidas. Aviso propio, porque
     ahí sí salen datos.
   - Pruebas con las respuestas de Claude simuladas: consulta válida, intento de escritura, vista no permitida,
     varias sentencias, usuario sin el módulo, tope de filas.
8. **Demo y pruebas.** La demo gana oportunidades en todas las etapas, un posible cliente, tres proyectos con ficha
   de currículum y fotos, y un informe de estado generado. Pruebas de: etapa calculada, probabilidad de partida,
   importe ponderado, nombre del cliente oculto sin consentimiento, exportación de boletines solo con
   consentimiento, contenido del informe para el cliente (sin datos internos) y permisos de todas las pantallas.

## Esquema

Migraciones siguientes libres: columnas de `expedientes` (probabilidad, decisión prevista, motivo de pérdida, etapa
fijada), `motivos_perdida`, `terceros.estado_comercial`, `curriculum_proyectos` (una fila por expediente) y
`curriculum_fotos`, `curriculum_selecciones`, clase «publicación» en `consentimientos`, y las vistas de la tarea 7
(se crean al arrancar, no en migración, para poder cambiarlas). Todas las tablas, en `sync_mapa.py`.

## Criterios de aceptación

- El importe ponderado de la demo coincide con el cálculo a mano y no entra en el saldo previsto de tesorería.
- Un currículum filtrado por uso y años se genera en Word y PDF con sus fotos, y un cliente particular sin
  consentimiento sale como «Promotor privado».
- El informe para el cliente no contiene ninguna cifra de horas, costes ni márgenes (prueba que lo busca).
- «Preguntar a los datos» nunca ejecuta nada que no sea una lectura sobre las vistas permitidas al usuario.
- Suite completa en verde; pantallas nuevas en `test_todas_las_pantallas`.

## Descartado (no hacer salvo que David lo pida expresamente; contradicen decisiones tomadas)

| Función del programa comparado | Por qué no |
|---|---|
| Emitir facturas (sistema de facturación certificado) | Decisión fija: CerenGEST no emite; se emite en la aplicación de la AEAT |
| Presentar el Facturae en FACe por servicio web | P14 genera el archivo; firma y subida las hace la persona |
| Gestor de correo que sustituye a Outlook | Se usa Outlook clásico; P8 archiva los correos en el expediente |
| Portal en línea para clientes y para proveedores | Exigiría un servidor en internet con datos del estudio; se sustituye por las tareas 5 y 6 |
| Conexión directa con el banco | Se importan extractos (fase 7); P11 lo dejó fuera |
| Conexión directa con servicios de boletines y con la web | Exportación a archivo (tareas 3 y 4) |
| Clasificar correos y fotos con IA | Obligaría a enviar su contenido; P8 propone el expediente por código, remitente y fecha |
| Varios idiomas, países y zonas horarias | No hace falta; la moneda extranjera ya está en las compras |

**El acceso desde el móvil no está descartado:** estaba en el esquema inicial y tiene fase propia, `P20_movil.md`.

## Fuera de alcance

Campañas de correo. Encuestas de satisfacción. Publicar en redes sociales.

## Hecha (24/11/2026, rama `p19-comercial`, esquema M73–M76)

Ver «P19» en `docs/decisiones.md`. Ronda de definición: «sí a todo» (las siete propuestas). **No hechos, a
propósito (decisión de David):** «Explicar el resultado» de la tarea 7 (enviaría filas a Claude) y la exportación del
currículum para la web (tarea 3, opcional). «Preguntar a los datos» es solo una pantalla propia: la entrada para Claude
de P22 no gana herramientas. El currículum tiene un formato de partida a la espera del modelo que usa el estudio.

## Ideas para después

- Exportación del currículum para la web del estudio (archivo de datos y fotos reducidas), si David la pide.
- Una petición de consentimiento sin Outlook (archivo .eml), para los equipos con el Outlook nuevo.
- Revocación de un consentimiento (hoy se anota en «otro»): que la lista para boletines la tenga en cuenta.
