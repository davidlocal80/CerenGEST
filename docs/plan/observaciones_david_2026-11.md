# Observaciones de David para las próximas fases (25/11/2026)

Lo que David ha ido viendo al probar el programa y las dudas que ha planteado, con lo que se propuso y lo que decidió.
Cuando acabe de mandar observaciones, esto se convierte en fases del plan. **Nada de esto está hecho.**

## 1. Instalación, entidades y entrada

**Lo que ve hoy:**
- Lo primero que aparece es el nombre de las personas dadas de alta: «¿Quién eres?» es un desplegable con todos los
  usuarios.
- Al crear una entidad se da de alta solo un primer socio, sin contraseña y con el nombre del usuario de Windows.
- El programa abre solo la última entidad usada (CEREN).
- La pantalla de entidades enseña todas las bases de la carpeta de datos, también las que el equipo no puede abrir.
  En el PC de David sale todo lo de prueba porque el programa instalado sigue usando `C:\CerenGEST1\datos`.
- No se puede borrar una entidad, ni siquiera una de prueba.
- Unirse como socio pide la clave de recuperación, que es la clave maestra de la entidad.

**Lo que pide David y se propuso:**
- Recorrido lineal. La primera vez, solo «Crear una entidad» y «Unirme a una entidad». La demo, como un enlace
  pequeño aparte.
- **Crear:** nombre, tipo y código de la entidad, más nombre, usuario y contraseña del administrador. La clave de
  recuperación se enseña y no se sigue hasta confirmar que está impresa. Casilla «Es de prueba».
- **Dar de alta a alguien:** el administrador pone su nombre, usuario y perfil, y el programa genera un código de
  invitación.
- **Unirse:** carpeta compartida de Dropbox, código de la entidad, usuario y código de invitación. El equipo enseña
  un código de 8 cifras que el administrador aprueba. Al entrar la primera vez, cada uno elige su contraseña: el
  administrador no la conoce.
- **Entrar las veces siguientes:** la última entidad, con usuario y contraseña escritos (sin lista de nombres), y
  «Entrar en otra entidad» con solo las que ese equipo tiene.
- **Que el socio no necesite la clave de recuperación:** la invitación le lleva la llave de la entidad cifrada con
  un código de un solo uso, ampliando lo que ya se hace con los colaboradores (P6, parte B). La clave de
  recuperación queda en papel para cuando se pierden todos los equipos. Es la parte más delicada: toca claves y
  sincronización, y hay que probarla con dos equipos reales.
- **Contraseña olvidada del administrador:** con la clave de recuperación se pone una nueva. En CEREN, los dos
  socios administradores.
- **Hablar de «administrador», no de «creador»:** los permisos van con el papel.
- **Eliminar:**
  - **quitarla de este equipo:** cualquiera; borra la copia local y sus claves de Windows y pregunta si deja una
    copia final;
  - **eliminarla para todos:** solo un administrador; borra también la carpeta de Dropbox, y los demás equipos lo
    ven al sincronizar;
  - **una entidad real** exige antes una exportación completa (cifrada y en Excel), porque libros y facturas se
    conservan al menos 4 años, y con P23 hay facturas expedidas; **una «de prueba»** se borra sin más.
- **Entidades que ya existen:** quien no tenga contraseña tendrá que ponerse una al entrar.

## 2. Módulos por entidad y bancos

**Lo que ve David:** una entidad personal enseña todo el menú del estudio. Hoy solo existen los permisos por perfil
de usuario; no hay una capa que diga qué módulos tiene cada entidad.

**Propuesta:** el tipo propone, la persona ajusta.
- Al crear, una lista «¿Qué vas a usar?» ya marcada según el tipo:
  - **estudio (comunidad de bienes):** todo, como CEREN;
  - **persona con actividad propia:** economía, bancos, contabilidad, impuestos, facturas recibidas y, si se marca,
    expedientes y facturación;
  - **solo economía personal:** economía, bancos y facturas recibidas.
