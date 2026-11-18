# P17 · Agenda y dietario

**Objetivo:** una agenda del estudio que reúna sola todas las fechas que ya están en CerenGEST (entregas de los
expedientes, hitos, plazos, visitas, impuestos, vacaciones) y que además se pueda escribir a mano (reuniones,
recordatorios, tareas). Y un dietario: qué había y qué se hizo cada día.

**Depende de:** P2 (permisos y expedientes asignados) y P3 (fecha de entrega y responsable del expediente,
personas del estudio, festivos y ausencias). **Desbloquea:** nada; P9, P10, P11 y P13 le añaden fuentes.

**Dónde encaja:** se puede hacer en cuanto estén P2 y P3. Lo natural es después de P4.

## Idea central: la agenda no copia datos

Hay dos clases de cosas en la agenda:

1. **Fechas que ya viven en otro sitio** (la entrega de un expediente, un hito de facturación, un plazo de licencia,
   unas vacaciones). La agenda **las lee de su tabla de origen cada vez**; no guarda una copia. Así nunca hay dos
   fechas distintas para lo mismo. Desde la agenda se abre el origen y, si se tiene permiso, se cambia allí la
   fecha.
2. **Anotaciones propias de la agenda** (una reunión, una llamada pendiente, un recordatorio). Estas sí tienen su
   tabla.

Cada fuente de la primera clase es una función pequeña registrada en una lista. Cuando una fase posterior cree una
tabla con fechas, añade su fuente y aparece en la agenda sin tocar nada más.

## Estado de partida (16/11/2026)

- Fechas que ya existen en la base: `expedientes.fecha_visita`; `presupuestos.fecha_envio` y `validez_dias`
  (caducidad y aviso de «sin respuesta» a los 15 días, `presupuestos.pendientes_respuesta`); periodos de los modelos
  en `presentaciones`; facturas recurrentes esperadas (`recurrentes.faltan`).
- `hitos_facturacion` **no tiene fecha**: solo orden, nombre, porcentaje, importe y estado.
- Fechas que llegarán con otras fases: entrega y responsable del expediente, festivos y ausencias (P3); notas de
  reuniones y llamadas (P4); entregas (P8); plazos, trámites, visitas y pasos de obra (P9); vencimientos de cobro
  (P10); pagos e impuestos previstos (P11); jornada (P13); tareas de enero (P16).
- No hay ninguna pantalla de calendario.

## Qué se ve

Menú «Gestión → Agenda», con cuatro vistas del mismo contenido:

- **Mes:** cuadrícula de semanas (lunes a domingo). En cada día, hasta cuatro líneas y «+N más». Festivos
  sombreados. Arriba, quién está ausente esa semana.
- **Semana:** una columna por día con las horas de 8 a 20; lo que no tiene hora, en una franja superior.
- **Lista:** próximos 30 días (o el intervalo elegido), agrupados por día. Es la vista para imprimir y para el
  móvil.
- **Día (dietario):** todo lo de ese día en dos bloques. «Previsto»: lo que había en la agenda. «Hecho»: lo que de
  verdad quedó anotado ese día en CerenGEST (partes de horas, notas de expedientes, entradas del diario de obra,
  documentos generados, presupuestos enviados). Debajo, **la nota del día** de cada usuario: texto libre y
  personal.

Filtros (se recuerdan por usuario): persona, expediente, clase de evento y «solo lo mío». Cada clase de evento
tiene su color y una letra, para que no dependa solo del color. Los eventos pasados sin marcar como hechos salen
resaltados.

En **Inicio**, bloque «Hoy y próximos 7 días» con lo del usuario. En cada **expediente**, bloque «Agenda del
expediente» con sus fechas y un botón «Añadir a la agenda».

Sin librerías: cuadrícula con tabla y CSS, generada en el servidor. Sin arrastrar y soltar: para mover algo se abre
y se cambia la fecha.

## Fuentes (fechas que se leen de su origen)

