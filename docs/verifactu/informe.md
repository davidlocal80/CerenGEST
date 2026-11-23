# ¿Puede CerenGEST expedir las facturas del estudio? Informe para decidir (P21)

23/11/2026 · rama `p21-verifactu` · prototipo en `cerengest/verifactu/` (no lo usa ninguna pantalla) ·
fuentes y detalle en `docs/verifactu/requisitos.md`.

## En una página

**Se puede, técnicamente: el prototipo genera lo que pide la norma y lo comprueba contra lo oficial.** Lo
difícil no es la programación, sino que **CEREN pasaría a ser fabricante de su propio sistema de facturación**: tendría
que firmar una declaración responsable de que cumple el reglamento y respondería de ello con sanciones de 150.000 € por
ejercicio como fabricante (más 50.000 € como usuario) si no cumple. Hoy esa responsabilidad es de la AEAT, porque se
usa su aplicación gratuita, que ya cumple.

**Recomendación: todavía no.** Seguir expidiendo en la aplicación gratuita de la AEAT y no abrir las fases de emisión
mientras no se den estas tres condiciones:

1. Que la asesoría (o una consulta escrita a la AEAT) confirme cómo se aplica la responsabilidad de fabricante a un
   programa hecho para uso propio. (El certificado ya no es la duda: el de representante de CEREN funcionó en el
   entorno de pruebas.)
2. Que el estudio tenga un motivo que la aplicación gratuita no resuelve: facturar a menudo a administraciones con
   Facturae, facturas a varios destinatarios, o un volumen en el que teclear dos veces cueste de verdad.
3. ~~Que se pruebe un envío completo en el entorno de pruebas de la AEAT con el certificado con que se enviaría de
   verdad.~~ **Hecho el 23/11/2026:** con el certificado de representante de CEREN, la AEAT dio por correctos dos
   registros de alta y uno de anulación del prototipo (ver «Envío de prueba», abajo).

Si se cumplen, la emisión cuesta **cuatro fases** (abajo) y un mantenimiento continuo: cada cambio de la AEAT en sus
esquemas o validaciones obliga a revisar el programa, y cada versión lleva su declaración responsable. La fecha que
obliga a CEREN es el **1 de julio de 2027**, pero no importa para esta decisión: la aplicación gratuita ya cumple.

## Qué se ha probado

| Qué | Resultado | Cómo se comprueba |
|---|---|---|
| Registro de alta de una factura inventada | **Cumple el esquema oficial** de la AEAT (versión 1.0, descargado hoy) | `tests/test_verifactu.py` (24 pruebas en total); estas dos filas, 7 pruebas con 11 casos |
| Registro de anulación y mensaje de envío (hasta 1.000 registros, marca de incidencia) | Cumplen el esquema oficial | idem |
| Huella SHA-256 | **Coincide con los tres ejemplos oficiales** de la AEAT (alta, alta encadenada y anulación), calculada leyendo el XML ya escrito | 2 pruebas |
| Cadena de dos altas y una anulación | Encadenada; si se toca un importe o falta un registro, la comprobación lo detecta; no acepta un reloj que vuelve atrás | 2 pruebas |
| Código QR | Dirección igual a la del ejemplo oficial (con el «&» codificado), nivel M, 35 mm; **dibujado y vuelto a leer** da la misma dirección | 4 pruebas; con zxing-cpp, que el programa ya tenía: **ninguna librería nueva** |
| Envío al entorno de pruebas | **Correcto:** dos altas y una anulación encadenadas, aceptadas sin errores por la AEAT (CSV `A-VSPYSYT5XF8DSS`), enviadas con el certificado de representante de CEREN desde el almacén de Windows, sin exportarlo | 3 pruebas del envío preparado y de la lectura de la respuesta; el envío real, en `docs/verifactu/prueba_envio.md` |
| Que el programa siga igual | Nada fuera del prototipo lo importa (prueba que lo vigila); el instalador lo deja fuera; sin tablas, rutas, pantallas ni permisos nuevos | 2 pruebas; suite completa en verde |

## Envío de prueba

**Hecho el 23/11/2026, con David delante** (detalle en `docs/verifactu/prueba_envio.md`). Lo envió él desde su
terminal con tres órdenes; la sesión no tocó el certificado.

- **El certificado de representante de CEREN (FNMT, entidad sin personalidad jurídica) vale** para enviar en su
  nombre, al menos en el entorno de pruebas. Funcionó tal cual desde el almacén de Windows con PowerShell 5.1.
