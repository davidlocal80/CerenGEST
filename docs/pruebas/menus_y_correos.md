# Probar a mano P27: menús, importación de datos y correos con los clientes

Con Outlook clásico abierto y la versión que lleve P27. Los correos se pueden mirar con la entidad de CEREN (mirar no
cambia nada); para **archivar**, mejor una entidad de pruebas o la demo. Unos 40 minutos. Es el bloque 19 de la hoja.

Lo que ya estaba archivado en un expediente sigue en su carpeta y, desde esta versión, también sale en la ficha del
cliente de ese expediente.

## 1. El menú nuevo

1. Recorre las áreas. **Debe salir:**
   - **Gestión:** Inicio · Agenda (Calendario, Hoja del día, Ausencias y vacaciones) · Expedientes · Presupuestos ·
     Clientes y proveedores · Horas (Partes de horas, Registro de jornada) · Personal y nóminas.
   - **Encargos:** Control de encargos · Tareas · Planificación · Obras (Diario de obra, Obras para el seguro de RC,
     Fotos de obra).
   - **Importación de datos:** Desde el móvil · Correos · Chats de WhatsApp · Extractos del banco · Facturas y tickets
     recibidos · Propuestas de Claude.
   - **Contabilidad:** Operaciones primero; «Cierre del ejercicio» es una pestaña de «Libros para el asesor».
   - **Paneles:** Panel del estudio · Resumen de la contabilidad · Rentabilidad · Comercial · Currículum de proyectos ·
     Preguntar a los datos · Informes en archivo.
   - **Configuración:** sin Personal y nóminas y con Calibración.
2. Abre una pantalla que tuvieras guardada en favoritos (por ejemplo `/agenda/ausencias` o `/contabilidad/bancos`).
   **Debe salir:** se abre igual que antes, y el menú marca su sitio nuevo.
3. Entra con un usuario que no sea socio. **Debe salir:** ve las mismas pantallas que antes, en su sitio nuevo; las que
   no veía siguen sin salir.

## 2. Operaciones habituales

1. Contabilidad → Operaciones. **Debe salir:** arriba, factura emitida, gasto con factura, gasto sin factura, cobro de
   una factura, traspaso entre bancos y reparto o retirada de un socio. Las demás, dentro de «Más operaciones».
2. En tu entidad personal. **Debe salir:** gasto personal, ingreso personal, traspaso y «Es de la comunidad» (los que
   tengas, según tus módulos).
3. Paneles → Resumen de la contabilidad. **Debe salir:** lo que antes había debajo de las operaciones (bolsas,
   resultado y balance, IVA por trimestre, pendiente, cobros esperados y últimos movimientos).

## 3. Correos solo de los conocidos

1. Importación de datos → Correos, con 7 días. Compárala con la bandeja de entrada y Enviados de Outlook.
   **Debe salir:** solo los correos de clientes, proveedores y contactos de los expedientes que tengan esa dirección
   anotada, y los que les has enviado tú. Arriba, «N correos de direcciones desconocidas no salen».
2. Si falta uno de un cliente: anota su correo en su ficha (Gestión → Clientes y proveedores) y vuelve a cargar.
   **Debe salir:** ya aparece.
3. Si algún correo de fuera imita la dirección de un contacto (otra letra, un guion), la línea de arriba lo dice:
   «posible suplantación».

## 4. Archivar en el cliente, con o sin expediente

1. En un correo de un cliente, deja el cliente propuesto, elige «— sin expediente —» y pulsa «Archivar».
   **Debe salir:** «Correo archivado». En la ficha del cliente, bloque «Correos», con «sin expediente». En la carpeta de
   expedientes, `_Clientes y proveedores\(nombre del cliente)\Correos\AAAAMMDD_asunto\mensaje.msg` y sus adjuntos.
2. En otro, deja el expediente propuesto y archívalo. **Debe salir:** en la ficha del cliente y en la del expediente;
   los archivos, en la carpeta Correos del expediente, como siempre.
3. Vuelve a cargar Correos. **Debe salir:** «Ya archivado en …» en los dos.

## 5. WhatsApp en un proveedor

1. Exporta el chat de un proveedor desde el móvil y déjalo en la entrada (o súbelo).
2. Importación de datos → Chats de WhatsApp: elige el proveedor y «— sin expediente —» y archívalo.
   **Debe salir:** en la ficha del proveedor, «Chats de WhatsApp (1)»; en la carpeta,
   `_Clientes y proveedores\(nombre)\Correos\WhatsApp\(chat)\chat.txt`, con las fotos al lado.

## Lo que no se ha podido probar sin ti

- La lectura de los destinatarios de lo enviado con Outlook de verdad (sobre todo en cuentas Exchange o de Microsoft
  365): sin ella, lo enviado solo cuenta si la dirección del destinatario va escrita en «Para».
- Con dos equipos: un correo archivado solo en el cliente no llega al equipo de un colaborador con acceso limitado
  (así está hecho a propósito).
