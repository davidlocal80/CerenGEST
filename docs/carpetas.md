# Carpetas de CerenGEST (23/11/2026)

Qué carpetas usa el programa, dónde conviene tener cada una y qué va dentro. Las rutas se eligen en cada equipo en
**Configuración → Este equipo**; si no se elige nada, el programa usa las «de partida» que se indican. Sacado del
código (`cerengest/equipo.py` y los módulos que escriben en cada carpeta).

Regla general: **en el disco local, lo que abre el programa y lo que va sin cifrar; en Dropbox, lo que tienen que
ver los dos socios, el móvil o un colaborador.** Las bases de datos nunca van en Dropbox: por Dropbox solo viajan
los diarios de cambios, cifrados.

## 1. En el disco local de cada equipo

```
%LOCALAPPDATA%\Programs\CerenGEST\          EL PROGRAMA (lo deja el instalador; actualizar lo sustituye entero)
├─ CerenGEST.exe
├─ version.txt
├─ extension_chrome\                        la extensión que se carga en Chrome desde aquí
└─ …                                        el resto del programa. Aquí no se guarda nada tuyo

%LOCALAPPDATA%\CerenGEST\                   LO QUE ES SOLO DE ESTE EQUIPO Y NUNCA VIAJA
├─ datos\                                   «Datos»: una base cifrada por entidad
│  ├─ ceren.cgdb                            (y sus auxiliares ceren.cgdb-wal y -shm mientras está abierta)
│  └─ <otra entidad>.cgdb
└─ copias\                                  «Copias de seguridad» (mejor en OTRO disco: ver abajo)
   └─ <entidad>\
      └─ <entidad>_AAAA-MM-DD_HHMMSS.cgdb   cifradas; se conservan 7 diarias, 4 semanales y 12 mensuales

%APPDATA%\CerenGEST\                        CONFIGURACIÓN DE ESTE EQUIPO (no se sincroniza)
├─ equipo.json                              las rutas de esta lista y los ajustes del equipo
├─ instancia-<entidad>.json                 mientras el programa está abierto
├─ pendiente-<entidad>.json                 solo si hay una restauración de copia por terminar
└─ registro\cerengest.log                   registro de errores

Almacén de credenciales de Windows          LAS CLAVES (nunca en archivos)
```

Sin cifrar, y por eso fuera de la nube salvo que tú decidas otra cosa:

```
Documentos\CerenGEST\                       (si «Documentos» está en OneDrive, el programa usa %LOCALAPPDATA%\CerenGEST)
├─ exportaciones\                           «Exportaciones e informes»
│  ├─ libros, modelos y exportaciones en Excel, agenda_<usuario>_….ics, registro_presupuestos_….xlsx
│  ├─ Facturae\                             Facturae y PDF de la AEAT de las facturas sin expediente (P14)
│  ├─ imputaciones\                         lo que la comunidad publica para la entidad de cada socio (P15): su
│  │                                        imputación y su vivienda. Estos archivos (.cgimp) SÍ van cifrados
│  └─ Informes\<entidad>\
│     ├─ panel_del_estudio.html, pendiente_de_cobro.html, prevision_de_tesoreria.html,
│     │  iva_del_trimestre.html, carga_de_trabajo.html, obras_para_la_rc.html
│     ├─ informes.xlsx
│     └─ hoja_del_dia_<usuario>.html        la hoja del día para el móvil
└─ personal\                                «Documentos de personal»
   └─ <id del empleado>\contrato.pdf        contratos y convenios de prácticas
```

Copias, en otro disco:

```
D:\CerenGEST\copias\                        primera carpeta de copias de este PC (disco distinto del de los datos)
├─ <entidad>\<entidad>_AAAA-MM-DD_HHMMSS.cgdb
└─ codigo\cerengest_AAAA-MM-DD.bundle       copia del código (solo en el PC donde se desarrolla)

<disco externo o segunda nube>\             «Segunda carpeta de copias» (opcional): duplica cada copia diaria
└─ <entidad>\…
```

Solo en el PC donde se desarrolla el programa: `C:\CerenGEST1` (el código). En ese PC, las carpetas de partida
cuelgan de ahí (`datos`, `copias`, `recibidos`, `exportaciones`, `plantillas`…) mientras no se elijan otras.

## 2. En Dropbox

