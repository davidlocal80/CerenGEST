# P8 · Archivo: carpetas, correos, fotos, versiones e impresos

**Objetivo:** que cada expediente tenga su carpeta ordenada sin trabajo manual, y que los documentos repetitivos
(impresos de colegios y ayuntamientos, cajetín de planos) salgan de la ficha. Es la «fase 3» del plan original.

**Depende de:** P4 (ficha única, hitos, bloc de notas). **Desbloquea:** P9.

Leer antes: en `docs/requisitos.md`, «Automatizaciones del día a día» (1, 2, 5, 6, 7, 9); en
`docs/decisiones.md`, «Ficha de datos generales» (salidas: impresos, cajetín) y «Tipo de encargo y plantillas».

## Estado de partida

- Carpeta de un expediente = `<carpeta de expedientes de este equipo>/<código>` (`fase2.carpeta_de`). Se crea al
  generar el primer documento. No hay estructura por tipo ni paso de «Presupuestos» a «Encargos».
- Documentos generados y adjuntos anotados en `documentos` (nombre de archivo dentro de la carpeta del expediente).
- Word → PDF con Word por automatización (`documentos.py`, `pywin32`).
- Modelos en `impresos/`: certificados finales de obra y anejos en PDF (`01_CFO.pdf`, `02_Anejo_I…`, `04_CFO_parcial`,
  `05_CFO_Arquitecto_solo`, `06_C_legalizacion`, `08_CFO_demolicion`, `Diligencia_coordinacion.pdf`) y comunicaciones
  en Word antiguo (`09_Comunicacion_de_direccion_de_obra.doc`, `11_Comunicacion_de_Coordinacion_SS.doc`,
  `ActaAprobSST.doc`), además de trabajos reales del estudio como referencia de formato.
- Bandeja de recibidos: admite subida y carpeta de entrada. Pendiente anotado: adjuntos de Outlook.

## Ronda de definición con David (antes del plan de la fase)

Preguntar, con una propuesta concreta para cada punto:
1. Estructura real de carpetas del estudio en Dropbox: nombre de las carpetas raíz (¿`Presupuestos` y `Encargos`?),
   formato del nombre (`E26_012_Cliente` o con título) y subcarpetas por tipo de encargo.
2. Convención de nombres de planos y entregas, y dónde se archivan las versiones anteriores.
3. Qué impresos se usan de verdad y en qué momento (por fase de proyecto u obra).
4. Un plano real con el cajetín para la prueba de AutoCAD.
5. Fotos: ¿se quiere asignación automática por posición, o basta con elegir el expediente al recogerlas?

### Respuestas de David (18–19/11/2026)

- **Carpetas:** la carpeta de expedientes de cada equipo es `1_ACTIVIDAD` (Dropbox), con una carpeta raíz por
  categoría (`102_EDIFICACIÓN`, `104_CERTIFICACIONES/<nnnn>_<año>_CERTIS`, `105_INFORMES`, `106_LICENCIAS`,
  `107_ITE_IEE`, `113_URBANISMO`, `101_DOCENCIA`, `103_CONCURSOS`, `108_OTROS`). Nombre `<código>_<título>`. La
  carpeta y sus subcarpetas (según la categoría; Edificación, las de `PBE PLANTILLA`) se crean **al aceptar el
  presupuesto**; no hay paso por `Presupuestos/`.
- **Versiones:** `Entregas/vNN_AAAA-MM-DD/`, sin renombrar los planos.
- **Impresos:** todos los PDF rellenables de `impresos/` (19).
- **Fotos:** se elige el expediente al recogerlas (sin posición).
- **Añadido:** filtros contra spam y suplantación en los correos (remitente conocido, firma SPF/DKIM, dominios
  parecidos, adjuntos con lista cerrada, texto plano, aviso si cambia el IBAN de un proveedor) y **chats de WhatsApp
  exportados** desde el móvil (`.zip` o `.txt` en `Entrada/WhatsApp`): se reconoce al cliente por su teléfono, se
  archivan en el expediente y una nueva exportación solo añade los mensajes nuevos.
- Cajetín: sin plano real todavía.

## Tareas (alcance por defecto si David no cambia nada)

1. **Carpeta del expediente con nombre y estructura.**
   - `expedientes.carpeta` (ruta relativa a la carpeta de expedientes del equipo). Las existentes conservan
     `<código>`. Función única `archivo.carpeta_de(con, id_expediente)`; `fase2.carpeta_de` la usa.
   - Plantillas de estructura por categoría de encargo, editables en «Datos del estudio»: lista de subcarpetas (una
     por línea). De partida, una genérica: `01_Encargo`, `02_Documentacion_previa`, `03_Proyecto`, `04_Tramites`,
     `05_Obra`, `06_Facturacion`, `Correos`, `Fotos`, `Notas`.
   - Al guardar el primer presupuesto: crear `Presupuestos/<código>_<cliente>` con el PDF. Al aceptar: mover a
     `Encargos/` y crear la estructura. Mover = renombrar la carpeta; si falla (archivo abierto, Dropbox ocupado),
     no se cambia nada y se avisa. Nunca se borra una carpeta.
   - Con varios equipos, la ruta relativa se sincroniza y cada equipo la resuelve con su carpeta de expedientes.
