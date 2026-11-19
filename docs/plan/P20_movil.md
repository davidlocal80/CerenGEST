# P20 · Acceso desde el móvil

**Objetivo:** cumplir lo que los requisitos iniciales piden para el móvil (capturar y consultar desde Android) y
decidir con David hasta dónde llega: carpetas e informes, una web para el teléfono, o una aplicación que funcione
sin conexión.

**Por qué tiene fase propia:** el acceso desde el móvil **está en el esquema inicial** (`docs/requisitos.md`:
«Equipos: PCs con Windows y móviles Android», «Android: captura y consulta», partes de horas y fotos desde el
móvil, informes legibles desde el móvil). En el plan estaba repartido en dos tareas de P12 con un alcance mínimo, y
el 19/11/2026 se anotó por error «aplicación nativa para el móvil» entre lo descartado. No está descartado nada:
la forma de hacerlo es una decisión de David, y esta fase la prepara.

**Depende de:** P2 (usuarios y permisos) y P6 parte B (equipos con acceso limitado: el móvil es uno más).
P8 y P9 ya hechas (fotos, diario de obra). **Desbloquea:** nada. Sustituye a las tareas 5 y 6 de P12.

Leer antes: `docs/requisitos.md`, «Android: captura y consulta» y automatizaciones 7 y 8; `docs/decisiones.md`,
secciones de P6 parte B, P8, P9, P13 (registro de jornada) y P17 (Google Calendar); `cerengest/sync_limitado.py`,
`sync_paquetes.py`, `fotos.py`, `recibidos.py`, `jornada.py`.

## Lo que pedían los requisitos y cómo está hoy (19/11/2026)

| Necesidad desde el móvil | Requisito inicial | Hoy |
|---|---|---|
| Fotografiar facturas y tiques | Escáner de Dropbox a la carpeta de entrada | Hecho (bandeja de recibidos, carpeta Entrada) |
| Fotos de obra al expediente | Subir a la carpeta de entrada; el programa las asigna | Hecho (P8), eligiendo el expediente al recogerlas |
| Chats y audios de WhatsApp | — | Hecho (P8: chats exportados) |
| Partes de horas | Formulario que deja un archivo en Dropbox | **Sin hacer** |
| Registro de jornada (fichar) | Herramienta por decidir | **Sin hacer** desde el móvil (sí en el PC, P13) |
| Nota de voz + fotos → acta de visita | Claude redacta el acta | **A medias:** el acta existe (P9); el audio no se transcribe |
| Consultar ingresos, gastos y facturas | Informes PDF y Excel en Dropbox | **Sin hacer** (P12, informes en archivo) |
| Agenda y avisos | — | Hecho por Google Calendar y archivo de calendario (P17), sin probar con una cuenta real |
| Emitir una factura | Aplicación de la AEAT desde el navegador del móvil | Fuera de CerenGEST, como estaba previsto |
| Diario de obra a pie de obra | — (añadido en P9) | **Sin hacer** desde el móvil |
| Editar la contabilidad | Expresamente no | No se hará |

Los requisitos añadían: para editar desde el móvil «haría falta una aplicación web, que queda como evolución
posible».

## Decidido por David (19/11/2026): A ahora y C después

- **Parte 1 (camino A)** se hace ya: no depende de nada nuevo.
- **Parte 2 (camino C)** se hace después y empieza por su prototipo, que David aprueba antes de construir pantallas.
- El camino B (web en la red del estudio) queda descartado: no funciona en la obra.
- Una aplicación de tienda solo se reconsidera si el camino C se queda corto.

## Los tres caminos que se valoraron

| | A · Carpetas e informes | B · Web para el teléfono en la red del estudio | C · Aplicación que funciona sin conexión |
|---|---|---|---|
| Qué es | Lo previsto al principio: el móvil deja archivos en Dropbox y lee informes | El PC con CerenGEST sirve unas pantallas reducidas al navegador del móvil, solo en la wifi del estudio o de casa | Una aplicación web instalable en el móvil (icono propio, sin tienda) con una copia cifrada de lo suyo, que sincroniza por Dropbox como un equipo más |
| Funciona en la obra | Captura sí (se sube al volver a tener red); consulta, lo último generado | **No** (fuera de la wifi no hay acceso) | **Sí**, también sin cobertura; sincroniza al recuperarla |
| Qué permite | Fotos, facturas, horas por archivo, informes | Horas, fichar, tareas, agenda, consulta en vivo | Horas, fichar, diario de obra con fotos, tareas, agenda, consulta de sus expedientes |
| Seguridad | La de hoy; los informes salen sin cifrar | Abre el servidor a la red local: contraseña, emparejamiento del teléfono y cifrado de la conexión | La de un equipo con acceso limitado (P6 B): solo las claves de sus módulos y expedientes; si se pierde el móvil, se le retira el acceso |
| Trabajo | Poco | Medio | Mucho: es otro programa, con su propio cifrado y sincronización |
| Encaje con el diseño | Total | Rompe la regla «solo 127.0.0.1» (con protección propia) | Total: el móvil es un equipo limitado más |

Recomendación: **A ahora y C después.** A cubre lo prometido con poco trabajo. C es la única que sirve a pie de
obra y a un colaborador con su móvil; B queda a medio camino y no funciona donde más falta hace. Una aplicación
de tienda (Android nativa) haría lo mismo que C con más trabajo y más mantenimiento; solo tendría sentido si C se
queda corta.

## Ronda de definición con David (antes del plan de la fase)

1. ~~Qué camino~~ Respondido: A ahora y C después.
2. Qué quiere hacer **de verdad** desde el móvil, por orden: horas, fichar, fotos, diario de obra, tareas, consultar
   cobros…
