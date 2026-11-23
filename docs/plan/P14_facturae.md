# P14 · Facturae para administraciones

**Objetivo:** cuando una administración exija factura electrónica, generar el archivo Facturae a partir de una
factura **ya emitida** en la aplicación de la AEAT, para firmarlo y subirlo a FACe. Es la «fase 11» del plan
original.

**Depende de:** P10. **Estado: bloqueada** hasta resolver la duda legal.

## Bloqueo (no empezar sin esto)

- Confirmar, con la AEAT o por consulta escrita, que generar el Facturae desde una factura ya emitida en la
  aplicación VERI*FACTU **no es una segunda expedición** de la factura.
- Confirmar si la comunidad de bienes está obligada a factura electrónica con las administraciones con las que
  trabaja (se citó el Ayuntamiento de Cabrerizos).

Si la respuesta es negativa, esta fase se elimina del plan.

**Respuesta del 23/11/2026** (`docs/consultas/respuesta_aeat.md`, punto 4): la aplicación gratuita no genera
Facturae ni tramita FACe; generar el Facturae después «no debería ser una segunda factura si es mera
representación», pero no está resuelto expresamente y se aconseja evitarlo en facturas nuevas. Ni lo prohíbe ni lo
ampara, y no contesta si la comunidad está obligada. **La fase sigue bloqueada** hasta que David decida: quitarla
del plan o esperar a una contestación expresa.

## Alcance previsto (para cuando se desbloquee)

1. Ficha del cliente administración: códigos DIR3 (oficina contable, órgano gestor, unidad tramitadora), editables
   en la ficha del tercero cuando se marca «Administración pública».
2. Generar el Facturae (versión vigente en ese momento, a comprobar en la documentación oficial) desde una
   operación «Factura emitida»: mismos número, fecha, importes y desglose de IVA y retención que la factura
   original, más los códigos DIR3 y el IBAN. Validación contra el esquema oficial.
3. Firma: CerenGEST **no firma**. Deja el archivo en la carpeta del expediente y da los pasos para firmarlo con
   AutoFirma y subirlo a FACe. Se anota la fecha de subida y el número de registro que devuelva FACe.
4. Seguimiento: estado de la factura en FACe, anotado a mano.

## Criterios de aceptación

- El archivo generado para una factura de ejemplo valida contra el esquema oficial y sus totales coinciden al
  céntimo con la factura apuntada.

## Fuera de alcance

Firmar, enviar a FACe por servicio web, recibir facturas electrónicas (eso lo cubre el lector de XML).
