# Probar a mano la expedición de facturas (P23)

Lo que las pruebas automáticas no comprueban con tus datos ni con tus equipos. **Todo esto, con la demo** (en el
lanzador, «Demostración»: ya trae tres facturas expedidas, una rectificativa y una anulada) **o con una entidad de
pruebas de usar y tirar.** En la entidad de CEREN no se fija la primera factura hasta que conteste la asesoría
(apartado 5).

## 1. Expedir desde la proforma (demo)

1. Contabilidad → Facturas emitidas. En «Proformas pendientes», «Expedir» (si no hay ninguna, haz una desde un
   expediente).
   - Mirar: la pantalla enseña número, fecha de hoy, cliente, base, IVA, «Total factura» y «Total a pagar», la
     última factura expedida y, si sincronizas con otro equipo, cuánto hace que no llega nada de él.
2. Pulsa «Expedir la factura …».
   - Mirar: te lleva a la ficha de la factura; el PDF original está en la carpeta `Facturas` del expediente.
   - Abre el PDF: emisor, cliente con NIF y dirección, líneas, «Total factura», retención, «Total a pagar», IBAN y
     vencimiento, y abajo la huella del registro. **Sin código QR y sin la palabra VERI*FACTU.** Si quieres otra
     maqueta, cambia `factura.docx` en la carpeta de plantillas respetando los huecos `{{ … }}`.
3. «Sacar una copia».
   - Mirar: sale otro PDF que dice «COPIA» arriba; el original sigue siendo el primero.
4. «Preparar el correo».
   - Mirar: se descarga un `.eml`; al abrirlo, Outlook lo enseña como mensaje nuevo, **sin enviar**, con el PDF
     original adjunto. La ficha dice que la factura está entregada y ya no deja anularla.

## 2. Corregir (demo)

1. En una factura sin entregar: «Anular la factura» con un motivo.
   - Mirar: queda «anulada», su proforma vuelve a «Proformas pendientes» y, al expedirla de nuevo, sale con el número
     siguiente (el anulado no se reutiliza).
2. En una entregada: «Hacer una rectificativa». Prueba las dos formas:
   - **Por diferencias**, abonando una parte: la rectificativa lleva solo lo que cambia (en negativo).
   - **Por sustitución**: lleva cómo queda la factura y, aparte, el importe de la rectificación.
   - **Por sustitución con base 0**: solo corrige datos (cambia antes la dirección del cliente en su ficha).
   - Mirar: en los tres casos, número R…, PDF y, salvo la de datos, su apunte en contabilidad (la diferencia).

## 3. Lo que no se puede tocar

1. Contabilidad → Facturas emitidas → pestaña «Registro de facturación» → «Comprobar la cadena».
   - Mirar: «Cadena correcta».
2. Intenta deshacer el apunte de una factura expedida desde Contabilidad → Movimientos.
   - Mirar: no deja; dice que se corrige con una rectificativa o se anula.
3. Intenta apuntar a mano una «Factura emitida» con un número de la serie del programa.
   - Mirar: no deja. Con otra serie (por ejemplo, una de la aplicación de la AEAT) sí.

## 4. Dos equipos (con la entidad de pruebas sincronizada en tus dos equipos, nunca con la de CEREN)

1. Desconecta Dropbox en los dos. Expide una factura en cada uno.
2. Conecta y sincroniza los dos.
   - Mirar: Inicio avisa de que el mismo número está expedido dos veces; el Registro de facturación enseña las dos y
     «Comprobar la cadena» dice que se abrió en dos ramas (no es una alteración).
3. Anula la que no se haya entregado y vuelve a expedirla: sale con el número siguiente y el aviso desaparece.
4. Con Dropbox conectado, expide en un equipo y mira en el otro antes de expedir: la pantalla dice cuándo llegó lo
   último de cada equipo; si hace más de tres días, pide marcar la casilla.

## 5. Antes de la primera factura real (con la asesoría)

Lo que hay que preguntar está en `docs/verifactu/opciones.md` («Para la asesoría»). Con su respuesta:

1. Instala la versión que lleve P23 en los dos equipos el mismo día y sincroniza.
2. En la entidad de CEREN, un socio: Registro de facturación → «Fijar la primera factura» (por ejemplo, la F27_001 o
   la siguiente a la última apuntada a mano). Desde ahí, esa serie solo la numera el programa y la extensión de
   Chrome deja de recibir datos.
3. La primera factura real: mira el PDF entero antes de enviarlo.
