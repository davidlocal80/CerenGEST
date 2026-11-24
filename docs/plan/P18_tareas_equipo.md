# P18 · Tareas, equipo y producción

**Objetivo:** repartir el trabajo del día a día entre las personas del estudio (tareas con tablero y plan semanal),
ordenar las ausencias que necesiten visto bueno, y saber cada mes cuánto se ha producido de verdad y cuánto se ha
subcontratado en cada encargo.

**Origen:** comparación con un programa comercial de gestión de estudios (19/11/2026). Son las funciones de ese
programa que CerenGEST no tenía y que encajan con sus reglas. Las que no encajan están al final, en «Descartado».

**Depende de:** P3 (personas, capacidad, planificación), P9 (pasos y seguimiento) y P17 (agenda).
**Desbloquea:** mejora los paneles de P12 (producción y carga), pero no la bloquea.

Leer antes: `docs/decisiones.md`, secciones de P3 (planificación), P9 y P17; `cerengest/planificacion.py`,
`carga_trabajo.py`, `seguimiento.py`, `agenda.py` y `sync_mapa.py`.

## Estado de partida (19/11/2026, esquema M61)

- **Pasos del encargo** (`expediente_pasos`, P9): lista de comprobación por tipo de encargo. No tienen responsable
  ni fecha.
- **Agenda** (`agenda_eventos`, P17): hay una clase «tarea», pero es una anotación con fecha, sin estados, sin
  tablero y sin horas.
- **Planificación** (P3 y P3C): por expediente o por hito, con un responsable y capacidad semanal. No baja al
  detalle de qué hace cada persona cada día.
- **Ausencias** (`ausencias`, P3): motivo en (vacaciones, baja, formación, otro). Cada persona apunta las suyas y
  valen desde que se apuntan; no hay solicitud ni visto bueno (valor por defecto de P17, a la espera de David).
- **Producción:** se conoce lo facturado, lo cobrado y las horas apuntadas. No se anota el avance real de cada
  trabajo, así que no se sabe lo producido y no facturado.
- **Subcontratación:** la calculadora presupuesta «externalizado» en euros y los gastos se pueden ligar a un
  expediente, pero no existe el contrato con el colaborador ni su seguimiento.

## Ronda de definición con David (antes del plan de la fase)

1. ¿Tareas para todo el estudio o solo ligadas a expedientes? (Propuesta: las dos.)
2. Columnas del tablero. (Propuesta: pendiente, en curso, en espera, hecha.)
3. ¿Las ausencias necesitan visto bueno de un socio? (Propuesta: interruptor, apagado de partida.)
4. ¿Hace falta reservar salas, vehículos o equipos? (Propuesta: no, salvo que lo pida; tarea 5.)
5. Avance de los trabajos: ¿por hito del presupuesto o por expediente? (Propuesta: por hito del estudio.)

## Tareas (alcance por defecto)

1. **Tareas.**
   - Tabla `tareas`: id, título, detalle, expediente (opcional), persona asignada, quién la creó, fecha de
     vencimiento (opcional), día previsto (opcional), horas previstas (opcional), prioridad (alta, normal, baja),
     estado (pendiente, en curso, en espera, hecha, anulada), orden dentro de su columna, origen (paso, correo,
     nota, anotación de la agenda) con su id, fechas de creación, cambio y terminación.
     `tarea_comentarios`: id, tarea, texto, usuario, fecha. Las tareas se anulan, no se borran.
   - Permisos: módulo `obra` («Seguimiento de encargos»), que ya tienen empleados y colaboradores. En el mapa de
     sincronización, como los partes de horas: con expediente, en el compartimento de ese expediente; sin
     expediente, en el del módulo (no llega a los equipos con acceso limitado). Un usuario limitado solo ve las
     tareas de sus expedientes.
   - Alta rápida desde: el expediente (pestaña Seguimiento), un paso del encargo («convertir en tarea»: el paso
     se marca hecho al terminar la tarea), un correo archivado, una nota del bloc y la propia pantalla de tareas.
   - Las anotaciones de clase «tarea» que ya existan en la agenda se quedan como están; en su ficha, botón «Pasar
     a tarea».
   - **Agenda:** fuente nueva `_tareas` (módulo `obra`): cada tarea con vencimiento o día previsto, marcable como
     hecha desde la agenda. En el dietario, las tareas terminadas ese día.
   - **Horas:** al apuntar un parte de un expediente se puede elegir la tarea; la tarea enseña horas apuntadas
     frente a previstas (`partes_horas.tarea_id`, opcional).
2. **Tablero.** Pantalla «Encargos → Tareas» con una columna por estado y tarjetas (título, expediente, persona,
   vencimiento, prioridad). Filtros por persona, expediente y «solo las mías». Se cambia de columna con botones en
   la tarjeta; además, arrastrando (arrastrar y soltar nativo del navegador, en un archivo de `static/`, sin
   librerías). Lo vencido, resaltado. Vista de lista para imprimir.
3. **Plan de la semana.** Pantalla «Encargos → Semana»: una fila por persona y una columna por día (lunes a
   viernes), con las tareas de ese día previsto y sus horas frente a la capacidad del día (la de la planificación,
   descontando festivos, ausencias y lo ya comprometido en la agenda con hora). Mover una tarea de día o de persona
   desde la propia pantalla. Aviso de días sobrecargados y de personas sin nada asignado. No sustituye a la
   planificación por encargos: la detalla.