- Se cambia después en Configuración. Las dependencias se respetan: facturación e impuestos piden contabilidad, y
  horas pide expedientes. Quitar un módulo lo esconde, no borra sus datos.
- Dos capas: lo que existe en la entidad, y dentro de ello lo que ve cada usuario según su perfil.

**Bancos sin el módulo de contabilidad:**
- «Bancos» pasa a ser un módulo propio. En una entidad solo personal se ofrece con palabras de casa (gasto de una
  categoría, ingreso, traspaso entre mis cuentas), sin asientos ni cuentas. Por dentro sigue siendo contabilidad.
- **Extractos con movimientos de dos entidades:** el extracto se importa solo en la entidad dueña de la cuenta. El
  movimiento que es de la otra se marca «es de CEREN» (o «es mío»):
  - en la entidad propia queda como deuda entre las dos;
  - a la otra entidad le llega como propuesta por el vínculo cifrado de P15, y allí alguien la confirma.

  Nunca se importa el mismo extracto en las dos entidades.

## 3. Clases de entidad, vínculos generales y proyectos

**Lo que plantea David:**
- Una persona puede estar ligada a varias comunidades o sociedades civiles: por empresa, por herencia o por
  matrimonio.
- Una comunidad puede no tener actividad (un matrimonio) y querer presupuesto, paneles y bancos para organizar
  viajes, inversiones o reformas.

**Propuesta:**
- **Tres clases de entidad**, con la misma contabilidad por dentro:
  1. **con actividad económica:** CEREN, o una persona con actividad propia; todo;
  2. **sin actividad, con rentas que se reparten:** herencia con un piso alquilado, local entre hermanos; reparto
     entre comuneros, 184 sin actividad, y nada de 130 ni de IVA si es alquiler de vivienda;
  3. **solo para organizarse:** matrimonio, familia, grupo; sin obligaciones fiscales. Los gananciales no son
     comunidad de bienes a efectos fiscales.
- **Sociedad civil:** preguntar al crearla si su objeto es mercantil (paga Impuesto sobre Sociedades desde 2016) o
  profesional (como CEREN).
- **Proyectos** en vez de expedientes para viajes, reformas e inversiones:
  - el motor del expediente con otro nombre: presupuesto, gastado frente a previsto, documentos, agenda, tareas y
    quién paga qué;
  - las inversiones se apuntan; el programa no recomienda nada.
- **Vínculos generales:**
  - una persona participa en varias entidades, cada una con su porcentaje y su motivo;
  - por cada vínculo viaja lo que toque: la imputación para el 130 y la renta, el reparto de rentas, los movimientos
    «es de la otra entidad» y las aportaciones;
  - el resumen para la renta suma todos los vínculos;
  - hoy la tabla ya admite varias comunidades por persona, pero la pantalla y el cálculo piensan en una.
- **Cuidado con contar dos veces:** las cuentas comunes viven solo en la entidad común, y lo que pasa de una a otra
  es una aportación.

## 4. UTE (idea para después de la fase 3)

- CEREN, como comunidad de bienes, no puede contratar con la Administración ni entrar en una UTE para una licitación:
  no tiene personalidad jurídica (artículo 65 de la Ley de Contratos del Sector Público; Junta Consultiva del Estado,
  informe 12/2003, y juntas autonómicas). Sí pueden David y Miguel como personas físicas.
- **Una UTE:**
  - tiene NIF propio (letra U), IVA propio (303 y 390) e Impuesto sobre Sociedades con imputación a sus miembros;
  - lleva libros propios;
  - sus miembros responden solidariamente.
- **En CerenGEST** sería otra entidad con actividad:
  - por el vínculo general manda a cada socio su parte del resultado, a su entidad personal y no a CEREN;
  - el trabajo sigue en CEREN, que factura a la UTE;
  - el programa no hace el Impuesto sobre Sociedades.
- No construirlo hasta que haya una UTE en marcha o en perspectiva.
- **Duda para la asesoría:** a nombre de quién están los encargos que se facturan a administraciones, si CEREN no
  puede contratar con ellas.

