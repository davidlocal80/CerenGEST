# P24 · Entrada, entidades y módulos por entidad

**Objetivo:** que instalar y empezar sea un recorrido lineal (crear una entidad o unirse a una), que cada uno entre
con su usuario y su contraseña sin ver los nombres de los demás, que las entidades se puedan quitar, que cada entidad
tenga solo los módulos que usa y que los extractos del banco no dependan del módulo de contabilidad.

**Origen:** observaciones de David del 25/11/2026 al probar la versión 2026.11.3
(`docs/plan/observaciones_david_2026-11.md`, apartados 1, 2 y 10).

**Depende de:** P5 (claves y entidades), P6 (sincronización y equipos limitados), P15 (entidad de persona y
vínculos) y P23 (facturas expedidas: cambia lo que se puede borrar).
**Desbloquea:** P25 (clases de entidad, vínculos y proyectos) y la parte 2 de P20 (el móvil se da de alta como un
equipo más).

Leer antes: `docs/decisiones.md` en «P2», «P5», «P6, parte A», «P6, parte B», «P15», «P16» y «P23»;
`cerengest/web/lanzador.py` (pantalla de entidades, abrir la última), `cerengest/entidad.py` (`bases_en`,
`crear_entidad`, `unirse_a_entidad`), `cerengest/usuarios.py` (`asegurar_primero`, sesiones recordadas),
`cerengest/web/sesion.py` y `templates/quien.html`, `cerengest/claves.py`, `cerengest/sync_accesos.py`,
`cerengest/sync_limitado.py`, `cerengest/equipo.py`, `cerengest/persona.py` (`endpoint_permitido`),
`cerengest/web/permisos.py` y el menú de `cerengest/web/__init__.py`.

## Estado (25/11/2026)

**Hecha** en la rama `p24-entrada` (esquema M80–M82). Lo decidido y lo no verificado, en `docs/decisiones.md` («P24»);
las pruebas a mano, en `docs/pruebas/entrada_entidades.md` y en el bloque «Entrar, entidades y módulos» de la hoja.
La tarea 9 (proteger las claves) queda para después, por la respuesta 7.

## Estado de partida (25/11/2026, esquema M78)

- **Al abrir**, el programa entra solo en la última entidad usada (`equipo.ultima_entidad`).
- **La pantalla de entidades** enseña todas las bases de la carpeta de datos, también las que el equipo no puede
  abrir. En el PC de David salen las de prueba porque el programa instalado sigue usando `C:\CerenGEST1\datos`.
- **Al crear una entidad** se da de alta un primer socio sin contraseña con el nombre del usuario de Windows
  (`usuarios.asegurar_primero`). Con un solo usuario sin contraseña se entra sin preguntar.
- **«¿Quién eres?»** es un desplegable con todos los usuarios.
- **Unirse como socio** pide la clave de recuperación, que es la clave maestra de la entidad. Los colaboradores
  piden acceso con un código de 8 cifras que aprueba un socio y reciben un paquete con solo sus claves (P6 B).
- **No se puede borrar** ninguna entidad.
- **Módulos:** solo existen los permisos de cada usuario según su perfil. Una entidad de persona física enseña el
  menú completo del estudio; P15 solo esconde lo que es exclusivo de una persona en la comunidad.
- **Bancos** (importar extractos, apuntar, conciliar) cuelga del módulo de contabilidad (`permisos.py`).
- **Claves:** todas en el almacén de credenciales de Windows.

## Reglas de esta fase (no se discuten)

1. La clave de recuperación nunca se pide para el uso normal: solo para recuperar una entidad cuando se pierden
   todos los equipos o la contraseña del último administrador.
2. Nadie conoce la contraseña de otro. El administrador da de alta a la persona; la contraseña la elige ella al
   entrar la primera vez.
3. Ninguna pantalla enseña entidades que el equipo no puede abrir ni nombres de usuarios antes de entrar.
4. Una entidad real no se elimina sin una exportación completa previa (cifrada y en Excel) guardada fuera de la
   carpeta de datos. Libros y facturas se conservan al menos 4 años, y desde P23 hay facturas expedidas.
5. Quitar un módulo lo esconde; nunca borra sus datos.
6. Nada de esto cambia el formato del diario de sincronización sin una prueba con un equipo de la versión anterior.

## Ronda de definición con David (antes de empezar)

1. **Al abrir el programa:** ¿entrar en la última entidad (pantalla de usuario y contraseña, con «Entrar en otra
   entidad» debajo) o preguntar siempre? (Propuesta: la última.)