| Fuente | Qué enseña | Fecha | Se cambia desde la agenda | Disponible |
|---|---|---|---|---|
| Entrega del expediente | «Entrega · E26_012 Vivienda en…», con su responsable | `expedientes.fecha_entrega` | Sí (cambia el expediente) | con P3 |
| Fin previsto según la planificación | Marca si va con retraso respecto a la entrega | calculada | No | con P3 |
| Hito de facturación | «Facturar hito: Proyecto básico (3.200 €)» | `hitos_facturacion.fecha_prevista` (nueva) | Sí | en esta fase |
| Presupuesto sin respuesta | «Llamar: presupuesto enviado hace 15 días» | envío + 15 días | No (se resuelve al aceptar o rechazar) | hoy |
| Presupuesto que caduca | «Caduca el presupuesto de…» | envío + validez | No | hoy |
| Visita al encargo | La visita inicial del expediente | `expedientes.fecha_visita` | Sí | hoy |
| Vacaciones y ausencias | «Miguel · vacaciones», de fecha a fecha | `ausencias` | Sí (ver más abajo) | con P3 |
| Festivos | Día sombreado con su nombre | `festivos` | En Configuración | con P3 |
| Impuestos | «Presentar 303 y 111 del 3T» y, en enero, los anuales; tachado cuando consta presentado | calendario fiscal | No | hoy |
| Factura recurrente que falta | «No ha llegado la factura de…» | día habitual | No | hoy |
| Reuniones y llamadas anotadas | Notas del bloc del expediente (solo en el dietario, bloque «Hecho») | `notas_expediente.fecha` | No | con P4 |
| Entregas hechas | En el dietario | `entregas.fecha` | No | con P8 |
| Plazos de licencias, visados y caducidades | Con su aviso previo | `plazos.fecha` | Sí | con P9 |
| Trámites por revisar | «Revisar: licencia en el Ayuntamiento de…» | `tramites.proxima_revision` | Sí | con P9 |
| Visitas de obra | Previstas (próxima visita del acta) y hechas (diario de obra) | `obra_diario`, actas | Las previstas, sí | con P9 |
| Cobros que vencen | «Vence la factura F26_031 (1.210 €)» | vencimiento | No | con P10 |
| Pagos previstos | Remesas preparadas y gastos que vencen | vencimiento | No | con P11 |
| Tareas del año | Lista de enero | 1 de enero | No | con P16 |

Calendario fiscal: día 20 de abril, julio y octubre y 30 de enero para los trimestrales; los anuales, en enero y
febrero. Las fechas se guardan en el archivo de límites del año (P16) o, hasta entonces, en una tabla del módulo
con el año y la fuente; si el día cae en sábado, domingo o festivo, se enseña el siguiente hábil. Solo se enseñan
los modelos que la entidad presenta.

## Anotaciones propias

Clases: reunión, visita, llamada, tarea, recordatorio, formación, otro.

Cada anotación tiene: título; fecha; todo el día o con hora de inicio y fin; fecha final si dura varios días;
lugar; nota; expediente (opcional); con quién (texto libre y, si se quiere, un cliente o proveedor de la lista);
personas del estudio que participan; repetición sencilla (ninguna, cada semana, cada mes, cada año, hasta una
fecha); aviso previo en días; estado (pendiente, hecha, anulada); y **quién la ve**:

- **solo yo**: privada del usuario que la crea;
- **participantes**: quien la crea y las personas del estudio que participan;
- **todo el estudio**: cualquier usuario con el módulo.

Reglas:
- Una anotación con expediente solo la ve quien puede ver ese expediente.
- Marcar «hecha» una reunión ligada a un expediente ofrece pasar el texto de la nota al bloc de notas del
  expediente (P4), para no escribirlo dos veces.
- Las anotaciones se corrigen y se anulan; no se borran (queda historial, como en el resto del programa).
- Una repetición se guarda una sola vez y se despliega al mostrar. Cambiar «solo esta vez» crea una excepción.

## Vacaciones y ausencias desde la agenda

- Se usan las tablas de P3 (`ausencias`, `festivos`); la agenda no crea otras.
- Cada persona con usuario puede apuntar y cambiar **sus** ausencias desde la agenda. Los socios, las de todos.
- Motivos: vacaciones, baja, formación, otro. A quien no es socio, las ausencias de otra persona se le enseñan solo
  como «Ausente», sin motivo.
- Como ya alimentan la capacidad de la planificación (P3), apuntar unas vacaciones mueve solas las fechas
  previstas de fin. Aviso al guardar: «Con estas vacaciones, la entrega de E26_012 queda con una semana de retraso».

## Avisos

- En Inicio: lo de hoy, lo atrasado sin marcar y lo que entra en su aviso previo.
- Al guardar una reunión: si cae en festivo, o si un participante está ausente ese día.
- Entrega de un expediente en una semana en la que su responsable está ausente.
- Dos anotaciones con hora que se pisan para la misma persona.
Son avisos; nada se bloquea.