## 5. Ausencias y vacaciones en un solo sitio

- **Hoy están en dos sitios:**
  - Configuración → Personas del estudio (P3): lista, formulario y días de vacaciones;
  - Gestión → Ausencias y vacaciones (P18): visto bueno, las del año y saldo.

  Personal solo remite con un texto.
- **Propuesta:** todo en Gestión → Ausencias y vacaciones, que es la única que pueden usar los empleados:
  - apuntar o pedir: cada uno las suyas, y los socios las de cualquiera;
  - visto bueno: socios;
  - días de vacaciones de cada persona: los cambia un socio.

  En Personas del estudio, solo el enlace «Ausencias de esta persona». En la ficha de Personal, el saldo para leer.

## 6. Nóminas: cantidades, no importes

- **Hoy** los datos del mes piden en euros las horas extra, las de fuerza mayor, el kilometraje y las dietas. Las
  tablas del convenio solo tienen, por nivel, salario, pluses y paga extra.
- **Lo que pide David:** poner horas, kilómetros y días, y que el programa calcule el importe con el convenio.
- **Horas extraordinarias:**
  - el socio pone las horas, normales y de fuerza mayor por separado;
  - el precio es el del convenio; si no fija ninguno, la hora ordinaria (salario anual pactado entre jornada anual)
    más el recargo del convenio, y nunca menos que la hora ordinaria;
  - casilla «compensadas con descanso»: no se pagan, pero se anotan;
  - aviso del tope de 80 horas al año (sin contar fuerza mayor ni compensadas);
  - propuesta desde el registro de jornada: lo que pase de la jornada pactada.
- **Kilometraje:** km × €/km del convenio o del estudio. Se separa sola la parte exenta (hasta 0,26 €/km) de la que
  tributa y cotiza.
- **Dietas:** días con o sin dormir fuera, en España o en el extranjero, × importe del convenio. El exceso sobre los
  límites exentos tributa y cotiza. Añadir los límites del extranjero al archivo de límites del año.
- **Teletrabajo y otros pluses por día:** días × importe.
- La nómina enseña la cuenta («6 h × 18,40 €»). Cambiar un importe a mano pide el motivo.
- **Hace falta:**
  - añadir a las tablas del convenio, por año, el precio o recargo de la hora extra, los euros por kilómetro y las
    dietas, leídos del boletín provincial y marcados «a revisar»;
  - saber qué convenio aplica (Salamanca o Valladolid).
- **No confundir** con los porcentajes de cotización de las horas extra de los parámetros del año (23,60 % y 4,70 %
  normales, 12 % y 2 % de fuerza mayor, Orden PJC/297/2026): esos dicen cuánto cotiza el importe, no cuánto se paga
  la hora.

## 7. Tablas del convenio, una vez al año

- No hay ninguna fuente oficial con las tablas de los convenios en formato normalizado:
  - REGCON (Ministerio de Trabajo) tiene el texto y las revisiones, pero en PDF;
  - la API de datos abiertos del BOE solo cubre los convenios estatales, y el de CEREN es provincial.
- **Propuesta:** cuando salga la revisión en el boletín provincial, David deja el PDF en una carpeta del proyecto.
  Una sesión de Claude lo pasa a las tablas (salario, pluses, paga extra, jornada anual, hora extra, kilometraje y
  dietas) con la página de la que sale cada dato y marcado «a revisar». David lo coteja y lo marca vigente.
- Se añade como una tarea más de «Tareas del año».

## 8. Calculadora: precio por unidad que no tiene sentido

- En la configuración de precios de la calculadora salen «CEE_PISO: € por unidad» y «CEE_UNIFAM: € por unidad»
  (captura de David del 25/11/2026). Sobran.
- **Por qué salen:** el precio cerrado de un tipo es fijo más importe por unidad × unidades
  (`calculadora_inicial.PRECIOS`). Los dos certificados energéticos de una vivienda no tienen unidades, pero la
  pantalla enseña igual la casilla del importe por unidad, con el código del tipo en vez de un nombre.
