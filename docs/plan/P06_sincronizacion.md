# P6 · Sincronización real, claves por módulo y expediente, y colaboradores

**Objetivo:** que dos socios trabajen a la vez en sus equipos sin copias en conflicto, y que un colaborador pueda
trabajar en el suyo viendo solo sus módulos y sus expedientes, sin tener las claves de lo demás.

**Depende de:** P2 (módulos, usuarios, asignación de expedientes) y P5 (clave maestra y clave local).
**Desbloquea:** hito B, P9 con colaboradores, P15.

Se hace en dos partes, cada una con su rama y su plan aprobado por David:

- **Parte A · dos o más equipos de socios.** Arreglos, formato nuevo del diario y sincronización dentro de la
  aplicación. Con esto se cumple el hito B para los socios.
- **Parte B · equipos con acceso limitado.** Entrega de claves por módulo y expediente, copia parcial y validación
  de lo que escriben.

El formato del diario de la parte A ya lleva todo lo que necesita la B, para no cambiarlo dos veces.

Leer antes: `cerengest/sincronizacion.py` entero, `tests/test_sincronizacion.py`, y en `docs/decisiones.md`
«Arquitectura» (sincronización, altas y bajas) y «Años y cierre del ejercicio» (cierres que llegan de otro equipo).

## Decisiones tomadas

- Dropbox como transporte; en Dropbox solo hay archivos cifrados; **cada equipo escribe solo en archivos propios** y
  nunca modifica lo ya escrito.
- Gana el cambio más reciente, campo a campo (reloj HLC). Asientos y apuntes, solo añadir.
- David, 16/11/2026: los colaboradores trabajan en su propio equipo, **solo con las claves de sus módulos** y **solo
  de los expedientes asignados**.
- Aún no existe ninguna entidad real sincronizada: **no hace falta compatibilidad con el formato de diario actual**
  (versión 1). Se sustituye por el nuevo.
- Los archivos de los expedientes (planos, fotos, PDF) no los cifra CerenGEST: van en carpetas de Dropbox. A un
  colaborador se le comparte desde Dropbox solo la carpeta de sus expedientes; CerenGEST lo recuerda, no lo hace.
- David, 17/11/2026: **cada colaborador tiene su propia carpeta de intercambio** en Dropbox, en lugar de compartir
  la carpeta de sincronización entera. Un equipo de socio escribe allí, cifrado, solo lo que le corresponde (sus
  compartimentos, su paquete de acceso) y el colaborador escribe allí su diario. Así no puede borrar ni estropear
  los diarios de los socios, ni ve cuántos archivos, de qué tamaño ni de cuándo hay del resto. Los equipos de
  socios leen también las carpetas de intercambio y aplican lo recibido con las reglas de B4. Esta decisión
  manda sobre lo que la parte B diga de una carpeta compartida (B1, B3).

## Estado de partida (comprobado el 16/11/2026)

- `sincronizacion.py`: captura por disparadores (`sync_cambios`), envío a `<carpeta>/<entidad>/<usuario>/
  <dispositivo>.cglog` con AES-256-GCM y una sola clave derivada de la de la entidad, recepción por orden de HLC,
  versiones por columna (`sync_versiones`), detección de códigos duplicados. 231 líneas de pruebas.
- **La aplicación no sincroniza:** `sincronizar()` solo se llama dentro de `entidad.unirse_a_entidad`. Inicio dice
  «Esta entidad de prueba no está conectada a Dropbox». No hay pantalla para vincular, unirse ni ver el estado.
- **Fallo verificado:** un equipo que se une queda con datos iniciales duplicados. Tras unirse, el segundo equipo
  tiene 324 tareas en el catálogo frente a 162 del primero, 404 tareas sugeridas frente a 202, 22 costes indirectos
  frente a 11 y 2 costes de personal frente a 1. Causa: `calculadora.py` (líneas ~817, ~822 y ~951) crea esas filas
  con `nuevo_id()`, así que cada equipo genera las suyas y luego recibe las del otro.