## Permisos y sincronización

- Módulo nuevo **`agenda`** (se añade a la lista de módulos de P2 y al mapa de compartimentos de P6 al hacer esta
  fase). Perfiles de partida: socio y empleado, edición; colaborador externo, consulta; asesoría, sin acceso. (David,
  17/11/2026: empleados y colaboradores ven del expediente solo datos generales, horas y planificación, y agenda; ver P3B.)
- **Las fechas leídas de otro sitio heredan el permiso de su origen.** Una fuente solo se consulta si el usuario
  tiene el módulo del origen con nivel de consulta y, si la fecha es de un expediente, si puede ver ese expediente.
  Ejemplo: un colaborador ve la entrega, los plazos y las visitas de obra de su expediente, pero no los hitos de
  facturación (honorarios), ni cobros, ni impuestos.
- Cambiar desde la agenda una fecha de otro sitio exige el nivel de edición **del origen**, no el de la agenda.
- Compartimentos (P6): las anotaciones con expediente van en `exp:<id>:agenda`; las demás, en `mod:agenda`. Las
  notas del día y los filtros de cada usuario van en `mod:agenda` y solo se enseñan a su dueño.
- **Límite para colaboradores en su propio equipo:** reciben solo las claves de sus expedientes, así que ven las
  anotaciones ligadas a sus expedientes y no las generales del estudio. Para citar a un colaborador a una reunión,
  la reunión se liga a su expediente. Sus ausencias las apunta un socio.
- Las anotaciones «solo yo» son privadas en la aplicación, pero viajan cifradas con la clave del módulo: otro
  usuario con ese módulo no las ve en pantalla, aunque técnicamente su equipo las tiene. Decirlo en la ayuda de la
  pantalla.

## Salidas

- **Imprimir** la semana o la lista (hoja de estilos de impresión; sin generar archivos).
- **Exportar a calendario:** archivo `.ics` con lo que el usuario ve en el intervalo elegido (por defecto, de hoy a
  90 días), en la carpeta de exportaciones. Sirve para Outlook y para el móvil. Aviso: el archivo sale sin el
  cifrado de CerenGEST.
- **Calendario «CerenGEST» en Outlook clásico** (opcional, si David lo quiere): botón que vuelca la agenda del
  usuario a un calendario aparte de Outlook, de un solo sentido (de CerenGEST a Outlook), sustituyendo lo que
  hubiera en ese calendario. Usa la misma automatización de Outlook que P8; nunca toca el calendario principal ni
  envía convocatorias.

## Esquema (la siguiente migración libre)

```
ALTER TABLE hitos_facturacion ADD COLUMN fecha_prevista TEXT;
CREATE TABLE agenda_eventos (
    id            TEXT PRIMARY KEY,
    clase         TEXT NOT NULL CHECK (clase IN ('reunion', 'visita', 'llamada', 'tarea', 'recordatorio', 'formacion', 'otro')),
    titulo        TEXT NOT NULL,
    fecha         TEXT NOT NULL,                 -- AAAA-MM-DD
    fecha_fin     TEXT,                          -- si dura varios días
    hora_inicio   TEXT,                          -- HH:MM; NULL = todo el día
    hora_fin      TEXT,
    lugar         TEXT,
    nota          TEXT,
    expediente_id TEXT REFERENCES expedientes(id),
    tercero_id    TEXT REFERENCES terceros(id),
    con_quien     TEXT,
    visibilidad   TEXT NOT NULL DEFAULT 'estudio' CHECK (visibilidad IN ('privado', 'participantes', 'estudio')),
    repeticion    TEXT NOT NULL DEFAULT '' CHECK (repeticion IN ('', 'semanal', 'mensual', 'anual')),
    repite_hasta  TEXT,
    aviso_dias    INTEGER NOT NULL DEFAULT 0,
    estado        TEXT NOT NULL DEFAULT 'pendiente' CHECK (estado IN ('pendiente', 'hecha', 'anulada')),
    usuario_id    TEXT NOT NULL,                 -- quién la creó
    creado        TEXT NOT NULL,
    modificado    TEXT NOT NULL
);
CREATE INDEX agenda_eventos_fecha ON agenda_eventos(fecha);
CREATE INDEX agenda_eventos_expediente ON agenda_eventos(expediente_id);
CREATE TABLE agenda_participantes (
    evento_id  TEXT NOT NULL REFERENCES agenda_eventos(id),
    persona_id TEXT NOT NULL REFERENCES personas_equipo(id),
    PRIMARY KEY (evento_id, persona_id)
);
CREATE TABLE agenda_excepciones (               -- una repetición cambiada o anulada «solo esta vez»
    evento_id  TEXT NOT NULL REFERENCES agenda_eventos(id),
    fecha      TEXT NOT NULL,                    -- la fecha que tocaba
    anulada    INTEGER NOT NULL DEFAULT 0,
    nueva_fecha TEXT, nueva_hora_inicio TEXT, nueva_hora_fin TEXT, nota TEXT,
    PRIMARY KEY (evento_id, fecha)
);
CREATE TABLE agenda_notas_dia (
    usuario_id TEXT NOT NULL,
    fecha      TEXT NOT NULL,
    texto      TEXT NOT NULL,
    modificado TEXT NOT NULL,
    PRIMARY KEY (usuario_id, fecha)
);
CREATE TABLE agenda_preferencias (              -- filtros y vista preferida de cada usuario
    usuario_id TEXT PRIMARY KEY,
    filtros    TEXT NOT NULL                     -- JSON
);
CREATE TABLE agenda_calendario_fiscal (         -- hasta que exista el archivo de límites de P16
    anio INTEGER NOT NULL, modelo TEXT NOT NULL, periodo TEXT NOT NULL, fecha TEXT NOT NULL,
    PRIMARY KEY (anio, modelo, periodo)
);
```

