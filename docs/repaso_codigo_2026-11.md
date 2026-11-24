# Repaso del código reciente (24/11/2026)

> **Hecho (24/11/2026, rama `repaso-codigo`, esquema M77).** David contestó «Empieza con todo». Se ha hecho la
> Parte 3 (nóminas), los fallos I1, I2, M1, M2, M3 y m1–m8, las dos pruebas inestables, las ventanas V1–V7 y V9 y las
> funciones F1–F7. **No se han hecho** V8 (Correos, WhatsApp y Fotos en una entrada) ni F8 (un solo camino de Word y
> PDF), que el informe desaconsejaba. La duda d1 pasa a la asesoría; d2 y d3 siguen como dudas. Detalle de lo hecho en
> `docs/decisiones.md` («Repaso del código de P14–P22»). Lo de abajo es el informe tal como se entregó antes de
> empezar.

Repaso de lo hecho en P14, P15, P18, P19, P22 y los ajustes fiscales del 23/11, sobre `main` en `f43b5d0`
(versión 2026.11.2, esquema M76). **En este turno no se ha cambiado nada del programa**: solo se ha leído, se han
hecho unas comprobaciones sueltas en memoria (sin tocar ninguna base ni el almacén de claves) y se ha escrito este
informe. Tres partes: fallos, duplicidades y nóminas. Al final, lo que **no** se ha leído.

Cómo leer la gravedad:

- **Grave:** deja salir datos, deja entrar a quien no debe o da mal un impuesto.
- **Importante:** una cifra de gestión o una nómina sale mal, o se puede atascar algo, en un uso normal.
- **Medio:** sale mal solo en un caso poco frecuente, o es incómodo pero no engaña.
- **Menor:** no afecta al resultado; se arregla de paso.

«Comprobado» quiere decir que he seguido el camino entero en el código o lo he reproducido con una prueba corta.
Lo que no he podido comprobar va como **duda**, no como fallo.

---

## Parte 1 · Fallos

Resumen: **0 graves, 2 importantes, 3 medios, 8 menores, 3 dudas** y la causa de las **2 pruebas inestables**.

### Importantes

**I1 · El coste hora de una persona se pierde si otra tiene un año más reciente.** Comprobado (reproducido).
`cerengest/rentabilidad.py:67-69`. La consulta busca «el último año con coste» mirando a **todas** las personas, no
a esa persona. Si Ana tiene coste de 2025 y Luis de 2026, al calcular 2026 a Ana no le encuentra coste: usa el de su
ficha antigua o la da «sin coste». Afecta a **Rentabilidad** y al **coste de las horas de Producción del mes**
(`produccion.py:202-212`). Pasará cada enero, en cuanto se ponga el coste nuevo de uno y no del otro.
Arreglo: filtrar la subconsulta por persona (como ya hace `personas.pct_facturable`). Pequeño.

**I2 · El «Salario bruto anual» de la ficha de personal no entra en la nómina.** Comprobado.
`cerengest/personal.py:110-111` lo guarda y `web/templates/personal_ficha.html:28` lo enseña, pero
`nominas_calculo.py` no lo lee nunca: la nómina sale del nivel del convenio más el «Complemento fijo al mes»
(`nominas_calculo.py:207-220`). Quien escriba un salario por encima del convenio y no ponga el complemento tendrá
una nómina calculada con el salario del convenio, sin ningún aviso. Se arregla dentro de la Parte 3.

### Medios

**M1 · En Producción se puede anotar un avance que deja negativo el mes siguiente.** Comprobado.
`cerengest/produccion.py:137-139` solo compara con el mes anterior. Si noviembre ya tiene el 50 % y después se anota
octubre con el 80 %, noviembre sale con producción negativa. Arreglo: no dejar pasar del avance del primer mes
posterior anotado. Pequeño.

**M2 · Ligar la misma factura a un subcontrato en dos equipos sin conexión deja la sincronización rechazada.**
Comprobado leyendo (no reproducido con dos equipos). `cerengest/subcontratos.py:167-168` crea el enlace con un
identificador al azar y la tabla solo admite un enlace por factura (`esquema.py:2420`). Al recibir el segundo, la
escritura falla y el diario del otro equipo queda rechazado desde ahí (`sync_recepcion.py:365-367`). Es raro, pero
cuando pasa hay que arreglarlo a mano. Arreglo: identificador fijo por factura (`bd.id_fijo`), como ya hacen
producción, Facturae y oportunidades. Pequeño.

**M3 · Guardar el avance de varios hitos puede quedarse a medias.** Comprobado.
`cerengest/web/produccion_web.py:49-58` guarda hito a hito, cada uno por su cuenta. Si el tercero da error, los dos
primeros ya están guardados y la pantalla solo dice el error. Arreglo: una sola transacción para toda la pantalla.
Pequeño.