```
Dropbox\CerenGEST\
├─ sincronizacion\                          «Sincronización»: TODO CIFRADO. SOLO LOS SOCIOS
│  └─ <entidad>\
│     └─ g1\                                generación de claves (g2, g3… si se cambian)
│        ├─ <socio>\<equipo>.cglog          el diario de cambios de cada equipo de socio (no se recorta nunca)
│        ├─ _fotos\<AAAA-MM>_<equipo>.cgfoto   copia completa mensual para que un equipo nuevo se una (3 por equipo)
│        └─ _accesos\<destino>.<emisor>.cgacc  solo entre socios: la clave nueva tras un cambio de claves
│
├─ <carpeta de intercambio de un colaborador>\   UNA POR COLABORADOR, al lado de «sincronizacion». TODO CIFRADO.
│  └─ <entidad>\                            Se comparte solo con esa persona; el nombre se escribe en su usuario
│     ├─ _solicitudes\<usuario>-<equipo>.json   su petición de acceso, hasta que un socio la aprueba
│     └─ g1\
│        ├─ _accesos\<su equipo>.<equipo del socio>.cgacc   lo que puede ver: sus claves, permisos y expedientes
│        ├─ <socio>\<equipo del socio>.cglog   lo que los socios le reenvían: solo lo de sus expedientes y módulos
│        └─ <colaborador>\<su equipo>.cglog    su propio diario, que leen los socios
│
├─ recibidos\                               «Facturas y tickets recibidos»: SIN CIFRAR. Solo socios
│  ├─ Entrada\                              aquí se dejan los PDF y las fotos de facturas (también desde el móvil)
│  │  ├─ Repetidos\                         lo que ya estaba en la bandeja
│  │  ├─ Fotos\                             fotos de obra hechas con el móvil
│  │  ├─ Horas\                             horas_<usuario>_AAAA-MM.txt y jornada_<usuario>_AAAA-MM.txt
│  │  └─ Visitas\                           fotos y notas de voz de una visita
│  │     └─ Importados\                     los originales, una vez pasados al diario de obra
│  ├─ FR_2026_1T\ … FR_2026_4T\             las facturas ya archivadas, por trimestre de la factura
│  └─ FR_2027_1T\ …
│
└─ plantillas\                              «Plantillas Word»: las mismas para los dos socios
   ├─ presupuesto, hoja de encargo, proforma… (.docx)
   └─ Impresos\                             impresos de los colegios (los de partida vienen con el programa;
                                            uno con el mismo nombre aquí manda)

Dropbox\1_ACTIVIDAD\                        «Carpetas de los expedientes»: el árbol que ya tenéis
├─ 101_DOCENCIA\
├─ 102_EDIFICACIÓN\
│  └─ <código>_<título>\
│     ├─ 01_ESTUDIO PREVIO\ (01_DOCUMENTOS, 02_FOTOS, 03_NORMATIVA, 04_PROPUESTAS ANTIGUAS)
│     ├─ 02_PROYECTO\ (00_AUXILIAR … 12_CONTROL DE CALIDAD)
│     ├─ 03_GESTIÓN\
│     ├─ 04_EJECUCIÓN DE OBRA\ (CFO, CONTROL DE CALIDAD, DOCUMENTOS, OFERTAS)
│     ├─ 05_OBRA\ (01_DOCUMENTOS, 02_FOTOS)
│     └─ Notas\, Correos\ (y Correos\WhatsApp\), Entregas\, Facturas\      las que añade CerenGEST (Facturas: Facturae y su PDF de la AEAT)
├─ 103_CONCURSOS\
├─ 104_CERTIFICACIONES\<n>_<año>_CERTIS\<código>_<título>\FOTOS\
├─ 105_INFORMES\
├─ 106_LICENCIAS\
├─ 107_ITE_IEE\
├─ 108_OTROS\                               (BREEAM y otros)
└─ 113_URBANISMO\
```

Los tipos sencillos (ITE-IEE, licencias, urbanismo, informes, docencia, concursos, otros) llevan dentro de cada
expediente `Encargo\`, `Fotos\` y `Gestion\`. La raíz y las subcarpetas de cada tipo se cambian en el programa
(estructuras de carpeta); el nombre de la carpeta de un expediente es siempre `<código>_<título>`.

## 3. Lo que hay que decidir en cada equipo

| Carpeta | De partida | Recomendado |
|---|---|---|
| Datos | `%LOCALAPPDATA%\CerenGEST\datos` | Dejarla. Nunca en Dropbox ni en OneDrive |
| Copias | `%LOCALAPPDATA%\CerenGEST\copias` | Otro disco (`D:\CerenGEST\copias`); el programa avisa si coincide con el de los datos |
| Segunda carpeta de copias | sin usar | Disco externo o una segunda nube |
| Sincronización | `Documentos\CerenGEST\sincronizacion` | `Dropbox\CerenGEST\sincronizacion`: la misma carpeta de Dropbox en los equipos de los socios, compartida solo entre ellos |
| Intercambio de cada colaborador | no hay: se crea al darle acceso | Una carpeta por colaborador **al lado** de `sincronizacion` (el programa la busca ahí), compartida solo con esa persona. En el equipo del colaborador, es la que se escribe como carpeta de sincronización |
| Recibidos | `Documentos\CerenGEST\recibidos` | `Dropbox\CerenGEST\recibidos`, compartida solo entre socios |
| Expedientes | `Documentos\CerenGEST\expedientes` | `Dropbox\1_ACTIVIDAD` |
| Plantillas | `Documentos\CerenGEST\plantillas` | `Dropbox\CerenGEST\plantillas` |
| Exportaciones | `Documentos\CerenGEST\exportaciones` | Local. En Dropbox solo si quieres leer los informes y la hoja del día en el móvil: van sin cifrar y los ve quien tenga acceso a esa carpeta |
| Personal | `Documentos\CerenGEST\personal` | Local, fuera de carpetas compartidas |

Un colaborador externo **no ve la carpeta `sincronizacion`** (decisión de David del 17/11/2026): solo su carpeta de
intercambio y, si se le quiere dar, la de sus expedientes. Así no carga en su cuota de Dropbox con los diarios ni
con las copias mensuales de los socios, no puede borrarlos y no ve cuántos archivos hay ni de cuándo son. No se le
comparte `recibidos`, `plantillas` ni nada sin cifrar. Si un empleado va a apuntar horas o fichar desde el móvil,
se le comparte solo `recibidos\Entrada\Horas` (verá los archivos de horas de los demás que estén allí).

Para que eso funcione en Dropbox, **`Dropbox\CerenGEST` no se comparte entera**: se comparte cada carpeta de dentro
por separado (`sincronizacion`, `recibidos` y `plantillas` entre socios; cada carpeta de intercambio, con su
colaborador). Cada socio coloca las carpetas de intercambio que reciba al lado de su `sincronizacion`.