- Las migraciones con datos se ejecutan con la captura de cambios activa en las bases que ya tienen disparadores:
  cada equipo que actualiza envía al diario sus propios cambios de migración.
- Cada línea del diario va autenticada, pero no encadenada: quitar líneas del medio, reordenarlas o copiar líneas
  de otro archivo no se detecta. Solo se detecta que el archivo sea más corto que lo ya leído.
- Tras aplicar un lote no se comprueban las referencias entre tablas (se aplica con las claves ajenas desactivadas).
- La «foto consolidada mensual» y el cambio de clave con diarios nuevos no existen.
- Un cambio que pisa otro no deja aviso con los dos valores (el requisito lo pide).

## Lo que deja P5 y afecta a esta fase (17/11/2026)

Detalle en `docs/decisiones.md`, sección «P5». Lo que hay que saber antes de empezar:

- **Rama:** crear `p06-…` desde `p05-claves-copias` (P0–P5 están encadenadas en ramas sin fusionar a `main`).
- **Claves:** maestra en el almacén como `entidad:<id>` (es la de recuperación; de ella se derivan hoy las claves
  del diario v1 y se derivarán las de los compartimentos); local como `local:<id>` (cifra la base de cada equipo).
  `claves.guardar_en_almacen(..., sustituir=False)` no pisa otra clave (`ClaveYaExiste`); la rotación de la
  maestra (B5) tendrá que pedir `sustituir=True` a propósito. La base guarda `metadatos.huella_maestra` (propia de
  cada equipo, no se sincroniza): al rotar la maestra hay que actualizarla. `entidad.cambiar_clave` ya no existe.
- **`entidad.unirse_a_entidad`** ya crea la base con clave local nueva y guarda las dos claves; sincroniza con la
  maestra. A4 lo cambia para empezar desde la foto.
- **Fotos (A4):** `copias.hacer_copia` ya hace una copia cifrada con la maestra (la API de copia de SQLite vuelve a
  cifrar con la clave del destino) y `copias.restaurar` la pasa a la clave local: reutilizarlos.
- **Migraciones:** `entidad._migrar` hace una copia antes de migrar y llama a `esquema.migrar`; el cambio de A1.4
  (no anotar las migraciones en el diario) va en `esquema.migrar`.
- **Web:** el arranque es un lanzador (`web/lanzador.py`, envoltorio WSGI): pantalla de entidades, una entidad
  cada vez, `Lanzador.abrir()` / `cerrar()`. Ahí van «Unirme a una entidad que ya existe» (A5.1) y «Pedir acceso a
  una entidad» (B1), y ahí se arranca y se para el hilo de sincronización (A5.2). La sesión del navegador es del
  proceso (`sesion.Puerta`). El archivo de instancia va por puerto.
- **Hilos:** waitress con `threads=1`; la conexión de la web se abre con `check_same_thread=False` porque se crea
  en el hilo principal. El hilo de sincronización debe abrir **su propia** conexión con la clave local
  (`entidad._conectar(entidad.ruta_de(con), claves.leer_local(id))`, sin convertir ni migrar) y
  `PRAGMA busy_timeout` en las dos.
- **Pantallas:** existe «Configuración → Copias y claves» (B5 lanza desde ahí la rotación de la maestra). Inicio
  sigue con el párrafo fijo «no está conectada a Dropbox» (A5.1 lo sustituye). La comprobación semanal
  (`salud.py`) ya hace `foreign_key_check`: A5.3 puede reutilizar su texto.
- **Pruebas:** desde P5 dos «equipos» de una prueba no pueden compartir almacén de claves: `conftest.equipo_nuevo()`
  antes de unirse en el segundo (ya se usa en `test_sincronizacion.py` y `test_historial.py`).
- Comprobar al empezar si el fallo de los datos iniciales duplicados (arriba) sigue igual: P3–P4 añadieron tablas
  con datos iniciales (personas, procedencias, actividades del estudio, módulos de PEM…) que también hay que revisar
  con la regla del id fijo.

