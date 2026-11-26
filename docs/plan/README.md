# Plan de trabajo de CerenGEST (16/11/2026)

Este plan reúne todo lo previsto en `docs/decisiones.md` y en `docs/requisitos.md`, más las mejoras de la
revisión crítica del 16/11/2026 (seguridad, robustez y ampliaciones). Está escrito para que una sesión de trabajo
nueva, sin contexto previo, pueda hacer una fase entera sin preguntar lo que ya está decidido.

- **Qué manda:** si este plan y `docs/decisiones.md` se contradicen, manda lo más reciente con fecha. Las decisiones
  de David nunca se cambian sin preguntarle.
- **Qué no es:** no es un registro de lo hecho. Lo hecho se anota en `docs/decisiones.md` (como hasta ahora) y en la
  tabla de estado de abajo.

## Cómo trabajar una fase (léelo siempre antes de empezar)

1. Lee, en este orden: `CLAUDE.md`, este archivo, `docs/plan/convenciones.md` y el archivo de la fase.
   De `docs/decisiones.md` y de `docs/requisitos.md` (copia local del documento de requisitos) lee solo las
   secciones que la fase cite.
2. Comprueba el punto de partida: `git status`, `git log --oneline -5` y las pruebas rápidas (ver convenciones).
   Si algo del «Estado de partida» de la fase ya no es cierto, dilo antes de seguir.
3. Una fase = una rama `pNN-nombre` creada desde la rama en la que esté el trabajo vigente. Una tarea numerada de
   la fase = un commit (o pocos). No se sube ni se fusiona nada sin que David lo pida.
4. Antes de escribir código, **propón a David el plan de la fase en 10–20 líneas** (qué tareas, en qué orden, qué
   migración de esquema, qué pantallas cambian) y espera su visto bueno. Es la regla de `CLAUDE.md`. Las tareas
   marcadas «directa» en la fase no necesitan ese paso: son arreglos acotados.
5. Haz las tareas en el orden escrito. Cada tarea termina con: pruebas nuevas en verde, pruebas rápidas en verde y,
   si cambia una pantalla, comprobación en el navegador con la demo de pruebas.
6. No amplíes el alcance. Lo que se te ocurra y no esté en la fase va a «Ideas para después» al final del archivo
   de la fase, en una línea.
7. Si una tarea depende de una respuesta de David o de la asesoría que aún no existe, usa el **valor por defecto**
   que indica la fase, déjalo configurable y anótalo en «Pendiente de confirmar». No te pares por eso.
8. Al cerrar la fase: suite completa en verde, sección nueva en `docs/decisiones.md` con lo hecho (fecha, esquema
   Mnn, decisiones tomadas), tabla de estado de este archivo actualizada y resumen a David con lo que queda sin
   verificar.

## Orden y estado

Carril funcional (lo que David pidió, en su orden: calculadora → gestión → contabilidad) y carril de base
(seguridad, claves y sincronización). El orden por defecto es el de la tabla. Hay dos hitos que no se pueden saltar:

- **Hito A · datos reales en un equipo:** exige P0, P1, P2 y P5 hechas.
- **Hito B · dos equipos de socios:** exige además P6, parte A.
- **Hito C · un colaborador externo en su propio equipo:** exige además P6, parte B.