### Menores

- **m1 · `float` para enseñar dinero.** `informe_cliente.py:44` (`cent / 100`), `bancos.py:55`,
  `operaciones/preparar_gastos.py:239` (mensaje «Solo quedan 12.50 €», con punto) y `personal_ficha.html:28-29`.
  No cambia ninguna cifra guardada, pero va contra la convención. Se quita al unir el formato de euros (F1).
- **m2 · «Correo → tarea» y «nota → tarea» se pueden pulsar dos veces** y salen dos tareas
  (`tareas.py:237-254`; el de «paso → tarea» sí lo impide, `tareas.py:228`).
- **m3 · Crear una tarea desde un correo solo pide el permiso de seguimiento**, no el de documentos
  (`web/tareas_equipo_web.py:140-143`). Los perfiles de empleado y colaborador tienen el primero y no el segundo
  (`usuarios.py:57-58`): con el identificador de un correo de un expediente suyo copiarían el asunto, el remitente y
  la fecha a una tarea. En la práctica no llegan, porque ninguna pantalla suya enseña esos identificadores y al
  equipo de un colaborador ni siquiera le llegan los correos, pero la ruta debería exigir los dos permisos.
- **m4 · Los currículum generados los descarga cualquiera con el módulo de expedientes en ese equipo**
  (`web/curriculum_web.py:139-155`), aunque lleven proyectos que esa persona no ve. Solo importa si dos personas con
  distinto alcance usan el mismo ordenador.
- **m5 · El aviso «no obligado al 130» no cuenta las rectificativas** (`imputaciones.py:206-213`). Es solo un aviso.
- **m6 · La ficha de personal ofrece los niveles de la tabla más reciente** (`web/personal_web.py:86`), y la nómina
  usa la del año del mes que se calcula. Si un nivel existe un año y no otro, el error sale al calcular, no al
  elegir. Se arregla en la Parte 3.
- **m7 · «Preguntar a los datos» depende de que las vistas sean consultas con varias tablas.** Con una vista de una
  sola tabla, `SELECT count(*) FROM vista` se rechaza por error (`preguntas.py:227-234`; reproducido con una vista de
  prueba). **Con las siete vistas de hoy funciona** (probadas una a una). Conviene una prueba que lo vigile para la
  próxima vista que se añada.
- **m8 · Dos funciones con el mismo nombre y distinta unidad:** `personas.coste_hora_persona` devuelve euros y
  `rentabilidad.coste_hora_persona`, céntimos. Hoy cada una se usa bien; es fácil equivocarse. Va con F5.

### Dudas (no las doy por fallo)

- **d1 · Gastos de difícil justificación cuando un socio tiene gastos a su nombre.** `modelos/modelo_184.py:67-69`
  calcula el porcentaje sobre el rendimiento de la comunidad por la participación, no sobre el rendimiento que le
  queda a cada socio después de sus gastos imputados. La suma de los dos socios es la misma, pero el reparto cambia
  (en un ejemplo con 1.000 € imputados a un socio, 25 € de más a uno y de menos al otro), y un socio con rendimiento
  negativo tendría provisión. Va al 184 y a los «datos del 130». **Es criterio fiscal: pregunta para la asesoría.**
- **d2 · Casilla 05 del 130** (`modelos/modelo_130.py:162`): suma lo positivo de la 07 de cada trimestre anterior y
  resta la 16. No he cotejado la frase exacta de las instrucciones de la sede; sigue pendiente el cotejo con un 130
  presentado, que ya estaba en la lista de David.
- **d3 · Producción y presupuestos sustituidos** (`produccion.py:176-182`): lo producido suma los hitos de cualquier
  presupuesto del expediente que no estén anulados. Si al aceptar una versión nueva los hitos de la anterior no se
  anulan, lo ya anotado contaría dos veces. No he seguido ese camino.

### Las dos pruebas que fallan de vez en cuando

- **`tests/test_facturae.py::test_pantalla_del_facturae`. Causa comprobada.** La prueba fabrica el PDF dos veces
  (`_pdf_aeat()`, líneas 438 y 450) y compara los bytes. El PDF lleva la hora de creación al segundo: si entre una
  y otra cambia el segundo, son distintos. Reproducido: dos seguidos, iguales; con 1,1 s de diferencia, distintos.
  **El programa está bien; falla la prueba.** Arreglo: fabricarlo una vez y guardarlo en una variable.
