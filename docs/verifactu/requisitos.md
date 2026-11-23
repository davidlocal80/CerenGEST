# VERI*FACTU: qué exigiría a CerenGEST expedir las facturas (P21, tarea 1)

Leído el 23/11/2026. Cada punto dice de dónde sale y si está **comprobado** (leído en la fuente oficial), es una
**deducción** (de un texto leído, sin que lo diga literal) o está **sin comprobar**. Nada de esto es asesoramiento:
las dudas abiertas van al final, para la asesoría o para una consulta a la AEAT.

## Fuentes leídas

| Clave | Documento | Versión / fecha | Dónde |
|---|---|---|---|
| RD | Real Decreto 1007/2023, reglamento de los sistemas informáticos de facturación (RRSIF) | consolidado a 03/12/2025 | boe.es, BOE-A-2023-24840 |
| OM | Orden HAC/1177/2024, especificaciones técnicas | consolidada con la corrección de 08/11/2024 | boe.es, BOE-A-2024-22138 |
| RDL | Real Decreto-ley 15/2025, disposición final primera (nuevas fechas) | BOE 03/12/2025; convalidado (BOE 16/12/2025, BOE-A-2025-25695) | boe.es, BOE-A-2025-24446 |
| FAQ | Preguntas frecuentes de la AEAT sobre sistemas de facturación y VERI*FACTU | «actualizadas a 21 de octubre de 2026» | sede.agenciatributaria.gob.es → IVA → Sistemas informáticos de facturación → Preguntas frecuentes |
| FAQD | «Aclaraciones a dudas de los desarrolladores» | v1.3, 04/12/2025 | sede AEAT, `FAQs-Desarrolladores.pdf` |
| SWEB | Descripción del servicio web | v1.0.3, 28/07/2025 | sede AEAT, `Veri-Factu_Descripcion_SWeb.pdf` |
| HUE | Especificaciones de la huella | v0.1.2, 27/08/2024 | agenciatributaria.es, `Veri-Factu_especificaciones_huella_hash_registros.pdf` |
| QR | Características del QR y del servicio de cotejo | v0.5.0, 10/12/2025 | agenciatributaria.es, `DetalleEspecificacTecnCodigoQRfactura.pdf` |
| XSD | Esquemas y WSDL del servicio (versión 1.0) | descargados el 23/11/2026 | `cerengest/verifactu/esquemas/` (origen en su `LEEME.md`) |
| FNMT | Certificado de representante de entidad sin personalidad jurídica | guías de la FNMT (fechas distintas) | sede.fnmt.gob.es / cert.fnmt.es |

No leído: el texto del art. 201 bis de la Ley General Tributaria (las cifras de sanción salen de la FAQ), el
documento de validaciones y errores, y los modelos de declaración responsable publicados por la AEAT.

---

## 1. Qué exige el modo VERI*FACTU a un programa propio

**Declaración responsable: sí, y la firmaría CEREN (o quien programe).** *Comprobado.*
- RD art. 13.1: corresponde «a la persona o entidad productora del sistema informático» certificar con declaración
  responsable que cumple el art. 29.2.j de la LGT, el reglamento y la orden.
- FAQ (certificación): cada sistema en uso necesita esa declaración del productor, y si el programa lo hace la
  propia empresa, es ella la que debe certificarlo; la obligación alcanza a todos los sistemas, se vendan o no.
- Contenido: OM art. 15.1 (título fijo «DECLARACIÓN RESPONSABLE DEL SISTEMA INFORMÁTICO DE FACTURACIÓN», código del
  sistema, versión, si solo funciona como VERI*FACTU, si sirve a varios obligados, datos y NIF del productor, fecha y
  lugar). No hace falta firma electrónica ni registro previo en ningún sitio (FAQ).
- Dónde: «por escrito y de modo visible en el propio sistema informático en cada una de sus versiones» (RD art.
  13.2); accesible dentro del programa, por ejemplo en «Acerca de» (FAQ), y conservada por el productor (RD 13.3).

