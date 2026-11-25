# P26 · Personal por cantidades y arreglos de lo que ha visto David

> **Hecha el 25/11/2026** (rama `p26-personal`, esquema M79). Lo hecho, en `docs/decisiones.md` («P26»); cómo
> probarla, en `docs/pruebas/personal_cantidades.md`.

**Objetivo:** que las nóminas se rellenen con horas, kilómetros y días (y el programa calcule los importes con el
convenio), que las ausencias estén en un solo sitio, que las tablas del convenio se actualicen cada año sin teclearlas,
y arreglar dos cosas pequeñas que David ha visto al probar.

**Origen:** observaciones de David del 25/11/2026 (`docs/plan/observaciones_david_2026-11.md`, apartados 5 a 9).

**Depende de:** P13 y P13B (personal y nóminas), P18 (ausencias con visto bueno), P3 (calculadora) y el repaso de
noviembre (nóminas con el salario del convenio).
**Desbloquea:** nada. No toca lo mismo que P24 y P25.

Leer antes: `docs/decisiones.md` en «P3», «P13», «P13B», «P18» y «Repaso del código»; `cerengest/nominas_calculo.py`
(`EXTRAS`), `cerengest/nominas_tablas.py`, `cerengest/referencias/nominas_tablas.json`, `cerengest/personal.py`,
`cerengest/ausencias.py`, `cerengest/personas.py`, `cerengest/web/ausencias_web.py`, `cerengest/web/personas_web.py`,
`cerengest/jornada.py` (registro de jornada), `cerengest/limites.py` y `cerengest/referencias/limites_2026.json`,
`cerengest/tareas_anuales.py`, `cerengest/calculadora.py`, `cerengest/calculadora_inicial.py` y
`cerengest/lector_claude.py`.

## Estado de partida (25/11/2026)

- **Datos del mes de la nómina:** horas extra, horas extra por fuerza mayor, dietas, kilometraje, teletrabajo y otros
  se escriben en euros (`nominas_calculo.EXTRAS`).
- **Tablas del convenio:** por nivel y año, salario, pluses (anual, mensual, por día) y paga extra; por convenio,
  pagas, jornada anual, horas semanales y plus de convenio. No tienen precio de la hora extra, ni de kilómetro, ni de
  dietas.
- **Parámetros del año** (no del convenio): los porcentajes de cotización de las horas extra (23,60 % y 4,70 %
  normales; 12 % y 2 % de fuerza mayor; Orden PJC/297/2026). Son cuánto cotiza el importe, no cuánto se paga la hora.
- **Ausencias en dos sitios:**
  - Configuración → Personas del estudio (P3): lista, formulario para apuntar y días de vacaciones;
  - Gestión → Ausencias y vacaciones (P18): visto bueno, las del año y saldo.
- **Calculadora:** en sus precios salen «CEE_PISO: € por unidad» y «CEE_UNIFAM: € por unidad» junto a los precios de
  los dos certificados energéticos. Son el importe por unidad del precio cerrado (`calculadora_inicial.PRECIOS`) en
  tipos que no tienen unidades.
- **Lector con Claude:** «No se encuentra Claude Code» sin decir qué hacer. En el equipo de David, Claude Code solo
  está dentro de la aplicación de escritorio, en una carpeta que cambia con cada versión.

## Reglas de esta fase (no se discuten)

1. La nómina enseña siempre la cuenta de cada importe calculado («6 h × 18,40 €»). Cambiar un importe a mano pide el
   motivo y queda anotado.
2. Ningún precio del convenio se da por bueno sin su fuente: cada dato nuevo de las tablas lleva el boletín y la
   página, y nace «a revisar».
3. Sigue pendiente saber qué convenio aplica (Salamanca o Valladolid): todo funciona con cualquiera de las tablas.
4. Ninguna ausencia ni ningún dato de nómina se pierde al reordenar las pantallas.
5. Importes en céntimos y con `Decimal`.

## Ronda de definición con David (antes de empezar)

1. **Horas extra sin precio en el convenio:** hora ordinaria (salario anual pactado ÷ jornada anual) más el recargo
   del convenio, nunca menos que la hora ordinaria. (Propuesta: sí.)
2. **Horas extra compensadas con descanso:** casilla aparte; no se pagan y no cuentan para el tope de 80 horas.
   (Propuesta: sí.)
3. **Propuesta de horas extra desde el registro de jornada** (lo que pase de la jornada pactada en el mes), que el
   socio confirma. (Propuesta: sí.)
4. **Precio del kilómetro:** el del convenio; si no lo fija, uno del estudio en Datos del estudio. (Propuesta: sí.)
5. **Ausencias:** todo en Gestión → Ausencias y vacaciones; en Personas del estudio, solo el enlace; en la ficha de
   Personal, el saldo para leer. (Propuesta: sí.)
6. **Tablas del convenio cada año:** David deja el PDF del boletín provincial en una carpeta y una sesión de Claude lo
   pasa a las tablas, «a revisar», para que él lo coteje. (Propuesta: sí, como tarea de «Tareas del año».)

**Respuesta de David (25/11/2026): «Sí a todo, empieza»**, a las seis de arriba y a dos más que salieron al leer el
código:

7. **Dietas:** en la nómina solo la comida (días × importe del convenio: media o completa, España o extranjero); el
   hotel se paga con su factura, fuera de la nómina.
8. **Días de teletrabajo:** los propone CerenGEST con los apuntados como teletrabajo en las ausencias del mes.

Y en la 3, la propuesta es por mes (horas fichadas menos las horas semanales ÷ 5 por día laborable, sin festivos ni
ausencias); en la 5, la agenda (vista de día) conserva su formulario rápido; en la 6, la carpeta es
`C:\CerenGEST1\convenios` y los pasos están en `convenios/LEEME.md`.

**Lo que cambió el plan al leer el código:** el precio de la hora extra puede ir por nivel (construcción), así que va
en una tabla propia por convenio y año (`convenio_precios`, M79) y no en la del convenio; la construcción no tiene
jornada anual en las tablas (sin ella, la nómina la pide); las nóminas ya apuntadas guardan las horas extra en euros
(no se tocan; para el tope se avisa); las ausencias se apuntaban en tres sitios, no dos (también la agenda).

## Tareas (alcance por defecto)

1. **Tablas del convenio con precios.**
   - Por convenio y año: precio o recargo de la hora extra (normal y de fuerza mayor), euros por kilómetro, dietas
     (con y sin dormir fuera, España y extranjero) e importe del teletrabajo por día, si los fija.
   - Cada dato con estado y fuente, como el resto de la tabla.
   - Pantalla «Tablas de nóminas» con esos campos.
2. **Datos del mes por cantidades.**
   - Horas extra y de fuerza mayor en horas; casilla de compensadas con descanso.
   - Kilómetros, días de dieta (por clase) y días de teletrabajo.
   - El importe sale de las tablas y se enseña la cuenta. «Otros» sigue en euros.
3. **Exento y sujeto.**
   - Kilometraje exento hasta 0,26 €/km; dietas exentas hasta los límites del año.
   - Lo que pasa se separa solo y tributa y cotiza.
   - Los límites del extranjero se añaden a `limites_2026.json` con su fuente.
4. **Horas extra con sus avisos.**
   - Tope de 80 al año (sin fuerza mayor ni compensadas).
   - Propuesta desde el registro de jornada (pregunta 3).
   - La cotización usa los porcentajes de los parámetros del año.
5. **Ausencias en un solo sitio.**
   - Gestión → Ausencias y vacaciones recibe apuntar o pedir (cada uno las suyas; los socios, las de cualquiera) y
     los días de vacaciones de cada persona (los cambia un socio).
   - Personas del estudio deja solo el enlace «Ausencias de esta persona».
   - La ficha de Personal enseña el saldo.
6. **Tablas del convenio cada año.**
   - Tarea nueva en «Tareas del año» con los pasos.
   - Carpeta de entrada para el PDF del boletín.
   - Pasos escritos para que una sesión de Claude lo pase a las tablas con la página de cada dato, «a revisar».
   - Sin conexión a ningún servicio de fuera.
7. **Calculadora: un solo precio por tipo.**
   - Los tipos sin unidades enseñan solo su precio.
   - En los que tienen unidades, la casilla va junto al precio fijo y rotulada con lo que son (por ejemplo, «€ por
     vivienda o local»), nunca con el código del tipo.
8. **Lector con Claude: decir qué hacer.**
   - Si no encuentra Claude Code, el mensaje explica las tres salidas: instalarlo aparte con la orden de la
     documentación oficial e iniciar sesión una vez, escribir la ruta, o usar la API.
   - La pantalla dice cuál ha encontrado y dónde.
   - No se busca el de la aplicación de escritorio.
9. **Ayuda y pruebas.**
   - Ayuda y `docs/pruebas/` al día. Bloque nuevo en `docs/pruebas/pruebas.json`, y los pasos de ausencias del
     bloque de P18 cambian de pantalla.
   - Pruebas de: hora extra con y sin precio en el convenio, compensadas, tope, kilometraje y dietas con parte exenta
     y sujeta al céntimo, propuesta desde el registro de jornada, ausencias apuntadas por un empleado y por un socio,
     y la calculadora con y sin unidades.

## Criterios de aceptación

- Una nómina de la demo con 6 horas extra, 120 km y 2 dietas sale igual que el cálculo hecho a mano con las tablas de
  la demo, cotización incluida.
- Un empleado pide sus vacaciones y un socio las aprueba sin salir de Gestión → Ausencias y vacaciones; en Personas
  del estudio ya no hay formulario de ausencias.
- En la calculadora, los certificados energéticos de vivienda enseñan un solo precio cada uno.
- Suite completa en verde; pantallas cambiadas en `test_todas_las_pantallas`.

## Esquema

Las tablas del convenio están en `cerengest/referencias/nominas_tablas.json` y en la base: los campos nuevos van
donde estén hoy los demás datos de nivel y de convenio, con migración si hace falta (primera libre después de las de
P24 si P24 va antes; si no, M79). Las cantidades del mes van con la nómina.

## Fuera de alcance

Cálculo de atrasos de convenio. Nóminas de varios convenios a la vez para una misma persona. Conexión con servicios
de terceros de tablas salariales.

## Ideas para después

(vacío)