4. **Ausencias con visto bueno (opcional).**
   - En «Datos del estudio», interruptor «Las ausencias necesitan el visto bueno de un socio». Apagado: todo sigue
     como hoy. Encendido: una ausencia apuntada por quien no es socio nace «solicitada»; un socio la aprueba o la
     rechaza (con nota); aviso en Inicio al socio y, resuelta, al solicitante.
   - `ausencias.estado` (aprobada, solicitada, rechazada; las existentes, aprobadas), `resuelta_por`,
     `resuelta_fecha`. **Solo las aprobadas** cuentan en la capacidad y en la planificación; las solicitadas se
     ven en la agenda con otro trazo.
   - Motivo nuevo «teletrabajo»: se ve en la agenda y no reduce la capacidad.
   - Saldo de vacaciones por persona y año (días del convenio, de `personal` si existe la ficha; si no, un dato
     editable): disfrutados, aprobados y pendientes.
5. **Recursos compartidos (solo si David lo pide en la ronda de definición).** `recursos` (nombre, clase: sala,
   vehículo, equipo) y reserva ligada a una anotación de la agenda (`agenda_recursos`). Aviso si dos reservas del
   mismo recurso se pisan.
6. **Producción del mes.**
   - `produccion (id, expediente_id, hito_id, mes, pct_avance, nota, usuario_id, creado)`, una fila por hito del
     estudio y mes. Módulo `honorarios`, por expediente.
   - Pantalla «Contabilidad → Producción del mes»: encargos en curso con el avance del mes anterior y una casilla
     para el de este. Propuesta de partida: horas apuntadas / horas previstas del hito, tope 100 %. Nunca se guarda
     sola.
   - Producido en el mes = honorarios del hito × (avance del mes − avance anterior). Informe por mes y por
     expediente: producido, facturado, cobrado y coste de las horas (coste hora de cada persona ese año), con
     **obra en curso** (producido y no facturado) y **facturado por adelantado**. Todo con `Decimal`.
   - Es información de gestión: no genera asientos. Al cierre del ejercicio se enseña como dato para la asesoría.
   - Alimenta los paneles de P12 y la rentabilidad por expediente.
7. **Subcontratos y pedidos.**
   - `subcontratos (id, expediente_id, tercero_id, concepto, importe_cent, fecha, estado, nota, documento_id)` con
     estado en (propuesto, contratado, terminado, anulado). Módulo `honorarios`, por expediente.
   - En el expediente («Presupuestos y facturación»): subcontratos con lo contratado, lo facturado por el proveedor
     (gastos con factura de ese proveedor y expediente, ligados al subcontrato desde «Gasto con factura» o desde
     la bandeja) y lo que queda. Comparación con el «externalizado» del presupuesto aceptado y % subcontratado
     sobre los honorarios.
   - Documento «Hoja de pedido» o «Encargo a colaborador» desde plantilla Word (`pedido.docx`, creada en
     `plantillas_ejemplo.py`), con los datos del expediente, el colaborador, el alcance, el importe y la forma de
     pago.
   - Aviso al apuntar una factura del proveedor que supere lo contratado.
8. **Demo y pruebas.** La demo gana tareas en varios estados, un plan de semana, una ausencia solicitada, avances
   de dos meses y un subcontrato con una factura. Pruebas de: estados y orden, permisos (colaborador solo ve las
   de su expediente), fuente de la agenda, capacidad del día, visto bueno de ausencias con el interruptor en los
   dos estados, producción calculada a mano y subcontrato con dos facturas.

## Esquema

Migraciones siguientes libres (M63 en adelante; M62 la usó P20): `tareas`, `tarea_comentarios`, `partes_horas.tarea_id`,
columnas de `ausencias`, motivo «teletrabajo», `produccion`, `subcontratos` y, si procede, `recursos` y
`agenda_recursos`. Todas las tablas, en `sync_mapa.py`; todas las rutas, con su módulo.

## Criterios de aceptación

- Una tarea creada desde un paso aparece en el tablero, en la agenda y en el plan de la semana, y al terminarla
  marca el paso.
- Con el interruptor encendido, unas vacaciones solicitadas no mueven la planificación hasta que se aprueban.
- La producción de un trimestre de la demo coincide con el cálculo hecho a mano, y producido − facturado da la obra
  en curso.
- Un colaborador con un expediente asignado ve y mueve sus tareas, y no ve producción ni subcontratos.
- Suite completa en verde; pantallas nuevas en `test_todas_las_pantallas`.

## Descartado (no hacer salvo que David lo pida expresamente)

- **Chat interno y muro de noticias:** con dos socios y algún colaborador no compensa; los chats de WhatsApp ya se
  archivan en el expediente (P8).
- **Pantalla de televisión con indicadores:** queda como modo de pantalla completa de los paneles, en P12.

## Fuera de alcance

Diagrama de Gantt por tareas (la planificación sigue siendo por encargo o por hito). Control de presencia con
dispositivos. Evaluación del desempeño.

## Estado (24/11/2026)

**Hecha** (rama `p18-tareas`, esquema M68–M72): las tareas 1, 2, 3, 4, 6, 7 y 8, y la 5 (recursos) no, porque David
no la pidió. Además, lo que P12 dejó esperando (producción y tareas en el panel), las tareas propias en la hoja del día
y la propuesta de tarea de Claude, decididos en la ronda de definición. Detalle, decisiones tomadas, lo pendiente de
confirmar y lo no verificado: «P18» en `docs/decisiones.md`. Pasos para probarla a mano: `docs/pruebas/tareas_equipo.md`.

## Ideas para después

- Que un colaborador pueda pedir vacaciones desde su propio equipo (hoy las ausencias no le llegan, porque llevan el
  motivo): haría falta separar lo que viaja (fechas y estado) de lo que no (el motivo).
- Una tarea que se repite (cada semana, cada mes), como las anotaciones de la agenda.
- En la ficha de la tarea, el historial de sus cambios de columna (hoy está en el historial de la fila).