La fecha prevista de un hito: se propone al aceptar el presupuesto si el hito está ligado a una fase con fecha
(P9) o a la entrega del expediente; si no, queda vacía y el hito sale en la agenda como «sin fecha» en una lista
aparte, no en el calendario. P11 usa esta misma fecha para la previsión de tesorería.

## Tareas

1. **Núcleo de la agenda.** `cerengest/agenda.py`:
   - `Evento` (dataclass): fecha, fecha_fin, hora_inicio, hora_fin, título, clase, origen (nombre de la fuente),
     origen_id, expediente_id, personas, módulo del origen, editable, estado, destino (ruta a la que lleva).
   - `FUENTES`: lista de funciones `fuente(con, desde, hasta, usuario) -> list[Evento]`. Cada una consulta su tabla
     acotando por fechas y aplicando ella misma el filtro de expedientes visibles (`usuarios.filtro_expedientes`).
   - `eventos(con, desde, hasta, usuario, filtros)`: recorre las fuentes cuyo módulo de origen tiene el usuario,
     añade las anotaciones propias (desplegando repeticiones y excepciones y aplicando la visibilidad), ordena y
     devuelve. Función pura respecto a la fecha de hoy (se le pasa), para poder probarla.
   - `dietario(con, fecha, usuario)`: previsto, hecho y nota del día.
   - `avisos(con, hoy, usuario)`.
   Una fuente cuya tabla aún no existe (fase posterior sin hacer) no se registra: cada fase añade las suyas.
2. **Fuentes disponibles al hacer la fase.** Como mínimo: entrega del expediente, fin previsto, hitos, presupuestos
   sin respuesta y que caducan, visita al encargo, ausencias, festivos, impuestos y recurrentes; y las de las fases
   que ya estén hechas. Las demás quedan anotadas en este archivo como pendientes de su fase.
3. **Anotaciones propias.** Alta, cambio, anulación, marcar hecha, repeticiones y excepciones, participantes,
   visibilidad. Formulario único que se abre desde la agenda, desde un día concreto y desde el expediente (con el
   expediente ya puesto).
4. **Pantallas.** `web/agenda_web.py` y plantillas `agenda_mes.html`, `agenda_semana.html`, `agenda_lista.html`,
   `agenda_dia.html`, `_agenda_evento.html`. Navegación anterior / siguiente / hoy. Los filtros se recuerdan por
   usuario en `agenda_preferencias` (no en `metadatos`, que es por equipo). Bloques en Inicio y en el expediente.
5. **Cambiar fechas de otro sitio desde la agenda.** Para las fuentes marcadas «sí»: el formulario llama a la
   función de negocio del origen (nunca escribe en su tabla directamente) y exige su permiso de edición.
