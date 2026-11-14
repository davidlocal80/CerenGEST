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

## Horas de referencia: CASA y ArquiCOSTES (13/11/2026)
- David prefiere no usar las fórmulas de horas de sus plantillas: en cada presupuesto quiere ver las horas según CASA y según ArquiCOSTES y elegir una, un valor intermedio o unas horas propias.
- Dos modos de presupuestar, como en CASA: por tipo de encargo (superficie, uso, tipología, intervención y factores) o por horas (se introducen directamente las horas de documentación y de dirección de obra).
- El importe definitivo del presupuesto lo fija el estudio antes de imprimirlo (las horas y el precio calculado son referencias); de él salen el documento, el IVA y los hitos. Fijado el importe, CerenGEST muestra las horas de dedicación rentables (para cubrir costes y con el beneficio objetivo) y las compara con las apuntadas.
- Método CASA - Edificación (CACOA/COACYLE) deducido con ~100 simulaciones en la web, sin guardar nada: cerengest/casa.py, verificado con tests/test_casa.py.

## Estimación del PEM (13/11/2026)
- El PEM se estima con el método del estudio: partidas de superficie × módulo (distribuida ~1.700 €/m², no distribuida ~1.100, rehabilitación ~1.100, demolición ~100; porches al 50 %). Módulos editables por año.
- Los costes de referencia de los colegios NO entran en la estimación: se muestran aparte, como comparación (desviación en %). COACYLE (Ávila, Burgos, Segovia, Soria, Valladolid): CRC = MBC del Catastro del municipio × Ct × Ci. COAL (León, Palencia, Salamanca, Zamora): Pu = Pb × a × b (Pb = 820 €/m² desde 2026), sin distribuir al 50 %, reformas × 0,6; visa sin más comprobaciones con ±10 %.
- Módulos del Catastro: Anexo II de la Resolución de 27/10/2025 (valores de referencia 2026), en cerengest/referencias/catastro_modulos_2026.csv. Hay que actualizarlo cada año.
- Módulos de PEM consolidados (13/11/2026): cada partida usa por defecto la mediana de varias fuentes normalizadas a PEM €/m² de hoy (Emedos 1T 2025 actualizado con el IPC, módulos por calidades de ArquiCOSTES, ofertas de constructoras pasadas a PEM, guías de costes 2026 y los módulos que usaba el estudio; para garajes y rehabilitación, también las proporciones de COACYLE y COAL). Vivienda unifamiliar aislada: básica ~1.140, media ~1.450, alta ~2.020 €/m²; no distribuida ~740; rehabilitación ~1.100. Fuentes en cerengest/referencias/costes_referencia.json, a revisar cada año (nuevo Emedos, IPC definitivo).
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
- La calculadora se abre desde la cabecera del expediente («Calcular honorarios»). Al marcar un presupuesto como enviado se guarda el documento que de verdad se envió: el PDF generado en ese momento, uno ya generado o el archivo retocado a mano. Queda en la carpeta del expediente y enlazado a la versión.
