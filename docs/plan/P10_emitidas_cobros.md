# P10 · Facturas emitidas desde la AEAT, vencimientos y cobros

**Objetivo:** dejar de teclear las facturas emitidas (se importan de la AEAT) y controlar lo pendiente de cobro con
vencimientos, avisos y borradores de reclamación. Completa la «fase 5» del plan original.

**Depende de:** P7 (factura rectificativa) y P8 (borradores de correo). **Desbloquea:** P11, P14.

Leer antes: `docs/decisiones.md`, «Fase 5: facturas emitidas y proformas» y «Fase 6» (cadena de fuentes).

## Reglas

- CerenGEST no emite facturas: importa las que ya existen en la AEAT. Solo consulta.
- El certificado no sale del almacén de Windows y su contraseña no se guarda en ningún sitio.
- Lo importado es una propuesta hasta que se valida (se cruza con lo apuntado a mano).

## Requisitos previos (comprobarlos antes del plan; si falta alguno, la tarea 1 se aplaza y se hace el resto)

- Que el estudio ya emita con la aplicación VERI*FACTU de la AEAT (a 15/11/2026, todavía no).
- Una factura real emitida, para comprobar que aparece en el servicio de consulta (pregunta abierta de los
  requisitos).
- Certificado disponible para la consulta: de representante de la comunidad o de un socio apoderado.

## Estado de partida

- Las facturas emitidas se apuntan a mano («Factura emitida») o desde una proforma, con la extensión de Chrome
  rellenando el formulario de la AEAT. `facturas.py` avisa de números repetidos o que faltan en la serie.
- Cobros con «Cobro de una factura» y desde bancos. No hay fecha de vencimiento ni reclamaciones.
- La consulta a la AEAT como destinatario (para las recibidas) está en la cadena de fuentes y no está hecha.

## Tareas

1. **Importar las emitidas de la AEAT.**
   - Estudiar la documentación vigente del servicio web de consulta de registros de facturación VERI*FACTU
     (operación, esquema, entorno de pruebas) y la forma de llamar con un certificado del almacén de Windows sin
     exportarlo. Presentar a David las opciones encontradas antes de programar.
   - Módulo `cerengest/aeat_consulta.py`: consulta por periodo; devuelve número, fecha, destinatario (NIF y
     nombre), descripción, desglose de IVA, retención y total. La respuesta se guarda como prueba
     (`consultas_aeat (id, fecha, periodo, respuesta)`), como las de VIES.
   - Pantalla «Facturas emitidas → Traer de la AEAT»: para cada factura de la AEAT, estado «ya apuntada y
     coincide», «apuntada con diferencias» (enseña cuáles) o «sin apuntar». Las sin apuntar se apuntan con un clic
     (operación «Factura emitida» rellena; expediente deducido del código al principio de la descripción; cliente
     por NIF, y si no existe se ofrece darlo de alta). Las rectificativas, con el tipo de P7.
   - Avisos: facturas apuntadas que no están en la AEAT; huecos en la serie.
   - Pruebas con respuestas guardadas del servicio, sin red.
2. **Consulta como destinatario (facturas recibidas).** Si el mismo servicio lo permite, pantalla en la bandeja
   de recibidos: facturas que los proveedores han registrado a nombre de CEREN y que no están en la bandeja; cada
   una se puede llevar a la bandeja como documento sin archivo, con sus datos ya leídos. Si el servicio no lo
   permite, se anota y se cierra el punto.
3. **Vencimientos.**
   - `terceros.dias_pago` (por defecto 30) y fecha de vencimiento en cada factura emitida (campo opcional del tipo
     «Factura emitida»; por defecto fecha + días del cliente). Las antiguas, fecha + 30.
   - «Facturas emitidas → Pendiente de cobro»: por cliente y por antigüedad (sin vencer, 1–30, 31–60, 61–90, más de
     90 días), con total. Aviso en Inicio de lo vencido.
4. **Reclamación de cobros.** Por factura vencida: «Preparar reclamación» crea un borrador en Outlook (función de
   P8) con plantilla editable (primera, segunda y tercera reclamación) y anota `reclamaciones (id, operacion_id,
   fecha, nivel, nota)`. Nunca se envía sola. La ficha del cliente enseña su historial de reclamaciones.
5. **Hitos por facturar.** Lista única «Por facturar»: hitos pendientes cuyo paso o fase ya está hecho (P9),
   proformas emitidas sin factura y anticipos cobrados sin factura (este aviso ya existe: reunirlo aquí).
6. **Cobro de más y devoluciones.** Revisar que «saldo a favor del cliente» (ya previsto en la migración) se puede
   aplicar a otra factura o devolver, con su operación guiada.

## Criterios de aceptación

- Con respuestas de prueba del servicio: una factura que coincide, una con diferencia de importe y una sin apuntar
  se clasifican bien, y la tercera se apunta enlazada a su expediente y cliente.
- La antigüedad de la deuda cuadra con el saldo de clientes de la contabilidad.
- Un borrador de reclamación aparece en Outlook (comprobado a mano; si no se puede, se dice).
- Suite completa en verde.

## Pendiente de confirmar

- Días de pago por defecto (30) y textos de las reclamaciones.
- Asesoría: si imprimir la factura con plantilla propia convierte a CerenGEST en sistema de facturación (por
  defecto, no se imprime).

## Fuera de alcance

Emitir o anular facturas. Facturae (P14). Remesas de cobro por domiciliación (hechas en P7, tarea 10).

## Ideas para después

- Tareas 1 y 2 aplazadas el 18/11/2026 (David: aún no se emite con VERI*FACTU). Retomarlas cuando se emita, en una
  fase propia o al principio de P14.
- Cuando exista P8: crear el borrador de la reclamación directamente en Outlook en lugar del .eml.
