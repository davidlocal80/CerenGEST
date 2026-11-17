# P3B · Expediente en bloques, navegación que no se pierde y permisos de empleados

**Objetivo:** ordenar la pantalla del expediente y los arreglos de manejo que David pidió el 17/11/2026 tras revisar
P3: el expediente en tres bloques con un resumen arriba, que ningún botón saque de la pantalla o la mande arriba,
que empleados y colaboradores vean solo lo suyo, y varios arreglos sueltos (proformas, proveedores, Verifactu,
costes indirectos).

**Depende de:** P3. **Desbloquea:** P3C (superficies, usos, PEM y plazos), que a su vez desbloquea P4.

Leer antes: en `docs/decisiones.md`, «P2: usuarios, permisos…», «P3: calculadora C3–C7…» y «Peticiones de David del
17/11/2026 (expedientes, calculadora y PEM)».

## Petición de David (17/11/2026), lo que toca a esta fase

- Expedientes por bloques: **Datos** (promotores, técnicos, datos generales de ubicación), **Presupuestos y
  facturación**, y **Planificación** (horas, Gantt del expediente, fecha límite y permisos de acceso). Los botones de
  rellenar e imprimir plantillas, fuera de esos bloques, en un **resumen inicial** con los datos clave.
- Cualquier botón de acción deja en la **misma visualización**, con el aviso de éxito o error arriba.
- Proformas: hoy, creadas desde Facturación, sacan al expediente. Crearlas **solo desde Facturación**.
- Empleados y colaboradores: del expediente, **solo datos generales, horas y planificación, y agenda**.
- Proveedores: alta desde el desplegable si no existe (como los clientes). **Clientes y proveedores separados** en
  los desplegables.
- Enlace directo a la aplicación **VERI\*FACTU** de la AEAT desde la página de facturas.
- **Costes indirectos editables por año** como el resto.

## Estado de partida

- `expediente.html` es una sola página larga: cabecera (tipo, estado, responsable, entrega), Promotores, Técnicos,
  Quién puede verlo, Presupuestos, Hitos, Proformas, Documentos, Horas, Apuntar horas, Ficha de datos generales
  (con selector de fase) y Movimientos contables. Partes ocultas según módulo (P2).
- `volver()` (`web/__init__.py`) redirige al `Referer`: la página se recarga arriba del todo (se pierde el
  desplazamiento y el `#ancla`). Hay unas 50 llamadas a `redirect(url_for(...))` que llevan a otra pantalla; algunas
  sacan de donde se estaba (p. ej. `proforma_crear` → expediente).
- Proformas: «Nueva proforma» en el expediente y en Facturas (`proforma_elegir`); ambas acaban en el expediente.
- `_buscador.html` admite `tipo` (clientes / proveedores) y `nuevo` (alta). En operaciones, el tipo sale de la
  etiqueta del campo y el alta solo está en la bandeja de recibidos; en el expediente (promotores) no hay filtro.
- Perfiles de partida (`usuarios.PERMISOS_DE_PERFIL`): empleado con expedientes 2, clientes 2, documentos 2, obra 2,
  horas 2, honorarios 1; colaborador con obra 2, expedientes 1, documentos 1, horas 2 (solo asignados).
  La planificación (P3) está en el módulo `honorarios`.
- Coste hora (P3): un año que hereda los costes de otro se ve **de solo lectura** hasta pulsar «Copiar del año
  anterior». Por eso David no ha visto que los indirectos se editan por año.

## Tareas

1. **No perder la visualización (directa, va primero porque la usan todas).**
   - `formularios.js`: antes de enviar un formulario `POST`, guarda en `sessionStorage` la dirección (ruta + `?…`) y
     el desplazamiento vertical; al cargar la página, si la dirección coincide, vuelve a esa posición. Así funciona
     para todas las pantallas sin tocarlas.
   - Los avisos (`flash`) se pintan en una franja fija arriba de la ventana (visible aunque se vuelva a media
     página), que se puede cerrar.
   - Revisar las ~50 redirecciones a otra pantalla: tras una acción se vuelve a la pantalla de la que se envió
     (`volver()`), salvo cuando la acción crea algo con pantalla propia (un presupuesto nuevo, una operación) o lo
     borra. Lista de las que cambian en el commit.
   - Regla nueva en `convenciones.md` («Web»): «Tras un `POST`, `volver()` a la misma pantalla y bloque».
   - Prueba: para un `POST` de cada módulo, con `Referer` de una pantalla con `?bloque=…`, la respuesta redirige a
     esa misma dirección.
2. **Expediente en bloques.**
   - Arriba, **Resumen** (siempre visible): código, título, cliente, categoría, estado, responsable, próxima entrega
     (en P3C, la del próximo hito), importe aceptado, facturado y cobrado (si se tiene contabilidad), horas
     apuntadas frente a presupuestadas, y los botones de **documentos** (rellenar e imprimir plantillas).
   - Tres bloques como pestañas (`?bloque=datos|presupuestos|planificacion`, sin JavaScript; el bloque abierto se
     conserva al volver de una acción):
     - **Datos:** promotores, técnicos, emplazamiento, ficha de datos generales (en P3C, «Superficies y usos»).
     - **Presupuestos y facturación:** presupuestos, hitos de facturación, proformas (solo la lista, con enlace a
       Facturación), facturas y cobros del expediente, costes y movimientos contables.
     - **Planificación:** horas (apuntar y lista), fecha límite y opciones de planificación del expediente (las del
       formulario de P3), Gantt del expediente (sus semanas, con la escala de P3) y «Quién puede verlo».
   - Cada bloque solo se pinta si el usuario tiene su módulo (tarea 4). Si no tiene ninguno, se ve solo el resumen
     y «Datos».
