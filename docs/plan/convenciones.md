# Convenciones de CerenGEST

Lo que hay que respetar en cualquier fase. Si una convención estorba, se le dice a David; no se cambia por cuenta
propia.

## Reglas fijas

- Trabajar solo dentro de `C:\CerenGEST1` (SSD, desde el 17/11/2026). `D:\CerenGEST` (disco mecánico) es solo el
  destino de las copias de seguridad. `datos_prueba/` son copias: los originales de Dropbox no se tocan.
- Español en interfaz, documentación, nombres de tablas, columnas, funciones y pruebas. Textos de pantalla en
  lenguaje llano, sin jerga contable ni informática («bolsa», «entra / sale», «apuntar», «deshacer»).
- **Ningún nombre de herramienta de terceros de la que salieron las estimaciones de horas**, ni en el programa ni en
  comentarios, pruebas o documentos: se dice «estimación baja», «estimación alta» y «urbanismo».
- **CerenGEST expide las facturas desde la proforma (P23, decisión de David del 25/11/2026), sin VERI*FACTU.** Solo
  lo hace `expedicion.py`, a petición de una persona con permiso en pantalla. Sigue prohibido: enviar nada a la AEAT,
  el código QR y la leyenda VERI*FACTU, firmar facturas, que expida el programa solo, una tarea al arrancar o Claude,
  cambiar o borrar una factura expedida (base y sincronización lo impiden: se corrige con una rectificativa o se
  anula con un registro de anulación) y volver a usar un número. La huella y el registro siguen el estándar oficial de
  la AEAT tal cual (`registros_aeat/`); no se inventa ningún formato. Las proformas siguen sin validez fiscal.
- Lo automático es siempre una propuesta que valida una persona (lecturas, conciliación, asientos, textos de Claude).
- Nada sale del ordenador sin que la persona lo pida en ese momento y vea el aviso (lector con Claude, VIES,
  transcripción de audio).
- Nada se borra en contabilidad: se anula con el asiento inverso.

## Entorno

- Windows 11, Python 3.14 en `.venv` (`.venv\Scripts\python.exe`). Sin compilación ni frameworks de JavaScript.
- Dependencias: se declaran en `pyproject.toml` (con versión mínima). Las versiones exactas probadas están en
  `requisitos-fijados.txt`; tras instalar o actualizar un paquete, regenerarlo con
  `.venv\Scripts\python.exe -m pip freeze | findstr /v /i cerengest > requisitos-fijados.txt`
  (sin la línea del propio proyecto). Para montar un entorno nuevo idéntico:
  `pip install -r requisitos-fijados.txt` y después `pip install -e .[dev]`.
- Pruebas rápidas: `.venv\Scripts\python.exe -m pytest -q -m "not lenta"` (unos 3 minutos desde P16). Son las
  «pruebas rápidas» que piden las fases al terminar cada tarea.
- Suite completa: `.venv\Scripts\python.exe -m pytest -q` (unos 3 minutos; la exportación con contraseña sola
  tarda ~1 minuto). Se pasa al cerrar una fase.
- Durante una tarea, ejecutar solo los archivos de prueba del módulo tocado y `tests/test_web.py`.
- Dos «equipos» en una prueba (P5: cada equipo tiene su clave local): `conftest.equipo_nuevo()` cambia a un
  almacén de claves vacío antes de unirse, importar o restaurar en el segundo.
- En las pruebas, usar la fixture `con` (entidad vacía) o `copia_demo(carpeta)` (demo), que copian una plantilla
  creada una vez por sesión. Crear una entidad de verdad (`crear_entidad`, `crear_demo`) solo en las pruebas que
  prueban precisamente eso. Una prueba que tarde varios segundos lleva `@pytest.mark.lenta`.
- Lo caro en las pruebas es esperar al disco, no calcular (sobre todo en un disco mecánico). `conftest.py` desactiva
  esa espera (`synchronous = OFF`) solo en las pruebas.
- Demo para el navegador: configuración «cerengest-pruebas» de `.claude/launch.json` (puerto 8768). Usa un almacén
  de claves en memoria y rehace sus datos en cada arranque. **Nunca** crear entidades de prueba que guarden su clave
  en el almacén de Windows con un id que ya exista («demo», «ceren_prueba»): la clave va por id y se pisaría.