- **Primer envío, rechazado:** el entorno de pruebas comprueba el NIF del cliente contra el censo y el inventado no
  estaba (error 1239); la anulación falló porque su alta no existía (error 3002).
- **Segundo envío, correcto:** con un cliente que está en el censo (David, persona física), las dos altas y la
  anulación salieron **«Correcto»**, con CSV. La AEAT da por buenos el formato, la cadena y la huella del prototipo.
- Consecuencia para una emisión de verdad: el programa tendría que avisar antes de expedir si el NIF del cliente no
  está en el censo (la AEAT tiene un servicio de comprobación de NIF), porque si no, el registro se rechaza.

## Las seis preguntas de la fase, en corto

1. **Qué exige a un programa propio.** Declaración responsable de quien lo hace (aquí, CEREN), dentro del propio
   programa y en cada versión. En la modalidad VERI*FACTU **no** hay que firmar los registros, ni llevar registro de
   eventos, ni conservarlos en el programa; **sí** huella encadenada, QR con su leyenda y envío inmediato de cada
   registro con certificado. Sanciones: 150.000 € por ejercicio al fabricante de un sistema que no cumple y 50.000 € al
   usuario (cifras de las preguntas frecuentes de la AEAT; el texto de la ley no se ha leído).
2. **Desde cuándo obliga a CEREN.** 1/7/2027 (entidad en atribución de rentas: «el resto de obligados» del Real
   Decreto-ley 15/2025, convalidado). CEREN ya cumple con la aplicación gratuita.
3. **Certificado.** Puede enviar el obligado, un apoderado para el trámite o un colaborador social, con certificado
   cualificado. Hay dos caminos: certificado de representante de la comunidad (la FNMT lo expide para entidades sin
   personalidad jurídica con un documento firmado por la mayoría de comuneros) o el certificado personal de un socio
   con un poder específico para VERI*FACTU en el registro de apoderamientos. **El primero funciona: CEREN ya tiene
   ese certificado (a nombre de David) y el entorno de pruebas lo aceptó.** Falta confirmarlo en el entorno real, que
   el prototipo no usa. Desde el programa se usaría el certificado del almacén de Windows sin exportar la clave.
4. **Dos equipos sin conexión.** Serían **dos sistemas**: cada uno con su número de instalación, **su propia serie** y
   su propia cadena de registros, y cada uno envía lo suyo. Los registros del otro equipo llegarían por la
   sincronización solo para consultarlos.
5. **Convivencia con la aplicación gratuita.** Se puede: la AEAT admite varios sistemas a la vez, cada uno con sus
   series. La gratuita quedaría de reserva. Quien empieza a enviar sigue en VERI*FACTU hasta el 31 de diciembre, lo que
   no es problema porque las dos lo son.
6. **Cuando algo va mal.** Sin conexión se sigue facturando y se envía después, en orden, con la marca de incidencia
   y reintentos al menos cada hora. Rechazado: no existe en la AEAT; se corrige con un alta de subsanación (o una
   rectificativa si el error es de la factura). Aceptado con errores: queda así para siempre; subsanación o
   rectificativa. Factura que no debió existir: registro de anulación, y **ese número ya no se puede volver a usar**.

## Lo que haría falta para emitir de verdad (cuatro fases)

**E1 · Expedir y registrar (núcleo).** Una tarea por línea:
- Tabla de facturas expedidas (inalterables una vez expedidas) y de registros de facturación, con migración y su
  compartimento de sincronización.
- Series por equipo y número de instalación de cada equipo (fecha y hora de la instalación), guardados en el equipo.
- Expedir desde la proforma: número correlativo de la serie del equipo, fecha del día, registro de alta encadenado y
  su asiento «Factura emitida» generado, en una sola transacción.
- Rectificativas (R1 a R5) y anulación, con sus registros; nada se borra.
- Declaración responsable en «Ayuda → Acerca de» y en un PDF aparte, por versión.

**E2 · Envío a la AEAT.**
- Conexión con el certificado del almacén de Windows sin exportar la clave (llamada nativa de Windows desde Python o
  un pequeño ayudante en PowerShell, a decidir).
- Cola de registros pendientes, envío inmediato, espera que marque la AEAT (60 s de partida), lotes de hasta 1.000,
  reintento al menos cada hora y aviso fijo con lo pendiente.
