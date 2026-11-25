# P25 · Parejas y familias, vínculos entre entidades y proyectos

**Objetivo:** que CerenGEST sirva también para organizarse en pareja o en familia (cuentas comunes, presupuesto y
proyectos como viajes, reformas o inversiones), y que una persona pueda estar ligada a varias entidades, cada una
con su porcentaje, sin apuntar nada dos veces.

**Origen:** observaciones de David del 25/11/2026 (`docs/plan/observaciones_david_2026-11.md`, apartados 3 y 4).
**Alcance recortado por David el 25/11/2026** en la ronda de definición: fuera las sociedades civiles y las herencias
(con ellas, toda la clase «sin actividad, con rentas que se reparten» y el 184 sin actividad), y «matrimonio» pasa a
ser «pareja».

**Depende de:** P24 (clase al crear, módulos por entidad, bancos como módulo propio y movimientos que pasan a otra
entidad) y P15 (vínculo, imputación y economía personal).
**Desbloquea:** la UTE, si llega a hacer falta.

Leer antes: `docs/decisiones.md` en «P15», «P24» y «Respuestas de la asesoría»; `cerengest/persona.py`,
`cerengest/imputaciones.py`, `cerengest/movimientos_entre.py`, `cerengest/modulos.py`, `cerengest/economia.py`,
`cerengest/economia_fiscal.py`, `cerengest/renta.py`, `cerengest/modelos/modelo_130.py` y el esquema de
`vinculos_entidad`, `imputaciones` y `movimientos_entre`.

## Estado de partida (25/11/2026, esquema M82, tras P24)

- **Tipos de entidad:** comunidad de bienes y persona física (`entidad.TIPOS_ENTIDAD`). Toda comunidad se trata
  como con actividad: IVA, 184 con actividad, datos del 130 de cada socio.
- **Clase al crear (P24, `modulos.CLASES`):** estudio, persona con actividad propia y solo economía personal. Solo
  decide los módulos de partida. Una persona sin actividad ya existe: es la de «solo economía personal» (sin el
  módulo de impuestos no hay 130).
- **Vínculo (P15):** entre una persona y una comunidad (`vinculos_entidad`, papeles «comunidad» y «socio»). La
  clave del archivo cifrado sale del código acordado y de los dos NIF. La tabla admite varias filas; el cálculo
  (`imputaciones.del_periodo`) suma todas las imputaciones traídas como rendimiento de actividad, y las lleva al 130.
- **Movimientos entre entidades (P24, `movimientos_entre`):** en la entidad de la persona todos van a una sola
  cuenta, la 5521 «Cuenta con la comunidad», sea cual sea el vínculo.
- **Economía personal (P15):** categorías, gastos compartidos, presupuesto y panel anual, solo en la entidad de una
  persona.
- **Expedientes:** pensados para encargos de arquitectura (código E26_…, tipos de encargo, honorarios). Los leen unos
  140 archivos del programa.

## Reglas de esta fase (no se discuten)

1. La contabilidad por dentro es la misma en todas las entidades; lo que cambia es qué pantallas salen y qué
   obligaciones fiscales se preparan.
2. Cada cuenta de banco vive en una sola entidad. Lo que pasa de una entidad a otra es una aportación o una deuda
   entre ellas, nunca un gasto contado dos veces.
3. Lo que viaja por un vínculo llega como propuesta y alguien lo confirma al otro lado.
4. El programa no recomienda inversiones ni da consejo fiscal: apunta, calcula lo que dice la norma y avisa de lo
   que hay que preguntar.
5. Nada de lo que hoy hace CEREN cambia.

## Ronda de definición (respuestas de David del 25/11/2026: «quita sociedades civiles y herencias, matrimonio
cámbialo a pareja»; después, «Sí a todo»)

1. **Clases:** con actividad (CEREN, o una persona con actividad) y solo para organizarse (pareja, familia o grupo,
   sin NIF). La persona física puede ser con o sin actividad (sin actividad, sin 130). Sin sociedades civiles ni
   herencias.
2. **Proyectos:** módulo propio con su tabla, no los expedientes por dentro. Usa la agenda, las tareas y la carpeta
   de documentos de siempre. **Sí.**
3. **Reforma:** con sus propias partidas de presupuesto, no con los presupuestos de honorarios del estudio. Si la hace
   CEREN, su expediente sigue en CEREN. **Sí.**
4. **Inversiones:** se apuntan aportaciones, retiradas, valor y rendimientos. La ganancia o pérdida al vender la
   escribe la persona con el dato del banco; el programa no la calcula. **Sí.**
5. **Reparto en una pareja o familia:** por porcentajes fijos de cada miembro, cambiables por proyecto. **Sí.**
6. **Intereses y dividendos de las cuentas comunes:** van al resumen para la renta de cada miembro según su
   porcentaje, a confirmar con la asesoría. **Sí.**
7. **Motivo de un vínculo:** empresa, pareja, familia u otro. **Sí.**

## Tareas

1. **Pareja o familia al crear.** Forma nueva «pareja, familia o grupo» (sin NIF) y su clase de módulos de partida.
   CEREN y las entidades de antes no cambian.
