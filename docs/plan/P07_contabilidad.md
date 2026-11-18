# P7 · Pulido de la contabilidad

**Objetivo:** completar el diseño acordado el 15/11/2026 («Pulido de la contabilidad») en el orden que fijó David, y
añadir los libros e informes que espera una asesoría.

**Depende de:** P0. **Desbloquea:** P10, P11, P13, P15.

Leer antes: `docs/decisiones.md`, secciones «Contabilidad para no contables», «IVA por tipos…», «Años y cierre»,
«Migración de la contabilidad», «Fase 8» y «Pulido de la contabilidad»; y `docs/gastos_deducibles.md`.
Código: `operaciones.py`, `contabilidad.py`, `ejercicios.py`, `modelos.py`, `web/contabilidad_web.py`.

## Reglas de este bloque

- Pantallas para no contables: operaciones en llano, «entra / sale» por bolsas. Debe y haber, solo en la vista del
  asesor.
- Todo pasa por `operaciones.apuntar`; nada se borra; lo cerrado y lo presentado no se tocan.
- CEREN: comunidad de bienes, estimación directa simplificada, dos socios al 50 % (la participación se lee de cada
  socio, nunca se fija en el código). Sin docencia hoy: no hay prorrata.
- Lo que está «a confirmar con la asesoría» se hace con el valor por defecto indicado y queda ajustable.

## Orden de David (16/11/2026): puntos 1, 3, 5, 6, 2 y 4

### Tarea 1 · Resultado del año y balance (punto 1)

- En «Resumen y operaciones», bloque «Resultado de {año}»: ingresos, gastos y resultado, por meses y acumulado, con
  la columna del año anterior al lado; debajo, «Resultado fiscal» = resultado contable sin lo no deducible en el
  IRPF (usar `modelos.rendimiento_fiscal`, sin duplicar la regla). Los informes no cuentan la regularización del
  cierre (ya es así en `ejercicios`).
- Bloque «Balance de situación» a 31/12 del año elegido (o a hoy en el año en curso), abreviado del PGC de pymes:
  activo no corriente (inmovilizado menos amortización), activo corriente (clientes, Hacienda deudora, otros
  deudores, bancos y caja), patrimonio (fondo, aportaciones de socios, resultado del ejercicio, cuentas de
  resultado y retribución de socios), pasivo (proveedores, Hacienda acreedora, anticipos de clientes, cuentas
  corrientes con socios según su saldo, préstamos). Cada cuenta va a un epígrafe por su prefijo; una cuenta con
  saldo contrario al de su naturaleza cambia de lado (un cliente con saldo a su favor pasa al pasivo).
  **Debe cuadrar:** si activo ≠ patrimonio + pasivo se enseña la diferencia en rojo y las cuentas sin epígrafe.
- Módulo nuevo `cerengest/informes_contables.py` con `resultado_mensual(con, anio)` y `balance(con, fecha)`.
- Pruebas: con la migración de 2025 de la demo de contabilidad, el balance cuadra y el resultado coincide con
  `ejercicios.resultado`.

### Tarea 2 · Gasto con factura simplificado y tipo «Vehículo» (punto 3)

- Formulario de «Gasto con factura»: a la vista, proveedor, número, fecha, total, IVA, tipo de gasto y quién paga.
  El resto (varias bases, retención, justificante, socio titular, «lo asume el socio», no deducible, expediente,
  grupo de gasto, bien de inversión) en «Más opciones», plegado, que **se abre solo** cuando el tipo de gasto o el
  proveedor lo necesitan (profesional → retención; inversión → bien; ticket → justificante) o cuando se vuelve con
  un error en uno de esos campos.
- Tipo de gasto nuevo «Vehículo: combustible, reparaciones, seguro, peajes», cuenta `6295`. Por defecto: IVA
  deducible al 50 % (la otra mitad va al gasto) y no deducible en el IRPF; las dos cosas se pueden cambiar en el
  apunte («afectación exclusiva»). Aparcamiento y transporte público siguen en «Desplazamientos».
- Tabla única en el código, `operaciones.TRATAMIENTOS`, que liga **cada tipo de gasto** con: cuenta, % de IVA
  deducible por defecto, casillas del 303/390 (corriente o bien de inversión), deducible o no en el IRPF y su
  límite, y apartado de gastos del 184. Sustituye a los conjuntos sueltos (`NO_DEDUCIBLES`, `IVA_NO_DEDUCIBLE`,
  el reparto por naturaleza de `modelos._borrador_184`). Prueba: todos los tipos de `TIPOS_GASTO` tienen fila.
- Pendiente de la asesoría (no bloquea): si el vehículo es gasto de CEREN o de cada socio, y el kilometraje.

### Tarea 3 · Plan de cuentas por bloques (punto 5)