- Demo aislada de P18: configuración «cerengest-p18» (puerto 8773, `.claude/pruebas/demo_p18.py`): la demo con su propio
  `equipo.json` (`CERENGEST_EQUIPO`) y el almacén de claves en memoria; ahí sí se pueden pulsar los botones que guardan
  ajustes del equipo.
- Demo aislada de P19: configuración «cerengest-p19» (puerto 8774, `.claude/pruebas/demo_p19.py`), como la de P18.
- Demo aislada de P23: configuración «cerengest-p23» (puerto 8776, `.claude/pruebas/demo_p23.py`): la demo con sus
  facturas expedidas y una proforma por expedir; ahí sí se expide, se rectifica y se anula. Las pruebas que expiden
  ponen su propio `CERENGEST_EQUIPO` (el último número expedido se guarda en el archivo del equipo).
- Demo aislada de P24: configuración «cerengest-p24» (puerto 8778, `.claude/pruebas/lanzador_p24.py`): el lanzador
  con un equipo limpio (sin entidades) y el almacén de claves en memoria, para crear, entrar, invitar, quitar módulos
  y quitar la entidad.
- Demo aislada de P25: configuración «cerengest-p25» (puerto 8779, `.claude/pruebas/lanzador_p25.py`): la comunidad de
  la demo, la entidad de una socia y su pareja, ya vinculadas (con un viaje, una reforma y un fondo), con su propio
  `equipo.json` y el almacén de claves en memoria. Usuario «socia»; la contraseña de prueba está en el guion.
- Desde P24 no se entra sin contraseña: en las pruebas web, la fixture `entrar` pone `ENTRADA_DIRECTA` (el único
  usuario sin contraseña entra solo, como en la demo) y `cambiar_a(cliente, usuario)` deja dentro a otro usuario.
- Demo aislada de P26: configuración «cerengest-p26» (puerto 8777, `.claude/pruebas/demo_p26.py`): la demo con la
  empleada y los precios del convenio inventados de `demo.completar_demo_p26` y un mes de fichajes con horas de más.
- Demo aislada de P27: configuración «cerengest-p27» (puerto 8780, `.claude/pruebas/demo_p27.py`): la demo con un Outlook
  falso (la bandeja de demostración de `tests/test_p27_correos.py`: clientes, un proveedor, un contacto, lo enviado,
  publicidad y una suplantación) y un chat de WhatsApp en la entrada; ahí sí se archiva.
- Demo de dos entidades vinculadas (P15): configuración «cerengest-p15» (puerto 8771, `.claude/pruebas/lanzador_p15.py`).
  Abre el lanzador con la demo (la comunidad) y la entidad de una socia, ya vinculadas, con su propio `equipo.json`
  y el almacén de claves en memoria: ahí sí se puede crear, cambiar de entidad, publicar y traer.
- Flask guarda las plantillas en caché: tras cambiar una plantilla HTML hay que reiniciar el servidor.
- **El programa se usa instalado (P16)**, sin consola y con su carpeta sustituida en cada actualización: nada de
  `print` para avisar a la persona (no se ve), nada de datos dentro de la carpeta del programa y toda ruta de datos
  por `equipo.leer()`. Un archivo que el programa necesite fuera del paquete `cerengest` hay que añadirlo en
  `empaquetado/construir.py` y en `comprobacion._archivos_del_programa`. Una librería nueva con parte nativa
  lleva su pieza en `comprobacion.PIEZAS`. El número de versión solo está en `cerengest/__init__.py`.
- `.claude/launch.json` y `.claude/pruebas/` no se suben al historial.

## Estructura del código