**Firma de los registros: no.** *Comprobado.* RD art. 16.3 y FAQ (firma): los sistemas VERI*FACTU no tienen que
firmar los registros; basta la huella, porque el envío ya va autenticado con certificado.

**Registro de eventos: no.** *Comprobado.* OM art. 3 deja fuera para VERI*FACTU los arts. 6.b–f, 7.f, 7.h–j, 8 y 9;
FAQ (registro de eventos): solo es obligatorio en los sistemas no verificables.

**Conservación de los registros en el propio programa: no obligatoria.** *Comprobado.* FAQ (conservación) y FAQD 13:
la AEAT los guarda; conservarlos es recomendable por funcionamiento. Las facturas completas sí se conservan (el
registro no lleva las líneas) y los libros registro de IVA se siguen llevando.

**Lo que sí exige siempre:** *Comprobado.*
- Huella SHA-256 encadenada en cada registro, en una sola cadena por sistema y obligado (OM art. 7 y 13; HUE).
- QR en la factura, de 30×30 a 40×40 mm, ISO/IEC 18004, nivel M, con el texto «QR tributario:» encima y la frase
  «Factura verificable en la sede electrónica de la AEAT» o «VERI*FACTU» debajo (OM arts. 20 y 21; QR apdo. 3).
- Envío de cada registro a la AEAT «de forma continuada, segura, correcta, íntegra, automática, consecutiva,
  instantánea y fehaciente» (RD art. 16.1); lotes de hasta 1.000 registros y espera de 60 s entre envíos, que la
  AEAT puede cambiar en cada respuesta (OM art. 16.2; SWEB, `TiempoEsperaEnvio`).
- Certificado electrónico cualificado para enviar (SWEB 4.1 y 4.3).
- Cualquier cambio sobre un registro se hace con otro registro posterior; nada se modifica ni se borra (RD art.
  8.2.a).
- La fecha de expedición de la factura coincide con la de generación del registro, salvo incidencia (FAQ).

**Qué responde quien lo desarrolla y sanciones.** *Comprobado en la FAQ; el texto de la ley, sin leer.*
- Art. 29.2.j LGT: productores, comercializadores y usuarios deben garantizar integridad, conservación,
  trazabilidad e inalterabilidad.
- Art. 201 bis LGT, según la FAQ: **150.000 € por ejercicio** por fabricar, producir o comercializar un sistema que
  no cumpla (por cada tipo de sistema) y 1.000 € por cada sistema vendido sin certificar; **50.000 € por ejercicio**
  al usuario que tenga un sistema no certificado o alterado.
- *Deducción:* con un programa propio, CEREN sería a la vez productor y usuario; las dos sanciones le alcanzarían.

## 2. Desde cuándo obliga a CEREN

**1 de julio de 2027.** *Comprobado en la norma; la aplicación a CEREN es deducción directa.*
- RD art. 3.1.d: están obligadas las «entidades en régimen de atribución de rentas que desarrollen actividades
  económicas».
- RD disposición final cuarta, redactada por el RDL 15/2025: los contribuyentes del Impuesto sobre Sociedades,
  antes del 1/1/2027; «el resto de obligados […] antes del 1 de julio de 2027». CEREN no paga Sociedades, así que es
  la segunda fecha. El RDL está convalidado; no se ha encontrado ninguna norma de 2026 que la cambie (búsqueda en
  boe.es sin el buscador; FAQ y FAQD de octubre de 2026 y diciembre de 2025 dan las mismas fechas).
- Hoy ya se puede usar un sistema adaptado con plena validez (FAQD 2). Antes de la fecha obligatoria se puede dejar
  de enviar sin quedar atado (FAQ: el periodo anterior «es un periodo de pruebas»).
- *Deducción:* la aplicación gratuita que usa hoy el estudio ya es VERI*FACTU (FAQ), así que CEREN ya cumple por esa
  vía; la fecha solo importa si se cambia de sistema.

## 3. El certificado para enviar en nombre de CEREN