---

## Parte A · equipos de socios

### A1. Datos iniciales iguales en todos los equipos

1. Regla (ya en `convenciones.md`): las filas que crea una migración o una configuración inicial llevan id fijo.
   Función `bd.id_fijo(*partes)` = `uuid5` de un espacio de nombres propio y las partes unidas.
2. Cambiar `calculadora.py` / `calculadora_inicial.py` para que catálogo de tareas, tareas sugeridas, costes de
   personal e indirectos usen `id_fijo` (clave natural: categoría + nombre de la tarea; año + grupo; año + concepto).
3. Migración nueva que, en las bases existentes, cambia a id fijo las filas que coincidan por su clave natural con
   la configuración inicial, y actualiza `tareas_sugeridas.tarea_id`. Las filas creadas por el usuario conservan su
   id.
4. **Las migraciones no se anotan en el diario.** `esquema.migrar` pone `sync_control.aplicando = 1` mientras
   aplica cada migración y lo devuelve a 0 al terminar (dentro de la misma transacción). Todos los equipos ejecutan
   las mismas migraciones y llegan al mismo resultado; el diario lleva solo cambios de las personas.
5. Prueba que reproduce el fallo: crear en A, vincular, unirse en B, comparar el número de filas y el contenido de
   **todas** las tablas sincronizadas entre A y B. Debe dar idéntico.

### A2. Compartimentos y claves (lo usa la parte B; se construye aquí)

- Un **compartimento** es la unidad que se cifra con una misma clave:
  - `admin`: usuarios, permisos, asignaciones, equipos, épocas de claves y datos de la entidad;
  - `mod:<módulo>`: datos de un módulo que no cuelgan de un expediente (p. ej. `mod:contabilidad`, `mod:clientes`,
    `mod:configuracion`);
  - `exp:<id de expediente>:<módulo>`: datos de un módulo que cuelgan de un expediente (p. ej. la obra de un
    expediente).
- Clave de un compartimento = HKDF-SHA256(clave maestra, info = `"CerenGEST v2|" + época + "|" + compartimento`).
  La época es un entero que empieza en 1 (ver B5).
- `cerengest/sync_mapa.py`: para **cada tabla sincronizada**, su módulo y cómo se obtiene su expediente (una
  columna propia, la del registro padre, o ninguno). Prueba que falla si existe una tabla sin entrada: quien añada
  una tabla está obligado a decidir su compartimento. Reparto de partida:

  | Módulo | Tablas | ¿Por expediente? |
  |---|---|---|
  | `admin` | usuarios, usuario_permisos, usuario_expedientes, dispositivos, metadatos (las claves sincronizadas), épocas | no |
  | `configuracion` | categorias_encargo, campos_ficha, tipos_encargo, fases_facturacion, calc_parametros, calc_coste_*, calc_precios, catalogo_tareas, tareas_sugeridas, actividades, personas_equipo, tecnicos, festivos, ausencias, personas_coste, procedencias, actividades_estudio | no |
  | `clientes` | terceros, comprobaciones_vies | no |
  | `expedientes` | expedientes, expediente_personas, expediente_tecnicos, expediente_datos, ficha_versiones, notas_expediente, notas_adjuntos, expediente_contactos (B3) | sí |
  | `honorarios` | presupuestos, hitos_facturacion, proformas, pem_estimaciones, autopromocion | sí |
  | `honorarios` | obras_coste | no |
  | `horas` | partes_horas | sí si el parte es de un expediente; si no, `mod:horas` |
  | `documentos` | documentos | sí |
  | `obra` | las tablas de P9 | sí |
  | `contabilidad` | cuentas, bolsas, asientos, apuntes, operaciones, iva_lineas, bienes, ejercicios, ejercicios_historial, documentos_recibidos, viviendas_afectas, gastos_vivienda, avisos_ignorados, uso_lector, extractos, movimientos_banco, movimiento_operaciones, reglas_banco | no |
  | `impuestos` | presentaciones | no |

  (Las tablas que añadan P3, P4 y posteriores se incorporan con el mismo criterio.)
