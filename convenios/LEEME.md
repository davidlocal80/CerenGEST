# Pasar las tablas del convenio a CerenGEST (una vez al año)

Para la tarea «Tablas y precios del convenio» de Configuración → Tareas del año (P26).

No hay ninguna fuente oficial con las tablas de los convenios provinciales en un formato que se pueda leer solo: el
texto y las revisiones salen en PDF en el boletín provincial. Por eso se hace así, a mano y con revisión.

## Lo que hace David

1. Cuando el boletín provincial publique la revisión salarial (o el convenio nuevo), descarga el PDF y déjalo en esta
   carpeta (`C:\CerenGEST1\convenios`). Un buen nombre: `bop_salamanca_2027_034.pdf` (provincia, año, número).
2. Abre una sesión de Claude Code en `C:\CerenGEST1` y pídele: «Sigue convenios/LEEME.md con el PDF que he dejado».
3. Cuando esté hecho y fusionado, haz el instalador nuevo e instálalo. En CerenGEST: Configuración → Personal →
   Tablas de nóminas → «Cargar las tablas que trae CerenGEST». Coteja cada dato con el boletín y, si está bien,
   márcalo «Vigente». Marca la tarea como hecha.

Los PDF de esta carpeta no se guardan en el historial (`.gitignore`): son públicos y la fuente de cada dato ya dice de
qué boletín y de qué página sale.

## Lo que hace la sesión de Claude

Trabaja solo dentro de `C:\CerenGEST1`, en una rama propia (`convenio-<año>`), sin conectarse a nada de fuera. Lee el
PDF de esta carpeta y nada más.

1. **Qué convenio y qué año.** Busca el convenio en `cerengest/referencias/nominas_tablas.json` (`convenios`, por su
   nombre y su código de registro). Si no está, para y pregunta a David: un convenio nuevo es una decisión suya.
2. **La tabla de niveles del año** (`tablas` → `"<año>"`): `fuente` con el boletín, su número, la fecha **y la página**
   («BOP de Salamanca n.º 34, 18/02/2027, anexo I, p. 12»), `estado` `"revisar"` y `niveles`, cada uno con las columnas
   de `_columnas_niveles` (importes en euros con punto: `"1406.20"`; lo que no dé el convenio, `null`). Si la tabla
   del año ya existe en el archivo, no la cambies: díselo a David (lo que esté en su base no se pisa al cargar).
3. **Los precios del año** (`precios` → `"<año>"`), con las claves de `cerengest/nominas_precios.py` (`CLAVES`). Cada
   dato es `["valor", "fuente con la página", "revisar"]`:
   - `hora_extra` y `hora_extra_fm`: si el convenio da un precio por nivel, un objeto `{"<nivel>": [...]}`; si da uno
     para todos, el dato directamente;
   - `recargo_hora_extra_pct` y `recargo_hora_extra_fm_pct`: el recargo sobre la hora ordinaria, en tanto por ciento
     (`"75"`), si el convenio lo fija así en lugar de un precio;
   - `km`: euros por kilómetro; `dieta_media`, `dieta_completa`, `dieta_media_extranjero`, `dieta_completa_extranjero`:
     importe por día de la comida (sin el hotel); `teletrabajo_dia` y `teletrabajo_mes`: por día y máximo al mes.
4. **Datos del convenio** que cambien (jornada anual, horas semanales, pagas): en el propio convenio del archivo y,
   con la página, en sus `notas`.
5. **No inventes.** Lo que el boletín no diga, no se pone (sin dato, CerenGEST lo pide o lo avisa). Nada se marca
   «vigente»: eso lo hace David al cotejarlo. Si un dato se lee mal (una imagen, una tabla cortada), dilo.
6. Pasa `.venv\Scripts\python.exe -m pytest -q tests/test_nominas_precios.py tests/test_nominas_calculo.py
   tests/test_nominas_cantidades.py` y confirma en la rama («Convenio: tablas y precios de <año> de <convenio>»).
   No fusiones ni hagas el instalador.
7. Deja a David la lista de lo que has pasado, con la página de cada dato, y lo que no has encontrado.