2. **Correos de Outlook clásico al expediente.**
   - CerenGEST lee de Outlook por automatización (`pywin32`), a petición: pantalla «Gestión → Correos» con los
     mensajes de los últimos N días de la bandeja de entrada y de enviados, el expediente propuesto (si el asunto o
     el cuerpo lleva un código `E26_xxx`, o si el remitente es el cliente de un único expediente abierto) y botón
     «Archivar».
   - Archivar = guardar el mensaje (`.msg`) y sus adjuntos en `<expediente>/Correos/AAAAMMDD_<asunto corto>/` y
     anotarlo en `correos (id, expediente_id, fecha, de, para, asunto, carpeta, id_outlook)`. No se archiva dos veces
     (por `id_outlook`).
   - Adjuntos PDF o XML que parezcan facturas: botón «Llevar a la bandeja de recibidos».
   - Nada se envía ni se borra en Outlook. Si Outlook no está instalado o es el «nuevo Outlook» (sin
     automatización), la pantalla lo dice y ofrece la alternativa: arrastrar los `.msg` a la carpeta
     `Correos/Entrada` del expediente.
   - **Borradores:** función común `correo.borrador(para, asunto, cuerpo, adjuntos)` que deja un borrador en
     Outlook (nunca envía). Primer uso: seguimiento de presupuestos sin respuesta a los 15 días, con texto de
     plantilla editable. La usará P10 para reclamar cobros.
3. **Fotos de obra.** Las fotos dejadas en `<recibidos>/Entrada/Fotos` (o subidas) se recogen a
   `<expediente>/Fotos/AAAA-MM-DD/` con nombre `AAAAMMDD_<código>_NN.jpg`, leyendo la fecha de los metadatos de la
   imagen. Por defecto se elige el expediente al recogerlas; si todas son del mismo día que una visita anotada,
   se propone ese expediente. Asignación por posición, solo si David la pide en la ronda de definición.
4. **Nombres y versiones de entregas.** Según la convención que dé David. Por defecto: registro de entregas del
   expediente (`entregas (id, expediente_id, fecha, descripcion, version, carpeta)`); «Nueva entrega» copia los
   archivos elegidos a `<expediente>/Entregas/vNN_AAAA-MM-DD/` y no toca las anteriores.
5. **Impresos de colegios y ayuntamientos.**
   - PDF rellenables: para cada impreso, un archivo de correspondencias (`impresos/<nombre>.campos.json`: campo del
     PDF → nombre de dato de la ficha, p. ej. `promotor.nombre`). CerenGEST rellena una copia con `pypdf` y la deja
     en la carpeta del expediente. Primer paso de cada impreso: listar sus campos y proponer las correspondencias a
     David.
   - Modelos en Word antiguo (`.doc`): se convierten una vez a `.docx` con huecos de nombre fijo, como las demás
     plantillas.
   - Se ofrecen en «Documento Word / PDF» solo los que correspondan a la categoría del expediente.
   - Si un PDF no tiene campos rellenables, se anota y no se fuerza.
6. **Cajetín de planos.** «Exportar datos para el cajetín»: archivo de texto en la carpeta del expediente con pares
   ETIQUETA = valor, con las etiquetas en mayúsculas y guion bajo (`PROMOTOR_NOMBRE`, `OBRA_PEM`…), y una rutina
   AutoLISP (`extras/cajetin.lsp`) que lo lee y rellena los atributos del bloque. Se prueba con el plano real que
   deje David; sin él, se entrega la exportación y la rutina marcada «sin probar».

## Criterios de aceptación

- Crear un expediente, presupuestar y aceptar deja la carpeta en su sitio con su estructura, en la demo.
- Un correo de prueba con el código en el asunto se propone para su expediente y queda archivado una sola vez.
- Un impreso con campos se genera relleno desde la ficha de un expediente de la demo.
- Lo que dependa de Outlook, Word o AutoCAD y no se haya podido probar se dice en el cierre.

## Fuera de alcance

Enviar correos. Calendario de plazos (P9). Reconocimiento del contenido de las fotos.

## Ideas para después

- Cambiar el nombre de la carpeta del expediente desde la ficha si cambia el título (hoy se queda el del día en que se creó).
- Miniaturas de las fotos que esperan en la entrada, para elegir el expediente viéndolas.
- Leer los .msg que se arrastren a `Correos/Entrada` (sin Outlook) y anotarlos como los archivados desde la pantalla.
