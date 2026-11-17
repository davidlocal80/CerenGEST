# P1 · Seguridad de la web local

**Objetivo:** que solo quien arranca CerenGEST en su sesión de Windows pueda usarlo, y cerrar las vías por las que
un archivo o una página ajena podrían leer datos o apuntar operaciones.

**Depende de:** P0. **Desbloquea:** P2 y el hito A (datos reales).

## Contra qué protege y contra qué no

- Sí: otras sesiones de Windows del mismo PC, páginas web abiertas en el navegador, archivos maliciosos que lleguen
  a la bandeja de recibidos o a un expediente, filas manipuladas que lleguen por la sincronización.
- No: un programa malicioso que se ejecute con la misma cuenta de Windows (puede leer el almacén de claves). Eso se
  dice tal cual en la pantalla «Este equipo»; no se intenta resolver.

## Estado de partida (comprobado el 16/11/2026)

- `cerengest/web/__init__.py`, `proteger()`: comprueba que el `Host` sea `127.0.0.1` o `localhost` y que los `POST`
  lleven `_token`. **No hay sesión:** cualquier proceso o usuario del PC que abra `http://127.0.0.1:8765/` ve todo y
  obtiene el `_token` de la página.
- No hay cabeceras de seguridad, ni límite de tamaño de subida, ni control de caché.
- La clave de recuperación se pinta en la primera visita a `/` (`estado.pop("recuperacion")`).
- `GET /recibidos` mueve archivos (`rec.ordenar_por_trimestre`) y `GET /contabilidad/facturas` puede crear la clave
  de la extensión (`aeat.clave`).
- `recibidos_web.recibido_archivo` sirve en línea cualquier archivo admitido, incluidos `.xml`.
- `fase2.documento_abrir` hace `os.startfile(carpeta / d["archivo"])` con un nombre que viene de la base (y, con la
  sincronización, de otro equipo) sin comprobar que quede dentro de la carpeta ni su extensión.
- `copias.exportar_excel`, `migracion.guardar_informe` y el informe de `migracion_contable` escriben textos de la
  base en celdas: un texto que empiece por `=` se guarda como fórmula.
- `lector_claude._por_claude_code` ejecuta el lector en la carpeta donde está el documento, junto a los demás.
- Hay 7 bloques `<script>` en plantillas y una docena de `onclick`/`onchange` en línea.

## Tareas

1. **Sesión de arranque.**
   - `crear_app(..., exigir_sesion=True)`. Al crearse, la aplicación genera un código de entrada de un solo uso
     (`secrets.token_urlsafe(32)`) accesible como `app.config["CODIGO_ENTRADA"]`.
   - `GET /entrar?c=<código>`: si coincide (comparación en tiempo constante) y no se ha usado, lo consume, abre la
     sesión de Flask (`session["dentro"] = True`, cookie `HttpOnly`, `SameSite=Strict`, sin `Secure` porque es
     http local) y redirige a `/`. Si no, 403.
   - Sin sesión, toda ruta devuelve 403 con una página sencilla: «Abre CerenGEST desde su acceso directo». Se
     exceptúan `/static/`, `/entrar` y `/api/aeat/` (esta última tiene su propia clave).
   - `web/__main__.py` abre el navegador en `/entrar?c=…` en lugar de `/`.
   - **Volver a entrar** (se cerró el navegador y el servidor sigue vivo): al arrancar se escribe
     `%APPDATA%\CerenGEST\instancia-<entidad>.json` con `{puerto, pid, clave_reentrada}` (clave aleatoria; el
     archivo está en el perfil del usuario y se borra al salir). Si al arrancar ya hay una instancia viva de esa
     entidad, no se levanta otra: se pide a la existente un código nuevo con `POST /entrar/nuevo` y la cabecera
     `X-CerenGEST-Reentrada`, y se abre el navegador con él. Si el archivo está huérfano (el `pid` no existe o el
     puerto no responde), se borra y se arranca normal.
   - Inactividad: la sesión caduca a los 120 minutos sin peticiones (ajustable en `equipo.json`, sección `web`,
     clave `minutos_inactividad`; 0 = nunca). Al caducar, misma página de 403 con el texto «Sesión cerrada por
     inactividad».
   - Demo y vista previa: `exigir_sesion=False` solo se admite si la entidad abierta es la demo
     (`entidad.info(con).id == demo.ID_DEMO`); con cualquier otra, `crear_app` lanza un error. Actualizar
     `.claude/pruebas/demo_pruebas.py` para pasarlo.
   - Pruebas (`tests/test_web.py`): el `cliente` de las pruebas entra por `/entrar`; sin sesión → 403; código
     reutilizado → 403; `exigir_sesion=False` con una entidad que no es la demo → error; reentrada con clave buena
     y mala.