- **`test_periodos_de_acceso` (`tests/test_sync_colaboradores.py:370-375`). Causa muy probable.** Toma «antes» con
  milésimas (`sync_accesos.py:25-27`), cambia los permisos y espera que «antes» caiga en el periodo viejo. Si el
  cambio ocurre en la misma milésima, el periodo nuevo empieza justo en «antes» y gana él
  (`sync_accesos.py:111-114`). En este equipo dos lecturas seguidas del reloj dan la misma milésima casi siempre
  (19.975 de 20.000). No lo he visto fallar en directo. **También es de la prueba**; arreglo: dar los momentos a
  mano en vez de leer el reloj.

### Lo que he comprobado y está bien

- **Entrada para Claude.** Apagada de partida y no responde nada (404) hasta que un socio la enciende
  (`claude_entrada.py:90-104`, `web/claude_web.py:150-170`). La clave solo está en el almacén de Windows; en la
  base, su huella. Solo atiende a `127.0.0.1` (`web/__init__.py:323-326`, servidor en `web/__main__.py:164`) y
  rechaza cualquier petición que venga de un navegador. Lista cerrada de 9 herramientas; ninguna confirma. Confirmar
  y descartar están en otro módulo, piden sesión y testigo, comprueban el permiso de quien confirma y apuntan con la
  función de la pantalla de siempre, en la misma transacción (`claude_bandeja.py:262-294`). El hito de una proforma
  no se puede llevar a otro expediente (`proformas.py:154-159`). Cada lectura queda anotada. La clave de la entrada
  no viaja en la sincronización (`sincronizacion.py:41-48`).
- **«Preguntar a los datos».** Probadas 21 consultas tramposas contra el mismo mecanismo: leer una tabla directa,
  contar filas de una tabla, el catálogo de la base, funciones de tabla, subconsultas y alias con nombre de vista,
  uniones, funciones no permitidas, escribir, dos sentencias, recursivas. **Todas rechazadas**, y la base queda
  escribible después. A Claude solo le llegan la pregunta y los nombres de las columnas.
- **Permisos.** Todas las rutas nuevas tienen módulo (`web/permisos.py:44-111`) y las reservadas a socios están en
  su lista. Tareas, subcontratos, oportunidades, currículum, producción e informe para el cliente respetan el
  alcance por expediente; una tarea sin expediente no existe para quien solo ve lo asignado.
- **Rutas de archivo.** Todas las que reciben un nombre de fuera pasan por `rutas.dentro_de` o `nombre_simple`
  (currículum, informe para el cliente, imputaciones, traspaso de vivienda, contrato de personal). La lista para
  boletines escapa las celdas que Excel abriría como fórmula.
- **GET que escriben:** ninguno en las rutas nuevas. Ver un resultado de «Preguntar» crea vistas temporales, que no
  van a la base.
- **Migraciones M65–M76.** Cada una va entera en una transacción. Las tres que rehacen una tabla (M69 ausencias,
  M72 propuestas de Claude, M74 consentimientos) copian las columnas por su nombre y ninguna otra tabla depende de
  ellas. Las filas de partida llevan identificador fijo. **No las he probado contra la base real** (no toco los
  datos de David); si el programa instalado abre, ya las ha pasado.
- **Sincronización.** Las 21 tablas nuevas están en `sync_mapa.py`. Los disparadores de «no se cambia» y «no se
  borra» no chocan con cómo se aplican los cambios recibidos (`sincronizacion.py:448-526`).
- **Dinero.** Imputación, 130, oportunidades (ponderado), producción, subcontratos y Facturae calculan con céntimos
  enteros y `Decimal`. El Facturae se valida contra el esquema oficial antes de escribirse.
- **Doble pulsación.** El servidor atiende de una en una (`threads=1`): dos pulsaciones seguidas se ejecutan una
  detrás de otra y la segunda encuentra ya el estado cambiado en confirmar una propuesta, publicar una imputación,
  generar un Facturae o pasar un paso a tarea.
- **Prototipo VERI\*FACTU:** nada del programa lo importa.
- **Pruebas sin comprobaciones:** barrido automático de las 1.390: ninguna función de prueba se queda sin `assert`
  (las cuatro que lo parecían lo hacen con una función auxiliar).

---

## Parte 2 · Duplicidades y qué se puede unir

### Inventario de ventanas (menú de `cerengest/web/__init__.py:139-234`)

**Gestión (19)**