| Fase | Archivo | Qué es | Depende de | Estado |
|---|---|---|---|---|
| P0 | `P00_higiene.md` | Dependencias, pruebas rápidas, registro de errores, arreglos sueltos | — | hecha (17/11/2026) |
| P1 | `P01_seguridad_web.md` | Sesión de la web local, cabeceras, subidas, lector | P0 | hecha (17/11/2026) |
| P2 | `P02_usuarios_permisos.md` | Usuarios, permisos por módulo y por expediente, historial de cambios | P1 | hecha (17/11/2026) |
| P3 | `P03_calculadora.md` | Calculadora C3–C7: personas del estudio, coste hora, registro, planificación | P0 | hecha (17/11/2026) |
| P3B | `P03B_expediente_navegacion.md` | Expediente en bloques con resumen, no perder la pantalla tras una acción, permisos de empleados, proformas desde Facturación, proveedores en desplegables, enlace a VERI*FACTU | P3 | hecha (17/11/2026) |
| P3C | `P03C_superficies_pem_hitos.md` | Superficies y usos una sola vez (clasificación única), PEM dentro del presupuesto, plazos y horas por hitos, cobros esperados | P3B | hecha (17/11/2026) |
| P4 | `P04_gestion.md` | Procedencia, bloc de notas, datos del cliente, buscador, Catastro, autopromoción, IAE, plantillas | P3C | hecha (17/11/2026) |
| P5 | `P05_claves_copias_entidades.md` | Claves separadas, copias y restauración, selector de entidad | P2 | hecha (17/11/2026) |
| P6 | `P06_sincronizacion.md` | Sincronización real (parte A: socios) y claves por módulo y expediente para colaboradores (parte B) | P2, P5 | hecha (18/11/2026) |
| P7 | `P07_contabilidad.md` | Pulido de la contabilidad y tipos de operación que faltan; remesas de cobro (añadidas por David) | P0 | hecha (18/11/2026) |
| P8 | `P08_archivo.md` | Carpetas, correos de Outlook, fotos, versiones, impresos colegiales (y chats de WhatsApp) | P4 | hecha (19/11/2026) |
| P9 | `P09_obra.md` | Seguimiento de encargos (bloque «Encargos»): pasos, plazos, trámites, diario de obra, actas, certificaciones, RC | P2, P8 | hecha (19/11/2026) |
| P10 | `P10_emitidas_cobros.md` | Importar facturas de la AEAT, vencimientos y reclamación de cobros | P7 | hecha (18/11/2026), salvo importar de la AEAT (aplazada: aún no se emite con VERI*FACTU) |
| P11 | `P11_tesoreria_pagos.md` | Previsión de tesorería e impuestos, remesas de pagos, presupuesto anual | P10 | hecha (18/11/2026) |
| P12 | `P12_paneles_movil.md` | Paneles e informes (el móvil, en P20) | P9, P11 | hecha (23/11/2026); la producción y las tareas del panel, hechas en P18 (24/11/2026); las oportunidades, en P19 (24/11/2026) |
| P13 | `P13_personal_rgpd.md` | Personal, nóminas, registro de jornada y protección de datos | P2, P7 | hecha (18/11/2026); el cálculo de nóminas, en P13B |
| P13B | `P13B_calculo_nominas.md` | Cálculo de nóminas desde el convenio (añadida por David el 18/11/2026) | P13 | hecha (18/11/2026) |
| P14 | `P14_facturae.md` | Facturae para administraciones, como cambio de formato de una factura ya emitida en la AEAT | P10 | hecha (23/11/2026); falta probarla con una factura real: PDF de la AEAT, firma con AutoFirma y validador de FACe (`docs/pruebas/facturae.md`) |
| P15 | `P15_entidades.md` | Personas físicas, economía personal e imputaciones entre entidades | P6, P7 | hecha (24/11/2026); falta probarla con las entidades reales, cotejar el 130 con uno presentado y revisar las dudas de la migración del Excel (`docs/pruebas/personas_fisicas.md`) |
| P16 | `P16_instalador_mantenimiento.md` | Instalador de Windows, actualizaciones y tareas de cada enero | P5 | hecha (23/11/2026); falta probar la instalación en otro equipo (`docs/pruebas/instalacion.md`) |
| P17 | `P17_agenda.md` | Agenda y dietario: fechas de expedientes, hitos, plazos, impuestos y vacaciones, más reuniones y recordatorios | P2, P3 | hecha (18/11/2026) |
| P18 | `P18_tareas_equipo.md` | Tareas con tablero y plan semanal, ausencias con visto bueno, producción del mes, subcontratos y pedidos (añadida el 19/11/2026) | P3, P9, P17 | hecha (24/11/2026, rama `p18-tareas`, M68–M72); falta probarla a mano (`docs/pruebas/tareas_equipo.md`) |
| P19 | `P19_comercial_cliente.md` | Oportunidades, posibles clientes, currículum de proyectos, informe de estado para el cliente y preguntas a los datos (añadida el 19/11/2026) | P4, P8, P9, P13, P17 | hecha (24/11/2026, rama `p19-comercial`, M73–M76); falta probarla a mano (`docs/pruebas/comercial_cliente.md`) y ajustar el currículum al modelo del estudio |
| P20 | `P20_movil.md` | Acceso desde el móvil (estaba en el esquema inicial): carpetas e informes, y aplicación que funciona sin conexión como un equipo limitado más | P2, P6 | parte 1 hecha (19/11/2026); parte 2 pendiente (empieza por su prototipo) |
| P21 | `P21_emision_verifactu.md` | Prototipo para saber si CerenGEST puede expedir las facturas cumpliendo VERI*FACTU; acaba en un informe para que David decida (añadida el 23/11/2026) | P10, P14 | hecha (23/11/2026): informe en `docs/verifactu/informe.md`; envío al entorno de pruebas correcto con el certificado de CEREN (`docs/verifactu/prueba_envio.md`) |
| P22 | `P22_entrada_claude.md` | Una entrada para Claude: lo que se le pide con palabras (una visita de obra, unas horas, una proforma) llega como propuesta que una persona confirma en pantalla (añadida el 23/11/2026) | P2, P3, P9, P10, P17 | hecha (23/11/2026); falta conectarla y probarla con la aplicación de Claude de verdad (`docs/pruebas/entrada_claude.md`) |
| P23 | `P23_emision_facturas.md` | Expedir las facturas desde CerenGEST a partir de la proforma, con numeración única, huella encadenada y sin VERI*FACTU (decisión de David del 25/11/2026) | P10, P14, P21 | hecha (25/11/2026, rama `p23-emision`, M78); falta probarla a mano (`docs/pruebas/emision_facturas.md`) y la consulta a la asesoría antes de la primera factura real |
| P24 | `P24_entrada_entidades_modulos.md` | Entrada y entidades en un recorrido lineal (crear o unirse con invitación, administrador con contraseña, sin lista de nombres, quitar y eliminar), módulos por entidad y bancos como módulo propio (observaciones de David del 25/11/2026) | P5, P6, P15, P23 | hecha (25/11/2026, rama `p24-entrada`, M80–M82); falta probarla a mano (`docs/pruebas/entrada_entidades.md`), sobre todo con dos equipos de verdad |
| P25 | `P25_clases_vinculos_proyectos.md` | Parejas y familias sin NIF, vínculos de una persona con varias entidades, proyectos (viajes, reformas) e inversiones (sin sociedades ni herencias, decisión de David del 25/11/2026) | P15, P24 | hecha (25/11/2026, rama `p25-vinculos`, M83–M85); falta probarla a mano (`docs/pruebas/parejas_y_proyectos.md`) y la consulta a la asesoría sobre las cuentas comunes de una pareja |
| P26 | `P26_personal_y_arreglos.md` | Nóminas por cantidades con los precios del convenio, ausencias en un solo sitio, tablas del convenio cada año, un precio por tipo en la calculadora y aviso claro del lector con Claude | P3, P13, P13B, P18 | hecha (25/11/2026, rama `p26-personal`, M79); falta probarla a mano (`docs/pruebas/personal_cantidades.md`) y pasar los precios reales del convenio con `convenios/LEEME.md` |
| P27 | `P27_menus_e_importacion.md` | Menús reordenados (agenda con ausencias, obras juntas, paneles con comercial, currículum y resumen contable, área de importación de datos), operaciones habituales a la vista y correos y chats con el cliente o el proveedor, sin correo basura (petición de David del 26/11/2026) | P8, P12, P17, P18, P24 | hecha (26/11/2026, rama `p27-menus`, M86); falta probarla a mano con Outlook de verdad (`docs/pruebas/menus_y_correos.md`) |