| Dónde | Qué va |
|---|---|
| `cerengest/*.py` | Lógica de negocio. Funciones que reciben `con` (conexión a la entidad). Sin Flask. |
| `cerengest/web/__init__.py` | `crear_app`, protección de peticiones, filtros, menú (`AREAS`), rutas básicas. |
| `cerengest/web/<area>_web.py` | Rutas de un área: `def registrar(app, con, ejecutar, volver, ...)`. |
| `cerengest/web/templates/` | Jinja con escapado automático. Parciales con `_` delante. Todas heredan de `base.html`. |
| `cerengest/web/static/` | `estilo.css`, `buscador.js`, `formularios.js`. JavaScript mínimo y sin librerías. |
| `cerengest/esquema.py` | Migraciones numeradas `_Mnn` y lista `MIGRACIONES`. |
| `tests/test_<modulo>.py` | Una prueba por comportamiento, con la entidad de `conftest.py` (`con`). |
| `extension_chrome/` | Extensión que rellena la factura en la aplicación de la AEAT. Solo lee de CerenGEST. |
| `empaquetado/` | Hacer el instalador de Windows (`construir.py`) y probar un programa instalado (`probar_instalado.py`). |
| `cerengest/claude_*.py` | La entrada para Claude (P22): `claude_herramientas` (la lista cerrada, solo datos), `claude_entrada` (encender, lecturas y propuestas; es lo único que atiende al puente), `claude_bandeja` (ver, confirmar y descartar: lo único que apunta) y `claude_puente` (el programa que arranca Claude; no importa nada más del programa). |
| `cerengest/registros_aeat/` | Desde P23: registro de alta y de anulación en el formato oficial de la AEAT, su huella encadenada y los esquemas oficiales (salen del prototipo de P21). Lo usa `expedicion.py`; va en el instalador. |
| `cerengest/expedicion.py` y `facturas_expedidas.py` | P23: expedir, rectificar y anular (lo único que numera una factura) y lo que se lee de lo expedido (cadena, avisos, libro). |
| `cerengest/verifactu/` | Prototipo de P21: lo que solo sirve para VERI*FACTU (QR y envío a la AEAT). **No lo importa nada del programa** (lo vigila `test_nada_del_programa_usa_el_prototipo`) y el instalador lo deja fuera. |

Módulos de más de ~800 líneas (`operaciones.py`, `modelos.py`, `migracion_contable.py`, `calculadora.py`): no
crecen más. Lo nuevo va en un módulo aparte que los use. Partirlos es una tarea de P7, no algo que se haga de paso.

## Datos

- Identificadores: texto UUIDv7 con `bd.nuevo_id()`. Nunca autoincrementales.
- Importes: enteros en céntimos, columnas `*_cent`. Se leen del usuario con `contabilidad.a_centimos`. Los cálculos
  intermedios, con `Decimal` y redondeo `ROUND_HALF_UP` (como `operaciones._r`). **Nunca `float` ni `round()` para
  dinero o porcentajes de dinero.**
- Fechas: texto ISO (`AAAA-MM-DD`); marcas de tiempo con `bd.ahora()` (UTC).
- **Un solo sitio para lo de siempre (repaso de noviembre):** escribir importes, números y fechas, `formato`
  (`euros`, `importe`, `casilla`, `numero`, `fecha`; en las plantillas, los filtros `euros`, `importe` y `numero`);
  leer y redondear números, `numeros` (`leer`, `leer_pct`, `centimos`, `decimal`); fechas, meses y trimestres
  escritos, `fechas` (`leer`, `leer_mes`, `fin_de_mes`, `meses`, `trimestre_fechas`, `trimestre_de`); el coste de una
  hora de una persona, `personas.CostesHora`; «qué persona soy» y «mis expedientes abiertos»,
  `usuarios.persona_id_de` y `usuarios.expedientes_abiertos`; «solo ve lo asignado», `usuarios.solo_asignados`; una
  ruta que además toca datos de otro módulo, `web/permisos.exigir`. No se copian en un módulo nuevo.
- Escrituras siempre dentro de `with transaccion(con):`.
- Errores de datos del usuario: `raise DatoInvalido("mensaje en llano", campo="nombre_del_campo")`. La web los
  enseña y marca la casilla; el formulario conserva lo escrito (`formularios.js`).
- Listas de valores cerradas: `CHECK (... IN (...))` en la tabla y diccionario de etiquetas en el módulo.

## Migraciones del esquema

- Una migración publicada no se edita. Lo nuevo va al final: `_Mnn = """..."""`, función `_semillas_mnn(con)` si
  carga datos, y una entrada más en `MIGRACIONES`. La siguiente libre es **M87**.
- Toda tabla nueva lleva clave primaria de texto y se sincroniza sola (cualquier tabla que no empiece por `sync_`).
  Lo que sea propio de un equipo va en `metadatos` con una clave que no esté en `METADATOS_SINCRONIZADOS`, o en
  `%APPDATA%\CerenGEST\equipo.json` (`equipo.guardar_seccion`).
