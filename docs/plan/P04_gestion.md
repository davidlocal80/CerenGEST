# P4 · Gestión: expedientes, clientes y documentos

**Objetivo:** terminar el bloque «Gestión» de la revisión de David del 15–16/11/2026.

**Depende de:** P3 (personas del estudio y responsable del expediente). **Desbloquea:** P8 y P9.

Leer antes: `docs/decisiones.md`, secciones «Ficha de datos generales del expediente», «Tipo de encargo y plantillas
del estudio», «Revisión a fondo de David» (bloque Gestión) y «Respuestas de David (16/11/2026)».

## Estado de partida

- Alta de clientes que conserva lo escrito e identificadores extranjeros: hecho (commit f46e80f, M26).
- `expedientes.procedencia` es un texto libre (`expedientes.html`, campo «Procedencia»).
- Ficha de datos generales: campos en `campos_ficha` (bloques emplazamiento, obra, urbanismo, propio), valores en
  `expediente_datos (expediente_id, campo, fase, valor)` con historial por fase (básico, ejecución, final de obra) y
  selector de fase en `expediente.html`. Incluye coordenadas UTM. Todos los expedientes enseñan todos los bloques y
  el bloque «Promotores».
- Hitos de facturación: se crean al aceptar el presupuesto (`presupuestos.aceptar`) y se listan en el expediente; no
  se editan allí.
- Plantillas Word en `plantillas/`: `presupuesto.docx`, `hoja_encargo.docx`, `proforma.docx`, generadas por
  `cerengest/plantillas_ejemplo.py` si faltan. Datos del estudio en `metadatos` (un solo epígrafe `iae`).
- Modelos de autopromoción del estudio: `impresos/E20_089_PBE…xlsx`, `E25_009_PBE…xlsx`, `E25_067_PBE…xlsx`,
  `E25_075_PBE…xlsx`.
- No hay bloc de notas, ni buscador general, ni consulta al Catastro.

## Tareas

1. **Procedencia como lista.** Tabla `procedencias (codigo PRIMARY KEY, nombre, activa, orden)` con ids fijos.
   Lista de partida: cliente anterior, recomendación, web, colegio, otro estudio, administración, concurso,
   inmobiliaria, otro. La migración añade a la lista los textos distintos que ya existan en expedientes (sin
   duplicar por mayúsculas o tildes) y deja `expedientes.procedencia` con el nombre de la lista. En el alta y en la
   cabecera del expediente: desplegable más «Otra…», que añade a la lista. Se edita en «Datos del estudio» (añadir,
   renombrar, dejar de ofrecer), igual que las categorías de encargo. Las estadísticas de presupuestos no cambian.
2. **Ficha según el tipo de encargo.**
   - `categorias_encargo` gana tres casillas editables en «Datos del estudio»: `con_promotor`, `con_obra`,
     `con_urbanismo`. De partida: Edificación y Licencias, las tres; Urbanismo, promotor y urbanismo; el resto,
     ninguna.
   - Sin `con_promotor`, el expediente enseña solo «Cliente» (no el bloque de promotores ni representante). Sin
     `con_obra` o `con_urbanismo`, esos bloques de la ficha no se pintan (los datos que hubiera se conservan).
   - Coordenadas UTM fuera: `campos_ficha` gana `activo` y los dos campos UTM quedan inactivos (no se borran valores).
   - Un expediente sin categoría enseña todo, como hoy.
3. **Ficha única con versiones.**
   - Desaparece el selector de fase. Los valores vigentes son los de `fase = ''`.
   - Migración de lo que haya por fase: para cada campo con valores en fases, el vigente pasa a ser el de la fase
     más avanzada que tenga valor (final de obra > ejecución > básico) si no hay ya uno general.
   - Versiones, como los presupuestos: tabla `ficha_versiones (id, expediente_id, version, fecha, motivo, datos)`
     con una foto en JSON de todos los valores. Botón «Guardar versión de la ficha» (pide motivo: «Proyecto básico»,
     «Proyecto de ejecución»…). La migración crea una versión por cada fase que tuviera datos. En el expediente,
     lista de versiones con sus diferencias respecto a la vigente.
   - `expedientes.ficha(con, id, fase="")` conserva la firma; `fase` se ignora. Las plantillas reciben los valores
     vigentes. Opción en «Documento Word / PDF»: generar con una versión anterior de la ficha.
4. **Hitos de facturación en el expediente.**
   - En el bloque «Hitos de facturación» del expediente: cambiar nombre, porcentaje e importe de los hitos
     pendientes, añadir y quitar. Los facturados no se tocan. Aviso (no bloqueo) si la suma no coincide con la base
     del presupuesto aceptado.
   - Un expediente sin presupuesto aceptado puede tener hitos escritos a mano (importe sin porcentaje).
   - La hoja de encargo los recibe como `hitos` (nombre, %, importe, IVA y total de cada pago). Actualizar
     `plantillas_ejemplo.py` y documentar en `docs/decisiones.md` el bucle que debe llevar la plantilla propia del
     estudio.