2. **Administradores:** ¿en CEREN, los dos socios? (Propuesta: sí, para que nadie dependa de uno solo.)
3. **Entidades de prueba:** casilla «Es de prueba» al crearlas; se borran sin exportación. ¿Las de prueba que hay hoy
   en tu PC se marcan como tales al actualizar? (Propuesta: se listan para que tú marques cuáles.)
4. **Eliminar para todos:** ¿solo un administrador, con la clave de recuperación como confirmación? (Propuesta: sí.)
5. **Módulos de partida por tipo** (se ajustan al crear y después en Configuración):
   - estudio: todos;
   - persona con actividad propia: economía, bancos, contabilidad, impuestos, facturas recibidas y, si se marca,
     expedientes y facturación;
   - solo economía personal: economía, bancos y facturas recibidas.

   (Propuesta: estos.)
6. **Movimientos de otra entidad en un extracto:** ¿se mandan como propuesta por el vínculo de P15 y se confirman al
   otro lado? (Propuesta: sí; en P24 solo entre una persona y su comunidad, y en P25 con cualquier vínculo.)
7. **Proteger las claves** (lo está pensando David; observaciones, apartado 10). Opciones: Windows Hello con el chip
   TPM, contraseña al abrir la entidad, llave FIDO2, o seguir como hoy. Los equipos de respaldo no tienen chip.
   (Propuesta: dejar preparada la elección por equipo y hacer en esta fase solo lo que David decida; si no ha
   decidido al llegar a esa tarea, se deja para después.)

### Respuestas de David (25/11/2026)

1. Sí: la última entidad, con usuario y contraseña, y «Entrar en otra entidad» debajo.
2. Sí: «administrador» es el socio de siempre; en CEREN, los dos.
3. Sí: las de prueba que ya hay se listan para que David marque cuáles.
4. Sí: solo un administrador, con su contraseña y la clave de recuperación.
5. Cambia: persona con actividad: facturación (siempre), contabilidad, impuestos, bancos, economía, facturas
   recibidas, agenda (con las vacaciones), presupuestos (que arrastran expedientes), clientes y proveedores, Claude y
   paneles. Solo economía personal: economía, bancos, facturas recibidas, agenda, Claude y paneles. Los paneles
   enseñan solo lo de los módulos activos; la guía «Desde el móvil» no es un módulo.
6. Sí, y en los dos sentidos: un movimiento de la comunidad que es de un socio llega a la entidad del socio igual.
7. De momento nada nuevo: las claves siguen en el almacén de Windows (la tarea 9 queda para después).

Además: bancos y facturas recibidas con permiso propio (quien tiene contabilidad conserva lo mismo); las copias de
seguridad se quedan al quitar o eliminar, salvo las de una entidad de prueba eliminada; la contraseña de un
colaborador vale solo en su equipo.

## Tareas (alcance por defecto)

1. **Pantalla de entidades nueva.**
   - La primera vez, solo «Crear una entidad» y «Unirme a una entidad», y la demo como enlace pequeño aparte.
   - Después, solo las entidades que este equipo puede abrir. Las bases que no puede abrir no se enseñan; si las
     hay, una línea en «Este equipo» para revisarlas.
   - Al arrancar, según la pregunta 1.
2. **Crear una entidad con administrador.**
   - Se piden nombre, tipo y código de la entidad, y nombre, usuario y contraseña del administrador (dos veces, con
     el mínimo de siempre).
   - Casilla «Es de prueba».
   - La clave de recuperación se enseña y no se sigue hasta confirmar que está impresa.
   - Desaparece la creación automática de un primer socio sin contraseña.
3. **Entrar sin lista de nombres.**
   - Usuario y contraseña escritos. «Recordarme en este equipo» sigue igual.
   - Quien no tenga contraseña (entidades de antes) tiene que ponerse una al entrar.
   - Con la clave de recuperación, un administrador puede poner contraseña nueva a cualquier usuario.
4. **Invitaciones.**
   - El administrador da de alta a la persona (nombre, usuario y perfil) y genera un código de invitación de un solo
     uso, con caducidad.
   - «Unirme a una entidad»: carpeta compartida de Dropbox, código de la entidad, usuario y código de invitación. El
     equipo enseña un código de 8 cifras que el administrador aprueba, como hoy con los colaboradores.
   - El paquete que recibe el equipo lleva las claves que tocan a su perfil: **un socio recibe la de la entidad
     entera sin conocer la clave de recuperación**; un colaborador, solo sus compartimentos, como hoy. Se amplía lo
     de P6 B; el formato del paquete y del diario no cambia.
   - Al entrar la primera vez, la persona elige su contraseña.
   - «Unirme con la clave de recuperación» queda solo como recuperación, dentro de «Otras opciones».
