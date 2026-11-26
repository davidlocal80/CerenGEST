# Pruebas a mano de P24: entrar, entidades y módulos

Con entidades **de prueba** con identificadores nuevos (nunca «demo», «ceren» ni «ceren_prueba») o con la demo
aislada `cerengest-p24` (puerto 8778, `.claude/pruebas/lanzador_p24.py`: equipo limpio con el almacén de claves en
memoria). Nada de esto se hace con los datos reales hasta que lo de prueba haya salido bien.

## 1. Equipo limpio

1. Abre CerenGEST en un equipo (o un usuario de Windows) sin ninguna entidad.
2. **Debe:** solo «Crear una entidad» y «Unirme a una entidad», «Otras opciones» y la demo como enlace pequeño.
   Ningún nombre de entidad ni de usuario.

## 2. Crear con administrador

1. «Crear una entidad»: nombre, tipo, código, «¿Qué vas a usar?», «Es de prueba», tu nombre, usuario y contraseña
   dos veces (al menos 10 caracteres). Prueba antes con las contraseñas distintas y con una corta.
2. **Debe:** con errores, no se crea nada y vuelve con lo escrito (sin las contraseñas). Con todo bien, enseña la
   clave de recuperación; ninguna otra pantalla se abre hasta «Ya la he guardado». Entras como administrador.

## 3. Entrar sin lista

1. «Salir» y vuelve a entrar: usuario y contraseña escritos. «Recordarme en este equipo» sigue igual.
2. Cinco contraseñas mal: espera de 30 segundos.
3. «He olvidado la contraseña»: usuario, clave de recuperación y contraseña nueva dos veces.
4. **Debe:** sin lista de nombres; con la clave de recuperación queda puesta la nueva, pero hay que entrar con ella.

## 4. Entidades de antes (tras actualizar)

1. Abre una entidad que ya tenías: se pide usuario y contraseña. Quien no tenía contraseña la elige ahí, pero
   **solo en su propio equipo** (el del usuario de la sincronización); en el de otro, se le dice que la ponga desde el
   suyo o que un administrador le ponga una con la clave de recuperación.
2. Una sesión recordada de un usuario sin contraseña ya no entra sola.
3. Inicio pregunta si la entidad es de prueba o real. En tu entidad personal, además, pide revisar los módulos.
4. **Debe:** la lista de entidades dice «(de prueba)» o «(sin marcar…)».

## 5. Módulos

1. Configuración → Módulos de la entidad. Quita «Seguimiento de encargos» → Guardar.
2. **Debe:** sale del menú y de la ayuda para todos; `/encargos` escrito a mano da «no encontrado». Al volver a
   ponerlo, todo está como estaba.
3. Pon «Honorarios y presupuestos» en una entidad sin expedientes: se ponen también expedientes y clientes (avisa).
   Quita expedientes dejando presupuestos: se quitan los dos (avisa).

## 6. Bancos sin contabilidad

1. Entidad de persona con «Solo economía personal». Importación de datos → Extractos del banco: importa un extracto (Norma 43 o Excel).
2. «Apuntar como…»: solo gasto o ingreso personal, gasto compartido, traspaso y «Es de la comunidad».
3. **Debe:** se apunta con la pantalla de la economía personal y el movimiento queda apuntado.

## 7. «Es de la comunidad» y al revés

Con una comunidad de prueba y la entidad de prueba de un socio, vinculadas (P15).

1. En la persona: un movimiento → «Es de (la comunidad)». Sale un archivo en la carpeta de exportaciones.
2. En la comunidad: Bancos → «Movimientos que llegan de la otra entidad» → «Traerlos a la bandeja» → «Confirmar»: se
   abre el formulario de siempre pagado por el socio; apúntalo (con factura si la hay). Traer otra vez no lo repite.
3. Al revés: en la comunidad un movimiento → «Es de (el socio)»; en la persona, tráelo y confírmalo.
4. Importa en la comunidad un extracto de la cuenta de la persona: **debe** avisar.

## 8. Invitaciones (dos carpetas de datos en el mismo equipo, o dos equipos)

1. En A (administrador): Usuarios → dar de alta al socio (sin contraseña) → «Invitar». El código se ve una vez.
2. En B: «Unirme a una entidad»: carpeta de sincronización de la entidad, código de la entidad, usuario y código de
   invitación. Lee a A las 8 cifras.
3. En A: Usuarios → Equipos: la solicitud dice «con invitación válida»; escribe las 8 cifras → «Aprobar».
4. En B: «Entrar en la entidad» → elige tu contraseña. Sincronizad en los dos sentidos.
5. Repite con un código mal escrito, con una invitación anulada y con la misma invitación otra vez: **debe** salir
   «invitación que no vale» y no dejar aprobar.
6. Un colaborador: igual, pero con su carpeta de intercambio; al aprobar recibe su paquete de siempre y, al crear su
   copia, el código del equipo de A se comprueba como antes. Su contraseña vale solo en su equipo.

## 9. Quitar y eliminar

1. Quitar de este equipo (cualquier usuario, con su contraseña): con Dropbox parado, **debe** pararse por lo no
   enviado salvo que marques «Quitarla aunque se pierda lo no enviado». Al final, ni la base ni sus claves quedan en
   este equipo; las copias de seguridad sí.
2. Una entidad real sin sincronizar no se deja quitar: se elimina, con exportación.
3. Eliminar para todos (solo un administrador, contraseña y clave de recuperación; si es real, contraseña para la
   exportación): en Dropbox queda solo `ELIMINADA.json`; el otro equipo, al sincronizar, para y lo dice en Inicio.

## 10. Con dos equipos de verdad — **sin probar todavía**

Lo de los apartados 8 y 9 se ha probado con dos carpetas de datos y una de sincronización en el mismo equipo. Falta
hacerlo con el PC de Miguel y Dropbox de verdad, con una entidad de prueba:

- unirse con invitación (sin clave de recuperación), sincronizar en los dos sentidos;
- eliminar para todos y ver que el otro equipo para;
- un equipo con la versión anterior y la marca de eliminada (no la entiende: podría volver a escribir su diario).
