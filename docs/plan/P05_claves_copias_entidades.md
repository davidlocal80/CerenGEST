# P5 · Claves, copias de seguridad y entidades

**Objetivo:** que perder un equipo, una clave o un archivo no suponga perder datos; que las copias se puedan
restaurar desde la aplicación; y que se pueda elegir, crear e importar entidades sin la línea de órdenes.

**Depende de:** P2 (solo los socios ven claves y copias). **Desbloquea:** P6, P16 y el hito A (datos reales).

Leer antes: `cerengest/claves.py`, `entidad.py`, `copias.py`, `equipo.py`, `web/__main__.py` y, en
`docs/decisiones.md`, «Arquitectura» (copias, portabilidad, clave de recuperación).

## Estado de partida (comprobado el 16/11/2026)

- Una sola clave de 32 bytes por entidad hace de todo: cifra la base local (`PRAGMA key`), cifra los diarios
  (derivada con HKDF), cifra las copias y es la clave de recuperación. Está en el almacén de Windows como
  `CerenGEST / entidad:<id>`.
- `entidad.cambiar_clave` hace `PRAGMA rekey` y **después** guarda la clave nueva en el almacén: si ese guardado
  falla, la base queda cifrada con una clave que solo estaba en memoria. Nadie la llama desde la web.
- `claves.guardar_en_almacen` pisa sin avisar la clave de otra base con el mismo id (ya ocurrió con la demo el
  15/11/2026).
- Copias: `copias.copia_si_toca` al arrancar (una al día), rotación 7/4/12, verificación con `quick_check`. Carpeta
  por defecto dentro del proyecto, en el mismo disco que los datos. `copias.restaurar`,
  `exportar_con_contrasena` e `importar_exportacion` existen y tienen pruebas, pero **no tienen pantalla**.
- No se hace copia antes de migrar el esquema.
- La entidad se elige con `--entidad` al arrancar; sin él, se abre la demo. `crear_app(con, …)` captura la conexión
  para toda la vida del proceso.
- Servidor de desarrollo de Flask, un solo hilo.

## Diseño: dos claves por entidad

| Clave | Para qué | Dónde vive | Quién la tiene |
|---|---|---|---|
| **Maestra** (32 bytes) | Es la clave de recuperación. De ella salen las claves de los diarios (P6). Cifra las copias de seguridad y las fotos consolidadas. | Almacén de Windows, `entidad:<id>`; impresa por los socios | Solo los socios |
| **Local** (32 bytes) | Cifra la base de este equipo (`PRAGMA key`). No sale del equipo ni se imprime. | Almacén de Windows, `local:<id>` | Cada equipo la suya |

Con esto, cambiar la clave maestra no obliga a volver a cifrar las bases locales, y un equipo de un colaborador
(P6) puede tener base propia sin tener la maestra. Si se pierde la local, la base de ese equipo se rehace desde una
copia o desde los diarios con la maestra.

## Tareas

1. **Almacén que no pisa.** `claves.guardar_en_almacen(nombre, clave, sustituir=False)`: si ya hay una clave
   distinta con ese nombre y `sustituir` es falso, lanza `ClaveYaExiste` con un texto en llano. Las funciones que
   de verdad sustituyen (rotar) lo piden a propósito. Prueba del caso de la demo duplicada.
2. **Clave local.**
   - `entidad.abrir_entidad` intenta abrir con la clave local; si no existe o no abre, con la maestra (bases
     anteriores a esta fase). Si abrió con la maestra, convierte: genera la local, **la guarda en el almacén
     primero**, hace `PRAGMA rekey`, cierra, vuelve a abrir con la local y comprueba; solo entonces da la conversión
     por hecha. Si se interrumpe a medias, el siguiente arranque repite el intento con las dos claves.
   - `crear_entidad`, `unirse_a_entidad`, `importar_exportacion` y `restaurar_con_recuperacion` crean ya la base con
     clave local y guardan las dos.
   - `restaurar_con_recuperacion` sobre una base cuya clave local se perdió: no puede abrirla (es lo esperado);
     el mensaje remite a restaurar una copia o a reconstruir desde los diarios.
   - Rotar la clave local (`entidad.rotar_clave_local`): guardar la nueva con nombre provisional, `rekey`,
     verificar reabriendo, promover el nombre y borrar la anterior. Sustituye a `entidad.cambiar_clave`, que se
     elimina (la rotación de la maestra es de P6).
   - Pruebas: conversión de una base antigua, interrupción simulada tras guardar la clave y antes del `rekey`,
     interrupción tras el `rekey`, rotación.
3. **Copias cifradas con la maestra.** `copias.hacer_copia` deja la copia cifrada con la clave maestra (para que
   se pueda restaurar en cualquier equipo con la clave de recuperación): copia con la API de copia de SQLite a un
   temporal con la clave local, lo reabre, `PRAGMA rekey` a la maestra, verifica y renombra. `copias.restaurar`
   hace el camino inverso y deja la base con la clave local del equipo. Comprobar con una prueba que una copia
   hecha en el «equipo A» se restaura en el «equipo B» (otro almacén) con solo la clave de recuperación.
   Las copias antiguas (cifradas con la que hoy es a la vez local y maestra) siguen valiendo.