- **Datos iniciales con identificador fijo.** Las filas que crea una migración o una configuración inicial llevan un
  id determinista (un código o `uuid5` de un nombre estable), nunca `nuevo_id()`: si no, cada equipo crea las suyas y
  al sincronizar quedan duplicadas. Se usa
  `bd.id_fijo(*partes)` (desde P6).
- Una migración que cambia datos existentes lo hace solo sobre filas que sigan con el valor de partida, como M30.
- Cada migración nueva lleva su prueba: base en la versión anterior con datos, migrar y comprobar.
- Tras cambiar tablas no hay que tocar los disparadores de sincronización: `esquema.migrar` los rehace.

## Contabilidad

- Todo movimiento contable pasa por `operaciones.apuntar(con, tipo, datos)`, que llama a
  `contabilidad.registrar_asiento`. No se insertan asientos ni apuntes por otra vía.
- Un tipo de operación nuevo = entrada en `operaciones.TIPOS` (nombre, grupo, ayuda, campos `Campo(...)`), método
  `_Preparar.<tipo>` que devuelve un `Plan` (líneas, detalle «las cuentas hechas», IVA, referencia), y pruebas de:
  asiento que cuadra, «así queda» por bolsa, deshacer, efecto en IVA/modelos si lo tiene y bloqueo por año cerrado
  o modelo presentado.
- Deshacer = `operaciones.deshacer` (asiento inverso). Lo presentado y lo cerrado no se tocan: respetar
  `contabilidad.modelo_presentado` y `ejercicio_cerrado`.
- Cada tipo de gasto queda ligado a: cuenta del PGC, tratamiento de IVA (casillas del 303/390, deducible o no, bien
  de inversión), tratamiento de IRPF (deducible o no, límites) y apartado de gastos del 184.
- Cuentas: códigos del PGC de pymes; subcuentas por prefijo (`saldo(con, "572")` suma todas las 572x).
- **Nóminas por cantidades (P26):** los precios del convenio (hora extra, kilómetro, dietas, teletrabajo) van en
  `convenio_precios` con su fuente (boletín y página) y su estado, nunca en el código; lo exento de dietas y
  kilometraje, en el archivo de límites del año. Lo que pasa del exento es clase «sujeto» (cotiza y tributa, pero no se
  prevé como sueldo de cada mes). Un importe calculado que se cambia a mano lleva su motivo.
- **Ningún importe ni porcentaje fiscal que cambie con los años va escrito en el código ni en una plantilla
  (P16):** va en `cerengest/referencias/limites_<año>.json`, con su fuente, y se lee con `limites.de_fecha(fecha)`
  o `limites.del_anio(ejercicio)`; en las plantillas, `{{ LIMITE('clave') }}`. Uno nuevo se añade a `limites.py`
  (`CLAVES` y `Limites`) y a `test_ningun_limite_fiscal_escrito_en_el_codigo`.
- **Tres tipos de entidad: la comunidad, la persona física (P15) y la pareja, familia o grupo sin NIF (P25).** Lo
  que solo tiene sentido en una se declara en `persona.py` (tipos de operación, casillas de un formulario y
  pantallas), no con condiciones sueltas. En la web se usan `persona.tipos_operacion(con)`, `op.tipos_gasto(con)` y
  `modelos.modelos_de(con)`, nunca las listas enteras. Una ruta que solo existe en la entidad de una persona se llama
  `titular_…` o `economia_…`: en la comunidad da 404 sola (`persona.endpoint_permitido`) y no sale en el menú ni en
  la ayuda. Las de P25 (`vinculos_…`, `proyecto…`, `economia_inversion…`, `economia_reparto`) existen en la persona y
  en el grupo, no en la comunidad. En las pruebas, las fixtures `con_persona` y `con_grupo`.
- **Pareja o familia (P25, `grupo.py`):** sus miembros son bolsas de la clase «socio» (porcentaje y cuenta 551x); lo
  común pasa por la 550, como lo personal. No tiene ningún modelo. Su **identificador** (`G-…`, en `metadatos`) hace
  de NIF en la clave de sus vínculos.
