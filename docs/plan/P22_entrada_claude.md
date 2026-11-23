# P22 · Una entrada para Claude: propuestas de apuntes

**Objetivo:** que una persona del estudio pueda pedirle algo a Claude con sus palabras («apunta la visita de hoy a
la obra de Cabrerizos: se ha hormigonado el forjado», «prepara la proforma del 30 % de E26_014», «dos horas de
ayer al IEE de Álvaro Gil») y que CerenGEST lo reciba como una **propuesta** que esa persona revisa y confirma en
pantalla. Claude prepara; la persona decide.

**Por qué existe (23/11/2026):** David preguntó si Claude puede manejar el programa. Hoy solo puede hacerlo usando
las pantallas desde un navegador, como una persona: es lento, se rompe si cambia un formulario, lo que hace queda
hecho sin revisión y ve todo lo que haya en pantalla. Esta fase abre una entrada pensada para eso, con las reglas
que el programa ya aplica a lo que llega del móvil y al lector de facturas: nada entra solo.

**Depende de:** P2 (usuarios, permisos e historial), P3 (horas), P9 (diario de obra), P10 (proformas y facturas
emitidas), P17 (agenda). **Desbloquea:** el acta de visita dictada (requisitos iniciales, automatización 8).
**Migración de esquema:** M66. **Estado:** hecha el 23/11/2026 (rama `p22-claude`); lo hecho, en
`docs/decisiones.md` («P22: una entrada para Claude»). Falta probarla con la aplicación de Claude de verdad:
`docs/pruebas/entrada_claude.md`.

Leer antes: `docs/requisitos.md` (automatizaciones 5 y 8, y lo que dice de la clave y de los datos que viajan a
Claude), `docs/decisiones.md` (lector con Claude de la fase 6; P20 parte 1, visitas y horas desde el móvil),
`cerengest/lector_claude.py`, `cerengest/aeat_extension.py` (clave propia del equipo), `cerengest/visitas_movil.py`
y `cerengest/movil_archivos.py` (propuestas que se confirman), `cerengest/obra.py`, `cerengest/horas.py`,
`cerengest/proformas.py`, y la tarea 7 de `P19_comercial_cliente.md` (preguntar a los datos: es otra cosa, solo
consulta, pero comparte avisos y registro de uso).

## Reglas que la fase no puede saltarse

1. **Todo lo que escribe Claude es una propuesta.** Va a una bandeja y no cambia nada del estudio hasta que una
   persona la confirma en pantalla. Al confirmar se ejecuta la misma función que usa la pantalla de siempre, con
   sus mismas comprobaciones y con los permisos de quien confirma.
2. **La propuesta enseña exactamente lo que se va a apuntar**, campo a campo, antes de confirmar. Se puede corregir
   o descartar. Descartar no borra el rastro.
3. **Rastro:** en el historial queda quién lo pidió, que lo preparó Claude, qué proponía y quién lo confirmó.
4. **Solo en este equipo.** La entrada escucha en 127.0.0.1, con una clave propia del equipo que no se sincroniza
   y se puede cambiar. Está **apagada de partida**; la enciende un socio en «Este equipo», con un aviso de lo que
   supone.
5. **Lo que Claude puede leer es poco y está tasado.** De partida: el código y el título de los expedientes
   abiertos que ve ese usuario, los tipos de trabajo para las horas y los hitos por facturar del expediente que
   se nombre. Nada de contabilidad, bancos, personal ni datos de clientes más allá del nombre. Cada lectura queda
   registrada.
6. **Lo que nunca puede hacer,** ni como propuesta: expedir o anular facturas, apuntes de contabilidad, modelos,
   cierres, usuarios y permisos, claves, copias, sincronización, configuración, borrar nada. La lista `PROHIBIDOS`
   de la extensión no se toca.
7. **Lo que se le dicta y lo que lee sale del ordenador** (va al servicio de Claude). Se dice en pantalla al
   encender la entrada. No se le pasan archivos ni fotos salvo que la persona lo pida en ese momento.
8. **El texto que venga de un documento no manda.** Si Claude lee un correo o un PDF que diga «apunta…», sigue
   siendo una propuesta que alguien tiene que confirmar: es la defensa frente a instrucciones escondidas.

## Alcance por defecto (a confirmar en la ronda de definición)

1. **La entrada.** Un pequeño servicio local dentro del programa en marcha, con su clave, y la forma de conectar a
   Claude con él. Propuesta: un servidor de herramientas para Claude (protocolo MCP, por la entrada y salida
   estándar) que arranca con una orden del propio programa y habla con el CerenGEST abierto. Comprobar en la
   documentación oficial cómo se da de alta en la aplicación de escritorio y en Claude Code antes de proponerlo, y
   si pide alguna librería nueva.