P21 sale de una pregunta de David del 23/11/2026. **No cambia la regla de que CerenGEST no emite facturas**: es un
prototipo aparte, que no toca las pantallas ni usa el entorno real de la AEAT, y termina en un informe. Emitir de
verdad sería otra decisión y varias fases más.

P22 sale de otra pregunta de David del mismo día: si Claude puede manejar el programa. La respuesta es una entrada
propia en la que **todo lo que hace Claude es una propuesta por confirmar**, apagada de partida, solo en el equipo
y con lo que puede leer tasado. Hecha el 23/11/2026 (rama `p22-claude`, M66): la usan solo los socios.

P23 **cambia la regla de que CerenGEST no emite facturas**. La decide David el 25/11/2026, cuando el Real
Decreto-ley 43/2026 retrasa la obligación de VERI*FACTU: quiere expedir desde el programa al menos en 2026 y 2027,
sin obligarse a cumplir VERI*FACTU pero acercándose al estándar (huella encadenada, nada expedido se altera). No
se envía nada a la AEAT. Una sola numeración para todo el estudio, no una serie por equipo. La regla nueva está en
`CLAUDE.md` y en `convenciones.md` («Reglas fijas»), con lo que sigue prohibido. La AEAT, en su nota del 25/11/2026,
da como nueva fecha para tener los programas adaptados el 6/10/2028: lo que hace P23 vale hasta entonces (a confirmar
con la asesoría); después habrá que elegir VERI*FACTU o «no verificable» (`docs/verifactu/opciones.md`).