- Si una fila cambia de expediente, se envía una baja en el compartimento antiguo y un alta en el nuevo.
- **Columnas que viajan juntas.** En el mapa se declaran grupos de columnas que solo tienen sentido juntas
  (importes de una proforma; entrada, resultado e importes de un presupuesto; base, porcentaje y cuota de una línea
  de IVA). Si cambia una columna del grupo, el evento lleva todas. Evita filas con la base de un equipo y la cuota
  de otro.

### A3. Formato del diario, versión 2

Archivo: `<carpeta>/<entidad>/g<generación>/<usuario>/<dispositivo>.cglog`. Una línea por evento:

```
2:<etiqueta>:<seq>:<hash_anterior>:<carga>:<firma>
```

- `etiqueta`: 16 caracteres hexadecimales de SHA-256(clave del compartimento + `"etiqueta"`). Permite a cada equipo
  saber qué líneas puede descifrar sin revelar qué compartimento es.
- `seq`: contador del archivo, desde 1, sin huecos.
- `hash_anterior`: 16 hex de SHA-256 de la línea anterior completa (`0…0` en la primera).
- `carga`: base64 de `nonce (12 bytes) + AES-256-GCM(evento en JSON)`, con datos asociados
  `entidad|generación|dispositivo|seq|etiqueta|hash_anterior`.
- `firma`: base64 de la firma Ed25519 del equipo sobre todo lo anterior de la línea. Cada equipo tiene su par de
  claves de firma; la privada, en el almacén de Windows (`firma:<entidad>`); la pública, en `dispositivos`.
- El evento conserva los campos actuales (`tabla`, `op`, `pk`, `valores`, `id`, `hlc`, `disp`, `usr`).

Comprobaciones al leer (cualquier fallo detiene la sincronización de **ese** archivo, deja aviso y no aplica nada
de él): secuencia sin huecos, cadena de hashes, firma válida de un equipo dado de alta, descifrado correcto, y que
la tabla y la fila del evento pertenezcan al compartimento de la clave que lo descifró. Cada equipo recuerda, por
archivo, el último `seq` y su hash (`sync_lecturas` ampliada): si el archivo ya no los contiene, es que lo han
recortado o sustituido.

Reloj: un sello HLC recibido que vaya más de 24 horas por delante de la hora del equipo se rechaza con aviso (un
equipo con la fecha mal puesta no debe ganar todos los conflictos).

### A4. Foto consolidada y alta de un equipo de socio

- Foto: copia completa de la base, cifrada con la clave maestra, en
  `<carpeta>/<entidad>/g<generación>/_fotos/<AAAA-MM>_<dispositivo>.cgfoto`, con la lista de (archivo de diario,
  último `seq` incluido) guardada dentro. La escribe un equipo de socio la primera vez que sincroniza cada mes, y al
  vincular la entidad por primera vez. Se conservan las 3 más recientes de cada equipo.
- **Los diarios no se recortan nunca** (son pequeños y los equipos con acceso limitado se reconstruyen con ellos).
- Unirse con la clave de recuperación (`entidad.unirse_a_entidad`): toma la foto más reciente, la restaura con
  clave local, aplica las migraciones que falten y después los diarios a partir de lo que la foto incluye. Si no
  hay foto, error en llano: «Abre CerenGEST en un equipo que ya tenga la entidad y sincroniza».
- Prueba: unirse desde una foto antigua más diarios da exactamente lo mismo que el equipo de origen.

### A5. Sincronización dentro de la aplicación

1. Pantalla «Configuración → Sincronización» (solo socios): vincular la entidad a la carpeta de sincronización de
   «Este equipo» (primera vez: sube todo y hace la primera foto), estado (último envío y recepción, cambios
   pendientes, equipos conocidos con su último cambio, avisos) y «Sincronizar ahora». En la pantalla de entidades
   (P5): «Unirme a una entidad que ya existe» (carpeta, id, usuario y clave de recuperación).