- **Vínculos con varias entidades (P25):** cada vínculo tiene motivo y, en la entidad de la persona, su propia cuenta
  (la 5521 y sus subcuentas, `imputaciones.cuenta_de`). Cada imputación dice su tipo (`imputaciones.tipo_de`): solo lo
  de actividad va al 130; lo de una pareja o familia, solo a la renta.
- **Sin contabilidad, lo de casa se apunta por la economía (P24, P25):** en las plantillas, `url_for(endpoint_apuntar(),
  tipo=…)`, nunca `contabilidad_operacion` a secas, en todo lo que se apunte desde la economía, los proyectos o las
  inversiones.
- **Lo personal no toca la actividad (P15):** una operación personal lleva `Plan(ambito="personal")` y pasa por la
  cuenta del titular (550); nunca por cuentas de gasto o ingreso (6 y 7), que son las que van a los modelos.
- **Entre entidades no se mezclan datos (P15):** lo único que pasa de una a otra es un archivo que una persona
  publica en una y trae en la otra, cifrado con el vínculo entre las dos (`imputaciones.cifrar` y `descifrar`).
  Nada de abrir dos bases a la vez ni de leer la carpeta de otra entidad.
- Criterios fiscales: `docs/gastos_deducibles.md` y las secciones de migración de `docs/decisiones.md`. Lo marcado
  «a confirmar con la asesoría» se implementa con el valor por defecto escrito y se deja ajustable.

## Web

- Solo escucha en `127.0.0.1`. Toda ruta que cambie algo es `POST` y lleva `<input type="hidden" name="_token"
  value="{{ token }}">`. **Un `GET` nunca escribe en la base ni mueve archivos.**
- Rutas y funciones en español (`/expedientes/<id>/ficha`). Acciones con `ejecutar(funcion, ..., ok="Mensaje.")`
  y después `volver()` o `redirect`. Tras un error, la pantalla se repinta con lo escrito.
- **Tras un `POST`, `volver()` a la misma pantalla y bloque** (P3B): `formularios.js` devuelve a la misma altura y
  los avisos salen fijos arriba. Solo se lleva a otra pantalla cuando la acción crea algo con pantalla propia (un
  presupuesto, un usuario) o lo borra. Nada de `#ancla` en la vuelta: impide volver a la altura en que se estaba.
- Nunca `|safe` ni HTML construido a mano con datos. En JavaScript, `textContent`; si hay que montar HTML, escapar.
- **Ningún JavaScript en las plantillas** (desde P1 la política de seguridad lo bloquea): ni `<script>` sin `src`
  ni `onclick`/`onchange`/`onsubmit`. El código de una pantalla va en `static/<pantalla>.js`, cargado con
  `{% block scripts %}`; los datos que necesite, en atributos `data-*`. Para lo habitual hay atributos atendidos
  por `formularios.js`: `data-enviar-al-cambiar` (filtros) y `data-confirmar="¿…?"` (en un formulario o un botón).
- Toda la web exige sesión (P1): en las pruebas, crear la aplicación y entrar con la fixture `entrar(app)`.
  `exigir_sesion=False` solo se admite con la demo.
- Archivos que entran: lista cerrada de extensiones, tamaño máximo (40 MB por petición), nombre de destino
  generado por el programa (no el que trae el archivo) y ruta final con `rutas.dentro_de(carpeta, relativa)`.
- Toda ruta o nombre de archivo que venga de la base (o de otro equipo) pasa por `rutas.dentro_de` o
  `rutas.nombre_simple` antes de abrir, servir, mover o borrar nada.
- Excel: escribir filas con `excel.anadir_fila(hoja, valores)`, nunca `hoja.append`, para que un texto con «=» no
  se guarde como fórmula. Libro y hojas con `excel.libro_nuevo()` y `excel.hoja(libro, título, cabecera)`; los
  importes, con `excel.euros(cent)`.
- Archivos que salen al navegador: como descarga (`as_attachment=True`) salvo PDF e imágenes, y con la cabecera
  `Content-Security-Policy: sandbox`. Si una pantalla los enseña en un `<iframe>`, su ruta va en
  `seguridad.EN_MARCO_PROPIO`.