P24, P25 y P26 salen de lo que David vio al probar la versión 2026.11.3 (25/11/2026), recogido en
`observaciones_david_2026-11.md`. **Orden de trabajo: P26, P24 y P25.** P26 es pequeña y no toca lo mismo que las
otras; P25 se apoya en lo que haga P24. Las tres comparten esta carpeta, así que se hacen una detrás de otra, y
cada una empieza desde `main` cuando la anterior está fusionada. La UTE queda como idea en P25.

P3B y P3C se añadieron el 17/11/2026 tras la revisión de P3 por David (expedientes, calculadora y PEM «algo
caóticos»): van después de P3 y antes de P4, que se ha aligerado (sus tareas de ficha e hitos pasan a ellas).

P17 se añadió después del resto y no va al final por orden de trabajo: se puede hacer en cuanto estén P2 y P3, y
lo natural es después de P4. Las fases P9, P10, P11 y P16 le añaden sus fechas cuando se hagan.

P18 y P19 salen de comparar CerenGEST con un programa comercial de gestión de estudios (19/11/2026): recogen lo que
ese programa tiene y aquí faltaba, adaptado a las reglas de CerenGEST. Lo que choca con decisiones tomadas (emitir
facturas, portales en línea, conexión con el banco) está en su apartado «Descartado». No tienen
prisa: van después de P12 y P16, salvo que David las adelante. Empiezan también con ronda de definición.

P20 reúne el acceso desde el móvil, que **estaba en el esquema inicial** y en el plan había quedado reducido a dos
tareas de P12. Decidido por David el 19/11/2026: **parte 1 ahora** (carpetas e informes) y **parte 2 después**
(aplicación que funciona sin conexión, empezando por un prototipo). La parte 1 conviene antes de P12.

P3–P4 y P7 no dependen de P1–P2: si David quiere avanzar en lo funcional antes, se puede. Lo que no se puede es
meter datos reales, usar dos equipos o dar acceso a un colaborador sin su hito.

Las fases P8 a P15 empiezan con una **ronda de definición**: una lista corta de preguntas a David, cada una con una
propuesta concreta. Sus archivos traen el alcance por defecto para que la ronda sea rápida, no para saltársela.

## Decisiones de David del 16/11/2026 que cruzan varias fases

- **Permisos por módulo:** cada usuario entra solo a los módulos que tenga (un colaborador, al diario de obras sin
  ver contabilidad ni configuración). Lista de módulos y perfiles en `P02_usuarios_permisos.md`.
- **Solo los expedientes asignados** para los usuarios con acceso limitado.
- **Los colaboradores trabajan en su propio equipo**, con una copia que solo contiene lo suyo y sin las claves de
  lo demás (`P06_sincronizacion.md`, parte B).
- Consecuencia para todas las fases: **toda tabla nueva pertenece a un módulo** y, si cuelga de un expediente, lleva
  `expediente_id` (o un padre que lo lleve); **toda ruta nueva declara su módulo**; y toda consulta que liste
  expedientes respeta el alcance del usuario.

