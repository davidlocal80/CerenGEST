# P27 · Menús reordenados, importación de datos y correos con los clientes

**Objetivo:** que el menú agrupe las pantallas como las usa el estudio (agenda con ausencias, obras juntas, paneles
con todo lo que se mira, un área de importación de datos), que la pantalla de operaciones enseñe primero las
habituales, y que los correos y los chats de WhatsApp vayan con el cliente o el proveedor y no traigan correo basura.

**Origen:** petición de David del 26/11/2026, después de ver el árbol de ventanas.

**Depende de:** P8 (correos y WhatsApp), P12 (paneles), P13 (personal), P17 (agenda), P18 (ausencias), P24 (bancos
como módulo propio y módulos por entidad) y el repaso de noviembre (pestañas dentro de una entrada del menú).
**Desbloquea:** nada.

Leer antes: `docs/decisiones.md` en «P8», «Repaso del código» (pestañas) y «P24»; `cerengest/web/__init__.py`
(`PESTANAS`, `AREAS`, `menu_para`), `cerengest/web/permisos.py`, `cerengest/ayuda.py`, `cerengest/correo.py`,
`cerengest/outlook.py`, `cerengest/web/correos_web.py`, `cerengest/whatsapp.py`, `cerengest/web/whatsapp_web.py`,
`cerengest/terceros.py`, `cerengest/operaciones/tipos.py` y la plantilla de la pantalla de operaciones.

## Estado de partida (26/11/2026, versión 2026.11.4, esquema M85)

- **Menú:** áreas Gestión, Encargos, Contabilidad, Paneles, Economía personal y Configuración. El árbol de hoy está en
  el árbol de ventanas que se le dio a David el 25/11/2026.
- **Correos:** se leen la bandeja de entrada y los enviados de Outlook de los últimos días, **todos**. Al remitente
  desconocido solo se le pone un aviso y no se le propone expediente, pero sale en la lista. Se archivan en un
  expediente (`correos.expediente_id` obligatorio) y sus archivos van a la carpeta del expediente.
- **WhatsApp:** cada chat exportado se reconoce por teléfono o nombre y se guarda en un expediente
  (`whatsapp_chats.expediente_id` obligatorio).
- **Operaciones:** la pantalla «Resumen y operaciones» enseña el resumen del año y todos los tipos de operación a la vez.

## Reglas de esta fase (no se discuten)

1. Cambiar de sitio una pantalla no cambia su dirección, su módulo ni sus permisos. Solo cambia por dónde se llega.
2. Lo que ya está archivado (correos y chats en expedientes) no se pierde ni se mueve de carpeta.
3. Las defensas de P8 contra la suplantación siguen todas: firma del servidor, dominios parecidos, nombre engañoso,
   adjuntos con lista cerrada, texto plano.
4. Ningún correo de un desconocido se enseña ni se archiva.

## Menú propuesto

- **Gestión:** Inicio · Agenda (Calendario, Hoja del día, **Ausencias y vacaciones**) · Expedientes · Presupuestos ·
  Clientes y proveedores (con sus correos y chats) · **Horas** (Partes de horas, Registro de jornada) ·
  **Personal y nóminas** (Personal, Tablas de nóminas).
- **Encargos:** Control de encargos · Tareas · Planificación · **Obras** (Diario de obra, Obras para el seguro de RC,
  Fotos de obra).
- **Importación de datos** (área nueva): Desde el móvil · Correos · Chats de WhatsApp · Extractos del banco (importar
  y apuntar) · Facturas y tickets recibidos (con la lectura con Claude) · Propuestas de Claude.
- **Contabilidad:** Operaciones · Movimientos · IVA por tipos y libros · Bienes y amortizaciones · Libros para el
  asesor (Libro diario, Mayor y sumas y saldos, **Cierre del ejercicio**) · Facturas emitidas · Cobros, pagos y
  tesorería · Operaciones internacionales · Presupuesto anual · Producción del mes · Modelos de impuestos · Gastos de
  la vivienda (persona).
- **Paneles:** Panel del estudio · **Resumen de la contabilidad** · Rentabilidad · **Comercial** (Oportunidades,
  Aceptación de presupuestos, Pérdidas) · **Currículum de proyectos** · Preguntar a los datos · Informes en archivo.
- **Economía personal:** sin cambios.
- **Configuración:** como hoy, sin Personal y nóminas y con **Calibración**.

## Ronda de definición con David (antes de empezar)