| Entrada | Para qué sirve | Se pisa con |
|---|---|---|
| Inicio | Avisos y lo pendiente al abrir | — (Panel y Hoja del día son otra cosa: ver V5) |
| Agenda | Calendario de todo el estudio | Tareas (las anotaciones de clase «tarea») |
| Hoja del día | Hace un archivo con la agenda de hoy para el móvil | Es un botón de la Agenda con entrada propia (V5) |
| Ausencias y vacaciones | Ausencias del año, visto bueno y saldo | — |
| Expedientes | Cada encargo, por bloques | — |
| Correos | Archivar correos de Outlook en el expediente | WhatsApp y Fotos: las tres «archivan en el expediente» (V8) |
| Chats de WhatsApp | Archivar un chat exportado | ídem |
| Presupuestos | Lista de presupuestos y su estado, con un bloque de aceptación | Estadísticas comerciales (V1) |
| Oportunidades | Presupuestos vivos como posibles encargos; informe de pérdidas | Estadísticas comerciales (V1) |
| Currículum de proyectos | Elegir proyectos y sacar el Word | — |
| Clientes y proveedores | Fichas de terceros | — |
| Horas | Partes de horas | — |
| Registro de jornada | Fichar entrada y salida (empleados) | — (obligación legal, otras personas) |
| Horas desde el móvil | Recoger las horas dejadas en un archivo | Las otras dos «desde el móvil» (V4) |
| Calibración | Horas presupuestadas frente a apuntadas | Rentabilidad se le parece; se usan en momentos distintos |
| Planificación | Cuándo acabaría cada encargo según la capacidad | Plan de la semana (V3) |
| Desde el móvil | Guía de pasos, sin datos | V4 |
| Propuestas de Claude | Bandeja de lo que prepara Claude | — |
| Ayuda | Textos | — |

**Encargos (9)**

| Entrada | Para qué sirve | Se pisa con |
|---|---|---|
| Control de encargos | Encargos en curso con su próxima acción | Plazos y trámites (V7) |
| Tareas | Tablero de cuatro columnas (y vista de lista) | Plan de la semana (V2) |
| Plan de la semana | Las mismas tareas, por persona y día | Tareas (V2) |
| Plazos y trámites | Todos los plazos y trámites abiertos | Control de encargos (V7) |
| Diario de obra | Visitas, órdenes, actas, certificaciones | — |
| Obras para el seguro de RC | Lista anual para el seguro | — |
| Fotos de obra | Llevar fotos a la carpeta del expediente | Correos y WhatsApp (V8) |
| Visitas desde el móvil | Recoger fotos y notas de voz como visita | V4 |
| Ayuda | Textos | — |

**Contabilidad (20)**

| Entrada | Para qué sirve | Se pisa con |
|---|---|---|
| Resumen y operaciones | Apuntar todo | — |
| Movimientos | Extracto por banco, caja y socio | — |
| IVA por tipos y libros | IVA y libros registro | — |
| Bienes y amortizaciones | Inmovilizado | — |
| Cierre del ejercicio | Cerrar y reabrir un año | — |
| Libro diario (asesor) | Asientos | Mayor: las dos son «para el asesor» (V6) |
| Mayor, sumas y saldos (asesor) | Mayor y balance | ídem |
| Facturas emitidas | Emitidas, proformas y Facturae | — |
| Cobros pendientes | Lo que deben los clientes | Remesas, Pagos y Previsión (V6) |
| Facturas y tickets recibidos | Bandeja de recibidos | — |
| Operaciones internacionales | Compras a otros países | — |
| Bancos: importar y apuntar | Extractos y conciliación | — |
| Remesas de cobro | Archivo de recibos domiciliados | V6 |
| Pagos pendientes | Lo que hay que pagar y su archivo | V6 |
| Previsión de tesorería | Saldo previsto e impuestos | V6 |
| Presupuesto anual | Previsto frente a real | — |
| Producción del mes | Avance de cada hito y su informe | — |
| Modelos de impuestos | 303, 111, 349, 390, 190, 184, 347, 130 | — |
| Gastos de la vivienda | Solo persona física | — |
| Ayuda | Textos | — |

**Paneles (6)**

| Entrada | Para qué sirve | Se pisa con |
|---|---|---|
| Panel del estudio | Cifras con gráfico; cada bloque llama a la función de su pantalla | No duplica: enlaza |
| Rentabilidad | Facturado frente a coste por expediente | Calibración (parecido, otro momento) |
| Estadísticas comerciales | Aceptación por años, procedencia y tipo | Presupuestos y Oportunidades (V1) |
| Preguntar a los datos | Preguntas en llano | — |
| Informes en archivo | Panel e informes para el móvil | — |
| Ayuda | Textos | — |

**Economía personal (5):** Panel anual, Movimientos personales, Presupuesto, Categorías, Ayuda. Solo en la entidad
de una persona; no se pisan con nada.

**Configuración (16)**

