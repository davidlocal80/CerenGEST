# P25 · Clases de entidad, vínculos entre entidades y proyectos

**Objetivo:** que CerenGEST sirva también a entidades sin actividad económica (una herencia con un piso, un
matrimonio, una familia) para llevar sus cuentas, su presupuesto y sus proyectos (viajes, reformas, inversiones), y
que una persona pueda estar ligada a varias entidades, cada una con su porcentaje, sin apuntar nada dos veces.

**Origen:** observaciones de David del 25/11/2026 (`docs/plan/observaciones_david_2026-11.md`, apartados 3 y 4).

**Depende de:** P24 (lo que se elige al crear una entidad, módulos por entidad, bancos como módulo propio y
movimientos que pasan a otra entidad) y P15 (vínculo, imputación y economía personal).
**Desbloquea:** la UTE, si llega a hacer falta.

Leer antes: `docs/decisiones.md` en «P15», «P24» y «Respuestas de la asesoría»; `cerengest/persona.py`,
`cerengest/imputaciones.py`, `cerengest/economia.py`, `cerengest/economia_fiscal.py`, `cerengest/renta.py`,
`cerengest/modelos/modelo_184.py`, `cerengest/expedientes.py` y el esquema de `vinculos_entidad` e `imputaciones`.

## Estado de partida (25/11/2026)

- **Tipos de entidad:** comunidad de bienes y persona física (`entidad.TIPOS_ENTIDAD`). Toda comunidad se trata
  como con actividad: IVA, 184 con actividad, datos del 130 de cada socio.
- **Vínculo (P15):** entre una persona y una comunidad, para la imputación del 130 y la renta y para traspasar la
  vivienda. La tabla `vinculos_entidad` admite varias filas, pero la pantalla y el cálculo piensan en una sola
  comunidad por persona.
- **Economía personal (P15):** categorías, gastos compartidos al 50 %, presupuesto y panel anual, solo en la entidad
  de una persona.
- **Expedientes:** pensados para encargos de arquitectura (código E26_…, tipos de encargo, honorarios).

## Reglas de esta fase (no se discuten)

1. La contabilidad por dentro es la misma en todas las clases; lo que cambia es qué pantallas salen y qué
   obligaciones fiscales se preparan.
2. Cada cuenta de banco vive en una sola entidad. Lo que pasa de una entidad a otra es una aportación o una deuda
   entre ellas, nunca un gasto contado dos veces.
3. Lo que viaja por un vínculo llega como propuesta y alguien lo confirma al otro lado.
4. El programa no recomienda inversiones ni da consejo fiscal: apunta, calcula lo que dice la norma y avisa de lo
   que hay que preguntar.
5. Nada de lo que hoy hace CEREN cambia.

## Ronda de definición con David (antes de empezar)

1. **Las tres clases**, al crear la entidad:
   - con actividad económica (como CEREN);
   - sin actividad, con rentas que se reparten (herencia con un piso alquilado, local entre hermanos);
   - solo para organizarse (matrimonio, familia, grupo).

   (Propuesta: estas tres.)
2. **Formas:** persona física, comunidad de bienes, sociedad civil y «grupo sin NIF» (matrimonio o familia).
   (Propuesta: estas; la sociedad limitada queda fuera, ver «Fuera de alcance».)
3. **Sociedad civil:** ¿preguntar al crearla si su objeto es mercantil (paga Impuesto sobre Sociedades desde 2016) o
   profesional? (Propuesta: sí; la mercantil queda fuera como la limitada.)
4. **Proyectos:** ¿un módulo propio «Proyectos» con el motor del expediente (presupuesto, gastado frente a previsto,
   documentos, agenda, tareas, quién paga qué), en vez de reutilizar el nombre «expediente»? (Propuesta: sí.)
5. **Inversiones:** ¿solo apuntar aportaciones, valor y rendimientos, con lo que pide la renta? (Propuesta: sí.)
6. **Reparto en un grupo sin NIF:** ¿por porcentajes fijos de cada miembro, cambiables por proyecto?
   (Propuesta: sí.)

