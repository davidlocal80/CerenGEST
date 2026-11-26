# Lo que depende de David

Lista única de lo que está en manos de David. La mantiene la conversación «Pendientes de David»; las fases, al
cerrar, añaden aquí lo que dejen en su mano. Lo hecho no se borra: pasa a «Hecho», con su fecha.

Actualizado: 26/11/2026.

## 1. Para que el trabajo siga (lo primero)

- [ ] **Currículum de proyectos (P19):** dejar un ejemplo real del currículum que usáis hoy en
  `C:\CerenGEST1\datos_prueba\curriculum\`, para ajustar a él la plantilla `curriculum.docx` (hoy tiene un formato
  de partida: ficha por proyecto con fotos o listado en tabla).
- [ ] **Instalar la versión 2026.11.5** en tu equipo (instalar encima de la anterior: no toca datos) con
  `C:\CerenGEST1\dist\CerenGEST-instalar-2026.11.5.exe`, y en el otro equipo el mismo día. Es la prueba 1.1 de la
  hoja. Lleva P26, P24, P25 y P27 y el esquema M86: al abrir cada entidad hace antes una copia. Desde P24 ya no se
  entra sin contraseña: la primera vez cada uno se pone la suya. Con P27 los correos solo salen si la dirección está
  en la ficha del cliente o del proveedor: anótalas antes de probar Correos.
- [ ] **Preguntar a la asesoría antes de la primera factura real con el programa (P23).** Las cinco preguntas están
  en `docs/verifactu/opciones.md` («Para la asesoría»): si este programa propio vale hasta el 6/10/2028 y qué
  sanciones hay antes; si una factura ya entregada se puede anular; en qué trimestre va el IVA de una proforma
  cobrada antes; cómo arreglar dos facturas entregadas con el mismo número; y cuánto tiempo conservar el PDF y el
  registro de cada factura.
- [ ] **Fijar la primera factura del programa (P23), solo tras la respuesta de la asesoría** y con la versión que lleve
  P23 instalada en los dos equipos: en la entidad de CEREN, Facturas emitidas → Registro de facturación. Hasta
  entonces se sigue con la aplicación de la AEAT como siempre (pasos en `docs/pruebas/emision_facturas.md`, 5).

## 2. Decisiones

- [ ] **Emitir o no con VERI\*FACTU desde CerenGEST.** El informe (`docs/verifactu/informe.md`) recomienda no emitir
  todavía: CEREN pasaría a ser «fabricante» del programa. La obligación ya no empieza el 1 de julio de 2027: el Real
  Decreto-ley 43/2026 (BOE del 25/11/2026) la lleva a la fecha de la factura electrónica obligatoria (según la
  prensa, octubre de 2028; el texto remite al Real Decreto 238/2026 y no escribe la fecha).
- [ ] **Real Decreto-ley 43/2026 (BOE del 25/11/2026): dos opciones que se piden en marzo de 2027**, para hablar con
  la asesoría. El detalle está en `docs/consultas/rdl_43_2026.md`.
  - **IVA una vez al año:** CEREN puede acogerse (factura menos de 85.000 € y sus socios son personas físicas). Una
    declaración anual y tres pagos domiciliados el 20 de abril, julio y octubre, cada uno un cuarto del IVA del año
    anterior. Si se renuncia después, la renuncia dura tres años como mínimo.
  - **Pago fraccionado del IRPF de cada socio:** en 2027 baja al 19 % sin pedir nada. Aparte, se puede optar por
    pagarlo con el tipo medio del año anterior, domiciliado.
- [ ] **Subir el código a algún sitio fuera** (si quieres copia fuera del equipo). Las ramas ya están fusionadas en
  `main` (24/11/2026); no hay ningún remoto.
- [ ] **Carpeta de exportaciones dentro de Dropbox, sí o no.** Hace falta para ver en el móvil la hoja del día y los
  informes, pero esos archivos salen sin el cifrado de CerenGEST.
- [ ] **Convenio de oficinas y despachos** que se aplica a las nóminas: Salamanca o Valladolid. Cuando lo sepas,
  revisa en Configuración → Personal y nóminas → «Tablas de nóminas» la columna «Grupo de cotización» de ese
  convenio: los grupos que trae CerenGEST son una propuesta (los de Valladolid salen vacíos), y la ficha de personal
  los propone al elegir el nivel (repaso de noviembre).
- [ ] **Precios de ese convenio para las nóminas por cantidades (P26).** CerenGEST no trae todavía ningún precio real
  de hora extra, kilómetro, dietas ni teletrabajo (no encontré el texto del boletín con sus páginas). Deja el PDF del
  boletín en `C:\CerenGEST1\convenios` y pide a una sesión de Claude que siga `convenios/LEEME.md`; después,
  cotéjalos en Tablas de nóminas y márcalos «Vigente». Mientras tanto, sin precio de la hora extra se paga la hora
  ordinaria (con aviso), y el kilómetro puede ir con el precio del estudio (Datos del estudio → «Listas y textos»).
- [ ] **Fichas de personal reales con «Salario bruto anual»** (repaso de noviembre): desde ahora ese salario entra en
  la nómina como total fijo del año (lo que pase del convenio va como «mejora voluntaria»; el complemento fijo cuenta
  dentro). Antes se guardaba y no lo usaba nada. Si alguna ficha lo tiene escrito, ábrela y comprueba la línea
  «Mejora sobre el convenio» antes de calcular la próxima nómina.
- [ ] **Cómo proteger las claves de las entidades** más allá del almacén de Windows: Windows Hello con el chip
  TPM, contraseña al abrir o llave de seguridad FIDO2. Los ordenadores de respaldo antiguos no tienen chip
  (`docs/plan/observaciones_david_2026-11.md`, apartado 10). Mientras tanto: cifrado del disco, contraseña de Windows
  fuerte y bloquear la sesión.
- [ ] **Valores puestos por defecto que esperan tu sí** (están en `docs/decisiones.md`, al final de cada fase, como
  «Pendiente de confirmar»):
  - móvil (P20): los partes del archivo entran siempre como trabajo «técnico»; una sola línea de jornada por día;
    la hoja del día la puede hacer quien tiene la agenda solo en consulta;
  - paneles (P12): el bloque del IVA pide el módulo de contabilidad; en rentabilidad no entran los expedientes en
    presupuesto o rechazados; el modo pantalla se actualiza cada 5 minutos;
  - instalador (P16): la lista de tareas de 2026 sale ya sin marcar; el 5 % de difícil justificación de 2026;
  - tareas y equipo (P18): 22 días laborables de vacaciones de partida para cada persona; que el teletrabajo también
    pase por el visto bueno cuando está encendido; que el «cobrado» del informe de producción vaya con IVA; que la
    tarea que propone Claude sea siempre de quien encendió la entrada;
  - comercial (P19): con menos de cinco presupuestos decididos de esa procedencia y ese tipo, la probabilidad de
    partida es la general del estudio (sin ninguno, 50 %); 30 días sin contacto para el aviso; sacar la lista para
    boletines solo lo puede hacer un socio; el recordatorio de las peticiones de consentimiento, a los 15 días;
    «Preguntar a los datos» enseña como mucho 500 filas. Y una cosa que falta: un consentimiento de comunicaciones
    no se puede retirar (hoy solo anonimizando a la persona), así que quien lo retire seguiría en la lista para
    boletines; dime si quieres que se haga.
- [ ] **Visto bueno de las ausencias (P18):** decidir si lo enciendes (Datos del estudio → «Ausencias»). Está
  apagado: las ausencias valen desde que se apuntan, como hasta ahora.

## 3. Con la asesoría

- [ ] **Enviarles las consultas que siguen abiertas** (`docs/consultas/respuesta_asesoria.md`, apartado «Preguntas
  que quedan sin contestar»):
  - gastos con la factura a nombre de un socio: si hay pacto para cargarlos a la comunidad o son del socio;
  - cuotas de autónomos (RETA) y seguro de salud pagados por CEREN: si son retirada del socio;
  - regularizaciones de años anteriores y de 2025 y 2026;
  - qué presentan ellos en el 390, el 347 y el 184, para que el programa saque lo mismo;
  - cómo afecta ser «fabricante» de un programa de facturación hecho para uso propio.
- [ ] **Tres preguntas nuevas de las personas físicas (P15):**
  - si los gastos tuyos ligados a la comunidad (vivienda, colegio, responsabilidad civil) restan en tu 130;
  - en qué actividad resta la vivienda afecta;
  - los topes de la mutualidad y del seguro de salud (el programa hoy no los aplica: solo avisa).
- [ ] **Dos preguntas de las parejas y familias (P25):**
  - cómo se reparten en la renta los intereses, dividendos y ganancias de las cuentas e inversiones comunes de una
    pareja (casada en gananciales o no), y si hace falta algo más que lo que ya declara cada uno (el programa los
    reparte por el porcentaje de cada miembro);
  - los límites de lo aportado a planes de pensiones (el resumen para la renta solo avisa).
- [ ] **Una pregunta del repaso de noviembre:** los gastos de difícil justificación de cada socio en el 184 (y en los
  datos del 130) se calculan sobre el rendimiento de la comunidad por su participación. Si un socio tiene gastos a su
  nombre que paga la comunidad, ¿se calculan sobre lo que le queda a él después de esos gastos? Cambia el reparto entre
  los dos socios, no la suma (`docs/repaso_codigo_2026-11.md`, duda d1).
- [ ] **Encargos con administraciones:** una comunidad de bienes no puede contratar con la Administración (artículo
  65 de la Ley de Contratos del Sector Público). ¿A nombre de quién están los encargos que se facturan a
  ayuntamientos u otros organismos, y a nombre de quién debe ir la factura y su Facturae?
  (`docs/plan/observaciones_david_2026-11.md`, apartado 4).
- [ ] **Saber de dónde salen las respuestas del 23/11/2026** y si van firmadas: son un análisis sin firma y se han
  tratado como orientativas.
- [ ] **Repasar con ellos los límites fiscales de 2026** (Configuración → Tareas del año): las fuentes se escribieron
  de memoria.

## 4. Papeles y datos que hay que conseguir

- [ ] **Epígrafe del IAE** tal como figura en el certificado censal (el programa usa el 843.2 de la sección 1ª).
- [ ] **Contrato del coworking.**
- [ ] **Resolución del Kit Digital.**
- [ ] **Registro de viajes del vehículo**, para sostener el 50 % de IVA deducible que has decidido mantener.
- [ ] **Modelo 036:** declarar en el censo la afectación de la vivienda, si la llevas a tu entidad.
- [ ] **Códigos DIR3** de los clientes que sean administración (cuando haya una factura para alguno).

## 5. En tus equipos

- [ ] **Claude:** en `claude_desktop_config.json`, quitar `"--puerto", "8772"` del bloque «cerengest» (hoy apunta a
  la demo) y poner la ruta del programa instalado (la enseña Gestión → Ayuda → «Pedirle cosas a Claude»). Después,
  reiniciar la aplicación.
- [ ] **Usuarios:** ligar tu usuario a tu persona del estudio (Configuración → Usuarios y permisos), para que Claude
  pueda proponerte horas.
- [ ] **Tu entidad personal de verdad:** crearla, escribir tu nombre como «Apellido1 Apellido2 Nombre» y vincularla
  con CEREN. Pasos: `docs/pruebas/personas_fisicas.md`.
- [ ] **Migración de tu Excel personal:** decidir las dudas que dejó (45 filas sin cuenta, 3 con fecha de otro año,
  2 facturas sin número).
- [ ] **Tras instalar la versión que lleve P24:** al entrar en cada entidad ya se pide usuario y contraseña. Quien no
  la tenía la elige al entrar, **cada uno en su propio equipo** (Miguel en el suyo). En Inicio di si cada entidad es de
  prueba o real (las de prueba de tu PC se podrán quitar después, desde dentro, en Configuración → Quitar o eliminar
  la entidad). En tu entidad personal, revisa una vez sus módulos (Configuración → Módulos de la entidad).
- [ ] **Dropbox:** no compartir la carpeta `Dropbox\CerenGEST` entera. La de sincronización es solo de los socios;
  cada colaborador tiene su carpeta de intercambio. Esquema: `docs/carpetas.md`.

## 6. Pruebas

El instalador nuevo ya está hecho (2026.11.5, 26/11/2026). **Empieza por la hoja corta,** `docs/pruebas/hoja_corta.html`
(23 pruebas imprescindibles, unas tres horas y media en ratos; el bloque de dos equipos, con Miguel). Es lo que hay que
probar antes de meter datos reales. La hoja entera es `docs/pruebas/hoja_de_pruebas.html` (151 pruebas en 19 bloques):
el resto se hace cuando toque usar esa parte, y cada prueba lleva el mismo número en las dos.

- [ ] 1. Instalar y actualizar (8) · con P24 ya no se entra sin contraseña
- [ ] 2. Que no se pueda perder nada (9)
- [ ] 3. Dos equipos a la vez (8)
- [ ] 4. Un colaborador con acceso limitado (7)
- [ ] 5. Lo que depende de otros programas (15)
- [ ] 6. Desde el móvil (5)
- [ ] 7. Paneles e informes (8)
- [ ] 8. Tu entidad personal (10)
- [ ] 9. Pedirle cosas a Claude (7)
- [ ] 10. Lo que sale hacia fuera (7)
- [ ] 11. Tus números (8)
- [ ] 12. Tareas, equipo y producción (8)
- [ ] 13. Comercial, currículum y cliente (9)
- [ ] 14. Repaso de noviembre: nóminas, menú y arreglos (6)
- [ ] 15. Expedir facturas desde CerenGEST (7) · con la demo, nunca con CEREN hasta la asesoría (va en el instalador
  que lleve P23, aún sin hacer)
- [ ] 16. Nóminas por cantidades, ausencias en un solo sitio y arreglos (7) · P26, con la demo del lanzador (va en el
  instalador que lleve P26, aún sin hacer; detalle en `docs/pruebas/personal_cantidades.md`)
- [ ] 17. Entrar, entidades y módulos (8) · P24, con entidades de prueba; la última, **con Miguel y dos equipos de
  verdad** (unirse con invitación sin clave de recuperación; sin probar aún fuera de un solo PC). Detalle en
  `docs/pruebas/entrada_entidades.md` (va en el instalador que lleve P24, aún sin hacer)
- [ ] 18. Parejas y familias, vínculos con varias entidades, proyectos e inversiones (8) · P25, con entidades de prueba
  o la demo `cerengest-p25`. Detalle en `docs/pruebas/parejas_y_proyectos.md` (va en el instalador que lleve P25, aún
  sin hacer)
- [ ] 19. Menús, importación de datos y correos con los clientes (6) · P27, **con Outlook clásico abierto**. Detalle en
  `docs/pruebas/menus_y_correos.md` (va en el instalador que lleve P27, aún sin hacer). Antes, **anota el correo de
  tus clientes y proveedores en su ficha**: desde P27 solo salen los correos de direcciones conocidas.

## Hecho

- 26/11/2026 · Instalador 2026.11.5 con P27 (`dist\CerenGEST-instalar-2026.11.5.exe`). P27 fusionada en `main`
  (1597 pruebas). Probado en una carpeta aparte de `build`, como el anterior.
- 25/11/2026 · Instalador 2026.11.4 con P26, P24 y P25 (`dist\CerenGEST-instalar-2026.11.4.exe`). Todo fusionado
  en `main` (1556 pruebas). Probado en una carpeta aparte de `build`: piezas, puente para Claude, entidad nueva con
  su administrador, PDF con Word, QR y cerrar. La prueba del instalado se ha puesto al día con la entrada de P24.
- 25/11/2026 · P25 (rama `p25-vinculos`, M83–M85): parejas y familias sin NIF con su reparto entre miembros, una
  persona vinculada con varias entidades (cada una con su cuenta y lo suyo en la renta por separado), proyectos e
  inversiones. Decidido después: «Proyectos» viene de partida también en tu entidad personal.

- 25/11/2026 · P24 (rama `p24-entrada`, M80–M82): se entra con usuario y contraseña escritos, sin lista; las entidades
  se crean con su administrador y se unen con invitación (un socio, sin la clave de recuperación); se quitan de un
  equipo o se eliminan para todos; cada entidad tiene sus módulos; bancos y recibidas tienen permiso propio; y un
  movimiento del banco puede ser de la otra entidad vinculada, con su bandeja. Proteger las claves, para después.

- 25/11/2026 · P26 (rama `p26-personal`, M79): la nómina se rellena con horas extra, kilómetros y días de dieta y de
  teletrabajo, y calcula los importes con los precios del convenio (con tus respuestas a la ronda: «sí a todo»); las
  ausencias, solo en Gestión → Ausencias y vacaciones; tarea del año para pasar las tablas del convenio; un solo
  precio por tipo en la calculadora; el lector con Claude dice qué hacer si no encuentra Claude Code (en tu equipo ya
  encuentra el de `C:\Users\david\.local\bin`). Sin fusionar ni instalador todavía.

- 25/11/2026 · P23 (rama `p23-emision`, M78): CerenGEST expide las facturas desde la proforma, sin VERI\*FACTU, con
  tus respuestas a la ronda (primera factura que fija un socio, solo socios en la comunidad, rectificativas de las
  dos formas, huella del estándar de la AEAT). Sin fusionar ni instalador todavía.

- 24/11/2026 · Instalador 2026.11.3 con el repaso del código, las ventanas unidas y nóminas con el salario del
  convenio (`dist\CerenGEST-instalar-2026.11.3.exe`). Todo fusionado en `main`. Probado en una carpeta aparte de
  este equipo; sin probar en otro equipo ni encima del tuyo.

- 24/11/2026 · Repaso del código de P14–P22 (rama `repaso-codigo`, M77): nóminas con el salario del convenio
  propuesto y desplegables, siete fallos arreglados, 75 entradas del menú bajan a 61 con pestañas y las funciones
  repetidas unidas. Informe: `docs/repaso_codigo_2026-11.md`. Falta probarlo a mano (bloque 14 de la hoja) y
  rehacer el instalador cuando se fusione.

- 24/11/2026 · Instalador 2026.11.2 rehecho con todo hasta P19 (`dist\CerenGEST-instalar-2026.11.2.exe`). Probado
  en una carpeta aparte de este equipo: las 13 piezas, el puente para Claude, crear una entidad, PDF con Word, QR y
  cerrar. Sin probar todavía en otro equipo ni instalado encima del tuyo.

- 24/11/2026 · P19 (comercial, currículum y cliente): preguntas contestadas («sí a todo») y fase hecha en la rama
  `p19-comercial`. Falta probarla a mano (bloque 13 de la hoja; pasos en `docs/pruebas/comercial_cliente.md`) y el
  ejemplo real del currículum.

- 24/11/2026 · P18 (tareas, equipo y producción): preguntas contestadas («sí a todo») y fase hecha en la rama
  `p18-tareas`. Falta probarla a mano (bloque 12 de la hoja; pasos en `docs/pruebas/tareas_equipo.md`).

- 24/11/2026 · Prueba real de la entrada para Claude con la demo, en Claude Code y en un chat normal
  (`docs/pruebas/entrada_claude.md`).