| Entrada | Para qué sirve | Se pisa con |
|---|---|---|
| Datos del estudio | 12 apartados en una página larga | Podría ir por pestañas (V9) |
| Calculadora y tarifas anuales | Precios, tipos y tareas | — |
| Plan de cuentas | Bancos, socios y cuentas | — |
| Opciones de la persona | Solo persona física | — |
| Personas del estudio | Quién trabaja, firma y colabora | Personal (otra cosa: ficha laboral, solo socios) |
| Costes de obras | Costes reales para estimar el PEM | — |
| Este equipo (carpetas) | Carpetas, Claude y seguridad de este PC | Copias y Sincronización (V9) |
| Copias y claves | Copias, restaurar, exportar | V9 |
| Sincronización | Dropbox y equipos | V9 |
| Tareas del año | Lo que toca cada enero | — |
| Usuarios y permisos | Usuarios, módulos, expedientes | Actividad (V9) |
| Actividad (historial) | Quién cambió qué | V9 |
| Personal | Fichas de empleados y becarios | Tablas de nóminas (V9) |
| Tablas de nóminas | Convenios, cotización e IRPF | V9 |
| Protección de datos | Plazos, consentimientos, boletines | — |
| Ayuda | Textos | — |

Total: **75 entradas**. Con todas las propuestas menos V8, **61**.

### Propuestas de unir ventanas

Cada una dice qué se une, qué gana David, el riesgo y el tamaño. Unir es aquí **poner pestañas dentro de una
entrada**: las direcciones, los permisos y las funciones de cada pantalla se quedan como están, así que no se pierde
nada. En todas hay que actualizar la ayuda, `docs/pruebas/pruebas.json` y la hoja de pruebas.

| N.º | Qué se une | Qué gana David | Riesgo | Tamaño |
|---|---|---|---|---|
| **V1** | «Oportunidades» + su informe de pérdidas + «Estadísticas comerciales» + el bloque de aceptación de «Presupuestos» → una entrada **«Comercial»** con pestañas (Oportunidades · Aceptación · Pérdidas). En «Presupuestos» queda solo la lista, con un enlace. | Lo comercial en un sitio; hoy está en tres (Gestión, Paneles y dentro de Presupuestos). | Bajo. Ojo: Estadísticas pide el módulo de paneles y Oportunidades el de honorarios; cada pestaña conserva el suyo. | Mediana |
| **V2** | «Tareas» + «Plan de la semana» → una entrada **«Tareas»** con tres vistas (Tablero · Lista · Semana). | Las mismas tareas vistas de tres formas, sin cambiar de pantalla y conservando los filtros. | Bajo. | Pequeña |
| **V3** | «Planificación» pasa del área Gestión al área Encargos, junto a Tareas. **No se une**: una mira encargos a meses vista y la otra, personas esta semana. | Lo que organiza el trabajo, junto. | Muy bajo (solo cambia de sitio). | Pequeña |
| **V4** | «Horas desde el móvil» + «Visitas desde el móvil» + la guía «Desde el móvil» → una entrada **«Desde el móvil»**: arriba, lo que espera en cada carpeta (horas, visitas, fotos, tickets) con su botón de recoger; debajo, la guía. | Un solo sitio para «recoger lo que dejé desde el móvil». | Medio-bajo: cada bloque sale solo con su módulo (horas, seguimiento, contabilidad), como hoy la guía. | Mediana |
| **V5** | «Hoja del día» deja de ser entrada del menú y pasa a ser el botón «Hacer la hoja del día» de la Agenda. Inicio y Panel **no se unen**: Inicio es lo pendiente de cada persona al abrir y el Panel son cifras para los socios. | Una entrada menos para algo que es un botón. | Muy bajo. | Pequeña |
| **V6** | «Cobros pendientes» + «Remesas de cobro» + «Pagos pendientes» + «Previsión de tesorería» → una entrada **«Cobros, pagos y tesorería»** con cuatro pestañas. Y «Libro diario» + «Mayor, sumas y saldos» → **«Libros para el asesor»** con dos. | Contabilidad baja de 20 entradas a 16. Cobros y remesas son pasos del mismo trabajo. | Bajo. | Mediana |
| **V7** | «Control de encargos» + «Plazos y trámites» → pestañas de una entrada. | Hoy el control ya enseña el plazo más cercano y hay que ir a otra pantalla para verlos todos. | Bajo. | Pequeña |
| **V8** | «Correos» + «Chats de WhatsApp» + «Fotos de obra» → una entrada **«Archivar en el expediente»** con tres pestañas. | Tres entradas con el mismo fin en dos áreas distintas. | Bajo, pero dudo de que compense: se usan en momentos distintos. **No la haría salvo que David la pida.** | Pequeña |
| **V9** | Configuración por pestañas: «Personal» + «Tablas de nóminas»; «Usuarios y permisos» + «Actividad»; «Este equipo» + «Copias y claves» + «Sincronización»; y «Datos del estudio» partida en cuatro pestañas (Datos · Tipos de encargo y pasos · Plantillas e impresos · Listas). | Configuración baja de 16 entradas a 12 y «Datos del estudio» deja de ser una página de doce apartados. | Bajo-medio: copias, claves y sincronización son solo de socios y eso se mantiene pestaña a pestaña. | Mediana |