- **Lo que dice David:** es el mismo precio que «Certificado energético de vivienda en bloque» y «de vivienda
  unifamiliar», que ya tienen el suyo; tiene que haber uno u otro, no los dos.
- **Arreglo:** cada tipo enseña un solo precio. La casilla «por unidad» desaparece en los tipos sin unidades, y en
  los que sí las tienen se rotula con lo que son (por ejemplo, «€ por vivienda o local») junto al precio fijo, no
  como un precio aparte con el código del tipo.

## 9. Lector con Claude: «No se encuentra Claude Code»

- Sale al guardar «Claude Code instalado en este equipo» con la ruta vacía (captura de David del 25/11/2026).
  `lector_claude.ejecutable_claude` busca `claude` en el PATH, en `%USERPROFILE%\.local\bin\claude.exe` y en npm.
- En el equipo de David, Claude Code solo existe dentro de la aplicación de escritorio, en una carpeta que lleva la
  versión en el nombre y cambia con cada actualización
  (`%LOCALAPPDATA%\Claude-Data\claude_…\claude-code\<versión>\…\claude.exe`). No sirve como ruta fija.
- **Arreglo propuesto:**
  - el mensaje dice qué hacer: instalar Claude Code aparte con la orden de la documentación oficial, iniciar sesión
    una vez en una terminal, o usar la API;
  - la pantalla dice cuál ha encontrado y con qué ruta;
  - no buscar el de la aplicación de escritorio: cambia de sitio y no está claro que funcione fuera de ella.

## 10. Proteger las claves más que con el almacén de Windows (David lo está pensando)

- **Hoy:** las claves de cada entidad (y la de la entrada para Claude, la de la API y las sesiones recordadas) van en
  el almacén de credenciales de Windows.
  - Lo cifra con la contraseña de Windows del usuario: otro usuario del PC no lo lee y, con el disco cifrado, un
    disco robado tampoco.
  - Punto débil: cualquier programa que se ejecute con la sesión del usuario lo lee sin pedir nada.
- **Opciones para la fase de entrada:**
  1. **Windows Hello con el chip TPM:** la clave de la entidad queda cifrada con una clave que no sale del chip y
     Hello la pide al abrir. Es la mejora real y no cuesta nada. El PC de David tiene TPM 2.0 de Intel (comprobado
     el 25/11/2026 con `tpmtool getdeviceinformation`).
  2. **Sin chip** (Windows 10 o equipos antiguos), Hello solo es una confirmación: la clave sigue en el disco. El
     programa lo detecta, lo dice y ofrece otra opción.
  3. **Contraseña al abrir la entidad:** protege lo guardado, no lo que se teclea mientras se trabaja.
  4. **Llave de seguridad FIDO2 con «hmac-secret»** (25–60 €, dos por persona): sin la llave no se abre. Necesita
     una librería nueva. Un pendrive normal solo vale como archivo con la clave: protege si roban el portátil sin
     él, no si roban el pendrive.
- **Lo que pesa en la decisión:** CEREN tiene ordenadores de respaldo antiguos **sin chip**. Habría que elegir por
  equipo (Hello donde hay chip, otra opción en los antiguos) o una sola para todos (la llave o la contraseña).
- **Independiente de lo que se elija:** cifrado del disco («Cifrado del dispositivo» en Windows 11 Home), contraseña
  de Windows fuerte y bloquear la sesión al levantarse.

## Cómo quedan en el plan (25/11/2026)

- **P24 · Entrada, entidades y módulos** (`P24_entrada_entidades_modulos.md`): apartados 1, 2 y 10.
- **P25 · Clases de entidad, vínculos y proyectos** (`P25_clases_vinculos_proyectos.md`): apartado 3; la UTE
  (apartado 4), en sus ideas para después.
- **P26 · Personal por cantidades y arreglos** (`P26_personal_y_arreglos.md`): apartados 5 a 9.
- Orden de trabajo: P26, P24 y P25.