- **Quién puede enviar:** el propio obligado, un apoderado para ese trámite o un colaborador social, con certificado
  electrónico cualificado (SWEB 4.1). *Comprobado.*
- **Apoderamiento de un socio:** el apoderado debe figurar en el registro de apoderamientos con un poder general o
  uno específico para enviar los registros de VERI*FACTU; para una entidad sin personalidad, el alta la hace su
  representante (art. 35.4 LGT) (FAQ, cumplimiento y delegación). *Comprobado.*
- **Certificado propio de la comunidad:** la FNMT expide un certificado de representante para entidades sin
  personalidad jurídica (NIF que empieza por E), que pide un documento firmado por la mayoría de los comuneros
  (art. 398 del Código Civil) designando al representante (FNMT). *Comprobado en guías de la FNMT de distintas
  fechas; vigencia y coste, sin comprobar.* **Comprobado en el entorno de pruebas el 23/11/2026:** CEREN ya tiene
  ese certificado (a nombre de David) y la AEAT lo aceptó para enviar en su nombre (`docs/verifactu/prueba_envio.md`).
  En el entorno real, sin comprobar.
- **Usarlo desde Python sin que la clave pase por archivos:** la clave se queda en el almacén de certificados de
  Windows y el envío lo hace Windows. En el prototipo, una orden de PowerShell (`Invoke-WebRequest
  -CertificateThumbprint`) que ejecuta la persona; en un programa de verdad, una llamada de Windows que use el
  certificado del almacén sin exportarlo. *Deducción técnica; el prototipo lo prueba (tarea 5).*

## 4. Dos equipos que trabajan sin conexión

- **Una sola cadena por sistema y obligado:** «Para un determinado obligado tributario, cada sistema informático
  producirá una única cadena» (OM art. 7.c); altas y anulaciones en la misma cadena (OM 7.d). *Comprobado.*
- **Cada sistema se identifica por NIF del obligado + código del producto + número de instalación** (FAQD 4). El
  número de instalación no se repite nunca (si se formatea el equipo y se reinstala, otro número); la AEAT propone
  la fecha y hora de instalación o un número correlativo. Un programa que lleva varias facturaciones del mismo
  obligado en centros independientes tiene un número de instalación por cada una (FAQD 4). *Comprobado.*
- **Dos centros sin conexión entre sí son sistemas distintos**, cada uno con su cadena (FAQ, trazabilidad y
  capacidad de remisión: cada TPV que factura de forma independiente es un sistema con su propia cadena). *Comprobado.*
- **Numeración:** el número es serie + número, correlativo dentro de cada serie (reglamento de facturación) y la
  AEAT rechaza un registro con el mismo emisor, serie-número y fecha que otro ya enviado («duplicado», FAQD 6).
  *Comprobado.* *Deducción:* dos equipos que facturan sin conexión necesitan **una serie por equipo** (p. ej. F27A
  y F27B); si compartieran serie, podrían dar el mismo número a dos facturas.
- *Deducción:* con la sincronización de CerenGEST, cada equipo sería un sistema con su número de instalación, su
  serie, su cadena y sus propios envíos; los diarios de cambios llevarían los registros al otro equipo solo para
  consultarlos, nunca para encadenar sobre ellos.

## 5. Convivencia con la aplicación gratuita

- **Se pueden tener varios sistemas a la vez:** «Es lícito disponer de varios SIF» (FAQ, sistemas VERI*FACTU); la
  modalidad se elige por sistema, no para todo el obligado. *Comprobado.*
- La aplicación gratuita es VERI*FACTU y la AEAT la presenta como opción básica, de último recurso (FAQ). *Comprobado.*
- **Permanencia:** quien empieza a enviar debe seguir en VERI*FACTU «al menos, hasta la finalización del año natural»
  del primer envío (RD art. 16.5; OM art. 17.2). *Comprobado.* Con dos sistemas VERI*FACTU (el propio y la
  gratuita) no hay conflicto.
