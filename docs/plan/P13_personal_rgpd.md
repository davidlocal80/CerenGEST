# P13 · Personal, nóminas, registro de jornada y protección de datos

**Objetivo:** tener listo el módulo de personal antes de la primera contratación (fichas, becarios, nóminas
importadas, registro de jornada) y cumplir con orden las obligaciones de protección de datos. Es la «fase 10» del
plan original, más la automatización 18.

**Depende de:** P2 (el módulo `personal` solo lo ven los socios) y P7. **Desbloquea:** nada.

Leer antes: `docs/requisitos.md`, módulo 11 y «Puntos de partida del módulo de personal».

## Reglas

- Las nóminas **no se calculan** en CerenGEST: se importan las de la gestoría o del programa de nóminas.
- Los datos de personal son los más sensibles de la entidad: módulo `personal`, compartimento propio (P6), nunca en
  paquetes de acceso de usuarios limitados, y fuera de los informes en archivo de P12.
- El registro de jornada no se puede modificar sin dejar rastro (obligación legal de conservarlo cuatro años).

## Ronda de definición con David

1. ¿Hay o habrá pronto empleados o becarios? (En 2025 hubo un becario con Seguridad Social de 11,42 €.)
2. ¿Quién calcula las nóminas y en qué formato las entrega (PDF, Excel)?
3. Convenio que se aplica (el estatal de ingeniería y oficinas de estudios técnicos, salvo que haya uno provincial).
4. Cómo quiere fichar la entrada y la salida (pantalla de CerenGEST, archivo desde el móvil).

## Tareas (alcance por defecto)

1. **Fichas de personal.** `empleados` enlazado a `personas_equipo` (P3): NIF, número de la Seguridad Social, fecha
   de alta y de baja, clase (empleado, becario), contrato o convenio de prácticas (documento adjunto en una carpeta
   de personal fuera de las de expedientes), jornada, categoría, salario bruto anual. Vacaciones y ausencias: las
   de P3.
2. **Becarios.** Alta, baja y días de prácticas por mes (cotizan a la Seguridad Social desde el 1/1/2024,
   remuneradas o no). Listado mensual de días para la gestoría.
3. **Nóminas importadas.** Por persona y mes: bruto, Seguridad Social a cargo del trabajador, retención de IRPF,
   líquido y Seguridad Social de la empresa. Entrada a mano o desde el archivo de la gestoría (el formato se decide
   al ver uno real). Operaciones guiadas nuevas: «Nómina del mes» (640 y 642 contra 465, 476 y 4751), «Pago de
   nóminas», «Pago de la Seguridad Social». Las retenciones del trabajo entran en el 111 (rendimientos del trabajo)
   y en el 190 (clave A): ampliar los borradores de `modelos` y sus pruebas.
4. **Coste de personal por expediente.** El coste hora de cada persona (P3) sale de sus nóminas reales cuando las
   hay.
5. **Registro de jornada.** `jornadas (id, persona_id, fecha, entrada, salida, pausa_min, nota, creado)`: fichar
   desde la cabecera de la aplicación («Entrar» / «Salir»), o corrección posterior que deja la anterior en el
   historial. Informe mensual por persona (para firmar) en PDF y exportación a Excel. Es independiente de los
   partes por expediente, pero se comparan: aviso si las horas apuntadas a expedientes superan las de jornada.
   Disparadores que impiden borrar.
6. **Protección de datos.**
   - Cláusula informativa en las plantillas de presupuesto y hoja de encargo (texto editable en «Datos del
     estudio»).
   - Registro de consentimientos y de la hoja de encargo firmada por cliente (`consentimientos (id, tercero_id,
     fecha, clase, documento_id)`).
   - Plazos de conservación por clase de dato, editables, con estos valores de partida: contabilidad y facturas,
     6 años; documentación de obra, 10 años desde el final de obra; presupuestos no aceptados, 2 años; personal,
     4 años. Lista anual «Datos que han superado su plazo» para que un socio decida.
   - Derecho de acceso: «Exportar todo lo de esta persona» (ficha, expedientes, documentos anotados, facturas) a
     una carpeta.
   - Supresión: un tercero sin operaciones contables ni expedientes en plazo se puede **anonimizar** (se sustituyen
     nombre, NIF y contacto; no se borra la fila). Lo que tiene asientos no se toca hasta que venza su plazo.
   - Documento «Registro de actividades de tratamiento» generado con los datos del estudio y la lista de
     encargados (Dropbox, la asesoría, la gestoría y Anthropic si se usa el lector), como plantilla Word.
   - Los plazos y textos legales son una propuesta de partida: decirlo en pantalla y pedir revisión a la asesoría.

## Criterios de aceptación

- Una nómina de ejemplo genera su asiento, entra en el 111 del trimestre y en el 190 del año, y el balance cuadra.
- El registro de jornada de un mes se exporta y no admite borrados.
- Un usuario que no es socio no puede abrir ninguna pantalla de personal (prueba de permisos).
- Anonimizar un cliente con facturas se rechaza con una explicación en llano.
- Suite completa en verde.

## Fuera de alcance

Cálculo de nóminas, contratos, comunicaciones a la Seguridad Social o a Hacienda.

## Ideas para después

(vacío)
