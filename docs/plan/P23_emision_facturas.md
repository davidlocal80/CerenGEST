# P23 · Expedir las facturas desde CerenGEST (sin VERI\*FACTU)

**Objetivo:** que la factura se expida en CerenGEST a partir de la proforma, con su número, su fecha, su documento y
su apunte, sin pasar por la aplicación de la AEAT y sin teclear nada dos veces.

**Origen:** decisión de David del 25/11/2026. El Real Decreto-ley 43/2026 (BOE del 25/11/2026) retrasa la obligación
de VERI\*FACTU a la fecha de la factura electrónica obligatoria (según la prensa, octubre de 2028; ver
`docs/consultas/rdl_43_2026.md`). David quiere expedir desde el programa «al menos 2026 y 2027», **sin obligarse a
cumplir VERI\*FACTU, pero acercándose al estándar en lo posible**.

**Esta fase cambia una regla fija del proyecto.** Hasta hoy «CerenGEST no emite facturas» estaba escrito en
`CLAUDE.md`, en `docs/plan/convenciones.md`, en la ayuda y en los encargos de todas las fases. La tarea 1 lo cambió
en todos esos sitios (25/11/2026).

**Depende de:** P10 (facturas emitidas y cobros), P14 (Facturae) y P21 (prototipo: la huella encadenada ya está
hecha y contrastada con los ejemplos oficiales).
**Desbloquea:** el Facturae como original (hoy es un cambio de formato) y retirar la extensión de Chrome.

Leer antes: `docs/verifactu/informe.md` y `docs/verifactu/requisitos.md` (lo que pide el estándar y lo que se probó),
`docs/decisiones.md` en «Fase 5: facturas emitidas y proformas», «P10», «P14», «P21» y «P22»;
`cerengest/proformas.py`, `cerengest/operaciones/` (el tipo `factura_emitida`), `cerengest/facturae.py`,
`cerengest/verifactu/` (solo la huella y el registro), `cerengest/sync_codigos.py` y `cerengest/copias.py`.

## Estado de partida (25/11/2026, esquema M77, versión 2026.11.3)

- **Proformas** (P26_001…): se hacen en CerenGEST desde el presupuesto y sus hitos, con su documento Word y PDF. No
  tienen validez fiscal.
- **Facturas emitidas:** se expiden fuera y se apuntan a mano con el tipo de operación «Factura emitida» (número,
  fecha, cliente, base, IVA, retención, suplidos). La pantalla avisa de números repetidos o que faltan en la serie.
- **Numeración acordada el 15/11/2026:** F26_001… y rectificativas R26_001…, por año.
- **Extensión de Chrome:** rellena la aplicación de la AEAT con la proforma. Su lista `PROHIBIDOS` impide pulsar lo
  que expide.
- **Facturae (P14):** se genera como cambio de formato de una factura ya expedida en la AEAT, leyendo el QR de su PDF.
- **Prototipo de P21** (`cerengest/verifactu/`): registro de alta y de anulación, huella SHA-256 encadenada, QR y
  envío al entorno de pruebas. No lo usa ninguna pantalla y el instalador lo deja fuera.
- **Códigos repetidos entre equipos** (`sync_codigos.py`): para expedientes, clientes y proformas, la sincronización
  los detecta y una persona renumera uno.

## Reglas de esta fase (no se discuten)

1. **Lo expedido no se toca.** Una factura expedida no se modifica ni se borra, ni desde la pantalla ni desde la
   base: se corrige con una rectificativa. Su número no se vuelve a usar nunca.
2. **Una sola numeración correlativa para todo el estudio**, por serie y año (decisión de David del 25/11/2026: no
   quiere una serie por equipo). F27_001, F27_002… y R27_001… para las rectificativas.
3. **Expedir es un acto de una persona**, en pantalla, con una confirmación que enseña lo que va a salir. Nunca lo
   hace el programa solo, ni una tarea al arrancar, ni Claude: la entrada de P22 sigue pudiendo proponer una
   proforma y nada más.
4. **No se envía nada a la AEAT.** Sin código QR, sin la leyenda «VERI\*FACTU» y sin declaración responsable: un QR
   que apunta a la AEAT daría «factura no encontrada». El envío del prototipo sigue fuera del programa.
5. **Sí se conserva del estándar** lo que protege y deja el camino hecho: la huella encadenada de cada factura (una
   sola cadena para el estudio), la fecha y hora de expedición, y que nada expedido se pueda alterar sin que la
   comprobación lo detecte.
6. **La fecha de expedición es la del día** en que se expide y no puede ser anterior a la de la última factura de
   su serie.
7. La lista `PROHIBIDOS` de `extension_chrome/rellenar.js` no se toca mientras la extensión exista.
8. Importes en céntimos y con `Decimal`. Toda tabla, con su módulo y en `sync_mapa.py`; toda ruta, con su módulo; un
   GET nunca escribe.