2. Automática: al abrir la entidad, cada 5 minutos y al cerrar. La hace un hilo aparte **con su propia conexión**
   a la base (la conexión de la web no se comparte) y `PRAGMA busy_timeout = 5000` en ambas. Si Dropbox no está
   disponible, no es un error: se reintenta. El estado se guarda en `metadatos` (claves locales) y se ve en la
   cabecera con un punto de color y la hora.
3. Tras aplicar un lote: `PRAGMA foreign_key_check`; lo que falle se guarda como aviso («el expediente X apunta a un
   cliente que otro equipo ha borrado»), no se deshace nada.
4. **Cambios cruzados.** Cuando un cambio recibido pisa un valor que este equipo había cambiado y aún no había
   visto pisado (dos personas cambiaron el mismo campo), se guarda en `sync_avisos` (local): tabla, fila, campo,
   valor de aquí, valor que ha ganado, quién y cuándo. Pantalla «Cambios cruzados» para revisarlos y, si procede,
   reponer el valor (que es un cambio nuevo). Aviso en Inicio mientras haya sin revisar.
5. **Códigos repetidos.** Pantalla para resolver los que ya detecta `codigos_duplicados` (expedientes, clientes) y
   los nuevos de proformas: enseña los dos registros y permite renumerar uno con el siguiente libre.
6. Los avisos de año cerrado con movimientos nuevos («revisar») siguen como están.
7. El historial de cambios de P2 se alimenta también de lo recibido.

### A6. Pruebas de la parte A

Simulaciones con dos y tres «equipos» en carpetas temporales (como las actuales), más: línea quitada del medio,
dos líneas intercambiadas, línea copiada de otro archivo, archivo recortado por el final ya leído, firma de un
equipo no dado de alta, evento de una tabla dentro de la clave de otro compartimento, reloj adelantado, dos equipos
cambiando campos distintos y el mismo campo del mismo registro, columnas que viajan juntas, unión desde foto, y
sincronización en segundo plano mientras la web escribe.

### Criterios de aceptación de la parte A

- Dos equipos de socios trabajando a la vez durante una sesión de prueba (crear expediente, presupuesto, gasto,
  cobro, cierre de año) terminan con bases idénticas tabla a tabla.
- Ninguna de las manipulaciones de A6 pasa sin aviso ni llega a aplicarse.
- Con Dropbox parado, la aplicación funciona y sincroniza al volver.
- Suite completa en verde.

## Lo que deja la parte A y afecta a la parte B (18/11/2026)

Detalle en `docs/decisiones.md`, sección «P6, parte A». Lo que hay que saber antes de empezar la B:

- **Rama:** crear `p06b-…` desde `p06a-sincronizacion`. Esquema en M39 (siguiente libre M40).
- **Módulos:** `sync_mapa` (compartimentos y claves), `sync_diario` (línea, firma y `Llavero`), `sync_recepcion`
  (leer, comprobar y aplicar; avisos), `sync_fotos`, `sync_hilo`, `sync_codigos`. `sincronizacion.py` queda en ~700
  líneas: lo nuevo de la B va en módulos propios (`sync_accesos.py`, paquetes y solicitudes).
- **Llavero:** `Llavero(maestra)` deriva todo (equipos de socio, `completo = True`: una línea ilegible es error).
  Para un equipo limitado: `Llavero()` y `anadir(compartimento, epoca, clave=...)` con las claves del paquete; con
  `completo = False` las líneas que no se pueden leer se saltan. `para_escribir` usa la época más reciente que conoce.
- **Épocas:** `compartimento_epocas (compartimento, epoca, desde_hlc)` ya existe en admin y la usan los anuncios de
  compartimentos de expediente (época 1). `llavero_de_socio` añade todas sus filas, también las de `mod:` si B5 las
  crea.
- **Comprobación por fila** (`sync_recepcion._comprobar_fila`): ya rechaza una fila fuera de su compartimento si el
  usuario del equipo no es socio. B4 añade ahí el nivel 2 en el módulo, la asignación del expediente en la fecha del
  evento y que el equipo esté activo (hoy `dispositivos` no tiene `activo`).
