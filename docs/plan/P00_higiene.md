# P0 · Higiene del proyecto

**Objetivo:** dejar el proyecto en condiciones de trabajar rápido y sin sorpresas: dependencias completas y fijadas,
pruebas rápidas, registro de errores y cuatro arreglos sueltos. Fase corta; todas las tareas son «directas» (no
necesitan plan previo), salvo la 7.

**Depende de:** nada. **Desbloquea:** todas.

## Estado de partida

- `pyproject.toml` no declara `docxtpl` ni `pywin32`, que `cerengest/documentos.py` usa. Están instalados en `.venv`.
- `[tool.setuptools.package-data]` solo incluye `referencias/*.csv`: faltan `referencias/*.json` y `disenos/*.json`.
- No hay archivo de versiones fijadas. Versiones instaladas hoy: Flask 3.1.3, Werkzeug 3.1.9, Jinja2 3.1.6,
  sqlcipher3 0.6.5, cryptography 50.0.2, keyring 25.7.0, openpyxl 3.1.5, pypdf 7.1.0, pypdfium2 5.15.2,
  pillow 13.0.0, zxing-cpp 3.1.1, anthropic 2.8.0, docxtpl 0.20.2, pywin32 312, lxml 6.1.3.
- La suite tarda unos 5 minutos (384 pruebas).
- No hay registro de errores: un fallo inesperado solo se ve en la consola.
- El repositorio no tiene remoto: el código solo existe en este disco. Ramas locales: `main`, `pulido-contabilidad`
  (la vigente) y cuatro de fases ya fusionadas.
- `.claude/launch.json` tiene una configuración («cerengest-pruebas-intl») que apunta a una carpeta temporal que ya
  no existe.

## Tareas

1. **Dependencias.** Añadir a `pyproject.toml`: `docxtpl>=0.20`, `pywin32>=311; sys_platform == "win32"` y
   `defusedxml>=0.7`. Completar `package-data`: `"cerengest" = ["referencias/*.csv", "referencias/*.json",
   "disenos/*.json"]`. Crear `requisitos-fijados.txt` con `pip freeze` de `.venv` (sin la línea del propio
   proyecto) y una nota en `convenciones.md` de cómo regenerarlo.
2. **Pruebas rápidas y lentas.** Medido el 16/11/2026 (`pytest --durations=30`, 310 s en total):
   - casi todo el tiempo es preparar y cerrar la entidad de cada prueba: ~1,1–1,4 s de `setup` (crear la base y
     aplicar las 30 migraciones) y ~1,1 s de `teardown`, por 384 pruebas;
   - `test_copias.py::test_exportar_con_contrasena_e_importar` tarda 48 s (derivación de la contraseña);
   - pasan de 3 s: `test_pdf_con_word`, `test_leer_por_api_con_tope` y `test_bandeja_de_recibidos`.

   Qué hacer:
   - en `tests/conftest.py`, crear **una vez por sesión de pruebas** una entidad vacía ya migrada y una demo
     completa (fixtures de ámbito `session`), cerrarlas, y en cada prueba copiar el archivo `.cgdb` a `tmp_path` y
     abrirlo con su clave (el almacén en memoria debe conservar esa clave entre pruebas). La fixture `con` y el
     `cliente` de `test_web.py` pasan a usar la copia. Las pruebas que necesitan crear la entidad de verdad
     (`test_entidad.py`, `test_sincronizacion.py`, `test_copias.py`) siguen haciéndolo;
   - marcar con `@pytest.mark.lenta` las cuatro pruebas citadas y registrar el marcador en
     `[tool.pytest.ini_options]`;
   - averiguar por qué el cierre tarda más de un segundo (¿`conexion.close()` con WAL?) y arreglarlo si es simple;
   - la salida de la suite incluye un volcado de pila de `faulthandler` («Current thread's C stack trace») sin que
     falle ninguna prueba: localizar qué prueba lo provoca (candidata: la que abre Word) y anotarlo.

   Objetivo: `pytest -q -m "not lenta"` en menos de 90 s. No se quita ninguna prueba. Actualizar `convenciones.md`
   con los dos comandos.
3. **Registro de errores.** Módulo `cerengest/registro.py`: `logging` a `%APPDATA%\CerenGEST\registro\cerengest.log`
   (ruta sustituible por `CERENGEST_REGISTRO` para pruebas), rotación de 5 archivos de 1 MB. En la web, un
   `errorhandler(Exception)` que anota la traza y enseña una pantalla «Algo ha fallado» con la hora y un texto
   corto, sin traza. **Nunca se anotan** claves, cuerpos de formularios, NIF ni importes: solo ruta, método, tipo de
   error y traza. Prueba: una ruta que lanza una excepción devuelve 500 con la pantalla y deja una línea en el
   registro.
4. **Lectura de XML endurecida.** En `cerengest/lector.py` (y en cualquier otro punto que lea XML de fuera),
   sustituir `xml.etree.ElementTree.fromstring` por `defusedxml.ElementTree.fromstring`. Prueba: un XML con una
   entidad expandible se rechaza con `DatoInvalido`, no con una excepción sin controlar.
5. **Redondeos de dinero.** Quitar `float` y `round()` de: `presupuestos.py` (reparto por fases, línea ~137),
   `proformas.py` (porcentajes de IVA y retención al guardar, líneas ~163), `modelos.py` (`_pct184`, línea ~978) y
   `recibidos.py` (vivienda, línea ~410). Usar `Decimal` y `ROUND_HALF_UP`. Las columnas `REAL` existentes se
   quedan (no se migra el tipo); se guarda `str(Decimal)` donde SQLite lo admita sin cambiar el resultado. Prueba
   por caso con un importe que redondee distinto con el método antiguo (p. ej. base 1.000,05 € al 33,33 %).
6. **Limpieza.** Quitar de `.claude/launch.json` la configuración «cerengest-pruebas-intl». Borrar las ramas locales
   ya fusionadas solo si David lo pide (por defecto, no).
7. **Copia del código fuera de este disco (decisión de David).** Proponer a David, sin hacerlo: (a) repositorio
   remoto privado, o (b) `git bundle` semanal a la carpeta de copias. Por defecto, (b): comando
   `python -m cerengest.mantenimiento copia-codigo` que escribe `<copias>/codigo/cerengest_AAAA-MM-DD.bundle` y
   conserva los 8 últimos. No se sube nada a ningún servicio sin su visto bueno.

## Criterios de aceptación

- `pip install -e .` en un entorno limpio instala todo lo que el programa importa.
- `pytest -q -m "not lenta"` < 90 s; `pytest -q` completo en verde.
- Un error inesperado en cualquier pantalla deja traza en el registro y no enseña datos internos.
- `grep -rn "float(\|round(" cerengest` solo devuelve usos que no son dinero (horas, superficies, coeficientes).

## Fuera de alcance

Partir módulos grandes (P7), cambiar de servidor web (P5), cualquier pantalla nueva.

## Ideas para después

(vacío)