**Lo que se parece y dejaría como está:** Calibración y Rentabilidad (una ajusta la calculadora con horas, la otra
mide dinero); Horas y Registro de jornada (el registro es una obligación legal de los empleados); Personas del
estudio y Personal (la ficha laboral solo la ven los socios y va en su propio compartimento); el Panel y sus
pantallas de detalle (el panel ya llama a las mismas funciones y enlaza a ellas); la clase «Tarea» de la agenda y
las tareas del tablero (ya hay «Pasar a tarea»; fundirlas cambiaría quién puede crear tareas).

### Inventario de funciones repetidas

| Qué hacen | Dónde están | Diferencias que he visto |
|---|---|---|
| Céntimos → «1.234,56 €» | 13 copias: `web/__init__.py:75`, `documentos.py:50`, `limites.py:139`, `operaciones/calculo.py:23`, `agenda.py:124`, `hoja_dia.py:45`, `informes_archivo.py:110`, `panel.py:28`, `obra.py:374`, `bancos.py:55`, `informe_cliente.py:41`, `curriculum.py:348`, `nominas_calculo.py:342` (más las dos de migración) | Cuatro resultados distintos: con o sin «€», con o sin decimales cuando son ceros, y dos pasan por `float` |
| Redondear a céntimos | `_cent` en 8 módulos, `_r` en 4, `_redondear` en 1 | Iguales salvo el nombre; `operaciones._r` devuelve entero y `nominas._r` y `costes._r`, `Decimal` |
| Leer un número o un porcentaje escrito | `leer_pct` en `produccion.py:72` y `oportunidades.py:106`; `_numero`/`_decimal`/`leer_numero` en 6 módulos; `_d` en 6 | `curriculum._numero` entiende «1.000» como mil; `expedientes.leer_numero` también; los demás, no |
| Validar una fecha de formulario | `_fecha` en 14 módulos | Mismo trabajo, tres firmas distintas |
| Meses y trimestres | `produccion.py:43-69`, `tesoreria.py:81-87`, `nominas_calculo.py:66`, `operaciones/comun.py:49`, `modelo_130.py:121`, `imputaciones.py:187` | Cada uno su formato |
| Lunes de la semana y días laborables | `planificacion.py:108` y `tareas_semana.py:50` (esta ya llama a la otra); `ausencias.py:98` y `nominas_calculo.py:78` | Las de días laborables son distintas **a propósito** (con y sin festivos): no se unen |
| «Qué persona del estudio soy» | 6 copias: `usuarios.py:471`, `web/permisos.py:237`, `agenda.py:106`, `web/tareas_equipo_web.py:36`, `web/ausencias_web.py:21`, `movil_archivos.py:68` | La misma consulta |
| «Mis expedientes abiertos» | `claude_entrada.py:215`, `movil_archivos.py:75`, `web/tareas_equipo_web.py:31` y 6 consultas sueltas | La misma consulta |
| Coste hora de una persona | `personas.py:311` (euros), `rentabilidad.py:54-89` (céntimos, con el fallo I1), `calculadora.py:184-197` | Mismo nombre, distinta unidad (m8) |
| Pendiente de cobro | `operaciones/comun.py:85-96` es la buena y `cobros.py:76` ya la usa; `preguntas.py:85-87` la repite en SQL | La de «Preguntar» no puede llamar a Python: se queda. Aquí no hay nada que unir |
| Rellenar un Word y sacar el PDF | `documentos.py` (general), `curriculum.py:374` y `obra.py` cada uno con el suyo | Tres caminos para abrir la plantilla y llamar a Word |
| Sacar un Excel | 9 módulos montan el libro a mano: `libros`, `rentabilidad`, `registro_presupuestos`, `seguimiento`, `jornada`, `proteccion_datos`, `informes_archivo`, `preguntas`, `copias` | Todos usan ya `excel.anadir_fila`; repiten cabeceras, anchos y guardado |
| Permisos a mano en las rutas | `alcance()` redefinida en 4 archivos de `web/` (tareas, producción, oportunidades, currículum); «solo ve lo asignado» escrito a mano en 5 sitios (`web/__init__.py:853`, `web/fase2.py:550`, `web/preguntas_web.py:20`, `web/tareas_equipo_web.py:42`, `claude_bandeja.py:202` y `250`); `if us.permiso(...) < 2: abort(403)` suelto en subcontratos | Lo mismo copiado |