4. **Copia antes de migrar.** Si al abrir la versión del esquema es anterior a la del programa, antes de migrar se
   copian los archivos de la base (`.cgdb`, `-wal`, `-shm`) a `<datos>/antes-de-migrar/<id>_M<nn>_<fecha>/`. Se
   conservan las 5 últimas. Si la migración falla, el mensaje dice dónde está esa copia.
5. **Destinos y avisos.**
   - «Este equipo» admite una segunda carpeta de copias (`copias2`, opcional): cada copia diaria se duplica allí
     (si la carpeta no está disponible —disco externo desenchufado— se avisa y se sigue).
   - Aviso en «Este equipo» si la carpeta de copias está en la misma unidad que los datos y no hay segunda carpeta.
   - Aviso en Inicio si la última copia tiene más de 7 días, y si hace más de 12 meses que no se prueba una
     restauración.
6. **Pantalla «Configuración → Copias y claves»** (solo socios). Sale de Inicio el bloque de copias.
   - Lista de copias (fecha, tamaño, dónde), «Hacer copia ahora».
   - «Probar esta copia»: la restaura en una carpeta temporal, la abre, pasa `quick_check` y
     `foreign_key_check`, cuenta expedientes, clientes y asientos y comprueba que debe = haber; enseña el resumen,
     borra la carpeta temporal y anota la fecha de la prueba (`metadatos`, clave local `copia_probada`).
   - «Restaurar esta copia»: pide escribir el nombre de la entidad para confirmar. Como la conexión está abierta,
     la restauración se deja **pendiente para el siguiente arranque**: se escribe
     `%APPDATA%\CerenGEST\pendiente-<entidad>.json` y se pide cerrar y abrir. `web/__main__.py` ejecuta lo
     pendiente antes de abrir la entidad (la base actual se aparta, como ya hace `copias.restaurar`).
   - «Exportar la entidad con contraseña» (archivo `.cgexp` a la carpeta de exportaciones) y «Exportar en abierto»
     (Excel, y también un SQLite sin cifrar), cada una con su aviso de que el archivo sale sin la protección del
     programa.
   - «Clave de recuperación»: pide la contraseña del socio, enseña la clave en una página para imprimir (sin
     caché) y recuerda que hay que guardarla fuera del ordenador.
   - «Cambiar la clave de este equipo» (rota la local).
7. **Elegir, crear e importar entidades desde la aplicación.**
   - `web/__main__.py` sin `--entidad` abre la última entidad usada en ese equipo (`equipo.json`, clave
     `ultima_entidad`); si no hay ninguna, la pantalla de entidades.
   - Pantalla «Entidades» (fuera de cualquier entidad): lista las bases de la carpeta de datos que tienen clave en
     este equipo, con nombre, tipo y fecha del último uso; «Abrir», «Crear entidad nueva» (id, nombre, tipo → enseña
     la clave de recuperación como en P1), «Importar una exportación» (archivo y contraseña), «Abrir con la clave
     de recuperación» (base sin clave en este equipo) y «Abrir la demo».
   - Arquitectura: un envoltorio WSGI (`web/lanzador.py`) que atiende `/entidades…` y delega el resto en la
     aplicación de la entidad abierta. «Cambiar de entidad» (en la cabecera) cierra la conexión, descarta esa
     aplicación y vuelve a la pantalla de entidades. **Una entidad cada vez por proceso.** No se toca la forma en
     que `crear_app` y los módulos `*_web.py` reciben `con`.
   - La entidad abierta está siempre a la vista en la cabecera; la demo, con una banda «DATOS DE PRUEBA».
   - La sesión de P1 vale para el proceso; el usuario de P2 se elige al abrir cada entidad.
8. **Servidor.** Sustituir el servidor de desarrollo de Flask por `waitress` con un solo hilo (la conexión a la base
   no se comparte entre hilos). Añadirlo a las dependencias. Mismo puerto y misma dirección.
9. **Comprobación de salud.** `python -m cerengest.mantenimiento comprobar --entidad <id>`: `quick_check`,
   `foreign_key_check`, debe = haber en todos los asientos, operaciones activas sin asiento, documentos anotados
   cuyo archivo no existe. Se ejecuta sola una vez por semana al arrancar y deja un aviso en Inicio si encuentra
   algo. Solo informa; no arregla.

## Criterios de aceptación

- La demo y `ceren_prueba` de hoy se abren tras la conversión, y sus copias antiguas se pueden restaurar.
- Prueba de extremo a extremo: crear entidad, apuntar algo, copia, «perder el equipo» (carpeta de datos y almacén
  vacíos), restaurar en otro con la clave de recuperación: todo está.
- Interrumpir la conversión o la rotación en cualquier punto nunca deja una base que no se pueda abrir.
- Desde la aplicación se puede crear una entidad, cambiar a otra y volver, sin la línea de órdenes.
- Suite completa en verde.

## Pendiente de confirmar

- Carpeta del segundo destino de copias (David: disco externo o segunda nube).
- Si la exportación en abierto a SQLite hace falta además del Excel (por defecto, sí: es barata).

## Fuera de alcance

Sincronización, rotación de la clave maestra, altas y bajas de equipos (P6). Instalador (P16).

## Ideas para después

(vacío)
