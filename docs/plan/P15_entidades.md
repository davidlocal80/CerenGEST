# P15 · Resto de entidades: personas físicas, economía personal e imputaciones

**Objetivo:** que David (y después otras personas) lleve en CerenGEST su actividad como autónomo y su economía
personal, cada una en su entidad, y que su parte de CEREN le llegue sola. Es la «fase 12» del plan original.

**Depende de:** P5 (crear y cambiar de entidad), P6 (cada entidad con sus claves) y P7. **Desbloquea:** nada.

Leer antes: `docs/requisitos.md`, «Tipos de entidad», «Reglas fiscales por apunte» (ingresos personales sin
factura) y la fila de `CUENTAS_David_2025` en «Punto de partida»; en `docs/decisiones.md`, «Fase 8» (130 y 100 de
cada socio) e «IRPF de los socios». Copia del Excel: `datos_prueba/CUENTAS_David_2025.xlsm`.

## Decisiones tomadas

- Cada persona es una entidad independiente, con su clave. Entre entidades no se mezclan datos.
- Tipo «persona física con actividad» (estimación directa), con un **ámbito de economía personal** en la misma
  entidad, separado de la actividad.
- CEREN publica al cierre de cada trimestre y del año la **imputación por socio** (rendimiento y retenciones
  atribuidos, los mismos datos del 184 y de «datos para el 130»); la entidad del socio la recibe como apunte **de
  solo lectura** que alimenta su 130 y su 100. Si un socio no lleva su contabilidad en CerenGEST, la recibe como
  informe.
- Las entidades de los socios importan su parte **por su NIF**.
- El 5 % de gastos de difícil justificación va en el 100, no en el 130.
- Los gastos de la vivienda afecta de un socio se llevan en su entidad (salen de CEREN en P7).
- El resto de entidades (familiares, empresa) está por definir: lista y quién accede a cada una.

## Ronda de definición con David

1. Lista de entidades además de CEREN y la suya, y tipo de cada una.
2. Si la economía personal se activa en todas las personas físicas.
3. Qué modelos presenta él como autónomo (303 propio, 130, 111) y con qué actividades.
4. Límite deducible de la mutualidad de cada año y cómo lo declara hoy.

## Tareas (alcance por defecto)

1. **Tipo de entidad «persona física».** Ya existe el valor en `entidad.TIPOS_ENTIDAD`. Al crearla: plan de cuentas
   y bolsas de partida propios (bancos y efectivo personales, sin socios), tipos de operación que apliquen (sin
   reparto a socios ni cierre con reparto) y menú adaptado. Cada apunte lleva **ámbito**: actividad o personal.
2. **Imputación desde la comunidad.**
   - En CEREN, al presentar el 303/111 de un trimestre o al cerrar el año: botón «Publicar imputación» que escribe,
     por socio, un archivo cifrado para él en la carpeta de exportaciones (o en la de sincronización):
     periodo, rendimiento atribuido acumulado, retenciones atribuidas, pagos a cuenta recibidos y huella de los
     datos. Cifrado con una clave que se deriva de un secreto compartido entre las dos entidades, acordado una vez
     («Vincular con la entidad de un socio»: se enseña un código en una y se escribe en la otra).
   - En la entidad del socio: «Traer imputación de CEREN» → fila en `imputaciones` (solo lectura; una nueva del
     mismo periodo sustituye a la anterior y deja historial) que alimenta las casillas correspondientes de su 130 y
     el resumen para su renta.
   - Sin entidad del socio: el mismo contenido como PDF.
3. **Modelos de la persona física.** 130 (con la actividad propia y la imputación de la comunidad; diseño de
   registro v1.2 ya leído en la fase 8), 303 propio si factura por su cuenta (reutiliza el de CEREN) y resumen
   anual de datos para el 100: rendimientos de actividades, gastos por las partidas del modelo, amortizaciones,
   vivienda afecta, mutualidad y colegiación, capital mobiliario, ganancias patrimoniales.
4. **Economía personal.** Grupos de gasto fijos, variables, compartidos y ocasionales; trasvases entre cuentas
   propias (sin efecto en ingresos ni gastos); gastos compartidos con su reparto; presupuesto y ahorro; panel
   anual con media y estimación mensual (como la hoja ANUAL).
5. **Ingresos personales sin factura**, cada uno con el tratamiento que propone CerenGEST y que la persona decide:
   dividendos e intereses (capital mobiliario, con su retención), ganancias del juego, venta de objetos (precio de
   compra y de venta), donaciones recibidas (fuera del IRPF; aviso del impuesto de donaciones), propinas, ahorros
   en metálico ingresados (trasvase desde efectivo).
6. **Vivienda afecta.** Mover aquí la pantalla y los datos de «Gastos de la vivienda» de CEREN: exportación desde
   CEREN e importación en la entidad del socio, una sola vez.
7. **Migración del Excel personal.** `cerengest/migracion_personal.py` para `CUENTAS_David_2025.xlsm` (hojas
   MENSUAL, ANUAL, AEAT, GRUPOS), con el mismo método que la de CEREN: propuesta por fila, informe con columna
   «Decisión», archivo de decisiones junto al Excel y comparación de totales con las hojas de resumen.

## Criterios de aceptación

- Con la demo: CEREN publica el 2T, la entidad del socio lo trae y su 130 del 2T lo incluye; cambiar un dato en
  CEREN y volver a publicar actualiza la imputación y deja historial.
- La imputación de un socio no se puede abrir desde la entidad del otro.
- Los totales migrados del Excel personal coinciden con sus hojas de resumen, o las diferencias están explicadas en
  el informe.
- Suite completa en verde.

## Fuera de alcance

Sociedades (Impuesto sobre Sociedades, PGC obligatorio). Presentar la renta. Consolidar entidades.

## Ideas para después

(vacío)