- **Pestañas (repaso de noviembre):** las pantallas que van juntas son pestañas de una sola entrada del menú
  (`web.PESTANAS`: grupo → pestañas con su endpoint y sus prefijos). La entrada lleva a la primera que puede ver quien
  mira y `base.html` pinta la barra con las que puede abrir; cada pestaña conserva su ruta, su módulo y su ayuda (en
  la ayuda sale como «Entrada › Pestaña»). Una pantalla nueva que pertenezca a una de esas entradas se añade como
  pestaña, no como entrada del menú.
- **Menú por uso (P27):** Gestión (el día a día), Encargos, **Importación de datos** (lo que entra de fuera para
  revisarlo: móvil, correos, chats, extractos, facturas recibidas, propuestas de Claude), Contabilidad (apuntar y lo
  del asesor), Paneles (lo que solo se mira, cada pantalla con su módulo de siempre), Economía personal y
  Configuración. Cambiar de sitio una pantalla nunca cambia su dirección, su módulo ni sus permisos.
- **Correos y chats (P27):** van con el cliente o el proveedor (`tercero_id`) y, si se elige, con un expediente. Solo se
  enseñan y se archivan los de direcciones conocidas (`correo.de_conocidos`, `correo.archivar`); no se quita esa
  comprobación ni ninguna defensa de P8. Lo que no tiene expediente va a `_Clientes y proveedores` de la carpeta de
  expedientes y no llega a un equipo limitado.
- Una opción nueva del menú se añade en `AREAS` con sus prefijos de ruta (antes de «Ayuda», que cierra cada
  área) y con su línea en `ayuda.PANTALLAS` (P16: si falta, falla `test_cada_opcion_del_menu_tiene_su_ayuda`). Desde P2, **toda ruta nueva declara su
  módulo** en `web/permisos.py` (`MODULO_DE_PREFIJO`; si no, da 403 y falla `test_ninguna_ruta_sin_modulo`) y, si
  lista o abre expedientes, respeta el alcance (`usuarios.filtro_expedientes`; los objetos que cuelgan de un
  expediente se añaden a `permisos._EXPEDIENTE_DE`). Una tabla nueva se ve en el historial sin hacer nada.
- En las pruebas de la web, el usuario es «david» (único, sin contraseña: entra directo). Para otros perfiles,
  `us.crear(...)` y elegirlo en `/quien` (ver `tests/test_permisos.py`, `como`).
- Estilo visual: el de `estilo.css` (paneles, tablas, `class="sub"`, `class="num"`). No rediseñar: David traerá
  bocetos.
- **Gráficos sin librerías (P12):** la geometría, en enteros, en `graficos.py` (`barras`, `columnas`, `linea`); el
  dibujo, SVG escrito por las macros de `_graficos.html`; los colores, en `static/panel.css`. Siempre con su tabla
  de datos al lado.
- **Un bloque nuevo del panel del estudio (P12):** su función en `panel.py` (llamando a la misma función que su
  pantalla de detalle), su entrada en `panel.datos` con el módulo que exige, su macro en `_panel.html` (con
  `enlaces` falso no lleva ningún enlace: la usan también el modo pantalla y el informe en archivo) y una prueba
  que compare sus cifras con las de esa pantalla. Si lleva dinero, va en `panel.BLOQUES_ECONOMICOS`.

## Pruebas

- Cada tarea añade pruebas del comportamiento nuevo y del error principal. Los importes se comprueban al céntimo.
- Las pruebas no tocan el almacén de claves de Windows (lo sustituye `conftest.py`), ni la red, ni Word, ni la
  carpeta real de Dropbox: todo en `tmp_path`.
- Pantallas: añadir la ruta nueva a `test_todas_las_pantallas` y una prueba del `POST` principal con `_token`.
- Lo que no se pueda probar sin Word, sin red o sin certificado se dice en el cierre de la fase como «no
  verificado», con los pasos para probarlo a mano.

## Seguridad (resumen para no romper lo hecho)

- Claves: nunca en archivos, en el historial ni en mensajes de error o del registro. Solo en el almacén de Windows.
- Lo que va a Dropbox va cifrado y autenticado; los archivos de expediente (planos, fotos, PDF) quedan con el
  cifrado propio de Dropbox, por decisión del 13/11/2026.
- Servicios externos permitidos: AEAT (consulta), VIES, Catastro, API de Anthropic. Cualquier otro se consulta
  antes con David.