## Tareas (alcance por defecto)

1. **Clase y forma de la entidad.**
   - Al crear, clase y forma (preguntas 1 a 3). Proponen los módulos de partida de P24.
   - Las entidades existentes: CEREN, comunidad con actividad; las personas, persona física con o sin actividad
     según sus opciones de P15.
2. **Comunidad sin actividad con rentas.**
   - Ingresos y gastos de cada inmueble.
   - Reparto entre comuneros por su participación.
   - 184 sin actividad (rendimientos del capital inmobiliario atribuidos).
   - Lo atribuido a cada comunero para su renta, enviado por el vínculo.
   - Sin IVA si es alquiler de vivienda; con IVA si es de local, como hoy.
3. **Grupo sin NIF (solo para organizarse).**
   - Miembros y sus porcentajes.
   - Bancos, presupuesto, gastos compartidos y panel.
   - Ninguna obligación fiscal.
   - Aportaciones de cada miembro y lo que le corresponde.
4. **Vínculos generales.**
   - Una persona participa en varias entidades, cada una con su porcentaje y su motivo (empresa, herencia,
     matrimonio, otro).
   - Por cada vínculo viaja lo que toque: imputación del 130 y la renta, reparto de rentas, movimientos «es de la
     otra entidad» (P24) y aportaciones.
   - Se generaliza `vinculos_entidad` sin perder los vínculos de P15 (migración).
5. **Resumen para la renta de la persona:** suma lo de todos sus vínculos, separado por origen.
6. **Proyectos.**
   - Módulo «Proyectos» con el motor del expediente: código propio, tipos (viaje, reforma, inversión, otro),
     presupuesto, gastado frente a previsto, documentos y fotos, agenda, tareas y quién paga qué.
   - En una reforma, opción de usar los presupuestos y la planificación.
7. **Inversiones.**
   - Registro de cada inversión: aportaciones, retiradas, valor a una fecha y rendimientos.
   - Lo que pide la renta (dividendos, intereses, ganancias y pérdidas), para el resumen de la persona.
8. **Demo, ayuda y pruebas.**
   - Una herencia con un piso, un matrimonio con un viaje y una reforma, y una persona ligada a CEREN y a la
     herencia.
   - Pruebas de: reparto al céntimo, 184 sin actividad, la renta de una persona con dos vínculos, un movimiento que
     no se cuenta dos veces y un proyecto con su presupuesto.
   - Bloque nuevo en `docs/pruebas/pruebas.json`.

## Criterios de aceptación

- Una persona ligada a CEREN y a una herencia ve en su resumen para la renta lo atribuido por las dos, cada cosa con
  su origen, y lo coteja con el cálculo hecho a mano.
- Un matrimonio sin NIF lleva un viaje como proyecto con presupuesto y gastos, sin que salga ningún modelo de
  impuestos.
- Ningún movimiento queda contado en dos entidades.
- CEREN no cambia: la suite de antes pasa sin tocar sus pruebas.
- Suite completa en verde; pantallas nuevas en `test_todas_las_pantallas`.

## Para la asesoría

- Cómo declara cada comunero lo atribuido por una herencia con un inmueble alquilado (y quién presenta el 184).
- Si un matrimonio en gananciales con cuentas comunes necesita algo más que lo que ya declara cada uno.

## Fuera de alcance

- Sociedad limitada y sociedad civil mercantil: llevan Impuesto sobre Sociedades, cuentas anuales y Registro
  Mercantil. Se estudió el 24/11/2026: sería una fase propia si llega a hacer falta.
- Consejo de inversión.

## Ideas para después

- **UTE** (observaciones, apartado 4). Entidad con actividad, NIF propio (letra U), IVA propio e Impuesto sobre
  Sociedades con imputación a sus miembros. Los miembros serían David y Miguel como personas físicas, porque una
  comunidad de bienes no puede contratar con la Administración. Solo cuando haya una UTE en marcha o en perspectiva.