- **Series:** *deducción* (no lo dice literal ninguna fuente leída): cada sistema con sus propias series, para que no
  coincidan nunca dos facturas; la gratuita ya exige una serie para ordinarias y otra para rectificativas.
- Las facturas de un sistema no se pasan a otro: la gratuita no exporta sus registros (ayuda de la aplicación) y un
  sistema no responde de los registros de otro (FAQD 10). *Comprobado.*

## 6. Qué pasa cuando algo va mal

| Situación | Qué se hace | Fuente |
|---|---|---|
| Sin conexión o la AEAT no responde | Se sigue facturando; los registros quedan pendientes y se envían en cuanto se pueda, en orden, con la marca `Incidencia = S`, reintentando al menos cada hora; aviso visible con los pendientes | OM art. 16.4; FAQ; XSD (`RemisionVoluntaria/Incidencia`) |
| No llega respuesta | Reenviar hasta obtenerla | FAQ; SWEB 5.1 |
| Error de comunicación del servidor (`soapenv:Server`) | Reenviar | SWEB 5.1 |
| Mensaje mal formado (`soapenv:Client`) | Corregir y reenviar | SWEB 5.1 |
| Registro **rechazado** (`Incorrecto`) | No existe en la AEAT. Si el error es de un dato interno, se corrige y se envía un alta de subsanación con `Subsanacion = S` y `RechazoPrevio = X`; si es de la factura, rectificativa | FAQD 17; SWEB |
| **Aceptado con errores** | Queda así para siempre en la AEAT. Si el error es interno, alta de subsanación (`Subsanacion = S`); si es de la factura, rectificativa. Una huella mal calculada da este estado | FAQD 17; HUE apdo. 7 |
| Factura que no debió existir (prueba, error antes de entregarla) | Registro de anulación encadenado; ese número ya no se puede volver a usar | RD art. 11; FAQD 6 y 17 |
| Error en una factura real | Factura rectificativa (tipos R1 a R5), que genera su propio registro de alta | FAQD 17; XSD (`TipoFactura`) |

## Lo que cambia para el estudio y no estaba en las preguntas

- **El importe total del registro y del QR es base + IVA; la retención no cuenta** (FAQD 20: «la retención a cuenta
  del IRPF […] no se incluirá en el registro de facturación»). En CerenGEST el importe de la factura apuntada es lo
  que se cobra (base + IVA − retención): el registro tendría que salir de la base y la cuota, no de ese importe.
  La AEAT recomienda poner en la factura «Total factura» y «Total a pagar» por separado. *Comprobado.*
- **Las facturas «de prueba» enviadas al entorno real son reales** y hay que anularlas después; probar se hace en el
  entorno de pruebas o con una serie de pruebas que se anula (FAQD 11). *Comprobado.*
- **Las proformas siguen fuera**, pero hay que conservarlas (FAQD 6 y 11). CerenGEST ya lo hace. *Comprobado.*
- **Facturae:** si CerenGEST expidiera, el Facturae sería un original y no una copia; la orden prevé que en la factura
  electrónica la URL del QR vaya como un campo propio (OM art. 20.2). *Comprobado.*
- **Fecha de expedición:** en un sistema propio la pone el programa al expedir, igual que la gratuita; no se puede
  fechar en otro día salvo incidencia (FAQ). *Comprobado.*

## Sin saber (para la asesoría o una consulta a la AEAT)

1. ~~Si la AEAT admite el certificado de representante de la comunidad de bienes para este servicio.~~ En el entorno
   de pruebas, sí (envío del 23/11/2026); en el real, sin comprobar.
2. El texto exacto del art. 201 bis LGT y si la sanción de productor se aplica igual a quien se programa su propio
   sistema sin venderlo.
3. ~~Si el entorno de pruebas valida los NIF de los destinatarios contra el censo.~~ Sí: con un NIF inventado, error
   1239 y registro rechazado (envío del 23/11/2026).
4. Cómo encaja la declaración responsable en un programa que reparten dos socios a sus equipos (¿una declaración, dos
   números de instalación?). *Deducción:* una declaración por versión y un número por instalación.