## Ronda de definición con David (antes de empezar)

1. **Desde cuándo.** (Propuesta: desde el 1/1/2027, con las series F27\_ y R27\_; hasta entonces, pruebas con la
   demo.) Depende de una cosa que hay que saber: si en 2026 se ha expedido alguna factura en la aplicación de la
   AEAT, eso cuenta como haber optado por VERI\*FACTU hasta el 31 de diciembre.
2. **Quién puede expedir.** (Propuesta: solo los socios.)
3. **Series.** (Propuesta: F y R por año y ninguna más; nada de serie aparte para administraciones.)
4. **Cómo se entrega.** (Propuesta: PDF desde la plantilla Word del estudio, guardado en la carpeta del expediente,
   y un borrador de correo en Outlook con el PDF adjunto; nunca se envía solo.)
5. **Rectificativas.** (Propuesta: por sustitución de partida, y por diferencias cuando se elija.)
6. **Factura expedida por error y no entregada.** (Propuesta: se puede marcar «anulada» con su motivo; conserva el
   número y la huella, y el número no se reutiliza.)
7. **La extensión de Chrome y la aplicación de la AEAT.** (Propuesta: quedan de reserva, sin tocar, hasta que David
   diga de retirarlas.)
8. **Anticipos.** (Propuesta: factura de anticipo al cobrarlo y factura final que lo descuenta. Resuelve de paso el
   pendiente del IVA de los anticipos en el trimestre del cobro.)
9. **Varios destinatarios en una factura.** (Propuesta: no en esta fase.)

### Respuestas de David (25/11/2026)

1. En 2026 no se ha expedido nada en la aplicación de la AEAT. **Un socio fija la serie y el número de la primera
   factura del programa** (puede ser en 2026, detrás de la última apuntada a mano); desde ahí la serie es solo del
   programa. El ajuste no se cambia cuando sale la primera.
2. En la comunidad expiden **solo los socios**; en las demás entidades, quien autorice el titular (permiso «Expedir
   facturas», que exige además el de contabilidad).
3. Series F y R por año, reservadas al programa desde ese número: no se teclean a mano. Sí.
4. PDF desde plantilla Word en `Facturas` del expediente y borrador de correo; nunca se envía. Sí.
5. **Rectificativas de las dos formas** (por diferencias y por sustitución); se elige en cada una. La contabilidad
   apunta siempre la diferencia.
6. Anular solo si no se ha entregado y su trimestre no está presentado. Conserva número y registro.
7. La extensión deja de recibir datos desde la primera factura del programa, con un interruptor para volver. Sí.
8. Proforma cobrada antes: la factura lleva la fecha del cobro; el IVA, en el trimestre de la factura, con aviso. Sí.
9. **Huella: el estándar oficial de la AEAT tal cual, sin inventar nada.** Cada factura guarda su registro de alta en
   el formato oficial (validado con los esquemas) y la huella encadenada de su especificación; del PDF, su SHA-256.
10. Sincronizar antes y después de expedir; si hace más de 3 días que no llega nada de otro equipo, aviso con casilla
    de confirmación, sin bloquear.