- Datos personales: no se escriben datos reales de clientes en pruebas, ejemplos ni documentos; usar inventados.
- **La entrada para Claude (P22) solo prepara propuestas.** Una herramienta nueva para Claude es una decisión de
  David, no un arreglo: va en `claude_herramientas` (lo que ve Claude), en `claude_entrada` (lo que atiende
  CerenGEST) y en `HERRAMIENTAS_ESPERADAS` de `tests/test_claude_entrada.py`. Nunca una que confirme, borre o toque
  facturas, contabilidad, impuestos, usuarios, claves, copias, sincronización o configuración; lo que lea Claude se
  anota en `claude_lecturas`; y confirmar llama siempre a la función de la pantalla de siempre.
- **«Preguntar a los datos» (P19) solo lee vistas.** Una vista nueva es una entrada de `preguntas.VISTAS` (nombre
  «vista_…», módulo que exige, descripción y columnas en llano, importes en columnas `*_cent`); se crea temporal al
  usarla. A Claude solo le llega la pregunta y esa descripción, nunca filas. No se quita el autorizador ni el
  `query_only` de `preguntas.ejecutar`, ni se amplía `FUNCIONES` sin una prueba que lo justifique.
- Ningún documento del proyecto se llama `claude.md`: en Windows es lo mismo que `CLAUDE.md` y Claude Code lo
  cargaría como instrucciones de esa carpeta.

## Módulos de permisos (desde P2; claves desde P6)

La lista única de módulos es `usuarios.MODULOS`. La usan los permisos de la web (P2) y, desde P6, las claves por
compartimento. Quien añada un módulo lo hace en la misma fase que lo crea, sin reabrir P1, P2, P5 ni P6.

**Añadir un módulo:**
1. `cerengest/usuarios.py`: una entrada en `MODULOS` (código → nombre visible). Si sus datos no cuelgan de un
   expediente, también en `MODULOS_SIN_EXPEDIENTE`. Si algún perfil debe tenerlo de partida, en
   `PERMISOS_DE_PERFIL` (y en `ESPERADO` de `tests/test_permisos.py`).
2. `cerengest/web/permisos.py`: sus prefijos de *endpoint* en `MODULO_DE_PREFIJO`. Si tiene objetos que cuelgan de
   un expediente con ruta propia, su consulta en `_EXPEDIENTE_DE` (alcance «asignados» → 404). Si administra algo
   reservado a socios, en `SOLO_SOCIOS`.
3. `cerengest/web/__init__.py`: su opción del menú en `AREAS`.
4. Listas que enseñen expedientes: `usuarios.filtro_expedientes`.
5. Desde P6: cada tabla nueva en `sync_mapa` (módulo y cómo se llega a su expediente). Si su expediente es opcional
   y lo que no tiene expediente no debe llegar a un equipo con acceso limitado, el módulo va además en
   `sync_accesos.SOLO_POR_EXPEDIENTE` (agenda desde P17; obra desde P18, por las tareas del estudio).
6. Pruebas: el `POST` principal del módulo en `POST_POR_MODULO` de `tests/test_permisos.py`.

No hace falta migración de permisos: los socios lo tienen al momento y los demás usuarios a 0 hasta que un socio
se lo dé. El historial de cambios recoge solo cualquier tabla nueva. Si se olvida algo, queda **cerrado, no
abierto**: una ruta sin módulo da 403 (`test_ninguna_ruta_sin_modulo`) y, desde P6, una tabla sin compartimento hace
fallar su prueba.

**Cambiar un módulo:**
- El **nombre visible** (el valor de `MODULOS`) se cambia sin más.
- El **código** (`obra`, `honorarios`…) **no se renombra nunca**: va guardado en `usuario_permisos` y, desde P6, en
  el nombre del compartimento del que se deriva su clave. Renombrarlo exigiría una migración y, con P6 hecha, cambiar
  la época de las claves.
- **Partir o juntar módulos**: solo con una migración que reparta `usuario_permisos` de cada usuario (nivel del
  módulo de origen) y, con P6 hecha, cambio de época de los compartimentos afectados. Se consulta antes con David.

## Mensajes de commit

En español, en infinitivo o sustantivo, como los existentes: «Fase 8: rectificar lo presentado», «Alta de clientes:
conservar lo escrito y admitir documentos extranjeros». Primera línea: fase y qué. Cuerpo: por qué, si no es obvio.