5. **Bloc de notas del expediente.**
   - Tablas `notas_expediente (id, expediente_id, fecha, clase, texto, usuario_id, creado, modificado)` con clase en
     (reunión, llamada, visita, correo, nota) y `notas_adjuntos (id, nota_id, archivo, clase, transcripcion)` con
     clase en (imagen, audio, documento).
   - Archivos en `<carpeta del expediente>/Notas/`, con nombre `AAAAMMDD_<código>_nota_NN.ext`. Extensiones:
     jpg, jpeg, png, webp, heic, pdf, mp3, m4a, wav, ogg. Límite 40 MB.
   - Pantalla: pestaña «Notas» en el expediente, de la más reciente a la más antigua, con alta rápida (fecha de hoy,
     clase, texto, adjuntos). Las notas se corrigen; no se borran (se pueden marcar «anulada»).
   - **Audio:** se guarda y se puede escuchar. La transcripción automática queda pendiente de una decisión (ver
     abajo); mientras, la nota tiene un campo «Resumen de lo hablado» que se escribe a mano.
6. **Datos del cliente a la vista.** La ficha del tercero gana bloques (solo lectura) con sus expedientes,
   presupuestos (estado e importe), facturas y cobros pendientes, y proformas. Respetar los permisos de P2: cada
   bloque solo se pinta si el usuario tiene el módulo.
7. **Buscador general.** Caja en la cabecera de todas las pantallas: busca en expedientes (código, título,
   emplazamiento), clientes y proveedores (nombre, NIF, población), presupuestos y facturas (número). Sin tildes ni
   mayúsculas, como `terceros.buscar`. Resultados agrupados; solo de los módulos y expedientes que el usuario puede
   ver.
8. **Consulta al Catastro.** Botón «Traer del Catastro» junto a la referencia catastral: consulta el servicio web
   público de datos no protegidos de la Sede del Catastro con la referencia, a petición, y propone dirección,
   municipio, provincia, uso, superficie construida y año, que la persona acepta campo a campo. Antes de programar,
   leer la documentación vigente del servicio y probar con una referencia de un edificio público. Sin red, error en
   llano. En pruebas, la respuesta se simula con un XML guardado.
9. **Cuadro de costes de autopromoción.**
   - Estudiar los cuatro Excel de `impresos/` y reproducir su estructura: parcela e impuestos de la compra, PEM
     (traído de la estimación del expediente), IVA de la obra (10 %), honorarios (del presupuesto, más los de otros
     técnicos), licencia e ICIO (2–4 % del PEM), enganches, registro y notaría, seguro decenal (0,5 % del PEM),
     AJD de la obra nueva (1,5 %), y total. Porcentajes editables en cada cuadro, con esos valores de partida.
   - Se guarda por expediente con versiones (`autopromocion (id, expediente_id, version, fecha, datos, creado)`).
   - Salidas: pantalla y documento Word/PDF con plantilla (`autopromocion.docx`, creada en `plantillas_ejemplo.py`).
   - Antes de programar, enseñar a David la lista de partidas deducida de los Excel.
10. **Varios epígrafes del IAE y CNAE.** Tabla `actividades_estudio (id, clase, codigo, descripcion, principal)`
    con clase en (iae, cnae), editable en «Datos del estudio». El principal de cada clase es único. `metadatos.iae`
    sigue existiendo y vale siempre el IAE principal (lo usan los modelos): se actualiza al cambiarlo.
11. **Plantillas que falten.** Solo las que tengan modelo en `impresos/` o `plantillas/` cuando se haga la fase:
    hoja de representación ante el Ayuntamiento y autorización para ITE y CEE. Cada una: plantilla Word con huecos
    de nombre fijo y entrada en la lista de documentos del expediente. Si no hay modelo, no se inventa: se anota.

## Esquema

Una o dos migraciones (las siguientes libres) con todo lo anterior. Los datos iniciales, con identificador fijo.

## Criterios de aceptación

- Un expediente de categoría «CEE» enseña solo cliente y datos generales; uno de «Edificación», todo.
- Tras migrar la demo, ningún valor de ficha se ha perdido: está vigente o en una versión.
- Un hito editado en el expediente sale en la hoja de encargo generada.
- El buscador general encuentra un expediente por parte de su dirección y no enseña nada de módulos sin permiso.
- Suite completa en verde; pantallas nuevas en `test_todas_las_pantallas`.

## Pendiente de confirmar

- **Transcripción del audio.** David pidió que se transcriba con Claude, a petición y avisando de que sale del
  ordenador. Antes de programarlo hay que comprobar en la documentación vigente de la API si admite audio. Si no lo
  admite, proponer a David las alternativas (transcripción local con un modelo instalado en el equipo, o dejarlo en
  resumen escrito a mano) y no instalar nada sin su visto bueno.
- Casillas de partida de cada categoría (tarea 2) y lista de procedencias (tarea 1): David las ajusta en pantalla.

## Fuera de alcance

Carpetas automáticas por tipo de encargo, correos y fotos (P8). Checklists y plazos (P9). Cajetín de AutoCAD (P8).

## Ideas para después

(vacío)