### Propuestas de unir funciones

| N.º | Qué se une | Qué gana David | Riesgo | Tamaño |
|---|---|---|---|---|
| **F1** | Un solo módulo `formato.py` con euros, números y fechas para pantalla y documentos; las 13 copias pasan a llamarlo. | Los importes se ven igual en todas partes y desaparece el `float` (m1). | Bajo: funciones sin estado; se fija cada formato con una prueba antes de cambiar nada. | Mediana (muchos sitios, cambio mecánico) |
| **F2** | Redondeo a céntimos y lectura de números y porcentajes en un sitio (`numeros.py`). | Un «35,5 %» o un «1.000» se entienden igual en todas las pantallas. | Bajo-medio: hay que respetar los dos casos que entienden el punto como miles. | Mediana |
| **F3** | Fechas, meses y trimestres en `fechas.py`. | Menos sitios donde equivocarse con un fin de mes o un trimestre. | Bajo. | Mediana |
| **F4** | «Qué persona soy» y «mis expedientes abiertos»: una función de cada. | Nada a la vista; un cambio de regla se hace una vez. | Muy bajo. | Pequeña |
| **F5** | Una sola función de coste hora (con el arreglo de I1) y nombres que digan la unidad. | Rentabilidad, producción y calculadora dan el mismo coste. | Bajo. | Pequeña; va con I1 |
| **F6** | Ayudas comunes en `web/permisos.py` para el alcance, «solo lo asignado» y «exige este nivel». | Menos riesgo de que una ruta nueva olvide una comprobación. | Bajo; lo cubren las pruebas de permisos. | Pequeña |
| **F7** | Un ayudante para los Excel (cabecera, anchos, formato de euros, guardar). | Todos los Excel con el mismo aspecto. | Bajo. | Pequeña-mediana |
| **F8** | Un solo camino para rellenar un Word y sacar el PDF. | Poco a la vista. | **Medio: lo de Word no se puede probar solo.** No lo haría ahora. | Mediana |

---

## Parte 3 · Nóminas: desplegables y salario del convenio propuesto

### Cómo está hoy

- **Convenio y nivel:** ya es un desplegable (`personal_ficha.html:20-24`), con los niveles de la tabla del año más
  reciente de cada convenio. Al elegirlo no pasa nada más.
- **Categoría:** texto libre (`personal_ficha.html:25`). No se usa en ningún cálculo.
- **Grupo de cotización:** un número del 1 al 11 escrito a mano (`personal_ficha.html:26`). Sí se usa: de él salen
  las bases mínimas (`nominas_calculo.py:254-259`). Las tablas de convenio no lo traen.
- **Salario bruto anual:** se escribe y se guarda, pero la nómina no lo usa (fallo I2).
- **Complemento fijo al mes:** sí se usa. Es el único modo de pagar por encima del convenio.
- Las tablas (`referencias/nominas_tablas.json`) traen cinco convenios, entre ellos oficinas y despachos de
  Salamanca (2025 y 2026 vigentes, 38 h, plus del 7,5 %) y de Valladolid (2025 vigente, 2026 «a revisar», 40 h), con
  13 y 14 niveles. Por nivel hay salario base, pagas y pluses; el de Salamanca trae la categoría en la descripción
  («Personal titulado de grado superior»); el de Valladolid solo «Nivel 0… XIII».

### Qué propongo

1. **Al elegir convenio y nivel, el salario del convenio sale propuesto.** Una función nueva en
   `nominas_calculo.py`, `salario_convenio(con, convenio, nivel, año, horas a la semana)`, hecha con las mismas
   piezas que ya usa la nómina (`mes_completo`, `paga`, `complemento_smi`), devuelve: base al mes, plus, importe de
   cada paga, número de pagas y **bruto anual** para esa jornada. La ficha lo enseña en una línea: «Según convenio
   (tabla de 2026, 38 h): 1.876,53 € × 12 + plus + 2 pagas = … € al año». Como la propuesta y la nómina salen del
   mismo código, no pueden dar cifras distintas. Año: el actual; si no hay tabla de este año, se dice cuál se usa. Si
   la tabla está «a revisar», se avisa ahí mismo.
