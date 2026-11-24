# P12 · Paneles, informes y móvil

**Objetivo:** ver de un vistazo cómo va el estudio (dinero, trabajo, rentabilidad) y poder consultar y capturar
desde el móvil. Es la «fase 9» del plan original, más la parte de Android de los requisitos.

**Depende de:** P9 y P11 (de ahí salen casi todos los datos). **Desbloquea:** nada.

Leer antes: `docs/requisitos.md`, módulo 10, «Android: captura y consulta» y automatizaciones 16, 17 y 19.

## Reglas

- Los paneles solo leen. Cada cifra se puede abrir hasta sus movimientos.
- Cada panel pertenece a un módulo de permisos; el módulo `paneles` da acceso a la pantalla, y cada bloque exige
  además el módulo del que salen sus datos.
- Gráficos sin librerías: SVG generado en el servidor (barras y líneas sencillas), con tabla de datos al lado.
- El móvil **captura y consulta; no edita la contabilidad** (decisión de los requisitos).

## Ronda de definición con David

1. Qué tres cosas quiere ver primero al abrir el panel.
2. Partes de horas desde Android: ver opciones de la tarea 5 y elegir.
3. Qué informes quiere tener siempre a mano en el móvil.

## Tareas (alcance por defecto)

**El móvil pasa a `P20_movil.md` (19/11/2026):** las tareas 5 y 6 de abajo se hacen allí, con más alcance. Aquí
quedan los paneles, la rentabilidad y los informes en archivo.

1. **Panel del estudio** («Inicio» para los socios): tesorería (saldo y previsión a 3 meses), IVA del trimestre,
   pendiente de cobro por antigüedad, resultado del año frente al anterior, beneficio y saldo de cada socio,
   presupuestos en curso y tasa de aceptación, carga de trabajo de las próximas 8 semanas, obras en marcha y
   plazos próximos.
2. **Rentabilidad.** Por expediente terminado o en curso: honorarios facturados − horas apuntadas × coste hora de
   cada persona ese año − gastos imputados al expediente = margen, en euros y en %; €/h real. Agregado por tipo de
   encargo, por cliente y por procedencia. Función en `cerengest/rentabilidad.py` con pruebas. Aviso en el
   expediente cuando las horas apuntadas superan las rentables.
3. **Estadísticas comerciales.** Aceptación por procedencia y tipo (ya existe), evolución por años, tiempo medio de
   respuesta, importe medio.
4. **Informes en archivo.** Carpeta `<exportaciones>/Informes/<entidad>/` con PDF y Excel que se rehacen con un
   botón y, si se activa en «Este equipo», una vez al día al arrancar: panel del estudio, pendiente de cobro,
   previsión de tesorería, IVA del trimestre, carga de trabajo, obras para la RC. Si esa carpeta está en Dropbox,
   se leen desde el móvil. **Aviso al activar:** esos archivos salen sin el cifrado de CerenGEST.
5. **Partes de horas desde el móvil** (por decidir con David). Opciones a presentar:
   (a) archivo sencillo por persona en `<recibidos>/Entrada/Horas/` (una línea por parte: fecha; expediente;
   horas; nota), que se rellena con cualquier editor del móvil y CerenGEST importa validando;
   (b) página web mínima servida por CerenGEST solo en la red de casa o del estudio (exige abrir el servidor a la
   red local: cambia la regla de «solo 127.0.0.1» y necesita su propia protección);
   (c) aplazarlo. Por defecto, (a).
6. **Captura desde el móvil ya existente.** Documentar en una página de ayuda dentro de la aplicación cómo se
   usan las carpetas de entrada desde el móvil (facturas, fotos de obra, notas de voz) con la aplicación de Dropbox.
7. **Añadidos del 19/11/2026 (comparación con un programa comercial).**
   - **Modo pantalla:** el panel del estudio a pantalla completa, sin menú, que se refresca solo cada pocos minutos,
     para dejarlo en un monitor. Solo con la sesión abierta en ese equipo; sin cifras económicas si el usuario no
     tiene esos módulos.
   - **Producción y carga:** si P18 está hecha, el panel añade lo producido frente a lo facturado por mes, la obra
     en curso y las tareas vencidas por persona. Si P19 está hecha, el importe ponderado de las oportunidades.

## Criterios de aceptación

- Cada cifra del panel coincide con la pantalla de detalle de la que sale (pruebas que comparan ambas).
- La rentabilidad de un expediente de la demo se comprueba a mano.
- Un usuario sin permiso de contabilidad no ve ninguna cifra económica en el panel.
- Suite completa en verde.

## Fuera de alcance

Paneles configurables por el usuario. (El acceso desde el móvil, en `P20_movil.md`.)

## Estado (23/11/2026)

**Hecha** (rama `p12-paneles`, sin migración: el esquema sigue en M64): tareas 1, 2, 3, 4 y el modo pantalla de la
tarea 7. Ver «P12» en `docs/decisiones.md`. **No hechas a propósito:** las tareas 5 y 6 (móvil, en `P20_movil.md`) y
la segunda mitad de la tarea 7 (producción y carga, oportunidades), que depende de P18 y P19: cuando se hagan, cada
una añade su bloque al panel (`panel.py` y `_panel.html`).

**24/11/2026 (P18):** hechos los bloques «Producción frente a facturado» y «Tareas» (abiertas y vencidas por persona).
Queda el importe ponderado de las oportunidades, para P19.

**24/11/2026 (P19):** hecho el bloque «Oportunidades» (por etapa, con el ponderado y su mes de decisión prevista;
exige `honorarios`, y sin cifras en el modo pantalla). La tarea 7 queda completa.

## Ideas para después

- PDF directo de los informes en archivo (hoy se imprime desde el navegador): pide Word en cada arranque o una
  librería nueva.
- Filtro por año en «Rentabilidad» (hoy: en curso, terminados o todos, de siempre).
- Exportar a Excel las estadísticas comerciales.
- Elegir qué informes se rehacen cada día, y rehacer con ellos la hoja del día de P20.
- Colores propios para más de cuatro personas en el gráfico de carga de trabajo (hoy se repiten).
- Juntar en un módulo sin Flask los formatos de euros, fechas y números (hay copias en la web, la hoja del día, el
  panel y los informes en archivo).
- Intervalo del modo pantalla configurable (hoy, 5 minutos fijos).
- La demo de pruebas del navegador (`.claude/pruebas/demo_pruebas.py`) usa el `equipo.json` de verdad: darle uno
  propio, como hacen las pruebas, para poder pulsar en ella los botones que guardan ajustes del equipo.