- Pantalla «Configuración → Plan de cuentas» con tres bloques: bancos y caja; socios (cuenta corriente 551x,
  resultado y retribución 557x, aportaciones 118x, con NIF, domicilio y participación); y el resto de cuentas en
  uso, por grupos del 1 al 7. Sustituye a «Bancos y socios».
- Alta de subcuentas colgando de una cuenta de tres cifras del PGC de pymes: archivo de referencia
  `cerengest/referencias/pgc_pymes.csv` (código de tres cifras, nombre, tipo), tomado del cuadro de cuentas del
  Real Decreto 1515/2007. Cambio de nombre siempre; desactivación solo de cuentas sin movimientos.
- En la pantalla, nota fija: una comunidad de bienes en estimación directa simplificada no está obligada al PGC; se
  sigue por decisión propia y porque es lo que espera la asesoría.

### Tarea 4 · Gastos de la vivienda fuera de CEREN (punto 6)

- «Gastos de la vivienda (socios)» sale del menú de la entidad comunidad de bienes. Los datos se conservan; la
  pantalla queda accesible desde la ficha de cada socio hasta que exista su entidad personal (P15), donde se
  moverá.
- En la bandeja de recibidos, los recibos de vivienda se marcan «de un socio» (eligiendo cuál) y no generan gasto
  de CEREN.

### Tarea 5 · Clientes y proveedores activos (punto 2)

- La lista enseña por defecto los **clientes activos**; botones «Todos los clientes» y «Proveedores», con columna
  activo / inactivo. Ficha común.
- Cliente activo en un ejercicio: tiene algún expediente que en ese ejercicio estaba entre aceptado (encargo) y
  terminado. Hace falta saber cuándo se aceptó y cuándo se terminó: `expedientes.fecha_encargo` y
  `expedientes.fecha_fin`, que rellena `cambiar_estado` (y la migración, con la fecha de respuesta del presupuesto
  aceptado y, si no, la de alta).
- Proveedor activo: alguna operación con él en el ejercicio o en el anterior, o saldo pendiente en cualquier
  sentido.
- Funciones en `terceros.py`: `clientes_activos(con, anio)` y `proveedores_activos(con, anio)`, con pruebas de los
  bordes (expediente aceptado un año y terminado dos después; proveedor sin operaciones pero con saldo).

### Tarea 6 · Tipos de operación que faltan (punto 4)

Cada uno como dice `convenciones.md` (entrada en `TIPOS`, `_Preparar`, pruebas de asiento, bolsas, deshacer, IVA y
modelos). Antes de programar las casillas, comprobarlas en las instrucciones vigentes del 303 y del 390.

| Tipo | Asiento y efecto |
|---|---|
| Factura rectificativa emitida (abono) | Serie R26_. Referencia a la factura original. Importes en negativo: menos 705, menos 477, menos 430 (y 473 si llevaba retención). IVA como modificación de bases y cuotas del devengado. Si la original estaba cobrada, queda saldo a favor del cliente. Afecta a 303, 390, 347 y libro de emitidas. |
| Factura rectificativa recibida | Referencia al gasto original. Menos gasto, menos 472, menos proveedor. IVA como rectificación de deducciones. Afecta a 303, 390, 347, 111/190 si llevaba retención, y libro de recibidas. |
| Cuota de préstamo | Alta del préstamo (entra dinero: banco contra 170/520). Cuota: capital (520) e intereses (662), sin IVA. |
| Intereses y comisiones a favor | Banco contra 769. Con retención si la hay (473). |
| Venta o baja de un equipo | Da de baja el bien y su amortización acumulada; diferencia con el precio a 771 (beneficio) o 671 (pérdida). Venta con IVA repercutido. Sustituye a «el resultado de una venta lo apunta el asesor». |
| Fianza entregada / recibida | Entregada: 260 (largo) o 565 (corto) contra banco. Recibida: banco contra 180 o 560. Devolución de cada una. Sin IVA ni efecto en resultados. |
| Multas, sanciones y recargos | Gasto 678, sin IVA, **nunca deducible**. |

### Tarea 7 · Libros e informes para la asesoría (añadido de la revisión)

- **Libro mayor:** por cuenta y periodo, con saldo acumulado línea a línea; desde cualquier saldo del resumen o del
  balance se llega a su mayor.
- **Balance de sumas y saldos** por periodo, con comprobación de que cuadra.
- **Número de asiento:** correlativo por ejercicio en la vista del asesor, calculado al mostrar (orden por fecha y
  hora de creación). No se guarda: con varios equipos sin conexión no puede ser un contador.
- **Exportar a Excel** (carpeta de exportaciones): diario, mayor, sumas y saldos, libros registro de IVA, bienes y
  amortizaciones. Con la función de celdas de texto de P1.
- **Bolsas a Excel:** botón que exporta el resumen de bolsas y, además, un archivo de nombre fijo
  (`<exportaciones>/bolsas_<entidad>.xlsx`) que se rehace al pulsarlo, para enlazarlo desde otros Excel.

