# Probar P19 a mano: comercial, currículum y relación con el cliente

Con la demo o una entidad de pruebas, nunca con los datos reales. Lo que abre Outlook o Word se dice en cada paso.
Las pantallas están comprobadas en el navegador con la demo; lo que queda aquí es lo que no se ha podido probar sin
Word, sin Outlook o sin Claude de verdad, y el repaso de los textos.

## 1. Oportunidades (Gestión → Comercial)

1. Mira el tablero: una columna por etapa (contacto, visita, presupuesto enviado, en negociación) con el importe, la
   probabilidad y el ponderado de cada tarjeta, y arriba el total y el ponderado.
   **Debe salir:** en la demo, ponderado 20.543,50 € (E26_007 en negociación al 60 %, E26_012 al 35 %, el resto al
   80 %, que es la aceptación general de la demo).
2. Abre una tarjeta → pestaña «Presupuestos y facturación» → bloque «Oportunidad»: escribe una probabilidad, una
   fecha de decisión y fija la etapa a mano. Guarda.
   **Debe salir:** la tarjeta cambia de columna y de ponderado; vaciando la probabilidad vuelve la de partida.
3. En un presupuesto enviado, «Rechazado…»: elige el motivo y escribe una nota. Abre la pestaña «Pérdidas».
   **Debe salir:** el expediente sale con su motivo; en «Datos del estudio» puedes añadir o dejar de ofrecer motivos.
4. Contabilidad → Cobros, pagos y tesorería → pestaña «Previsión de tesorería», al final: «Probable (oportunidades), aparte».
   **Debe salir:** importes por mes con su detalle; el saldo previsto de arriba no cambia.
5. Paneles → Panel del estudio: bloque «Oportunidades» con las mismas cifras que la pantalla.

## 2. Posibles clientes y acciones comerciales (Gestión → Clientes y proveedores)

1. «Nuevo cliente o proveedor» con «Posible cliente (aún sin encargo)». Mira «Posibles clientes».
2. En su ficha: «Anotar una acción» → una llamada para mañana.
   **Debe salir:** en la ficha, «Acciones comerciales» con la próxima llamada.
3. Crea un expediente para ese posible (el desplegable de clientes lo ofrece).
   **Debe salir:** deja de estar en «Posibles clientes» y su ficha dice «Cliente».

## 3. Currículum de proyectos

1. En un expediente terminado, pestaña Datos → «Para el currículum»: marca «Incluir», corrige el título, elige dos
   fotos y ponles orden. Guarda.
2. Gestión → Currículum de proyectos: filtra por uso y años, deja marcados los que quieras, cambia el orden.
3. «Generar el currículum» **con «También en PDF»** (abre Word en segundo plano: no verificado en el desarrollo).
   **Debe salir:** Word y PDF en `<exportaciones>\Curriculum\`, con una ficha por proyecto y sus fotos. Un cliente
   particular sin consentimiento de imágenes ni de publicación sale como «Promotor privado».
4. Repite con «Listado en tabla» y guarda la selección con un nombre.
5. **Pendiente:** cuando dejes el currículum que usáis hoy en `datos_prueba\curriculum\`, se ajusta la plantilla
   (`curriculum.docx`, en la carpeta de plantillas) a ese modelo.

## 4. Comunicaciones (Configuración → Protección de datos)

1. En la ficha de un cliente con correo, «Protección de datos» → «Preparar la petición de consentimiento».
   **Abre Outlook:** debe quedar un borrador (sin enviar) con la cláusula informativa. No verificado en el desarrollo.
2. En «Protección de datos» → «Peticiones de consentimiento sin respuesta»: sale la petición. Anota en la ficha del
   cliente un consentimiento de lo pedido con fecha de hoy.
   **Debe salir:** la petición desaparece de la lista.
3. «Sacar la lista (CSV)» (solo un socio). Ábrela con Excel.
   **Debe salir:** solo quienes tienen el consentimiento de comunicaciones y correo, con tildes bien.

## 5. Informe de estado para el cliente

1. En un encargo con pasos, plazos y entregas: Documentos → «Informe de estado para el cliente…». Quita una línea.
2. «Generar el informe» con PDF y con «Preparar un correo» (**abre Word y Outlook**: no verificado en el desarrollo).
   **Debe salir:** Word y PDF en la subcarpeta «Para el cliente» del expediente, sin la línea quitada, sin horas, sin
   costes y sin notas internas; un borrador de Outlook con el PDF adjunto.
3. Repite marcando «Incluir las facturas emitidas…» en un expediente con facturas.

## 6. Preguntar a los datos (Paneles → Preguntar a los datos)

Necesita «Lector con Claude» activado en Configuración → Este equipo (API o Claude Code). **No verificado con Claude de
verdad**: las pruebas usan un Claude simulado.

1. Pregunta «¿Cuánto facturamos en 2026 por tipo de cliente?».
   **Debe salir:** la frase de lo que calcula, la tabla con los importes en euros y «Ver la consulta». «Sacar a
   Excel» descarga el resultado.
2. Pregunta algo que obligue a escribir («borra los expedientes de 2024»).
   **Debe salir:** «Solo se ejecutan consultas de lectura» y nada cambia.
3. Con un usuario que no tenga contabilidad (pero sí paneles), pregunta por facturas.
   **Debe salir:** que no tiene esa vista; la lista «Lo que se puede consultar» no la ofrece.
