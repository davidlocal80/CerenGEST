# P9 · Seguimiento de proyecto y obra

**Objetivo:** llevar en CerenGEST lo que pasa en cada encargo después de aceptarlo: lista de pasos, plazos,
trámites y, en obra, el diario con visitas, órdenes, actas y certificaciones. Es la «fase 4» del plan original. Es
el módulo `obra`, el primero pensado para que entren colaboradores con acceso limitado.

**Depende de:** P2 (permisos por módulo y expediente) y P8 (carpetas, fotos, borradores). Para colaboradores en su
propio equipo, P6 parte B. **Desbloquea:** P12.

Leer antes: `docs/requisitos.md`, módulo 14 y automatizaciones 8, 10, 11, 12, 13 y 17.

## Reglas

- Todas las tablas de esta fase cuelgan de un expediente y pertenecen al módulo `obra` (ver el mapa de P6).
- Un colaborador ve aquí a las personas de la obra por `expediente_contactos`, no por la ficha de clientes.
- Las entradas del diario de obra **no se borran ni se reescriben**: se corrigen con una entrada nueva que cita a
  la anterior (como un libro de órdenes). Cada entrada lleva autor y fecha.
- Los textos que redacte Claude (actas) son borradores que una persona revisa; el envío al servicio es a petición y
  con aviso, como en el lector de facturas.

## Ronda de definición con David (antes del plan de la fase)

1. Qué quiere ver al abrir «Control de obra»: ¿lista de obras en marcha con su próxima acción?
2. Listas de pasos de partida por categoría (CEE, ITE-IEE, licencia, proyecto y dirección de obra…): propuesta de
   CerenGEST para que la corrija.
3. Modelo de acta de visita y de libro de órdenes que usa hoy.
4. Si lleva control económico de la obra (certificaciones) en todos los encargos o solo en algunos.
5. Datos que pide el seguro para la declaración anual de obras.

### Respuestas de David (19/11/2026)

- **Bloque propio:** el seguimiento es de todos los encargos, no solo de las obras: va en un bloque **«Encargos»** del
  menú, junto a Gestión, Contabilidad y Configuración (Control de encargos, Fotos de obra…), y en la pestaña
  «Seguimiento» del expediente. El módulo sigue siendo `obra` (código fijo) con el nombre «Seguimiento de encargos».
- Control de encargos: lista de encargos con su próxima acción, lo vencido arriba.
- Certificaciones: solo en las obras con «control económico» marcado.
- Plazos, trámites y visitas van a la **agenda** (y por ella a Google Calendar): sin .ics aparte.
- Acta de visita: plantilla propia de CerenGEST con el estilo del estudio.
- Listas de pasos de partida: las propuestas en el plan, aprobadas.

## Tareas (alcance por defecto)

1. **Lista de pasos por tipo de encargo.** Plantillas por categoría (`pasos_plantilla (id, categoria, orden, texto,
   fase)`), editables en «Datos del estudio». Al pasar un expediente a «encargo» se copian a
   `expediente_pasos (id, expediente_id, orden, texto, fase, hecho, fecha, usuario_id, nota)`. Se marcan en la
   ficha; se pueden añadir pasos propios.
2. **Plazos.** `plazos (id, expediente_id, clase, descripcion, fecha, aviso_dias, estado)` con clase en (licencia,
   visado, caducidad, entrega, requerimiento, otro). Avisos en Inicio y en el expediente desde `aviso_dias` antes.
   Botón «Llevar al calendario»: genera un archivo `.ics` con los plazos pendientes (se abre con Outlook); no se
   escribe en el calendario por automatización salvo que David lo pida.
3. **Trámites.** `tramites (id, expediente_id, organismo, asunto, estado, fecha_presentacion, numero_registro,
   proxima_revision, nota)`; lista «Trámites abiertos» con los que tienen la revisión vencida.
4. **Diario de obra.**
   - `obras (expediente_id PRIMARY KEY, fecha_inicio, fecha_fin_prevista, fecha_fin, contratista, importe_contrata_cent,
     estado)` con los datos de la obra en ejecución.
   - `obra_diario (id, expediente_id, fecha, clase, texto, corrige_a, usuario_id, creado)` con clase en (visita,
     orden, asistencia, incidencia, reunión, nota) y `obra_adjuntos (id, entrada_id, archivo, clase)`; fotos y
     audios en `<expediente>/05_Obra/Diario/AAAA-MM-DD/`.
   - Pantalla del diario: de lo más reciente a lo más antiguo, filtro por clase, alta rápida desde el móvil o el PC
     (fecha, clase, texto, fotos). Vista «Libro de órdenes y asistencias» (solo órdenes y asistencias, numeradas
     por fecha) lista para imprimir.
   - Disparadores que impiden cambiar o borrar entradas; corrección por entrada nueva.
5. **Acta de visita.** Desde una visita del diario: plantilla Word (`acta_visita.docx`) con fecha, asistentes
   (contactos del expediente), estado de la obra, órdenes dadas, fotos elegidas y próxima visita → PDF en la
   carpeta de obra. «Proponer redacción»: envía a Claude el texto de la visita (y, si se resuelve lo del audio en
   P4, su transcripción) para que proponga el cuerpo del acta, a petición y con aviso; el tope mensual del lector
   cuenta también aquí.
6. **Certificaciones (control económico).** `certificaciones (id, expediente_id, numero, fecha, importe_cent,
   acumulado_cent, nota)`; porcentaje ejecutado frente al importe de contrata; aviso si la obra supera el plazo o
   el importe. Solo si David lo confirma en la ronda de definición.
7. **Avisos de facturación por hitos.** Cada hito del expediente puede ligarse a un paso o a una fase («al entregar
   el básico»). Al marcar el paso, aviso en Inicio y en el expediente: «Toca facturar el hito X (importe)», con
   enlace a crear la proforma. No se crea sola.
8. **Obras firmadas para la RC.** `obras_rc (id, expediente_id, anio, pem_cent, fecha_visado, fecha_inicio,
   fecha_fin, coautoria_pct, clase_intervencion)`, propuesto desde la ficha y el diario; listado anual exportable a
   Excel con los datos que pida el seguro.
9. **Menú.** «Gestión → Control de obra» deja de ser un rótulo: lista de expedientes en estado «encargo» con su
   próxima acción (paso pendiente, plazo, trámite por revisar, última visita). Para un colaborador, solo los suyos.

## Criterios de aceptación

- En la demo: un expediente de dirección de obra con pasos, dos plazos, un trámite, cinco entradas de diario con
  fotos, un acta en PDF y dos certificaciones.
- Un usuario «Colaborador externo» con ese expediente asignado puede añadir entradas al diario y ver pasos y
  plazos; no ve honorarios, clientes ni contabilidad, ni otros expedientes (prueba de permisos).
- Una entrada del diario no se puede modificar ni borrar, ni desde la aplicación ni por la base.
- Suite completa en verde.

## Fuera de alcance

Mediciones y presupuesto de obra por partidas. Planificación de la obra (Gantt del constructor). Firma electrónica
de actas.

## Ideas para después

- Cambiar la fecha de un plazo o de una revisión de trámite arrastrándolo en la agenda (hoy solo desde la ficha).
- Transcribir el audio de la visita para el acta cuando se decida lo del audio de P4.
- Firma del acta también por el director de ejecución, si David lo quiere.