3. Quién lo usará: socios, empleados, colaboradores externos.
4. Para C: dónde se aloja la aplicación (solo sus archivos de programa, sin ningún dato): el dominio del estudio u
   otro sitio estático.
5. Si los socios quieren ver cifras económicas en el móvil o solo gestión y obra.

## Parte 1 · Carpetas e informes (camino A)

1. **Partes de horas por archivo.** En `<recibidos>/Entrada/Horas/`, un archivo por persona y mes
   (`horas_<usuario>_AAAA-MM.txt`), una línea por parte: `fecha; expediente o actividad; horas; nota`. CerenGEST
   genera cada mes el archivo vacío con la lista de expedientes abiertos de esa persona al principio, como ayuda.
   Al recoger: valida cada línea, propone los partes, enseña los errores con su línea y no duplica lo ya importado
   (clave: persona, fecha, expediente, horas y nota). Nunca apunta sin que la persona lo confirme.
2. **Fichaje por archivo.** Mismo sistema para el registro de jornada (`jornada_<usuario>_AAAA-MM.txt`: fecha;
   entrada; salida; pausa), respetando que el registro no se borra: una corrección deja la anterior en el historial.
3. **Notas de voz y fotos de una visita.** Carpeta `Entrada/Visitas/`: lo que se deje allí se recoge como entrada
   del diario de obra (clase «visita») del expediente que se elija, con sus fotos y su audio adjuntos. La
   transcripción del audio sigue pendiente de la decisión de P4.
4. **Informes para consultar** (lo que era la tarea 4 de P12 si no está hecha): carpeta
   `<exportaciones>/Informes/<entidad>/`, rehechos con un botón o una vez al día. Para el móvil, además, una
   **hoja del día** en un solo archivo HTML sin conexión (agenda de hoy y de la semana, tareas, plazos, encargos
   en curso y, solo para socios que lo activen, saldo y cobros pendientes). Aviso al activar: salen sin el cifrado
   de CerenGEST, así que por defecto **sin cifras económicas**.
5. **Guía dentro de la aplicación:** una página «Desde el móvil» con los pasos de cada cosa y un código QR a cada
   carpeta compartida.

## Parte 2 · Aplicación que funciona sin conexión (camino C)

Elegida por David para después de la parte 1. **Primer paso obligado: un prototipo** que demuestre lo más difícil antes de
construir pantallas, y que David aprueba:

- Aplicación web instalable, hecha con HTML y JavaScript sin dependencias de terceros, servida como archivos
  estáticos. No contiene ni recibe datos del estudio por ese canal.
- El móvil se da de alta como **equipo con acceso limitado** (P6 B): pide acceso con un código de comprobación,
  un socio lo aprueba y recibe su paquete con las claves de sus módulos y expedientes. Los socios también entran
  así desde el móvil: sin la clave maestra en el teléfono.
- Guarda su copia cifrada en el almacenamiento del navegador y **lee y escribe los diarios en Dropbox** con el
  permiso mínimo que Dropbox permita (idealmente, solo la carpeta de sincronización de la entidad). Mismo formato de
  diario, mismas firmas y las mismas comprobaciones que un equipo de escritorio.
- El prototipo debe probar, con pruebas automáticas contra el código de Python: descifrar un paquete de acceso,
  leer líneas del diario, escribir una línea que un equipo de socio acepte, y que una línea fuera de sus permisos
  sea rechazada.
- Clave del teléfono protegida con el bloqueo del dispositivo; cierre por inactividad; «He perdido el móvil» en
  Usuarios → Equipos retira el acceso (cambio de época de sus compartimentos).

Después del prototipo, por este orden y cada una con su visto bueno: partes de horas y fichar; agenda y tareas;
diario de obra con fotos (las fotos van a la carpeta de entrada, no al diario cifrado); consulta de sus
expedientes, plazos y trámites; y, solo para socios, consulta de cobros pendientes y saldos.

**Lo que no hará en ningún caso:** apuntar contabilidad, presentar impuestos, nóminas, ni tener la clave maestra.

## Esquema

Parte 1: sin tablas nuevas salvo el registro de archivos importados (`importaciones_movil`: archivo, línea, huella,
resultado). Parte 2: ninguna tabla nueva en la base de escritorio; el móvil usa las de sus módulos.

## Criterios de aceptación

- Parte 1: un archivo de horas con diez líneas, dos de ellas mal, importa ocho partes tras confirmarlo, explica las
  dos y no duplica nada al volver a recogerlo. La hoja del día se abre en el móvil sin conexión.
- Parte 2 (prototipo): las cuatro pruebas del prototipo en verde y demostración a David con un teléfono real.
- En ningún camino un usuario ve desde el móvil algo que no pueda ver en el escritorio.

## Fuera de alcance

Editar la contabilidad desde el móvil. Aplicación publicada en una tienda (se reconsidera si el camino C se queda
corto). iPhone como objetivo (el camino C debería funcionar, pero se prueba en Android, que es lo que usan).

## Estado (19/11/2026)

Parte 1 **hecha** (rama `p20-movil`, M62): ver «P20, parte 1» en `docs/decisiones.md`. De la tarea 4 solo se ha hecho
la hoja del día; los demás informes en archivo siguen en P12. De la tarea 5, la guía sin los códigos QR.
Parte 2 **pendiente**, sin empezar.

## Ideas para después

- Códigos QR a cada carpeta compartida en «Desde el móvil» (necesita una librería para generarlos: consultarlo).
- Tipo de trabajo (imprevisto, viaje) como quinto dato opcional de la línea de horas.
- Rehacer la hoja del día sola una vez al día al abrir CerenGEST (hoy, solo con el botón).