- Lectura de respuestas: estado por registro, CSV, avisos de «aceptado con errores» y rechazos con sus pasos.
- Consulta de lo enviado (sirve también para la importación de P10 que quedó aplazada).

**E3 · El documento de la factura.**
- PDF de la factura desde plantilla Word con el QR (30–40 mm, «QR tributario:» encima, «VERI*FACTU» debajo),
  «Total factura» (base + IVA) y «Total a pagar» (con retención y suplidos) por separado.
- Facturae como **original** (con la dirección del QR como campo propio) para administraciones, en lugar del cambio
  de formato de P14.
- Varios destinatarios en una factura (el registro admite hasta 1.000; la aplicación gratuita, uno).

**E4 · Puesta en marcha.**
- Prueba completa en el entorno de pruebas con el certificado de CEREN o del socio apoderado; manual de uso.
- Series nuevas para el programa; la aplicación gratuita, con las suyas, de reserva.
- Retirar la extensión de Chrome y su pantalla (hasta ese día, su lista `PROHIBIDOS` no se toca).
- Revisión con la asesoría antes de la primera factura real.

## Qué cambiaría en lo que ya existe

| Parte | Hoy | Con emisión |
|---|---|---|
| Proformas | Se pasan a la AEAT con la extensión | Se expiden desde CerenGEST; la proforma sigue sin validez fiscal y se conserva |
| Facturas emitidas | Se apuntan a mano después de expedir | El apunte sale solo al expedir; el número y la fecha los pone el programa |
| Extensión de Chrome | Rellena la aplicación de la AEAT | Sobra; se retira en E4 |
| Facturae (P14) | Cambio de formato de una factura de la AEAT (zona gris asumida) | Original, sin zona gris |
| Importar de la AEAT (P10) | Aplazado | Se hace con la consulta del servicio web |
| Sincronización | Todo se sincroniza igual | Los registros viajan solo para consultar; cada equipo encadena sobre lo suyo; nunca dos equipos con la misma serie |
| Copias y restauración | Restaurar devuelve la base a un día anterior | **Peligro:** restaurar una copia antigua haría perder los últimos registros de la cadena; habría que retomarla desde lo que tiene la AEAT (consulta) antes de seguir expidiendo |
| Reloj del equipo | Sin exigencia | La hora de cada registro no puede ir más de un minuto por detrás de la del anterior |

## Riesgos

- **Responsabilidad de fabricante.** Con un programa propio, CEREN firma que cumple. Un error de programación que haga
  que el sistema no cumpla expone a la sanción de fabricante, además de la de usuario.
- **Errores permanentes.** Un registro aceptado con errores se queda así en la AEAT, y un número anulado no se recupera.
  Las pruebas tienen que hacerse siempre en el entorno de pruebas: una «factura de prueba» enviada al entorno real
  es una factura real.
- **Mantenimiento.** La AEAT publica cambios en esquemas, validaciones y preguntas frecuentes (la última de las que se han leído
  es de octubre de 2026). Cada cambio, revisión y nueva declaración.
- **Dos equipos y copias.** Dos series, dos instalaciones y una cadena por equipo; una restauración o una reinstalación
  mal hecha rompe la cadena.
- **Certificado.** El de representante de CEREN funciona en el entorno de pruebas. Está a nombre de un socio: si
  caduca o cambia el representante, el programa deja de poder enviar hasta renovarlo (los registros esperan en cola).
- **Clientes fuera del censo.** Un NIF de cliente que la AEAT no tiene da un registro rechazado; habría que
  comprobarlo antes de expedir.
- **Importe total.** El del registro y del QR es base + IVA; el que hoy apunta el programa es lo que se cobra (con la
  retención restada). Confundirlos daría registros «aceptados con errores». El prototipo ya lo hace bien, y P14 ya
  acepta los dos importes al leer el QR de la AEAT (ahora confirmado en la fuente: el del QR es base + IVA).

## Lo que queda sin verificar

- Que el certificado de representante de CEREN valga igual en el entorno real (en pruebas, sí); texto exacto del
  art. 201 bis de la Ley General Tributaria; cómo se aplica la responsabilidad de fabricante a un programa de uso
  propio.
- Cómo sigue la cadena tras un registro rechazado (sobre el rechazado o sobre el último aceptado).
- El documento de validaciones y errores de la AEAT (lista completa de códigos de error), no leído.
- La conexión con certificado desde Python sin PowerShell (solo se ha planteado).