- **Alta de equipos:** hoy un equipo se da de alta solo con su fila de `dispositivos` cifrada con la clave admin
  (`_clave_publica`). Un equipo limitado no tiene esa clave: su alta la escribe el socio que aprueba la solicitud (B1).
- **Fotos:** solo las hace un equipo con la maestra (`llavero.completo`). Unirse exige foto.
- **Carpeta de intercambio por colaborador** (decisión del 17/11): `sync_recepcion._diarios` solo recorre
  `g<n>/<usuario>/`; habrá que añadir las carpetas de intercambio.
- **Pruebas:** `conftest.equipo_nuevo()` conserva las claves de firma (`firma:…`) del almacén anterior, porque cada
  equipo de una prueba sigue sincronizando.

---

## Parte B · equipos con acceso limitado

### B1. Alta de un equipo

1. En el equipo nuevo, pantalla de entidades → «Pedir acceso a una entidad»: carpeta de sincronización, id de la
   entidad y nombre de usuario. Genera sus claves (firma Ed25519 y recepción X25519; privadas al almacén de
   Windows), escribe `g<generación>/_solicitudes/<usuario>-<dispositivo>.json` (usuario, equipo, claves públicas,
   fecha) y enseña un **código de comprobación** de 8 cifras (derivado de las claves públicas).
2. En el equipo de un socio, «Usuarios → Equipos»: aparece la solicitud. El socio comprueba el código por teléfono
   con la persona, elige a qué usuario pertenece y aprueba. Se crea la fila en `dispositivos`.
3. El equipo del socio escribe el **paquete de acceso** para ese equipo:
   `g<generación>/_accesos/<dispositivo destino>.<dispositivo emisor>.cgacc`, cifrado para la clave pública de
   recepción del destino (X25519 efímera + HKDF + AES-256-GCM) y firmado por el emisor.
4. Un equipo de otro socio se da de alta igual o con la clave de recuperación (A4); su paquete lleva la maestra.

### B2. Paquete de acceso de un usuario limitado

Contiene, y nada más:
- las claves de sus compartimentos: para cada expediente asignado, las de los módulos que tiene con nivel ≥ 1
  (`exp:<id>:<módulo>`), y `mod:horas` si tiene horas;
- sus permisos (módulos, niveles, alcance) y la lista de sus expedientes;
- los **datos comunes** que necesita para trabajar, como copia de solo lectura: categorías de encargo, campos de
  la ficha, tipos de encargo, listas de la obra (P9), nombre de la entidad y nombres de los usuarios y personas del
  estudio (sin costes);
- las claves públicas de firma de los equipos de socios.

Nunca lleva la maestra, ni claves `mod:` de contabilidad, clientes, configuración, impuestos o personal, ni la de
`admin`. Un usuario limitado no puede tener esos módulos (ya lo valida P2).

El equipo de un socio rehace los paquetes afectados cuando cambian permisos, asignaciones o datos comunes (lo
comprueba en cada sincronización). El equipo destino usa el paquete más reciente (por su sello HLC) con firma válida
de un equipo de socio.

### B3. Copia parcial

- La base del equipo limitado tiene el mismo esquema y sus datos iniciales; los datos comunes se sustituyen por los
  del paquete; del diario solo aplica las líneas cuyas etiquetas conoce. El resto de tablas queda vacío.
- Tabla nueva `expediente_contactos (expediente_id, papel, nombre, telefono, email, orden)`, del módulo
  `expedientes` y por expediente: la mantienen al día los equipos de socios a partir de promotores, representantes
  y técnicos del expediente. Es lo que ve un colaborador en lugar de la ficha completa de clientes.
- Las pantallas de los módulos permitidos deben funcionar con las demás tablas vacías (uniones externas, sin
  saldos ni clientes). Prueba: recorrer todas las pantallas permitidas a un colaborador sobre una copia parcial.
