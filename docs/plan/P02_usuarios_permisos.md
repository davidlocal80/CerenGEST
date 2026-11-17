# P2 · Usuarios, permisos por módulo y por expediente, e historial de cambios

**Objetivo:** que cada persona entre con su usuario, vea solo los módulos y los expedientes que le corresponden, y
que quede registrado quién hizo cada cambio.

**Depende de:** P1. **Desbloquea:** P5, P6, P9, P13 y el hito A.

## Decisiones de David (16/11/2026)

- Los permisos son **por módulo**: un colaborador puede entrar al diario de obras sin ver contabilidad ni
  configuración.
- Un usuario con acceso limitado ve **solo los expedientes que tiene asignados**; el resto no aparece en listas,
  buscadores ni enlaces.
- Los colaboradores trabajarán **en su propio equipo**, con una copia que solo contiene lo suyo y sin las claves de
  lo demás. Esa parte (protección por claves) se hace en **P6**. Esta fase hace la parte de la aplicación: quién es
  cada uno, qué pantallas ve y qué expedientes. Las dos capas usan **la misma lista de módulos**, definida aquí.

## Qué protege esta fase y qué no

En un equipo con la entidad completa (el de un socio), los permisos impiden el uso normal de lo no autorizado, pero
la base de ese equipo lo contiene todo: no protegen frente a alguien que tenga la clave de la entidad. Por eso un
usuario limitado no debe trabajar con la entidad completa en su equipo hasta que P6 esté hecha. Debe decirse así
en la pantalla de usuarios.

## Estado de partida

- Tablas `usuarios (id, nombre, creado)` y `dispositivos`; `personas_equipo.usuario_id`. Solo las rellena la
  sincronización (`sincronizacion.vincular`).
- `asientos.usuario_id`, `operaciones.usuario_id`, `documentos.usuario_id`, `ejercicios_historial.usuario_id` existen,
  y las funciones aceptan `usuario_id`, pero la web nunca lo pasa: queda siempre vacío.
- No hay historial local de cambios: `sync_cambios` se vacía al enviar.
- Menú en `web/__init__.py` (`AREAS`), con prefijos de ruta por opción.

## Módulos (lista única para permisos y, en P6, para claves)

| Código | Qué incluye | Rutas actuales |
|---|---|---|
| `expedientes` | Lista y ficha de expedientes, personas y técnicos del expediente, bloc de notas (P4) | `/expedientes…` salvo lo de otros módulos |
| `clientes` | Clientes y proveedores | `/terceros…` |
| `honorarios` | Calculadora, presupuestos, hitos de facturación, proformas, PEM, costes de obras | `/calculadora` (uso), `/presupuestos…`, `/expedientes/<id>/presupuesto…`, `/pem…`, `/proforma…`, `/costes-obras` |
| `horas` | Partes de horas | `/horas…` |
| `documentos` | Documentos del expediente, archivo, correos y fotos (P8) | `/expedientes/<id>/documento`, `/documentos…` |
| `obra` | Seguimiento de proyecto y obra: diario, visitas, actas, plazos, trámites (P9) | (P9) |
| `contabilidad` | Operaciones, movimientos, IVA, bienes, cierre, diario, facturas emitidas, recibidos, internacional, bancos | `/contabilidad…` salvo modelos, `/recibidos…` |
| `impuestos` | Modelos de la AEAT | `/contabilidad/modelos…` |
| `personal` | Personal y nóminas (P13) | (P13) |
| `paneles` | Paneles e informes (P12) | (P12) |
| `configuracion` | Datos del estudio, configuración de la calculadora, bancos y socios, técnicos, equipo, este equipo, copias, exportaciones, usuarios | `/estudio`, `/categorias`, `/calculadora/…` (los `POST` de configuración), `/contabilidad/bolsas`, `/tecnicos`, `/equipo`, `/este-equipo`, `/copias…`, `/exportar…`, `/usuarios…` |

Niveles por módulo: `0` sin acceso · `1` consulta · `2` edición. Alcance por usuario: `todos` los expedientes o
solo los `asignados`.

Perfiles de partida (plantillas que rellenan los permisos al crear el usuario; después se ajustan uno a uno):

| Perfil | Permisos | Alcance |
|---|---|---|
| Socio | Todo en edición; es el único que administra usuarios y ve copias, claves y exportaciones | todos |
| Empleado | `expedientes`, `clientes`, `documentos`, `obra`, `horas`: edición · `honorarios`: consulta · resto: sin acceso | todos |
| Colaborador externo | `obra`: edición · `expedientes`, `documentos`: consulta · `horas`: edición (solo sus partes) · resto: sin acceso | asignados |
| Asesoría | `contabilidad`, `impuestos`: consulta · resto: sin acceso | todos |

## Esquema (la siguiente migración libre; M31 si se sigue el orden del plan)