2. **Vínculos generales.** Una persona se vincula con varias entidades (comunidad o grupo), cada una con su motivo.
   La migración amplía `vinculos_entidad` sin rehacerla: los vínculos de P15 siguen valiendo y sus archivos se siguen
   abriendo. Un grupo sin NIF tiene un identificador propio que hace las veces de NIF en la clave del vínculo.
3. **De qué tipo es lo que viaja.** Cada imputación dice si es rendimiento de actividad o de capital mobiliario. Las
   de P15 se leen como actividad. El 130 solo suma las de actividad.
4. **Pareja o familia.** Miembros y sus porcentajes, bancos, presupuesto, gastos comunes y panel, sin ningún modelo.
   Aportaciones de cada miembro y lo que le corresponde. Los intereses y dividendos de las cuentas comunes se
   reparten y se publican a cada miembro por el vínculo.
5. **Movimientos por vínculo.** Lo de P24 («es de la otra entidad») con cualquier vínculo, con una cuenta por
   vínculo en la entidad de la persona. Prueba de que un movimiento no se cuenta en dos entidades.
6. **Resumen para la renta** de la persona: suma lo de todos sus vínculos, separado por origen.
7. **Proyectos.** Módulo «Proyectos»: código propio, tipos (viaje, reforma, inversión, otro), presupuesto por
   partidas, gastado frente a previsto, documentos, agenda, tareas y quién paga qué.
8. **Inversiones.** Registro de cada inversión: aportaciones, retiradas, valor a una fecha y rendimientos; lo que
   pide la renta (dividendos, intereses, ganancias y pérdidas escritas por la persona), para su resumen.
9. **Demo, ayuda y pruebas.**
   - Una pareja con un viaje y una reforma, y una persona ligada a CEREN y a la pareja.
   - Pruebas de: reparto al céntimo, la renta de una persona con dos vínculos, un movimiento que no se cuenta dos
     veces y un proyecto con su presupuesto.
   - Bloque nuevo en `docs/pruebas/pruebas.json`.

## Criterios de aceptación

- Una persona ligada a CEREN y a una pareja ve en su resumen para la renta lo atribuido por las dos, cada cosa con
  su origen, y lo coteja con el cálculo hecho a mano.
- Una pareja sin NIF lleva un viaje como proyecto con presupuesto y gastos, sin que salga ningún modelo de
  impuestos.
- Ningún movimiento queda contado en dos entidades.
- CEREN no cambia: la suite de antes pasa sin tocar sus pruebas.
- Suite completa en verde; pantallas nuevas en `test_todas_las_pantallas`.

## Para la asesoría

- Cómo se reparten en la renta los intereses y dividendos de una cuenta común de una pareja (casada o no) y si hace
  falta algo más.

## Fuera de alcance

- Sociedades (civiles o limitadas) y herencias: decisión de David del 25/11/2026. Con ellas sale el 184 sin
  actividad. Serían una fase propia si llegan a hacer falta.
- Consejo de inversión, calcular la renta y la ganancia o pérdida de una venta.

## Hecho (25/11/2026, rama `p25-vinculos`, M83–M85)

Detalle en `docs/decisiones.md` («P25»). Pruebas a mano en `docs/pruebas/parejas_y_proyectos.md`.

**Decidido al hacerlo (se cambia fácil):**
- La pareja o familia lleva de partida economía, bancos, agenda, paneles, proyectos y configuración; las listas de
  partida de P24 (persona con actividad, solo economía) no cambian: en la persona, «Proyectos» se activa en Módulos.
  Las entidades de persona que ya existían lo tienen activo (sin fila, activo).
- «Proyectos» pide la economía personal (lo gastado son gastos de casa) y va dentro de su área del menú.
- Un miembro puede pagar un gasto o cobrar un ingreso de lo común de su bolsillo; en un grupo, lo que se lleva un
  miembro va siempre a su cuenta corriente (no hay beneficio que repartir).
- Lo de una pareja o familia para la renta se publica una vez al año (año completo) y su archivo lleva el
  identificador del grupo en el nombre.
- Las inversiones van en la cuenta 250 (una sola), con la inversión en los datos de cada operación; su valor se anota
  a mano y no mueve la contabilidad.
- El resumen para la renta sale también en Economía personal, para la persona sin el módulo de impuestos.
- En la comunidad nada cambia: sus vínculos siguen en Modelos de impuestos (P15).

**Pendiente de confirmar (valor puesto):**
- Con la asesoría: que los intereses, dividendos y ganancias de las cuentas e inversiones comunes de una pareja (casada
  en gananciales o no) se repartan por el porcentaje de cada miembro.
- Con la asesoría: los límites de lo aportado a planes de pensiones (el resumen solo avisa).
- Con David: si «Proyectos» debe venir de partida también en la persona.

## Ideas para después

- Las «Tareas del año» (series de la AEAT, límites…) salen también en una pareja o familia, que no tiene modelos
  (pasaba ya en la entidad de solo economía, P24).
- Los nombres de la bolsa «Lo común» en el «así queda» de una operación usan las palabras de lo personal («entra de
  lo personal»).
- **UTE** (observaciones, apartado 4). Entidad con actividad, NIF propio (letra U), IVA propio e Impuesto sobre
  Sociedades con imputación a sus miembros. Los miembros serían David y Miguel como personas físicas, porque una
  comunidad de bienes no puede contratar con la Administración. Solo cuando haya una UTE en marcha o en perspectiva.