Lo que permite la norma (anulación, rectificativas, VERI\*FACTU y «no verificable") está en
`docs/verifactu/opciones.md`.

## Tareas (alcance por defecto)

1. **Cambiar la regla donde está escrita.** `CLAUDE.md`, `docs/plan/convenciones.md`, `cerengest/ayuda.py`, el
   índice del plan y `docs/decisiones.md`: CerenGEST expide facturas desde la fecha acordada, sin VERI\*FACTU; lo que
   sigue prohibido (enviar a la AEAT, expedir sin una persona, Claude).
2. **Tabla de facturas expedidas** (migración M78 y siguientes). Cada factura guarda una foto completa de lo
   expedido, para que no dependa de fichas que luego cambian: serie, número, fecha, datos del emisor y del
   destinatario tal como eran, líneas, bases y cuotas por tipo de IVA, retención, suplidos, totales, la proforma y
   el expediente de los que sale, la factura que rectifica (si lo es), quién la expidió, en qué equipo y cuándo, la
   huella y la huella anterior. **La base impide cambiarla o borrarla** (disparadores), además del programa. Módulo
   de contabilidad; no llega a los equipos con acceso limitado.
3. **Expedir desde la proforma**, en una sola transacción: leer antes lo que haya llegado del otro equipo, tomar el
   número siguiente, calcular la huella, guardar la factura, generar su apunte «Factura emitida» y dejar la proforma
   como facturada. La pantalla de confirmación enseña la última factura expedida, quién la hizo y cuánto hace que no
   llega nada del otro equipo; si hace mucho, lo avisa con claridad.
4. **El documento.** PDF desde una plantilla Word (`factura.docx`, creada en `plantillas_ejemplo.py`) con «Total
   factura» (base más IVA) y «Total a pagar» (con retención y suplidos) por separado. Se guarda en la carpeta del
   expediente y su huella queda anotada: volver a sacarlo da una copia marcada como tal, nunca otro original.
5. **Rectificativas y anulación**, según lo decidido en la ronda. Cada una con su número, su huella y su apunte.
6. **Dos equipos.** Si pese a todo dos facturas salen con el mismo número, la sincronización lo detecta (es también
   una bifurcación de la cadena), lo avisa en Inicio y guía el arreglo: anular la segunda y expedirla de nuevo. **No
   se renumera** una factura expedida, a diferencia de expedientes y proformas.
7. **Copias y restauración.** Restaurar una copia anterior a la última factura expedida devolvería el contador
   atrás. El último número de cada serie se guarda también fuera de la base (en el equipo y en la carpeta de
   sincronización); si la base va por detrás, no se puede expedir hasta sincronizar o hasta que un socio lo resuelva
   viendo qué falta.
8. **Comprobar y sacar.** «Facturas expedidas → Comprobar la cadena» (recalcula todas las huellas y dice dónde se
   rompe) y el libro registro de facturas expedidas en Excel.
9. **Facturae como original:** desde una factura expedida en CerenGEST, sin leer ningún QR. El cambio de formato de
   P14 se queda para las facturas expedidas en la AEAT.
10. **Lo que ya existe sigue valiendo:** las facturas expedidas fuera se siguen apuntando a mano; los avisos de
    números repetidos o que faltan cuentan las dos clases; modelos, cobros, paneles y remesas no notan la diferencia,
    porque leen el mismo apunte.
11. **Demo y pruebas.** La demo gana facturas expedidas, una rectificativa y una anulada. Pruebas de: número
    correlativo, fecha que no retrocede, base que rechaza cambios y borrados, cadena que detecta una alteración,
    número repetido entre dos equipos, restauración de una copia antigua, permisos (solo socios; Claude no) y el
    apunte al céntimo. Bloque nuevo en `docs/pruebas/pruebas.json`.

## Criterios de aceptación

- Desde una proforma de la demo se expide una factura con su PDF y su apunte, y el 303 del trimestre la recoge sin
  apuntar nada a mano.
- Ningún camino (pantalla, ruta escrita a mano, sincronización, consulta directa a la base) cambia o borra una
  factura expedida; la comprobación de la cadena detecta una alteración hecha por fuera.
- Dos equipos que expiden sin conexión el mismo número lo ven al sincronizar, sin perder ninguna de las dos.
- Tras restaurar una copia antigua no se puede expedir con un número ya usado.
- Claude, por su entrada, no puede expedir.
- Suite completa en verde; pantallas nuevas en `test_todas_las_pantallas`.

## Para la asesoría (no bloquea empezar, sí la primera factura real)

- La Ley General Tributaria (artículo 29.2.j, en vigor desde octubre de 2021) ya exige integridad e inalterabilidad
  a los programas de facturación. Confirmar que un programa propio que las garantiza puede usarse hasta la fecha de
  VERI\*FACTU, y qué sanciones se aplican antes de esa fecha (no se ha podido contrastar).
- Si en 2026 se ha usado la aplicación de la AEAT, desde cuándo se puede dejar.
- Cómo conservar las facturas expedidas (el PDF y el registro) y durante cuánto tiempo.

## Fuera de alcance

Enviar registros a la AEAT, el código QR y la declaración responsable (son las fases E2 y parte de E3 y E4 del
informe de P21, para cuando VERI\*FACTU obligue). La factura electrónica obligatoria entre empresarios (Real Decreto
238/2026). Facturas simplificadas y recapitulativas. Varios destinatarios.

## Ideas para después

- Rectificativas que suben importes (hoy solo abonan) y por sustitución con varios tipos de IVA.
- Expedir a clientes de fuera de España (registro con «IDOtro» y operaciones no sujetas, N1 y N2).
- El 303 lleva las facturas con IVA 0 a la casilla 120 (no sujetas por localización): una exenta del art. 20 iría a
  otra casilla. Ya pasaba con las apuntadas a mano; revisarlo con la asesoría.
- Tareas de cada enero: cuando expide el programa ya no hace falta crear en la AEAT las series del año.
- Cuando se elija VERI\*FACTU (antes del 6/10/2028): envío, QR y declaración responsable, desde el prototipo de P21.

## Estado

Hecha el 25/11/2026 (rama `p23-emision`, M78). Lo hecho y lo que falta comprobar, en `docs/decisiones.md`; los pasos
para probarla a mano, en `docs/pruebas/emision_facturas.md`.