2. **Se mejora a mano sin perder la propuesta.** La casilla pasa a llamarse «Salario bruto anual pactado». **Vacía
   = el del convenio**, que se ve en gris dentro de la casilla y sigue al convenio cuando cambie la tabla. Si se
   escribe una cifra mayor, la ficha dice «Mejora sobre convenio: … € al mes» y esa mejora entra sola en la nómina
   como complemento (así se arregla I2). Si se escribe una menor, no se guarda y se dice por qué. El «Complemento
   fijo al mes» se queda para lo demás (antigüedad, pluses personales) y se suma aparte. La línea del convenio
   siempre queda a la vista al lado.
3. **Categoría, por desplegable.** Sale de las descripciones de los niveles del convenio elegido, con «Otra…» para
   escribirla a mano (así no se pierde lo ya escrito). Para los convenios que solo traen «Nivel 0…», una columna
   nueva `categorias` en `convenio_tablas`, que se rellena en «Tablas de nóminas».
4. **Grupo de cotización, por desplegable** con los once grupos y su nombre («1 · Ingenieros y licenciados»…),
   lista cerrada en `nominas_tablas.py`. Al elegir el nivel se propone el grupo de ese nivel, que va en otra columna
   nueva `grupo_cotizacion` de `convenio_tablas`: en las tablas que trae el programa entra marcado «a revisar», y
   se corrige en «Tablas de nóminas». Las dos columnas van en una migración, **M77**, que solo añade.
5. **Sin JavaScript en línea.** Un archivo `static/personal_ficha.js` cargado con `{% block scripts %}`. Cada
   `<option>` del nivel lleva en atributos `data-*` el bruto anual a jornada completa, las horas del convenio, el
   grupo y las categorías; al cambiar el nivel o las horas, el programa pone la línea del convenio, el gris de la
   casilla, la categoría y el grupo, **sin pisar lo que la persona haya cambiado a mano**. Y funciona también sin
   él: al guardar, el servidor calcula lo mismo y rellena lo que esté vacío.
6. **Sirve para cualquiera de las tablas.** No se fija ningún convenio: pagas, horas, plus y niveles se leen de la
   base. Si mañana es Salamanca o Valladolid, se elige en el desplegable y nada más.

Pruebas previstas: el bruto anual de un nivel de cada convenio al céntimo; jornada parcial; salario pactado mayor,
igual y menor; que la nómina del mes coincide con la propuesta; guardar la ficha sin JavaScript; y la ficha mirada
en el navegador con una demo aislada.

**Una cosa que tiene que decidir David antes de empezar:** si alguna ficha real tiene ya «Salario bruto anual»
relleno y además un complemento, hay que acordar cómo se leen juntos. Mi propuesta: el pactado es el total fijo del
año y el complemento ya escrito cuenta dentro de él, para que ninguna nómina suba sin querer; la ficha lo enseña
desglosado antes de la primera nómina.

---

## Orden en que lo haría

1. **Nóminas** (Parte 3, con I2 y m6): es lo que David ha visto y lo que antes va a usar.
2. **I1 y F5** (coste hora), **M1 y M3** (producción), **M2** (subcontratos) y las **dos pruebas inestables**: cada
   uno con su prueba; todos pequeños.
3. **F4 y F6** (pequeñas y sin efecto a la vista) y **F1** (formato de euros, que se lleva m1).
4. **Ventanas**, de menos a más: V5, V2, V3, V7; después V1, V6, V9 y V4. Una a una, con su ayuda y su hoja de
   pruebas.
5. **F2, F3 y F7** si queda margen. **F8 y V8, no.**
6. Para David o la asesoría: **d1** (difícil justificación con gastos a nombre de un socio).

---

## Lo que no he leído o no he podido verificar

- **Leído solo por encima o por búsquedas** (sin seguir cada camino): `migracion_personal.py`, `economia.py`,
  `economia_fiscal.py`, `renta.py`, `informe_cliente.py`, `curriculum.py` (salvo fotos, guardar y generar),
  `tareas_semana.py`, `comercial.py`, `clientes_comercial.py`, `claude_herramientas.py` (leído; son solo datos).
- **No leído:** las 146 plantillas HTML (solo la ficha de personal y los títulos de las candidatas a unir), los
  archivos JavaScript (`tablero.js` y demás), `cerengest/verifactu/` (solo he comprobado que nada lo importa) y las
  pruebas una a una (solo el barrido automático y las dos inestables).
- **No ejecutado:** la suite completa (en este turno no había que cambiar nada) ni ninguna pantalla en el navegador.
- **No comprobado con datos reales:** las migraciones, la migración del Excel personal y nada que dependa de Word,
  de Outlook, de Dropbox con dos equipos o de la aplicación de Claude.
- **No reproducido:** M2 con dos equipos de verdad y el fallo de `test_periodos_de_acceso` en directo.