5. **Quitar y eliminar.**
   - «Quitar de este equipo»: cualquier usuario. Borra la copia local y sus claves del almacén de Windows y pregunta
     si deja una copia final en la carpeta de copias. La entidad sigue en los demás equipos y en Dropbox.
   - «Eliminar la entidad para todos»: solo un administrador, según la pregunta 4. Borra la carpeta de la entidad en
     Dropbox; los demás equipos lo ven al sincronizar y se les ofrece quitarla.
   - Una entidad real exige antes la exportación completa (regla 4); una de prueba, no.
6. **Módulos por entidad.**
   - Tabla de los módulos activos de la entidad (migración M80), con su módulo de configuración.
   - Al crear: lista «¿Qué vas a usar?» marcada según el tipo (pregunta 5). Se cambia en Configuración.
   - Las dependencias se respetan: facturación e impuestos piden contabilidad; horas, obra y documentos piden
     expedientes. Quitar uno que otro necesita avisa y quita los dos.
   - Un módulo inactivo no sale en el menú ni en la ayuda, y sus rutas dan 404, para todos los usuarios. Los permisos
     de cada usuario siguen aplicándose dentro de lo activo.
   - CEREN y las entidades que ya existen quedan con todos sus módulos; las de persona, con los de su tipo, que la
     persona revisa la primera vez.
7. **Bancos como módulo propio.**
   - «Bancos» deja de colgar de contabilidad: importar, apuntar y conciliar con su propio permiso.
   - En una entidad sin contabilidad, al apuntar un movimiento solo se ofrecen tipos de la economía personal (gasto
     de una categoría, ingreso, traspaso entre mis cuentas, «es de la comunidad»). Por dentro sigue siendo la misma
     contabilidad.
8. **Movimientos de la otra entidad.**
   - Un movimiento del extracto se puede marcar «es de (entidad vinculada)». Queda como deuda entre las dos en la
     propia, y viaja cifrado por el vínculo de P15 como propuesta.
   - Al otro lado aparece en una bandeja y alguien lo confirma o lo rechaza, con su factura si la tiene.
   - Nunca se importa el mismo extracto en las dos entidades: si se intenta, avisa.
9. **Proteger las claves** (solo lo que David decida en la pregunta 7).
   - Elegir por equipo en «Este equipo»: almacén de Windows (como hoy), Windows Hello o contraseña al abrir.
   - Windows Hello solo se ofrece si la clave queda en el chip TPM; si no hay chip, se dice.
   - La llave FIDO2 necesita una librería nueva: solo con el permiso de David.
10. **Demo, ayuda y pruebas.**
    - Ayuda y `docs/pruebas/` al día. Bloque nuevo en `docs/pruebas/pruebas.json`, y el bloque 1 («Instalar y
      actualizar») cambia: ya no se entra sin contraseña.
    - Pruebas de: crear con administrador, entrar sin lista, invitación de socio y de colaborador con un código
      bueno, uno caducado y uno usado, quitar y eliminar (real y de prueba), módulos y dependencias, rutas de un
      módulo inactivo, bancos sin contabilidad y un movimiento que pasa a la otra entidad.

## Criterios de aceptación

- En un equipo limpio, lo primero que se ve son dos opciones, y no aparece ningún nombre de entidad ni de usuario.
- Un segundo socio se une con una invitación, sin que nadie le dicte la clave de recuperación, y sincroniza con el
  primero.
- Una entidad de prueba se elimina; una real no se elimina sin su exportación.
- Una entidad de solo economía personal no enseña expedientes, obra, nóminas ni modelos, e importa y apunta un
  extracto.
- Un movimiento marcado «es de la comunidad» llega a la comunidad y se apunta al confirmarlo, una sola vez.
- Suite completa en verde; pantallas nuevas en `test_todas_las_pantallas`.

## Esquema

Migraciones desde **M80** (P26 usó la M79): módulos activos de la entidad, invitaciones (sin la clave: solo su resumen y su estado),
marca «de prueba» en los metadatos, y la bandeja de movimientos llegados de otra entidad. Todas las tablas, en
`sync_mapa.py`; todas las rutas, con su módulo.

## Fuera de alcance

Clases de entidad sin actividad, vínculos con varias entidades, proyectos y UTE (P25). La aplicación del móvil
(P20, parte 2), aunque se da de alta con la invitación de esta fase.

## Ideas para después

(vacío)