```
ALTER TABLE usuarios ADD COLUMN perfil TEXT NOT NULL DEFAULT 'socio';      -- socio, empleado, colaborador, asesoria
ALTER TABLE usuarios ADD COLUMN alcance TEXT NOT NULL DEFAULT 'todos';     -- todos, asignados
ALTER TABLE usuarios ADD COLUMN activo INTEGER NOT NULL DEFAULT 1;
ALTER TABLE usuarios ADD COLUMN contrasena TEXT;                           -- scrypt: «scrypt$n$r$p$sal$hash» en base64; NULL = sin contraseña
ALTER TABLE usuarios ADD COLUMN email TEXT;
CREATE TABLE usuario_permisos (
    usuario_id TEXT NOT NULL REFERENCES usuarios(id),
    modulo     TEXT NOT NULL,
    nivel      INTEGER NOT NULL CHECK (nivel IN (0, 1, 2)),
    PRIMARY KEY (usuario_id, modulo)
);
CREATE TABLE usuario_expedientes (
    usuario_id    TEXT NOT NULL REFERENCES usuarios(id),
    expediente_id TEXT NOT NULL REFERENCES expedientes(id),
    desde         TEXT NOT NULL,
    PRIMARY KEY (usuario_id, expediente_id)
);
ALTER TABLE sync_control ADD COLUMN usuario TEXT;                          -- quién está trabajando ahora (local)
CREATE TABLE sync_historial (                                              -- local, no se sincroniza: se rehace desde los diarios
    seq INTEGER PRIMARY KEY AUTOINCREMENT, momento TEXT NOT NULL, usuario TEXT, dispositivo TEXT,
    tabla TEXT NOT NULL, pk TEXT NOT NULL, op TEXT NOT NULL, antes TEXT, despues TEXT
);
CREATE INDEX sync_historial_fila ON sync_historial(tabla, pk);
```

El `id` del usuario sigue siendo un nombre corto en minúsculas («david», «miguel»), como exige la sincronización.
Los usuarios que ya existan quedan como socios. Una entidad sin ningún usuario crea el primero (socio) al abrirse.

## Tareas

1. **Módulo `cerengest/usuarios.py`.** `MODULOS` (código → nombre), `PERFILES`, `crear`, `cambiar`, `desactivar`
   (no se borra: sus cambios conservan su autoría), `fijar_contrasena` (mínimo 10 caracteres; `hashlib.scrypt` con
   sal aleatoria de 16 bytes, n=2**15, r=8, p=1), `comprobar_contrasena` (tiempo constante), `permiso(con, usuario,
   modulo) -> 0|1|2`, `puede(con, usuario, modulo, nivel)`, `asignar_expediente`, `quitar_expediente`,
   `expedientes_visibles(con, usuario) -> None | set[str]` (`None` = todos). Reglas: siempre queda al menos un socio
   activo; solo un socio cambia permisos; nadie se quita a sí mismo el perfil de socio si es el último.
2. **Quién está trabajando.** `bd.usuario_actual` como `contextvars.ContextVar`. Lo fijan la web (en cada petición)
   y los guiones de línea de órdenes (migraciones: usuario «sistema»). `contabilidad.registrar_asiento`,
   `operaciones._guardar`, `operaciones.deshacer`, `ejercicios.cerrar/reabrir`, `documentos.generar/adjuntar` y
   `modelos.autorizar/registrar_presentacion/abrir_rectificacion` usan `usuario_id or bd.usuario_actual.get()`.
   Prueba: una operación apuntada desde la web lleva el usuario en `operaciones.usuario_id` y `asientos.usuario_id`.
3. **Entrada con usuario.** Tras la sesión de arranque de P1:
   - si la entidad tiene un solo usuario activo y sin contraseña, entra directamente como él (caso de hoy);
   - si no, pantalla «¿Quién eres?»: lista de usuarios activos y contraseña. Cinco fallos seguidos → espera de 30 s;
   - «Recordarme en este equipo»: guarda en el almacén de Windows (`servicio «CerenGEST», usuario
     «sesion:<entidad>»`) un testigo aleatorio cuyo hash queda en `metadatos` (clave local `sesion_recordada`, no
     sincronizada). La próxima vez entra sin contraseña. Se anula al cambiar la contraseña o desde «Usuarios»;
   - al caducar por inactividad (P1) se vuelve a esta pantalla, no a la de 403;
   - cabecera de todas las pantallas: nombre del usuario y «Salir».
   El usuario de la sesión de sincronización (`sync_usuario`) propone el usuario por defecto en la lista.
