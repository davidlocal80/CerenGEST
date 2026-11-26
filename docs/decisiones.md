# CerenGEST — decisiones (actualizado 13/11/2026)

Documento completo de requisitos: https://claude.ai/artifact/ASGrZWPxf7L8FNn8uieJuC

## Arquitectura
- Arquitectura B: base de datos local + scripts Python + interfaz como aplicación web local (se abre en el navegador, sin servidor externo). Excel queda para informes y exportaciones.
- Calculadora de honorarios (cambio 13/11/2026): se pasa a CerenGEST (antes iba a seguir en Excel). Debe reproducir HONORARIOS_2026_2.xlsx: plantillas de tareas por tipo, parámetros anuales, factores de complejidad y rendimiento, viajes, RC, externalizados, redondeo y fases de facturación.
- Documentos (presupuesto en PDF, hoja de encargo, más adelante memorias e impresos): plantillas Word editables por el estudio con huecos con nombre fijo; CerenGEST las rellena y Word las guarda en PDF.
- Planificación y Gantt: fuera de la fase 2; de momento sigue en Excel.
- Datos de desarrollo: por ahora se trabaja con datos ficticios; las importaciones reales (incluido el histórico de presupuestos desde 2013) se dejan para más adelante.
- Encargos plurianuales: un expediente puede durar varios años y una factura puede referirse a un expediente de otro año. El año del código (E25_…) solo indica el alta.
- Base de datos: SQLite cifrada con SQLCipher. Una base por entidad (CEREN, David, familiares, empresa…), cada una con su clave. Migrable a PostgreSQL si algún día se pasa a servidor.
- Sincronización: Dropbox (descartados Drive, OneDrive, Proton Drive y servidor en IONOS). En Dropbox solo hay diarios de cambios cifrados: una carpeta por usuario (sin límite de usuarios) y un archivo por dispositivo. Nunca se modifica un apunte, solo se añaden. Cada PC reconstruye su copia local cifrada al abrir y cada pocos minutos; foto consolidada mensual; año bloqueado al cierre.
- Detalle de la sincronización (implementado en la Fase 1):
  - Los cambios se capturan con disparadores y se escriben cifrados (AES-256-GCM) al sincronizar, en `<carpeta>/<entidad>/<usuario>/<dispositivo>.cglog`.
  - Conflictos: gana el cambio más reciente campo a campo (reloj HLC). Si dos equipos sin conexión crean el mismo código de expediente o cliente, se conservan los dos y se avisa para que se resuelva.
  - Un equipo nuevo se une con la clave de recuperación y reconstruye la entidad leyendo todos los diarios.
  - Se ignoran las copias en conflicto de Dropbox y se detectan líneas manipuladas o diarios recortados.
  - Pendiente: al cambiar la clave de la entidad hay que generar una foto consolidada con la clave nueva y empezar diarios nuevos.
- Altas y bajas de usuarios: al retirar un acceso se genera clave nueva y se vuelve a cifrar la entidad.
- Entidades autocontenidas y portables (pueden vivir fuera de Dropbox); exportación cifrada; copias automáticas 7 diarias / 4 semanales / 12 mensuales; exportación en abierto; clave de recuperación impresa.
- Imputaciones entre entidades: la CB (o una UTE) publica cada trimestre y al cierre una imputación por socio, que llega como apunte de solo lectura a su entidad (130 y 100).
- Seguridad: verificación en dos pasos obligatoria en Dropbox; certificado digital y clave de la API en el almacén de credenciales de Windows.
- Equipos: PCs Windows + Android (captura y consulta). Correo: Outlook clásico de escritorio.

## Fiscalidad y contabilidad
- Contabilidad de partida doble desde el inicio; PGC activable en el futuro (ninguna sociedad lo necesita hoy).
- Contabilidad para no contables (13/11/2026): cualquier empleado sin formación contable debe poder registrar movimientos. La interfaz no pide «debe» y «haber» ni códigos del PGC: se elige una operación en lenguaje llano («cobro de un cliente», «pago de un gasto con factura»…), la cuenta con un nombre sencillo («Banco», «Lo que nos deben los clientes»…) y el importe; CerenGEST genera el asiento. Los códigos PGC quedan por debajo, para el contable y los modelos fiscales.
- Tipos de entidad: comunidad de bienes; persona física con actividad (estimación directa) con ámbito de economía personal en la misma entidad.
- Emisión de facturas: aplicación gratuita Verifactu de la AEAT. El sistema NO emite facturas: las importa con el servicio web de consulta de registros VERI*FACTU.
- Facturas a administraciones: Facturae generado desde la factura ya emitida, firmado con AutoFirma y subido a FACe — pendiente de validar el encaje legal.
- Facturas recibidas: cadena de fuentes (XML de factura electrónica → consulta como destinatario en la AEAT → QR Verifactu → lector local → Claude por API, intercambiable y con tope de gasto mensual); siempre validación por un socio y entrada manual posible.
- Reglas por apunte: IVA e IRPF independientes (gasolina 50 % IVA / 0 % IRPF; gastos sin factura solo tesorería; docencia exenta y prorrata; suplidos y tasas; formación de socios; gastos por cuenta del socio a su cuenta corriente y, si procede, a su entidad).
- Cuadro de amortización conectado con facturas recibidas, 130, 100 y contabilidad.
- Ingresos personales sin factura (dividendos, juego, ventas de objetos, donaciones, propinas, ahorros) clasificados con su tratamiento propuesto.
- Impuestos: David revisa y presenta; el sistema prepara ficheros para la Sede (303, 390, 111, 115, 180, 190, 347, 184; 130 y datos del 100 por socio).
- Personal: fichas, becarios (cotizan desde 2024), registro de jornada desde el control horario; nóminas importadas de gestoría o programa de nóminas al principio.

## Automatizaciones elegidas (cuestionario 13/11/2026; ~5 h/semana)
- Carpetas al presupuestar y paso a Encargos con estructura por tipo; correos de Outlook al expediente; fotos de obra al proyecto; nombres y versiones.
- PDF de presupuesto; recordatorio de presupuestos sin respuesta; estadísticas por procedencia.
- Checklist por tipo de encargo; plazos de licencias y visados; estado de trámites; actas de visita desde voz y fotos; facturar por hitos.
- Cobros pendientes; previsión de tesorería e impuestos; obras firmadas para la RC; protección de datos; rentabilidad.
- Impresos colegiales por fase; hojas de encargo.

## Interfaz
- Aplicación web local: un acceso directo arranca un pequeño servidor Python solo en 127.0.0.1 y abre el navegador. Funciona sin internet.
- Menú lateral por áreas, selector de entidad arriba, búsqueda global y fichas con pestañas.
- Tecnología: HTML generado en el servidor con htmx (sin compilación ni frameworks pesados).

## Ficha de datos generales del expediente (añadido 13/11/2026)
- Cada encargo o proyecto tiene una ficha única con los datos que luego alimentan planos, memoria, presupuesto e impresos de colegios y ayuntamientos. Se teclean una sola vez.
- Bloques: promotor(es) y representante (vinculados a Terceros); técnicos con su papel (proyectista, DO, DEO, coordinador de seguridad), titulación y nº de colegiado; emplazamiento (dirección, municipio, CP, referencia catastral, coordenadas); datos de la obra (tipo de intervención, uso, plantas, superficies, PEM, plazo); urbanismo (clasificación, calificación, ordenanza, parcela).
- Campos propios configurables por tipo de encargo.
- Cada dato tiene un nombre fijo (p. ej. `promotor.nombre`, `obra.pem`) que usan las plantillas de documentos.
- Algunos datos cambian según la fase (PEM del básico frente al de ejecución): se guarda su historial por fase.
- Autocompletar desde la referencia catastral con el servicio web público del Catastro.
- Salidas: plantillas Word para memoria y hoja de encargo; impresos PDF rellenables de colegios y ayuntamientos; datos para el cajetín de los planos.
- Planos en AutoCAD: el cajetín será un bloque con atributos cuyas etiquetas coinciden con los nombres de campo (p. ej. PROMOTOR_NOMBRE). CerenGEST exporta los datos del expediente y una rutina AutoLISP los vuelca en los cajetines del dibujo. Probar con un plano real del estudio.
- Técnicos: catálogo propio (internos y colaboradores habituales) con titulación, colegio y nº de colegiado; en cada expediente se eligen y se les asigna su papel.
- Impresos de colegios y ayuntamientos: David los irá dejando en datos_prueba/ para estudiar cómo rellenarlos.

## Datos de partida (copias en datos_prueba/)
- CUENTAS_CEREN_2025.xlsx: 65 facturas a 52 clientes en 2025.
- HONORARIOS_2026_2.xlsx: calculadora, registro, planificación, partes de horas (pendiente de pulir).
- CUENTAS_David_2025.xlsm: formato de autónomo + economía personal.

## Orden de construcción
1. Núcleo · 2. Presupuestos, expedientes, horas, carpetas, PDF de presupuesto y hoja de encargo · 3. Archivo · 4. Seguimiento de proyecto y obra · 5. Facturas emitidas · 6. Facturas recibidas · 7. Bancos y contabilidad · 8. Clasificación fiscal y modelos · 9. Paneles · 10. Personal y nóminas · 11. Facturae · 12. Resto de entidades.
Objetivo enero 2027: fases 1 y parte de la 2, en paralelo con los Excel durante el primer trimestre.

## Horas de referencia: estimaciones baja y alta (13/11/2026)
- David prefiere no usar las fórmulas de horas de sus plantillas: en cada presupuesto quiere ver las horas de la estimación baja y de la alta y elegir una, un valor intermedio o unas horas propias.
- Dos modos de presupuestar: por tipo de encargo (superficie, uso, tipología, intervención y factores) o por horas (se introducen directamente las horas de documentación y de dirección de obra).
- El importe definitivo del presupuesto lo fija el estudio antes de imprimirlo (las horas y el precio calculado son referencias); de él salen el documento, el IVA y los hitos. Fijado el importe, CerenGEST muestra las horas de dedicación rentables (para cubrir costes y con el beneficio objetivo) y las compara con las apuntadas.
- Estimación baja en cerengest/estimacion_baja.py (pruebas en tests/test_estimacion_baja.py); estimación alta en cerengest/estimacion_alta.py.

## Estimación del PEM (13/11/2026)
- El PEM se estima con el método del estudio: partidas de superficie × módulo (distribuida ~1.700 €/m², no distribuida ~1.100, rehabilitación ~1.100, demolición ~100; porches al 50 %). Módulos editables por año.
- Los costes de referencia de los colegios NO entran en la estimación: se muestran aparte, como comparación (desviación en %). COACYLE (Ávila, Burgos, Segovia, Soria, Valladolid): CRC = MBC del Catastro del municipio × Ct × Ci. COAL (León, Palencia, Salamanca, Zamora): Pu = Pb × a × b (Pb = 820 €/m² desde 2026), sin distribuir al 50 %, reformas × 0,6; visa sin más comprobaciones con ±10 %.
- Módulos del Catastro: Anexo II de la Resolución de 27/10/2025 (valores de referencia 2026), en cerengest/referencias/catastro_modulos_2026.csv. Hay que actualizarlo cada año.
- Módulos de PEM consolidados (13/11/2026): cada partida usa por defecto la mediana de varias fuentes normalizadas a PEM €/m² de hoy (Emedos 1T 2025 actualizado con el IPC, módulos por calidades de CYPE, ofertas de constructoras pasadas a PEM, guías de costes 2026 y los módulos que usaba el estudio; para garajes y rehabilitación, también las proporciones de COACYLE y COAL). Vivienda unifamiliar aislada: básica ~1.140, media ~1.450, alta ~2.020 €/m²; no distribuida ~740; rehabilitación ~1.100. Fuentes en cerengest/referencias/costes_referencia.json, a revisar cada año (nuevo Emedos, IPC definitivo).
- Horquilla del PEM (13/11/2026): el estimador da, además del valor central (mediana), una horquilla razonable (primer a tercer cuartil de las fuentes) y los extremos (mínimo y máximo). Las partidas con módulo escrito a mano no se mueven.
- Costes reales de obras: se pueden apuntar en cualquier momento, también a posteriori (pantalla «Costes de obras» o desde el expediente). Cada obra (oferta, adjudicación o liquidación; PEM, contrata o contrata con IVA) se pasa a PEM €/m², se actualiza con el IPC y cuenta como una fuente más de su tipología y calidad.

## Tipo de encargo y plantillas del estudio (13/11/2026)
- Al crear un expediente, el tipo de encargo se elige de un desplegable: Edificación, CEE, ITE-IEE, Licencias, Urbanismo, Informes, Docencia, Concursos, BREEAM y Otros. La lista se cambia en «Estudio» (añadir, renombrar, dejar de ofrecer). La calculadora mantiene sus tipos detallados (CEE_PISO, PROYECTO_DO…); cada uno pertenece a una categoría, que se deduce de su código. Los expedientes que ya existían reciben la categoría a partir de su tipo.
- Plantillas de presupuesto y hoja de encargo rehechas a partir de los modelos del estudio (impresos/E25_*.docx y E23_135): Courier New 9, cabecera del estudio con logo (plantillas/logo.jpeg), CLIENTE, CONCEPTO, CONDICIONES, HONORARIOS por fases, FORMA DE PAGO (con IVA y total de cada pago) y firma. No se usa la firma escaneada: se firma a mano o digitalmente.
- Facturas: no hay plantilla, porque las emite la aplicación Verifactu de la AEAT. El modelo F24_061 sirve para saber qué datos importar (número, expediente, cliente y NIF, concepto, base, IVA, suplidos y total).

## Facturas proforma y menú por áreas (13/11/2026)
- CerenGEST emite facturas proforma (no facturas): serie propia PF26_xxx, sin QR ni leyenda VERI*FACTU, con el aviso «sin validez fiscal», la maqueta de la factura del estudio (F24_061) y el IBAN. Se crean desde un hito de facturación (o sin hito) y se guardan como registro de control interno, como aconseja la AEAT. Al cobrar, la factura real se emite en la aplicación de la AEAT y su número se anota en la proforma, que queda «sustituida» y su hito «facturado».
- De momento no se imprimen las facturas reales con plantilla propia (pendiente de confirmar con la asesoría si convertiría a CerenGEST en sistema de facturación).
- Menú lateral en tres áreas: Gestión (expedientes, presupuestos, clientes, horas; control de obra en fase 4), Contabilidad (asientos; facturas, bancos e impuestos en sus fases) y Configuración (datos del estudio y tipos de encargo, calculadora y tarifas anuales, técnicos, equipo y coste hora, costes de obras; personal y nóminas en fase 10).

## Contabilidad para no contables (13/11/2026)
- Decidido A + B + C:
  - A. Operaciones guiadas, como la columna «tipo» del Excel (factura emitida, cobro, gasto con o sin factura, traspaso, reparto a socios, aportación o préstamo de socio, pago de impuestos). Se escriben el total, el IVA y la retención; CerenGEST desglosa y genera el asiento de partida doble por dentro.
  - B. Todo se presenta como «entra / sale» por bolsas (bancos: entra/sale; clientes: nos deben/nos pagan; Hacienda: debemos/nos debe; gastos e ingresos: gastado/ganado). El asiento normal solo se ve si se pide (para la asesoría).
  - C. En la fase 7: importar los movimientos del banco y clasificar cada uno eligiendo el tipo de operación, emparejándolo con las facturas importadas.
- La pantalla actual de asientos manuales se sustituirá por A + B.
- Hecho (14/11/2026), A + B: Contabilidad → «¿Qué ha pasado?» con 12 operaciones (factura emitida, cobro, dinero del cliente para tasas, tasa pagada por el cliente, gasto con o sin factura, pago de gasto pendiente, traspaso, retirada y aportación de socio, 303 y 111). Cada formulario enseña las cuentas hechas y «Así queda» por bolsa antes de apuntar; «Deshacer» apunta el asiento inverso. Bancos y socios se dan de alta en Configuración (cada uno con su subcuenta 572x / 551x). Gastos de la actividad exenta: su IVA no se deduce y va al gasto. El libro diario con debe y haber queda como «vista del asesor».
- Pendiente de revisar con la asesoría: prorrata del IVA de los gastos comunes (se deduce entero de momento) y el reparto de las retenciones soportadas entre los comuneros.

## IVA por tipos, bienes de inversión, buscador y presupuestos enviados (14/11/2026)
- La comunidad tributa en estimación directa simplificada. Cada socio se da de alta con su participación (David y Miguel, 50 % cada uno); CerenGEST avisa si no suman el 100 %. La participación servirá para repartir resultados, retenciones y amortizaciones.
- El IVA de cada factura emitida o recibida se guarda desglosado por tipo (base, %, cuota, deducible, bien de inversión). De ahí salen el 303 por trimestre, el resumen anual para el 390 (devengado por tipos; deducible separado en corrientes y bienes de inversión) y los libros registro de facturas emitidas y recibidas (Contabilidad → «IVA por tipos y libros»). Si las cuentas 472/477 no cuadran con las facturas (ajustes manuales del asesor), se avisa.
- «Gasto con factura» admite varios tipos de IVA: una base por tipo; la retención se calcula sobre la suma de las bases y, si se escribe el total, se comprueba.
- Bienes de inversión (equipos informáticos, programas, mobiliario, instalaciones, útiles): se dan de alta solos al apuntar el gasto. Amortización con la tabla de estimación directa simplificada (26, 26, 10, 10 y 30 % como máximo), por días. Los de hasta 300 € sin IVA se amortizan enteros el primer año (límite 25.000 €/año). Las amortizaciones de cada año se apuntan con un botón (asiento 681 / 281x a 31/12) desde «Bienes y amortizaciones». Una baja deja de amortizar desde su fecha; el resultado de una venta lo apunta el asesor.
- El asiento manual del asesor admite varias líneas, con un ayudante que desglosa IVA y retención.
- Clientes y proveedores se eligen con un buscador (nombre, NIF o población, sin importar tildes) en lugar de desplegables. Al crear un expediente se puede dar de alta un cliente nuevo; si su NIF ya existe, se avisa en vez de duplicarlo.
- La calculadora se abre desde la cabecera del expediente («Nuevo presupuesto»). Al marcar un presupuesto como enviado se guarda el documento que de verdad se envió: el PDF generado en ese momento, uno ya generado o el archivo retocado a mano. Queda en la carpeta del expediente y enlazado a la versión.

## Años y cierre del ejercicio (14/11/2026)
- La base de cada entidad es multianual: todos los años conviven en el mismo archivo y no se empieza nada nuevo en enero. Expedientes, clientes, proveedores y técnicos se conservan siempre. Bancos, clientes, Hacienda y socios arrastran su saldo; gastos e ingresos se cuentan por año. Tarifas de la calculadora y módulos del PEM, por año.
- El cierre es siempre manual (Contabilidad → «Cierre del ejercicio»), nunca automático el 31/12: en enero aún llegan facturas de diciembre, amortizaciones, modelos del 4T y ajustes del asesor.
- Al cerrar, CerenGEST:
  - avisa de lo que suele olvidarse (amortizaciones sin apuntar, IVA de las cuentas que no cuadra con las facturas, 303 sin apuntar y facturas sin cobrar), que hay que marcar como revisado;
  - apunta a 31/12 la regularización: gastos e ingresos a la 129;
  - reparte el resultado entre los socios según su participación (129 → cuenta corriente 551x de cada uno; el céntimo del redondeo, al último). Sin socios, el resultado queda en la 129;
  - bloquea el año y todos los anteriores.
- Requisitos para cerrar: el año ha terminado, los anteriores con movimientos ya están cerrados y las participaciones suman el 100 %.
- Reabrir exige escribir el motivo. Se reabre del último año cerrado hacia atrás. Deshace los asientos del cierre con su asiento inverso (nada se borra). Esos asientos no se pueden deshacer sueltos desde Movimientos.
- Cierres y reaperturas quedan en un historial. Ambos se sincronizan con el resto de equipos.
- Si llegan gastos o ingresos de un año ya cerrado (de otro equipo que estaba sin conexión), el año se marca «revisar»: hay que reabrirlo y volver a cerrarlo.
- Lo «gastado/ganado» de un año cerrado se sigue viendo: los informes no cuentan la regularización.
- Pendiente de confirmar con la asesoría: si prefieren dejar el resultado en la 129 en lugar de pasarlo a las cuentas corrientes de los socios.

## Migración de la contabilidad desde el Excel (14/11/2026)
- `cerengest/migracion_contable.py` pasa cada fila de la hoja CONTABILIDAD a su operación (factura, cobro, tasa, gasto con o sin factura, traspaso, retirada o aportación de socio, 303, 111, plazos de una compra) y compara el resultado con el Excel: saldos a 31/12, IVA por trimestre e ingresos del año.
- Las filas dudosas se importan con la propuesta más razonable y quedan en el informe (exportaciones/), con una columna «Decisión». Lo que no tiene tratamiento claro va a la 555 «Partidas pendientes de aplicación».
- Las decisiones tomadas para filas concretas se guardan junto al Excel (`<excel>.decisiones.json`, en datos_prueba/, fuera de git). Así la migración se puede repetir y da siempre lo mismo.
- Cobros sin factura (decidido): todo el dinero que cobra CEREN va al libro diario; nunca a un Excel aparte. Cada cobro sin factura se clasifica:
  - cobro de más de un cliente → saldo a su favor; su devolución lo salda;
  - subvenciones (Kit Digital) → cuenta 740, sin factura ni IVA;
  - dinero facturado por los socios a título personal que entra en una cuenta de CEREN → CEREN se lo debe a los socios según su participación; el ingreso va a la entidad de cada socio;
  - movimientos personales de los socios sin dinero de CEREN (su propio IVA) → no se importan en CEREN;
  - provisiones para tasas → «Dinero del cliente para tasas»; anticipos de honorarios → llevan IVA y necesitan factura;
  - honorarios cobrados sin factura → se importan como ingreso (705) a la espera de emitir la factura o de regularizarlo con la asesoría.
- Fallo corregido: el 303 y el 111 de un trimestre ya no cuentan el pago del trimestre anterior, que cae dentro de él.
- Gastos «g david» / «g miguel» (decidido): son facturas a nombre de CEREN que paga y asume por entero un socio; CEREN no le debe nada. El gasto es de CEREN (resta en el resultado y su IVA se deduce) y lo pagado queda como aportación de ese socio (cuenta 1181 David, 1182 Miguel), no como deuda. Esas cuentas están en la contabilidad y en el libro diario, pero no en el resumen de bolsas (decidido). «Gasto con factura» tiene la casilla «Si lo paga un socio, lo asume él».
- Gastos sin factura (decidido):
  - colegio (COAL, COACYLE, COAVA), seguros (ASEMAS, RC) y visados están a nombre de cada socio, y los contratos de Ionos, Finetwork, Dropbox y licencias también, pero los paga CEREN: son deducibles y quedan anotados a nombre de ese socio;
  - donaciones (cuenta 678): no deducibles;
  - comidas: gastos de representación (6291), no deducibles sin factura;
  - compras pequeñas sin ticket: no deducibles; comisiones del banco: deducibles (justifica el extracto);
  - tasa del CEE de final de obra: la asume CEREN y no va en la factura; tasa propia (631), deducible.
- Gastos a nombre de un socio: en «Gasto con factura» y «Gasto sin factura» se puede indicar a nombre de qué socio está el documento. Lo paga CEREN y es gasto de CEREN; es solo informativo y no cambia el reparto. Pendiente de confirmar con la asesoría cómo se refleja en el 184 y en el IRPF de cada socio.
- «No deducible en el IRPF»: casilla en los gastos (las donaciones siempre). Cuenta en el resultado contable, pero no restará en los modelos (fase 8).
  - Titulares cuando el concepto no lo dice: Ionos, ASEMAS, COAVA (y su lista de peritos), Finetwork y las licencias, a nombre de David; los visados, seguramente de David; el COAL, seguramente de Miguel. Dropbox (factura desde Irlanda) no se sabe: queda como gasto de CEREN.
- Inversiones de 2025 (decidido): CYPE (licencias perpetuas pagadas a plazos), el PC y el móvil se declararon a Hacienda como gasto entero del año, con su IVA deducido como gasto corriente. La migración los deja así, aunque lo correcto sería amortizarlos. Desde 2026, CerenGEST propone amortizar las compras de más de 300 € sin IVA. Pendiente de preguntar a la asesoría: amortización acelerada de empresa de reducida dimensión.
- IRPF de los socios (decidido): cada socio presenta su propio 130, distinto porque los dos tienen actividad fuera de CEREN. Por acuerdo entre ellos, CEREN les paga lo que le habría tocado de impuestos si fuera una sociedad (el 20 % del beneficio), a medias y a menudo con retraso, como complemento del sueldo. Contablemente es una retirada de cada socio a cuenta del beneficio, no un gasto ni un impuesto de CEREN.
- Saldo inicial de 2025 (decidido): los 4.606,24 € de «IRPF pendiente» del Excel son lo que CEREN debía a los socios por ese acuerdo a 31/12/2024; van a las cuentas de los socios, a medias, y no al fondo de la comunidad.
- Cuentas de los socios (decidido): cada socio tiene dos cuentas.
  - Cuenta corriente (551x), como la del Excel: lo que adelanta o cobra por CEREN, préstamos y devoluciones. A 31/12/2025, David debe 394,07 € a CEREN y CEREN debe 1.193,30 € a Miguel.
  - Retribución y resultado (557x): sueldos, pagos a cuenta (también los del IRPF), lo que CEREN les debía por ese acuerdo y, al cerrar el año, su parte del beneficio.
  - «Reparto o retirada de un socio» va a la de resultado; con la casilla «Es un préstamo o la devolución de algo que adelantó», a la corriente.
- Reparto del resultado (decidido): siempre por la participación (a partes iguales entre David y Miguel). Los gastos a nombre de un socio no lo cambian.
- Gastos sin factura no deducibles (decidido): donaciones, comidas sin factura y compras sin ticket son gasto de CEREN no deducible. Restan en el resultado contable, pero no en el IRPF. No pueden quedar fuera de la contabilidad, porque el dinero salió del banco.
- Resumen de Contabilidad: cada socio sale en dos bolsas, «cuenta corriente» (nos debe / le debemos) y «retribución y resultado» (repartido a cuenta del beneficio / beneficio pendiente de cobrar). Hasta que se cierra el año, lo repartido no tiene enfrente el beneficio: se le abona al cerrar.
- Resumen de Contabilidad por año: un selector muestra las bolsas a 31/12 del año elegido. En la bolsa «retribución y resultado» de cada socio sale lo cobrado ese año (sueldos, repartos y pagos del IRPF; no los préstamos).
- Más filas de 2025 decididas:
  - las tasas pagadas por error en 2024 y devueltas en 2025 → ingreso extraordinario (778);
  - el bizum de 15 € de Miguel → devolución al cliente de la F25_044 de lo que pagó de más;
  - Cliente del expediente E25_049: los 1.053 € y los 800 € de provisión están pendientes de facturar y van a «Anticipos de clientes» (438), que cuenta en la bolsa de clientes. No son ingreso hasta que se facture; el IVA se devenga al cobrar, así que hay que emitir la factura.

## Fase 5: facturas emitidas y proformas (15/11/2026)
- Todavía no se emite con la aplicación VERI*FACTU de la AEAT. El certificado es de representante (uno de los socios); los dos deberían poder entrar, cada uno apoderado.
- Proforma → factura:
  - la proforma lleva retención (por defecto 15 % si el cliente es persona jurídica);
  - si se cobra antes de facturar, «Cobro de una proforma» lo apunta como anticipo (438) y avisa de que el IVA ya se ha devengado;
  - «Apuntar su factura» rellena la «Factura emitida» con los datos de la proforma y, al guardarla, enlaza proforma, hito y factura y aplica el anticipo;
  - deshacer la factura lo devuelve todo a como estaba.
- Contabilidad → «Facturas emitidas»: facturas del año con lo cobrado, lo pendiente y su proforma; proformas pendientes de facturar y avisos de lo cobrado sin factura.
- Extensión de Chrome «CerenGEST → AEAT» (extension_chrome/):
  - en «Nueva factura» de la aplicación de la AEAT, el botón «Rellenar desde CerenGEST» rellena destinatario, serie y número, descripción (empieza por el código del expediente), línea con IVA, retención, anticipos, suplidos (en «Otros gastos») y pago por transferencia;
  - no emite ni guarda: lo hace la persona;
  - lee de CerenGEST (127.0.0.1) con una clave propia del equipo; si la AEAT cambia el formulario, no rellena nada y lo dice.
- Probado en la aplicación real con un cliente inventado, sin guardar: la AEAT calcula sola la retención, suma «Otros gastos» al total sin IVA (1.000 + 210 − 150 + 29,10 = 1.089,10) y pone el vencimiento a 60 días. El número de factura lo rellena con ceros a 8 cifras («00000001»).
- La aplicación tiene dos opciones ocultas para cargar una factura desde XML (una en formato UBL), sin botón visible. No se usan: no están documentadas.
- Pendiente:
  - importar las facturas emitidas desde la AEAT (servicio web de consulta con certificado) cuando haya facturas;
  - confirmar con la asesoría que rellenar la factura con la extensión no convierte a CerenGEST en sistema de facturación.
- Numeración (decidido 15/11/2026):
  - facturas F26_001, F26_002… (serie «F26_» en la AEAT) y rectificativas R26_001… (serie «R26_»), las dos creadas en la aplicación de la AEAT sin «Rellenar con ceros»; F26_ es la serie por defecto;
  - sin ceros, la AEAT no propone número: lo escribe CerenGEST (la extensión), con 3 cifras, a partir de las facturas apuntadas;
  - la serie solo se elige con el botón «Series» de la AEAT; si no está puesta la correcta, la extensión no rellena nada;
  - la fecha de expedición la fija la AEAT (la del día);
  - cada enero hay que crear en la AEAT las series del año (F27_, R27_).
- Por qué hacen falta controles: según la normativa, la numeración tiene que ser correlativa dentro de cada serie, y la FAQ de la AEAT admite cambiarla con el año. La AEAT rechaza la misma factura enviada dos veces (mismo emisor, número y fecha), pero no consta que avise si se repite el número en otro día. Por eso:
  - CerenGEST avisa en «Facturas emitidas» de los números repetidos o que faltan en la serie;
  - la importación desde la AEAT (pendiente) cruzará lo emitido con lo apuntado;
  - costumbre: emitir siempre con la extensión y apuntar la factura en CerenGEST justo después.
- Proformas: numeración P26_001 (antes PF26_…; las anteriores conservan su número).
- Datos del emisor: la aplicación de la AEAT los toma de «Mis datos», que aún está vacío. La extensión los rellena con los datos del estudio de CerenGEST solo si están vacíos; al emitir con «Actualizar datos de emisor en Mis Datos» marcado, quedan guardados en la AEAT.
- Concepto de la proforma y de la factura: CerenGEST lo propone a partir del hito o fase (nombre y % de los honorarios), de la descripción del presupuesto, del título y el emplazamiento del expediente y del presupuesto («Según presupuesto E26_001 del …»). Se puede retocar.
- Número de pedido: en la ficha del cliente, «Exige nº de pedido en la factura». La proforma lo pide y lo añade al concepto («Pedido nº …»); sin él no deja crearla.
- La extensión rellena también el contacto del emisor (si está vacío) y del cliente, y en el pago la observación «Indique el número de factura en el concepto». El botón está abajo a la izquierda (a la derecha está la ayuda de la AEAT).
- Seguridad de la extensión: su clave no es la clave de la entidad ni sirve para descifrarla. Es una clave aparte de este equipo, que solo permite leer las proformas pendientes y los datos de una (cliente, concepto, importes), únicamente mientras CerenGEST está abierto y desde este mismo equipo (127.0.0.1). Las páginas web no pueden usarla: piden una cabecera propia que el navegador no les deja enviar a otro sitio. Se puede cambiar en cualquier momento («Cambiar la clave»).
- Líneas de la factura: casi siempre una. Alguna vez se desglosa en dos o tres para aclarar al cliente qué y cuánto se le factura. La proforma admite hasta 3 líneas opcionales (descripción e importe): la base es su suma y el concepto queda como descripción general. La extensión añade un producto/servicio por línea en la AEAT, y la plantilla de ejemplo de la proforma las muestra (la plantilla propia del estudio necesita el bucle `{%tr for l in proforma.lineas %}` para mostrarlas).

## Fase 6: facturas y tickets recibidos (15/11/2026)
- Las facturas llegan por todas las vías: PDF por correo, papel, alguna electrónica y los portales de suministros, de los que a menudo no se descargan.
- Rutas de cada equipo: Configuración → «Este equipo». Se guardan en %APPDATA%\CerenGEST\equipo.json, no se sincronizan y, si no se configuran, se usan las de siempre. Son: datos, sincronización (Dropbox), recibidos (Dropbox), carpetas de expedientes, plantillas, copias y exportaciones.
- Bandeja: Contabilidad → «Facturas y tickets recibidos».
  - Los documentos se suben, o se dejan en <recibidos>/Entrada (también desde el móvil) y se recogen con un botón.
  - Se archivan en <recibidos>/FR_AAAA_nT/ (FR_2026_1T, FR_2026_2T…: el trimestre de la fecha de la factura), sin duplicados: los repetidos van a Entrada/Repetidos. Al llegar, el trimestre es el de la fecha leída (o el del día); al validar, pasan al de la fecha con la que se apunta el gasto. Los archivados antes por años se ordenan solos al abrir la bandeja (15/11/2026).
  - Se validan con el documento al lado: el gasto se apunta enlazado al documento.
  - Cada proveedor se propone como en su última factura (tipo de gasto, pagador, socio…).
  - Si el gasto se deshace, el documento vuelve a estar por revisar.
- Justificante de cada gasto: factura, ticket con el NIF de CEREN, ticket sin él (el IVA no se deduce) o recibo sin IVA.
- Comidas (ver docs/gastos_deducibles.md):
  - comida con clientes (6291): el IVA no se deduce; lo que pase del 1 % de lo facturado en el año queda como no deducible;
  - comida en viaje de trabajo (6292): en efectivo no es deducible; con pago electrónico, hasta 26,67 €/día por persona (53,34 € si se pernocta fuera), y el exceso no es deducible.
- Vivienda afecta de un socio (Contabilidad → «Gastos de la vivienda»):
  - metros y fecha de afectación;
  - recibos con su parte deducible (suministros: 30 % de la parte afecta; inmueble: la parte afecta);
  - resumen anual por socio para su IRPF;
  - no es gasto de CEREN.
- Lector local (cerengest/lector.py), de lo más fiable a lo menos:
  - XML Facturae y UBL: datos exactos, con el IVA por tipos;
  - QR de VERI*FACTU, en el PDF o en la foto: NIF, número, fecha y total, con enlace para cotejar la factura en la AEAT;
  - texto del PDF por reglas: NIF del proveedor (sin tomar el de CEREN), número, fecha, base, IVA, retención y total, con aviso si la base y el IVA no dan el total.
  - Las fotos solo se leen por su QR; el texto de una foto queda para Claude. Si el proveedor leído no existe, se ofrece darlo de alta. Botón «Leer de nuevo».
  - Librerías: pypdf, pypdfium2, Pillow y zxing-cpp.
- Pendiente: adjuntos de Outlook (fase 3).
- Facturas recurrentes que faltan (cerengest/recurrentes.py):
  - con el historial de gastos, detecta los proveedores que facturan cada mes o cada trimestre y su día habitual. Se agrupan por proveedor o, si no lo hay (los migrados del Excel), por la primera palabra del concepto;
  - exige importes estables (±30 %) y excluye desplazamientos, gasolina, comidas y donaciones;
  - si ha pasado el día habitual más una semana y no está la factura del periodo, avisa en la bandeja y en Inicio, solo de los últimos 4 meses;
  - cada aviso se puede ignorar («No avisar»).
  - Con los datos de 2025 detecta como mensuales Artilugio, Finetwork, Ionos, O2 y Pepephone.
- Lector con Claude (cerengest/lector_claude.py), último recurso para fotos de tickets sin QR y PDF escaneados:
  - solo a petición de un socio en cada documento («Leer con Claude», con confirmación): el documento sale del ordenador; nunca automático;
  - dos formas intercambiables, elegidas en «Este equipo» (equipo.json, sección «lector», sin sincronizar):
    - Claude Code instalado en el equipo: «claude -p» sin conversación, solo con la herramienta Read y en la carpeta del documento; usa la suscripción;
    - API de Anthropic (modelo claude-opus-5-5, esfuerzo bajo, salida JSON con esquema): la clave se guarda en el almacén de credenciales de Windows (keyring), nunca en la base, en equipo.json ni en Dropbox;
  - tope mensual de la API por equipo (5 € por defecto; se compara con lo gastado en dólares, aprox. 1–3 céntimos por documento). El uso se anota en la tabla uso_lector (M20), sincronizada;
  - la respuesta pasa por las mismas comprobaciones que el lector local: nunca toma el NIF de CEREN como proveedor, avisa si las bases y el IVA no suman el total, si el destinatario no es CEREN y de las dudas que indique Claude. Lo leído es siempre una propuesta que se revisa.

## Operaciones internacionales (15/11/2026)
- CEREN está en el ROI. Compra sobre todo servicios de la UE (y algún bien) e importa equipos de medición, fotográficos y electrónica de Reino Unido y Japón.
- Pantalla propia (Contabilidad → «Operaciones internacionales») para no complicar el gasto corriente; las operaciones van a la contabilidad, a los libros registro, al 303 y al 390 y, las de la UE, al 349. Código: cerengest/internacional.py.
- Cuatro operaciones:
  - Compra a la UE (bienes o servicios): inversión del sujeto pasivo. Factura sin IVA; se apunta el IVA español a la vez en 477 (devengado) y 472 (deducible). Casillas 10-11 y 36-37 (38-39 si es bien de inversión). 349 con clave A (bienes) o I (servicios). Exige NIF-IVA con prefijo; XI (Irlanda del Norte) solo para bienes. Avisa si el NIF-IVA no se ha comprobado en VIES o salió no válido.
  - Servicio de fuera de la UE (UK, Japón, EE. UU.): inversión del sujeto pasivo, casillas 12-13 y 28-31; no va al 349.
  - Importación en dos pasos, porque los documentos llegan por separado: (1) factura del vendedor sin IVA: el bien o gasto por su precio en euros; (2) despacho de aduana: el DUA (IVA de importación, casillas 32-33 o 34-35, deducible solo con DUA a nombre de CEREN) y la factura del transportista (aranceles y comisión con IVA español, más coste del bien). Si el bien es de inversión, aranceles y comisión se dan de alta como bien aparte con el mismo coeficiente. Aviso de importaciones sin DUA.
- En actividad exenta (docencia) se devenga el IVA y no se deduce: va al gasto.
- Moneda extranjera: importe en la moneda y tipo de cambio (1 € = x), o lo cargado en euros. La diferencia de cambio al pagar se calculará en la fase 7.
- Las compras pendientes de pagar se pagan con «Pago de un gasto pendiente», cada una a su proveedor (vendedor y transportista por separado).
- Esquema M21: régimen de cada línea de IVA (interior, ue_bienes, ue_servicios, isp_extranjero, importacion) y tabla comprobaciones_vies (respuesta guardada como prueba).
- La pantalla de IVA muestra las casillas del 303 por trimestre. Libro de recibidas: régimen y cuota devengada junto a la deducible; las de inversión del sujeto pasivo no se anotan en el de emitidas (pendiente de confirmar con la asesoría).
- Proveedores extranjeros: NIF-IVA de la UE con su prefijo (pone el país solo) o país en la ficha (GB, JP…). VIES: consulta al servicio REST de la Comisión Europea, solo con el NIF del proveedor (sin el de CEREN, así que no da número de consulta).
- Desde la bandeja de recibidos, si el proveedor es de otro país, se lleva el documento al formulario internacional; al apuntar queda validado y archivado en su trimestre.
- Fuera por ahora: compras de hasta 150 € con IVA cobrado en la web (ventanilla única de importación, sin DUA), pendiente de la asesoría; fichero del 349 (fase 8).

## Fase 7: bancos (15/11/2026)
- Bancos de CEREN: BBVA CEREN (cuenta acabada en 7503), Arquia y BBVA tasas (tarjeta prepago para tasas, sin IBAN en su extracto).
- Formatos (cerengest/extractos.py): Norma 43 de cualquier banco y Excel de BBVA (Histórico de movimientos, Últimos movimientos) y de Arquia. Los Excel se reconocen por los nombres de sus columnas.
  - El Norma 43 de BBVA no trae ordenante ni beneficiario; el Excel «Histórico de movimientos» sí (y las observaciones, con números de factura): es el preferido.
- Importar (Contabilidad → «Bancos: importar y apuntar»):
  - el banco se reconoce por el IBAN (o, en Norma 43, por entidad, oficina y cuenta); la primera vez se elige y se recuerda. Las tarjetas sin cuenta en el extracto, eligiendo el banco;
  - cada movimiento tiene una clave estable (fecha | importe | orden entre los del mismo día e importe) y un id derivado de ella: los extractos solapados, o el mismo periodo en Norma 43 y en Excel, no duplican; si el nuevo trae más datos, se completan. Dos equipos que importen el mismo extracto generan las mismas filas;
  - se comprueba que los saldos encadenan y el archivo se guarda en <recibidos>/Extractos/<banco>/.
- Propuestas para cada movimiento (cerengest/bancos.py), de lo más seguro a lo menos: ya apuntado (operación de ese banco con el mismo importe y fecha ±6 días: lo migrado o apuntado a mano no se duplica) · cobro de factura (por su número en el texto o por el importe) o de proforma · pago de gasto pendiente (en otra moneda, con diferencia de cambio) · factura en la bandeja de recibidos · regla aprendida · socio que aporta o retira · impuesto 303/111 del trimestre por su importe · traspaso entre bancos · comisiones (626) y Seguridad Social (642).
- Las «nóminas» de BBVA son retiradas de los socios (decidido): si el texto nombra a un socio, a ese; «A FAVOR DE VARIOS», repartida por la participación. La Seguridad Social de 11,42 € es de un becario.
- Se apunta con un clic o abriendo el formulario relleno (fecha, importe y banco). Lo apuntado desde el formulario enseña una regla (patrón del ordenante o del concepto, y si entra o sale) para proponerlo igual la próxima vez.
- Un movimiento puede tener varias operaciones (reparto entre socios) y una operación, varios movimientos (traspaso). Si se deshace la operación, el movimiento vuelve a estar por apuntar. «Ignorar» para lo que no se apunta.
- Diferencia de cambio: «Pago de un gasto pendiente» con «Salda la factura» en una compra en otra moneda: se cancela lo pendiente y la diferencia con lo cargado va a 668 o 768.
- Conciliación por banco: saldo del último movimiento importado frente al de la contabilidad ese día; lo «sin explicar» descuenta lo que queda por apuntar.
- Esquema M22: bolsas.iban, extractos, movimientos_banco, movimiento_operaciones, reglas_banco; cuentas 668 y 768.

## Fase 8: modelos de la AEAT (15/11/2026, primera parte)
- Modelos de CEREN: 303 y 390 (IVA), 111 y 190 (retenciones a profesionales), 349 (compras a la UE), 184 (entidad en atribución de rentas) y 347. No hay 115 ni 180: el coworking es un servicio con IVA, no un alquiler con retención. Sin docencia: no hay prorrata.
- El 130 y el 100 son de cada socio y van en sus cuentas personales (fase 12). CEREN les dará los datos de su parte (rendimiento y retenciones atribuidos), los mismos que el 184. El 5 % de gastos de difícil justificación va en el 100, no en el 130.
- Manuales leídos (sede de la AEAT, diseños de registro vigentes): 303 (DR303e26v101, 2026), 390 (dr390e2026), 349 (Orden HAC/174/2020), 347, 111 (v1.8), 115, 130 (v1.2), 180, 184 (2025) y 190 (2025).
  - Autoliquidaciones (303, 111, 130): fichero de longitud fija con cabecera <T...><AUX>, páginas <T30301000>…, importes de 17 posiciones (15 enteros y 2 decimales) y N delante de los negativos. Se importan en el formulario de la sede, que enseña la vista previa antes de firmar.
  - Informativas (349, 347, 184, 190): registros de 500 posiciones (tipo 1 declarante, tipo 2 detalle), ISO-8859-1, mayúsculas sin tildes. Se presentan por TGVI online, que valida antes de firmar.
- Flujo (decidido): borrador (calculado con la contabilidad y enseñado como el impreso, con comprobaciones) → autorizar (un socio lo revisa; se guarda una copia fija con su huella) → fichero (solo de la copia autorizada; si los datos cambian, hay que volver a autorizar) → presentado (justificante de 13 cifras y fecha; se apunta el pago o la compensación).
- Lo presentado no se toca (decidido): una vez presentado un modelo, ningún asiento con fecha de su periodo puede tocar sus cuentas (303: 472 y 477; 111: 4751), ni para deshacer. Lo comprueba contabilidad.registrar_asiento. Las correcciones van al periodo abierto o a una complementaria.
- 303: casillas 01-46 desde las líneas de IVA; 120 con las facturas emitidas sin IVA; 110/78/87 con lo pendiente de compensar de los 303 anteriores (por trimestre declarado, no por fecha). Resultado: domiciliar o ingresar; negativo, a compensar (4709) o, en el 4T, devolución (4700, y «Devolución de Hacienda» al cobrarla).
- 111: retenciones de los profesionales que nos facturan (casillas 07-09), con el nº de perceptores.
- 349: un registro por proveedor y clave (A o I); exige NIF-IVA válido y que cuadre con la casilla 10 del 303.
- Datos fiscales nuevos: epígrafe IAE, persona de contacto y representante (Datos del estudio); NIF y nombre completo de cada socio (Bancos y socios). Esquema M23: presentaciones.
- 390 (resumen anual): el diseño oficial (dr390e2026) se convierte en una tabla de campos (cerengest/disenos/aeat_390.json, comprobada: cada página suma su total) y un escritor genérico rellena constantes, casillas y campos especiales. Páginas 1, 2, 2 bis, 3, 4, 6 y 7 (sin régimen simplificado ni sectores diferenciados). Devengado y deducible por tipo y origen; resultados de los cuatro 303 (95), compensación del ejercicio anterior (85), cuotas pendientes generadas en el año (662), resultado del 4T a compensar o devolver (97/98), volumen de operaciones y bases del IVA no deducible (232). Avisa si algún 303 del año no está presentado. La clave de actividad (A03, profesional) se enseña para comprobarla.
- 190 (resumen anual de retenciones): un registro por profesional (clave G; subclave 01 al 15 %, 03 al 7 %) con su percepción y retención, y la provincia sacada de su código postal (obligatorio). Comprueba que cuadra con los cuatro 111 presentados.
- 184 (entidad en atribución de rentas): registro de la entidad con la clave D (estimación directa simplificada, actividad profesional, epígrafe IAE), ingresos, gastos deducibles desglosados por naturaleza (personal, consumos, tributos, arrendamientos, reparaciones, profesionales, suministros, financieros, amortizaciones, otros) y rendimiento neto previo; clave K con las retenciones soportadas (473). Un registro por comunero (NIF, nombre, domicilio y provincia, % de participación) con su rendimiento minorado en el 5 % de provisiones y gastos de difícil justificación (máx. 2.000 € por socio, que se declara aparte) y sus retenciones. Lo no deducible en el IRPF (donaciones, exceso de comidas, sin justificante) no cuenta como gasto; los gastos imputados a un socio se le cargan a él. Avisa si el ejercicio no está cerrado. No bloquea cuentas: lo que cierra el año es el cierre del ejercicio.
- Datos para el 130 de cada socio (pantalla de modelos): lo que le corresponde de CEREN, acumulado del 1 de enero al final de cada trimestre, en las casillas 01, 02, 03 y 06. El 130 lo presenta cada socio en sus cuentas personales (fase 12).
- 347 (operaciones con terceros): por cliente (clave B) y proveedor (clave A) con NIF, las facturas IVA incluido que pasan de 3.005,06 € en el año, con su desglose por trimestre y la provincia por el código postal. Fuera: operaciones con otros países (349, importaciones), gastos sin factura y todo lo que lleva retención, porque ya está en un 190 (decidido): las compras a profesionales (en el nuestro) y las ventas en que el cliente nos retiene (en el suyo). Base: RGAT art. 33.2.i (operaciones ya incluidas en declaraciones específicas) y consultas DGT V2201-17, V0190-21, V0923-23 y V0462-24. También fuera los tickets sin el NIF de CEREN (art. 33.2.a: no consta el destinatario) y los suplidos (no son operaciones nuestras). Cobros en efectivo de más de 6.000 € de un mismo cliente, aparte. La marca del 347 en el 390 usa este mismo cálculo.
- Corregir lo presentado (decidido): lo que se pueda apuntar en el periodo abierto (una factura de gasto que llega tarde) va allí. Si hay que corregir el periodo presentado, se abre a propósito «para rectificar» con un motivo, que queda anotado: solo entonces se desbloquean sus cuentas. Se corrige, el borrador sale como rectificativa (303: casilla 70 con lo ya ingresado y 71 con la diferencia; marcas de rectificativa y justificante anterior en la página 3), complementaria (111: casilla 29 y justificante anterior) o sustitutiva (390: marca y justificante; informativas: «S» y número de la declaración anterior). Al registrarla se paga solo la diferencia (operación con referencia «2026-2T-R1»), la anterior queda sustituida en el historial y el periodo se vuelve a cerrar. Se puede cancelar la rectificación si no ha cambiado nada. Esquema M25.
- Aún no: rectificativas que salen a devolver o a compensar (se avisa y se remite a la asesoría).

## Pulido de la contabilidad: diseño acordado (15/11/2026, pendiente de hacer)
Orden acordado:
1. Resultado del año (ingresos − gastos, mensual y acumulado, frente al año anterior; y el resultado fiscal sin lo no deducible) y balance de situación abreviado del PGC de pymes (activo, pasivo y patrimonio, que debe cuadrar), en el resumen de Contabilidad.
2. Clientes y proveedores: la lista muestra por defecto solo los clientes activos; botones «Todos los clientes» y «Proveedores», con columna activo/inactivo. La ficha sigue siendo común.
   - Cliente activo (decidido): en los ejercicios que van desde que uno de sus expedientes se acepta (encargo) hasta que se termina.
   - Proveedor activo (decidido): si hubo alguna operación con él en el ejercicio o en el anterior, o si nos debe o le debemos dinero.
3. Gasto con factura simplificado: lo básico a la vista (proveedor, número, total, IVA, tipo de gasto, quién paga) y el resto en «Más opciones», que se abren solas cuando hacen falta. Nuevo tipo «Vehículo: combustible, reparaciones, seguro, peajes». Los socios usan sus vehículos propios para la actividad (visitas de obra, solares, clientes, proveedores): por defecto IVA deducible al 50 % (art. 95 LIVA) y no deducible en el IRPF salvo afectación exclusiva; ajustable. Pendiente de confirmar con la asesoría (incluido si es gasto de CEREN o de cada socio, y el kilometraje).
4. Tipos de operación que faltan: factura rectificativa emitida y recibida (abonos), cuota de préstamo (capital e intereses), intereses y comisiones a favor, venta o baja de un equipo, fianzas, multas y sanciones (no deducibles). Personal y nóminas, en la fase 10.
5. Plan de cuentas por bloques: bancos y caja; socios (cuenta corriente 551x, resultado y retribución 557x, aportaciones 118x, con NIF, domicilio y participación); y el resto de cuentas en uso por grupos 1-7, con alta de subcuentas que cuelguen de una cuenta del PGC de pymes (lista de 3 cifras del RD 1515/2007), cambio de nombre y desactivación de las que no tengan movimientos. Una comunidad de bienes en estimación directa simplificada no está obligada al PGC; se sigue por decisión propia y porque es lo que espera la asesoría.
6. Gastos de la vivienda: fuera del menú de CEREN; pasan a la entidad personal de cada socio (fase 12). Los recibos que lleguen a la bandeja se marcan «de un socio».
- Cada tipo de gasto queda ligado a su cuenta del PGC y a su tratamiento en los impresos de la AEAT: IVA (casillas del 303 y del 390, deducible o no, bien de inversión), IRPF (deducible o no, límites) y apartado de gastos del 184.

### Revisión a fondo de David (15/11/2026): se suma al plan
Gestión (clientes, expedientes, presupuestos):
- Error: al dar de alta un cliente sin NIF se pierden los datos escritos y se vuelve a expedientes. El alta debe conservar lo escrito y admitir NIF, NIE, pasaporte o identificador extranjero (con país).
- Procedencia del encargo: lista desplegable que se amplía, en vez de teclearla.
- La ficha del expediente depende del tipo de encargo: promotor (si no, solo cliente), datos de la obra y fichas urbanísticas solo en edificación, reformas, licencias y similares. Datos generales sin coordenadas UTM. Ficha única (no por fases): esos datos casi nunca cambian.
- Hitos de facturación definidos en el expediente (partiendo de las fases de facturación del tipo de encargo) y llevados a la nota de encargo.
- Bloc de notas del expediente: reuniones y llamadas con el cliente, en texto, audio o imagen.
- Autopromoción: generar desde el expediente el cuadro de costes de autopromoción (modelos en los Excel de impresos/).
- Documentos: plantilla de proforma y demás plantillas pendientes; hoja de representación ante el Ayuntamiento y hoja de autorización para ITE y CEE (David dejará los modelos en impresos/).
- Presupuesto: botón para generar el .docx (editable) desde la calculadora, además del PDF.
Calculadora y honorarios (tras volver a analizar HONORARIOS_2026_2.xlsx):
- El tipo de encargo del expediente debe llevar solo a su forma de cálculo: edificación y reformas → calculadoras de PEM y horas por superficie; urbanismo → documento de urbanismo; resto → horas según «Calculadora y tarifas anuales» (plantillas de tareas del tipo). Hoy categorías del expediente y tipos de la calculadora van por separado.
- Encargos a precio fijo (CEE de piso o de unifamiliar...): tipo con precio cerrado, sin horas.
- Las dos estimaciones de horas se llaman «estimación alta» y «estimación baja», cada una con su coeficiente.
- Coste hora: costes directos (personas, horas y % facturable) e indirectos (cuotas de autónomos/Seguridad Social, alquiler o coworking, suministros, seguros sin RC, software, asesoría, colegio, financieros, otros) editables cada año en la aplicación; hoy solo se importan del Excel. Se pueden proponer a partir de la contabilidad real del año anterior.
- Plantillas de tareas: columnas claras de horas fijas, horas por unidad y qué es la unidad.
- Técnicos y equipo: unirlos en «Personas del estudio» (técnico firmante con colegio y nº; apunta horas con capacidad semanal, coste, disponibilidad y festivos); colaboradores externos como técnicos sin horas. Su coste alimenta el coste directo.
- Del Excel queda por llevar: planificación (Gantt con capacidad, deadline y carga semanal), calibración con las horas reales (previsto frente a real por encargo) y el registro de presupuestos.
- Datos del estudio: varios epígrafes del IAE.

Respuestas de David (16/11/2026):
- Estimación alta y estimación baja, cada una con su coeficiente (fijados el 16/11/2026, ver más abajo).
- Precios fijos 2026: CEE de piso 124,71 €; CEE de unifamiliar 141,24 € (editables por año, como las tarifas).
- Procedencia del encargo: lista de partida propuesta por CerenGEST (cliente anterior, recomendación, web, colegio, otro estudio, administración, concurso, otro…), ampliable y editable en Configuración.
- Ficha del expediente: una sola, con posibilidad de versiones posteriores (como los presupuestos de honorarios), por ejemplo si cambian PEM o superficies entre el básico y el de ejecución.
- Bloc de notas: texto, imagen y audio, y el audio también se transcribe (con Claude, a petición y avisando de que sale del ordenador, como el lector de facturas).
- Datos de la empresa: varios epígrafes del IAE y varios CNAE (para la Seguridad Social y los modelos), con uno marcado como principal.
- Plantillas y modelos (proforma, presupuesto, representación ante el Ayuntamiento, autorización ITE/CEE): David los irá dejando en impresos/ y plantillas/.

Orden de trabajo (David, 16/11/2026), que sustituye al anterior:
1. Calculadora y honorarios (bloque «Calculadora y honorarios» de la revisión).
2. Gestión (resto del bloque «Gestión»; el alta de clientes y los identificadores extranjeros ya están hechos, commit f46e80f).
3. Contabilidad, en este orden de los puntos del «Pulido de la contabilidad»: 1 (resultado y balance), 3 (gasto simplificado y vehículo), 5 (plan de cuentas), 6 (vivienda), 2 (clientes y proveedores activos) y 4 (tipos de operación que faltan).

Calculadora dividida en pasos: C1 forma de cálculo por tipo · C2 estimación alta/baja con coeficientes · C3 plantillas de tareas más claras · C4 «Personas del estudio» · C5 coste hora editable por año · C6 presupuesto en .docx · C7 registro, calibración y planificación.

C1 hecho (16/11/2026, esquema M27):
- Cada tipo de la calculadora tiene categoría del expediente y forma de cálculo: superficie (estimaciones baja y alta, con PEM), documento de urbanismo, tareas o precio cerrado. Por defecto: Edificación → superficie; urbanismo → su documento; CEE de piso y de unifamiliar → precio cerrado; resto → tareas. Se cambia en Configuración → Calculadora y tarifas anuales.
- Desde el expediente («Nuevo presupuesto»), la calculadora solo ofrece los tipos de su categoría (todos si no hay ninguno) y se abre con la forma de cálculo del tipo. Todos los tipos ofrecen además la plantilla de tareas y las horas escritas a mano.
- Urbanismo (16/11/2026): 22 documentos (instrumentos de ordenación, de ejecución y otros) en cerengest/urbanismo.py. Cada documento: curva por tramos de su magnitud (ha, miles de habitantes, miles de m² o edificios), documentos opcionales que suman una parte fija de las horas base, un dato que suma horas por unidad (propietarios +5 h, núcleos +100 h…), una casilla que multiplica (no residencial ×0,8, topografía ×1,1, edificaciones existentes ×1,15, municipio de nivel 1 ×1,1), fases (10/40/35/5/10 %) e innovación (nueva redacción 100 %, revisión 50 %, modificación 25 %). URB_MODIFICACION se calcula como plan general. Admite «mis horas».
- Tipos de edificación (David, 16/11/2026, esquema M28): cada tipo guarda las fases de edificación que incluye y la calculadora se abre con ellas; la estimación alta cuenta solo esas fases. Nuevos tipos: proyecto básico (estudio previo, anteproyecto y básico: 40 %), básico y de ejecución (70 %), dirección de obra (dirección y liquidación: 30 %), legalización (básico, ejecución y liquidación: 50 %) y derribo (por tareas, con las horas por poner). Facturación de todos ellos por el grupo «TRABAJO» hasta que se definan los hitos del expediente.
- Plantillas de tareas sin bloques (David, 16/11/2026): los imprevistos son una tarea más; las plantillas existentes pasan todas sus tareas a técnicas.

Calculadora, cambios de la tarde (David, 16/11/2026):
- En el programa no aparece ninguna referencia a las herramientas de las que salieron las estimaciones: se habla de «estimación baja», «estimación alta» y «urbanismo».
- Las tres estimaciones están en el programa (fórmulas y datos fijos, sin depender de archivos externos ni de la base de datos), con un coeficiente fijo que el usuario no ve ni cambia: estimación baja y urbanismo × 0,917266645; estimación alta × 1,02116675.
- Toda la calculadora vive en el programa: una entidad nueva arranca con la configuración inicial de cerengest/calculadora_inicial.py (tipos, catálogo de tareas, sugerencias, fases de facturación, parámetros, coste hora), que se cambia en Configuración. Ya no hay importación desde el Excel de honorarios.
- Precios: factor de actualización por año (2025 = 1) que se escribe a mano, sin porcentajes ni IPC automático. Al lado, los importes base (euros de 2025): tarifa horaria, kilometraje y precios cerrados (CEE de piso 124,71 €, de unifamiliar 141,24 €). Se cobra importe × factor; un año sin valores usa los del anterior. En el PEM, el factor multiplica los módulos propios del estudio.
- Tareas: catálogo único por categoría de encargo (más las comunes); cada tarea con su unidad en texto (m², vivienda, visita…), horas fijas y horas por unidad. En cada presupuesto se marcan las que lleva el encargo y la cantidad de cada una; salen marcadas de partida las que sugiere el tipo (se eligen en la ficha del tipo). Se pueden corregir las horas y añadir líneas libres. El presupuesto guarda una copia de cada tarea: si cambia el catálogo, los presupuestos hechos no cambian.
- Todos los tipos ofrecen su forma de cálculo, tareas y horas a mano; el precio cerrado admite «otro precio para este encargo».
- Por horas (David, 16/11/2026): automático con las tareas que sugiere el tipo; la cantidad de cada tarea sale de los datos del encargo (m² → superficie, ha → superficie / 10.000, visitas → visitas, otra unidad → unidades del encargo, fija → 1) y se pueden escribir otras horas totales. Ya no hay horas de documentación y de dirección de obra (los presupuestos antiguos las suman como horas totales). Por tareas, la cantidad sale igual y se puede cambiar en cada una.
- En el presupuesto, botones «Documento Word / PDF» (genera el .docx editable y el PDF con la plantilla) y «Eliminar borrador» (solo borradores; los documentos generados se quedan en el expediente).
- «Visitas de obra» solo en edificación y urbanismo; en el resto, «Visitas». El PEM y la estimación alta solo salen en los cálculos por superficie.
- Esquema: M27 (método, categoría y documento de urbanismo de cada tipo; precios cerrados), M28 (fases de cada tipo) y M29 (catálogo de tareas y sugerencias; borra las tablas que ya no crea ninguna migración y carga la configuración inicial en lo que falte).
- Estimación baja revisada el 16/11/2026: están todos los usos, tipologías e intervenciones. Los trabajos complementarios (topografía, geotécnico, dirección de ejecución, seguridad y salud, libro del edificio, derribo…) van como externalizado, en euros.
- Precio cerrado por año, sin IVA: fijo + importe por unidad. Incluye tiempo y seguro; se suman kilometraje y externalizado; no se redondea. Si un año no tiene precio, vale el del último año anterior. 2026: CEE de piso 124,71 €; CEE de unifamiliar 141,24 €.

Calculadora, cambios del final de la tarde (David, 16/11/2026):
- «Calcular» enseña el resultado sin guardar; el presupuesto se guarda con «Guardar presupuesto» / «Guardar cambios». Si falta un dato o está mal, en esta y en todas las pantallas se conserva lo escrito y se marca la casilla que hay que corregir (cerengest/web/static/formularios.js).
- La forma de cálculo por superficie se llama «Estimación por PEM y superficies». Pide una sola vez los factores de complejidad y rendimiento (Bajo / Medio / Alto) para las dos estimaciones: en la alta, cada factor de complejidad toma su primer, segundo o tercer nivel. Junto al PEM, enlace para calcularlo (se abre aparte) y para traer el de la ficha.
- Por horas automático: un proyecto con dirección de obra de 200 m² y 15 visitas sale en unas 380 h (horas por m² de las tareas de proyecto recalibradas; esquema M30, que solo cambia las que siguen con el valor de partida). Los tipos proyecto básico, básico y de ejecución, dirección de obra y legalización proponen ya sus tareas.
- Urgencia: incremento del 10 % al 50 % sobre los honorarios (vacía = sin urgencia).
- Visado: se elige la provincia de la obra (de partida, la de la ficha) y se suma el precio de visado de su colegio como coste, con IVA (cerengest/visado.py: COACYLE 2025 y COAL 2018, de impresos/).
- Impresión del proyecto (casilla, marcada de partida en los proyectos): 2 copias de 500 páginas A4 a doble cara, 25 planos por copia para 200 m² (en proporción a la superficie), caja, encuadernación en espiral y pegatinas. Precios orientativos editables en Configuración (euros de 2025 × factor).
- Hitos de facturación de cada presupuesto: salen los del tipo de encargo y se pueden cambiar, quitar o añadir; tienen que sumar el 100 %. Al aceptar el presupuesto se crean esos hitos.
- Demo con 12 expedientes de tipos distintos y presupuestos por horas, tareas, PEM y superficies, urbanismo y precio cerrado, en borrador, enviados, aceptados y rechazados.

Otras ideas acordadas para más adelante:
- Instalador para Windows con acceso directo, y «Registrar presentación anterior» para los modelos presentados fuera de CerenGEST (compensaciones pendientes y periodos cerrados).
- Selector de entidades dentro de la aplicación (las que tienen clave en ese PC), una cada vez y siempre visible cuál está abierta.
- Las entidades de los socios serán independientes; podrán importar su parte de CEREN (datos del 130 y de la renta) por su NIF.
- Bolsas a Excel: botón de exportar el resumen y un archivo fijo que se actualiza solo y que el Excel enlaza.

## Revisión crítica y plan por fases (16/11/2026)
- Revisión de seguridad y robustez de todo el programa. Hallazgos principales: la web local no pide identificación;
  no se anota quién hace cada cambio; una sola clave hace de todo; la sincronización está escrita pero la aplicación
  no la usa; un equipo que se une queda con los datos iniciales de la calculadora duplicados (comprobado); los
  diarios no detectan líneas quitadas o reordenadas; un documento anotado en la base se abre sin comprobar su ruta.
- Todo lo pendiente (lo previsto aquí y en los requisitos, más lo de la revisión) queda ordenado en `docs/plan/`,
  fases P0 a P16, con sus convenciones. Ese plan sustituye a los órdenes de trabajo anteriores de este documento,
  respetando el orden relativo que fijó David (calculadora → gestión → contabilidad).
- Permisos (David, 16/11/2026):
  - por módulo: un colaborador puede entrar al diario de obras sin ver contabilidad ni configuración;
  - los usuarios con acceso limitado ven solo los expedientes que tienen asignados;
  - los colaboradores trabajan en su propio equipo, con una copia que solo contiene lo suyo: reciben únicamente las
    claves de sus módulos y expedientes, de modo que no pueden descifrar lo demás aunque abran los archivos con
    otras herramientas.
- Copia local del documento de requisitos en `docs/requisitos.md`.

## Agenda y dietario: diseño (16/11/2026, pendiente de hacer)
Diseño completo en `docs/plan/P17_agenda.md`. Decidido:
- La agenda **no copia fechas**: las lee de su tabla de origen cada vez (entrega del expediente, hitos, plazos,
  vacaciones…). Lo único con tabla propia son las anotaciones a mano (reunión, visita, llamada, tarea,
  recordatorio, formación, otro). Cada módulo que tenga fechas registra una «fuente»; las fases posteriores añaden
  las suyas sin tocar la agenda.
- Vistas: mes, semana, lista y día. El día es el dietario: lo previsto, lo que quedó anotado en el programa ese día
  y una nota personal del usuario. Bloque «Hoy y próximos 7 días» en Inicio y «Agenda del expediente» en cada ficha.
- Los hitos de facturación pasan a tener **fecha prevista** (`hitos_facturacion.fecha_prevista`); la usará también
  la previsión de tesorería. Un hito sin fecha sale en una lista aparte, no en el calendario.
- Vacaciones y ausencias: se usan las tablas de la planificación (`ausencias`, `festivos`), no otras. Cada persona
  apunta las suyas y los socios las de todos; a quien no es socio, las ajenas se le enseñan como «Ausente», sin
  motivo. Apuntarlas recalcula la planificación y avisa si retrasan una entrega.
- Impuestos: calendario fiscal (día 20 de abril, julio y octubre, 30 de enero y los anuales), pasando al siguiente
  día hábil; solo los modelos que presenta la entidad; tachados cuando constan presentados.
- Anotaciones: visibles para su autor, para los participantes o para todo el estudio; con expediente, solo para
  quien pueda ver el expediente. Repetición semanal, mensual o anual, con excepciones «solo esta vez». Se anulan,
  no se borran. Al marcar hecha una reunión de un expediente se ofrece pasar su texto al bloc de notas.
- Permisos: módulo nuevo `agenda` (socio y empleado, edición; colaborador, consulta; asesoría, sin acceso). Las
  fechas de otros módulos **heredan el permiso de su origen**, y cambiarlas desde la agenda exige el permiso de
  edición del origen. Un colaborador ve entrega, plazos y visitas de sus expedientes, y nada económico.
- Sincronización: anotaciones con expediente en el compartimento de ese expediente; las demás, en el del módulo.
  Consecuencia: un colaborador en su propio equipo solo recibe las ligadas a sus expedientes; para citarle a una
  reunión hay que ligarla al expediente.
- Salidas: impresión y archivo de calendario (`.ics`) con lo que el usuario ve, avisando de que sale sin cifrar.
  Sin librerías ni arrastrar y soltar. No convoca por correo ni lee calendarios externos.
- Valores por defecto a la espera de David: las vacaciones no necesitan visto bueno; vista de semana de 8 a 20; sin
  calendario propio en Outlook; nota del día personal; sin recordatorios fuera del programa.
- Orden: depende de P2 y P3; lo natural es hacerla después de P4.

## P0: higiene del proyecto (17/11/2026)
Rama `p00-higiene`. Sin cambios de esquema (sigue en M30). 396 pruebas.
- **Dependencias:** `pyproject.toml` declara `docxtpl`, `pywin32` (solo Windows) y `defusedxml`, e incluye los JSON
  de `referencias/` y `disenos/`. Versiones exactas en `requisitos-fijados.txt` (cómo regenerarlo, en
  `docs/plan/convenciones.md`).
- **Pruebas rápidas:** la lentitud no era del programa sino del **disco D:, que es mecánico**: crear una entidad
  (30 migraciones) costaba ~2,5 s y cerrarla tras escribir ~1 s, esperando al disco en cada paso. Ahora la entidad
  vacía y la demo se crean una vez por sesión y cada prueba copia su archivo (`con`, `copia_demo`), y las conexiones
  de las pruebas no esperan al disco (`synchronous = OFF`, solo en `conftest.py`). Resultado: `-m "not lenta"`
  ~80 s; suite completa ~100 s (antes 310 s o más). Marcadas como lentas: exportar con contraseña (~50 s, por la
  derivación de la contraseña, que es deliberada), PDF con Word, lector por API y bandeja de recibidos.
- El volcado de `faulthandler` que se vio el 16/11 **no se ha reproducido** en tres pasadas completas ni con las
  pruebas lentas solas (incluida la que abre Word). Si vuelve a salir, anotar la prueba que lo provoca.
- **Registro de errores:** `cerengest/registro.py`, en `%APPDATA%\CerenGEST\registro\cerengest.log` (5 × 1 MB).
  Se anota ruta sin la parte de después de «?», método, tipo de error y traza; **no el mensaje del error**, que puede
  llevar datos. La web enseña «Algo ha fallado» con la hora; los 403/404 siguen igual y no se anotan.
- **XML de fuera** con `defusedxml`: entidades o referencias externas → aviso en llano (`DatoInvalido`); un XML mal
  formado sigue sin leerse, como antes. Solo `lector.py` leía XML.
- **Redondeos:** `Decimal` y «la mitad hacia arriba» en el reparto por fases (`presupuestos.repartir_por_fases`),
  el coste por hora de las personas, el porcentaje del 184 (podía salir con 5 cifras y descuadrar el fichero) y el
  coste de obra (truncaba). Proformas, vivienda afecta, precios cerrados de la calculadora e IVA de las obras de
  coste solo cambian cómo se guardan (desde el `Decimal`, no desde un `float`). Quedan `float` en horas,
  superficies y coeficientes, y en la semilla de precios de una migración publicada (no se edita; mismo valor).
- **Copia del código (decisión de David, 17/11/2026):** paquete de git semanal en `<copias>/codigo`, 8 últimos, al
  arrancar CerenGEST si el último tiene 7 días o con `python -m cerengest.mantenimiento copia-codigo [--destino]`.
  Nada sale del equipo. **Hoy la carpeta de copias está en D:**, el mismo disco que el código: el programa lo avisa
  y la copia no protege de un fallo del disco hasta que esa carpeta esté en otro (segundo destino, P5).
- `.claude/launch.json`: quitada la configuración «cerengest-pruebas-intl» (solo en la copia local). Ese archivo
  está en el historial aunque las convenciones dicen que no se sube; no se ha tocado eso.

## Traslado al SSD (17/11/2026, decisión de David)
- El proyecto pasa de `D:\CerenGEST` (disco mecánico) a **`C:\CerenGEST1`** (SSD), copiado con todo su historial;
  el entorno `.venv` se rehízo con `requisitos-fijados.txt`. La suite completa baja de ~110 s a ~30 s.
- `D:\CerenGEST` queda **solo para copias de seguridad**: la carpeta de copias de este equipo es
  `D:\CerenGEST\copias` (configurada en «Este equipo»), con las copias de datos y la copia semanal del código. Así
  las copias ya están en un disco distinto del de los datos.
- La copia antigua del proyecto sigue en `D:\CerenGEST` hasta que David diga qué hacer con ella; no se trabaja allí.

## P1: seguridad de la web local (17/11/2026)
Rama `p01-seguridad-web` (desde `p00-higiene`). Sin cambios de esquema (sigue en M30).
- **Sesión de arranque** (`web/sesion.py`): sin sesión, toda pantalla da 403 («Abre CerenGEST desde su acceso
  directo»); solo quedan libres `static/`, `/entrar` y la API de la extensión (que tiene su clave). El arranque
  abre el navegador en `/entrar?c=<código de un solo uso>`; con `--sin-navegador`, imprime esa dirección. Cookie
  `HttpOnly`, `SameSite=Strict`, con un nombre distinto en cada arranque (las cookies no distinguen puertos).
- **Volver a entrar:** el arranque deja `%APPDATA%\CerenGEST\instancia-<entidad>.json` (puerto, pid, clave de
  reentrada). Un segundo arranque de la misma entidad no levanta otra: pide un código a la viva
  (`POST /entrar/nuevo`) y abre el navegador. Si no responde, el archivo se trata como huérfano y se borra. No se usa
  `os.kill(pid, 0)`, que en Windows envía un Ctrl+C.
- **Inactividad:** 120 minutos por defecto (`equipo.json`, sección `web`, `minutos_inactividad`; 0 = nunca).
  *Pendiente de confirmar por David.*
- Solo la demo admite `exigir_sesion=False` (la de `.claude/pruebas`).
- **Cabeceras** (`web/seguridad.py`): CSP sin scripts en línea, `nosniff`, `X-Frame-Options: DENY`,
  `Referrer-Policy: same-origin` y `no-store` fuera de `static/`. El visor de la bandeja enseña los archivos en
  un marco propio (`frame-ancestors 'self'` solo en esa ruta).
- **JavaScript fuera de las plantillas:** 5 `<script>` pasan a `static/calculadora.js`, `calculadora_config.js`,
  `diario.js` y `expedientes.js`; los 24 `on…=` pasan a `data-enviar-al-cambiar`, `data-confirmar` y atributos
  propios de la calculadora.
- **Peticiones:** un `POST` con `Origin` ajeno da 403; `volver()` solo regresa a páginas propias; más de 40 MB da 413.
- **Un `GET` no escribe:** la bandeja se ordena por trimestres al arrancar y al «Recoger»; la clave de la extensión
  se crea al arrancar (`aeat.asegurar_clave`; `aeat.clave` solo lee); la clave de recuperación de una entidad nueva
  tiene su pantalla (`/clave-de-recuperacion`) y se olvida con «Ya la he guardado». Prueba que recorre todos los `GET`.
- **Archivos:** `rutas.dentro_de` y `rutas.nombre_simple` para documentos de expediente (también la carpeta por
  código), recibidos y extractos. «Abrir» solo abre `.docx .doc .odt .pdf .xlsx`. La bandeja enseña en línea solo
  PDF e imágenes; el resto se descarga; todo con `CSP: sandbox`. Comprobado en el navegador que el visor de PDF sigue
  funcionando con `sandbox`.
- **Excel:** `excel.anadir_fila` en la exportación y en los dos informes de migración: «=…» se guarda como texto.
- **Lector con Claude Code:** trabaja sobre una copia en una carpeta temporal vacía que se borra al terminar.
- **API de la extensión:** `no-store` y sin cabeceras CORS, fijado con prueba.
- «Este equipo» explica desde dónde se entra, la inactividad y contra qué protege y contra qué no.
- Comprobado con el servidor real: `curl http://127.0.0.1:8765/` da 403; el código de entrada abre sesión una sola
  vez; la reentrada funciona; bancos, recibidos, modelos, expediente, calculadora y diario sin errores en la consola.
- **No verificado:** la extensión de Chrome rellenando una proforma en la aplicación de la AEAT (necesita la
  extensión instalada y la sede). Pasos: abrir CerenGEST, Facturas emitidas → copiar la clave en la extensión →
  abrir la aplicación de facturación de la AEAT → «Rellenar desde CerenGEST». La API que usa sigue respondiendo
  igual (pruebas de `test_web` y `test_seguridad_web`).

## P2: usuarios, permisos por módulo y por expediente, e historial de cambios (17/11/2026)
Rama `p02-usuarios-permisos` (desde `p01-seguridad-web`). Esquema **M31**.
- **Usuarios** (`cerengest/usuarios.py`): perfil (socio, empleado, colaborador externo, asesoría), alcance (todos o
  solo los expedientes asignados), activo, contraseña (scrypt n=2¹⁵, r=8, p=1, sal de 16 bytes; mínimo 10
  caracteres) y correo. Los perfiles son plantillas de permisos de partida (tabla de `P02_usuarios_permisos.md`);
  después se ajustan módulo a módulo. Los **socios tienen siempre todo** (no se guardan sus permisos). Siempre queda
  un socio activo; solo un socio administra usuarios; nadie se borra (se desactiva). Los usuarios que ya había
  quedan como socios. Una entidad sin usuarios crea el primero al abrirse la web: el de la sincronización o, si no,
  el de la sesión de Windows («david»).
- **Lista única de módulos** (`usuarios.MODULOS`), la misma que usará P6 para las claves. Con alcance «asignados»
  no se admiten clientes, contabilidad, impuestos, personal, paneles ni configuración.
- **Quién trabaja:** `bd.usuario_actual` (ContextVar). La web lo fija en cada petición; las migraciones de línea de
  órdenes, «sistema». Asientos, operaciones, cierres, documentos y autorizaciones de modelos lo guardan.
- **Entrada:** tras el código de arranque de P1, un único usuario activo sin contraseña entra directo (como hasta
  ahora); si no, «¿Quién eres?». Cinco fallos seguidos → 30 s de espera. «Recordarme en este equipo»: testigo en el
  almacén de Windows (`CerenGEST` / `sesion:<entidad>`) y su resumen en `metadatos.sesion_recordada` (local). Se
  anula al cambiar la contraseña, al desactivar al usuario o desde «Usuarios». La inactividad y «Salir» vuelven a
  «¿Quién eres?» (sin entrada automática). Un usuario sin contraseña entra eligiendo su nombre: la pantalla de
  usuarios avisa en rojo si hay más de un usuario y alguno no tiene contraseña.
- **Permisos por ruta, cerrados por defecto** (`web/permisos.py`, `MODULO_DE_PREFIJO`): ver exige nivel 1 y cambiar,
  nivel 2. Una ruta sin módulo da 403 y una prueba recorre el mapa de rutas. Solo socios: usuarios, actividad,
  copias, exportaciones, clave de recuperación y «Quién puede verlo». «Abrir» un documento es un `POST` de solo
  lectura (nivel 1).
- **Pantallas de solo consulta:** en vez de tocar cada plantilla, la respuesta envuelve en `<fieldset disabled
  class="consulta">` cada formulario `POST` cuyo destino el usuario no puede usar (se ven los datos; los botones se
  ocultan). Lo decide el destino de cada formulario, así la ficha del expediente deja apuntar horas a un colaborador
  y nada más. El servidor lo vuelve a comprobar. Menú e Inicio enseñan solo lo permitido.
- **Alcance por expediente:** listas de expedientes, presupuestos, horas, costes de obras e Inicio filtran con
  `usuarios.filtro_expedientes`. Toda petición que cite un expediente (en la dirección, un presupuesto, proforma,
  documento o parte que cuelga de él, o los campos `expediente`, `expediente_id` y `destino=e:…`) da **404** si no
  es visible. En horas, quien solo ve lo asignado solo ve y toca sus partes (persona del estudio ligada a su usuario,
  `personas_equipo.usuario_id`) y no ve los resúmenes del estudio. La ficha del expediente oculta presupuestos,
  documentos, horas, costes y movimientos contables según el módulo, y tiene el bloque «Quién puede verlo» (socios).
- **Historial** (`sync_historial`, `cerengest/historial.py`): lo escriben los mismos disparadores de la
  sincronización (usuario de `sync_control.usuario`, que la web fija en cada petición que cambia algo) y la recepción
  de otro equipo (con su usuario, equipo y hora). No se puede modificar ni borrar (disparadores que lo impiden) y no
  guarda contraseñas. Se ve en las fichas de expediente (con su ficha de datos, promotores, técnicos y accesos),
  cliente y presupuesto, en cada operación (enlace «historial» en los movimientos) y en «Configuración → Actividad»
  (filtros por usuario, fechas y tabla). Hora en la del equipo.
- **Configuración → Usuarios y permisos** (solo socios): alta con perfil, persona del estudio y contraseña;
  ficha con módulos × nivel, alcance, expedientes asignados, contraseña, activar/desactivar; olvidar la sesión
  recordada. Cada usuario cambia la suya desde su nombre en la cabecera («Mi contraseña»).
- **Decisión de David para P6** (anotada en `P06_sincronizacion.md`): una carpeta de intercambio de Dropbox por
  colaborador, en lugar de compartir la carpeta de sincronización entera.
- Pruebas: 475 (suite completa); `test_usuarios`, `test_historial`, `test_permisos` (cuatro perfiles contra todas
  las pantallas y un `POST` de cada módulo; colaborador con un expediente asignado). Las pruebas rápidas pasan de
  ~28 s a ~38 s por el historial.
- Comprobado en el navegador con la demo de pruebas (que ahora crea un usuario por perfil): «¿Quién eres?», el menú y
  la ficha del colaborador (solo el formulario de horas activo), «Usuarios y permisos», «Actividad» y el historial
  de un expediente con el nombre de quien cambió el estado. Sin errores en la consola.
- **Pendiente de confirmar:** la tabla de perfiles de partida y si la asesoría puede apuntar asientos (hoy: solo
  consulta). Al asignar un técnico al expediente no se propone dar acceso, porque los técnicos no están ligados a
  usuarios (sí las personas del estudio); el bloque «Quién puede verlo» hace ese papel.
- **No verificado:** «Recordarme» contra el almacén de Windows real (las pruebas usan uno en memoria). Pasos: con dos
  usuarios, entrar marcando «Recordarme», cerrar CerenGEST, volver a abrirlo desde el acceso directo → entra sin
  preguntar; cambiar la contraseña → vuelve a preguntar.

## P3: calculadora C3–C7, personas del estudio, coste hora, registro, calibración y planificación (17/11/2026)

Rama `p03-calculadora` desde `p02-usuarios-permisos`. Esquema **M32**. Un commit por tarea.

- **C3 y C6 cerrados.** Catálogo de tareas con cabeceras «Unidad», «Horas fijas», «Horas por unidad» y la línea de
  ayuda (horas = fijas + por unidad × cantidad); el nombre de la tarea se leía cortado y ahora se ve entero. En el
  presupuesto, «Documento Word / PDF» genera el .docx (el PDF necesita Word: no verificado aquí).
- **M32:** `tecnicos.persona_id`, `festivos`, `ausencias` (vacaciones, baja, formación, otro), `personas_coste`
  (céntimos, jornada en horas al año, parte facturable en tanto por uno) y en `expedientes`: `responsable_id`,
  `fecha_entrega`, `fecha_entrega_inicial`, `horas_faltan`, `horas_faltan_fecha`, `plan_orden`, `plan_no_antes`,
  `plan_horas_semana`, `plan_paralelo`. La migración enlaza cada técnico del estudio con la persona del mismo nombre
  (sin mayúsculas, tildes ni espacios de más) solo si hay una; los dudosos salen en la pantalla para enlazarlos.
- **C4 · Configuración → Personas del estudio** (`personas.py`, `web/personas_web.py`): sustituye a «Técnicos» y a
  «Equipo y coste hora» (sus direcciones antiguas llevan aquí). Personas que apuntan horas (rol, horas semanales,
  sigue o no; «Firma» con titulación, colegio, nº y NIF crea o actualiza su ficha de técnico enlazada), técnicos del
  estudio sin enlazar, colaboradores externos (técnicos sin horas), festivos del año (a mano o «Copiar los del año
  anterior», mismo día y mes) y ausencias. El usuario de cada persona se sigue ligando en «Usuarios y permisos».
- **C5 · Coste hora editable por año** (`coste_hora.py`, bloque «Coste hora de {año}» en Calculadora y tarifas
  anuales). Directos: `personas_coste` (coste hora de la persona = coste anual ÷ (jornada × % facturable)); si ningún
  año hasta el pedido tiene costes por persona, se usan los de partida de la calculadora, como antes. Indirectos:
  `calc_coste_indirecto` (siguen en euros con decimales: el plan no pedía pasarlos a céntimos; se calculan con
  `Decimal`). Un año sin datos usa los del último anterior; **para cambiar un año que hereda hay que copiar antes**
  («Copiar del año anterior»), así nunca queda un año con solo parte de las personas o de los conceptos.
  «Proponer desde la contabilidad de {año − 1}»: 642/644 → cuotas; 621 → alquiler; 628 → suministros; 625 → seguros;
  629 y 206 → software; 626, 662 y 669 → financieros; resto de 62/63/65/66 → otros (fuera: compras, 607, 623,
  personal 640/641/649, amortizaciones y tributos sobre beneficio). Los profesionales (623) y trabajos de otras
  empresas (607) se enseñan **aparte, por proveedor**, marcados de partida los que no se apuntaron a expedientes;
  «Poner lo marcado como asesoría» suma los elegidos. Cada línea se acepta sola y queda como importe anual; nada se
  cambia sin confirmar. `calculadora.cargar_config` toma los costes de `coste_hora`; los presupuestos guardados no
  cambian (lo comprueba una prueba).
- **C7a · Registro de presupuestos** (`registro_presupuestos.py`, `web/presupuestos_web.py`): filtros por año,
  estado, categoría, responsable y procedencia; columnas de envío, respuesta, días sin respuesta, horas, base y €/h;
  fila de totales; «Exportar a Excel» con los filtros a la carpeta de exportaciones. Siguen las estadísticas de
  aceptación y el aviso de los enviados sin respuesta.
- **C7b · Gestión → Calibración** (`calibracion.py`): sale de Horas. Por expediente terminado o archivado con
  presupuesto aceptado: presupuestadas, rentables (con beneficio, con el coste hora del año del presupuesto),
  apuntadas, desviación y €/h real; agregada por tipo y por categoría con el consejo de siempre (±10 %), con
  `Decimal`. El €/h agregado solo cuenta los expedientes con horas apuntadas. Solo informa.
- **C7c · Gestión → Planificación** (`planificacion.py` puro, `carga_trabajo.py` con la base). Rediseñada con David
  antes de programarla (ver la comparación con la hoja PLANIFICACION, abajo):
  - Horas pendientes = presupuesto aceptado − apuntadas (mínimo 0), o la corrección a mano «horas que faltan» menos
    lo apuntado desde su fecha.
  - Capacidad semanal = horas semanales × parte facturable del año (100 % si la persona no tiene coste), quitando
    1/5 por cada día laborable festivo o de ausencia. La semana en curso cuenta entera.
  - Cola por persona: primero el orden manual (↑ ↓, que fija el orden de toda la cola tal como se ve; «volver al orden
    por fecha» lo quita), después por fecha de entrega y, sin entrega, por código. Los presupuestos enviados
    (opcionales, «si me los aceptan») van detrás y en azul claro.
  - Cada semana avanzan primero los «en paralelo» (exigen horas por semana) y la capacidad que queda se reparte por
    la cola; un encargo con horas por semana no pasa de ellas y lo que sobra pasa al siguiente; «no empezar antes de»
    cuenta desde la semana que contiene la fecha.
  - Fin = viernes de la última semana con horas; aviso «Retraso» (rojo), «Ajustado» (menos de 7 días) u «OK».
    Horizonte de cálculo: 10 años («No acaba» si no termina).
  - Pantalla: vistas de 16 semanas, 12 meses o 3 años por trimestres (el cálculo es siempre semanal), ◆ en la
    entrega, filtro por persona, carga de cada persona en % por columna. Pulsar un expediente abre debajo su
    formulario (responsable, entrega, horas que faltan, no antes de, horas por semana, en paralelo) y al guardar se
    recalcula. La primera fecha de entrega queda como plazo inicial y se enseña «antes …» si se amplía.
  - Cabecera del expediente: responsable y fecha de entrega. Al aceptar un presupuesto, si el expediente no los
    tiene, se proponen el responsable del presupuesto y la entrega = aceptación + plazo en semanas del presupuesto.
  - La demo trae festivos nacionales de este año y el siguiente, una semana de vacaciones del arquitecto (40 h) y
    dos encargos con responsable y plazo.
- **Diferencias con la hoja PLANIFICACION del Excel** (dichas a David antes de programar): allí el orden es el de
  las filas, aquí por fecha de entrega salvo orden manual; allí se trabaja por días laborables, aquí por semanas;
  allí no se descuentan ausencias; allí ~52 semanas, aquí tres escalas. Se han traído del Excel: en paralelo, no
  empezar antes de, horas por semana propias, presupuestos pendientes en azul claro y el aviso «Ajustado».
- **Módulos de permisos:** Personas del estudio y coste hora en `configuracion`; registro, calibración y planificación
  en `honorarios`; responsable y entrega desde la cabecera del expediente, en `expedientes`. Las listas respetan
  `usuarios.filtro_expedientes`.
- Pruebas: 509 en la suite completa (475 al empezar). Nuevas: `test_personas`, `test_coste_hora`, `test_registro_presupuestos`,
  `test_planificacion` (incluye el criterio «40 h, dos encargos y una semana de vacaciones» calculado a mano) y la
  calibración en `test_horas`.
- Comprobado en el navegador con la demo de pruebas: catálogo de tareas, documento del presupuesto (.docx), Personas
  del estudio, bloque de coste hora y propuesta, registro de presupuestos, calibración, planificación (16 semanas y
  12 meses, editar un encargo y pasarlo a «en paralelo, 10 h/semana») y la cabecera del expediente.
- **Pendiente de confirmar:** el reparto de cuentas en la propuesta desde la contabilidad (sobre todo 642/644 como
  cuotas y 66x como financieros); que la parte facturable del coste anual sea la que reduce la capacidad semanal;
  que la semana en curso cuente entera.
- **No verificado:** el PDF del presupuesto (necesita Word); la propuesta desde la contabilidad con datos reales (la
  demo apenas tiene gastos; está cubierta por pruebas con gastos inventados).
- **Puntos dudosos de la calculadora (sin tocar, como se pidió):** visado e impresión dentro de la base imponible y
  sin descuento; la urgencia sube la RC; con todo en «Medio» la estimación alta suma complejidad; tarifas de visado
  del COAL de 2018; hitos que coinciden con los del grupo tratados como «los del tipo». Horas del DERRIBO y fases de
  LEGALIZACION: sin respuesta de David, se quedan como estaban.

## Peticiones de David del 17/11/2026 (expedientes, calculadora y PEM)

Tras revisar P3 en la demo, David pidió ordenar expedientes, calculadora y PEM («algo caótico»). Se han repartido en
dos fases nuevas, **P3B** y **P3C**, que van antes de P4; P4 se aligera (sus tareas 2, 3 y 4 pasan a ellas), P11
reutiliza los cobros esperados de P3C y P17 recoge la decisión de permisos.

| Petición | Dónde |
|---|---|
| Expediente en tres bloques (Datos · Presupuestos y facturación · Planificación) con un resumen inicial y los botones de plantillas en él | P3B, tarea 2 |
| Ningún botón de acción saca de la pantalla ni la sube arriba; avisos arriba | P3B, tarea 1 (y regla en `convenciones.md`) |
| Usos y superficies pedidos en ~20 sitios: una sola vez, en el expediente, con una clasificación que consolide las de todas las calculadoras (tipología + superficie distribuida, no distribuida, porches, garajes, piscinas, urbanización) | P3C, tareas 1 y 2 |
| La ficha pide los datos de la obra en cada fase | P3B, tarea 3 (ficha única con versiones, antes P4) |
| El grado aparece en todas las partidas y solo dice «rehabilitación» | P3C, tarea 1 (grado solo en filas de rehabilitación) |
| Estimación del PEM dentro del presupuesto de edificación, no en otra pantalla que se pierde al volver | P3C, tarea 3 |
| Plazos por hitos de facturación, solo hasta lo que depende del estudio (en edificación: provisión de fondos, básico, ejecución, dirección de obra, liquidación) | P3C, tareas 4 y 5 |
| Proformas: crearlas solo desde Facturación | P3B, tarea 5 |
| Empleados y colaboradores: del expediente, solo datos generales, horas y planificación, y agenda | P3B, tarea 4 (planificación pasa al módulo «Horas y planificación»); P17 |
| Proveedores: alta desde el desplegable; clientes y proveedores separados | P3B, tarea 6 |
| Enlace a la aplicación VERI*FACTU desde Facturas | P3B, tarea 7 |
| Costes indirectos editables por año | Ya se podía desde P3, pero un año que hereda se veía de solo lectura hasta copiarlo: P3B, tarea 8 lo hace editable directamente |
| Cobros esperados en el resumen de contabilidad según hitos y planificación | P3C, tarea 6 (P11 lo reutiliza) |

Respuestas de David (17/11/2026): tipologías y clases aceptadas, con nave y equipamiento como tipologías distintas;
fases de edificación provisión de fondos 15 % (mínimo), básico 25 %, ejecución 25 %, dirección de obra 25 %,
liquidación 10 %; el empleado no genera plantillas ni ve los clientes; módulos de garaje, piscina y urbanización:
buscar fuentes (ver la sección siguiente). Queda abierto si el colaborador edita o solo consulta los datos generales.

## Módulos de PEM: propuesta con fuentes (17/11/2026, para P3C tarea 2)

David pidió buscar fuentes para los módulos de garaje, piscina y urbanización. Los colegios dan módulos en euros
mucho más bajos que los del estudio (sus cuadros son mínimos para el visado), así que se toma de cada uno la
**proporción** respecto a la vivienda unifamiliar aislada y se aplica al módulo del estudio de distribuida
(1.700 €/m², euros de 2025). Donde hay precios de mercado, se comparan.

| Fuente (2026) | Unifamiliar aislada | Garaje | Piscina descubierta | Urbanización / ajardinamiento |
|---|---|---|---|---|
| COA Granada, costes de referencia 2026 (Mo = 680 €/m²) | Mo × 1,15 = 782 | dependencias anexas (garajes, trasteros): 0,65 × Mr → **0,65** | Mo × 0,50 = 340 → **0,43** | parques y jardines Mo × 0,20 = 136 → **0,17**; espacios intersticiales Mu × 0,65 ≈ 63 → 0,08 |
| COA Cádiz, precios 2026 | exenta 991,98 | bajo rasante 508,71 → **0,51**; en planta baja 457,84 → 0,46 | J6 piscinas 457,84 → **0,46** | O10 ajardinamiento sin elementos 76,31 → 0,08; O11 con elementos 101,74 → **0,10**; O12 intersticiales 50,87 |
| COACM Ciudad Real, normas de valoración (coeficientes Cm; M = 480 €/m² en 2026) | aisladas 1,8 | garaje en unifamiliar: sótano 0,9 → **0,50**; planta baja 0,8 → 0,44 | piscinas al aire libre 1,1 → **0,61** | pistas de hormigón o asfalto 0,1 → 0,06; de césped o drenadas 0,15 → 0,08 |
| COACYLE CRC 2022 (ya en `costes_referencia.json`) | Ct 1,25 | garajes y porches 0,65 → **0,52** | — | — |
| COAL, cuadro de estimación (ya en el programa) | Pb × z × a × b | espacios sin distribuir al 50 % → **0,50** | — | — |
| CYPE, módulos según usos (ya en el programa), calidad media | 1.542,60 | 451,51 → 0,29 | — | — |
| Precios de mercado 2026 (comparadores y empresas) | — | — | hormigón o gunitado 650–1.000 €/m² de lámina; liner 350–800; poliéster 200–700 | viales y pavimentación 30–60 €/m²; jardinería y alumbrado 5–20 €/m² (sin dato oficial) |

**Propuesta (euros de 2025, × factor de actualización), aceptada por David el 17/11/2026:**

| Clase | Proporción elegida | Módulo propuesto | Por qué |
|---|---|---|---|
| Garaje | 0,50 (mediana de los colegios: 0,44–0,65) | **850 €/m²** | Por debajo de «no distribuida» (1.100), como en todos los cuadros |
| Piscina (m² de lámina) | 0,47 (colegios 0,43–0,61) | **800 €/m²** | Dentro del rango de mercado de piscina de hormigón o gunitado (650–1.000) |
| Urbanización de la parcela (pavimentación, ajardinamiento, cerramiento interior) | 0,09 (Cádiz con elementos 0,10; Granada jardines 0,17; intersticiales 0,08) | **150 €/m²** | Parcela de vivienda con pavimentos y jardín; los vallados de linde se suman aparte si son importantes |

Notas: porches y terrazas cubiertas, al 50 % (COAL, Cádiz); Granada los cuenta al 100 % si están cerrados por tres
lados: se deja como opción en la fila («cerrado por tres lados»). Las fuentes nuevas se añaden a
`costes_referencia.json` en P3C, con su fecha, para que se vean junto a la mediana.

Fuentes: [COA Granada 2026](https://www.coagranada.org/vis_plan/visado/costesdereferencia2026.pdf) ·
[COA Cádiz 2026](https://www.arquitectosdecadiz.com/wp-content/uploads/2026/01/MASTER-PRECIOS-2026.pdf) ·
[COACM, normas de valoración](https://www.coacmto.com/documentos/normas-visado/normas-para-valoracion-presupuestos.pdf) ·
[Detalle constructivo, piscinas 2026](https://www.detalleconstructivo.es/construccion-piscinas) ·
[preciom2, piscina 2026](https://preciom2.com/guias/hormigon-estructuras/piscina/) ·
[RealAdvisor, urbanizar un terreno 2026](https://realadvisor.es/es/blog/cuanto-cuesta-urbanizar-un-terreno).

## P3B: expediente en bloques, navegación que no se pierde y permisos de empleados (17/11/2026)

Rama `p03b-expediente` desde `p03-calculadora`. Esquemas **M33** y **M34**. Un commit por tarea.

- **No perder la pantalla tras una acción.** `formularios.js` guarda la dirección y la altura al enviar un `POST`
  (también los que se envían solos al cambiar una casilla) y, si la respuesta es la misma pantalla, vuelve a esa
  altura. Los avisos salen en una franja fija arriba que se puede cerrar. La calculadora (catálogo de tareas y coste
  hora) ya no vuelve con `#ancla`. La vuelta de una operación (`_volver`) solo acepta direcciones de la propia
  aplicación. Regla nueva en `convenciones.md`. Las redirecciones a otra pantalla que quedan son de crear algo con
  pantalla propia (presupuesto, usuario, tercero), del flujo de recibidos y bancos, y la de las proformas (abajo).
- **Expediente en bloques.** Arriba, la cabecera (tipo, responsable, entrega, estado), un resumen en cifras
  (responsable y entrega; presupuesto aceptado; facturado y cobrado; horas apuntadas frente a presupuestadas, cada
  cifra solo con su módulo) y «Documentos: rellenar e imprimir plantillas» plegado. Debajo, tres pestañas
  (`?bloque=`): **Datos** (promotores, técnicos, ficha, versiones de la ficha, datos para plantillas),
  **Presupuestos y facturación** (presupuestos, hitos, proformas, movimientos contables) y **Planificación** (horas,
  apuntar horas, planificación del expediente con su fila de 16 semanas y el formulario de fecha límite y opciones,
  «Quién puede verlo»). Cada pestaña solo aparece con su módulo; la que se pide sin permiso cae en «Datos».
- **Ficha única con versiones (M33)** (`cerengest/ficha.py`). Sin selector de fase; vigente = `fase = ''`. La
  migración crea una versión por cada fase con datos («Proyecto básico (de la ficha por fases)»…), deja vigente el
  general o, si no lo había, el de la fase más avanzada, y borra los valores por fase. «Guardar versión de la
  ficha» con motivo, lista de versiones y «Qué ha cambiado desde entonces». Al generar un documento se puede elegir
  una versión anterior. `expedientes.ficha(con, id, fase="", version=None)`: `fase` ya no se usa.
- **Ficha según el tipo de encargo (M33).** `categorias_encargo` gana `con_promotor`, `con_obra` y `con_urbanismo`
  (Edificación y Licencias, las tres; Urbanismo, promotor y urbanismo; el resto, ninguna), editables en «Datos del
  estudio → Tipos de encargo». Sin promotor, el expediente dice que solo lleva cliente. Coordenadas UTM fuera
  (`campos_ficha.activo`). Un expediente sin categoría lo enseña todo.
- **Permisos de empleados y colaboradores (M34).** La planificación pasa al módulo `horas`, que se llama «Horas y
  planificación». Perfiles de partida: empleado expedientes 2, horas 2, obra 2; colaborador expedientes 1, horas 2,
  obra 2 (solo asignados). Sin clientes, documentos ni honorarios (David: el empleado no genera plantillas ni ve los
  clientes). M34 cambia solo a los usuarios que seguían exactamente con los permisos de partida antiguos. Al acabar
  cada petición se suelta el usuario actual (una prueba lo destapó: se quedaba puesto para la siguiente).
- **Proformas solo desde Facturación.** El expediente las lista (con PDF, cobro y anular) pero no las crea. En
  Facturas se elige el expediente; en la proforma, el hito; al guardarla se vuelve a Facturas. Sin regla nueva de
  módulo: siguen en `honorarios`.
- **Clientes y proveedores en los desplegables.** `terceros.buscar(tipo=…)` ya filtra (antes solo ordenaba); un
  tercero que es las dos cosas sale en los dos. `Campo.tercero_tipo` en cada campo de tercero de las operaciones
  (una prueba lo exige). En los de proveedores, «+ Dar de alta el proveedor «…»» lo crea al momento
  (`POST /terceros/alta-rapida`, módulo clientes) y lo deja elegido; si ya existía con otro papel, se le añade el de
  proveedor en vez de duplicarlo.
- **Enlace a VERI\*FACTU.** Botón en «Facturas emitidas» que abre en otra pestaña la página de la Sede con el acceso a
  la aplicación gratuita de facturación (dirección comprobada el 17/11/2026; editable en «Datos del estudio»,
  `metadatos.url_verifactu`, sincronizada; solo `https://`).
- **Costes del año editables sin copiar antes.** Un año que hereda los costes de otro se ve editable; el primer
  cambio (guardar, quitar, añadir o aceptar una línea de la propuesta) copia antes todo el año de origen, directos e
  indirectos, con el aviso «Copiados a {año} los costes de {año origen}…».
- Pruebas: 522 en la suite completa (509 al empezar). Nuevas: `test_navegacion`, `test_ficha` (incluye la migración M33), `test_terceros`, la de M34
  en `test_usuarios` y la de editar un año heredado en `test_coste_hora`.
- Comprobado en el navegador con la demo de pruebas: volver a la misma altura tras guardar la ficha, las tres
  pestañas del expediente, el expediente visto por «ana» (sin importes, documentos ni presupuestos), el alta de un
  proveedor desde «Gasto con factura» y editar un indirecto de 2027 (que heredaba de 2025).
- **Confirmado por David (17/11/2026):** el colaborador solo consulta los datos generales (nivel 1).
- **No verificado:** el enlace de VERI\*FACTU lleva a la página de la Sede con el acceso, no a la aplicación misma
  (pide certificado o Cl@ve): comprobar que David llega con un clic más.

## P3C: superficies y usos una sola vez, PEM dentro del presupuesto y plazos por hitos (17/11/2026)

Rama `p03c-superficies` desde `p03b-expediente`. Esquemas **M35** y **M36**. Un commit por tarea.

- **Clasificación única** (`cerengest/superficies.py`). Cada fila de «Superficies y usos» del expediente
  (`expediente_superficies`): tipología (`tipologias_edificio`, diez de partida, editables, con nave y equipamiento
  separados), clase de superficie (distribuida, no distribuida, porches, garaje, piscina, urbanización de la
  parcela), intervención (obra nueva, ampliación, reforma, rehabilitación con grado, demolición) y m². Los porches se
  escriben con su superficie real y cuentan al 50 % (100 % si están cerrados por tres lados, criterio de Granada).
  El grado solo aparece en las filas de rehabilitación. Uso y superficie construida de la ficha salen de aquí
  (dejan de pedirse) y la ficha gana «Calidad». Correspondencias internas, una prueba por fila: estimación baja (uso ·
  tipología · intervención), estimación alta (por la tipología principal y el nº de viviendas; nave, equipamiento y
  residencial público no tienen equivalente y van solo con la baja), colegio (partidas de `pem.py`).
- **M35** crea las filas de cada expediente desde su última estimación de PEM, su último presupuesto por superficies o
  la ficha (uso + superficie construida); lo que no sabe clasificar lo marca «revisar» y el expediente lo avisa. Los
  presupuestos guardados no cambian.
- **Módulos de PEM por año** (`pem_modulos`, euros de 2025 × factor del año): distribuida 1.700, no distribuida y
  porches 1.100, garaje 850, piscina 800, urbanización 150, demolición 100. Editables en «Calculadora y tarifas
  anuales» junto a la mediana de las fuentes, con los coeficientes de tipología.
- **PEM dentro del presupuesto** (modo «por PEM y superficies»): las filas del expediente se ven y se cambian ahí
  mismo (al calcular o guardar se guardan en el expediente; el presupuesto guarda copia en `Entrada.superficies`).
  Bloque «Estimación del PEM»: por fila, m² × módulo × coeficiente de tipología × intervención × calidad, con un
  €/m² escrito solo para ese presupuesto; PEM que se usa (vacío = el estimado), que queda en la ficha al guardar;
  tipología de la estimación alta deducida; comparación con el colegio (COACYLE o COAL según la obra) plegada. La
  estimación alta usa la superficie construida (sin piscina ni urbanización). La pantalla aparte del PEM desaparece
  (su dirección lleva a las superficies del expediente). «Costes de obras» usa la misma lista de tipologías.
- **Referencias y colegios recuperados (petición de David, 17/11/2026).** En el bloque «Estimación del PEM» vuelve,
  por cada fila, el €/m² de referencia (mediana y horquilla de las fuentes) y, plegado, «De dónde salen las
  referencias» con cada fuente y su enlace. Las fuentes de garaje, piscina y urbanización (COA Granada y Cádiz 2026,
  COACM, COACYLE, COAL) están ahora en `costes_referencia.json` con sus enlaces. Se calculan siempre los dos colegios,
  COACYLE y COAL, con sus partidas y la desviación (el de la obra primero y abierto). En «Módulos de PEM de {año}» se
  escriben el Pb del COAL y la M del COACYLE de cada año (`pem_modulos`, claves `coal_pb` y `coacyle_m`); vacíos,
  valen los del año anterior, el Pb publicado o el módulo del Catastro del municipio de la obra.
- **Hitos con plazo y horas (M36)** (`cerengest/hitos.py`). Fases de edificación decididas por David: provisión de
  fondos 15 %, básico 25 %, ejecución 25 %, dirección de obra 25 %, liquidación 10 % (M36 las cambia solo si seguían
  las de partida). Cada hito depende o no del estudio (por el nombre: dirección de obra, liquidación, recepción y
  certificado final no; se puede cambiar) y, en el presupuesto, lleva semanas (desde la aceptación o el hito
  anterior). Al aceptar: fecha prevista de los del estudio (la provisión de fondos, la de aceptación; sin semanas, sin
  fecha) y horas de cada hito (documentación entre los del estudio con trabajo, según su %; dirección de obra entre
  los de la obra). Desaparece el «plazo de entrega» único del presupuesto; la entrega propuesta es la del próximo
  hito del estudio. En el expediente («Presupuestos y facturación») los hitos pendientes se corrigen (nombre, %,
  importe, fecha, depende del estudio), se añaden y se quitan; aviso si no suman la base aceptada.
- **Planificación por hitos.** Un encargo por hito pendiente del estudio con horas (menos lo apuntado, por orden) y
  su fecha prevista como entrega (si no tiene, la del expediente). Pasado el último hito propio, el expediente deja
  de planificarse, salvo que vaya «en paralelo» con horas por semana (entonces entra también la dirección de obra).
  Las opciones del expediente (orden, no antes de, horas por semana) valen para todos sus hitos. Con «horas que
  faltan» corregidas a mano se planifica como antes (un solo encargo).
- **Cobros esperados** en Contabilidad → Resumen: hitos pendientes de los encargos por mes (6 meses) con su fecha
  prevista o, si no, el fin de la planificación (en cursiva); atrasados en el mes actual; los de la obra aparte
  («cuando avance la obra»). Base, IVA del presupuesto aceptado y total. P11 lo reutilizará.
- Pruebas: 558 en la suite completa (522 al empezar). Nuevas: `test_superficies` (correspondencias, migración M35, PEM, módulos, pantallas),
  `test_hitos` (reparto, fechas, aceptación, edición, M36, planificación por hitos, cobros esperados) y las de
  `test_web` del presupuesto por superficies.
- Comprobado en el navegador con la demo de pruebas: «Superficies y usos» del expediente, presupuesto nuevo de
  E26_004 con la estimación del PEM y «Calcular», la planificación con una barra por hito y los cobros esperados.
- **Pendiente de confirmar (valores puestos para que David los mire):** coeficientes de tipología (adosada 0,85;
  plurifamiliar 0,75 y 0,72; residencial público 1,05; local 0,80; oficinas 0,90; nave 0,35; equipamiento 1,15),
  factores de intervención (reforma × 0,6; rehabilitación completa 0,92, instalaciones y acabados 0,39, acabados 0,23,
  energética 0,15) y de calidad (básica 0,85, media 1, alta 1,25). Los coeficientes se editan en la calculadora; los
  factores de intervención y calidad están en `superficies.py`.
- **No verificado:** la estimación alta da bastantes más horas que la baja en la vivienda de la demo (935 h frente a
  389 h para 200 m² y 377.600 € de PEM); no se ha tocado (los coeficientes de las estimaciones son fijos), pero
  conviene que David lo mire con un caso real.

## P4: procedencia, bloc de notas, ficha del cliente, buscador, Catastro, autopromoción e IAE/CNAE (17/11/2026)

Rama `p04-gestion` desde `p03c-superficies`. Esquema **M37** (todo el de la fase). Un commit por tarea. Las tareas 2, 3
y 4 del archivo de la fase se hicieron en P3B y P3C.

- **Procedencia como lista** (`procedencias.py`, tabla `procedencias` con códigos fijos). Lista de partida: cliente
  anterior, recomendación, web, colegio, otro estudio, administración, concurso, inmobiliaria, otro. M37 añade los
  textos que ya había sin duplicar por mayúsculas o tildes y deja cada expediente con el nombre de la lista.
  `expedientes.procedencia` sigue siendo texto (el nombre), así las estadísticas no cambian. Desplegable con «u otra
  nueva» en el alta y en la cabecera del expediente; se edita en «Datos del estudio» (renombrar cambia los
  expedientes que la tenían; desmarcar deja de ofrecerla).
- **Bloc de notas** (`notas.py`): en la pestaña «Datos» del expediente, notas fechadas (reunión, llamada, visita,
  correo, nota) con fotos, PDF y audio en `<carpeta del expediente>/Notas/` (`AAAAMMDD_<código>_nota_NN.ext`, lista
  cerrada de extensiones, 40 MB). Si un adjunto falla no queda nada a medias. Las fotos se ven, el audio se escucha
  en la página. Se corrigen y se anulan; no se borran. **Transcripción del audio: sin hacer** (decisión pendiente);
  mientras, campo «Resumen de lo hablado».
- **Ficha del cliente:** sus expedientes, presupuestos, facturas emitidas con lo pendiente de cobro, proformas y, si
  es proveedor, sus facturas recibidas con lo pendiente de pago; cada bloque solo con su módulo y los expedientes
  según el alcance del usuario.
- **Buscador general** (`buscador.py`) en el lateral: expedientes (código, título, dirección, municipio, referencia
  catastral, cliente), clientes y proveedores, presupuestos, facturas (número) y proformas. Sin tildes ni
  mayúsculas, todas las palabras. La ruta es de todos (`permisos.LIBRES`), pero cada grupo se filtra por su módulo y
  por los expedientes visibles.
- **Traer del Catastro** (`catastro.py`): con la referencia catastral, consulta a petición el servicio público de
  datos no protegidos (`OVCCallejero.asmx/Consulta_DNPRC`, XML leído con `defusedxml`; comprobado contra el servicio
  real el 17/11/2026). Propone dirección, código postal, municipio y provincia, que se aceptan campo a campo; uso,
  superficie y año salen como información. Solo sale la referencia. Sin red o con error del Catastro, mensaje en
  llano. En las pruebas, XML inventado (`tests/datos/catastro_dnprc.xml`).
- **Cuadro de costes de autopromoción** (`autopromocion.py`), desde «Presupuestos y facturación»: parcela (ITP, o IVA
  y AJD si vende una empresa, notaría), ejecución (PEM de las superficies o de la ficha, IVA 10 %), honorarios
  (proyecto del presupuesto aceptado o % del PEM virtual; si ese presupuesto ya incluye la dirección de obra, no se
  cuenta dos veces; dirección de ejecución, coordinación de SyS, geotécnico, organismo de control e IVA 21 %), tasas
  y licencias (4 % del PEM virtual, enganches) y gestiones (registro; decenal 0,5 % y AJD de obra nueva 1,5 % solo
  si se quiere vender), con las notas *1–*5 de los Excel. **PEM virtual** = (distribuida + no distribuida × 50 %) ×
  1.000 €/m², como en E20_089, E25_009 y E25_067 (en E25_075 la no distribuida iba al 80 %: el porcentaje es
  editable). Comprobado al céntimo con el Excel de Villacastín. Versiones (`autopromocion`) y documento Word/PDF con
  la plantilla nueva `autopromocion.docx` (no sale en «Documentos» del expediente).
- **Corrección de David (17/11/2026): honorarios presupuestados y PEM virtual.** En el cuadro, proyecto y dirección de
  obra toman los importes del presupuesto (el aceptado o, si no hay, el último no rechazado), repartidos por sus fases:
  las que dependen del estudio son el proyecto; las de la obra, la dirección de obra. Su porcentaje se calcula sobre el
  PEM virtual. Debajo, las fases de cobro del presupuesto con su IVA (la tabla del lado de los Excel). Dirección de
  ejecución, coordinación de SyS y licencia siguen en % del PEM virtual. El **PEM virtual** sale de «Superficies y
  usos» y de la calculadora: (distribuida + no distribuida, garaje y porches medidos × 50 %) × módulo para presupuesto
  (1.000 €/m²), los dos editables por año en «Módulos de PEM» (`pem_modulos`, claves `virtual_modulo` y
  `virtual_no_dist_pct`), y se enseña también en el bloque del PEM del presupuesto.
- **El PEM base del cuadro se elige (David, 17/11/2026):** «Sale de» ofrece los cálculos de la calculadora de PEM con
  las superficies del expediente (`superficies.calculos_pem`): PEM estimado del estudio, coste de referencia del
  COACYLE, coste de referencia del COAL y el de «módulo para presupuesto» de los Excel. De partida, el del colegio de
  la obra (si se puede calcular) o el de módulo. Sobre él van la licencia y los honorarios en %. El cuadro guardado
  conserva los cálculos de ese momento.
- **Provincia y municipio con desplegables (David, 17/11/2026)** (`lugares.py`, `static/lugares.js`): en la ficha del
  expediente salen de la misma lista del Catastro que usa la comparación con el COACYLE, así el municipio siempre se
  encuentra (antes «La Granja de San Ildefonso» no daba coste COACYLE; en el Catastro es «Real Sitio de San
  Ildefonso»). Al cambiar la provincia, el municipio se rellena con los de esa provincia (ruta
  `GET /lugares/municipios`, módulo `expedientes`). Las forales (Álava, Bizkaia, Gipuzkoa, Navarra) no vienen en la
  lista: el municipio se escribe a mano. La lista del Catastro va **sin tildes**; un valor ya escrito con tildes se
  reconoce igual y se conserva; uno que no está en la lista se enseña con el aviso «no está en el Catastro». La
  consulta al Catastro por referencia catastral rellena provincia y municipio con estos mismos nombres.
- **Varios IAE y CNAE** (`actividades_estudio.py`) en «Datos del estudio», uno principal por clase; `metadatos.iae`
  vale siempre el IAE principal (lo usan los modelos) y ya no se escribe en el formulario de datos del estudio. M37
  pasa a la lista el IAE que hubiera.
- **Plantillas que falten (tarea 11):** en `impresos/` no hay modelo de la hoja de representación ante el
  Ayuntamiento ni de la autorización para ITE y CEE. No se inventan: se harán cuando David deje los modelos.
- Permisos: notas en `expedientes`; autopromoción en `honorarios`; procedencias y actividades en `configuracion`;
  buscador según cada resultado.
- Pruebas: 577 en la suite completa (558 al empezar). Nuevas: `test_procedencias`, `test_notas`, `test_buscador`, `test_catastro`,
  `test_autopromocion`, `test_actividades_estudio` y la ficha del cliente en `test_terceros`.
- Comprobado en el navegador con la demo de pruebas: una nota con foto en E26_001 y el cuadro de autopromoción de
  E26_004.
- **Pendiente de confirmar:** transcripción del audio (comprobar si la API de Claude admite audio y, si no, proponer
  alternativas sin instalar nada); los porcentajes de partida del cuadro (5,60 / 2,40 / 2,40 / 0,70 % del PEM virtual
  y el 50 % de la no distribuida), sacados de los Excel más recientes.
- **No verificado:** el documento Word/PDF del cuadro con Word (se ha generado el .docx en las pruebas, no el PDF).

## P5: claves separadas, copias y restauración, selector de entidad (17/11/2026)

Rama `p05-claves-copias` (desde `p04-gestion`), un commit por tarea. Sin migración de esquema (lo nuevo es propio de
cada equipo: almacén de claves, `metadatos` no sincronizados y `equipo.json`); la siguiente libre sigue siendo M38.

- **El almacén no pisa** (`claves.ClaveYaExiste`): guardar otra clave con un nombre que ya tiene una distinta falla
  con un texto en llano, salvo `sustituir=True` a propósito. Crear, unirse e importar comprueban antes de escribir
  nada. Restaurar con la clave de recuperación sobre un id con otra clave pide confirmarlo (`sustituir`).
- **Dos claves por entidad.** Maestra (`entidad:<id>`, la de recuperación: copias y diarios) y local
  (`local:<id>`, cifra la base de este equipo). Las bases anteriores se convierten al abrirlas: la local se guarda
  primero, después `rekey`, se cierra y se reabre con ella. `rotar_clave_local` (sustituye a `cambiar_clave`) usa
  un nombre provisional (`local-nueva:<id>`); `abrir_entidad` prueba local → provisional (y termina el cambio) →
  maestra (y convierte). Probado con cortes en cada paso. En la base va una **huella** de la maestra
  (`metadatos.huella_maestra`, no se sincroniza) para rechazar la clave de recuperación de otra entidad sin
  descifrar nada con ella. Una base cuya clave local se perdió no se abre con la maestra: se restaura una copia o
  se rehace desde los diarios (el mensaje lo dice).
- **Copias con la maestra**: la API de copia de SQLite vuelve a cifrar cada página con la clave del destino, así
  que no hace falta el paso por un temporal. `copias.restaurar` copia a un temporal, lo pasa a la clave local del
  equipo (la que hubiera o una nueva), lo renombra y guarda la maestra en el almacén. Probado: copia en el equipo A,
  restaurada en el B (otro almacén) con solo la clave de recuperación; y las copias de antes de P5 se restauran.
- **Copia antes de migrar** el esquema en `<datos>/antes-de-migrar/<id>_M<nn>_<fecha>/` (los tres archivos de la
  base), las 5 últimas por entidad; si la migración falla, el mensaje dice dónde está.
- **Segunda carpeta de copias** (`copias2` en «Este equipo», opcional y sin crearla si no está): cada copia diaria
  se duplica allí; si no está disponible se avisa y se sigue. Avisos: mismo disco que los datos sin segunda carpeta
  («Este equipo» y «Copias y claves»); en Inicio, sin copias o la última de hace más de 7 días, segunda carpeta no
  disponible, y restauración nunca probada o de hace más de 12 meses (`metadatos.copia_probada`, de este equipo).
- **Configuración → Copias y claves** (solo socios; sale el bloque de copias de Inicio): lista, «Hacer copia
  ahora», «Probar» (restaura en una carpeta temporal junto a los datos, `quick_check`, `foreign_key_check`,
  asientos cuadrados y recuento; anota la fecha), «Restaurar…» (hay que escribir el nombre de la entidad; queda en
  `pendiente-<id>.json` junto a `equipo.json` y se hace en el siguiente arranque, antes de abrirla; se intenta una
  vez), exportar con contraseña (`.cgexp`), en abierto a Excel y a SQLite sin cifrar (con aviso), clave de
  recuperación (pide la contraseña del socio; sin contraseña, primero hay que ponerla) y «Cambiar la clave de este
  equipo».
- **Pantalla de entidades** (`web/lanzador.py`, envoltorio WSGI). Atiende `/entidades…` y, sin entidad abierta,
  todo; lo demás va a la aplicación de la entidad abierta (`crear_app` igual que antes). Abrir, crear (enseña la
  clave de recuperación como en P1), importar una exportación (subida), abrir con la clave de recuperación (bases sin
  clave en este equipo) y abrir la demo. Sin `--entidad` se abre la última usada (`equipo.json`, sección
  «entidades»: `ultima_entidad` y fecha de uso de cada una); si no hay, esta pantalla. Una entidad cada vez;
  «Cambiar de entidad» en la cabecera; banda «DATOS DE PRUEBA» en la demo.
- **Sesión del proceso** (`sesion.Puerta`): clave de las cookies, códigos de entrada, clave de reentrada y testigo
  de formularios valen para todo el proceso: cambiar de entidad no pide volver a entrar. El usuario (P2) se elige
  en cada entidad (la sesión guarda la entidad y, si cambia, olvida el usuario). El archivo de instancia va por
  puerto (`instancia-puerto-8765.json`): un segundo arranque en el mismo puerto pide un código a la instancia viva.
- **waitress** con un hilo de trabajo en lugar del servidor de desarrollo de Flask (en `pyproject.toml` y
  `requisitos-fijados.txt`). Como la base se abre en el hilo principal y la usa el de waitress, la conexión se crea
  con `check_same_thread=False` (nunca dos hilos a la vez).
- **Comprobación de salud** (`salud.py`; `python -m cerengest.mantenimiento comprobar --entidad <id>`):
  `quick_check`, referencias rotas, asientos descuadrados, operaciones activas sin asiento, documentos de
  expedientes y recibidos cuyo archivo falta. Sola una vez por semana al abrir la entidad; lo encontrado sale en
  Inicio (socios). Solo informa.
- `entidad.ErrorEntidad` pasa a ser `ValueError` para que la web lo enseñe como error de negocio.
- Pruebas: 626 en la suite completa (577 al empezar). Nuevas: `test_copias_web`, `test_lanzador`, `test_salud` y
  casos en `test_entidad` y `test_copias`. `conftest.equipo_nuevo()` simula otro equipo (almacén vacío): desde P5
  dos «equipos» de una prueba no pueden compartir almacén.
- **Aceptación con datos de hoy** (sobre copias, con el almacén de Windows solo leído): `demo` (M36) y
  `ceren_prueba` se convierten a clave local, hacen su copia de antes de migrar, se vuelven a abrir, y sus copias
  antiguas de `D:\CerenGEST\copias` se restauran con los mismos datos (127 expedientes, 594 terceros y 397
  asientos en `ceren_prueba`). Comprobado en el navegador: «Copias y claves» (copia y prueba) en la demo de
  pruebas, y la pantalla de entidades (crear, cambiar a la demo, banda) con un lanzador aislado.
- **Al abrir de verdad la demo y `ceren_prueba`** la primera vez, se convierten a clave local: el almacén de Windows
  gana `local:demo` y `local:ceren_prueba`. Sus copias antiguas siguen valiendo con la clave de recuperación.
- **Pendiente de confirmar:** carpeta del segundo destino de copias (disco externo o segunda nube; por defecto,
  ninguna); la exportación en abierto a SQLite se ha hecho (por defecto, sí).
- **No verificado:** restaurar desde la pantalla de verdad (en la demo de pruebas `pendiente-demo.json` iría junto
  al `equipo.json` real, así que solo se ha probado en las pruebas automáticas); la página de la clave de
  recuperación impresa en papel; arrancar con `python -m cerengest.web` contra el almacén de Windows real (se ha
  probado el mismo arranque con un almacén en memoria y waitress).

## P6, parte A: sincronización real entre equipos de socios (18/11/2026)

Rama `p06a-sincronizacion` (desde `p05-claves-copias`), un commit por tarea. Esquema **M38** y **M39** (la siguiente
libre es M40). Con esto se cumple el **hito B** (dos equipos de socios).

- **A1 · Datos iniciales iguales.** `bd.id_fijo(*partes)` (uuid5 de un espacio propio). Catálogo de tareas, costes de
  personal e indirectos de la calculadora usan id fijo (categoría + nombre; año + grupo; año + concepto). M38 pasa a
  id fijo las filas que coinciden con la configuración inicial (también en `tareas_sugeridas` y en la entrada
  guardada de los presupuestos); las del usuario conservan su id. **Las migraciones ya no van al diario**
  (`esquema.migrar` pone `sync_control.aplicando = 1` dentro de cada migración). Las tablas con datos iniciales de
  P3–P4 ya tenían claves fijas: la prueba compara todas las tablas entre dos equipos.
- **A2 · Compartimentos** (`sync_mapa.py`): módulo y expediente de cada tabla (una prueba falla si una tabla no
  tiene sitio), claves por compartimento (HKDF de la maestra con `CerenGEST v2|época|compartimento`; época 1 hasta la
  parte B) y columnas que viajan juntas (presupuestos, proformas, líneas de IVA, estimaciones de PEM, hitos,
  operaciones, costes de obras): si cambia una, el evento lleva todas y ganan o pierden a la vez. Tablas de P3–P4
  repartidas con el criterio del plan (`expediente_superficies` en expedientes; `actividades_estudio`,
  `tipologias_edificio` y `pem_modulos` en configuración; `usuario_expedientes` y `compartimento_epocas` en admin).
- **A3 · Diario versión 2** (`sync_diario.py`, `sync_recepcion.py`), con el formato del plan:
  `g<generación>/<usuario>/<equipo>.cglog`, líneas `2:etiqueta:seq:hash_anterior:carga:firma`, AES-256-GCM con la
  clave del compartimento y datos asociados de entidad, generación, equipo, número, etiqueta y hash, y firma Ed25519
  de cada equipo. Decisiones tomadas:
  - **Clave de firma** en el almacén como `firma:<entidad>:<equipo>` (con el id del equipo: cada vez que un equipo se
    vincula o se une estrena clave). La pública va en `dispositivos.clave_firma` (M39).
  - **Alta de un equipo de socio**: su fila de `dispositivos` llega en su propio diario cifrada con la clave
    `admin`, que solo tienen quienes tienen la maestra. Así se rompe el círculo «para comprobar la firma hace falta
    la pública, que viene en el mismo diario». A los colaboradores (parte B) los da de alta un socio.
  - **Compartimentos de expediente**: el primer uso de `exp:<id>:<módulo>` se anuncia en admin con una fila de
    `compartimento_epocas` (la tabla de épocas de B5), para que los demás socios sepan que existe y deriven su
    clave. Al leer se descifra en varias pasadas.
  - Una fila que **cambia de expediente** sale como baja en el compartimento antiguo y alta completa en el nuevo.
  - Comprobaciones al leer cada diario ajeno: que sigue empezando por lo ya leído (`sync_lecturas` guarda posición,
    número y hash de la última línea), números sin huecos, cadena de hashes, firma de un equipo dado de alta,
    descifrado, que el evento sea de ese equipo y ese usuario, que la tabla sea del módulo del compartimento, y reloj
    a menos de 24 h por delante. **Si falla, no se aplica nada de ese archivo** ni se da por leído, y queda aviso en
    `sync_avisos` (local, M39); los demás archivos se aplican. Con la maestra, una línea que no se descifra es un
    error. Entre socios, una fila que no cuadra con su compartimento (otro equipo la cambió de expediente a la vez)
    se aplica igual; para un equipo de acceso limitado se rechazará (parte B).
  - El propio diario: antes de escribir se comprueba que sigue terminando en la última línea que escribió este
    equipo; si no (lo han tocado o se ha restaurado una copia), no se envía nada.
- **A4 · Fotos** (`sync_fotos.py`): copia con la maestra en `g<n>/_fotos/<AAAA-MM>_<equipo>.cgfoto`, sin lo propio
  del equipo (de `metadatos` solo quedan los datos sincronizados, la versión del esquema y la huella de la maestra;
  sin cambios pendientes ni avisos), con las versiones de cada campo y lo leído de cada diario, incluido el suyo. La
  hace cada equipo de socio la primera vez que sincroniza en el mes; se conservan 3 por equipo. **Unirse** parte de la
  más reciente (por mes y fecha del archivo; si no se abre, la anterior), la pasa a la clave local, migra y aplica
  lo posterior de los diarios. Sin foto: «Abre CerenGEST en un equipo que ya tenga la entidad y sincroniza».
- **Restaurar una copia de una base sincronizada** (no estaba en el plan, pero sin ello el equipo quedaba
  bloqueado): `sincronizacion.estrenar_equipo` da al equipo un id y una clave de firma nuevos; su diario anterior
  pasa a leerse como el de otro equipo y devuelve lo que se envió después de la copia. Lo que la copia tenía sin
  enviar se descarta (casi siempre se envió en los 5 minutos siguientes y vuelve por esa vía).
- **A5 · En la aplicación.** «Configuración → Sincronización» (solo socios): vincular (crea el último nivel de la
  carpeta si falta; sube todo y hace la primera foto), estado, equipos, avisos con «Visto» y «Sincronizar ahora».
  Pantalla de entidades: «Unirme a una entidad que ya existe». `sync_hilo.Sincronizador`: al abrir, cada 5 minutos y
  al cerrar, con su propia conexión; `busy_timeout = 5000` en todas las conexiones. Sin carpeta (Dropbox parado) se
  anota el error y se reintenta. Punto de color con la hora en la cabecera; Inicio enseña el estado en lugar del
  párrafo fijo.
  - **Referencias rotas**: tras aplicar un lote, las que ha roto ese lote (no las que ya estaban) quedan como aviso;
    no se deshace nada.
  - **Cambios cruzados**: cada cambio lleva la versión que pisaba de cada campo (`previas`). Si llega uno que pisa
    un valor puesto en este equipo sin haberlo visto, gana el más reciente y queda aviso con los dos valores. Un
    cambio posterior que sí lo había visto no avisa. Pantalla «Cambios cruzados»: reponer el de aquí (cambio nuevo)
    o dejar el otro; lo de contabilidad e impuestos no se repone desde ahí.
  - **Códigos repetidos** (expedientes, clientes y proformas): pantalla con los registros y «Cambiarle el código»
    (siguiente libre con el mismo prefijo). Si el expediente ya tenía documentos, se avisa de moverlos a mano.
  - El historial de cambios (P2) ya recogía lo recibido.
- Pruebas: 679 en la suite completa (626 al empezar). Nuevas: `test_sync_mapa`, `test_sync_diario` (manipulaciones:
  línea quitada, intercambiadas, copiada de otro archivo con y sin la cadena rehecha, recortado, sustituido con el
  mismo largo, firma de un equipo no dado de alta o con otra clave, tabla con la clave de otro compartimento, evento a
  nombre de otro equipo, reloj adelantado, un archivo rechazado no frena los demás), `test_sync_fotos`,
  `test_sync_web`, `test_sync_avisos` y `test_sync_aceptacion` (dos socios con expediente, presupuesto, gasto,
  factura, cobro y cierre; tres equipos; Dropbox parado).
- **Pendiente de confirmar:** cada cuánto se sincroniza (5 minutos) y cuántas fotos se guardan (3 por equipo).
- **No verificado:** dos PC de verdad con Dropbox de verdad (con el retraso real de subida y bajada); el hilo con el
  almacén de Windows real (probado con un almacén en memoria); la pantalla de entidades «Unirme…» en el navegador
  (probada con el cliente de pruebas). Para probarlo a mano: en el PC del estudio, Configuración → Sincronización →
  Vincular con la carpeta de Dropbox; en el otro, pantalla de entidades → «Unirme a una entidad que ya existe» con la
  misma carpeta, el id y la clave de recuperación; crear algo en cada uno y ver que llega en menos de 5 minutos.

## P6, parte B: equipos con acceso limitado (colaboradores) (18/11/2026)

Rama `p06b-colaboradores` (desde `p06a-sincronizacion`). Esquema **M40** (la siguiente libre es M41). Con esto se
cumple el **hito C** (un colaborador externo en su propio equipo). Commits: motor (B1–B5 juntos, porque las piezas
dependen unas de otras dentro de `sincronizar`), pantallas de B1 y B3, pantalla de B5.

**Formato final.**
- Carpeta de sincronización (socios): `<carpeta>/<entidad>/g<n>/<usuario>/<equipo>.cglog` (diario v2 de la parte
  A), `g<n>/_fotos/` y, nuevo, `g<n>/_accesos/<destino>.<emisor>.cgacc` (paquetes con la maestra nueva tras una
  rotación).
- **Carpeta de intercambio** de cada colaborador (decisión de David del 17/11), **al lado** de la de sincronización
  (Dropbox no deja compartir una carpeta dentro de otra compartida); su nombre va en la tabla `intercambios`:
  - `<intercambio>/<entidad>/_solicitudes/<usuario>-<equipo>.json`: claves públicas del equipo que pide acceso;
  - `<intercambio>/<entidad>/g<n>/_accesos/<equipo>.<emisor>.cgacc`: su paquete de acceso;
  - `<intercambio>/<entidad>/g<n>/<usuario>/<equipo>.cglog`: el diario del colaborador (lo leen los socios);
  - `<intercambio>/<entidad>/g<n>/<socio>/<equipo socio>.cglog`: lo que cada equipo de socio le reenvía.
- **Paquete** (`sync_paquetes.py`): JSON con el contenido cifrado para la clave de recepción X25519 del destino
  (X25519 efímera + HKDF-SHA256 + AES-256-GCM, datos asociados entidad|emisor|destino) y firma Ed25519 del emisor
  sobre todo el sobre. Para un equipo limitado lleva solo: claves de sus compartimentos (todas sus épocas), sus
  permisos y expedientes, los datos comunes (categorías y tipos de encargo, campos de la ficha, fases, actividades,
  personas del estudio **sin coste hora**, nombres de usuarios sin correo ni contraseñas salvo la suya, nombre de la
  entidad) y las claves públicas de los equipos de socio. Nunca la maestra ni claves `admin` o `mod:` de
  contabilidad, clientes, configuración, impuestos o personal. Se rehace cuando cambia su contenido (huella local en
  `sync_paquetes`). El destino usa el más reciente por su sello HLC con firma válida de un equipo de socio conocido.
- **Reenvío** (`sync_reenvio.py`): las líneas de un diario no se pueden copiar sueltas a otro archivo (van
  encadenadas y atadas a él), así que cada equipo de socio escribe un diario propio en cada carpeta de intercambio
  **sacado del estado**: cada fila de los compartimentos del colaborador que ha cambiado aquí (por orden de llegada,
  `sync_versiones.orden`, M40) sale con el sello de cada campo, y el colaborador aplica «gana el más reciente» como
  los demás. Un compartimento recién dado se reenvía entero. Esas líneas llevan el canal `a:<usuario>` en los datos
  asociados (`sync_diario`), para que no puedan pasar de un archivo a otro.
- **Código de comprobación**: 8 cifras del SHA-256 de las claves públicas. Va en los dos sentidos: el socio teclea el
  del equipo que pide acceso (si no coincide, no se aprueba); el colaborador teclea el del equipo del socio antes de
  crear su copia (el primer paquete se acepta así; los siguientes solo si los firma un equipo de socio ya conocido).

**Decisiones tomadas.**
- **B1.** Un socio no entra por solicitud: los equipos de socio se unen con la clave de recuperación (A4). Al
  aprobar, el equipo debe ser del usuario dueño de la carpeta de intercambio donde está la solicitud. Pantallas:
  entidades → «Pedir acceso a una entidad» (y «Crear mi copia» cuando llega el paquete); Usuarios → Equipos
  (solicitudes, aprobar con el código, código de este equipo, equipos con «Dar de baja», carpeta de intercambio de
  cada usuario limitado). Los equipos de socio estrenan clave de recepción en su primera sincronización.
- **B2.** Compartimentos de un usuario limitado: `exp:<id>:<módulo>` de cada expediente que ve (asignados, o todos
  si su alcance es «todos», como los empleados) y cada módulo con nivel ≥ 1 que tenga tablas por expediente, más
  `mod:horas` si tiene horas. Al aprobar o rehacer un paquete se anuncian en `compartimento_epocas` (para que los
  demás socios puedan leer lo que escriba).
- **B3.** `entidad.crear_copia_limitada`: mismo esquema y datos iniciales, clave local, sin maestra
  (`metadatos.acceso_limitado`, propio del equipo). Copias diarias con la clave local. `expediente_contactos` (M40,
  módulo expedientes) lo mantienen los equipos de socio a partir de promotores, representantes y técnicos, con ids
  fijos (todos llegan al mismo resultado); en la ficha lo ve quien no tiene clientes. Las bolsas y el plan de cuentas
  de partida están en la copia (son datos iniciales del esquema), sin movimientos.
- **B4.** Lo que escribe un equipo limitado se valida en cada equipo de socio con los permisos **del momento del
  evento** (`accesos_periodos`, M40: una foto de los permisos de cada usuario con «desde» y «hasta», al milisegundo,
  anotada por `usuarios` en cada cambio). Se exige: equipo activo, nivel 2 en el módulo, expediente asignado, y que la
  fila (como está y como quedaría) sea del compartimento de la clave. **Cambio respecto a la parte A, aprobado por
  David el 18/11:** si falla una de estas reglas se descarta **solo ese cambio** con aviso (clase `acceso`) y el
  archivo sigue avanzando; si falla la cadena, la firma o el descifrado, se para el archivo como en la parte A (si no,
  un cambio indebido bloquearía para siempre al colaborador).
- **B5.** Quitar un expediente o un módulo, o desactivar a un usuario limitado o dar de baja su equipo, sube la época
  de los compartimentos que pierde. Un socio que deja de serlo no sube épocas: tenía la maestra, lo que protege es la
  rotación. **Rotación** (Copias y claves → «Preparar una clave nueva», con la contraseña del socio): enseña la clave
  de recuperación nueva y exige teclear su último grupo; entonces sincroniza lo pendiente, escribe un paquete con la
  maestra nueva para cada equipo de socio activo (en `g<n>/_accesos/`), guarda la maestra anterior en
  `claves_anteriores` (admin), pasa a `g<n+1>`, vuelve a subir todo y hace foto. Los demás equipos de socio, al
  sincronizar, envían y leen lo último de la generación vieja y pasan a la nueva; los colaboradores reciben su paquete
  en la generación nueva. El hilo de sincronización lee la maestra del almacén en cada vuelta. Tras rotar, hay que
  cerrar y volver a abrir la entidad en ese equipo para que las copias usen la clave nueva.
- **B6.** El módulo `obra` aún no tiene tablas (P9): en las pruebas, lo que edita la colaboradora son sus horas.

**Qué protege.**
- Un colaborador, con todo el contenido de la carpeta de sincronización y de la suya, y su almacén de claves, no
  descifra ninguna línea que no sea de sus compartimentos (probado línea a línea).
- Nada de lo que escriba fuera de lo suyo llega a aplicarse en los equipos de socio: otro expediente, otro módulo,
  contabilidad, un expediente que ya no tiene o desde un equipo dado de baja. Si escribe a nombre de otro usuario o
  de otro equipo, se para el archivo entero.
- Lo que se escribe después de quitarle un acceso va con claves de época nueva que no recibe.
- Quien controle la cuenta de Dropbox puede borrar, retrasar o dejar de entregar archivos, pero no leerlos, ni
  falsificarlos, ni cambiarlos de sitio sin que se note (firmas, cadena, canal y datos asociados). Una solicitud
  falsa no pasa la comprobación del código por teléfono; un paquete falso no lo firma ningún equipo de socio conocido.
- Un socio dado de baja no recibe la maestra nueva ni puede leer la generación nueva.

**Qué no protege.**
- Quien tuvo acceso conserva lo que ya leyó (en su base y en las líneas que ya tenía); no se puede «desleer».
- El sello de tiempo de un evento lo pone el equipo que lo escribe: un programa manipulado podría fechar un cambio
  antes de que le quitaran el acceso, y se aceptaría si entonces lo tenía.
- Si un cambio del colaborador se rechaza, en su equipo sigue estando (su copia queda distinta en ese dato hasta
  que otro cambio lo pise); el socio ve el aviso.
- El primer paquete se acepta tras la comprobación del código por teléfono; si la persona no la hace y alguien con
  acceso a su carpeta de intercambio pusiera un paquete falso, recibiría datos falsos (no obtendría nada del estudio).
- Una fila que cambia de expediente no se borra del equipo del colaborador que deja de tenerla (deja de recibir sus
  cambios). Los archivos de los expedientes (planos, fotos) no van por aquí: se comparten por Dropbox a mano.
- Restaurar una copia hecha antes de una rotación: la maestra anterior está en `claves_anteriores`, pero la pantalla
  de copias aún no la usa (en «Ideas para después»).

- Pruebas: nuevas `test_sync_colaboradores` (solicitud y códigos que no coinciden, lo que ve C, C no descifra nada
  ajeno, lo de C llega a A y B, rechazos en A y B, evento a nombre de otro usuario, quitar y asignar expediente, baja
  del equipo, rotación con tres equipos y sin el socio dado de baja, periodos de acceso, migración M40) y
  `test_sync_colaboradores_web` (Usuarios → Equipos, pedir acceso y crear la copia desde la pantalla de entidades,
  todas las pantallas de la colaboradora sobre su copia, rotación desde Copias y claves). Vistas en el navegador con
  una demo de socio y colaborador: Usuarios → Equipos y la copia del colaborador (solo su expediente, contactos).
- **No verificado:** dos o tres PC de verdad con Dropbox de verdad y carpetas compartidas; el almacén de Windows real
  (las pruebas usan uno en memoria); la demostración con tres carpetas en un mismo PC (socio, socio y colaborador)
  queda para hacerla con David.

## P17: agenda y dietario (18/11/2026)

Rama `p17-agenda` (desde `p06b-colaboradores`). Esquema **M41** (la siguiente libre es M42). Plan aprobado por David
el 18/11/2026 con los valores por defecto de la fase. Commits: tablas y módulo (1), núcleo y fuentes (2),
anotaciones (3), pantallas, cambios de fecha, ausencias, avisos, impresión y `.ics` (4–8, juntos porque comparten
`web/agenda_web.py`), copia del colaborador y demo (9–10).

- **M41:** `agenda_eventos`, `agenda_participantes`, `agenda_excepciones`, `agenda_notas_dia`,
  `agenda_preferencias` y `agenda_calendario_fiscal`, como en la fase. `hitos_facturacion.fecha_prevista` ya existía
  (M36, P3C): no se añade. En `sync_mapa`: anotaciones en `exp:<id>:agenda` si tienen expediente y en `mod:agenda` si
  no; participantes y excepciones siguen a su anotación; notas del día, preferencias y calendario fiscal en
  `mod:agenda`.
- **Módulo `agenda`** (`usuarios.MODULOS`): socio y empleado, edición; colaborador, consulta; asesoría, sin acceso.
  Sin migración de permisos (convención): los usuarios que ya existían se quedan a 0 hasta que un socio se lo dé.
- **La agenda no copia fechas** (`agenda.py`, lista `FUENTES`): entrega y visita al encargo (expedientes), fin
  previsto de la planificación (horas), hitos con fecha y presupuestos sin respuesta a los 15 días y que caducan
  (honorarios), ausencias y festivos, impuestos (impuestos) y facturas recurrentes que faltan (contabilidad). Cada
  fuente se consulta solo con el módulo de su origen y con el filtro de expedientes visibles. Los hitos sin fecha van
  en una lista aparte. El dietario («Hecho») lee partes de horas (quien solo ve lo asignado, solo los suyos), notas
  del bloc, documentos generados y presupuestos enviados ese día.
- **Decisiones tomadas (no estaban cerradas en la fase):**
  - Ausencias y festivos se leen con el módulo `agenda`, no con `configuracion` (si no, un empleado no vería las
    vacaciones de nadie). Las ausencias propias se cambian con la agenda en edición; las de otros, solo los socios.
    A quien no es socio, las ajenas salen como «Ausente».
  - Cambiar desde la agenda una fecha de otro sitio exige el permiso de edición **del origen** y, además, el de la
    agenda (la ruta es del módulo agenda). Con los perfiles de partida coinciden.
  - Calendario fiscal: sin filas guardadas para un ejercicio se usa el de partida (303 y 111 trimestrales; 390, 190
    y 347; 184 si la entidad es comunidad de bienes; 349 solo si alguna vez se presentó), calculado sin escribir.
    Al guardarlo en «Calendario de impuestos» (módulo impuestos), lo guardado manda y quitar un modelo = no se
    presenta. Fechas de partida: 20 de abril, julio y octubre; 4T del 303 y 349 el 30 de enero y del 111 el 20 de
    enero; 390 el 30 de enero; 190 y 184 el 31 de enero; 347 el último día de febrero. Si cae en sábado, domingo o
    festivo, el siguiente día hábil.
  - Repetición mensual en un día que el mes no tiene (31, 29 de febrero): el último día del mes. Una repetición no
    sale como «atrasada»: se marca hecha la serie entera.
  - «Solo lo mío»: lo que creó el usuario, lo que tiene su persona entre las implicadas y lo del estudio sin persona
    (impuestos, festivos); no las ausencias de otros.
  - Al marcar hecha una reunión con expediente, su texto pasa al bloc de notas si se marca la casilla (marcada de
    partida en reuniones, llamadas y visitas).
  - **Copia del colaborador:** solo recibe `exp:<id>:agenda` de sus expedientes, no `mod:agenda`
    (`sync_accesos.SOLO_POR_EXPEDIENTE`), así no le llegan las anotaciones generales, las notas del día ni las
    preferencias de los demás. Los festivos van en su paquete (datos comunes); las ausencias no (llevan el motivo).
    Lo que apunte en su equipo fuera de sus expedientes (su nota del día, sus filtros) se queda en su equipo.
- **Pantallas** (`web/agenda_web.py`): Gestión → Agenda con mes (hasta 4 líneas y «+N más», festivos sombreados,
  ausentes de cada semana), semana (de 8 a 20, sábado y domingo estrechos), lista (30 días o el intervalo elegido) y
  día (previsto, hecho, nota del día personal, apuntar una ausencia). Filtros guardados por usuario. Cada clase con
  color y letra. Formulario único de anotación (desde la agenda, un día o el expediente; título, fecha, hora,
  expediente y clase a la vista, el resto plegado). Bloque «Hoy y próximos 7 días» y avisos en Inicio; «Agenda del
  expediente» en la ficha. Hoja de estilos de impresión.
- **Avisos** (no bloquean): en Inicio, lo de hoy, lo atrasado sin marcar (60 días), lo que entra en su aviso previo
  y las entregas que caen en una semana de ausencia de su responsable; al guardar una anotación, festivo,
  participante ausente y cita con hora que se pisa (sin hora de fin cuenta una hora); al apuntar o mover una
  ausencia o una entrega, las entregas que quedan con retraso en la planificación.
- **Archivo de calendario** (`agenda_ics.py`): iCalendar escrito a mano, con lo que el usuario ve (con sus filtros),
  de hoy a 90 días por defecto, en la carpeta de exportaciones; UID estable por evento (no cambia al mover la fecha);
  aviso de que sale sin cifrar.
- **Demo:** cinco anotaciones (reunión, visita de obra, llamada, reunión semanal y un recordatorio privado), dos
  festivos locales inventados, visita al encargo de E26_003 y fecha prevista en cuatro hitos.
- **Pendiente de confirmar (valores puestos):** las vacaciones no necesitan visto bueno; semana de 8 a 20; sin
  calendario propio en Outlook; nota del día personal; sin recordatorios fuera del programa. Además: las fechas de
  partida del calendario fiscal (sobre todo el 111 del 4T el 20 de enero y el 347 a final de febrero).
- Pruebas: 740 en la suite completa (697 al empezar). Nuevas: `test_agenda` (M41, compartimentos),
  `test_agenda_fuentes` (cada fuente dentro y fuera del intervalo, expediente no visible, colaborador sin fechas
  económicas, repeticiones semanal con fin, mensual en día 31, anual en 29 de febrero, excepción y anulación de una
  vez, visibilidad, filtros, impuestos del sábado al lunes y tachados, fin previsto con retraso, dietario),
  `test_agenda_anotaciones`, `test_agenda_web` (alta desde el expediente, acciones, filtros, cambiar la entrega con
  historial, permisos del origen, ausencias y aviso de retraso, avisos de Inicio, `.ics` vuelto a leer, colaborador)
  y la agenda en la copia del colaborador en `test_sync_colaboradores`.
- Comprobado en el navegador con la demo de pruebas: mes, semana, lista y día, alta de una reunión con los avisos de
  festivo y de cita que se pisa, Inicio y la agenda del expediente E26_001.
- **No verificado:** importar el `.ics` en Outlook y en un móvil de verdad; la impresión en papel (solo la hoja de
  estilos); la agenda en la copia de un colaborador con dos PC y Dropbox de verdad (probada con tres equipos en
  carpetas de prueba). La prueba de P6 `test_periodos_de_acceso` falló una vez por coincidir en el mismo milisegundo
  (no es de P17; anotada en «Ideas para después» de la fase).

### P17: respuestas de David y cambios (18/11/2026, noche)

- **Vacaciones:** sin visto bueno (como estaba).
- **Vistas:** semana (con horas), 2 semanas, 4 semanas, mes, trimestre (rejilla de semanas, 2 líneas por día) y año
  (12 meses pequeños con el número de cosas de cada día), además de lista y día.
- **Nota del día:** personal, con «Compartirla con el resto del estudio»; las compartidas salen en el día de los
  demás usuarios con agenda (no en la copia de un colaborador, porque van en `mod:agenda`). **M42:**
  `agenda_notas_dia.compartida` y `agenda_calendario_fiscal.domiciliacion` (M42 se amplió en la misma sesión, antes
  de usarse en ninguna base real; la siguiente libre es M43).
- **Fechas de impuestos:** comprobadas en el calendario del contribuyente de 2026 de la sede de la AEAT (303, 111 y
  349 el 20 de abril, julio y octubre; 4T de 2025: 303 y 349 el 30 de enero, 111 el 20; 390 el 30 de enero; 190 y 184
  el 2 de febrero y 347 el 2 de marzo, por caer en sábado). Las de partida dan esas mismas fechas; una prueba las
  fija. El calendario de 2027 aún no está publicado. Nuevo: **último día para domiciliar** el 303 y el 111 (el 15 del
  mes; 4T: 25 de enero el 303 y 15 el 111, regla general de la sede; en 2026 la sede dio el 27 para el 303, que se
  escribe a mano en «Calendario de impuestos»).
- **Google Calendar (elegido por David: «Conexión con Google», en lugar de un archivo por enlace):**
  `agenda_google.py` pone la agenda de cada usuario en un calendario «CerenGEST» de su cuenta, de un solo sentido.
  - Servicio externo nuevo, aprobado por David. Permiso mínimo `calendar.app.created` (solo calendarios que crea
    CerenGEST). OAuth de aplicación de escritorio con PKCE y vuelta a `http://127.0.0.1:<puerto>/agenda/google/vuelta`;
    la vuelta (GET) no guarda nada: se termina con un botón.
  - Cliente de Google (id y secreto) por equipo y permiso de cada usuario por entidad, en el almacén de Windows. Lo
    enviado (huella por evento) y las opciones, en `equipo.json` (sección «google»): nada en la base ni en Dropbox.
  - Qué sale: lo que el usuario ve (de partida «solo lo mío»), de hace 30 días a un año: título, fechas, horas, clase
    y código del expediente; lugar y notas solo si se marca. Sale sin el cifrado de CerenGEST, con aviso al conectar.
  - **Cuándo (excepción a «nada sale sin pedirlo en ese momento», por la elección de David):** «Enviar ahora» y, si
    el usuario lo deja marcado (de partida sí), un hilo que cada 5 minutos, y tras cada cambio, manda solo lo
    cambiado mientras CerenGEST está abierto en ese equipo.
  - Recordatorios de Google por evento: 30 minutos antes (ajustable) en lo que tiene hora; el día anterior a las 9:00
    en lo de todo el día; más los días de «avisar antes». Festivos, fin previsto, lo hecho y las ausencias de otros,
    sin aviso. Lo que se quita de la agenda se borra de Google; lo pasado (más de 30 días) se deja.
  - El archivo `.ics` sigue para quien no quiera conectar.
- Pruebas nuevas: `test_agenda_google` (con un Google de mentira, sin red: conexión, estado de un solo uso, envío solo
  de lo cambiado, borrado, privado y detalles, token renovado, calendario borrado en Google, envío automático,
  desconectar, pantallas), fechas de la AEAT y domiciliación en `test_agenda_fuentes`, M42 y nota compartida en
  `test_agenda`.
- **No verificado:** la conexión con una cuenta de Google de verdad (hace falta el cliente del proyecto de Google
  Cloud de David). Para probarlo: Agenda → Google Calendar, seguir los pasos de la pantalla, conectar, y ver el
  calendario «CerenGEST» en Google y un recordatorio en el móvil.
- **Arreglo de P6 encontrado al probar la agenda en la copia del colaborador:** el reenvío «desde el estado» partía
  cada fila en un cambio por sello; si una fila se había cambiado después de crearla (un expediente: su
  «modificado»), el primer cambio llegaba sin esa columna obligatoria y la copia del colaborador no podía crear la
  fila (fallaba a veces, según el orden). Ahora el primer cambio de cada fila reenviada lleva la fila entera
  (`sync_reenvio._eventos_fila`); los siguientes dejan cada campo con su sello. Prueba nueva
  `test_expediente_cambiado_antes_de_darselo`.
- Pruebas: 755 en la suite completa.

## P7: pulido de la contabilidad (18/11/2026)

Rama `p07-contabilidad` (desde `p17-agenda`), sin subir ni fusionar. Esquema **M43–M47** (siguiente libre: **M48**).
Orden: por decisión de David, los módulos se partieron **al principio** (tarea 9) y después 1, 2 (gasto), 3, 4, 5, 6,
7 y 8; más la **tarea 10, remesas de cobro**, añadida por David al aprobar el plan.

- **Tarea 9 · paquetes.** `operaciones.py` → `cerengest/operaciones/` (bolsas, tipos, cálculo, común, preparar
  ingresos / gastos / socios e impuestos / otras, preparar, guardar, consultas, IVA, bienes, amortizaciones);
  `modelos.py` → `cerengest/modelos/` (un archivo por modelo, `comun.py` y `flujo.py`). `__init__` reexporta los mismos
  nombres; las pruebas pasaron sin tocarlas. `_Preparar` se compone de clases parciales. Únicos cambios de línea:
  importaciones relativas, el nombre de cada clase parcial y la ruta de `disenos/` (sube un nivel).
- **Tarea 1 · resultado y balance** (`informes_contables.py`). En «Resumen y operaciones»: resultado de cada mes y
  acumulado, con el año anterior, sin la regularización del cierre; debajo, el resultado fiscal (contable − otros
  ingresos + no deducible = rendimiento de `modelos.rendimiento_fiscal`). Balance abreviado de pymes a 31/12 (o a hoy)
  por epígrafes según el prefijo; cuentas, clientes o proveedores con saldo contrario cambian de lado; las 6 y 7, como
  «Resultado del ejercicio» y «de años anteriores sin cerrar»; las 557x, en patrimonio (lo retirado resta). Si no
  cuadra, diferencia en rojo y cuentas sin apartado.
- **Tarea 2 · gasto y vehículo.** `operaciones.TRATAMIENTOS` liga cada tipo de gasto con el % de IVA deducible, las
  casillas del 303/390, si resta en el IRPF y su límite, y el apartado del 184; sustituye a `NO_DEDUCIBLES`,
  `IVA_NO_DEDUCIBLE` y al reparto de `APARTADOS_GASTOS` (mismos apartados). **Vehículo** (6295, **M43**): IVA al 50 %
  (dos líneas de IVA: deducible y no) y no deducible en el IRPF, salvo la casilla «uso exclusivo en la actividad».
  «Gasto con factura»: siete campos a la vista (proveedor, número, fecha, total, IVA, tipo de gasto, quién paga; la
  fecha viene puesta) y el resto en «Más opciones», que se abre sola por el tipo de gasto (profesional, inversión,
  comidas, vehículo, donación), si el proveedor ya facturó con retención o si hay algo escrito dentro.
- **Tarea 3 · plan de cuentas.** Configuración → «Plan de cuentas» (sustituye a «Bancos y socios»; la ruta vieja sigue):
  bancos y caja, socios, y el resto de cuentas por grupos 1–7. Subcuentas colgando de una cuenta de tres cifras de
  `referencias/pgc_pymes.csv` (cuadro del RD 1515/2007, escrito a mano: ver «no verificado»), con el siguiente código
  libre (6293…, luego cinco cifras). Nombre siempre; desactivar solo sin movimientos. Nota fija sobre el PGC.
- **Tarea 4 · vivienda.** Fuera del menú de contabilidad; se abre desde cada socio del plan de cuentas (filtrada por
  él) hasta P15. En recibidos: «Recibo de la vivienda de <socio>» (**M44**: `documentos_recibidos.socio`; los anotados
  toman el socio de su gasto); no puede generar gasto de CEREN.
- **Tarea 5 · activos.** **M45**: `expedientes.fecha_encargo` y `fecha_fin` (las ponen aceptar el presupuesto y
  `cambiar_estado`; las existentes: respuesta del presupuesto aceptado o alta; fin = última modificación de los
  terminados o archivados; un archivado sin presupuesto aceptado queda sin fechas). `terceros.clientes_activos` y
  `proveedores_activos`. La lista enseña de partida los clientes activos del año (al buscar, todos), con botones y
  columna «En <año>».
- **Tarea 6 · tipos nuevos** (`operaciones/preparar_otras.py`, **M46**). Casillas comprobadas en las instrucciones del
  303 de la sede (14-15 modificación de bases y cuotas; 40-41 rectificación de deducciones, con su signo) y en el
  diseño oficial del 390 (29-30 y 639-62).
  - Rectificativa emitida (serie R26_, número propuesto): proporcional a la original, IVA marcado
    (`iva_lineas.rectificacion`); «Cómo se devuelve»: se descuenta de lo pendiente (queda a favor del cliente si ya
    pagó) o ya devuelto por el banco. Resta en el 347 (y no entra si llevaba retención, como la original).
  - Rectificativa recibida: proporcional al total; deshace gasto, IVA deducible y retención (resta en el 111/190);
    no vale para un bien de inversión (se deshace y se apunta bien, o «Venta o baja»).
  - Préstamo (tabla `prestamos`, 170 o 520 según plazo) y cuota (capital e intereses 662); intereses a favor (769,
    retención 19 % por defecto en 473); venta o baja de un equipo (amortización acumulada, 771 / 671, IVA si se vende;
    aviso si faltan las amortizaciones del año); fianzas dadas y recibidas con su devolución (260/565, 180/560); multas
    (678, nunca deducibles). Una factura no se deshace con rectificativas vivas, ni un préstamo con cuotas.
- **Tarea 7 · libros.** «Mayor, sumas y saldos (asesor)»: mayor con saldo acumulado, sumas y saldos con su
  comprobación, número de asiento por ejercicio calculado al mostrar (también en el diario). Desde el balance y las
  sumas y saldos se llega al mayor. Exportar a Excel (diario, mayor, sumas y saldos, libros de IVA, bienes) y bolsas a
  `<exportaciones>/bolsas_<entidad>.xlsx` (nombre fijo). Los dos POST solo leen la contabilidad (`LECTURA_POR_POST`).
- **Tarea 8 · presentación anterior.** En cada modelo, «¿Se presentó fuera de CerenGEST?»: justificante, fecha,
  resultado y (303) cuota a compensar. Queda «presentado» (bloquea sus cuentas); si el último 303 presentado antes es
  de estos, su casilla 87 manda en la 110 del siguiente (y en el 390). Sin fichero ni asiento; no se rectifica aquí.
- **Tarea 10 · remesas de cobro** (`remesas.py`, **M47**). Respuestas de David: un recibo por factura, de una vez,
  cargado en la cuenta de la comunidad. Ficha del cliente: IBAN y mandato SEPA (referencia y fecha de firma).
  «Remesas de cobro»: facturas pendientes, fecha de cargo (desde mañana) y banco con IBAN → archivo
  `pain.008.001.02` (CORE, OOFF, sin BIC: NOTPROVIDED; identificador de acreedor `ES`+control+`000`+NIF, comprobado
  con el ejemplo del EPC; textos sin tildes, eñes ni «_»). Remesa «preparada» y anulable; las facturas se cobran
  con el extracto. Tablas con `clase` (cobro/pago) para P11.
- **Pendiente de confirmar (valor por defecto):** asesoría: vehículos (IVA 50 %, IRPF no, gasto de CEREN), resultado
  a los socios, prorrata (no), reparto de retenciones, inversión del sujeto pasivo en emitidas, amortización
  acelerada, coworking en el 347. David: que BBVA y Arquia tienen contratados los adeudos directos.
- **No verificado:** el archivo de remesas contra el esquema XSD oficial y subido a un banco de verdad (probarlo:
  preparar una remesa de una factura pequeña, subirla en la banca de empresa como «adeudos SEPA básicos» y mirar la
  validación del banco); el cuadro `pgc_pymes.csv`, escrito de memoria del RD 1515/2007 (cotejarlo con el BOE).
- Pruebas: 816 en la suite completa (750 al empezar la fase).

## P10: vencimientos, cobros pendientes y reclamaciones (18/11/2026)

Rama `p10-cobros` (desde `p07-contabilidad`), sin subir ni fusionar. Esquema **M48** (siguiente libre: **M49**). David
pidió hacer P10 y P11 seguidas en la misma sesión.

- **Respuestas de David:** el estudio aún no emite con VERI*FACTU → **tareas 1 y 2 aplazadas** (importar las emitidas
  de la AEAT y consultar las recibidas como destinatario); quedan en `P10_emitidas_cobros.md`. P8 no está hecha →
  las reclamaciones se preparan como **archivo .eml** (Outlook lo abre como mensaje nuevo editable, cabecera
  `X-Unsent: 1`); cuando exista P8, el borrador podrá crearse directamente en Outlook.
- **Vencimientos.** `terceros.dias_pago` (vacío = 30) en la ficha; «Factura emitida» con «Vence el» opcional (si no:
  fecha + días del cliente) guardado en `datos.vencimiento`; las facturas de antes, a los 30 días.
- **Cobros pendientes** (Contabilidad, `cobros.py`): por cliente y antigüedad desde el vencimiento (sin vencer, 1–30,
  31–60, 61–90, más de 90), con el cuadre frente a la cuenta 430 (lo pendiente de facturas, los saldos a favor de
  clientes y lo que no viene de ninguna factura, como saldos iniciales). Aviso en Inicio de lo vencido (solo con
  permiso de contabilidad).
- **Reclamaciones:** «Preparar reclamación» en cada factura vencida (nivel 1.ª, 2.ª, 3.ª, propuesto el siguiente)
  descarga el .eml y anota la reclamación (`reclamaciones`); historial en la ficha del cliente. Tres plantillas
  editables (`reclamacion_plantillas`, una fila por nivel; sin fila, la de CerenGEST) con huecos {cliente},
  {factura}, {fecha_factura}, {vencimiento}, {importe}, {dias}, {estudio}, {iban}. Nunca se envía nada.
- **Por facturar** (en la misma pantalla): hitos pendientes cuya fecha prevista escrita ya ha llegado (las
  estimadas por la planificación, no), proformas emitidas sin factura y anticipos cobrados sin factura. Los hitos
  «cuya fase ya está hecha» llegarán con P9.
- **Saldo a favor del cliente:** operaciones «Aplicar un saldo a favor» (a otra factura del mismo cliente) y
  «Devolver un saldo a favor» (por el banco). El saldo es el pendiente negativo de una factura (por ejemplo, tras un
  abono de una factura ya cobrada); `pendiente_de` suma lo aplicado o devuelto desde ella (`datos.origen`).
- **Pendiente de confirmar:** días de pago por defecto (30) y textos de las reclamaciones (editables).
- **No verificado:** abrir el .eml en el Outlook clásico de David (debería abrirse como mensaje nuevo, sin enviar).
- Pruebas nuevas: `test_cobros` (vencimientos, antigüedad y cuadre, .eml, plantillas, por facturar, saldo a favor,
  M48, pantallas). Suite completa: 823 pruebas.

## P11: tesorería, pagos y presupuesto anual (18/11/2026)

Rama `p11-tesoreria` (desde `p10-cobros`), sin subir ni fusionar. Esquema **M49** (siguiente libre: **M50**).

- **Respuestas de David:** hacer el archivo de transferencias (`pain.001`) y probarlo él en BBVA y Arquia; descargar
  los esquemas oficiales para validar los archivos SEPA.
- **Esquemas:** `referencias/sepa/pain.008.001.02.xsd` y `pain.001.001.03.xsd`, descargados de iso20022.org. Cada
  archivo (remesas de cobro de P7 y transferencias) se valida contra el suyo con `lxml` antes de guardarse; `lxml`
  queda declarado en `pyproject.toml` (ya venía instalado con docxtpl).
- **Pagos a proveedores:** IBAN en la ficha del proveedor; «Pagos pendientes» con el vencimiento de cada gasto (fecha
  + días de pago del proveedor, 30 si no tiene); se eligen y se genera `transferencias_<fecha>_<hora>.xml`
  (pain.001.001.03, SEPA, sin BIC: NOTPROVIDED; ordenante identificado por el NIF). Remesa «preparada» con clase
  `pago` y su lista para hacerlas a mano si el banco no admite el archivo. Facturas en otra moneda, fuera.
- **Remesas en el extracto:** si un movimiento del banco coincide con el total de una remesa preparada (cobros si
  entra, pagos si sale; ±10 días de su fecha; todas sus líneas aún pendientes), la primera propuesta es apuntar la
  remesa entera: un cobro o un pago por línea, enlazados al movimiento. Si no, cada línea se reconoce como hasta
  ahora por su importe. Una remesa con algo ya apuntado se ve como «cobrada/pagada (en parte)» y no se anula.
- **Previsión de tesorería** (`tesoreria.py`, «Previsión de tesorería»): saldo de los bancos hoy y, por 12 semanas
  (desde el lunes) y 6 meses, entradas (facturas por cobrar por vencimiento; hitos esperados, con la misma función
  del resumen) y salidas (gastos por vencimiento, remesas de pagos preparadas, facturas periódicas previstas con
  `recurrentes.previstas`, retiradas habituales de los socios a fin de mes, impuestos). Lo vencido va a la semana
  actual y como dudoso; también lo estimado (hitos sin fecha escrita, periódicas, retiradas, impuestos en curso).
  Saldo mínimo y su fecha, con aviso si baja del colchón. Ajustes (**M49** `tesoreria_ajustes`): colchón (por
  defecto 3.000 €) y retiradas al mes (por defecto la media de los 6 meses anteriores, sin los préstamos).
- **Impuestos:** 303 (casilla 71) y 111 (casilla 30) del trimestre anterior si no está presentado (si ya pasó su
  plazo, cuenta hoy y sale «fuera de plazo») y del actual calculado a hoy, con las fechas del calendario de
  impuestos de la agenda; en enero, los resúmenes anuales sin pago. **Provisión del 20 %** por socio: 20 % de su
  rendimiento atribuido del año menos lo cobrado a cuenta (`cobrado_socio`); solo información.
- **Presupuesto anual** (`presupuesto_anual.py`, **M49** `presupuesto_anual`, id fijo «año:tipo»): por tipo de gasto
  (sin los bienes de inversión, con «Amortizaciones») y de ingreso (705, 759, 769, 771); cada cuenta, en el tipo
  del prefijo más largo; «Proponer desde el año anterior» (lo real, en euros); real a hoy, proyección (real + media
  mensual por los meses que faltan) y desviación.
- **Avisos en Inicio** (solo con permiso de contabilidad): saldo previsto bajo el colchón, impuesto (no el del
  trimestre en curso) a 15 días o menos, pagos a proveedores vencidos.
- **Pendiente de confirmar:** colchón (3.000 €); que BBVA y Arquia admiten subir el archivo de transferencias (si no,
  la lista para imprimir) y tienen contratados los adeudos de las remesas de cobro.
- **No verificado:** subir los dos archivos SEPA a la banca de verdad (están validados contra el esquema oficial,
  pero cada banco puede pedir algo más, como el BIC o un sufijo del ordenante). Para probarlo: «Pagos pendientes»,
  una transferencia pequeña, y en la banca de empresa «Ficheros → Transferencias SEPA (pain.001)».
- Pruebas nuevas: `test_transferencias` (archivo válido contra el XSD, remesa en el extracto de pagos y de cobros,
  pantallas) y `test_tesoreria` (previsión calculada a mano semana a semana con dos cobros, tres pagos, una periódica
  y un 303; colchón y retiradas; impuestos y provisión; presupuesto; M49; pantallas). Suite completa: 837 pruebas.

## P13: personal, registro de jornada y protección de datos (18/11/2026)

Rama `p13-personal` (desde `p11-tesoreria`), sin subir ni fusionar. Esquema **M50** y **M51** (siguiente libre: **M52**).

- **Respuestas de David:** ahora no hay empleados ni becarios; convenio estatal de empresas de ingeniería y oficinas
  de estudios técnicos; fichan **solo los empleados** (no los socios), en CerenGEST; quiere **calcular las nóminas
  él** a partir del convenio, y es autorizado RED → fase nueva **P13B** (`docs/plan/P13B_calculo_nominas.md`),
  después de P13. En P13 las nóminas se apuntan con sus importes.
- **Fichas** (Configuración → Personal, módulo `personal`, solo socios): `empleados` colgando de una persona del
  estudio, con clase (empleado o becario), NIF, NSS, año de nacimiento, CP, situación familiar y contrato (para el
  190), alta y baja, convenio, categoría, grupo de cotización, jornada, salario y el contrato o el convenio de
  prácticas en la carpeta nueva «Documentos de personal» de cada equipo (`equipo.RUTAS`, aparte de los
  expedientes). Compartimento propio `mod:personal` (nunca llega a un colaborador).
- **Becarios:** días de prácticas por mes (`practicas_dias`, id fijo «empleado:mes») y lista del mes para la gestoría
  o SILTRA.
- **Nóminas** (Contabilidad, grupo «Personal»): «Nómina del mes» (640 y 642 contra 476, 4751 y 465; una por persona
  y mes, dentro de su alta), «Pago de una nómina» (465) y «Pago de la Seguridad Social» (476, por defecto todo lo
  pendiente). El **111** separa las nóminas en las casillas 01-03 (rendimientos del trabajo); el **190** hace un
  registro con clave A por persona (sin subclave), con los datos adicionales del diseño de 2025 (comprobado en la
  sede): año de nacimiento (153-156), situación familiar (157), contrato (168) y gastos deducibles = Seguridad
  Social del trabajador (184-196); hijos, ascendientes, discapacidad y reducciones a cero hasta P13B (aviso).
- **Coste hora real:** el coste del año según las nóminas (bruto + SS de la empresa, llevado a 12 meses) se pone en
  la calculadora con un botón de la ficha (jornada y % facturable los que tuviera; si no, horas × 46 semanas y 85 %).
- **Registro de jornada** (`jornada.py`, Horas → «Registro de jornada»). **Corrección de David:** no es un dato de
  personal sino de horas, como los partes: va en el compartimento `horas` y cuelga de la persona del estudio
  (**M51** rehace `jornadas` con `persona_id` y pasa los fichajes que hubiera), para que cada empleado fiche desde su
  equipo sin la clave de personal. Quién ficha y hasta cuándo se marca en la persona del estudio
  (`personas_equipo.ficha_jornada` y `ficha_hasta`, sin datos sensibles) desde la ficha de personal: los empleados
  sí de partida, los becarios si se marca, los socios nunca. Botón «Entrar / Salir (fichar)» en la cabecera y en
  Horas, que enseña cuándo empezó la jornada de hoy y lo fichado frente a lo apuntado a expedientes. Cada uno ve
  su registro; los socios ven el de todos, corrigen (con motivo), añaden días olvidados y exportan el mes a Word
  (para firmar; el PDF con Word) y a Excel. Las filas no se modifican ni se borran (disparadores, como los
  asientos); cada corrección crea una fila nueva que sustituye a la anterior. Aviso si las horas apuntadas a
  expedientes superan las fichadas.
- **Protección de datos** (Configuración → Protección de datos, `proteccion_datos.py`), todo como propuesta para la
  asesoría: cláusula informativa editable en Datos del estudio (`{{ estudio.clausula_rgpd }}` en las plantillas; de
  partida, una con los datos del estudio); consentimientos y hojas de encargo firmadas en la ficha del cliente;
  plazos editables (6, 10, 2 y 4 años) y lista de lo que los ha pasado (no se borra nada solo); «Todo lo de esta
  persona» (derecho de acceso, en Excel); «Anonimizar» (nombre, NIF y contacto fuera, `terceros.anonimizado`),
  rechazado con explicación si tiene contabilidad o expedientes dentro de plazo; registro de actividades de
  tratamiento en Word con los encargados (Dropbox, asesoría, gestoría y Anthropic si se usa el lector).
- **Limitaciones (para la asesoría):** el historial de cambios (P2) guarda los valores anteriores de un tercero
  anonimizado y no se puede modificar. Los fichajes van en `mod:horas` (como los partes sin expediente): quien tenga
  el módulo de horas podría leer los de los demás en la base, aunque la pantalla solo le enseña los suyos.
- **No verificado:** el PDF del informe de jornada (necesita Word), y el 190 con una persona real en el formulario de
  la AEAT.
- Pruebas nuevas: `test_personal` (fichas, becarios, carpeta, nómina con su asiento, 111, 190 y balance, coste real,
  fichar, corregir y no borrar, informe y exportación, quién ficha, plazos, anonimizar y acceso, cláusula y registro,
  M50, M51, pantallas y permisos). Suite completa: 852 pruebas.


## P13B: cálculo de nóminas (18/11/2026)

Petición de David (es autorizado RED). Ronda: convenios = estatal de ingeniería y oficinas de estudios técnicos,
oficinas y despachos de Salamanca y de Valladolid, y construcción de Salamanca y de Valladolid (sobre el VII Convenio
general); pagas «lo que diga el convenio»; tablas «búscalas tú» (boletines oficiales, con fuente, editables y para
revisar); SILTRA: estudiar el fichero CRA. Rama `p13b-nominas`, migración **M52**.

- **Tablas por año, nunca en el código** (`nominas_tablas.py`, Personal → «Tablas de nóminas»). CerenGEST trae
  `referencias/nominas_tablas.json` y lo carga sin pisar lo cambiado a mano. Cada dato con **fuente** y **estado**:
  vigente (leído en el boletín), a revisar (fuente secundaria o deducido) o pendiente (no publicado: el cálculo se
  para y lo pide; no se inventa). «Copiar un año al siguiente» deja la copia «a revisar» (ultraactividad).
  - Cotización 2026: Orden PJC/297/2026 (tope 5.101,20; bases mínimas por grupo; CC 23,60/4,70; desempleo 5,50/1,55
    indefinido y 6,70/1,60 temporal; FOGASA 0,20; FP 0,60/0,10; MEI 0,75/0,15; horas extra; solidaridad en tres
    tramos; prácticas no remuneradas). AT/EP: tarifa de la DA 61.ª LGSS, cuadro II «a» (trabajos exclusivos de
    oficina, 0,80 + 0,70); para quien vaya a obra, CNAE 71 (0,65 + 1,00), se cambia en la tabla. SMI 2026: 1.221 € ×14.
  - IRPF 2026: el algoritmo de la AEAT (versión 10/09/2026), con sus cifras como parámetros.
  - Convenios: ingeniería, tablas de 2024 (BOE-A-2024-5873) también en 2025 y 2026 por ultraactividad, «a revisar»
    (no hay tablas nuevas a 18/11/2026; los niveles 6 a 8 quedan bajo el SMI y el cálculo completa hasta él).
    Oficinas de Salamanca 2025 (BOP 221/2023) y 2026 (BOP 144/2026), vigentes. Oficinas de Valladolid 2025 vigente
    (BOP 72/2026, art. 11) y 2026 «a revisar» (en el boletín es imagen; leída de una copia). Construcción de Salamanca
    y de Valladolid 2025-2026 «a revisar» (copias de las resoluciones; rótulos de columnas deducidos del cómputo anual).
  - Datos fijos del estudio (año 0): código de cuenta de cotización y número de autorizado RED.
- **Ficha** (M52 en `empleados`): convenio y nivel de las tablas, salario por días (construcción), pagas prorrateadas,
  contrato temporal, complemento fijo al mes (mejora, antigüedad, vinculación…) y **datos del modelo 145** en JSON
  con su fecha (cónyuge, discapacidad, movilidad, préstamo de vivienda, pensión compensatoria, anualidades, hasta seis
  descendientes y cuatro ascendientes).
- **Cálculo** (`nominas_calculo.py`, propuesta que se ve con GET y se apunta con POST): días (mes entero = 30; alta o
  baja a mitad de mes, días naturales; días sin sueldo), coeficiente de parcialidad (horas de la ficha ÷ jornada
  completa del convenio), salario base, plus de convenio (anual en 12 meses, o % del salario anual), pluses al mes o
  por día trabajado, complemento de la ficha, complemento hasta el SMI, pagas (prorrateadas o en su mes,
  proporcionales al semestre natural o a los doce meses anteriores; partes de las pagas pendientes en el mes de la
  baja) y conceptos del mes (horas extra, atrasos, dietas, kilometraje, teletrabajo). Base de CC = cotizable sin horas
  extra ni pagas + prorrata, entre mínima y tope; base de AT = la anterior + horas extra. Becarios: no remunerados,
  cuota por día con la reducción del 95 %; remunerados, sin desempleo, FOGASA, FP ni MEI (aviso de comprobar en
  SILTRA).
- **Retención** (`irpf_retencion.py`, variables con el nombre del algoritmo): retribuciones del año = lo cobrado en
  CerenGEST + este mes + lo previsible hasta diciembre o la baja (y los meses ya trabajados sin nómina en CerenGEST,
  como mes ordinario, con aviso). Si el tipo cambia respecto al del mes anterior, **regulariza**:
  (cuota − retenido − minoración) ÷ (retribuciones − percibido), con el máximo del 47 % y el mínimo del 2 % de los
  contratos de menos de un año. Sin Ceuta, Melilla, La Palma, pensionistas, desempleados ni rendimientos irregulares.
- «Nómina del mes» (P13) acepta el cálculo entero (`datos.calculo`) y guarda también lo que tributa.
- **Recibo individual de salarios** (`nominas_documentos.recibo`): modelo de la Orden ESS/2098/2014 en Word (el PDF
  con Word), con devengos, deducciones y la determinación de bases y aportación de la empresa.
- **Fichero CRA** (conceptos retributivos abonados, art. 147.3 LGSS) para importar en SILTRA: registros de 70
  caracteres ETI/DDE/TRB/CRE (instrucciones técnicas del Sistema RED, versión 1.2; manual de la TGSS a 1/7/2026).
  Conceptos: 0001 salario, 0002/0003 horas extra, 0004 prorrata de pagas **todos los meses** (aunque la paga se cobre
  en junio o julio y diciembre, como pide el manual), 0009 atrasos, 0032 pluses por día, 0045 dietas, 0050
  kilometraje, 0062 teletrabajo; las nóminas apuntadas a mano, todo en 0001.
- **190, clave A**: ahora con el 145 (NIF del cónyuge, discapacidad, movilidad, pensión, anualidades, descendientes
  por edad y discapacidad, ascendientes, cómputo de los tres primeros hijos, préstamo de vivienda); la percepción es
  lo que tributa y las dietas exentas quedan fuera con un aviso (van en la clave L.01).
- **Fuera:** incapacidad temporal, finiquito con vacaciones no disfrutadas, antigüedad automática (se escribe como
  complemento), embargos, el mes de vacaciones de construcción (se escribe como complemento) y presentar nada
  (lo hace David).
- **No verificado:** el fichero CRA en SILTRA (los campos del programa que procesa, posiciones 9-13, van en blanco);
  las cifras «a revisar» de las tablas; el recibo en PDF (necesita Word).
- Pruebas nuevas: `test_nominas_calculo` (tablas y edición, escala y retención a mano, exentos y mínimo del 2 %,
  nómina de enero de ingeniería nivel 1 al céntimo, paga de julio y regularización, alta a mitad de mes y parcial,
  SMI, prorrata y horas extra, faltan datos, becaria no remunerada, 145, meses sin nómina, recibo y CRA, 190 con el
  145, pantallas y permisos). Suite completa: 869 pruebas.

## P8: archivo — carpetas, correos de Outlook, WhatsApp, fotos, entregas, impresos y cajetín (19/11/2026)

Rama `p08-archivo` (desde `p13b-nominas`), sin subir ni fusionar. Esquema **M53–M56** (siguiente libre: **M57**).
Un commit por tarea.

- **Ronda de definición (David, 18–19/11/2026):** estructura real de Dropbox en `1_ACTIVIDAD` (dejó el árbol), con
  la carpeta creada **al aceptar el presupuesto** (sin paso por `Presupuestos/`); entregas en `Entregas/vNN_fecha`
  sin renombrar planos; **todos** los PDF rellenables; fotos eligiendo el expediente (sin posición). Añadió dos
  cosas: **filtros contra el spam y la suplantación** en los correos y **chats de WhatsApp** de los clientes. Sin
  plano real para el cajetín todavía.
- **Carpetas (M53, `archivo.py`).** La carpeta de expedientes de cada equipo es `1_ACTIVIDAD`. `expedientes.carpeta`
  guarda la ruta relativa (vacía = la provisional `<código>`, como hasta ahora; los expedientes de antes no cambian).
  `archivo.carpeta_de` es la única forma de llegar a ella (documentos, notas, proformas, autopromoción, salud…).
  Estructura por categoría en `estructuras_carpeta`, editable en Datos del estudio: Edificación → `102_EDIFICACIÓN`
  con las subcarpetas de `PBE PLANTILLA`; CEE → `104_CERTIFICACIONES/*_{anio}_CERTIS` (`*` = número delante: usa la
  del año o la siguiente, 1051_2025 → 1052_2026); Informes 105, Licencias 106, ITE-IEE 107, Urbanismo 113,
  Docencia 101, Concursos 103, BREEAM y Otros 108, con `Encargo`, `Fotos`, `Gestion`. Nombre `<código>_<título>`
  (sin caracteres prohibidos en Windows). Al aceptar se **mueve** la provisional; si falla (archivo abierto,
  Dropbox), el presupuesto queda aceptado, la carpeta no cambia y se avisa; el bloque «Carpeta» del expediente tiene
  «Crear ya la carpeta» / «Añadir las subcarpetas que falten» y «Abrir la carpeta». Si el destino ya existe (hecho a
  mano) se adopta y la provisional se deja con aviso. Nunca se borra una carpeta.
- **Correos de Outlook clásico (M54, `correo.py`, `outlook.py`).** Gestión → Correos lee por automatización la
  bandeja de entrada y Enviados de los últimos N días (nunca «no deseado»); propone expediente por el código
  `E26_xxx` del asunto o el texto, por ser contacto de un expediente o por ser el cliente de un único expediente
  abierto, **solo si el remitente es conocido** (dirección exacta de un cliente, proveedor o contacto, o enviado por
  nosotros); respeta el alcance del usuario. **Filtros:** SPF/DKIM/DMARC de `Authentication-Results`, dominios
  parecidos a uno conocido (distancia ≤ 2 o mismos caracteres sin guiones, «0» por «o»), nombre visible con otra
  dirección, adjuntos con lista cerrada (nunca ejecutables, macros, comprimidos ni HTML) y texto plano. Archivar =
  `mensaje.msg` y adjuntos permitidos en `Correos/AAAAMMDD_asunto/`, una sola vez por Message-ID (sin `UNIQUE` en la
  tabla para no atascar la sincronización). PDF/XML archivados → «Llevar a recibidos» (pide «Lo he comprobado» si el
  remitente no es un proveedor dado de alta). En la bandeja de recibidos, **aviso si el IBAN de la factura no es el
  anotado del proveedor** (el lector local saca los IBAN del texto). **Borradores** (`correo.borrador`, nunca envía):
  seguimiento de presupuestos sin respuesta a 15 días (plantilla editable en Datos del estudio, `plantillas_correo`)
  y reclamaciones de P10 («Borrador en Outlook»; el .eml se mantiene). Sin Outlook clásico, la pantalla lo dice y
  propone arrastrar los .msg a `Correos/Entrada`. Las pruebas nunca abren Outlook (`conftest._sin_outlook`).
- **WhatsApp (M55, `whatsapp.py`).** No hay forma limpia de leer los chats del móvil (la API es solo para WhatsApp
  Business con Meta y un servidor público; lo no oficial arriesga el número): se usa **«Exportar chat»** del móvil
  (.zip o .txt, Android o iPhone) en `Entrada/WhatsApp` o subido. Se reconoce al cliente por el teléfono (últimas 9
  cifras) o el nombre del chat o de quien escribe; se archiva en `Correos/WhatsApp/<chat>/chat.txt` ordenado; las
  fotos van a la carpeta de fotos y los otros archivos permitidos, junto al chat; una exportación posterior **solo
  añade los mensajes nuevos** (huella de fecha y hora, autor y texto). La exportación pasa a
  `Entrada/WhatsApp/Importados`. El registro de tratamientos menciona correos y chats archivados.
- **Fotos (`fotos.py`).** Gestión → Fotos de obra: de `Entrada/Fotos` o subidas, a la carpeta de fotos de la
  categoría (Edificación `05_OBRA/02_FOTOS`, CEE `FOTOS`) en `AAAA-MM-DD/AAAAMMDD_<código>_NN.ext`; fecha del EXIF,
  del nombre del móvil (`PXL_`, `IMG-…-WA`) o del archivo. Se propone el expediente si todas son del día de una
  visita anotada (fecha de visita o nota de visita). Sin tabla: solo archivos.
- **Entregas (M56, `entregas.py`).** «Nueva entrega» (desde el bloque Carpeta) copia los archivos marcados de la
  carpeta del expediente (PDF, DWG, Word, Excel, BC3…, sin Correos, Notas ni Entregas) a `Entregas/vNN_AAAA-MM-DD/`;
  si una copia falla, no queda la entrega a medias.
- **Impresos (`impresos.py`).** Los PDF van en `<plantillas>/Impresos` de cada equipo; las correspondencias campo →
  dato de los 19 impresos, en `cerengest/referencias/impresos/*.campos.json` (una igual en la carpeta Impresos manda),
  con `{a|b}`, `{si:a:b}` y `{no:a:b}` (firma el representante si lo hay; si no, el promotor). Se rellena una copia
  con `pypdf` en la carpeta del expediente, anotada en sus documentos; lo que no sale de la ficha (constructor,
  licencia, fechas de obra, visado, % de participación, sociedad profesional…) queda «a mano». Se ofrecen en el
  bloque de documentos según la categoría, agrupados por momento (encargo, proyecto, inicio, obra, final). Los
  campos de los formularios del COACYLE no tienen nombre: se han localizado por la etiqueta impresa al lado. La
  ficha de vinculaciones no tiene datos de la ficha (todo a mano). `.gitignore` ignora solo `/impresos/` de la raíz.
- **Cajetín (`cajetin.py`, `extras/cajetin.lsp`).** «Exportar datos para el cajetín» deja `<código>_cajetin.txt` con
  `ETIQUETA = valor` (nombre de la ficha en mayúsculas: `PROMOTOR_NOMBRE`, `OBRA_PEM`…) en ANSI; la orden CAJETIN
  rellena los atributos de todos los bloques con esa etiqueta.
- Permisos: correos, fotos, WhatsApp y entregas en `documentos` (llevar a recibidos exige además contabilidad);
  carpeta en `expedientes`; estructuras y plantilla de seguimiento en `configuracion`.
- **Sin hacer:** los tres `.doc` antiguos (`09_Comunicacion_de_direccion_de_obra`, `11_Comunicacion_de_Coordinacion_SS`,
  `ActaAprobSST`) no se han pasado a `.docx` con huecos: hace falta abrirlos con Word. Propuesta: David los guarda
  como .docx en la carpeta de plantillas y en una sesión corta se ponen los huecos.
- **Pendiente de confirmar:** subcarpetas de las categorías que no son Edificación ni CEE (en el árbol no hay pauta;
  de partida `Encargo`, `Fotos`, `Gestion`); correspondencias dudosas anotadas en cada impreso («nota»): demarcación
  = colegio de la ficha del técnico, redactor del proyecto parcial = proyectista, solicitante del visado =
  proyectista con el domicilio del estudio.
- **No verificado:** Outlook clásico de verdad (lectura, guardar .msg y adjuntos, cabeceras SPF/DKIM de cuentas
  Exchange, borradores); la rutina AutoLISP en AutoCAD con un plano real; cómo se ven los impresos rellenos en el
  visor de PDF de David (los valores quedan en los campos y se pide al visor que los dibuje); exportaciones reales
  de WhatsApp desde un iPhone. Pasos: Gestión → Correos con Outlook abierto, archivar un correo de prueba con el
  código de un expediente y comprobar `Correos/…/mensaje.msg`; «Borrador de seguimiento» en Presupuestos; APPLOAD
  `extras/cajetin.lsp` y CAJETIN sobre un plano con atributos `PROMOTOR_NOMBRE`…; copiar los PDF de `impresos/` a
  `<plantillas>/Impresos` y rellenar uno desde un expediente.
- Pruebas nuevas: `test_archivo`, `test_correo`, `test_whatsapp`, `test_fotos`, `test_entregas`, `test_impresos` y
  `test_cajetin`. Comprobado en el navegador con la demo: aceptar un presupuesto crea `107_ITE_IEE/E26_005_…` con
  sus subcarpetas, y el botón de seguimiento sale en Presupuestos. Los 19 impresos reales se rellenan sin error con
  un expediente de la demo. Suite completa: 927 pruebas (869 al empezar).

## P9: seguimiento de encargos — pasos, plazos, trámites, diario de obra, actas, certificaciones y RC (19/11/2026)

Rama `p09-obra` (desde `p08-archivo`), sin subir ni fusionar. Esquema **M57–M61** (siguiente libre: **M62**).
Un commit por tarea.

- **Ronda de definición (David, 19/11/2026):** Control de encargos con la próxima acción; certificaciones solo si
  se activan en la obra; plazos, trámites y visitas a la **agenda** (y por ella a Google Calendar), sin .ics aparte;
  acta con un modelo propio. Al ver el plan, David pidió que fuera un **bloque propio, «Encargos»**, porque el
  seguimiento es de todos los encargos y no solo de las obras.
- **Bloque «Encargos»** en el menú (Control de encargos, Plazos y trámites, Diario de obra, Obras para el seguro de
  RC y Fotos de obra, que se mueve aquí desde Gestión) y pestaña **«Seguimiento»** en el expediente. Todo es del
  módulo `obra` (código fijo), que pasa a llamarse «Seguimiento de encargos»; los endpoints empiezan por
  `encargos_`. Un colaborador con el expediente asignado lo ve y lo lleva; no ve honorarios, clientes, contabilidad
  ni otros expedientes (prueba en `test_permisos`).
- **Pasos (M57, `seguimiento.py`).** Lista de partida por categoría (`pasos_plantilla`, con ids fijos), editable en
  Datos del estudio: Edificación (14 pasos, de la toma de datos al libro del edificio), CEE, ITE-IEE, Licencias y
  una genérica para el resto. Se copia a `expediente_pasos` al pasar a encargo (al aceptar el presupuesto o al
  cambiar el estado), una sola vez; se marcan con fecha y nota, se añaden propios y se quitan los que no aplican
  (no se borran). Los encargos de antes no reciben pasos solos: botón «Poner la lista de su tipo de encargo».
- **Plazos y trámites (M58).** Plazos con clase (licencia, visado, caducidad, entrega, requerimiento, otro) y aviso
  previo: salen en la agenda (clase «Plazo», letra Z), en sus avisos previos y en rojo si vencen sin cumplir.
  Trámites con organismo, asunto, estado, fecha de presentación, nº de registro y próxima revisión: «Revisar: …»
  en la agenda ese día (clase «Trámite», X). Pantalla «Plazos y trámites» con todos los pendientes.
- **Diario de obra (M59, `obra.py`).** Datos de la obra (estado, fechas, contratista, importe de contrata, casilla
  de control económico) y entradas de visita, orden, asistencia, incidencia, reunión y nota, con asistentes,
  próxima visita y fotos, audio o PDF en `<carpeta de obra>/Diario/AAAA-MM-DD/` (la carpeta de obra es la de
  `05_OBRA` en Edificación; en las demás, `Obra`). **Disparadores** que impiden cambiar o borrar entradas y adjuntos,
  y la sincronización los trata como de solo añadir (`TABLAS_SOLO_ANADIR`); se corrigen con otra entrada que cita a
  la anterior. «Libro de órdenes y asistencias» numerado para imprimir. Las visitas hechas y la próxima prevista
  salen en la agenda. El formulario admite la cámara del móvil.
- **Acta de visita (M60).** Desde una visita (o reunión) del diario: borrador editable; **«Proponer redacción con
  Claude»** a petición y con aviso: solo salen las notas de la visita, los asistentes y las órdenes del día, con la
  misma configuración y tope mensual del lector (función nueva `lector_claude.redactar`, API o Claude Code); y
  documento Word/PDF con la plantilla nueva `acta_visita.docx` (Courier y cabecera del estudio: obra, asistentes,
  texto, órdenes del día, fotos elegidas, próxima visita y firma de la dirección facultativa) en
  `<obra>/Actas/AAAAMMDD_<código>_acta.docx`.
- **Certificaciones (M60).** Solo en las obras con control económico: nº, fecha e importe, a origen, % ejecutado
  frente a la contrata y avisos si se pasa del importe o del plazo previsto. Se anulan, no se borran.
- **Facturar por hitos (M61).** Cada hito pendiente se liga a un paso desde la pestaña Seguimiento (con el módulo
  de honorarios); al marcar el paso sale «Toca facturar el hito X (importe + IVA)» en Inicio, en Seguimiento y en
  Cobros → Por facturar (lo que P10 dejó para P9; un hito no sale dos veces). Nada se crea solo.
- **Obras para el seguro de RC (M61).** Por año: candidatas (obra con actividad o visado ese año), «Añadir con lo de
  la ficha» (PEM, tipo de intervención, uso, superficie, municipio, visado del plazo cumplido o del paso «Visado»,
  inicio y fin de la obra, coautoría 100 %), corrección a mano y Excel para el seguro.
- **Control de encargos:** encargos con próximo paso, plazo más cercano, trámite por revisar y última y próxima
  visita; arriba, los que tienen algo vencido.
- Demo: pasos en todos los encargos y E26_001 como dirección de obra completa (dos plazos, dos trámites, cinco
  entradas del diario con fotos si se crea con carpeta de expedientes, borrador de acta, dos certificaciones, hito
  ligado y fila de RC). `crear_demo(carpeta, carpeta_expedientes=None)`.
- **Pendiente de confirmar:** las listas de pasos (aprobadas como propuesta; se cambian en Datos del estudio); qué
  datos pide de verdad el seguro (de partida, los del Excel); si el acta debe firmarla también el director de
  ejecución.
- **No verificado:** el PDF del acta con Word; «Proponer redacción» contra la API o Claude Code de verdad (en las
  pruebas se sustituye); la captura de fotos desde el móvil (P12). Pasos: en la demo, Encargos → Diario de obra →
  E26_001 → «Acta de esta visita» → Generar el acta con «también en PDF».
- **Revisado (19/11/2026): fichajes y sincronización.** La tabla `jornadas` (P13) impide cambiar y borrar filas y no
  está en `TABLAS_SOLO_ANADIR`. No es un fallo: ningún equipo puede generar un cambio de una fila de jornada (la base
  lo rechaza), así que al diario solo llegan altas, y una alta repetida no se aplica dos veces (versiones). Prueba
  nueva `test_jornadas_se_replican_y_siguen_inmutables` (entrada, salida, corrección y un tercer equipo que se une
  tarde).
- Pruebas nuevas: `test_seguimiento`, `test_obra` y la del colaborador en `test_permisos`. Comprobado en el navegador
  con la demo: Control de encargos con E26_001 vencido arriba y el diario con fotos y certificaciones (35 %).
  Suite completa: 956 pruebas (927 al empezar).

## Comparación con un programa comercial y fases P18 y P19 (19/11/2026, pendiente de hacer)
- David pidió comparar CerenGEST con un programa comercial de gestión para estudios de arquitectura e ingeniería
  (en la nube, de pago mensual por usuario; su web no publica tarifa: consta «a partir de 70 €» por solución).
- Resultado: ese programa cubre mejor la parte comercial, de equipo y de móvil, y emite facturas; no lleva
  contabilidad, impuestos ni nóminas, que es lo que distingue a CerenGEST, y guarda los datos en la nube del
  proveedor.
- Decidido (David): incorporar al plan lo que le faltaba a CerenGEST. Queda en dos fases:
  - **P18 · Tareas, equipo y producción:** tareas con responsable, tablero y plan de la semana; ausencias con visto
    bueno opcional y teletrabajo; producción del mes (avance real frente a lo facturado); subcontratos y hoja de
    pedido; reserva de recursos solo si se pide.
  - **P19 · Comercial y relación con el cliente:** oportunidades por etapas con probabilidad e importe ponderado;
    posibles clientes y acciones comerciales; currículum de proyectos; listas para boletines y petición de
    consentimiento; informe de estado para el cliente; preguntas a los datos en lenguaje llano.
  - En P12, modo de pantalla completa del panel y, si existen P18 y P19, sus cifras.
- Adaptaciones obligadas por las reglas de CerenGEST: no hay portales en línea (se sustituyen por un informe que el
  estudio comparte y por la entrada de facturas por correo); las conexiones con servicios de boletines y con la web
  son exportaciones a archivo; las preguntas a los datos envían solo la pregunta y los nombres de las columnas.
- Descartado por chocar con decisiones tomadas: emitir facturas, presentar en FACe por servicio web, gestor de
  correo propio, aplicación nativa para el móvil, conexión directa con el banco, clasificar correos y fotos con IA,
  chat interno y varios idiomas.
- Orden: después de P12 y P16, salvo que David las adelante.

## Corrección: el móvil estaba en el esquema inicial (19/11/2026)
- David corrige: la aplicación o el acceso desde el móvil **sí estaba en el esquema inicial** (equipos «PCs Windows +
  Android», captura y consulta, partes de horas y fotos desde el móvil, informes legibles en el móvil; y la
  «aplicación web» como evolución posible).
- En la sección anterior se anotó por error «aplicación nativa para el móvil» entre lo descartado. **Queda sin
  efecto:** nunca fue una decisión de David. Se ha quitado de P19, de P12, del índice y de los requisitos.
- El móvil pasa a tener fase propia, `docs/plan/P20_movil.md`: tabla de lo que pedían los requisitos y cómo está
  hoy (hechas las fotos de facturas y de obra y la agenda por Google Calendar; sin hacer los partes de horas, el
  fichaje, la consulta y el diario de obra desde el móvil), y tres caminos para que David elija: A, carpetas e
  informes; B, web para el teléfono en la red del estudio; C, aplicación que funciona sin conexión y sincroniza por
  Dropbox como un equipo con acceso limitado. Recomendación: A ahora y C después.
- Sigue en pie de los requisitos: el móvil no edita la contabilidad.
- **Decidido por David (19/11/2026): A ahora y C después.** Primero las carpetas e informes (P20, parte 1); después,
  la aplicación que funciona sin conexión (parte 2), empezando por un prototipo que él aprueba. El camino B queda
  descartado.

## P20, parte 1: acceso desde el móvil por carpetas e informes (19/11/2026)

Rama `p20-movil` (desde `p09-obra`), sin subir ni fusionar. Esquema **M62** (siguiente libre: **M63**). Plan aprobado
por David el 19/11/2026. Un commit por tarea, más dos arreglos previos. **La parte 2 (aplicación sin conexión) no se
ha tocado.**

- **Arreglos previos.**
  - *Menú lateral:* las cuatro áreas ya no se recortan («Configuració»): cada rótulo va entero y la que no cabe salta
    a la línea siguiente (solo `estilo.css`).
  - *Agenda:* dos fuentes nuevas en `FUENTES`, las dos del módulo `contabilidad`: **cobros que vencen** (el
    vencimiento de cada factura emitida pendiente, de `cobros.pendientes_con_vencimiento`; atrasado si ya venció) y
    **pagos previstos** (cada gasto pendiente en su vencimiento, de `remesas.pagables`, y cada remesa de
    transferencias preparada en su fecha de pago, con lo que le queda). Clases nuevas «Cobro que vence» (letra B) y
    «Pago previsto» (D). **El importe va en el detalle, no en el título**, porque el título es lo que sale a Google
    Calendar y al archivo de calendario. Quien no tiene contabilidad no las ve.
- **Tarea 1 · Partes de horas por archivo (`movil_archivos.py`, M62).** Un archivo por persona y mes en
  `<recibidos>/Entrada/Horas/horas_<usuario>_AAAA-MM.txt`, una línea por parte: `fecha; expediente o actividad; horas;
  nota`. «Crear el archivo de este mes» lo deja con los expedientes abiertos de esa persona y las actividades como
  ayuda (nunca pisa uno que exista). Al recogerlo (Gestión → **«Horas desde el móvil»**) cada línea sale como «se
  apuntará», «ya apuntada», «repetida» o error **con su número de línea**; nada se apunta hasta pulsar «Apuntar», y
  solo si el archivo es el mismo que se vio (huella del contenido). El archivo no se toca: se sigue rellenando todo
  el mes. **M62:** `importaciones_movil` (clase, persona, archivo, línea, huella, lo creado), en `sync_mapa` como
  `mod:horas`; la huella es persona, fecha, expediente o actividad, horas y nota.
  - Decidido al hacerlo: la fecha vale como `AAAA-MM-DD`, `DD/MM[/AAAA]` o solo el día, y tiene que ser del mes del
    archivo y no futura; las horas, `2,5`, `2.5` o `2:30`; el expediente va por código y solo valen **los abiertos que
    esa persona ve** (el mensaje es el mismo exista o no el expediente); todo entra como trabajo «técnico»; una línea
    igual a un parte ya apuntado a mano en el PC cuenta como ya apuntada; un día no puede pasar de 24 horas.
  - Cada uno ve y apunta solo su archivo; los socios, el de cualquiera (campo «De quién»).
- **Tarea 2 · Fichaje por archivo.** `jornada_<usuario>_AAAA-MM.txt`, una línea por día: `fecha; entrada; salida;
  pausa en minutos`. Un día sin fichar se propone **añadir**; un día con otro fichaje, como **corrección** (fila nueva
  que sustituye a la anterior, que queda en el historial); un día igual o ya recogido, nada. Siempre con el motivo
  «Archivo del móvil»; ningún fichaje se cambia ni se borra. **Decisión de David (19/11/2026): lo pasa al registro un
  socio**, como los días olvidados y las correcciones en el PC; la persona ve la propuesta de su archivo pero no
  tiene el botón (y el `POST` le da 403). Solo para quien ficha (los socios, nunca) y hasta su baja. Si después un
  socio corrige en el PC un día que vino del archivo, el archivo no lo vuelve a pisar.
- **Tarea 3 · Visitas (`visitas_movil.py`).** Lo que se deja en `<recibidos>/Entrada/Visitas/` (fotos y audio; no
  PDF) se recoge en Encargos → **«Visitas desde el móvil»** como **una entrada «visita»** del diario de obra del
  expediente elegido, con día, texto, asistentes y próxima visita, y esos archivos como adjuntos (los guarda
  `obra.anotar` con su nombre de siempre). Los originales pasan a `Visitas/Importados` con un nombre nuevo; no se
  borra nada. Sin texto se anota «Visita de obra. Recogido del móvil: N foto(s)…». Sin tabla nueva. **Sin
  transcripción de audio.** Módulo `obra`; quien solo ve sus expedientes no puede elegir otro (404).
- **Tarea 4 · Hoja del día (`hoja_dia.py`).** Gestión → **«Hoja del día»** escribe
  `<exportaciones>/Informes/<entidad>/hoja_del_dia_<usuario>.html`: hoy, lo atrasado (60 días), los próximos 7 días,
  tareas de la agenda, plazos y trámites (hasta 60 días) y encargos en curso, **con lo que ve quien la hace**. Un solo
  HTML con los estilos dentro, sin programas, imágenes ni enlaces (se abre sin conexión; claro y oscuro). Se rehace
  con el botón y sustituye a la anterior.
  - **De partida, sin cifras económicas:** fuera los hitos de facturación, cobros, pagos y facturas que faltan de la
    agenda, y ningún saldo. **Solo un socio** puede marcar «Incluir saldo en bancos y cobros pendientes», **cada vez**
    (la casilla no se guarda) y con el aviso de que el archivo sale sin el cifrado de CerenGEST.
  - El `POST` que la hace cuenta como lectura (`LECTURA_POR_POST`), como exportar los libros: quien tiene la agenda
    en consulta (el colaborador) puede hacer la suya. Decidido al hacerlo; se cambia quitándolo de esa lista.
- **Tarea 5 · «Desde el móvil».** Gestión → **«Desde el móvil»** (`/movil`): los pasos de cada cosa (facturas y
  tiques, fotos, chats, visitas, horas, jornada, hoja del día y agenda) con la carpeta de cada una en este equipo.
  Es libre como Inicio (no enseña datos) y cada apartado sale solo si el usuario tiene su módulo en edición (la
  agenda, en consulta). **Sin códigos QR:** pedirían una librería nueva (anotado en «Ideas para después» de la fase).
- **Reglas comprobadas con pruebas:** ningún `GET` escribe ni mueve archivos; rutas nuevas con módulo (`horas_movil…`
  → horas, `encargos_visitas_movil…` → obra, `agenda_hoja…` → agenda); nombres de archivo puestos por el programa y
  rutas por `rutas.dentro_de`; importes con enteros en céntimos y `Decimal`, sin `float`.
- **Fuera de alcance (sin hacer):** la parte 2; los demás informes de la tarea 4 de P12 (carpeta `Informes` con PDF y
  Excel, rehechos una vez al día); la transcripción del audio; los códigos QR.
- **Pendiente de confirmar (valores puestos):** que los partes del archivo entren siempre como «técnico» (sin
  imprevisto ni viaje); una sola línea de jornada por día (la jornada partida, con la pausa en minutos); que la hoja
  del día la pueda hacer quien tiene la agenda solo en consulta.
- **No verificado:** nada de esto con un móvil y un Dropbox de verdad (editar el `.txt` desde la aplicación de
  Dropbox en Android, subir fotos y notas de voz a `Entrada/Visitas`, abrir la hoja «disponible sin conexión»); los
  formatos de audio de la grabadora de cada móvil (se admiten mp3, m4a, wav, ogg y opus); los cobros y pagos en la
  pantalla de la agenda con datos (la demo no tiene nada pendiente de cobro ni de pago: probado con pruebas). Pasos:
  Gestión → Desde el móvil y seguir cada apartado con el móvil; para la hoja, poner la carpeta de exportaciones
  dentro de Dropbox en «Este equipo».
- Pruebas nuevas: `test_movil_archivos` (el criterio de la fase: diez líneas, dos mal, ocho partes tras confirmar y
  nada duplicado al volver a recoger; jornada con historial; M62; pantallas y permisos), `test_visitas_movil`,
  `test_hoja_dia`, `test_movil_guia`, cuatro en `test_agenda_fuentes` y la del menú en `test_web`. Comprobado en el
  navegador con la demo: el menú, «Horas desde el móvil» con un archivo de cuatro líneas (dos con error), «Hoja del
  día» (hecha y abierta a tamaño de móvil, sin cifras), «Visitas desde el móvil» y «Desde el móvil».
  Suite completa: 985 pruebas (957 al empezar).

## Respuesta a la consulta a la AEAT (23/11/2026)

Texto completo y cuadro de consecuencias en `docs/consultas/respuesta_aeat.md`. Falta anotar allí el origen exacto
(contestación escrita de INFORMA+ u otra vía); mientras no conste, se toma como criterio orientativo.

- **Clave del 390: se queda en A03.** La primera respuesta decía A05 y epígrafe 411; se corrigió el mismo día:
  CEREN, como comunidad de bienes, está en la sección primera del IAE, epígrafe 843.2 («servicios técnicos de
  arquitectura y urbanismo»), y con ese alta la clave coherente es A03. En el IRPF los rendimientos siguen siendo
  profesionales (184, 130, retenciones de clientes). Lo que decide es el certificado de situación censal.
- **Único cambio en el programa:** el fichero del 390 escribe el epígrafe solo con cifras («843.2» → «8432», cuatro
  posiciones), como ya hacía el 184; antes lo habría cortado en «843.» (`modelos/modelo_390.py`). El aviso de la
  clave remite ahora al certificado censal.
- **Por contrastar con la asesoría:** que el 184 admite el rendimiento como profesional (tipo 5) con un epígrafe
  de la sección primera (pregunta 22 de `consulta_asesoria.md`).
- **Confirma lo que ya se hacía:** la extensión y CerenGEST no son sistema de facturación mientras la extensión no
  expida (nunca pulsa «Validar/Generar Factura» ni «Guardar borrador»: la lista `PROHIBIDOS` de
  `extension_chrome/rellenar.js` no se toca); las proformas P26_ quedan fuera; la inversión del sujeto pasivo va
  solo al libro de recibidas; la factura ya se parte en serie «F26_» y número «001», que es lo que pide la AEAT
  (número solo numérico).
- **Criterio nuevo:** en las compras de hasta 150 € con el IVA cobrado por ventanilla única de importación, ese
  IVA no es deducible: se apuntan como gasto por el total. A contrastar con la asesoría.
- **Abre dos posibilidades, sin hacer:** la copia de la factura con formato del estudio (copia fiel, con el mismo
  QR) y la importación de facturas por el servicio web de consulta, que existe para emitidas y recibidas (P10,
  tareas 1 y 2; sigue aplazada hasta que se emita con VERI*FACTU y se sepa qué certificado vale).
- **P14 (Facturae) sigue bloqueada:** ni lo prohíbe ni lo ampara. Decide David.
- **Sin contestar:** obligación de la comunidad de facturar electrónicamente a las Administraciones, certificado
  para el servicio web, control de números repetidos, expedición por los dos comuneros y justificante de las
  compras de hasta 150 €.
- **Por comprobar a mano:** que la aplicación de la AEAT admite el guion bajo en el nombre de la serie («F26_»); si
  no, la serie sería «F26» y habría que cambiar el corte en `aeat_extension.py`.

## P16: instalador de Windows, actualizaciones y tareas de cada enero (23/11/2026)

Rama `p16-instalador` (desde `p20-movil`), sin subir ni fusionar. Esquema **M64** (siguiente libre: **M65**). Plan
aprobado por David el 23/11/2026 con las propuestas por defecto. Un commit por tarea.

- **Carpetas fuera del programa** (`equipo.py`). En desarrollo (hay `pyproject.toml` junto al paquete) siguen
  dentro de la carpeta del código. En una instalación: datos y copias en `%LOCALAPPDATA%\CerenGEST`; plantillas,
  expedientes, recibidos y sincronización en `Documentos\CerenGEST` (la carpeta «Documentos» se pregunta a Windows);
  **exportaciones y personal, que van en abierto, no se ponen en «Documentos» si está dentro de OneDrive**: van a
  `%LOCALAPPDATA%` y «Este equipo» lo avisa (y avisa de cualquier carpeta de datos, exportaciones o personal que
  quede dentro de OneDrive). Nada se mueve solo: al arrancar desde el código se anota dónde está
  (`equipo.json`, sección «programa»), y una instalación posterior en ese equipo sigue usando las carpetas de
  allí que tengan datos, con aviso, hasta que la persona escriba otra ruta. «Carpetas configuradas» pasa a ser
  «alguien ha guardado las rutas», no «existe `equipo.json`».
- **Versión del programa** por fecha, `AAAA.MM.N` (hoy **2026.11.1**), escrita solo en `cerengest/__init__.py`
  (`pyproject.toml` la lee). Se ve en «Este equipo» con el esquema y con si está instalado o en desarrollo.
- **Versión de cada equipo (M63).** Cada cambio que un equipo envía lleva su versión (`prog` en el evento; los
  equipos anteriores lo ignoran). Quien lo recibe anota la del último cambio de cada equipo en `sync_equipos`,
  tabla propia de cada equipo (no se sincroniza: así un colaborador no tiene que escribir en el compartimento
  `admin`). «Sincronización» enseña la versión de cada equipo y avisa de «Hay equipos sin actualizar» (un equipo
  cuyos cambios no traen versión cuenta como anterior) y de cuándo es este el que va por detrás. Lo reenviado a
  un colaborador no lleva versión: los equipos limitados no ven ese aviso.
- **Instalador (decisión de David: opción (a), PyInstaller, e instalador propio).** `empaquetado/construir.py`
  hace `CerenGEST.exe` con su carpeta `_internal` (Python y todas las librerías dentro, sin consola) y un único
  `dist/CerenGEST-instalar-<versión>.exe` (61 MB) que la lleva comprimida. PyInstaller 6.22 (GPL 2 con excepción:
  lo generado se distribuye sin condiciones) se instala solo en el `.venv` (`pip install -e .[empaquetar]`).
  El instalador (`cerengest/instalacion.py`): pide al CerenGEST abierto que se cierre (lo conoce por el archivo de
  instancia), descomprime al lado y cambia la carpeta de una vez (`%LOCALAPPDATA%\Programs\CerenGEST`; si algo
  falla, lo instalado sigue igual), crea los accesos directos del Escritorio y del menú Inicio y la entrada de
  «Aplicaciones instaladas» del usuario (HKCU). Sin administrador. **Actualizar es instalar encima.** Quitarlo
  (`CerenGEST.exe --desinstalar`, desde Windows) borra programa y accesos; nunca datos, copias, configuración ni
  claves. No instala en una carpeta que no esté vacía y no sea suya. Opciones para pruebas: `--silencioso`,
  `--sin-accesos`, `--destino`.
- **Sin consola.** Los errores de arranque salen en una ventana y van al registro (sin datos); el programa
  instalado nunca deja salir la traza. Se cierra con **«Cerrar CerenGEST»** (bajo el nombre de la entidad y en la
  pantalla de entidades; `POST /entidades/apagar`, con la última sincronización): cerrar el navegador no lo cierra.
- **`CerenGEST.exe --comprobar [archivo] [--con-word]`** (`comprobacion.py`): prueba una a una las piezas con parte
  nativa (base cifrada, almacén de claves, cifrado, QR dentro de un PDF, texto de PDF, plantilla Word, PDF con
  Word, pywin32, Excel, XML y esquemas SEPA, archivos del programa, pantallas, lector). Guarda y borra una clave de
  prueba con nombre único en el almacén de Windows.
- **Extensión de Chrome.** Página «Facturas emitidas → Cómo instalarla y comprobar que conecta»: pasos, carpeta de
  la extensión en este equipo (va dentro del programa instalado), dirección y clave. CerenGEST recuerda **en
  memoria** (lo anota un GET: no se guarda) cuándo ha llamado la extensión y si traía la clave buena. La extensión
  (versión 0.2.0) prueba la conexión al guardar sus opciones y dice «Conecta con <entidad>». No se empaqueta ni se
  publica (David no lo ha pedido).
- **Tareas del año (M64).** «Configuración → Tareas del año», solo socios. Diez tareas en `tareas_anuales.py`
  (series de la AEAT, precios, Catastro y costes, visado, festivos y coste hora, límites, diseños de la AEAT,
  lector, copia y accesos, piezas del programa e instalador). En la base solo va lo marcado (`tareas_anuales`: año,
  tarea, quién, cuándo, nota; id fijo por año y tarea, módulo `configuracion`), así que **el 1 de enero la lista
  del año aparece entera y sin marcar sin escribir nada**. Inicio avisa a los socios mientras quede algo y la
  agenda la enseña el 1 de enero (y la del año siguiente, sin enlace). La lista de 2026 sale ya, sin marcar.
- **Límites fiscales del año** en `cerengest/referencias/limites_2026.json`, cada uno con lo que es y su fuente
  (`limites.py`): manutención diaria (26,67 y 53,34 €), 1 % de atenciones a clientes, bienes de escaso valor (300 y
  25.000 €), tabla de amortización, umbrales del 347 (3.005,06 y 6.000 €), gastos de difícil justificación (5 %,
  2.000 €) y **suministros de la vivienda afecta (30 %), añadido** por ser del mismo tipo. Se leen con el año de
  la operación o del ejercicio; sin archivo de un año vale el anterior más cercano (lo migrado de 2025 usa el de
  2026) y «Tareas del año» lo avisa y enseña la tabla con sus fuentes. Los textos de pantalla citan el valor del
  archivo. `CLASES_BIEN` queda en (nombre, cuenta de amortización acumulada). **Se quedan donde estaban:** tipos de
  IVA (son casillas de los modelos), tratamiento de cada tipo de gasto (incluido el 50 % del IVA del vehículo),
  tablas de nóminas, calendario de impuestos (su tabla de la agenda), precios del lector y la provisión del 20 %
  de tesorería.
- **Ayuda.** Opción «Ayuda» al final de cada área del menú (`/ayuda/<área>`): para qué sirve cada pantalla y qué no
  hace el programa (no emite facturas, no presenta impuestos, no paga ni se conecta al banco, no envía nada solo,
  no decide, no borra la contabilidad). Textos sin datos (`ayuda.py`): la ve cualquier usuario con sesión, pero no
  abre en el menú un área que el usuario no tiene. Los textos salen de lo que dice cada pantalla de sí misma.
- **Probado de verdad en este PC** (con `empaquetado/probar_instalado.py`, en `C:\CerenGEST1\build`, con su propio
  `equipo.json`): el instalador en silencio; `--comprobar --con-word` con las 13 piezas bien, incluidos Word y el
  almacén de Windows real; arrancar sin consola, crear una entidad (id único; sus claves se borraron del almacén
  al acabar), «Este equipo» dice «instalado», hoja de encargo con su PDF hecho por Word, QR de una factura en PDF
  leído, «Cerrar CerenGEST»; actualizar encima con el programa abierto (lo cierra y lo sustituye); el borrado
  diferido al desinstalar; la entrada de «Aplicaciones instaladas» con una clave de prueba del registro, borrada.
- **Aceptación.** (1) Instalación y arranque sin consola ni administrador: hecho en este usuario de Windows, **no
  en uno limpio** (ver «No verificado»). (2) La lista del año aparece el 1 de enero sin marcar y avisa en Inicio:
  con pruebas. (3) Buscar importes y porcentajes fiscales en el código solo da con el archivo de límites:
  `test_ningun_limite_fiscal_escrito_en_el_codigo`.
- **No verificado** (pasos en `docs/pruebas/instalacion.md`): instalar en **otro ordenador o en un usuario de
  Windows limpio** (crear uno pide administrador: no se hizo), con doble clic y sus ventanas, el aviso de
  SmartScreen o del antivirus (el programa no va firmado), los accesos directos y «Aplicaciones instaladas» de
  verdad, y desinstalar desde Windows; un equipo sin Word o con otra versión de Windows; la extensión cargada en
  Chrome diciendo «Conecta con…»; dos equipos reales con versiones distintas viendo el aviso de «sin actualizar».
- **Pendiente de confirmar (valores puestos):** que la lista de 2026 salga ya sin marcar en noviembre (se marca o
  se deja); las fuentes legales escritas en `limites_2026.json` (de memoria, a cotejar) y el 5 % de difícil
  justificación de 2026.
- Pruebas nuevas: `test_equipo`, `test_version`, `test_instalacion`, `test_tareas_anuales`, `test_limites`,
  `test_ayuda`, cuatro en `test_lanzador` y tres en `test_web`. Comprobado en el navegador con la demo: «Este
  equipo», «Cerrar CerenGEST», la página de la extensión, «Tareas del año» (marcar una) y la ayuda. Suite completa:
  1046 pruebas (986 al empezar). La batería rápida tarda ya unos 3 minutos, no 1.

## P12: paneles e informes (23/11/2026)

Rama `p12-paneles` (desde `p16-instalador`), sin subir ni fusionar. **Sin migración:** el esquema sigue en **M64**
(siguiente libre: **M65**); los paneles solo leen. Plan aprobado por David el 23/11/2026 con las seis propuestas por
defecto («Sí, adelante»). Un commit por tarea.

- **Decidido en la ronda de definición.** (1) Arriba del panel: tesorería, pendiente de cobro y carga de trabajo.
  (2) Área nueva **«Paneles»** en el menú; Inicio se queda como está, con un enlace al panel. (3) Rentabilidad con
  dos márgenes, sin y con estructura, y sin enseñar nunca el coste de una persona. (4) Informes en archivo en HTML
  de un solo archivo más Excel, **sin PDF directo** (pediría Word en cada arranque o una librería nueva): se imprime
  a PDF desde el navegador. (5) Los informes los hace solo un socio; cada día, solo si lo activa en «Este equipo».
  (6) Modo pantalla cada 5 minutos, sin cifras de partida.
- **Permisos.** El módulo `paneles` (ya existía en la lista; ningún perfil lo trae de partida salvo el socio) da
  acceso a las pantallas «panel…»; **cada bloque o pantalla exige además el módulo del que salen sus datos**:
  tesorería, cobros, IVA, resultado y socios → `contabilidad`; presupuestos y «Estadísticas comerciales» →
  `honorarios`; carga de trabajo → `horas`; obras y plazos → `obra`; «Rentabilidad» → `contabilidad` y `horas`.
  Sin el módulo, el bloque no se calcula (no es que se oculte) y la pantalla da 403. Hacer los informes en archivo
  y activar los diarios: solo socios (`SOLO_SOCIOS`). Todo respeta el alcance por expediente, aunque quien solo ve
  lo asignado no puede tener `paneles`.
- **Tarea 1 · Panel del estudio** (`panel.py`, `/panel`). Ocho bloques, cada uno con sus cifras, su gráfico y su
  tabla, y un enlace a la pantalla de la que sale: tesorería (bancos hoy, saldo mínimo previsto y saldo a fin de
  cada uno de los 3 próximos meses; línea de 12 semanas con el colchón), pendiente de cobro por antigüedad, carga
  de trabajo de 8 semanas por persona (y los encargos que no llegan a su fecha), IVA del trimestre en curso y del
  anterior, resultado del año frente al anterior en los mismos meses, socios (beneficio del año, cobrado a cuenta y
  cuenta corriente), presupuestos (enviados sin respuesta, borradores y aceptación del año) y obras en marcha con
  los plazos de 30 días. **Cada bloque llama a la misma función que su pantalla de detalle**, así que las cifras
  coinciden (hay pruebas que las comparan).
- **Gráficos sin librerías.** `graficos.py` calcula la geometría en enteros (barras, columnas agrupadas con
  negativos, una línea con raya de referencia) y las macros de `_graficos.html` escriben el SVG, con el escapado de
  siempre; colores en `static/panel.css`. `base.html` tiene un bloque `cabecera` para que una pantalla cargue su
  hoja de estilos.
- **Tarea 2 · Rentabilidad** (`rentabilidad.py`, `/panel/rentabilidad`). Por expediente en curso, terminado o
  archivado con algo facturado, apuntado o gastado: **facturado** (la base de la cuenta 705 con ese expediente: lo
  mismo que «Facturado (base)» de su ficha; una rectificativa o una factura deshecha restan solas) **− horas
  apuntadas × coste hora de cada persona en el año del parte − gastos** (cuentas del grupo 6 con ese expediente) =
  margen, en euros y en %, y €/h real. El coste hora de la persona es su coste anual ÷ (jornada × % facturable) de
  «Personas del estudio», del último año con costes hasta el del parte; si esa persona no tiene, el coste hora de su
  ficha; sin ninguno, cuenta a 0 y la fila lleva un asterisco. **«Con estructura»** resta además las horas por el
  coste indirecto por hora de la calculadora de ese año. Agregada por tipo de encargo (el del expediente), cliente y
  procedencia; filtro «en curso / terminados»; exportación a Excel (cuenta como lectura). **Aviso en el expediente**
  (arriba, bajo las cifras) cuando las horas apuntadas superan las rentables de su presupuesto aceptado, y más
  fuerte cuando superan las que cubren costes; solo lo ve quien tiene horas y honorarios.
  - Comprobado a mano con la demo: E26_002, 143,18 € facturados − (4 h × 31,50 € + 3 h × 25 €) = **−57,82 €**.
- **Tarea 3 · Estadísticas comerciales** (`comercial.py`, `/panel/comercial`). Como las estadísticas de
  «Presupuestos», cuenta **el último presupuesto aceptado o rechazado de cada expediente**, en el año de su fecha.
  Evolución por años (decididos, aceptados, % de aceptación, importe medio, importe medio de los aceptados, total
  aceptado, tiempo medio del envío a la respuesta y €/h), y lo mismo por procedencia y por tipo de encargo (el del
  presupuesto), con filtro de año. La aceptación del panel es la fila del año en curso de esta pantalla. Las tablas
  de «Presupuestos» siguen donde estaban.
- **Tarea 4 · Informes en archivo** (`informes_archivo.py`, `/panel/informes`). En
  `<exportaciones>/Informes/<entidad>/`: `panel_del_estudio`, `pendiente_de_cobro` (factura a factura),
  `prevision_de_tesoreria` (12 semanas, 6 meses y cada cobro y pago esperado), `iva_del_trimestre` (con los
  impuestos pendientes), `carga_de_trabajo` (con cada encargo y si llega a su fecha) y `obras_para_la_rc` (año en
  curso y anterior), cada uno en un `.html` que se abre sin conexión (estilos dentro; sin programas, imágenes ni
  enlaces), más `informes.xlsx` con una hoja por informe. Se rehacen enteros y sustituyen a los anteriores. Son del
  estudio entero, con todas las cifras. **Aviso siempre a la vista** (pantalla, «Este equipo» y dentro de cada
  archivo): salen sin el cifrado de CerenGEST.
  - **Una vez al día:** casilla en «Este equipo» (solo socios), apagada de partida. Es un ajuste de cada equipo y
    por entidad (`equipo.json`, sección «informes»: entidades activadas y día en que se hicieron); no va a la base.
    Los rehace el arranque al abrir la entidad, como la copia diaria; un fallo se anota y no impide entrar. Nunca en
    un equipo con acceso limitado.
- **Tarea 5 · Modo pantalla** (`/panel/pantalla`). El panel sin menú, buscador ni formularios, con la letra algo
  mayor. La página se vuelve a pedir sola cada 5 minutos (`<meta http-equiv="refresh">`, sin JavaScript) y cada
  petición renueva la sesión, así que **no se cierra por inactividad mientras esté abierta** (al cerrarla, caduca
  como siempre). **De partida, sin cifras económicas** (ni los bloques de contabilidad ni el importe de los
  presupuestos); con `?cifras=1`, solo un socio. La pantalla completa es la del navegador (F11).
- **Ayuda:** área «Paneles» con sus cuatro pantallas.
- **No hecho, a propósito:** las tareas 5 y 6 del archivo de la fase (móvil: son de P20) y la segunda mitad de la 7
  (producción frente a facturado, tareas vencidas e importe de las oportunidades), que depende de P18 y P19.
- **Pendiente de confirmar (valores puestos):** que el bloque del IVA pida `contabilidad` y no `impuestos`; que en
  rentabilidad no entren los expedientes en presupuesto o rechazados aunque tengan horas; el coste hora de la ficha
  para quien no tiene coste del año; que el estado de los informes (carpeta y fechas) lo vea cualquiera con
  `paneles`; 5 minutos fijos en el modo pantalla.
- **No verificado:** el modo pantalla dejado horas en un monitor (probado que se pinta, que lleva la orden de
  actualizarse y, con pruebas, que la sesión aguanta); abrir los informes en un móvil desde Dropbox e imprimirlos a
  PDF; el Excel abierto en Excel; los informes diarios con un arranque de verdad del programa instalado (probado
  el paso del arranque con pruebas); el panel con datos reales (cifras grandes, más de cuatro personas en el
  gráfico de carga). **Los botones «Rehacer los informes ahora» y la casilla de «Este equipo» no se pulsaron en el
  navegador**: la demo de pruebas usa el `equipo.json` de verdad y habrían escrito en él; están probados con pruebas
  y los archivos se vieron hechos con una demo aparte. Pasos: Paneles → Informes en archivo → «Rehacer los
  informes ahora», abrir la carpeta que dice y, con la de exportaciones dentro de Dropbox, abrirlos en el móvil.
- Pruebas nuevas: `test_panel` (gráficos, cifras frente a sus pantallas, permisos por bloque, modo pantalla y
  sesión), `test_rentabilidad` (un expediente al céntimo, costes por año, agregados, Excel, la demo a mano, el
  aviso del expediente), `test_comercial`, `test_informes_archivo` (sin nada de fuera, escapado, una vez al día,
  fallo en el arranque, solo socios) y las pantallas nuevas en `test_web` y `test_permisos`. Comprobado en el
  navegador con la demo: el panel, «Rentabilidad», el aviso en E26_002, «Estadísticas comerciales», «Informes en
  archivo» y «Este equipo» (sin pulsar), el modo pantalla con y sin cifras, y el informe del panel abierto como
  archivo. Suite completa: 1074 pruebas (1046 al empezar).

## Respuestas de la asesoría y ajustes (23/11/2026, rama `ajustes-asesoria`, sin migración: sigue M64)

Las respuestas a `docs/consultas/consulta_asesoria.md` están en `docs/consultas/respuesta_asesoria.md`, punto por
punto, con lo que supone cada una para el programa, las preguntas que quedan sin contestar y una **revisión de las
fuentes** hecha el mismo día (instrucciones del 130, Manual de Renta 2025, consultas de la DGT y ayuda de la
aplicación de la AEAT). El texto es un análisis sin firma: se toma como criterio orientativo.

- **Decisiones de David:**
  - **IVA de los vehículos, al 50 %.** El tipo «Vehículo» no cambia. A mano: registro de viajes que lo sostenga.
  - **Facturae: se hace**, como cambio de formato de una factura ya emitida en la AEAT. P14 queda desbloqueada con
    las condiciones escritas en `docs/plan/P14_facturae.md`. Riesgo de zona gris conocido y asumido.
  - **Compras de fuera de la UE sin DUA** (IVA cobrado por la tienda): no se deduce; gasto por el total. Ya era así.
- **Cambios hechos:**
  - **130:** la casilla 02 de los datos de cada socio incluye el porcentaje de gastos de difícil justificación de
    lo acumulado, con el tope anual, y la 03 baja en lo mismo (`modelo_184.datos_130`). Se enseña la cifra aparte
    porque el tope es uno solo para todas las actividades del socio. Antes se dejaba fuera.
  - **Factura a nombre de un socio:** no deduce IVA; va entero al gasto (`preparar_gastos`). En las comidas en
    viaje, la casilla del socio dice de quién es la comida y manda el justificante, como antes.
  - **Documentación de obra:** 12 años de partida (antes 10). Quien ya guardó su plazo lo conserva.
  - **Página de la extensión:** avisa de que la aplicación de la AEAT no admite varios destinatarios, pone ella la
    fecha de expedición y solo admite números de factura numéricos.
- **Pendiente de la asesoría (no se toca hasta entonces):**
  - Gastos a nombre de un socio (colegio, responsabilidad civil): según el Manual de Renta, son de la entidad si se
    pacta su pago con cargo a ella, y del socio si no. El programa los lleva hoy a gastos de CEREN y se los carga
    enteros a ese socio en el 184, que no es ninguna de las dos cosas. Elegir vía y, si es el pacto, escribirlo.
  - Autónomos y seguro de salud pagados por CEREN: retirada del socio, salvo que digan otra cosa.
  - Regularizaciones: Dropbox de años anteriores, lo deducido entero en 2025 (CYPE, ordenador, móvil), anticipos
    de 2025 cobrados sin factura.
  - Confirmar lo que vienen presentando en el 390, el 347 y el 184.
- **Anotado para más adelante, sin hacer:** IVA de los anticipos en el trimestre del cobro (el programa solo conoce
  la fecha de la factura, y la AEAT pone la del día en que se emite); límites de manutención en el extranjero;
  paquete trimestral para la asesoría; cuadro de conciliación del 184; hoja con la especificación de la extensión;
  copia de la factura con formato propio.
- **Carpetas:** `docs/carpetas.md` reúne qué carpetas usa el programa en el disco local y en Dropbox.
- Pruebas: `test_factura_a_nombre_de_un_socio_no_deduce_el_iva` (nueva) y las del 130 y de los plazos, ajustadas.

## P14: Facturae para administraciones (23/11/2026, rama `p14-facturae`, esquema M65)

Rama desde `ajustes-asesoria`, sin subir ni fusionar. Es un **cambio de formato** de una factura ya emitida en la
aplicación de la AEAT, no una emisión (decisión de David del 23/11/2026; zona gris conocida y asumida).

- **Comprobado en la fuente antes de empezar:**
  - Portal de proveedores de FACe (preguntas frecuentes y pantalla «Remitir factura», leídas con la sesión de
    David): admite Facturae **3.2, 3.2.1 y 3.2.2**; el archivo tiene que ir **firmado** con un certificado reconocido
    por @firma (XAdES B-Level con política de firma, XAdES-EPES o XAdES XL); toda factura lleva oficina contable,
    órgano gestor y unidad tramitadora; hay un validador previo; remitir tiene un paso «Subir anexos»; devuelve un
    justificante con número de registro y CSV; estados: registrada, registrada RCF, en trámite, pagada, rechazada,
    anulada (el proveedor solo solicita la anulación).
  - Orden HAP/1074/2014, anexo I: papeles 01 (oficina contable), 02 (órgano gestor), 03 (unidad tramitadora) y 04
    (órgano proponente, opcional), con el código DIR3 de cada unidad. Ley 25/2013, art. 5 y disp. adicional 2.ª:
    formato estructurado y firma electrónica avanzada (XAdES). Art. 4: las comunidades de bienes no están en la lista
    de obligados; cualquier proveedor «podrá» remitir factura electrónica.
  - Esquema oficial 3.2.2 de facturae.gob.es. Las facturas que David presentó en 2024 y 2025 las hizo con MiFacturae
    y las firmó con AutoFirma: ese es el camino de firma que se describe en la pantalla.
- **Decisiones de David (ronda de definición, todas las propuestas aceptadas):**
  1. Solo Facturae 3.2.2.
  2. **El PDF de la AEAT es obligatorio para generar.** Se lee su QR (NIF del emisor, serie y número, fecha e
     importe) y se compara con lo apuntado; si no cuadra, no se genera ni se escribe nada. Se guarda junto al
     Facturae y, al remitir, va como anexo en FACe (no dentro del XML).
  3. El archivo lleva la **serie y el número tal como los escribe la AEAT** (leídos del QR). Con el apunte se casan
     sin contar ceros a la izquierda ni guiones («F26_001» es «F26_00000001» y «F2600000001»).
  4. Líneas: las de la proforma a la que sustituyó la factura, si suman su base; si no, una con el concepto.
     CerenGEST no guarda las líneas de la factura de la AEAT: la pantalla las enseña para compararlas con el PDF.
  5. De momento no se pasan: facturas con suplidos, sin IVA, con anticipo cobrado de su proforma, rectificativas ni
     rectificadas; tampoco las de una entidad persona física ni a clientes de fuera de España.
  6. Los dos archivos quedan en la carpeta del expediente, subcarpeta `Facturas`; sin expediente, en
     `exportaciones\Facturae`. Módulo «Contabilidad».
  7. Los dos esquemas oficiales van con el programa (`cerengest/referencias/facturae/`): `Facturaev3_2_2.xsd`
     (facturae.gob.es) y `xmldsig-core-schema.xsd` (w3.org). Se validan sin salir a la red.
- **Lo hecho:**
  - **M65:** en `terceros`, `es_administracion` y los cuatro códigos DIR3; tabla `facturae` (una fila por factura,
    id fijo; compartimento «contabilidad»): serie y número de la AEAT, archivos, resumen del PDF y seguimiento.
  - **Ficha del cliente:** bloque «Administración pública (factura electrónica)» con los códigos DIR3.
  - **`cerengest/facturae.py`:** `revisar` (lo que llevaría el archivo y lo que impide generarlo, todo leído del
    apunte, de su asiento y de su línea de IVA), `construir` (XML sin firmar, validado contra el esquema),
    `comprobar_pdf`, `generar` y `anotar_seguimiento`. El archivo dice en su texto adicional que el original es el
    PDF de la AEAT. Sin firma, huella, QR, numeración ni registro de facturación; no se envía nada.
  - **Pantalla** `Contabilidad → Facturas emitidas → Facturae` (solo en las facturas a una administración): vista
    previa sin edición, generar con el PDF, descarga de los dos archivos, pasos para firmar con AutoFirma, validar y
    remitir en FACe, y seguimiento a mano con los estados de FACe. Con la subida anotada no se regenera; tras un
    rechazo se vuelve a «generada».
  - La lista `PROHIBIDOS` de la extensión no se ha tocado.
- **Sin verificar (lo tiene que hacer David):** ver `docs/pruebas/facturae.md`. En resumen: no hay todavía ningún PDF
  real de la aplicación de la AEAT, así que la lectura de su QR y lo que lleva dentro (cómo escribe la serie y el
  número, si el importe es con o sin retención) están probados solo con un QR fabricado; que AutoFirma firme este
  archivo en un formato que FACe acepte y con qué certificado firma la comunidad de bienes; y el validador de FACe
  con un archivo firmado.
- Pruebas: `tests/test_facturae.py` (32). Suite completa: 1107 en verde (1075 al empezar).

## P21: prototipo de emisión con VERI*FACTU (23/11/2026, rama `p21-verifactu`, sin migración: sigue M65)

Rama desde `p14-facturae`, sin subir ni fusionar. **La regla «CerenGEST no emite facturas» sigue en pie**: la fase es
un prototipo aparte y un informe para que David decida (`docs/verifactu/informe.md`).

- **Decisiones de David (plan aceptado tal cual):** descargar los esquemas oficiales y guardarlos con su origen; el
  instalador deja fuera el prototipo; envío de prueba con el NIF del titular del certificado como emisor y un cliente
  inventado con NIF de pruebas; ninguna librería nueva.
- **Comprobado en la fuente** (detalle y citas en `docs/verifactu/requisitos.md`): CEREN queda obligada el
  1/7/2027 (RD 1007/2023, art. 3.1.d, y RDL 15/2025, convalidado); un programa propio necesita la declaración
  responsable de quien lo hace; en VERI*FACTU no hay firma, ni registro de eventos, ni conservación obligatoria en el
  programa; una cadena por sistema y obligado, y dos equipos sin conexión serían dos sistemas (número de instalación y
  serie propios); se pueden usar a la vez varios sistemas; el importe total del registro y del QR es base + IVA, sin
  la retención; una «factura de prueba» enviada al entorno real es real.
- **Lo hecho (`cerengest/verifactu/`):**
  - `esquemas/`: XSD y WSDL oficiales (versión 1.0), con origen, fecha y SHA-256 en `LEEME.md`; git los guarda sin
    tocar los finales de línea (`.gitattributes`).
  - `registro.py`: registro de alta, de anulación y mensaje de envío, comprobados contra el esquema; importes en
    céntimos.
  - `huella.py` y `cadena.py`: huella SHA-256 leída del XML escrito (coincide con los tres ejemplos de la AEAT) y
    cadena con comprobación de huellas, enlaces y reloj.
  - `qr.py`: dirección de cotejo, QR de nivel M con zxing-cpp (ya instalado) y textos obligatorios.
  - `envio.py`: prepara el mensaje SOAP y una orden de PowerShell que usa el certificado del almacén de Windows y solo
    envía a `prewww1`/`prewww10`; lee la respuesta. Archivos en `.claude/pruebas/verifactu/` (fuera de git).
  - Ninguna pantalla, ruta, tabla ni permiso nuevo; `empaquetado/construir.py` excluye el paquete y sus datos.
- **Recomendación del informe:** todavía no emitir desde CerenGEST; seguir con la aplicación gratuita hasta que se
  confirme el certificado de la comunidad y la responsabilidad de fabricante, haya un motivo que la gratuita no cubra
  y se haya probado el envío. Emitir costaría cuatro fases (E1–E4 en el informe) y mantenimiento continuo.
- **Envío al entorno de pruebas (con David delante, `docs/verifactu/prueba_envio.md`):** con el certificado de
  representante de CEREN, el primer envío se rechazó porque el NIF inventado del cliente no está en el censo (error
  1239); el segundo, con David como cliente, salió **Correcto** en las dos altas y la anulación (CSV
  A-VSPYSYT5XF8DSS). El certificado de la comunidad vale para enviar en su nombre y la AEAT da por buena la huella.
  Se añadió a `envio.py` la opción de elegir el cliente (`--nif-cliente`, `--nombre-cliente`).
- **Sin verificar:** el certificado en el entorno real; el texto del art. 201 bis LGT; el documento de validaciones y
  errores; cómo sigue la cadena tras un registro rechazado.
- Pruebas: `tests/test_verifactu.py` (24).

## P22: una entrada para Claude (23/11/2026, rama `p22-claude`, esquema M66)

Rama desde `p21-verifactu`, sin subir ni fusionar. Siguiente migración libre: **M67**. Un commit por tarea (siete).
Sale de la pregunta de David «¿puede Claude manejar el programa?»: puede **preparar**; apuntar, solo una persona.

- **Decisiones de David en la ronda de definición (23/11/2026, plan aceptado tal cual):**
  - La usan **solo los socios**: módulo nuevo `claude` («Claude (propuestas)»), que de partida solo tienen ellos.
  - Se conecta con la **aplicación de escritorio de Claude y Claude Code**, con la suscripción; sin clave de API.
  - **Sin voz ni transcripción** en esta fase. Claude puede leer el **nombre del cliente** (solo el nombre).
  - Las propuestas **no caducan**; se avisa de las de más de siete días.
  - **Las propuestas sí viajan entre los equipos de los socios, como rastro, pero solo se confirman en el equipo
    donde se pidieron.** Cambia la propuesta inicial del archivo de la fase («no se sincronizan») porque el historial
    solo recoge tablas que se sincronizan.
  - Constan **a nombre del socio que enciende la entrada** en ese equipo. **Las horas, solo las suyas.**
  - **Ninguna librería nueva:** la parte del protocolo que hace falta está escrita a mano.
- **Comprobado en la documentación oficial antes de proponer:** una herramienta local se da de alta en la aplicación
  de escritorio en Ajustes → Developer → «Edit Config» (`%APPDATA%\Claude\claude_desktop_config.json`, orden y
  argumentos; hay que cerrarla del todo) y en Claude Code con `claude mcp add --transport stdio <nombre> -- <orden>`;
  el protocolo (MCP, versión 2025-06-18) por entrada y salida estándar son mensajes JSON-RPC en UTF-8, uno por línea;
  la librería oficial (`mcp` 2.3.0) arrastra unas quince dependencias, y por eso no se usa.
- **Tarea 1 · M66 y módulo.** `claude_propuestas` (acción, módulo, expediente, lo propuesto en JSON, lo que se pidió,
  si sale de un documento, estado, quién la pidió, «Claude», equipo, quién la resolvió, lo apuntado si se corrigió y
  el apunte creado) y `claude_lecturas` (cada consulta: qué, de quién, sobre qué y cuántas filas; no su contenido).
  Compartimento `mod:claude`. **La base** no deja borrar una propuesta, ni cambiar lo que propuso Claude, ni tocar
  una ya confirmada o descartada, ni cambiar o borrar una lectura (disparadores).
- **Tarea 2 · La entrada, apagada de partida** (`claude_entrada.py`, `web/claude_web.py`). La enciende un socio en
  Configuración → Este equipo → «Entrada para Claude», con el aviso de lo que sale del ordenador. **La clave está en
  el almacén de credenciales de Windows** (`claude:entrada`; el identificador del equipo, `claude:equipo`); en la
  base (`metadatos`, clave `claude_entrada`, que no se sincroniza) solo quedan quién, desde cuándo y la huella de la
  clave: **una base llevada a otro equipo llega apagada**, y si quien la encendió deja de ser socio, también. La
  entrada del puente es `POST /api/claude/<herramienta>`: sin sesión ni `_token`, con la clave en una cabecera,
  **nunca desde un navegador** (una petición con «Origin» no existe) y **apagada no responde nada** (404 vacío; con
  la clave equivocada, 401 vacío). No hay `GET` (cada lectura se anota, y un GET no escribe).
- **Tarea 3 · Lo que puede leer** (tres consultas, anotadas una a una): expedientes abiertos (código, título, nombre
  del cliente y si es presupuesto o encargo; con filtro de texto para no traer toda la lista), tipos de trabajo y
  actividades de las horas, e hitos por facturar de un expediente (**número, nombre y porcentaje, sin importes**).
  Con el alcance y los módulos de quien encendió la entrada; el mismo mensaje si el expediente no existe, está
  cerrado o no es suyo.
- **Tarea 4 · Las cinco propuestas** (lista cerrada, `claude_herramientas.py`): entrada del diario de obra (visita,
  incidencia o nota; **las órdenes y asistencias del libro de órdenes, no**), parte de horas (a un expediente o a una
  actividad), nota del bloc, proforma de un hito y anotación de agenda. Cada una comprueba lo que llega y deja una
  fila pendiente: **no apunta nada**. No admite ningún dato fuera de su lista. Tope de 50 sin revisar; la misma
  propuesta repetida no se duplica.
  - **Proforma:** Claude solo elige el hito. El concepto, la base, el IVA y la retención los pone CerenGEST (lo mismo
    que el formulario abierto desde ese hito; la retención por defecto pasa a `proformas.retencion_propuesta`) y
    **los importes no vuelven a Claude**. «En borrador» es la propuesta: al confirmarla queda como cualquier
    proforma, pendiente de factura, y su documento se genera en Facturas emitidas. No toca el hito ni la contabilidad.
  - **De un documento:** si Claude dice que la petición sale de un texto que ha leído y no de lo dictado, la
    propuesta lo marca y la pantalla lo avisa en rojo. Con marca o sin ella, nada entra sin confirmar.
- **Tarea 5 · Bandeja** (`claude_bandeja.py`; Gestión → **«Propuestas de Claude»**): pendientes, confirmadas y
  descartadas. Va en un módulo aparte de la entrada, que no lo conoce: desde el puente no hay camino a un apunte. Cada propuesta
  enseña campo a campo lo que se va a apuntar; se corrige, se confirma o se descarta. **Confirmar llama a la función
  de la pantalla de siempre** (`obra.anotar` o `visitas_movil.recoger`, `horas.registrar`, `notas.crear`,
  `proformas.crear`, `agenda_anotaciones.guardar`) con los permisos de quien confirma y en la misma transacción que
  el cambio de estado: si esa función rechaza algo, la propuesta sigue pendiente. Lo corregido va a `apuntado`; lo
  propuesto no se toca. En una visita se pueden adjuntar las fotos y notas de voz de `Entrada/Visitas` (las elige la
  persona; Claude no las ve). Quien no tiene el módulo o el expediente de una propuesta no la ve (404); con el módulo
  en consulta, la ve y no la confirma. Aviso en Inicio (de las que se confirman en ese equipo). Los socios ven
  también lo que ha leído Claude. **El rastro** está en el historial de la propia fila: el alta, a nombre de quien la
  pidió, con «Claude» y lo propuesto; el cambio, a nombre de quien confirma o descarta.
- **Tarea 6 · El puente** (`claude_puente.py`): el programa que arranca Claude. Saludo, lista de herramientas y
  llamada; no abre la base. Lee la clave del almacén (en la configuración de Claude no va ninguna) y llama al
  CerenGEST abierto en 127.0.0.1; si está cerrado, apagada o con otra clave, se lo dice a Claude. En desarrollo es
  `python -m cerengest.claude_puente`; instalado, `CerenGEST.exe --claude [--puerto N]`.
- **Tarea 7 · Ayuda y demo.** `/ayuda/claude` («Pedirle cosas a Claude»): qué se le puede pedir, qué no, qué sale
  del ordenador y los pasos de alta con la orden exacta de ese equipo. `docs/pruebas/entrada_claude.md`: cómo
  conectarlo y probarlo de verdad. La demo trae dos propuestas de ejemplo (una visita y una proforma) que se
  confirman sin encender nada.
- **Decidido al hacerlo (se cambia fácil):**
  - La clave es una por equipo (no por entidad): «Cambiar la clave» en una entidad apaga la entrada de las demás
    entidades de ese equipo hasta que se vuelvan a encender.
  - Apagar la entrada no impide confirmar o descartar lo que ya estaba en la bandeja.
  - El nombre del cliente solo sale si quien encendió la entrada tiene el módulo de clientes.
  - Los hitos se leen sin importes (lectura mínima).
  - Las propuestas de ejemplo de la demo llevan el equipo «demo» y solo valen en la entidad de demostración.
  - El archivo de pasos no se llama `claude.md`: en Windows sería un `CLAUDE.md` y Claude Code lo cargaría como
    instrucciones de esa carpeta.
- **Reglas comprobadas con pruebas:** apagada o con otra clave, nada responde; ninguna herramienta de facturación,
  contabilidad, impuestos, usuarios, claves, copias, sincronización, configuración ni borrado, ni ninguna que
  confirme (`test_la_lista_de_herramientas_es_cerrada_y_no_tiene_nada_prohibido`, que mira también qué módulos usa
  la entrada); un texto con instrucciones escondidas se queda en propuesta; el apunte confirmado es igual al de su
  pantalla; el puente no llega a confirmar; un GET no escribe; rutas con módulo; dos equipos sincronizados no
  duplican nada. La lista `PROHIBIDOS` de la extensión no se ha tocado.
- **Pendiente de confirmar con David (valores puestos):** que el nombre del cliente dependa del módulo de clientes;
  que los hitos vayan sin importe; el tope de 50 propuestas sin revisar; que las propuestas de un socio las vea y
  confirme el otro en el mismo equipo (sí, si tiene el módulo).
- **Sin verificar (lo tiene que hacer David, `docs/pruebas/entrada_claude.md`):** **nada se ha probado con la
  aplicación de Claude ni con Claude Code de verdad** (no se toca la configuración de Claude del equipo): que la
  aplicación arranque el puente, que acepte la versión del protocolo (2025-06-18; el puente contesta también a
  2025-03-26 y 2024-11-05), cómo pide permiso en cada llamada y cómo redacta Claude las propuestas. Sí está
  comprobado, con el programa construido (sin consola), que `CerenGEST.exe --claude` saluda y enseña las ocho
  herramientas por la entrada y la salida estándar. El instalador no se ha rehecho ni se ha subido la versión.
- Pruebas: `tests/test_claude_entrada.py`, `tests/test_claude_bandeja.py` y `tests/test_claude_puente.py`
  (85), con Claude simulado. Suite completa: 1216 en verde (1131 al empezar). Comprobado en el
  navegador con la demo: «Este equipo» (encender y apagar), el aviso de Inicio, la bandeja, una propuesta de
  proforma confirmada y la ayuda.

## P15: personas físicas, economía personal e imputaciones entre entidades (24/11/2026, rama `p15-entidades`, esquema M67)

Rama desde `p22-claude` (`9111278`), sin subir ni fusionar. Siguiente migración libre: **M68**. Un commit por tarea
(siete) y el de cierre. Es la «fase 12» del plan original: que cada socio lleve en su entidad su actividad como
autónomo y su economía personal, y que su parte de la comunidad le llegue sola.

- **Decisiones de David en la ronda de definición (23/11/2026, las doce propuestas y el plan aceptados tal cual):**
  - **Entidades:** en esta fase solo la de David. Miguel recibe su parte como informe para imprimir. Familiares y
    empresa, fuera.
  - **Economía personal:** opcional por entidad; activada de partida en la de una persona.
  - **Modelos de la persona:** 130 y resumen para la renta siempre; 303 propio reutilizando el de la comunidad; sin
    111 propio (el de siempre sigue ahí si retiene a alguien).
  - **Mutualidad:** su tope deducible no se aplica; queda «a confirmar».
  - **Gastos de difícil justificación:** el 130 de la persona suma lo de la comunidad y lo propio y aplica **un único
    tope anual**.
  - **Regla del 70 %:** solo un aviso en su 130; decide la persona.
  - **Vivienda afecta:** en la entidad de la persona, con el despacho repartido entre la comunidad y su actividad.
    Lo suyo se trae de la comunidad una vez; la pantalla de la comunidad sigue para quien no tenga entidad.
  - **Colegio y responsabilidad civil:** en la entidad de la persona, gasto «ligado a la comunidad». En la comunidad
    no cambia nada hasta que conteste la asesoría.
  - **Cómo viaja la imputación:** archivo cifrado en la carpeta de exportaciones, con un código de vínculo que se
    pone una vez. Se publica y se trae a mano.
  - **Acceso:** solo la persona; sin sincronización de partida. **Excel personal:** última tarea; sus cifras no
    salen del equipo. **Tamaño:** dos mitades en la misma rama (A, tareas 1–4, cerrada en verde antes de empezar B).
- **Lo que el archivo de la fase daba por decidido y ya no vale** (respuestas de la asesoría del 23/11/2026): «el
  5 % va en la renta y no en el 130» (va en la casilla 02, con un solo tope para todas las actividades de la
  persona); «mover la vivienda de la comunidad a la entidad del socio» sin más (hay que repartir la superficie y se
  declara con el 036); y la imputación solo con rendimiento y retenciones (lleva aparte la difícil justificación,
  lo cobrado a cuenta y lo facturado con retención).
- **Tarea 1 · Entidad de persona física y M67.** El tipo existía pero nada se adaptaba. Ahora, al crearla: bolsas
  «Lo personal» (cuenta 550, titular de la explotación) y «Gastos compartidos» (552), el fondo como «Patrimonio y
  resultados», cuentas propias (4732 y los gastos del titular) y categorías de la economía personal; **sin socios
  ni reparto** (el cierre regulariza y deja el resultado en la 129). `persona.py` dice qué tipos de operación, qué
  casillas y qué pantallas hay en cada clase de entidad: las de una persona **no existen en la comunidad** (404) y
  al revés. `operaciones.ambito` («actividad» o «personal») en cada apunte. Pantalla «Opciones de la persona»
  (economía personal, modalidad simplificada y si lo ligado a la comunidad resta en su 130). Módulo nuevo
  **`economia`** («Economía personal»). M67 lleva todo el esquema de la fase: ámbito, `persona_ajustes`,
  `vinculos_entidad`, `imputaciones`, `modelo_datos`, reparto de la vivienda (`pct_comunidad`,
  `deducible_comunidad_cent`), `categorias_personales` y `presupuesto_personal`.
- **Tarea 2 · Imputación desde la comunidad** (`imputaciones.py`; Modelos de impuestos → «Publicar la imputación de
  cada socio» / «Imputación de la comunidad»). La comunidad publica por socio y periodo (cada trimestre, acumulado
  desde el 1 de enero, y el año) los mismos datos del 184 y del 130 (`modelos.atribucion`), más lo cobrado a cuenta
  del beneficio y lo facturado con retención. Queda guardada y, si la entidad del socio está vinculada, se escribe
  `exportaciones/imputaciones/imputacion_<socio>_<año>_<periodo>.cgimp`. **Vínculo:** la comunidad enseña una vez un
  código de 20 caracteres; el socio lo escribe en su entidad con el NIF de la comunidad. La clave del archivo sale
  del código y de los dos NIF (HKDF; AES-GCM): **el archivo de un socio no se abre desde la entidad de otro**, ni
  escribiendo allí su código. Cada entidad guarda solo un resumen del código, **dentro de su base cifrada y no en el
  almacén de Windows** (excepción a la regla de las claves, a propósito): tiene que llegar con la entidad a los
  demás equipos de quien la usa, y quien abre la base de la comunidad ya ve lo que se atribuye a cada socio. La entidad del socio la trae (de la
  carpeta o de un archivo) como fila de **solo lectura** (la base no deja cambiarla ni borrarla); una publicación
  nueva del mismo periodo sustituye a la anterior y deja historial en las dos entidades. Sin entidad del socio:
  informe para imprimir. Vincular y anular, solo socios. Nada sale del ordenador.
- **Tarea 3 · Modelo 130, su pago y resumen para la renta** (`modelos/modelo_130.py`, `renta.py`). Casillas 01 a 19
  según las **instrucciones del modelo en la sede de la AEAT** (leídas el 23/11/2026; página del 11/09/2026):
  acumulado, 20 % de la 03, pagos de trimestres anteriores, retenciones, minoración por rendimientos bajos del año
  anterior (la persona escribe ese rendimiento), resultados negativos de trimestres anteriores, deducción por
  vivienda (la escribe la persona; se comprueba su máximo) y complementaria. Suma la actividad propia y la
  imputación traída; avisa si falta la del trimestre, si se aplica el tope de difícil justificación y si el año
  anterior el 70 % o más de los ingresos llevó retención. **Fichero** para importar en el formulario de la sede
  (añadido a petición de David el 24/11/2026, tras el cierre): diseño DR130e15v12.xls, versión 1.2 (Orden
  HAP/258/2015, actualizado en marzo de 2019), página de 600 posiciones; el declarante va entero en el campo de
  apellidos, así que el nombre de la entidad tiene que ir como «Apellido1 Apellido2 Nombre». El pago se apunta en la **4732**, aparte de las retenciones soportadas (473). Cada modelo
  en su entidad (`modelos.modelos_de`): el 184 en la comunidad, el 130 en la de la persona. Tipos de gasto propios de
  la persona (mutualidad o autónomos, colegio, responsabilidad civil) y marca «ligado a la comunidad». Porcentajes e
  importes del pago fraccionado, en `limites_2026.json` con su fuente. El resumen para la renta reúne actividad,
  atribución (con lo que la minora), difícil justificación, retenciones, pagos fraccionados e ingresos personales.
- **Tarea 4 · Vivienda afecta** (`recibidos.py`, `vivienda_traspaso.py`). En la entidad de la persona cada afectación
  dice qué parte del despacho es para la comunidad; de cada recibo se guarda cuánto de lo deducible toca a la
  comunidad y cuánto a su actividad, así que **la misma superficie no se deduce dos veces**. Pantalla propia en
  Contabilidad y «Recibo de mi vivienda» en la bandeja. La vivienda de un socio anotada en la comunidad se lleva a
  su entidad **una vez** (mismo archivo cifrado; solo socios): desde ese día la comunidad no admite recibos suyos y
  conserva lo anotado. Lo traído entra como «todo para la comunidad»; el reparto lo fija la persona.
- **Tarea 5 · Economía personal** (`economia.py`; área nueva del menú, solo si la persona la lleva). Categorías de
  partida con identificador fijo (gastos fijos, variables, compartidos y ocasionales; ingresos). Un gasto personal
  pasa por la 550 y **no toca la actividad ni llega a ningún modelo**; en uno compartido se apunta la parte propia y
  el resto queda como «me deben» hasta que lo pagan. Los trasvases entre cuentas propias son el traspaso de siempre.
  Presupuesto al mes por categoría y año. Panel anual por categoría y mes con media de los meses transcurridos,
  estimación del año y presupuesto, y el ahorro (ingresos personales más resultado de la actividad menos gastos).
- **Tarea 6 · Ingresos personales sin factura** (`economia_fiscal.py`). Cada categoría de ingreso propone un
  tratamiento (capital mobiliario con su retención, juego, venta de objetos con su coste, donación con el aviso del
  impuesto de donaciones, propina, o ninguno) y **la persona lo decide en cada apunte**. Van a la 550, no a los
  ingresos de la actividad; lo que puede ir a la renta sale en su resumen. El efectivo ingresado en el banco es un
  traspaso.
- **Tarea 7 · Migración del Excel personal** (`migracion_personal.py`, mismo método que la de la comunidad): cada
  fila de MENSUAL es una operación (gasto de la actividad con o sin factura, factura emitida y su cobro, gasto o
  ingreso personal, traspaso); cada cuenta del Excel, un banco; dudas con su motivo, informe con columna
  «Decisión» y `<excel>.decisiones.json`. Compara los totales del año de la hoja ANUAL y lo que entra y sale de
  cada cuenta. **Con la copia de `datos_prueba` (en una entidad aislada que se borra): las 84 filas importadas y los
  12 totales coinciden**; quedan como dudas las filas sin cuenta, tres con la fecha de otro año (se apuntan en el mes
  de su bloque, como las cuenta el Excel) y las dos facturas, que el Excel no numera. La parte de la comunidad
  tecleada en la hoja AEAT no se importa: llega con la imputación.
- **Pendiente de confirmar con la asesoría (se ha puesto un valor y es configurable):**
  - Que los gastos propios ligados a la comunidad (vivienda, colegio, responsabilidad civil) resten en el 130 de la
    persona: opción «ligados en mi 130», encendida.
  - En qué actividad resta la vivienda: el reparto lo escribe la persona en cada afectación (0 % a la comunidad de
    partida).
  - El tope deducible de la mutualidad y el límite del seguro de salud: no se aplican; el resumen de la renta avisa.
  - Si colegio y responsabilidad civil se pactan a cargo de la comunidad: la comunidad sigue como estaba.
- **Sin verificar (pasos en `docs/pruebas/personas_fisicas.md`):** nada se ha hecho con las entidades reales (no se
  ha creado la de David ni se ha vinculado con CEREN); el 130 no se ha cotejado con uno presentado de verdad ni se ha
  importado su fichero en el formulario de la sede; la migración solo se ha contrastado en sus totales, no fila a fila; dos equipos
  sincronizando una entidad de persona; el instalador no se ha rehecho ni se ha subido la versión.
- Pruebas: `tests/test_persona.py`, `test_imputaciones.py`, `test_modelo_130.py`, `test_vivienda_persona.py`,
  `test_economia.py` y `test_migracion_personal.py` (69), con datos inventados. Suite completa: 1285 en verde (1216
  al empezar). El resumen del código del vínculo no se copia al historial de cambios
  (`sincronizacion.CAMPOS_FUERA_DEL_HISTORIAL`). Comprobado en el navegador con una
  demo aislada (comunidad y persona vinculadas): crear la entidad, opciones, publicar y traer la imputación, 130,
  resumen de renta, llevar y traer la vivienda y la economía personal.

## P18: tareas, equipo y producción (24/11/2026, rama `p18-tareas`, esquema M68–M72)

Rama desde `p15-entidades` (`d702504`), sin subir ni fusionar. Siguiente migración libre: **M73**. Commits: tareas
(`7fa1935`), tablero y plan de la semana (`22dc667`, juntas porque comparten el archivo de rutas), ausencias
(`f1c4c15`), producción y subcontratos (`d621927`, juntas porque comparten migración y mapa), panel, hoja del día y
Claude (`3207e57`), demo (`ba2609c`) y el cierre.

- **Ronda de definición (David, 24/11/2026: «Sí a todo, empieza»):** (1) tareas del estudio y de expediente; (2)
  columnas pendiente, en curso, en espera y hecha; (3) visto bueno de ausencias con interruptor apagado de partida,
  motivo teletrabajo y saldo de vacaciones con 22 días laborables editables; (4) sin reserva de recursos; (5) avance
  por hito del estudio; (6) Claude puede proponer una tarea (a la bandeja; no las lee ni las cierra); (7) las tareas
  propias salen en la hoja del día y las que tienen fecha, en la agenda (y por ella en Google Calendar, con su
  título); (8) en la entidad de una persona física, igual que en la comunidad.
- **Lo que había cambiado desde que se escribió el plan (19/11, M61):** el esquema iba por M67; la producción usa el
  coste de las horas y lo facturado que ya calcula la rentabilidad (P12); hay tres sitios nuevos donde salen las
  tareas (panel, hoja del día y entrada para Claude).
- **Tarea 1 · Tareas (M68, `tareas.py`, `web/tareas_equipo_web.py`).** `tareas` (con o sin expediente, persona,
  vencimiento, día previsto, horas previstas, prioridad, estado, puesto en su columna, origen) y `tarea_comentarios`;
  la base no deja borrar una tarea (se anula). `partes_horas.tarea_id`: al apuntar horas de un expediente se elige la
  tarea (tiene que ser del mismo expediente); la tarea enseña apuntadas frente a previstas. Módulo `obra`; endpoints
  «encargos_tarea…». **Sincronización:** con expediente, en `exp:<id>:obra`; sin él, en `mod:obra`, que **no llega a un
  equipo con acceso limitado** (`sync_accesos.SOLO_POR_EXPEDIENTE` = agenda y obra); en la web, quien solo ve lo
  asignado no ve las tareas sin expediente (`id_tarea` en `permisos._EXPEDIENTE_DE`: sin expediente, 404). **Altas:**
  desde la pantalla, la pestaña Seguimiento, un paso («Convertir en tarea»: al terminarla, el paso queda hecho con la
  fecha y una nota; al reabrirla no se toca), un correo archivado, una nota del bloc y una anotación de clase «tarea» de
  la agenda («Pasar a tarea», que anula la anotación para que no salga dos veces). **Agenda:** fuente `_tareas`
  (módulo `obra`, clase «tarea»): cada tarea en su día previsto o, sin él, en su vencimiento; atrasada si vence sin
  hacer; «Marcar hecha» desde la vista de día; en el dietario, las terminadas ese día.
- **Tarea 2 · Tablero** («Encargos → Tareas»): una columna por estado, tarjetas con expediente, persona, día,
  vencimiento (vencidas en rojo), prioridad y horas; filtros por persona, expediente y «solo las mías»; botones en
  cada tarjeta y arrastrar y soltar del navegador (`static/tablero.js`: rellena y envía el mismo formulario que los
  botones, con el puesto); lista para imprimir. En «Hecha», las de los últimos 30 días (las demás se cuentan).
- **Tarea 3 · Plan de la semana** («Encargos → Plan de la semana», `tareas_semana.py`): fila por persona, columna por
  día, con las horas previstas frente a la capacidad del día = horas semanales × parte facturable ÷ 5, a cero en
  festivo o ausencia aprobada, menos las anotaciones con hora en que participa (sin hora de fin, una hora). Columna
  «sin día previsto», aviso de días sobrecargados y de quien no tiene nada; mover de día o de persona con un
  formulario por tarjeta. Quien solo ve lo asignado ve su fila.
- **Tarea 4 · Ausencias (M69, `ausencias.py`, `web/ausencias_web.py`).** `ausencias` rehecha con `estado` (aprobada,
  solicitada, rechazada; las de antes, aprobadas), quién la pidió y quién y cuándo la resolvió, con nota; motivo
  «teletrabajo»; `personas_equipo.dias_vacaciones`. Interruptor en Datos del estudio (metadato sincronizado
  `ausencias_visto_bueno`, solo socios). Encendido, lo que apunta o cambia quien no es socio queda solicitado; solo
  las aprobadas y que no son teletrabajo cuentan (`personas.QUE_RESTAN`, también en la planificación y en los avisos
  de la agenda). En la agenda, la solicitada con trazo discontinuo (clase «Ausencia solicitada», Q) y el teletrabajo
  aparte (W, sin contar como ausente). Gestión → **«Ausencias y vacaciones»**: pendientes (aprobar o rechazar, solo
  socios), las del año y el saldo; aviso en Inicio al socio y, resuelta, al solicitante (14 días).
- **Tarea 5 · Producción del mes (M70, `produccion.py`, `web/produccion_web.py`).** `produccion`: avance acumulado
  de cada hito del estudio (presupuesto aceptado, `depende_estudio`) al final de cada mes, en texto con el número
  exacto, una fila por hito y mes con id fijo (dos equipos no la duplican). Contabilidad → **«Producción del mes»**
  (módulo `honorarios`): avance anterior, propuesta (horas apuntadas hasta fin de mes repartidas por orden entre los
  hitos con horas ÷ horas del hito, tope 100 %; **nunca se guarda sola**: «Rellenar las casillas vacías con la
  propuesta» solo rellena el formulario) y lo producido; el avance no puede bajar. Informe por mes y por expediente:
  producido, facturado (705, como la rentabilidad), cobrado (con IVA), coste de las horas (coste hora de cada persona
  ese año, como la rentabilidad) y, acumulado al final del periodo, **obra en curso** y **facturado por adelantado**.
  No genera asientos; en el cierre del ejercicio sale la obra en curso al 31/12 como dato para la asesoría.
- **Tarea 6 · Subcontratos (M71, `subcontratos.py`, `web/subcontratos_web.py`).** `subcontratos` (proveedor,
  concepto, importe sin IVA, fecha, estado propuesto/contratado/terminado/anulado, forma de pago, nota, última hoja de
  pedido; no se borran) y `subcontrato_gastos` (cada factura del proveedor, a un subcontrato como mucho). En la pestaña
  «Presupuestos y facturación» del expediente: contratado, facturado (base de sus facturas, sin IVA), lo que queda,
  comparación con el «externalizado» del presupuesto aceptado y % sobre los honorarios. **Al apuntar un gasto con
  factura** (formulario o bandeja de recibidos) de un proveedor con un único subcontrato vivo en ese expediente, se
  liga solo y se dice; con varios, se recuerda ligarlo desde el expediente; si se pasa de lo contratado, aviso (no se
  impide). **Hoja de pedido**: plantilla nueva `pedido.docx` (`plantillas_ejemplo.crear_pedido`, huecos «pedido.*»;
  no sale en «Generar documento»: se hace desde cada subcontrato y exige además el módulo de documentos).
- **Tarea 7 · Lo que P12 dejó esperando, hoja del día y Claude.** Panel: bloque **«Producción frente a facturado»**
  (seis meses y obra en curso; exige `honorarios` y, por llevar dinero, `contabilidad`; en `BLOQUES_ECONOMICOS`) y
  bloque **«Tareas»** (abiertas y vencidas por persona; `obra`). Hoja del día: «Mis tareas del tablero» (las abiertas
  asignadas a quien la hace, también sin día). Entrada para Claude: herramienta **`proponer_tarea`** (acción «tarea»,
  módulo `obra`, para la persona de quien encendió la entrada; se confirma con `tareas.crear`). **M72** rehace
  `claude_propuestas` con la acción nueva y los mismos disparadores de M66. Ayuda «Pedirle cosas a Claude» con su
  fila.
- **Tarea 8 · Demo:** tareas en los cuatro estados (una de un paso de E26_001), plan de la semana, una ausencia
  solicitada y un teletrabajo, el avance de dos meses de E26_004 y un subcontrato de cálculo con una factura pagada
  (para no dejar nada pendiente de pago).
- **Comprobado a mano (criterio de aceptación):** producción de la demo, E26_004: hace dos meses, firma 100 %
  (5.186,00 €) + básico 40 % (2.593,00 €) = **7.779,00 €**; el mes pasado, básico +60 % (3.889,50 €) + ejecución 20 %
  (1.555,80 €) = **5.445,30 €**; trimestre **13.224,30 €**, todo obra en curso (nada facturado). Y con datos
  inventados: 2.000 + 2.600 + 1.530 = 6.130 € producidos, 4.000 € facturados, **2.130 € de obra en curso**.
- **Decidido al hacerlo (se cambia fácil):**
  - Las tareas las cambia cualquiera con el seguimiento en edición (dentro de lo que ve), no solo su persona.
  - Una tarea con horas apuntadas o que sale de un paso no se cambia de expediente.
  - El teletrabajo también pasa por el visto bueno si está encendido.
  - Al pasar una anotación a tarea, la anotación queda anulada.
  - En el plan de la semana cuentan las horas previstas de todas las tareas con día (también las hechas).
  - El cobrado del informe de producción va con IVA (es lo que entra en el banco); producido y facturado, sin IVA.
  - La factura de un proveedor se liga sola a su subcontrato si hay uno solo vivo en ese expediente.
  - El panel solo enseña la producción a quien tiene también contabilidad (como el resto del dinero del panel).
- **Pendiente de confirmar (valores puestos):** 22 días laborables de vacaciones de partida (la ficha de personal no
  tiene ese dato: va en Personas del estudio); que el teletrabajo necesite visto bueno; que el cobrado vaya con IVA;
  que la tarea que propone Claude sea siempre de quien encendió la entrada.
- **No verificado:** la hoja de pedido en PDF (necesita Word; el .docx está probado); arrastrar y soltar con un ratón
  de verdad (el panel del navegador de la aplicación no lo simula: se comprobó disparando los mismos eventos desde la
  consola, y los botones de la tarjeta sí se pulsaron); la tarea propuesta desde la aplicación de Claude de verdad
  (probada con Claude simulado, como el resto de P22); las tareas y ausencias en la copia de un colaborador con dos PC
  y Dropbox (cubierto por la prueba de compartimentos); la impresión de la lista de tareas.
- **Fuera de alcance (como decía la fase):** recursos compartidos, chat interno, pantalla de televisión, Gantt por
  tareas, control de presencia y evaluación del desempeño. Tampoco se tocó la parte 2 del móvil. Las ausencias siguen
  sin viajar a los equipos con acceso limitado (llevan el motivo), así que un colaborador no puede pedirlas desde su
  equipo.
- Pruebas nuevas: `test_tareas.py` (22), `test_ausencias.py` (6), `test_produccion.py` (8), `test_subcontratos.py` (6)
  y lo añadido a `test_claude_bandeja`, `test_web` (pantallas nuevas en `test_todas_las_pantallas`) y `test_permisos`.
  Suite completa: **1328 en verde** (1285 al empezar). `test_periodos_de_acceso` falló una vez en una ejecución
  completa a mitad de fase y pasó tres veces seguidas sola: es la inestable conocida desde P17 (mismo milisegundo).
  Comprobado en el navegador con una demo aislada (`.claude/pruebas/demo_p18.py`, puerto 8773, `equipo.json` propio):
  tablero (botones y arrastre), ficha de la tarea, pestaña Seguimiento, plan de la semana (mover de día y de
  persona), interruptor y «Ausencias y vacaciones», producción del mes, bloque de subcontratos, panel y agenda.

## P19: comercial, currículum de proyectos y relación con el cliente (24/11/2026, rama `p19-comercial`, esquema M73–M76)

Rama desde `p18-tareas` (`5af7186`), sin subir ni fusionar. Siguiente migración libre: **M77**. Un commit por tarea
(oportunidades; tesorería y panel; posibles clientes; currículum; comunicaciones; informe para el cliente; facturas
por correo; preguntar a los datos; demo y cierre).

- **Ronda de definición (David, 24/11/2026: «sí a todo»):** (1) etapas contacto, visita, presupuesto enviado y en
  negociación, calculadas y fijables a mano; (2) posibles clientes sin expediente, en Clientes; (3) currículum: sin
  ejemplo real todavía → formato de partida (ficha por proyecto con fotos o listado en tabla), a ajustar cuando David
  deje el suyo en `datos_prueba\curriculum\`; (4) el informe para el cliente lleva lo económico solo si se marca
  (apagado de partida) y nunca horas, costes ni márgenes; (5) a Claude solo le llega la pregunta, **sin «Explicar el
  resultado»**; (6) «Preguntar a los datos» es **solo una pantalla propia**: la entrada para Claude de P22 no gana
  herramientas; (7) la exportación del currículum para la web, para después.
- **Lo que había cambiado desde el plan (19/11, M61):** el esquema iba por M72 (P18); P12 tenía ya «Estadísticas
  comerciales» y esperaba el bloque de oportunidades; P22 había abierto una entrada para Claude que se cruzaba con la
  tarea 7; P14 había traído la marca «es administración» del cliente, que usa el currículum.
- **Tarea 1 · Oportunidades (M73, `oportunidades.py`, `web/oportunidades_web.py`).** Lo comercial de un expediente
  en presupuesto va en una **tabla aparte** (`oportunidades`, una fila por expediente con id fijo, módulo
  `honorarios`), **no en columnas de `expedientes`** como decía el plan: así no llega a quien solo tiene el módulo de
  expedientes (un colaborador). Probabilidad (vacía = la de partida), decisión prevista, etapa fijada y motivo de
  pérdida (`motivos_perdida`: precio, plazo, otro estudio, no se hace la obra, sin respuesta, otro; editable en Datos
  del estudio). **Etapa calculada:** enviado si hay un presupuesto vivo enviado; en negociación si después del envío
  hay una nota del bloc o una reunión, llamada o visita de la agenda ya pasada; si no, visita si tiene fecha de
  visita; si no, contacto. **Probabilidad de partida:** la aceptación del último presupuesto decidido de cada
  expediente (la de «Estadísticas comerciales») de esa procedencia y ese tipo con cinco casos o más; si no, la general
  del estudio; sin ninguno, 50 %. **Importe:** la base sin IVA del último presupuesto vivo; ponderado redondeado al
  céntimo en cada oportunidad. **Próxima acción:** la siguiente anotación pendiente de la agenda del expediente (con lo
  que ve quien mira); avisos sin próxima acción y con más de 30 días sin contacto (el último de: alta, visita, envío,
  notas y reuniones, llamadas o visitas pasadas). Pantalla Gestión → **«Oportunidades»** (tablero por etapas con total,
  ponderado y ponderado por mes de decisión; una fecha pasada cuenta en el mes actual), bloque «Oportunidad» en la
  pestaña de presupuestos del expediente (o «Motivo de pérdida» si está rechazado); el motivo se pide al rechazar el
  presupuesto (si con eso el expediente queda rechazado); **«Informe de pérdidas»** por motivo, procedencia y tipo.
- **Tesorería y panel (lo que esperaban P11 y P12).** En la previsión de tesorería, apartado aparte **«Probable
  (oportunidades)»**: el ponderado con IVA repartido por las fases del presupuesto en la fecha que tendría cada hito si
  se aceptara el día de la decisión prevista (o hoy); los de obra, sin fecha. **Nunca entra en el saldo previsto**
  (prueba). Solo con el módulo de honorarios. Panel del estudio: bloque **«Oportunidades»** (por etapa, ponderado y mes
  de decisión; sin cifras en el modo pantalla), que cuenta lo mismo que la pantalla (prueba). `panel.datos` recibe el
  usuario para leer su agenda.
- **Tarea 2 · Posibles clientes y acciones comerciales (`clientes_comercial.py`).** `terceros.posible_cliente`
  (M73): se marca al dar de alta un contacto sin expediente; sale en «Posibles clientes» y en el buscador de clientes;
  con su primer expediente pasa a cliente por la regla de siempre. Estado comercial calculado: posible, cliente (con un
  encargo en curso ese año, la regla de «activos» de P7) o antiguo. **Acción comercial** = llamada, reunión o visita de
  la agenda ligada al cliente: en su ficha, las hechas y la próxima, con «Anotar una acción» (la anotación nueva trae
  el cliente; el buscador de la anotación enseña ya su nombre, también al abrir una existente).
- **Tarea 3 · Currículum de proyectos (M74, `curriculum.py`, `web/curriculum_web.py`).** `curriculum_proyectos` (una
  fila por expediente, id fijo, módulo `expedientes`): incluir, título público, descripción, año, municipio, provincia,
  uso, superficie, PEM, trabajo del estudio y premios; **un dato vacío es el de la ficha** (año del final, del encargo
  o del alta; emplazamiento; uso; superficie construida; PEM; el tipo de encargo sin su nota entre paréntesis), así que
  corregir la ficha cambia el currículum. Nunca la dirección. `curriculum_fotos`: hasta seis, de la carpeta de fotos o
  del diario de obra, con su orden (ruta relativa a la carpeta del expediente; un equipo sin esas fotos conserva las
  elegidas). **Nombre del cliente:** el suyo si es persona jurídica o administración, o si tiene el consentimiento de
  imágenes o de publicación (clase nueva **«publicación»**: M74 rehace `consentimientos`); si no, «Promotor privado».
  Pantalla Gestión → **«Currículum de proyectos»**: filtros (categoría, uso, años, superficie, PEM, provincia, tipo de
  cliente), orden, selección con su orden y **selecciones guardadas** (`curriculum_selecciones`, `mod:expedientes`:
  solo las reciben los socios). Genera Word (y PDF con Word) con la plantilla nueva `curriculum.docx` en
  `<exportaciones>\Curriculum\`, con las fotos reducidas a 1.600 px.
- **Tarea 4 · Comunicaciones (M75, `comunicaciones.py`).** **Lista para boletines** (Protección de datos, **solo
  socios**): CSV con nombre, correo y clase de contacto de quienes tienen el consentimiento de comunicaciones y correo y
  no están de baja ni anonimizados, con aviso de que sale sin cifrar; una celda que empezaría por «=», «+», «-» o «@»
  lleva un apóstrofo delante. **Petición de consentimiento:** al dar de alta un contacto o desde su ficha, borrador en
  Outlook (nunca se envía) con una plantilla editable que lleva la cláusula informativa; `peticiones_consentimiento`
  la anota solo si el borrador se ha creado. Queda pendiente hasta que se anota un consentimiento de lo pedido con
  fecha igual o posterior, o hasta que se cierra a mano; recordatorio (otro borrador) a partir de los 15 días. El
  registro de actividades de tratamiento dice que en «Preguntar a los datos» a Anthropic solo le llega la pregunta.
- **Tarea 5 · Informe de estado para el cliente (`informe_cliente.py`).** Desde Documentos del expediente: la fase,
  los pasos hechos y los tres siguientes, plazos y trámites (sin sus notas), próximas fechas de 60 días (entrega
  prevista, reuniones y visitas de la agenda visibles para todo el estudio, próxima visita de obra), entregas y, solo
  marcando la casilla, las facturas emitidas con lo pendiente. Cada apartado exige su módulo; antes de generarlo se ve
  todo con su casilla. La plantilla nueva `estado_encargo.docx` **no recibe** presupuestos, horas ni notas (si alguien
  añade un hueco de esos, sale en blanco). Va a la subcarpeta **«Para el cliente»** del expediente y, si se marca, a
  un borrador de Outlook con el PDF (o el Word) adjunto. Una prueba busca en el Word las notas internas, las horas y
  los importes de los presupuestos de E26_001.
- **Tarea 6 · Facturas de proveedores por correo.** Ya lo hacía P8 (propone el expediente por el código del asunto
  si el remitente es conocido; el PDF archivado pasa a la bandeja con «Llevar a recibidos»). Solo se añade, en la
  bandeja de recibidos, el texto para pedírselo a los proveedores.
- **Tarea 7 · Preguntar a los datos (M76, `preguntas.py`, Paneles → «Preguntar a los datos»).** A Claude (con la
  configuración, el aviso y el tope de gasto del lector, `lector_claude.redactar`) solo le llega la pregunta y la
  descripción de las vistas que puede usar quien pregunta: nombres y columnas, **sin filas** (prueba). Siete vistas
  temporales (se crean en la conexión al usarlas, no en una migración): expedientes (`expedientes`), presupuestos
  (`honorarios`), facturas emitidas, cobros y gastos (`contabilidad`), horas (`horas`) y tareas (`obra`); importes en
  céntimos (`*_cent`), que la pantalla y el Excel enseñan en euros con `Decimal`. **La consulta se comprueba** (una sola
  sentencia SELECT o WITH, sin comentarios, sin RECURSIVE, sin llamar «vista_…» a una subconsulta) **y se ejecuta con
  `PRAGMA query_only` y un autorizador de SQLite** que solo deja leer las vistas permitidas (y, dentro de cada vista,
  solo las columnas que esa vista lee), solo funciones de una lista cerrada, con un tope de trabajo y 500 filas; si no
  pasa, se dice y no se ejecuta. La conexión la usa un solo hilo (waitress, `threads=1`), así que el autorizador y la
  solo lectura duran solo esa consulta. Cada pregunta queda en `preguntas_datos` (pregunta, consulta, explicación, si
  se ejecutó o por qué no y cuántas filas; nunca las filas). Ver un resultado o sacarlo a Excel vuelve a ejecutar aquí
  la consulta guardada, sin Claude. Quien solo ve lo asignado no entra (403).
- **Tarea 8 · Demo:** oportunidades en las cuatro etapas (E26_011 contacto, E26_006 con visita, E26_003, E26_005 y
  E26_012 enviadas, E26_007 en negociación; E26_007 al 60 % y E26_012 al 35 %; una llamada pendiente en E26_005),
  motivo de pérdida de E26_009, un posible cliente con una llamada, tres proyectos en el currículum (E26_001 con el
  nombre de su clienta, que consiente, y tres fotos si hay carpeta de expedientes; E26_004 y E26_008 como «Promotor
  privado»), consentimientos de María López, una petición sin respuesta de hace tres semanas y, con carpeta de
  expedientes, un informe de estado ya generado.
- **Comprobado a mano (criterio de aceptación):** ponderado de la demo = 540,00 × 80 % + 4.190,00 × 80 % + 14.380,00 ×
  80 % + 4.110,00 × 60 % + 3.010,00 × 80 % + 1.090,00 × 35 % = 432,00 + 3.352,00 + 11.504,00 + 2.466,00 + 2.408,00 +
  381,50 = **20.543,50 €** (80 % = 4 aceptados de 5 decididos en la demo), y no entra en la previsión de tesorería.
- **Decidido al hacerlo (se cambia fácil):**
  - Lo comercial en tabla aparte y no en columnas de expedientes (ver tarea 1).
  - Sacar la lista para boletines, solo socios.
  - El motivo de pérdida se pide al rechazar, pero no es obligatorio (sale «Sin indicar» en el informe).
  - La próxima acción es solo una anotación de la agenda (no una tarea del tablero ni la fecha de visita).
  - Las selecciones guardadas del currículum no llegan a los equipos de quien no es socio.
  - El informe para el cliente no se anota en «Documentos» (esa lista es de la raíz de la carpeta del expediente):
    se ve en su propia pantalla, en «Informes ya hechos».
  - «Preguntar a los datos» enseña como mucho 500 filas.
- **Pendiente de confirmar (valores puestos):** cinco casos para usar la tasa propia de la procedencia y el tipo; 50 %
  sin historia; 30 días sin contacto; 15 días para el recordatorio de la petición; lista para boletines solo de socios.
  Además, **un consentimiento de comunicaciones no se puede retirar** (hoy solo anonimizando a la persona): quien lo
  retire seguiría en la lista para boletines (en «Ideas para después» de la fase).
- **No verificado:** el PDF del currículum y del informe para el cliente (necesitan Word; los .docx están probados y
  se vieron generados en la demo); los borradores de Outlook de la petición de consentimiento, su recordatorio y el
  correo del informe (probados con un Outlook simulado); **«Preguntar a los datos» con Claude de verdad** (probado con
  Claude simulado: falta ver qué consultas escribe de verdad y cuánto cuesta cada pregunta); el CSV de boletines
  abierto en Excel y cargado en un programa de envío; el currículum con el modelo real del estudio. Pasos:
  `docs/pruebas/comercial_cliente.md` y bloque 13 de la hoja de pruebas.
- **Fuera de alcance (como decía la fase):** emitir facturas, FACe por servicio web, gestor de correo, portales en
  línea, conexión con el banco, con servicios de boletines o con la web, clasificar con IA, varios idiomas, campañas,
  encuestas y redes sociales. No se ha rehecho el instalador ni subido la versión.

## Repaso del código de P14–P22 (24/11/2026, rama `repaso-codigo`, esquema M77)

Lo pidió David tras fusionar todo en `main` (f43b5d0): nadie había leído junto el código de P14, P15, P18, P19, P22 y
los ajustes del 23/11. Informe completo, con cada hallazgo y los dos inventarios: `docs/repaso_codigo_2026-11.md`.
David contestó «Empieza con todo» a las propuestas (todas menos V8 y F8, que el informe desaconsejaba).

- **Nóminas (lo que pidió David).** Al elegir convenio y nivel, la ficha de personal enseña lo que paga el convenio
  ese año con esa jornada (`nominas_calculo.salario_convenio`, con las mismas piezas que la nómina del mes). La casilla
  pasa a «Salario bruto anual pactado»: vacía, el del convenio (en gris dentro); mayor, la diferencia entra en la
  nómina como «Mejora voluntaria sobre convenio» repartida en doce meses; menor, no se guarda. **Decidido con David:**
  el pactado es el total fijo del año y el complemento fijo cuenta dentro; si un año la tabla sube por encima del
  pactado, se paga el convenio y la nómina avisa. Antes el salario anual se guardaba y no lo usaba nada. Categoría y
  grupo de cotización van por desplegable y salen del nivel (M77: `convenio_tablas.grupo_cotizacion` y `categorias`;
  los grupos de partida son una **propuesta a revisar**, sin proponer en Valladolid porque sus niveles solo dicen
  «Nivel 0…»). La ficha enseña los niveles de la tabla de este año (antes, de la más reciente). Sin JavaScript en
  línea (`static/personal_ficha.js`); sin él, el servidor rellena lo mismo al guardar. Vale para cualquier convenio de
  las tablas: el de oficinas (Salamanca o Valladolid) sigue sin decidir.
- **Fallos arreglados, cada uno con su prueba.** Coste hora de una persona buscado con el último año de cualquiera
  (I1); producción que podía dejar un mes negativo (M1) y guardar a medias (M3); el enlace factura–subcontrato con id
  al azar que chocaba al sincronizar (M2); dos tareas de un mismo correo o nota y pasar un correo a tarea sin ver los
  correos (m2, m3); los currículum generados, visibles para quien solo ve sus expedientes (m4); las rectificativas en
  el aviso de «no obligado al 130» (m5); y las dos pruebas que fallaban de vez en cuando, que eran de la prueba (el PDF
  lleva la hora al segundo; dos lecturas del reloj en la misma milésima). «Usar el coste de sus nóminas» copia antes
  el año entero de costes, como la pantalla.
- **Ventanas: pestañas de una entrada del menú** (`web.PESTANAS`). Agenda (Calendario · Hoja del día); Comercial
  (Oportunidades · Aceptación de presupuestos, antes «Estadísticas comerciales» en Paneles · Pérdidas); Desde el móvil
  (Cómo se hace · Horas · Visitas de obra); Control de encargos (Encargos en curso · Plazos y trámites); Tareas
  (Tablero · Plan de la semana); Cobros, pagos y tesorería (cuatro); Libros para el asesor (dos); en Configuración,
  Este equipo, copias y sincronización (tres), Usuarios y permisos · Actividad, Personal · Tablas de nóminas. La
  Planificación pasa a Encargos. Datos del estudio, en cuatro apartados. La lista de Presupuestos deja de repetir la
  aceptación por procedencia y tipo (enlaza a Comercial; fuera `presupuestos.estadisticas`, que la calculaba en coma
  flotante). El menú baja de 75 entradas a 61; ninguna pantalla ni ruta desaparece y cada una conserva su módulo.
- **Funciones unidas.** `formato` (trece copias del formato de importes, cuatro resultados distintos y dos con
  `float`), `numeros`, `fechas` (nueve validaciones de fecha con cinco mensajes; ahora «Falta la fecha» o «Fecha no
  válida (AAAA-MM-DD)»), `personas.CostesHora`, `usuarios.persona_id_de`, `usuarios.expedientes_abiertos`,
  `usuarios.solo_asignados`, `web/permisos.exigir` y lo común de los Excel (`excel.libro_nuevo`, `hoja`, `euros`). La
  entrada para Claude puede importar `formato` (solo escribe importes). **No se ha unido** el camino de Word y PDF
  (F8): no se puede probar sin Word.
- **Duda que queda para la asesoría (d1):** los gastos de difícil justificación de cada socio se calculan sobre el
  rendimiento de la comunidad por su participación, no sobre lo que le queda tras sus gastos imputados. Cambia el
  reparto entre socios, no la suma. No se ha tocado.
- **No verificado:** nada con los datos reales de David (ni las migraciones ni las fichas de personal que existan);
  el arrastre del ratón y los PDF de Word, como antes; M2 con dos equipos de verdad. Las pantallas cambiadas se han
  mirado en el navegador con una demo aislada (`.claude/pruebas/demo_repaso.py`, puerto 8775). No se ha rehecho el
  instalador ni subido la versión.

## Expedir las facturas desde CerenGEST: decisión y fase P23 (25/11/2026, pendiente de hacer)

- **Decisión de David (25/11/2026):** CerenGEST va a expedir las facturas, «al menos 2026 y 2027». No hay por qué
  cumplir VERI\*FACTU, pero se acerca al estándar en lo posible. Cambia la regla fija de que el programa no emite;
  el cambio se escribe en `CLAUDE.md`, en las convenciones y en la ayuda al empezar la fase, no antes.
- **Por qué ahora:** el Real Decreto-ley 43/2026 (BOE del 25/11/2026) lleva la obligación de VERI\*FACTU a la fecha
  de la factura electrónica obligatoria (`docs/consultas/rdl_43_2026.md`). Está pendiente de convalidación.
- **Numeración:** una sola serie correlativa por año para todo el estudio (F27_001…), como expedientes y proformas.
  David descarta la serie por equipo, que solo era una exigencia de VERI\*FACTU. Con unas 65 facturas al año, el
  riesgo de que dos equipos sin conexión cojan el mismo número se cubre sincronizando antes de numerar, avisando de
  cuánto hace que no llega nada del otro equipo y detectando el repetido al sincronizar. Una factura expedida no se
  renumera: se anula la segunda y se expide de nuevo.
- **Qué se conserva del estándar:** la huella encadenada (ya hecha en el prototipo de P21) y que nada expedido se
  pueda alterar. **Qué no:** el envío a la AEAT, el código QR y la declaración responsable.
- **Sigue igual:** Claude (P22) puede proponer una proforma, nunca expedir. La lista `PROHIBIDOS` de la extensión no
  se toca mientras exista.
- **Pendiente con la asesoría:** el artículo 29.2.j de la Ley General Tributaria ya exige integridad e
  inalterabilidad desde 2021; qué sanciones se aplican antes de la fecha de VERI\*FACTU no se ha podido contrastar.
  Y si en 2026 se ha expedido algo en la aplicación de la AEAT, desde cuándo se puede dejar.
- El alcance, las reglas y la ronda de definición están en `docs/plan/P23_emision_facturas.md`.

## P23: expedir las facturas desde CerenGEST (25/11/2026, rama `p23-emision`, esquema M78)

Rama desde `main` (`ef642cb`), sin subir ni fusionar. Siguiente migración libre: **M79**. La regla «CerenGEST no
emite facturas» cambia en `CLAUDE.md`, las convenciones, la ayuda y el plan, con lo que sigue prohibido: enviar nada
a la AEAT, el QR y la leyenda VERI\*FACTU, firmar, que expida el programa solo, una tarea o Claude, tocar lo expedido
y reutilizar un número.

- **Respuestas de David en la ronda de definición:**
  1. En 2026 no se ha expedido nada en la aplicación de la AEAT. **Un socio fija la serie y el número de la primera
     factura del programa** (puede ser en 2026, detrás de la última apuntada a mano); no se cambia cuando ya hay una.
  2. Expiden **solo los socios en la comunidad**; en las demás entidades, quien autorice el titular (módulo nuevo
     `facturacion`, «Expedir facturas», que exige además contabilidad).
  3. y 4. Series F y R por año, reservadas al programa desde ese número; PDF desde plantilla Word y borrador de correo.
  5. **Rectificativas de las dos formas** (por diferencias y por sustitución, art. 15.5 del reglamento de
     facturación); se elige en cada una. La contabilidad apunta siempre la diferencia.
  6. Anular solo si no se ha entregado y su trimestre no está presentado (lo primero, criterio propio: la AEAT no
     distingue; a confirmar con la asesoría).
  7., 8. y 10. Extensión apagada con interruptor; la factura lleva la fecha del cobro anticipado, con aviso;
     sincronizar antes y después y avisar a partir de 3 días sin noticias de otro equipo («probemos con esto»).
  9. **La huella, el estándar oficial de la AEAT tal cual, sin inventar nada.**
- **Comprobado en la fuente** (BOE y sede de la AEAT, 25/11/2026; `docs/verifactu/opciones.md`): el reglamento de
  facturación solo conoce la rectificativa; la anulación es un registro del reglamento de los programas; las dos
  formas de rectificar valen; los dos tipos de programa que habrá que elegir son VERI\*FACTU (con envío) y «no
  verificable» (firma, registro de eventos, QR); **la nota de la AEAT del 25/11/2026 da el 6/10/2028** como nueva
  fecha. Lo que hace P23 no es ninguno de los dos tipos: vale antes de esa fecha (pendiente de la asesoría).
- **Lo hecho:**
  - **M78:** `facturas_expedidas` (la foto completa de lo expedido), `registros_facturacion` (la cadena: altas y
    anulaciones en el formato oficial, con su huella), `facturas_documentos` (original y copias, con SHA-256),
    `facturas_entregas` y `facturacion_ajustes`. Disparadores que no dejan cambiar ni borrar; sin índices únicos
    (dos equipos pueden dar el mismo número y se conservan las dos). Aviso nuevo de la sincronización
    («inalterable»): un cambio o borrado de lo expedido que llega de otro equipo se ignora con aviso, sin detener su
    diario (`sincronizacion.TABLAS_INALTERABLES`).
  - **`registros_aeat/`**: el registro y la huella del prototipo de P21, pasados al programa y ampliados con
    rectificativas (I y S, facturas rectificadas, importe rectificado), exentas (E1) y fecha de la operación; cada
    registro se comprueba contra el esquema oficial. El QR y el envío siguen en `cerengest/verifactu`, fuera del
    programa y del instalador.
  - **`expedicion.py`**: inicio, números reservados (no se apuntan a mano, ni en «Factura emitida» ni al anotar la
    factura de una proforma), expedir en una transacción (apunte de siempre, proforma e hito facturados, anticipo
    aplicado, registro encadenado), rectificar de las dos formas (o solo datos, por sustitución con base 0), anular
    (registro de anulación y apunte deshecho; el número no vuelve) y el último número de cada serie en el archivo del
    equipo (`equipo.json`, sección `facturas_expedidas`): **una base restaurada que va por detrás no expide** hasta
    sincronizar o que un socio lo dé por resuelto. El apunte de una expedida no se deshace a mano.
  - **`facturas_expedidas.py`**: ficha, comprobar la cadena (huella recalculada desde el XML, enlaces, que la factura
    guardada diga lo mismo que su registro), números repetidos, ramas de la cadena y libro registro en Excel.
  - **`factura_documento.py`** y plantilla `factura.docx` (en `plantillas_ejemplo`): «Total factura» y «Total a
    pagar» por separado, sin QR; el primero es el original y los demás, copias marcadas; borrador de correo con el
    original adjunto, que anota la entrega.
  - **Pantallas:** Facturas emitidas («Expedir», «Rectificar» y las expedidas enlazadas) y pestaña nueva **«Registro
    de facturación»**; la confirmación enseña la última expedida y cuánto hace que no llega nada de cada equipo.
    Aviso en Inicio. Facturae **como original** de una expedida (sin PDF de la AEAT ni QR; huella en el texto
    adicional). La extensión de Chrome deja de recibir datos tras la primera factura del programa, con interruptor;
    `PROHIBIDOS` no se ha tocado. Claude no tiene ninguna herramienta nueva ni llega a nada de esto (prueba).
  - **Demo:** `demo.completar_demo_p23` (aparte de `crear_demo`, cuya numeración usan muchas pruebas): la llaman el
    lanzador, la demo aislada del navegador y la prueba de todas las pantallas.
- **Decidido al hacerlo (se cambia fácil):** las rectificativas abonan base (el IVA y la retención, en proporción), no
  suben importes; por sustitución, solo con un tipo de IVA; a clientes de fuera de España no se expide todavía (otra
  serie, en la aplicación de la AEAT); con IVA 0 el registro dice exenta (E1, art. 20). El número de instalación del
  registro es el del equipo en la sincronización (o uno propio si no sincroniza).
- **No verificado:** nada con datos reales ni con dos equipos de verdad; el `.eml` abierto en el Outlook de David; la
  maqueta del PDF con la plantilla propia del estudio. Sí se ha visto en el navegador, con una demo aislada (puerto
  8776), expedir con el PDF de Word, la ficha, el Registro de facturación y la comprobación de la cadena.
- **Pendiente con la asesoría:** ver `docs/verifactu/opciones.md` («Para la asesoría»).
- Pruebas: `test_expedicion.py`, `test_expedicion_equipos.py` y `test_expedicion_web.py`.

## Fases P24, P25 y P26 (25/11/2026, pendientes de hacer)

- Salen de las observaciones de David al probar la versión 2026.11.3, recogidas en
  `docs/plan/observaciones_david_2026-11.md`.
- **P24:** entrada y entidades en un recorrido lineal, invitaciones (un socio se une sin la clave de recuperación),
  quitar y eliminar entidades, módulos por entidad y bancos como módulo propio.
- **P25:** entidades sin actividad y grupos sin NIF, vínculos de una persona con varias entidades, proyectos e
  inversiones. La UTE, como idea.
- **P26:** nóminas por cantidades con los precios del convenio, ausencias en un solo sitio, tablas del convenio cada
  año, un precio por tipo en la calculadora y el aviso del lector con Claude.
- **Orden:** P26, P24 y P25, una detrás de otra desde `main`.
- **Sin decidir:** cómo proteger las claves más allá del almacén de Windows (P24, pregunta 7). Los equipos de
  respaldo de CEREN no tienen chip TPM.
- **Decidido de paso:** el escritorio sigue en Python y la aplicación del móvil irá en JavaScript sin librerías; lo
  común (formato del diario y cifrado) se comparte como especificación y casos de prueba, no como código.

## P26: personal por cantidades y arreglos (25/11/2026, rama `p26-personal`, esquema M79)

Rama desde `main` (`8d64abf`), sin subir ni fusionar. Siguiente migración libre: **M80**. Origen: apartados 5 a 9 de
`docs/plan/observaciones_david_2026-11.md`. David contestó «Sí a todo, empieza» a las ocho preguntas de la ronda (las
seis del plan, más: dietas solo la comida y el hotel con su factura; días de teletrabajo propuestos desde las ausencias).

- **Precios del convenio por año (M79, `convenio_precios`, `nominas_precios.py`).** Hora extra normal y por fuerza mayor
  (para todo el convenio o por nivel, como en construcción), o su recargo sobre la hora ordinaria; euros por
  kilómetro; media dieta y dieta completa, en España y en el extranjero; teletrabajo por día y máximo al mes. Una fila
  por dato con su fuente (boletín y página) y su estado; uno nuevo nace «a revisar» y sin fuente no se guarda. Se
  cargan de `nominas_tablas.json` (clave `precios` de cada convenio, sin pisar lo de la base), se copian con «Copiar la
  tabla» de un año a otro y se escriben en Tablas de nóminas. El convenio guarda también la jornada anual (antes no se
  podía cambiar en pantalla). **CerenGEST no trae aún ningún precio real:** el primero se pasa con `convenios/LEEME.md`.
- **Límites del año:** kilometraje exento (0,26 €/km) y dietas en el extranjero (48,08 y 91,35 €), con su fuente
  (Reglamento del IRPF, art. 9, y LGSS, art. 147). Las de España ya estaban.
- **Datos del mes por cantidades (`nominas_cantidades.py`).** Horas extra (normales, fuerza mayor y compensadas con
  descanso), kilómetros, días de cada clase de dieta y días de teletrabajo; complemento y atrasos siguen en euros. Cada
  importe enseña su cuenta («6 h × 21,35 €; salario del convenio 21.163,31 € ÷ 1.735 h al año = 12,20 € + 75 %»).
  - Hora extra sin precio en el convenio: hora ordinaria (el salario pactado, o el del convenio con el complemento
    fijo, entre la jornada anual a su jornada) más el recargo; sin recargo, la ordinaria con aviso. Un precio del
    convenio por debajo de la ordinaria se sube a ella con aviso. Sin jornada anual, se pide.
  - Compensadas: se anotan y avisan; no se pagan ni cuentan. Tope de 80 horas normales al año con las nóminas
    apuntadas; las de antes de P26 (en euros) se avisan como «no se sabe cuántas horas eran». Horas extra a tiempo
    parcial: aviso (son complementarias).
  - **Propuesta desde el registro de jornada** por mes: horas fichadas menos las horas semanales ÷ 5 por día laborable
    en alta, sin festivos ni ausencias que restan. Es un enlace «Usar estas horas como horas extra»; el socio decide.
  - Kilometraje con el precio del convenio o, si no lo fija, el del estudio (Datos del estudio → Listas y textos,
    metadato sincronizado `km_estudio_cent`; no es el €/km que se cobra en la calculadora). Dietas con el importe del
    convenio de cada clase; sin importe, se para y lo pide.
  - **Lo exento y lo que tributa:** lo que pasa del límite del año va en una línea aparte, clase «sujeto»: cotiza en la
    base de contingencias comunes y tributa, pero no se prevé como sueldo de cada mes en la retención; en el recibo
    sigue entre las percepciones no salariales y en el fichero CRA va con el mismo concepto (0045 o 0050) marcado «I».
  - Teletrabajo: días × importe por día con el máximo del mes; si el convenio solo fija el máximo, se paga ese con
    aviso; sin importe, aviso y nada.
  - **Importe a mano** por concepto (horas extra, fuerza mayor, kilometraje, dietas, teletrabajo): sustituye al
    calculado, pide motivo y el motivo queda en la línea y en las entradas guardadas con la nómina.
  - **Las nóminas ya apuntadas no cambian**: guardan su cálculo entero (recibo y CRA iguales). Las entradas nuevas
    tienen otros nombres (`horas_extra_h`, `km`, `dietas_media`…), así que las viejas en euros no se confunden.
- **Ausencias en un solo sitio.** Gestión → Ausencias y vacaciones recibe apuntar o pedir (la misma ruta que la agenda:
  cada uno las suyas, los socios las de cualquiera), quitar (las propias o, un socio, cualquiera), los días de
  vacaciones de cada persona (ruta nueva `agenda_ausencias_vacaciones`, solo socios) y el filtro por persona. Personas
  del estudio pierde el formulario, la lista y los días (fuera sus tres rutas) y deja «Ausencias de esta persona». La
  ficha de Personal enseña el saldo. La agenda (vista de día) conserva su formulario rápido.
- **Tablas del convenio cada año:** tarea nueva «Tablas y precios del convenio» en Tareas del año; carpeta
  `convenios/` del proyecto (sus PDF no van al historial) y pasos para la sesión de Claude en `convenios/LEEME.md`
  (rama propia, página de cada dato, «a revisar», nada vigente, no inventar, sin conexión a nada de fuera).
- **Calculadora:** los tipos de precio cerrado sin unidades enseñan un solo precio; con unidades, la casilla va junto
  al precio fijo rotulada con ellas («+ € por cada una (viviendas + locales)»), nunca con el código. Sin la casilla, se
  conserva el importe por unidad que hubiera.
- **Lector con Claude:** sin Claude Code, el mensaje da las tres salidas (instalarlo aparte con la orden de la
  documentación oficial e iniciar sesión una vez, escribir la ruta, o la API); Este equipo dice cuál se usará y de
  dónde sale (`buscar_claude`). No se busca el de la aplicación de escritorio. **Visto al probar:** en el equipo de
  David ya existe `C:\Users\david\.local\bin\claude.exe` (la instalación aparte), que la pantalla encuentra.
- **Demo:** `demo.completar_demo_p26` (aparte de `crear_demo`, como la de P23): la delineante, empleada con oficinas de
  Salamanca (ADM, 38 h), y precios inventados para 2026, con la fuente «Inventado para la demostración». La llaman el
  lanzador, la demo aislada (`cerengest-p26`, puerto 8777) y la prueba de todas las pantallas.
- **Criterio de aceptación:** su nómina de marzo de 2026 con 6 h extra, 120 km y 2 medias dietas sale igual que la
  cuenta a mano, cotización incluida (`test_nomina_de_la_demo_igual_que_a_mano`, con la cuenta en el texto).
- **No verificado:** nada con los datos reales de David; los precios reales de ningún convenio (no hay ninguno
  cargado); el fichero CRA con la parte que tributa en SILTRA; el recibo en PDF (Word). Las pantallas cambiadas se han
  mirado en el navegador con la demo aislada.
- Pruebas: `test_nominas_precios.py`, `test_nominas_cantidades.py`, y cambios en `test_nominas_calculo`,
  `test_ausencias`, `test_personas`, `test_limites`, `test_lector_claude` y `test_web`.

## P24: entrada, entidades y módulos por entidad (25/11/2026, rama `p24-entrada`, esquema M80–M82)

Respuestas de David a la ronda de definición: en el archivo de la fase. Lo hecho:

- **Entrar sin lista de nombres.** Usuario y contraseña escritos (`quien.html`, modos «entrar», «primera» y
  «olvido»). Quien no tiene contraseña la elige al entrar, **solo en su propio equipo**
  (`usuarios.puede_poner_la_primera`: es el usuario de la sincronización de este equipo, o nadie tiene contraseña
  aún); así nadie le pone la contraseña a otro en el PC de un tercero. Con la clave de recuperación
  (`entidad.es_su_recuperacion`, por la huella) se pone una nueva a cualquier usuario, sin entrar como él. Las
  sesiones recordadas de usuarios sin contraseña dejan de valer. Solo la demo entra sola con su único usuario sin
  contraseña; las pruebas, con `ENTRADA_DIRECTA` (fixture `entrar`) o `cambiar_a`. «Entrar en otra entidad» y
  «Cambiar de entidad» olvidan el usuario.
- **Nadie conoce la contraseña de otro.** El alta de usuario ya no lleva contraseña; un socio solo quita la de otro
  (la pondrá él desde su equipo) o le pone una con la clave de recuperación.
- **Módulos por entidad (M80, `entidad_modulos`, compartimento admin y paquete limitado).** Sin fila, activo. Un solo
  filtro: `usuarios.permisos` devuelve los efectivos (0 en lo inactivo) y de ahí lo heredan menú, Inicio, agenda,
  paneles, buscador, Claude y preguntas; `web.permisos.existe` da 404 a las rutas de un módulo inactivo (antes de
  mirar los permisos) y esconde su ayuda. La sincronización usa los guardados (`efectivos=False`): esconder un módulo
  no cambia ninguna clave. Dependencias (`modulos.DEPENDE`): facturación → contabilidad y clientes; impuestos y
  personal → contabilidad; horas, obra, documentos y presupuestos → expedientes; expedientes → clientes. Listas de
  partida (`modulos.CLASES`): estudio (todo); persona con actividad (facturación, contabilidad, impuestos, bancos,
  economía, recibidas, agenda, presupuestos con expedientes y clientes, Claude y paneles); solo economía personal
  (economía, bancos, recibidas, agenda, Claude y paneles). Configuración, siempre. Las entidades de persona de antes
  lo tienen todo hasta que la persona guarda la lista una vez (la fila de «configuracion» es la marca). Pantallas de
  paneles que piden además otro módulo: `permisos.REQUIERE`. La casilla «economía personal» de P15 pasa a ser el
  módulo (M80 la traslada; `guardar_ajustes` ignora la clave vieja).
- **Bancos y facturas recibidas con permiso propio** (módulos `bancos` y `recibidas`, sin expediente). M80 copia a
  cada usuario el nivel que tenía en contabilidad; la asesoría los tiene de partida. Sus tablas siguen en el
  compartimento de contabilidad: la sincronización y las épocas no cambian (consultado con David en la ronda).
- **Crear con administrador** (`entidad.crear_con_administrador`): nombre, tipo, código, clase, «Es de prueba» y el
  administrador (socio con contraseña). Todo se comprueba antes de crear nada; si algo falla después, se borra lo
  creado. No se sigue hasta guardar la clave de recuperación (redirección en `proteger`). `asegurar_primero` queda
  solo como red para una base sin usuarios (pruebas): en el uso normal no se llega.
- **Marca de prueba**: metadato sincronizado `de_prueba` («1»/«0»; sin fila, sin marcar). Las de antes se marcan en
  Inicio o en Módulos de la entidad (solo socios).
- **Pantalla de entidades lineal**: sin entidades, solo «Crear» y «Unirme» (pasos con `?paso=`), «Otras opciones»
  (unirse con la clave de recuperación, importar, abrir con la clave de recuperación tecleando el código, pedir acceso
  a la antigua) y la demo aparte. Solo las entidades que este equipo abre; de las demás, solo cuántas hay.
- **Invitaciones (M81, `sync_invitaciones`).** Código de 12 caracteres, un solo uso, 7 días; en la base solo su
  verificador (clave HMAC derivada del código, la entidad y el usuario). El equipo nuevo pide con
  `sync_limitado.pedir_acceso` y la solicitud de P6 B lleva además `invitacion_mac`. Un socio pide en la carpeta de la
  entidad; un colaborador, en su carpeta de intercambio. Al aprobar (8 cifras, como siempre) la invitación queda
  usada; **un socio recibe un paquete `invitacion` con la maestra**, cifrado para su clave de recepción y firmado por
  el equipo que aprueba, con MAC del verificador, en el mismo sitio y con el mismo sobre que P6 B (no cambia ningún
  formato del diario ni del sobre). Con él, `entidad.unirse_con_maestra` abre la foto y `vincular(dispositivo=…)` sigue
  con las claves de firma y de recepción que pidió. Sin invitación válida no se aprueba a un socio. Los colaboradores
  siguen con su paquete de siempre; su contraseña vale solo en su equipo (`aplicar_paquete` ya no la pisa).
- **Quitar y eliminar (`quitar_entidad`, `quitar_web`).** Quitar (cualquier usuario, con su contraseña): sincroniza
  antes y no sigue con cambios sin enviar sin confirmarlo; copia final opcional; borra la base, sus copias de antes de
  migrar, sus claves del almacén por su nombre (entidad, local, local-nueva, maestra-nueva, sesión; firma, recepción e
  invitación de cada equipo; Google de cada usuario) y sus entradas de este equipo; las copias de seguridad se
  quedan. Una real sin sincronizar no se quita: se elimina. Eliminar para todos (socio, contraseña y clave de
  recuperación; una real, con exportación cifrada y en Excel fuera de la carpeta de datos): en Dropbox queda solo
  `ELIMINADA.json`, firmado por el equipo; también en las carpetas de intercambio. `sincronizar` la comprueba con la
  clave de un equipo de socio conocido, no escribe nada, lo anota (`eliminada_para_todos`, local) e Inicio ofrece
  quitarla. El último paso lo hace el lanzador (`/entidades/quitar`), que tiene la conexión. «Quitar» no abre por sí
  solo el área de Configuración: quien no la ve llega desde «Mi contraseña».
- **Bancos sin contabilidad**: sin contabilidad (en la entidad o para el usuario) solo se ofrecen los tipos de casa
  (`persona.TIPOS_DE_CASA`) y se apunta por `economia_apuntar`, la misma pantalla con módulo economía.
- **Movimientos de la otra entidad (M82, `movimientos_entre`)**, en los dos sentidos del vínculo de P15: el origen
  apunta contra la cuenta entre las dos (en la comunidad, la corriente del socio con `socio_retira`/`socio_aporta`;
  en la persona, la 5521 «Cuenta con la comunidad», tipo `es_de_la_comunidad`) y escribe un archivo cifrado con la
  clave del vínculo en exportaciones, marcado con su origen. El destino lo trae a la bandeja una sola vez y lo
  confirma (la persona, `de_la_comunidad` contra lo personal; la comunidad, con el formulario de siempre pagado o
  cobrado por el socio) o lo rechaza. Aviso si se importa en una entidad un extracto de una cuenta de la otra.
- **Proteger las claves**: nada nuevo (respuesta 7); siguen en el almacén de Windows.
- **No verificado:** nada con dos equipos de verdad ni con Dropbox real (solo dos carpetas en el mismo PC); un equipo
  con la versión anterior frente a la marca de eliminada; las entidades reales de David tras actualizar. Las
  pantallas nuevas se han mirado en el navegador con la demo aislada `cerengest-p24` (puerto 8778). Las «Tareas del
  año» siguen saliendo enteras en una entidad de solo economía personal (no se filtran por módulos).
- Pruebas: `test_entrada_p24`, `test_modulos`, `test_invitaciones`, `test_quitar`, `test_movimientos_entre`, y
  cambios en `test_sesion`, `test_permisos`, `test_lanzador`, `test_usuarios`, `test_persona`, `test_economia`,
  `test_migracion_personal`, `test_sync_web` y `test_terceros`.

## P25: parejas y familias, vínculos con varias entidades, proyectos e inversiones (25/11/2026, rama `p25-vinculos`, esquema M83–M85)

Rama desde `main` (`ddcd893`, P24 fusionada), sin subir ni fusionar. Siguiente migración libre: **M86**.

- **Ronda de definición (David, 25/11/2026):** «quita sociedades civiles y herencias, matrimonio cámbialo a pareja» y
  después «Sí a todo». Fuera, con las herencias, toda la clase «sin actividad, con rentas que se reparten» y el 184
  sin actividad. Quedan dos clases: con actividad y solo para organizarse (pareja, familia o grupo, sin NIF); la
  persona física puede ser sin actividad (la «solo economía personal» de P24). Proyectos con tabla propia (no los
  expedientes); la reforma con sus partidas; inversiones que se apuntan (la ganancia o la pérdida la escribe la
  persona con el dato del banco); reparto por porcentajes fijos, cambiables por proyecto; intereses y dividendos de
  las cuentas comunes a la renta de cada miembro por su porcentaje (a confirmar con la asesoría); motivos de un
  vínculo: empresa, pareja, familia u otro.
- **Lo que P24 cambió del plan:** la clase al crear ya existía (P24, `modulos.CLASES`): se añade «organizarse». Los
  movimientos «es de la otra entidad» de P24 iban todos a la 5521: ahora cada vínculo tiene su cuenta.
- **Tarea 1 · Pareja o familia** (`grupo.py`). Tipo de entidad «grupo»: miembros como bolsas de socio (porcentaje y
  551x), lo común por la 550 («Lo común»), fondo «Patrimonio común», categorías de la economía y un **identificador**
  `G-` + 10 letras (metadato sincronizado `identificador_grupo`) que hace de NIF en los vínculos. Ningún modelo
  (`modelos_de` vacío y las pantallas de modelos no existen). Tipos de operación: gasto e ingreso de casa (los puede
  pagar o cobrar un miembro de su bolsillo; sin «mi parte»), traspaso, aportación de un miembro y lo que se lleva
  (siempre a su cuenta), y las de inversiones. Clase de módulos «organizarse».
- **Tarea 2 · Vínculos generales** (M83). `vinculos_entidad` gana `motivo` (de partida «empresa») y `cuenta` (sin dato,
  la 5521): la tabla no se rehace, los vínculos de P15 siguen y sus archivos se siguen abriendo. Una persona se
  vincula con su comunidad y con su pareja o familia; cada una con su cuenta (la primera, la 5521; las demás,
  subcuentas; volver a vincular la misma entidad conserva la suya). Pantalla «Vínculos con otras entidades» en
  Configuración (persona y grupo; en la comunidad sigue la de P15). En los gastos e ingresos «es de otra entidad
  vinculada» se elige con cuál.
- **Tarea 3 · De qué tipo es lo que viaja.** Cada imputación lleva `tipo`: «actividad» (la de la comunidad; las de
  antes, sin el dato, también) o «capital_mobiliario» (la de una pareja o familia). El 130 y su cálculo solo suman lo
  de actividad.
- **Tarea 4 · Reparto de la pareja** (`grupo_reparto.py`). Lo común (550) por el porcentaje de cada miembro (o el del
  proyecto, si tiene reparto propio), al céntimo con el redondeo al último; frente a lo que ha puesto cada uno (su
  551x). Pantalla «Reparto entre los miembros». Lo de la renta (íntegro y retención de los intereses y dividendos, y
  ganancias y pérdidas de lo vendido) se reparte igual y se publica a cada miembro una vez al año.
- **Tarea 5 · Movimientos por vínculo.** Los de P24 con cualquier vínculo: en la persona, contra la cuenta de esa
  entidad; en la pareja, al confirmar se abre el gasto o el ingreso de casa pagado o cobrado por el miembro. Sin
  contabilidad se apunta por la economía (`endpoint_apuntar`), también los botones del panel personal, que en P24 no
  salían sin contabilidad. Arreglo: el panel personal contaba la 5521 como gastos compartidos.
- **Tarea 6 · Resumen para la renta** con lo de la comunidad y lo de cada pareja o familia por separado, con su origen
  y su aviso para la asesoría; también desde Economía personal para la persona sin el módulo de impuestos.
- **Tarea 7 · Proyectos** (M84, `proyectos.py`, módulo «proyectos», que pide la economía). Código PR26_…, tipos (viaje,
  reforma, inversión, otro), partidas con lo previsto, lo gastado (gastos e ingresos de casa con el proyecto; en la
  persona, su parte de un gasto compartido), quién paga qué y reparto propio en la pareja, tareas (en la agenda, clase
  «Proyecto», J) y documentos en `Proyectos/<código>/` de la carpeta de documentos. No existe en la comunidad.
- **Tarea 8 · Inversiones** (M85, `inversiones.py`). Inversión (depósito, fondo, acciones, plan de pensiones, otra) y
  sus valores; «Meto dinero» y «Saco dinero» son operaciones de casa contra la 250 (bolsa «Inversiones», solo en la
  persona y el grupo); al sacar, lo que sale de lo invertido es lo que entra más la retención menos la ganancia
  escrita. Los rendimientos son ingresos de casa que pueden llevar su inversión. Al resumen para la renta (y a lo que
  publica una pareja) van las ganancias y pérdidas; lo aportado a planes de pensiones, con aviso.
- **Comprobado a mano (criterio de aceptación):** comunidad que factura 1.000 € con 15 % de retención y socia al
  100 %: rendimiento previo 1.000, difícil justificación 50, rendimiento 950, retenciones 150; pareja con 100 € íntegros
  de dividendos y 19 € de retención y la socia al 50 %: 50 € y 9,50 €. Las dos cosas salen en su resumen, cada una con
  su origen, y lo de la pareja no entra en el 130. Una cena de 90 € que paga la socia y es de la pareja: en su entidad,
  la pareja le debe 90 € y su panel no la cuenta; en la pareja, 90 € de lo común puestos por ella (45 € de saldo a su
  favor).
- **Proyectos de partida también en la persona** (David, 25/11/2026, tras el cierre): en las clases «persona con
  actividad» y «solo economía personal» de P24.
- **Pendiente de confirmar:** con la asesoría, el reparto en la renta de los intereses, dividendos y ganancias de las
  cuentas e inversiones comunes de una pareja (casada en gananciales o no) y los límites de los planes de pensiones.
- **No verificado:** nada con entidades reales ni con dos equipos de verdad; los documentos de un proyecto en la
  carpeta de documentos real; el archivo de la pareja llevado a mano entre dos ordenadores. Las pantallas se han mirado
  en el navegador con la demo aislada `cerengest-p25` (puerto 8779).
- Pruebas: `test_grupo.py`, `test_vinculos.py`, `test_proyectos.py` y `test_inversiones.py` (40), y la fixture
  `con_grupo` en `conftest.py`. Las pruebas de antes pasan sin tocar ninguna. Suite completa: **1556 en verde** (1516 al
  empezar).

## P27: menús reordenados, importación de datos y correos con los clientes (26/11/2026, rama `p27-menus`, esquema M86)

Rama desde `main` (`d3a8060`), sin subir ni fusionar. Siguiente migración libre: **M87**. Ronda de definición: David
contestó «Sí a todo, empieza» a las siete propuestas (en el archivo de la fase).

- **Menú (`web.AREAS`, `web.PESTANAS`).** Gestión: Inicio · Agenda (Calendario, Hoja del día, Ausencias y vacaciones) ·
  Expedientes · Presupuestos · Clientes y proveedores · Horas (Partes de horas, Registro de jornada) · Personal y
  nóminas. Encargos: Control de encargos · Tareas · Planificación · Obras (Diario de obra, Obras para el seguro de RC,
  Fotos de obra). **Área nueva «Importación de datos»** (ayuda `ayuda_importacion`): Desde el móvil · Correos · Chats
  de WhatsApp · Extractos del banco (la pantalla entera de bancos) · Facturas y tickets recibidos · Propuestas de
  Claude; la ayuda «Pedirle cosas a Claude» se enlaza desde aquí. Contabilidad: Operaciones primero y «Cierre del
  ejercicio» como pestaña de Libros para el asesor. Paneles: Panel del estudio · **Resumen de la contabilidad** ·
  Rentabilidad · Comercial · Currículum de proyectos · Preguntar a los datos · Informes en archivo. Configuración: sin
  Personal y nóminas, con Calibración. **Ninguna pantalla cambia de dirección, módulo ni permisos** (prueba con 21
  direcciones de antes: abren y marcan su sitio nuevo).
- **Consecuencia de la regla anterior:** el área Paneles sale también a quien no tiene el módulo de paneles si ve una
  de sus otras pantallas (la asesoría, por el resumen de la contabilidad; un colaborador, por el currículum, que es de
  expedientes). El panel del estudio sigue exigiendo `paneles`.
- **Resumen y operaciones, partido en dos.** `/contabilidad` (`contabilidad`) es «Operaciones»: las habituales a la
  vista y las demás en «Más operaciones» (desplegable, `<details>`), más los últimos movimientos. El resumen (bolsas,
  resultado y balance, IVA, pendiente, cobros esperados) pasa a `/contabilidad/resumen` (`contabilidad_resumen`,
  módulo contabilidad), colgado de Paneles. Habituales (`persona.habituales`): en la comunidad, factura emitida, gasto
  con factura, gasto sin factura, cobro, traspaso y reparto o retirada de un socio; en la persona y en la pareja o
  familia, gasto personal, ingreso personal, traspaso y «es de la comunidad» (solo los que existan en la entidad).
- **Correos solo de los conocidos (`correo.de_conocidos`).** Se enseñan los de una dirección exacta de un cliente,
  proveedor o contacto de un expediente y los enviados a una de ellas (destinatarios leídos de Outlook,
  `Mensaje.para_direcciones`, y los que vayan escritos en «Para»). Los demás no salen: una línea dice cuántos y cuántos
  tienen un dominio parecido al de un contacto («posible suplantación»). `correo.archivar` rechaza un desconocido aunque
  se fuerce el formulario. Siguen todas las defensas de P8 (firma del servidor, dominios parecidos, nombre engañoso,
  adjuntos con lista cerrada, texto plano).
- **Dónde se archiva (M86).** `correos` y `whatsapp_chats` llevan `tercero_id` y `expediente_id` opcional (al menos uno,
  con `CHECK`). Se elige el cliente o proveedor (propuesto: el de la dirección conocida o, si es un contacto de un
  expediente, el cliente de ese expediente) y, si se quiere, un expediente; con expediente y sin tercero elegido, el
  cliente del expediente. Con expediente, todo como antes. Sin él, en
  `<carpeta de expedientes>\_Clientes y proveedores\<nombre>\Correos\AAAAMMDD_asunto` (`archivo.carpeta_terceros`), y
  los chats en `…\<nombre>\Correos\WhatsApp\<chat>` con las fotos al lado (no hay carpeta de fotos sin expediente).
  `carpeta` se guarda relativa a `_Clientes y proveedores` (incluye el nombre): si el cliente cambia de nombre, lo
  archivado no se pierde. M86 rehace las dos tablas: lo archivado toma el cliente de su expediente (o ninguno, si el
  expediente no tiene) y no cambia de carpeta.
- **Sincronización y alcance.** `correos` y `whatsapp_chats` pasan a `Sitio("documentos", expediente_id, opcional=True)`;
  lo que no tiene expediente va a `mod:documentos`, que `sync_accesos.SOLO_POR_EXPEDIENTE` deja fuera de los equipos
  limitados (como las tareas y la agenda). Por eso quien solo ve sus expedientes asignados archiva siempre en uno de
  ellos (`correo.exigir_expediente_si_limitado`) y en la ficha de un cliente solo ve los de sus expedientes. Sin el
  módulo de clientes, el desplegable de clientes solo trae los propuestos.
- **Ficha del cliente o del proveedor:** bloques «Correos» y «Chats de WhatsApp» (con el módulo de documentos), con el
  expediente de cada uno o «sin expediente»; la del expediente enseña además con qué cliente o proveedor está cada
  correo (parcial `_correos.html`, el mismo en las dos).
- **Menú lateral:** los nombres de área largos pasan a dos líneas en vez de cortarse (`.areas a`, sin `nowrap`).
- **Ayuda y documentación:** `ayuda.AREAS` y `ayuda.PANTALLAS` al día; los caminos del menú escritos en las pantallas,
  la guía del móvil, `docs/pruebas/*.md` y `pruebas.json` (bloques que pasan por pantallas movidas), y bloque 19 nuevo
  de la hoja (`docs/pruebas/menus_y_correos.md`).
- **No verificado:** Outlook clásico de verdad (sobre todo leer las direcciones de los destinatarios en cuentas
  Exchange o Microsoft 365: sin ellas, un enviado solo cuenta si la dirección va escrita en «Para»); la migración M86
  con los correos reales ya archivados de David; nada con dos equipos. Las pantallas se han mirado en el navegador con
  la demo aislada `cerengest-p27` (puerto 8780, `.claude/pruebas/demo_p27.py`, Outlook falso con una bandeja de
  demostración): solo salen los conocidos, un correo archivado sin expediente y un chat en un proveedor salen en su
  ficha y sus archivos quedan en `_Clientes y proveedores`.
- Pruebas: `test_p27_menu.py` (menú de un socio, un colaborador y una persona física; 21 direcciones de antes en su
  sitio nuevo; pestañas nuevas; operaciones habituales y «Más operaciones» en la comunidad y en la persona; resumen en
  Paneles) y `test_p27_correos.py` (bandeja de demostración sin desconocidos; un desconocido no se archiva; defensas de
  P8; correo solo en el cliente y en cliente y expediente; usuario limitado; chat en un proveedor; migración M86;
  sincronización; pantallas de correos, WhatsApp y ficha). Cambiadas: `test_correo`, `test_whatsapp`, `test_ayuda`,
  `test_pestanas`, `test_modulos`, `test_hitos`, `test_panel`, `test_claude_puente` y `test_web` (pantallas nuevas en
  `test_todas_las_pantallas`). Suite completa: **1597 en verde** (1556 al
  empezar).