3. **Ficha única, sin fases** (sale de P4, tarea 3, porque David se queja de que se pide en cada fase).
   Desaparece el selector de fase; valores vigentes en `fase = ''`; migración que lleva a vigente el valor de la
   fase más avanzada y guarda una versión por fase con datos (`ficha_versiones`), con «Guardar versión de la ficha»
   y la lista de versiones con diferencias. Lo escrito en P4 para esta tarea vale tal cual; se borra de P4.
   Con esto se va también la ficha según el tipo de encargo (P4, tarea 2), que decide qué bloques de Datos se
   pintan: se hace aquí también y se borra de P4.
4. **Permisos de empleados y colaboradores.**
   - La planificación pasa del módulo `honorarios` al módulo `horas`, cuyo nombre visible pasa a «Horas y
     planificación» (el código no se renombra: ver «Módulos de permisos» en `convenciones.md`).
   - Perfiles de partida nuevos (propuesta; ver «Pendiente de confirmar»):
     - empleado: expedientes 2, horas 2, obra 2 (y agenda cuando exista, P17); clientes, documentos y honorarios 0.
     - colaborador: expedientes 1, horas 2, obra 2; solo sus expedientes asignados.
   - Con expedientes y sin honorarios ni contabilidad, el expediente enseña el resumen sin importes, «Datos» y
     «Planificación»; nunca presupuestos, facturación, documentos ni la carpeta del expediente (P8).
   - Migración de permisos: solo para los usuarios cuyos permisos sigan siendo los de partida de su perfil (como M30
     con los valores de partida); los ajustados a mano no se tocan. Actualizar `ESPERADO` en `test_permisos.py`.
5. **Proformas solo desde Facturación.** Se quita «Nueva proforma» del expediente (queda la lista con enlace).
   Desde «Facturas»: elegir expediente → proforma → al guardar, vuelve a Facturas con el aviso. Editar o anular
   una proforma desde su pantalla vuelve a donde se abrió.
6. **Clientes y proveedores en los desplegables (directa).**
   - Cada uso de `buscador_tercero` declara su `tipo`: promotores y clientes → `clientes`; gastos, recibidos y
     costes → `proveedores`. En operaciones, el tipo se declara en el `Campo(...)` de `operaciones.TIPOS` (no por la
     etiqueta).
   - `nuevo=True` en todos los de proveedores, como en clientes: si no hay ninguno con ese nombre, «Dar de alta
     “…”» crea el proveedor (nombre y, opcional, NIF) y lo deja elegido.
   - Un tercero que sea cliente y proveedor sale en los dos.
7. **Enlace a VERI\*FACTU (directa).** En «Facturas emitidas», botón «Abrir la aplicación de facturación de la
   AEAT» que abre en otra pestaña la dirección vigente de la sede (comprobarla al hacer la tarea y dejarla en
   `metadatos` editable en «Datos del estudio», por si cambia). Solo es un enlace: no se envía nada.
8. **Costes del año editables sin pasos de más (directa).** En el bloque «Coste hora de {año}», un año que hereda
   se ve **editable** con los valores heredados; al guardar el primer cambio, CerenGEST copia antes todas las filas
   del año de origen (directos e indirectos) y aplica el cambio, con el aviso «Copiados los costes de {año origen} a
   {año}». Se quita la restricción de `_exigir_anio_propio` en ese caso. «Copiar del año anterior» sigue existiendo.

## Esquema

Una migración (la siguiente libre): `ficha_versiones`, `campos_ficha.activo`, las casillas de
`categorias_encargo` de P4 tarea 2 y el ajuste de permisos de partida. Nada más.

## Criterios de aceptación

- En el expediente de la demo, guardar un parte de horas, cambiar el estado o añadir un técnico deja la pantalla en
  el mismo bloque y a la misma altura, con el aviso arriba.
- Entrando como «ana» (empleada) en un expediente: resumen sin importes, «Datos» y «Planificación»; ni
  presupuestos, ni facturación, ni documentos, ni por dirección escrita (403/404).
- Crear una proforma desde Facturas deja en Facturas.
- En «Gasto con factura», escribir un proveedor que no existe permite darlo de alta sin salir; no salen clientes.
- Suite completa en verde; `test_todas_las_pantallas` recorre los tres bloques.

## Pendiente de confirmar

- Perfiles de partida de la tarea 4 (sobre todo si el empleado mantiene «documentos» para generar plantillas y si
  ve los clientes).
- Si el colaborador ve los datos generales en consulta (1) o los edita (2).

## Fuera de alcance

Superficies, usos y PEM, y plazos por hitos (P3C). Rediseño visual (David traerá bocetos).

## Ideas para después

(vacío)
