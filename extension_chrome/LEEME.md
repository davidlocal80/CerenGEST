# Extensión de Chrome «CerenGEST → AEAT»

Rellena la pantalla «Nueva factura» de la aplicación VERI*FACTU de la AEAT con los datos de una
proforma de CerenGEST: destinatario, serie y número, descripción, línea con su IVA, retención,
suplidos (en «Otros gastos»), anticipos cobrados y datos de pago.

**No emite ni guarda nada.** Revisas el formulario y pulsas tú «Validar/Generar Factura».
Después, en CerenGEST, apuntas la factura desde la proforma («Apuntar su factura»).

## Instalar (una vez por equipo)

Los pasos, la carpeta exacta de este equipo, la dirección y la clave están en CerenGEST → Contabilidad →
Facturas emitidas → «Cómo instalarla y comprobar que conecta». En resumen:

1. En Chrome, abre `chrome://extensions` y activa «Modo de desarrollador» (arriba a la derecha).
2. «Cargar descomprimida» → elige esta carpeta (`extension_chrome`; con CerenGEST instalado está dentro de la
   carpeta del programa).
3. Pulsa el icono de la extensión, escribe la dirección y la clave y pulsa «Guardar»: debe decir «Conecta con…».
   Esa misma pantalla de CerenGEST dice entonces que la extensión conecta.

## Usar

1. Abre CerenGEST.
2. Entra en la aplicación de facturación de la AEAT → «Nueva factura».
3. Pulsa «Rellenar desde CerenGEST» (abajo a la izquierda) y elige la proforma.
4. Revisa, corrige si hace falta y emite.

Si la AEAT cambia su formulario, la extensión no rellena nada y dice qué campos no encuentra.
