# P4 · Gestión: expedientes, clientes y documentos

**Objetivo:** terminar el bloque «Gestión» de la revisión de David del 15–16/11/2026.

**Depende de:** P3, P3B y P3C (expediente en bloques, ficha única, superficies y hitos con plazo). **Desbloquea:** P8 y P9.

> 17/11/2026: las tareas 2, 3 y 4 se han llevado a P3B y P3C por la petición de David de ordenar expedientes, calculadora y PEM. Lo que queda aquí se pinta dentro de los bloques del expediente de P3B (notas en «Datos», datos del cliente en su ficha). El cuadro de autopromoción (tarea 9) toma el PEM de «Superficies y usos» (P3C).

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
2. *(Pasa a P3B, tarea 3: ficha según el tipo de encargo.)*
3. *(Pasa a P3B, tarea 3: ficha única con versiones.)*
4. *(Pasa a P3C, tarea 4: hitos de facturación editables en el expediente, ahora con plazo y horas.)*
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

- Un hito editado en el expediente (P3C) sale en la hoja de encargo generada.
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

- Bloc de notas: transcribir el audio (pendiente de decidir cómo; ver «Pendiente de confirmar»).
- Catastro: buscar también por dirección cuando no se sepa la referencia.
