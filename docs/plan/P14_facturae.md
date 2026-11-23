# P14 · Facturae para administraciones

**Objetivo:** cuando una administración exija factura electrónica, generar el archivo Facturae a partir de una
factura **ya emitida** en la aplicación de la AEAT, para firmarlo y subirlo a FACe. Es la «fase 11» del plan
original.

**Depende de:** P10. **Estado: hecha el 23/11/2026** (rama `p14-facturae`, M65). Lo hecho y lo decidido, en
`docs/decisiones.md`; lo que falta probar con una factura real, en `docs/pruebas/facturae.md`.

## Decisión de David (23/11/2026): se hace, como cambio de formato

David quiere poder pasar a formato Facturae una factura **ya registrada en la AEAT**. No lo entiende como una
emisión sino como un cambio de formato: no se usa otra aplicación de facturación para expedirla; CerenGEST genera
el archivo a partir de los datos de una factura correctamente emitida.

Lo que dicen las respuestas (`docs/consultas/respuesta_aeat.md`, punto 4, y `respuesta_asesoria.md`, punto 29): la
aplicación gratuita no genera Facturae ni tramita FACe (su ayuda dice que «el único formato de descarga es en
PDF»); un Facturae idéntico «no debería ser una segunda factura si es mera representación», pero no está resuelto
expresamente y lo llaman zona gris. **Riesgo conocido y asumido por David.** No se ha contestado si la comunidad
de bienes está obligada a factura electrónica con cada administración: se mira caso por caso (art. 4 de la Ley
25/2013 y lo que diga el órgano destinatario).

**Condiciones que la fase no puede saltarse** (son las que hacen que sea un cambio de formato y no una expedición):

- Solo se genera desde una operación «Factura emitida» ya apuntada, con el número y la serie que le dio la AEAT.
  Nunca desde una proforma, un borrador ni datos escritos a mano en ese momento.
- Mismo emisor, destinatario, serie, número, fecha de expedición, bases, tipos, cuotas, retención y total que la
  factura de la AEAT. Si algo no cuadra con lo apuntado, no se genera.
- No se crea ningún registro de facturación, ni numeración propia, ni huella, ni QR nuevo. CerenGEST no envía nada
  a la AEAT.
- El PDF de la AEAT sigue siendo el original: el Facturae lo referencia y se guarda a su lado.
- CerenGEST no firma ni envía: deja el archivo y la persona lo firma y lo sube a FACe.
- La lista `PROHIBIDOS` de la extensión no se toca.

## Alcance previsto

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

## Ideas para después

- Facturas con suplidos (el Facturae pide los datos de cada suplido), sin IVA (pide el motivo de la exención),
  rectificativas y facturas con anticipo de su proforma.
- Entidades persona física (el Facturae pide nombre y apellidos por separado): con P15.
- Varios juegos de códigos DIR3 por cliente (una consejería con varios órganos) y el nombre de cada centro.
- Referencia del expediente de contratación o del pedido dentro del archivo, si la administración la exige.
- Avisar en «Facturas emitidas» de las facturas a una administración que siguen sin Facturae o sin subir.
- Guardar el justificante de FACe junto a los otros dos archivos.
- Leer el estado en FACe por su servicio web (hoy se anota a mano: nada sale del ordenador).