2. **Cabeceras** en `after_request` para todas las respuestas:
   `Content-Security-Policy: default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self'
   data: blob:; object-src 'none'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'`,
   `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: same-origin` y, en todo lo que no
   sea `/static/`, `Cache-Control: no-store`.
   Para que `script-src 'self'` funcione: mover los `<script>` en línea de `calculadora.html`,
   `calculadora_config.html`, `diario.html` y `expedientes.html` a archivos de `static/` (uno por pantalla) y
   sustituir los `onclick`/`onchange` por `data-accion="…"` atendidos desde `static/formularios.js` (o el archivo de
   la pantalla). Los datos que el script necesite pasan por atributos `data-*`, no por JSON incrustado en un
   `<script>`. El visor de PDF de la bandeja (si usa `<iframe>` u `<object>` con el archivo propio) necesita
   `frame-src 'self'`: añadirlo solo si hace falta.
   Prueba: todas las pantallas de `test_todas_las_pantallas` llevan las cabeceras y ninguna contiene `<script>` sin
   `src` ni atributos `on…=`.
3. **Peticiones.** En `proteger()`: si un `POST` trae cabecera `Origin`, debe ser `http://127.0.0.1:<puerto>` o
   `http://localhost:<puerto>`. `volver()` solo redirige al `Referer` si es del mismo origen; si no, a Inicio.
   `app.config["MAX_CONTENT_LENGTH"] = 40 MB` y una respuesta 413 en llano («El archivo pasa de 40 MB»).
4. **Un `GET` no escribe.** Sacar `rec.ordenar_por_trimestre` de `GET /recibidos`: se ejecuta al arrancar y dentro
   de «Recoger de la carpeta de entrada». `aeat.clave` deja de crear la clave en un `GET`: se crea al arrancar si
   falta. La clave de recuperación de una entidad recién creada se enseña en una pantalla propia,
   `GET /clave-de-recuperacion`, que la muestra mientras exista en memoria, y un `POST` «Ya la he guardado» la
   borra de la memoria. Inicio solo enseña un aviso con el enlace.
   Prueba: recorrer todos los `GET` de `app.url_map` sin parámetros obligatorios y comprobar que el número de filas
   de `sync_cambios` no cambia.
5. **Archivos que se sirven.** `recibido_archivo`: en línea solo `.pdf`, `.jpg`, `.jpeg`, `.png` y `.webp`; el resto
   (`.xml`, `.heic`), como descarga. En todos, cabecera adicional `Content-Security-Policy: sandbox`. Prueba con un
   XML que contenga un `<script>` con espacio de nombres XHTML: llega como descarga.
6. **Archivos que se abren.** `documento_abrir`: el nombre guardado debe ser un nombre simple
   (`Path(n).name == n`), con extensión de la lista `{.docx, .doc, .odt, .pdf, .xlsx}`, y la ruta resuelta debe
   quedar dentro de la carpeta del expediente. Si no, error en llano y nada se abre. Revisar con el mismo criterio
   todos los sitios donde una ruta o nombre guardado en la base se usa para abrir, servir, mover o borrar un
   archivo (`recibidos.py`, `bancos._archivar`, `documentos.py`) y añadir una función común
   `rutas.dentro_de(carpeta, relativa)` que lance `DatoInvalido` si se sale. Pruebas con `..\`, ruta absoluta y
   extensión `.exe`.
7. **Excel sin fórmulas ajenas.** Función `excel.celda_texto(valor)` usada por los tres generadores: todo texto se
   escribe como texto explícito (tipo de celda «s»), de modo que `=1+1` se vea como texto. Prueba: exportar una
   entidad con un cliente llamado `=HYPERLINK("http://x")` y comprobar que la celda no es fórmula.
8. **Lector con Claude aislado.** `_por_claude_code`: copiar el documento a una carpeta temporal vacía
   (`tempfile.mkdtemp`), ejecutar allí y borrarla al terminar (también si falla). El texto que devuelve se sigue
   tratando como propuesta. Prueba con el ejecutable sustituido por un guion que anota su carpeta de trabajo.
9. **Extensión de Chrome.** Respuestas de `/api/aeat/` con `Cache-Control: no-store`. Comprobar que siguen sin
   cabeceras CORS (una página web no debe poder leerlas) y dejarlo fijado con una prueba.
10. **Pantalla «Este equipo».** Añadir un bloque «Seguridad de este equipo» con: desde dónde se puede entrar (solo
    este equipo), minutos de inactividad, y el aviso del apartado «Contra qué protege».

## Criterios de aceptación

- Con CerenGEST abierto, `curl http://127.0.0.1:8765/` desde otra consola devuelve 403 y ningún dato.
- Todas las pantallas funcionan igual que antes en la demo de pruebas, sin errores de CSP en la consola del
  navegador (comprobarlo en calculadora, expediente, bancos, recibidos y modelos).
- Las pruebas nuevas de las tareas 1 a 9 están en verde, y la suite completa también.
- La extensión de Chrome sigue rellenando una proforma de la demo (probarlo a mano; si no se puede, decirlo).

## Fuera de alcance

Usuarios y contraseñas (P2). Cifrado y sincronización (P5–P6). Rediseño visual.

## Pendiente de confirmar

- Minutos de inactividad por defecto (120).

## Ideas para después

- Cambiar los minutos de inactividad desde la pantalla «Este equipo» (hoy solo se ven; se cambian en `equipo.json`,
  sección `web`).
- Que el acceso directo y el instalador (P16) arranquen con `python -P` o desde un lanzador, para que nunca se cargue
  un paquete `cerengest` de la carpeta actual.

(vacío)
