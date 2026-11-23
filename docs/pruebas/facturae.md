# Probar el Facturae con una factura de verdad (P14)

Lo que las pruebas automáticas no pueden comprobar. Cada paso dice qué mirar y qué hacer si falla. Nada de esto
envía una factura hasta el último paso, que es tuyo.

## 1. Sin factura real: la firma y el validador de FACe

Sirve `docs/pruebas/facturae_ejemplo.xml` (datos inventados, generado por CerenGEST).

1. Abre AutoFirma, elige ese archivo y firma con el formato de **factura electrónica (Facturae)**, con el
   certificado con el que firmas por el estudio.
   - Mirar: que AutoFirma ofrezca ese formato para este archivo y deje un archivo firmado nuevo.
2. En el portal de FACe: Facturas → **Validar factura**. Sube el archivo firmado.
   - Mirar: que el formato y la firma salgan correctos. Los centros administrativos saldrán mal: los códigos DIR3
     del ejemplo son inventados. No lo remitas.
   - Si rechaza la firma (política de firma), anota el mensaje: FACe admite XAdES B-Level con política, XAdES-EPES y
     XAdES XL, y habría que ver qué opción de AutoFirma lo da.
   - Si rechaza el formato, anota el mensaje tal cual: es un fallo del archivo y se corrige en CerenGEST.

## 2. Con la primera factura emitida en la aplicación de la AEAT

1. Emite la factura en la AEAT, descarga su PDF y apúntala en CerenGEST como «Factura emitida».
2. Marca al cliente como administración pública y escribe sus códigos DIR3 (en el portal de FACe, «Buscadores»).
3. Contabilidad → Facturas emitidas → **Facturae** → elige el PDF → «Generar el Facturae».
   - Mirar: que lea el QR del PDF. Si dice que no puede leerlo, guarda el PDF: hay que ajustar el lector.
   - Mirar: la serie y el número que salen en «Serie y número» tras generar. Son los que da el QR de la AEAT;
     comprueba que son los del PDF. Si la AEAT los escribe de una forma que el programa no casa con tu apunte, lo
     dirá («no es la misma») y no generará nada.
   - Mirar: el importe. El programa espera que el QR lleve la base más el IVA (sin restar la retención) y admite
     también el total a cobrar. Si dice que el importe no coincide, anota los dos importes.
   - Mirar: las líneas de la pantalla frente a las del PDF.
4. Firma el archivo con AutoFirma, pásalo por el validador de FACe y, si todo sale bien, remítelo adjuntando el PDF
   de la AEAT en «Subir anexos».
5. Anota en la pantalla el número de registro del justificante.

## 3. Lo que queda por saber

- Con qué certificado firma una comunidad de bienes (el de representante de la entidad o el personal del socio).
- Si el órgano destinatario exige además el número de expediente de contratación o de pedido dentro del archivo:
  hoy no se pone.