6. **Ausencias desde la agenda**, con el aviso de efecto en la planificación.
7. **Avisos** en Inicio y al guardar.
8. **Salidas:** impresión y `.ics` (escrito a mano según el formato estándar de calendario, con identificadores
   estables por evento para que al volver a importar no se dupliquen). El calendario de Outlook, solo si David lo
   confirma.
9. **Permisos y sincronización:** añadir el módulo `agenda` a `usuarios.MODULOS`, a los perfiles, a
   `MODULO_DE_PREFIJO` y al mapa de compartimentos; pruebas de permisos de la fase.
10. **Demo:** la entidad de demostración gana reuniones, una visita, unas vacaciones, dos festivos y fechas de
    entrega y de hitos, para que la agenda no salga vacía.

## Pruebas

- Cada fuente con su tabla: aparece en el intervalo, no aparece fuera, respeta el expediente no visible.
- Repeticiones: semanal con fin, mensual en día 31, anual en 29 de febrero, excepción y anulación de una vez.
- Visibilidad: privada, participantes, estudio; con y sin expediente.
- Un colaborador con un expediente asignado ve su entrega, sus plazos y sus visitas, y ninguna fecha económica.
- Cambiar la entrega desde la agenda cambia el expediente y queda en el historial con el usuario.
- Impuestos: fecha que cae en sábado pasa al lunes; modelo presentado sale tachado.
- Dietario de un día con partes de horas, una nota de expediente y un documento generado.
- `.ics`: se vuelve a leer con un analizador sencillo de la prueba y coincide en número de eventos, fechas y horas.
- Todas las vistas en `test_todas_las_pantallas`.

## Criterios de aceptación

- En la demo, la vista de mes enseña a la vez entregas, hitos, una reunión, unas vacaciones, un festivo y el 303
  del trimestre, cada uno con su color y letra, y cada uno lleva a su origen.
- Ninguna fecha está guardada en dos sitios: cambiarla en el origen la cambia en la agenda sin más pasos.
- Apuntar una reunión desde un expediente lleva menos de seis campos.
- Un usuario limitado no ve en la agenda nada que no pueda ver en el resto del programa.
- Suite completa en verde.

## Pendiente de confirmar (valor por defecto entre paréntesis)

Respondido por David el 18/11/2026 (ver `docs/decisiones.md`, «P17: respuestas de David y cambios»): vacaciones sin
visto bueno; vistas de semana, 2 y 4 semanas, mes, trimestre y año; agenda en Google Calendar (que hace los
recordatorios); nota del día personal que se puede compartir; fechas de impuestos de la sede de la AEAT.


- ¿Las vacaciones necesitan visto bueno de un socio? (No: cada uno apunta las suyas y los socios las ven.)
- ¿Horario de la vista de semana? (De 8 a 20, de lunes a domingo, con sábado y domingo estrechos.)
- ¿Calendario «CerenGEST» en Outlook, además del archivo `.ics`? (No, hasta que David lo pida.)
- ¿La nota del día es personal o hay también una del estudio? (Personal.)
- ¿Recordatorios fuera de la aplicación (correo, móvil)? (No: solo avisos en Inicio y el `.ics`.)

## Fuera de alcance

Convocar reuniones por correo. Leer el calendario de Outlook o de Google hacia CerenGEST. Reserva de salas o
recursos. Avisos emergentes con el programa cerrado. Arrastrar y soltar.

## Fuentes pendientes de su fase (18/11/2026)

Hechas en P17: entrega y visita al encargo, fin previsto, hitos, presupuestos sin respuesta y que caducan, ausencias,
festivos, impuestos, facturas recurrentes y, en el dietario, notas del bloc, partes de horas, documentos y presupuestos
enviados. Quedan para la fase que crea su tabla (una función más en `agenda.FUENTES`): entregas hechas (P8); plazos,
trámites y visitas de obra (P9); cobros que vencen (P10); pagos previstos (P11); jornada (P13); tareas de enero (P16).
Si la fuente es de un expediente, su tabla va en `exp:<id>:<módulo>` y la ve también el colaborador en su copia.

## Ideas para después

- Calendario «CerenGEST» en Outlook clásico, si David lo pide (hoy: Google Calendar y el archivo `.ics`).
- Corregir la prueba de P6 `test_periodos_de_acceso`, que falla de vez en cuando si el cambio de permisos cae en el
  mismo milisegundo que el momento «antes» que toma la prueba (no es de P17; pasa sola y repetida).