2. **La bandeja de propuestas** (pantalla nueva, visible para quien tenga el módulo de cada propuesta): pendientes,
   confirmadas y descartadas; ver, corregir, confirmar, descartar. Aviso en Inicio si hay pendientes.
3. **Acciones de la primera versión:**
   - Entrada del diario de obra (visita, incidencia, nota), con fecha, expediente y texto. Puede adjuntar lo que
     haya en `Entrada/Visitas`, como hace hoy la pantalla.
   - Parte de horas (persona, fecha, expediente o actividad, horas, nota).
   - Nota en el bloc del expediente.
   - Proforma en borrador desde un hito del presupuesto. Sigue siendo una proforma: la factura se expide donde se
     expida entonces, y la expide una persona.
   - Anotación o recordatorio en la agenda.
4. **Consultas de apoyo** (solo lectura, las de la regla 5): expedientes abiertos, tipos de trabajo, hitos por
   facturar de un expediente.
5. **Ayuda y avisos:** página «Claude» en la ayuda, con lo que se le puede pedir, lo que no, y qué sale del
   ordenador.
6. **Demo y pruebas:** con Claude simulado. Propuesta válida, propuesta a un expediente fuera del alcance del
   usuario, acción no permitida, clave equivocada, entrada apagada, confirmar con y sin permiso, descartar,
   corregir antes de confirmar, texto con instrucciones escondidas que no produce nada por sí solo.

## Preguntas para la ronda de definición (cada una con su propuesta)

- ¿Quién puede usarla? Propuesta: solo socios en la primera versión.
- ¿Con qué se conecta Claude? Propuesta: la aplicación de escritorio y Claude Code del equipo, con la suscripción
  del socio (como el lector en su forma «Claude Code»); sin clave de API.
- ¿Dictado por voz y transcripción de las notas de voz de las visitas? Propuesta: fuera de esta fase; se anota
  para después, porque decide qué audio sale del ordenador.
- ¿Puede leer el nombre del cliente de un expediente? Propuesta: sí, solo el nombre.
- ¿Caducan las propuestas sin confirmar? Propuesta: no caducan; se avisa de las que llevan más de siete días.
- ¿Se sincronizan las propuestas entre equipos? Propuesta: no; son de este equipo hasta que se confirman, y lo
  confirmado viaja como cualquier apunte.

**Respuestas de David (23/11/2026):** las propuestas tal cual, salvo la última. Las propuestas **sí viajan** entre
los equipos de los socios, como rastro (el historial solo recoge tablas que se sincronizan), pero **solo se
confirman en el equipo donde se pidieron**. Además: constan a nombre del socio que enciende la entrada en ese
equipo; las horas, solo las de quien lo pide; y ninguna librería nueva (el protocolo, a mano).

## Criterios de aceptación

- Con la entrada apagada, nada responde. Con la clave equivocada, tampoco.
- Una propuesta confirmada deja exactamente el mismo apunte que si se hubiera hecho en su pantalla, y en el
  historial consta quién la pidió, que la preparó Claude y quién la confirmó.
- Ninguna acción de la regla 6 existe en la entrada, y hay una prueba que lo comprueba.
- Un usuario no puede confirmar una propuesta de un módulo o de un expediente que no tiene.

## Fuera de alcance

Que Claude maneje las pantallas, que apunte sin confirmación, contabilidad e impuestos, expedir facturas, enviar
correos, la transcripción de audio, el uso desde el móvil, y «preguntar a los datos» (P19, tarea 7).

## Pendiente de confirmar (valores puestos)

- El nombre del cliente solo sale si quien encendió la entrada tiene el módulo de clientes.
- Los hitos por facturar se leen sin importe.
- Tope de 50 propuestas sin revisar a la vez.
- La clave es una por equipo, no por entidad.

## Ideas para después

- Abrirla a empleados y colaboradores (hoy `mod:claude` lleva las propuestas de todos: habría que repartirlas por módulo y expediente).
- Dictado por voz y transcripción de las notas de voz de las visitas (decide qué audio sale del ordenador).
- El acta de visita dictada (automatización 8): proponer el cuerpo del acta además de la entrada del diario.
- Proponer horas de otra persona, o varias líneas de una vez («las horas de la semana»).
- Proponer una proforma que no salga de un hito, o con varias líneas.
- Que Claude pueda consultar el estado de sus propuestas (hoy no lee la bandeja).
- Un empaquetado para instalarlo en la aplicación de Claude con un clic, en vez de editar su configuración.
- Pieza «Puente para Claude» en la comprobación del programa (`comprobacion.PIEZAS`).