4. **Autorización por ruta, cerrada por defecto.** Cada opción del menú y cada grupo de rutas declara su módulo.
   Implementación: diccionario `MODULO_DE_PREFIJO` en `web/permisos.py` (prefijo de *endpoint* → módulo), resuelto
   por el prefijo más largo, como `area_de`. En `before_request`: `GET` exige nivel 1 y cualquier otro método,
   nivel 2, del módulo del *endpoint*. **Un *endpoint* sin módulo declarado devuelve 403.** Quedan fuera de la
   comprobación solo `static`, `entrar`, `salir` e `inicio`, y las rutas de `/api/aeat/`, que no usan sesión sino
   la clave propia de la extensión (como hasta ahora). Excepciones con nivel propio: administrar usuarios, copias,
   exportaciones y claves → solo perfil socio.
   Prueba obligatoria: recorre `app.url_map` y falla si algún *endpoint* no tiene módulo.
5. **Menú y pantallas.** `base.html` solo pinta las áreas y opciones con nivel ≥ 1. Botones y formularios de
   edición no se pintan con nivel 1 (variable de plantilla `puede_editar`). Inicio enseña solo los bloques de los
   módulos permitidos (un colaborador no ve saldos de bancos ni cobros pendientes).
6. **Alcance por expediente.** Para usuarios con alcance `asignados`:
   - toda consulta que liste expedientes (lista, buscadores, desplegables, Inicio, horas, presupuestos, documentos)
     pasa por `usuarios.filtro_expedientes(con, usuario)`, que devuelve el fragmento SQL y sus parámetros;
   - toda ruta con `<id_expediente>` (o con un objeto que cuelga de un expediente: presupuesto, proforma, documento,
     parte de horas) comprueba que el expediente es visible; si no, **404** (no 403: no se confirma que exista);
   - los módulos sin expediente (`clientes`, `contabilidad`, `impuestos`, `configuracion`, `paneles`) no admiten
     alcance `asignados`: quien lo tenga solo puede tener esos módulos a 0. Se valida al guardar el usuario;
   - en la ficha del expediente, bloque «Quién puede verlo» (solo socios): añadir y quitar usuarios. Al asignar a un
     técnico o persona del estudio que tenga usuario, se propone darle acceso.
   - `horas` con alcance `asignados`: solo ve y edita sus propios partes (`personas_equipo.usuario_id`).
7. **Historial de cambios.** Los disparadores de `sincronizacion.regenerar_disparadores` escriben además en
   `sync_historial` (momento `strftime` UTC, `sync_control.usuario`, `metadatos.sync_dispositivo`, tabla, clave,
   operación, antes y después en JSON). Al aplicar cambios recibidos de otro equipo (`_aplicar`) se inserta la fila
   equivalente con el `usr`, `disp` y la hora del evento. La web fija `sync_control.usuario` al empezar cada
   petición con cambios. Disparadores que impiden `UPDATE` y `DELETE` en `sync_historial`. No se guardan en el
   historial los campos `contrasena`.
   Pantallas: «Historial» en la ficha de expediente, cliente, presupuesto y operación (quién, cuándo, qué campo, de
   qué valor a cuál), y «Configuración → Actividad» con filtro por usuario, fecha y tabla (solo socios).
8. **Pantalla «Configuración → Usuarios»** (solo socios): lista, alta con perfil, tabla de módulos × nivel, alcance,
   expedientes asignados, activar y desactivar, cambiar contraseña, anular sesiones recordadas. Cada usuario puede
   cambiar su propia contraseña desde la cabecera.
9. **Pruebas de autorización** (`tests/test_permisos.py`): con la demo y cuatro usuarios (uno por perfil), para
   cada ruta `GET` del mapa y un `POST` representativo de cada módulo: permitido o 403/404 según la tabla de
   perfiles. Un colaborador con un expediente asignado: ve ese y no otro (lista, ficha, buscador, documento
   de otro expediente por id → 404).

## Criterios de aceptación

- Con el perfil «Colaborador externo» y un expediente asignado: el menú solo enseña lo suyo; no hay forma de
  llegar por dirección escrita a contabilidad, configuración, clientes ni a otro expediente.
- Toda operación, asiento, documento, cierre y presentación hechos desde la web llevan usuario.
- El historial de un cliente enseña sus cambios con usuario y fecha, y no se puede borrar ni editar.
- La entidad de hoy (un solo usuario, sin contraseña) se sigue abriendo sin pasos nuevos.
- Suite completa en verde; ninguna ruta sin módulo.

## Fuera de alcance

Claves por módulo y copia parcial en el equipo del colaborador (P6). Registro de jornada (P13). Doble factor.

## Pendiente de confirmar

- Tabla de perfiles de partida (propuesta arriba; David la revisa al ver la pantalla).
- Si la asesoría debe poder apuntar asientos (hoy: solo consulta).

## Ideas para después

- Etiquetas en llano para los campos del historial (hoy enseña el nombre de la columna).
- Ligar técnicos internos con su usuario para proponer el acceso al asignarlos a un expediente.
