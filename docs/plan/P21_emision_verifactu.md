# P21 · Emitir facturas desde CerenGEST con VERI*FACTU (prototipo)

**Objetivo:** averiguar, con el menor código posible y sin cambiar nada de lo que hoy hace el programa, si CerenGEST
puede ser el sistema que expide las facturas del estudio cumpliendo el reglamento VERI*FACTU, y cuánto costaría
hacerlo de verdad. La fase termina con un **informe para que David decida**, no con facturas emitidas.

**Por qué existe (23/11/2026):** David preguntó cómo de difícil sería emitir directamente desde CerenGEST. Hoy las
facturas se expiden a mano en la aplicación gratuita de la AEAT y CerenGEST solo prepara los datos (extensión de
Chrome) y las apunta después. Eso obliga a teclear dos veces y tiene límites comprobados ese día en la ayuda de la
aplicación: un solo destinatario por factura, fecha de expedición puesta por la aplicación, descarga solo en PDF
(sin Facturae). Si CerenGEST expidiera, el Facturae de P14 saldría como original y no como cambio de formato.

**Qué NO cambia con esta fase:** la regla «CerenGEST no emite facturas» sigue en pie hasta que David decida, con el
informe delante. El prototipo no se conecta a las pantallas, no emite ninguna factura real y nunca usa el entorno
real de la AEAT. La lista `PROHIBIDOS` de `extension_chrome/rellenar.js` no se toca.

**Depende de:** P10 (facturas emitidas) y P14 (generador de Facturae, que se aprovecharía). **Desbloquea:** la
decisión sobre una posible fase de emisión (tres o cuatro fases más, según lo que salga aquí).
**Migración de esquema:** ninguna. **Estado:** hecha el 23/11/2026 (rama `p21-verifactu`); requisitos en
`docs/verifactu/requisitos.md`, informe en `docs/verifactu/informe.md` y lo hecho en `docs/decisiones.md`.

Leer antes: `docs/consultas/respuesta_aeat.md` (puntos 1, 4, 5 y 6), `docs/consultas/respuesta_asesoria.md`
(puntos 25 a 30 y «Revisión de las fuentes»), `docs/plan/P14_facturae.md`, `cerengest/facturae.py` (o como se
llame el generador de P14), `cerengest/aeat_extension.py` y `cerengest/facturas.py`.

Documentación oficial de partida (comprobar que sigue vigente; no fiarse de la memoria):

- Real Decreto 1007/2023 (reglamento de los sistemas informáticos de facturación) y Orden HAC/1177/2024
  (especificaciones técnicas; BOE-A-2024-22138).
- Sede de la AEAT, «Sistemas informáticos de facturación y VERI*FACTU»: preguntas frecuentes (certificación y
  declaración responsable, trazabilidad, huella, firma, varios sistemas) e información técnica para
  desarrolladores (descripción del servicio web, esquemas, preguntas frecuentes de desarrolladores, entorno de
  pruebas).

## Lo que hay que averiguar (son las incógnitas, no supuestos)

1. **Qué exige el modo VERI*FACTU a un programa propio** y qué no: declaración responsable de quien lo desarrolla,
   si hace falta firmar los registros o llevar registro de eventos en este modo, conservación, qué responde el
   desarrollador y con qué sanciones. Con la cita de cada cosa.
2. **Desde cuándo obliga** a una comunidad de bienes en atribución de rentas (el aplazamiento de diciembre de 2025
   dejó dos fechas en 2027: comprobar cuál es la de CEREN).
3. **El certificado:** con qué certificado se identifica el envío de una entidad sin personalidad jurídica (el de
   representante de la comunidad, o el de un socio con apoderamiento) y cómo usarlo desde Python en Windows sin que
   la clave privada ni su contraseña pasen por archivos del programa.
4. **Dos equipos que trabajan sin conexión:** cómo encaja el encadenamiento de registros y la numeración
   correlativa con dos equipos de socios que sincronizan después (¿una instalación y una serie por equipo?).
5. **Convivencia con la aplicación gratuita:** si se pueden usar los dos sistemas a la vez con series distintas,
   para tener la gratuita como reserva el día que el programa falle.
6. **Qué pasa cuando algo va mal:** factura rechazada, aceptada con errores, envío sin conexión, anulación,
   rectificativa.

## Tareas

1. **Requisitos, con sus fuentes** (sin código). Un documento `docs/verifactu/requisitos.md` que conteste las seis
   incógnitas de arriba hasta donde llegue la documentación oficial, diciendo en cada punto qué está comprobado y
   dónde, y qué queda sin saber.
2. **Registro de alta de una factura de ejemplo.** Generar el XML del registro de facturación de alta para una
   factura inventada (datos de prueba, nunca de un cliente real) y validarlo contra los esquemas oficiales, que se
   guardan en el repositorio con su fecha y su origen. Los importes, en céntimos enteros, como en todo el programa.
3. **Huella y encadenamiento.** Calcular la huella como dice la especificación y comprobarla con los ejemplos
   oficiales, si los hay. Encadenar tres registros seguidos (dos altas y una anulación).
4. **QR y leyenda.** Generar el código QR y el texto que debe llevar la factura, sin librerías nuevas si se puede
   (si hace falta una, proponerla antes). Comprobar el contenido contra la especificación.
5. **Envío al entorno de pruebas de la AEAT.** Solo con David delante y solo al entorno de pruebas. David elige el
   certificado y escribe él lo que haya que escribir; la sesión no maneja contraseñas ni claves. Anotar la
   respuesta tal cual: aceptado, aceptado con errores o rechazado, y por qué.
6. **Informe de decisión** (`docs/verifactu/informe.md`): qué ha funcionado y qué no, las respuestas a las seis
   incógnitas, qué fases harían falta para emitir de verdad (con sus tareas en una línea cada una), qué habría que
   cambiar en lo que ya existe (proformas, facturas emitidas, extensión, sincronización, copias), los riesgos y una
   recomendación. David decide con eso.

El prototipo vive aparte (`cerengest/verifactu/`, con sus pruebas) y ninguna pantalla lo llama. No añade rutas,
tablas ni permisos.

## Valores por defecto mientras David no diga otra cosa

- Datos de la factura de ejemplo: inventados, con un NIF de pruebas.
- Si el envío con certificado no se puede hacer en la sesión (certificado no disponible, entorno caído), la fase se
  cierra igual con las tareas 1 a 4 y el informe dice exactamente qué falta por probar y cómo.
- Librerías: las que ya tiene el programa. Una nueva solo con el visto bueno de David.

## Criterios de aceptación

- El XML de ejemplo valida contra el esquema oficial y la huella coincide con la de los ejemplos oficiales (o el
  informe explica por qué no se ha podido contrastar).
- Hay constancia de la respuesta del entorno de pruebas a un registro, o la explicación de por qué no se envió.
- El informe permite decidir sin leer el código: sí, no, o sí con condiciones, y cuánto cuesta.
- Nada del programa instalado cambia: la suite completa sigue en verde y ninguna pantalla enseña nada nuevo.

## Fuera de alcance

Emitir facturas reales, usar el entorno real de la AEAT, cambiar las pantallas de proformas o de facturas
emitidas, tocar la extensión, generar el PDF definitivo de la factura, la declaración responsable definitiva.

## Ideas para después

- `tests/test_facturae.py::test_pantalla_del_facturae` (de P14) falla a veces: genera dos veces el PDF de prueba y
  Pillow le pone la fecha de creación con segundos; si cambia el segundo entre las dos, no coinciden.