- En un equipo limitado no hay copias con la maestra: su copia diaria va con su clave local. Si pierde el equipo,
  se le da de alta otro.

### B4. Lo que escribe un equipo limitado

- Cifra con las claves de sus compartimentos y firma con la de su equipo.
- Los equipos de socios **solo aplican** un evento de un equipo limitado si: la firma es de un equipo dado de alta
  y activo; el usuario de ese equipo tiene nivel 2 en ese módulo y ese expediente asignado en la fecha del evento;
  y la tabla y la fila pertenecen al compartimento. Si no, se rechaza y queda aviso con el equipo y el usuario.
- Un usuario con nivel 1 (consulta) recibe la clave para leer, pero lo que escriba se rechaza por la regla
  anterior.

### B5. Bajas y cambios de acceso

- **Quitar un expediente o un módulo a un usuario, o dar de baja a un colaborador:** sube la época de los
  compartimentos afectados (`compartimento_epocas (compartimento, epoca, desde_hlc)`, en `admin`). Los eventos
  nuevos se cifran con la clave de la época nueva; los equipos que conservan el acceso la reciben en su paquete. Lo
  ya escrito sigue siendo legible para quien ya lo tenía: no se puede «desleer».
- **Baja de un socio o pérdida de un equipo de socio** (tenía la maestra): rotación de la maestra. Un socio la lanza
  desde «Copias y claves»: clave maestra nueva; generación nueva (`g<N+1>`) en la que su equipo vuelve a subir todo
  (como la primera vez) y hace foto; los demás equipos reciben la maestra nueva por paquete; la carpeta de la
  generación anterior se deja de leer y se puede archivar. Las maestras anteriores se guardan en la tabla
  `claves_anteriores` (compartimento `admin`) para poder restaurar copias antiguas. Hay que imprimir la clave de
  recuperación nueva; la pantalla lo exige antes de terminar.
- Todo alta, baja, aprobación de equipo y rotación queda en el historial de cambios.

### B6. Pruebas de la parte B

Socio A, socio B y colaborador C con un expediente asignado y el módulo `obra` en edición:
C ve su expediente y nada más (tablas de contabilidad y clientes vacías, otros expedientes inexistentes); con todo
el contenido de la carpeta de sincronización y su almacén de claves, C no puede descifrar ninguna línea ajena; un
evento de C sobre contabilidad, sobre otro expediente o con el equipo de otro usuario se rechaza en A y B; al
quitarle el expediente, lo nuevo deja de llegarle; al asignarle otro, lo recibe entero; rotación de la maestra con
tres equipos; solicitud con código de comprobación que no coincide.

### Criterios de aceptación de la parte B

- Las pruebas de B6 en verde.
- Demostración a David con tres carpetas en un mismo PC: socio, socio y colaborador.
- Documento breve en `docs/decisiones.md` con el formato final, qué protege y qué no (por ejemplo: quien tuvo
  acceso conserva lo que ya leyó; quien controle la cuenta de Dropbox puede borrar o retrasar archivos, pero no
  leerlos ni falsificarlos sin que se note).

## Fuera de alcance

Aplicación para móvil (P12). Sincronizar archivos de expediente (lo hace Dropbox). Servidor central.

## Pendiente de confirmar

- Cada cuánto se sincroniza (por defecto 5 minutos).
- Cuántas fotos se conservan (por defecto 3 por equipo).

## Ideas para después

- Comprobar las firmas de un equipo ya conocido antes de descifrar sus líneas (hoy se descifra primero).
- En «Códigos repetidos», mover también la carpeta de documentos del expediente renumerado.
- Restaurar desde «Copias y claves» una copia hecha antes de cambiar la maestra, usando `claves_anteriores`.
- Que un colaborador pueda tener abiertas dos solicitudes de acceso a la misma entidad desde un mismo equipo (hoy la
  segunda sustituye a la primera).
- Pantalla reducida de sincronización en el equipo del colaborador, con «Sincronizar ahora» (hoy tiene el punto de
  la cabecera y la sincronización automática).