### Tarea 8 · Registrar una presentación anterior

Para modelos presentados fuera de CerenGEST (los de 2025 y los de 2026 hasta la puesta en marcha): formulario con
modelo, ejercicio, periodo, justificante, fecha, resultado y, en el 303, cuota a compensar pendiente. Crea la fila
en `presentaciones` como «presentado», bloquea sus cuentas en ese periodo y alimenta las compensaciones de los 303
siguientes y el 390. No genera fichero ni asiento de pago (ya están en la contabilidad migrada).

### Tarea 9 · Partir los módulos grandes (al final, sin cambiar comportamiento)

`operaciones.py` → paquete `cerengest/operaciones/` (`tipos.py`, `preparar_ingresos.py`, `preparar_gastos.py`,
`preparar_socios_impuestos.py`, `iva.py`, `bienes.py`, `consultas.py`) con un `__init__.py` que reexporta los mismos
nombres. `modelos.py` → paquete `cerengest/modelos/` (un archivo por modelo y `comun.py`). Condición: **las
pruebas existentes pasan sin tocarlas**. Un commit por paquete, sin ningún otro cambio dentro.

### Tarea 10 · Remesas de cobro por domiciliación (petición de David, 18/11/2026)

Para cobrar a las comunidades de propietarios: un recibo por factura, de una vez, cargado en la cuenta de la
comunidad (respuestas de David). Nada sofisticado.

- Datos del cliente: IBAN validado, referencia del mandato SEPA y fecha de firma (sin mandato no entra en remesa).
- Datos de la entidad: identificador de acreedor SEPA (`ES` + dígitos de control + sufijo `000` + NIF, calculado)
  y cuenta de abono (un banco de la entidad).
- Pantalla «Remesas de cobro»: elegir facturas emitidas pendientes de cobro y fecha de cargo → archivo de adeudos
  directos SEPA básicos (ISO 20022 `pain.008.001.02`, esquema CORE, secuencia «única» `OOFF`) en la carpeta de
  exportaciones, para subirlo a la banca electrónica. CerenGEST no se conecta al banco.
- La remesa queda anotada como «preparada» en `remesas` y `remesa_lineas`, con columna `clase` ('cobro', 'pago') para
  que P11 añada las de pagos sin otra migración. Las facturas **no** se dan por cobradas hasta que el abono aparece
  en el extracto (se apuntan con el cobro de siempre).
- Pendiente de confirmar: que BBVA y Arquia tienen contratado el servicio de adeudos (lo pide el banco, no el
  archivo). Valor por defecto: esquema CORE y secuencia `OOFF`.

## Esquema

Migraciones (las siguientes libres): `expedientes.fecha_encargo`, `expedientes.fecha_fin`; cuentas nuevas con id
fijo (6295, 170, 520, 662, 769, 771, 671, 260, 565, 180, 560 si faltan); préstamos
(`prestamos (id, nombre, banco, fecha, capital_cent, cuenta)`); marca «de un socio» en `documentos_recibidos`.

## Criterios de aceptación

- El balance cuadra en la demo, en la entidad migrada de 2025 y tras cada tipo nuevo de operación (prueba que
  apunta una de cada y comprueba activo = patrimonio + pasivo).
- Un abono a un cliente del 2T sale en el 303 del 2T y reduce su 347.
- «Gasto con factura» se rellena con seis campos en el caso normal.
- Las pruebas de `tests/test_operaciones.py`, `test_modelos.py` y `test_modelo.py` no se modifican en la tarea 9.
- Suite completa en verde.

## Pendiente de confirmar (asesoría; valor por defecto entre paréntesis)

Vehículos (IVA 50 %, no deducible en IRPF, gasto de CEREN); resultado a las cuentas de los socios o a la 129
(a los socios, como hoy); prorrata de gastos comunes (se deduce entero); reparto de retenciones (por participación);
inversión del sujeto pasivo en el libro de emitidas (no se anota); amortización acelerada (no); coworking en el 347
(fuera).

## Fuera de alcance

Rectificativas de modelos a devolver o compensar. Migrar 2026 (cuando David traiga `CUENTAS_CEREN_2026.xlsx`; se
hace con `migracion_contable.py`, como 2025). Nóminas (P13). Importar facturas de la AEAT (P10).

## Ideas para después

- «Así queda» de un abono: la bolsa de clientes dice «nos pagan» aunque es un abono; un texto propio por tipo.
- Gasto de vehículo en operaciones internacionales: hoy deduce todo el IVA o nada (el 50 % solo en «Gasto con factura»).
- Retenciones de los intereses del banco (473): el 184 las suma a las de la actividad; separarlas (capital mobiliario).
- Reclasificar cada año la parte a corto plazo de un préstamo a largo (170 → 520).