1. **Qué correos salen:** solo los de direcciones dadas de alta en clientes y proveedores, más los contactos de los
   expedientes (técnicos, ayuntamientos…), y los enviados a ellos. Todo lo demás no sale. (Propuesta: sí.)
2. **Dónde se archiva un correo o un chat:** en el cliente o el proveedor, y además, si se elige, en uno de sus
   expedientes, para que siga en la carpeta del expediente. (Propuesta: sí.)
3. **Archivos de un correo sin expediente:** en una carpeta del cliente o del proveedor,
   `<carpeta de expedientes>\_Clientes y proveedores\<nombre>\Correos`. (Propuesta: sí.)
4. **Importación de datos:** ¿entran también «Facturas y tickets recibidos» y «Propuestas de Claude», como en el menú
   propuesto? ¿O «lectura de Claude» era solo la lectura de facturas? (Propuesta: las dos, como arriba.)
5. **Bancos:** la pantalla entera (importar, apuntar y conciliar) pasa a Importación de datos. (Propuesta: sí.)
6. **Obras:** una entrada con tres pestañas dentro de Encargos, no un área nueva. (Propuesta: sí.)
7. **Operaciones habituales,** a la vista: factura emitida, gasto con factura, gasto sin factura, cobro de una
   factura, traspaso entre cuentas y reparto de beneficios a los socios. El resto, debajo, en «Más operaciones»,
   desplegable. (Propuesta: sí.)

**Respuesta de David (26/11/2026): «Sí a todo, empieza».**

## Tareas (alcance por defecto)

1. **Menú.**
   - `AREAS` y `PESTANAS` según el menú propuesto. El área «Importación de datos» lleva su ayuda.
   - Ausencias como pestaña de Agenda; Horas y Registro de jornada como pestañas de una entrada; Cierre del ejercicio
     como pestaña de Libros para el asesor; Obras con sus tres pestañas.
   - El resumen de la contabilidad pasa a ser una pantalla de Paneles; «Operaciones» queda como primera de
     Contabilidad.
   - Los módulos inactivos (P24) y los permisos siguen escondiendo lo mismo.
2. **Operaciones habituales.** Las seis a la vista y el resto en «Más operaciones», desplegable. En la entidad de una
   persona, sus habituales (gasto de una categoría, ingreso, traspaso, «es de la comunidad»).
3. **Correos solo de los conocidos.**
   - La lista enseña solo los mensajes de y para direcciones conocidas (pregunta 1). Si se quedan fuera, una línea
     dice cuántos.
   - Se archivan en el cliente o el proveedor, con expediente si se elige (preguntas 2 y 3). Migración: `tercero_id`
     en `correos` y `whatsapp_chats`, y `expediente_id` deja de ser obligatorio. Lo archivado se queda con su
     expediente y toma el cliente de ese expediente.
   - La ficha del cliente o del proveedor enseña sus correos y chats.
4. **WhatsApp** igual que los correos: al cliente o al proveedor, con expediente si se elige.
5. **Ayuda, pruebas y árbol de ventanas.**
   - Ayuda y `docs/pruebas/` al día. En `docs/pruebas/pruebas.json` cambian los caminos de los bloques que pasan por
     las pantallas movidas.
   - Pruebas de: el menú de cada área para un socio, un colaborador y una persona física; un correo de un desconocido
     que no sale; un correo archivado solo en un cliente y otro en cliente y expediente; un chat en un proveedor; las
     operaciones habituales y «Más operaciones».

## Criterios de aceptación

- Con la bandeja de demostración, no sale ningún correo de un remitente desconocido.
- Un correo de un cliente se archiva en el cliente sin expediente y se ve en su ficha.
- Todas las pantallas de antes se abren en su dirección de siempre, y cada una cuelga del sitio nuevo.
- Suite completa en verde; pantallas cambiadas en `test_todas_las_pantallas`.

## Esquema

Una migración desde **M86**: `tercero_id` en `correos` y `whatsapp_chats` y `expediente_id` opcional, rellenando el
cliente de lo ya archivado. Las tablas siguen en su módulo de `sync_mapa.py`.

## Fuera de alcance

Leer otros buzones (Gmail, IMAP). Clasificar los correos con Claude. Mandar correos desde CerenGEST.

## Ideas para después

- En Correos, junto a la línea de los que se quedan fuera, ver sus remitentes y anotar con un clic su dirección en un cliente o un proveedor (hoy se anota en su ficha).
