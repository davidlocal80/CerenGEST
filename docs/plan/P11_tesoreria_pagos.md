# P11 · Tesorería, pagos y presupuesto anual

**Objetivo:** saber con antelación cuánto dinero habrá y qué impuestos tocará pagar, preparar los pagos a
proveedores en un archivo para el banco, y comparar lo previsto con lo real.

**Depende de:** P10 (vencimientos de cobro) y P7. **Desbloquea:** P12.

Leer antes: `docs/requisitos.md`, automatización 16 y «Controles automáticos» (provisión del 20 %);
`cerengest/recurrentes.py`, `bancos.py` y, en `docs/decisiones.md`, «IRPF de los socios (decidido)».

## Estado de partida

- Saldos de bancos y conciliación (la «fase 7» original), pendientes de cobro y de pago, IVA por trimestre en el resumen.
- `recurrentes.py` detecta proveedores que facturan cada mes o trimestre y su día habitual.
- Los gastos pendientes de pago no tienen vencimiento. Los proveedores no tienen IBAN.
- Acuerdo entre socios: CEREN les paga, a cuenta del beneficio, el equivalente al 20 % del beneficio.

## Tareas

1. **Previsión de tesorería.** Módulo `cerengest/tesoreria.py`, función pura `prevision(con, hasta)` que devuelve,
   por semanas (12) y por meses (6): saldo de partida de los bancos y, con su fecha esperada,
   - entradas: facturas por cobrar según su vencimiento (las vencidas, a la semana actual, marcadas como dudosas) e
     hitos pendientes con fecha prevista (los «cobros esperados» de P3C, tarea 6: misma función, no se repite);
   - salidas: gastos pendientes de pago según su vencimiento (`dias_pago` del proveedor, por defecto 30),
     facturas recurrentes esperadas (`recurrentes`), retiradas habituales de los socios (media de los últimos 6
     meses, como dato editable) e impuestos (tarea 2).
   Pantalla «Contabilidad → Previsión» con la tabla, el saldo mínimo previsto y su fecha, y aviso si baja de un
   colchón configurable. Cada línea se puede abrir para ver de qué sale. Todo es estimación: se dice en pantalla.
2. **Previsión de impuestos.** Para el trimestre en curso y el siguiente: 303 (con el borrador de `modelos`
   calculado a hoy, y lo pendiente de compensar), 111 y, en enero, los anuales sin pago. Fecha: día 20 del mes
   siguiente al trimestre (30 de enero para el cuarto). Para cada socio, **provisión del 20 %** del rendimiento
   atribuido acumulado menos lo ya pagado a cuenta (dato de `modelos.datos_130` y de sus cuentas de resultado),
   como información: no genera asientos.
3. **Pagos a proveedores por archivo.**
   - `terceros.iban` (ya existe desde P7: `remesas.validar_iban`) y `terceros.dias_pago`.
   - Pantalla «Pagos pendientes»: elegir gastos pendientes y fecha de pago → genera un archivo de transferencias
     SEPA (formato ISO 20022 `pain.001`, el que admiten los bancos españoles para transferencias) en la carpeta de
     exportaciones, para subirlo a la banca electrónica. CerenGEST no se conecta al banco ni paga nada.
   - Antes de programar: confirmar con David que BBVA y Arquia admiten subir ese archivo en sus cuentas, y validar
     el archivo generado contra el esquema oficial.
   - La remesa queda anotada (`remesas`, `remesa_lineas`, ya creadas en P7 con `clase` 'pago') como «preparada». Los gastos **no** se dan por pagados
     hasta que el movimiento aparece en el extracto: la propuesta de bancos reconoce la remesa por su importe total
     o por líneas y apunta los pagos.
4. **Presupuesto anual.** `presupuesto_anual (anio, tipo, importe_cent)` por tipo de gasto y de ingreso; botón
   «Proponer desde el año anterior». Pantalla con presupuesto, real acumulado, desviación y proyección a fin de
   año (real + media mensual del resto).
5. **Avisos.** En Inicio (solo con permiso de contabilidad): saldo previsto por debajo del colchón, impuesto del
   trimestre a menos de 15 días, pagos vencidos.

## Criterios de aceptación

- Prueba con una entidad de ejemplo: dos cobros con vencimiento, tres pagos, una recurrente y un 303 dan una
  previsión calculada a mano, semana a semana.
- El archivo de transferencias valida contra el esquema y su total coincide con los gastos elegidos.
- Importar después el extracto con el cargo de la remesa propone apuntar exactamente esos pagos.
- Suite completa en verde.

## Pendiente de confirmar

- Colchón mínimo de tesorería (por defecto, 3.000 €).
- Si los bancos del estudio admiten el archivo de transferencias (si no, la tarea 3 se queda en una lista para
  imprimir con IBAN, importe y concepto).

## Fuera de alcance

Conexión directa con bancos. Domiciliaciones de cobro. Financiación y préstamos más allá de lo de P7.

## Ideas para después

(vacío)
