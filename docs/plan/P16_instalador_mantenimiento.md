# P16 · Instalador, actualizaciones y mantenimiento anual

**Objetivo:** que CerenGEST se instale y se actualice en cada equipo sin conocimientos técnicos, y que las tareas
que hay que repetir cada año no dependan de la memoria de nadie.

**Depende de:** P5 (pantalla de entidades, servidor, una sola instancia). Conviene hacerla antes de dar de alta el
primer equipo que no sea el de David. **Desbloquea:** nada.

## Estado de partida

- Se arranca con `python -m cerengest.web` desde la carpeta del proyecto y su `.venv`.
- Las carpetas por defecto (datos, copias, plantillas…) cuelgan de la carpeta del programa (`equipo.RAIZ`).
- La extensión de Chrome se carga «sin empaquetar» desde `extension_chrome/`.
- Varias tablas de referencia caducan cada año (ver la lista de abajo) y solo están anotadas en documentos.

## Tareas

1. **Carpetas fuera del programa.** En una instalación (no en desarrollo), las carpetas por defecto pasan a
   `%LOCALAPPDATA%\CerenGEST\` (datos, copias) y `Documentos\CerenGEST\` (plantillas, exportaciones). En desarrollo
   (cuando existe `pyproject.toml` junto al paquete) siguen como hoy. Nada se mueve solo: si hay datos en la
   ubicación antigua, se usan y se avisa.
2. **Instalador.** Proponer a David dos opciones con sus pros y contras y hacer la que elija:
   (a) carpeta autocontenida con Python incluido y un `CerenGEST.exe` que arranca el servidor y abre el navegador
   (por ejemplo con PyInstaller), más un instalador que crea el acceso directo, sin permisos de administrador;
   (b) guion que instala Python y las dependencias fijadas en un entorno propio.
   Comprobar en un equipo o usuario de Windows limpio: instalar, abrir, crear entidad, generar un PDF con Word,
   leer un QR. Las librerías con parte nativa (`sqlcipher3`, `pypdfium2`, `zxing-cpp`, `pywin32`) son el punto
   delicado: probarlas una a una.
3. **Versión y actualizaciones.**
   - Número de versión del programa visible en «Este equipo», junto a la versión del esquema.
   - Actualizar = instalar encima. Al arrancar con un esquema más nuevo, la copia previa de P5 y las migraciones.
   - Con varios equipos: un equipo antiguo que recibe cambios de uno más nuevo ya se detiene con «actualiza
     CerenGEST»; añadir en «Sincronización» la versión de programa de cada equipo conocido y un aviso «hay equipos
     sin actualizar» en el más nuevo. Recomendación en pantalla: actualizar todos el mismo día.
   - Distribución del instalador: por defecto, David lo deja en una carpeta compartida; CerenGEST **no** se
     descarga ni se actualiza solo.
4. **Extensión de Chrome.** Instrucciones de instalación paso a paso en la propia aplicación («Facturas emitidas →
   Extensión»), con comprobación de que la extensión conecta. Empaquetarla o publicarla, solo si David lo pide.
5. **Tareas de cada enero.** Pantalla «Configuración → Tareas del año» con una lista que se marca y queda en el
   historial. De partida:
   - crear en la aplicación de la AEAT las series del año (F27_, R27_);
   - factor de actualización de precios y precios cerrados del año;
   - módulos del Catastro (`referencias/catastro_modulos_<año>.csv`) y fuentes de coste
     (`referencias/costes_referencia.json`: nuevo Emedos, IPC definitivo);
   - tarifas de visado de los colegios y precio base del COAL;
   - festivos del año y costes de personas e indirectos (coste hora);
   - límites fiscales que estén en el código: manutención diaria, 1 % de representación, bienes de escaso valor,
     tabla de amortización, umbral del 347, gastos de difícil justificación;
   - diseños de registro de la AEAT de los modelos (comprobar si han cambiado antes del primer trimestre);
   - modelo y precios del lector con Claude (`lector_claude.py`) y tope mensual;
   - prueba de restauración de una copia y revisión de quién tiene acceso (usuarios y equipos);
   - actualizar dependencias y volver a fijarlas (`requisitos-fijados.txt`), con la suite completa.
   Los valores que hoy son constantes en el código y cambian con los años se reúnen en
   `cerengest/referencias/limites_<año>.json`, con el año y la fuente de cada uno.
6. **Ayuda dentro de la aplicación.** Una página por área con lo imprescindible, escrita a partir de
   `docs/decisiones.md`: qué hace cada pantalla y qué no hace el programa (no emite facturas, no presenta
   impuestos, no paga).

## Criterios de aceptación

- Instalación y arranque en un usuario de Windows limpio, sin consola ni permisos de administrador.
- La lista de tareas del año aparece el 1 de enero con todo sin marcar y avisa en Inicio mientras quede algo.
- `grep` de importes y porcentajes fiscales en el código devuelve solo lecturas del archivo de límites.

## Fuera de alcance

Actualización automática por internet. Firma de código. Versión para otros sistemas operativos.

## Ideas para después

- Icono propio para `CerenGEST.exe` y los accesos directos (hoy, el de PyInstaller).
- Firmar el programa para que SmartScreen y los antivirus no avisen (fuera de alcance de la fase).
- Botón «Comprobar la instalación» en «Este equipo» (hoy, `CerenGEST.exe --comprobar`).
- Que el aviso «hay equipos sin actualizar» llegue también a los equipos con acceso limitado (lo reenviado no
  lleva la versión del programa).
- Llevar al archivo de límites del año la provisión del 20 % de tesorería y el IVA del vehículo si la asesoría
  confirma que son criterios que cambian con los años.
- «Dar por hechas todas» en la lista de tareas del primer año, y permitir tareas propias del estudio.
- Empaquetar o publicar la extensión de Chrome (solo si David lo pide).
- Icono en la zona de notificación de Windows para ver que CerenGEST sigue abierto y cerrarlo desde ahí.