Correspondencia con las «Fases 1–12» de `CLAUDE.md` (numeración antigua, que sigue en comentarios y nombres del
código): 1 núcleo → hecha, se completa en P5–P6 · 2 → hecha, se completa en P3–P4 · 3 → P8 · 4 → P9 · 5 → hecha,
se completa en P10 · 6 → hecha · 7 → hecha, se pule en P7 y P11 · 8 → hecha · 9 → P12 · 10 → P13 · 11 → P14 ·
12 → P15.

## Qué hay hecho a 16/11/2026 (rama `pulido-contabilidad`, commit 2ec16fd, esquema M30, 384 pruebas)

- **Núcleo:** base cifrada por entidad, claves en el almacén de Windows, clave de recuperación, copias con rotación,
  exportación con contraseña y a Excel, diarios cifrados con reloj HLC. *La sincronización está escrita y probada
  como librería, pero la aplicación no la usa todavía.*
- **Gestión:** clientes y proveedores, técnicos, expedientes con ficha de datos generales, calculadora de honorarios
  (por PEM y superficies, urbanismo, tareas, precio cerrado, horas a mano; urgencia, visado, impresión, hitos),
  presupuestos con versiones y documento enviado, PEM con fuentes, costes de obras, horas, documentos Word/PDF,
  proformas.
- **Contabilidad:** operaciones guiadas (18 tipos), bolsas, IVA por tipos y libros, bienes y amortizaciones, cierre
  y reapertura, facturas emitidas apuntadas a mano con la extensión de Chrome, bandeja de recibidos con lector local
  y lector con Claude, operaciones internacionales y VIES, bancos (Norma 43 y Excel, propuestas, reglas,
  conciliación), modelos 303, 111, 349, 390, 190, 184, 347, datos del 130 y rectificativas, migración de la
  contabilidad de 2025 desde el Excel.

## Lo que solo puede decidir David (no bloquea salvo donde se dice)

| Tema | Valor por defecto mientras no conteste | Afecta a |
|---|---|---|
| Repositorio remoto privado para el código | Decidido 17/11/2026: paquete de git semanal en la carpeta de copias (D:\CerenGEST\copias, otro disco), sin remoto | P0, P5 |
| Horas de las tareas del DERRIBO y fases de LEGALIZACION | Se quedan como están (a 0 / grupo «TRABAJO») | P3 |
| Puntos dudosos de la calculadora (visado e impresión dentro de la base; la urgencia sube la RC) | No tocar | P3 |
| Modelos de impresos y plantillas (representación, autorización ITE/CEE, colegios) | Solo se hacen las que estén en `impresos/` o `plantillas/` | P4, P8 |
| Segundo destino de las copias (disco externo o segunda nube) | Carpeta configurable; aviso si coincide con el disco de los datos | P5 |
| Lista de entidades y quién accede a cada una | Decidido 23/11/2026: en P15 solo la de David, que la crea él y solo entra él; Miguel recibe su parte como informe; familiares y empresa, cuando se pidan | P15 |

## Preguntas para la asesoría (ninguna bloquea: cada fase dice qué valor usar entretanto)

Manutención en una comunidad de bienes; suministros, seguro de salud y RETA de cada socio; vehículos de los socios
(IVA, IRPF, kilometraje, de quién es el gasto); vivienda afecta; si la extensión de Chrome o imprimir facturas
convierte a CerenGEST en sistema de facturación; IVA de Dropbox; importaciones de hasta 150 € con IOSS; inversión
del sujeto pasivo en el libro de emitidas; amortización acelerada; coworking en el 347; prorrata de gastos comunes;
reparto de retenciones entre comuneros; resultado en la 129 o en las cuentas de los socios; gastos a nombre de un
socio en el 184; Facturae desde una factura ya emitida.

## Para empezar una sesión

Mensaje tipo: «Haz la fase P1 del plan de `docs/plan/`». Con eso basta: `CLAUDE.md` remite aquí.

Desde P16 el programa se instala en otros equipos con `dist/CerenGEST-instalar-<versión>.exe`
(`empaquetado/construir.py`; pasos en `docs/pruebas/instalacion.md`). Tras una fase que cambie el programa, si
David lo va a repartir: subir la versión en `cerengest/__init__.py` y rehacer el instalador.
