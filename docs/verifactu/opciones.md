# Corregir una factura y elegir programa: lo que permite la norma (P23)

Leído el 25/11/2026 en el BOE (textos consolidados) y en la sede de la AEAT. Nada de esto es asesoramiento: lo dudoso
va al final, para la asesoría.

| Clave | Documento | Versión leída |
|---|---|---|
| RF | Real Decreto 1619/2012, reglamento de facturación | consolidado a 31/03/2026 (art. 15, de 2018) |
| RSIF | Real Decreto 1007/2023, reglamento de los sistemas informáticos de facturación | consolidado a 03/12/2025 |
| OM | Orden HAC/1177/2024, especificaciones técnicas | consolidada a 28/10/2024, con la corrección del 08/11/2024 |
| FAQ | Preguntas frecuentes de la AEAT sobre sistemas de facturación | «actualizadas a 21 de octubre de 2026» |
| NOTA | Nota informativa de la AEAT sobre la ampliación del plazo | 25/11/2026 |

## 1. Corregir una factura

**El reglamento de facturación solo conoce la rectificativa** (RF art. 15). No usa la palabra «anular».

- Es obligatoria si a la factura le falta un dato de los arts. 6 o 7, si el IVA repercutido está mal o si cambia la
  base por las causas del art. 80 de la Ley del IVA (descuentos, devoluciones, resolución, impagos, concurso) (15.1 y
  15.2).
- Se expide en cuanto se sabe, y como mucho a los cuatro años del devengo (15.3).
- Es una factura nueva que identifica la rectificada; una puede rectificar varias (15.4).
- Las rectificativas van siempre en una serie aparte (RF art. 6.1.a).
- **Dos formas de escribir los importes (15.5):** la diferencia, con su signo («por diferencias»), o cómo quedan tras
  la rectificación, indicando también la diferencia («por sustitución»). La AEAT admite las dos, «según la forma en
  que el empresario desee» (FAQ, procedimientos de facturación); no recomienda ninguna. En el registro de facturación
  se distinguen con el tipo de rectificativa: I (diferencias) o S (sustitución) (OM, lista L3).
- Tipos del registro (OM, lista L2): R1, error fundado en derecho y art. 80.Uno, Dos y Seis; R2, art. 80.Tres
  (concurso); R3, art. 80.Cuatro (créditos incobrables); R4, el resto; R5, simplificadas.

**La anulación es del reglamento de los programas, no del de facturación** (RSIF art. 11): se genera un registro de
anulación «cuando se haya emitido erróneamente una factura» y haya que anular su registro de alta.

- Nada se borra: es un registro nuevo en la misma cadena (RSIF art. 8.2.a; OM art. 7).
- La factura anulada conserva su número en la serie; si procede, se expide la buena con otro número o fecha (FAQ,
  registros de anulación y procedimientos).
- La AEAT **no distingue** entre una factura entregada al cliente y otra que no lo está.

**En CerenGEST (decisión de David, 25/11/2026):**
- Rectificativas de las dos formas; el socio elige en cada una. La contabilidad apunta siempre la diferencia.
- Anular solo si la factura no se ha entregado y su trimestre no está presentado. Lo primero es criterio propio (si
  el cliente ya la tiene, lo que le llega es una rectificativa), pendiente de la asesoría; lo segundo es la regla de
  siempre del programa.

## 2. Programas VERI\*FACTU y «no verificables»

Desde la fecha obligatoria, todo programa con el que se expiden facturas tiene que ser de uno de los dos tipos.

| | VERI\*FACTU | No verificable («NO VERI\*FACTU») |
|---|---|---|
| Envío a la AEAT | Cada registro, al momento, con certificado (RSIF 15 y 16) | Solo cuando lo pide la AEAT (OM art. 18); tiene que saber hacerlo (RSIF 8.1) |
| Huella encadenada | Sí | Sí |
| Firma electrónica de cada registro | No (RSIF 16.3) | Sí: XAdES con certificado cualificado (RSIF 12; OM art. 14) |
| Registro de eventos | No (OM art. 3) | Sí: arranques, paradas, fallos, exportaciones, copias restauradas y un resumen cada 6 horas (OM art. 9) |
| Guardar y exportar los registros | No: los guarda la AEAT (OM art. 3) | Sí, durante el plazo legal (OM art. 8) |
| Código QR en la factura | Sí, con «VERI\*FACTU» o «Factura verificable en la sede electrónica de la AEAT» | Sí, sin esa leyenda (OM art. 20) |
| Declaración responsable de quien hace el programa | Sí | Sí (RSIF art. 13) |
| Permanencia | Hasta el 31 de diciembre del año en que se empieza a enviar (RSIF 16.5) | — |

- Quien hace el programa (para un programa propio, la propia empresa) firma la declaración responsable, visible en el
  programa y una por versión (RSIF art. 13; FAQ, certificación).
- Sanciones según la FAQ (art. 201 bis de la Ley General Tributaria, no leído): 150.000 € por ejercicio al que fabrica
  un programa que no cumple y 50.000 € al que lo usa.
- Quedan fuera quien factura solo a mano o con un procesador de textos u hoja de cálculo que solo sirve para escribir
  e imprimir la factura (FAQ, ámbito). CerenGEST lleva la contabilidad: entra.

**Fecha:** la NOTA dice que, por el Real Decreto-ley 43/2026, los programas tienen que estar adaptados **antes del
6/10/2028**. Las FAQ aún dicen 1/1/2027 (sociedades) y 1/7/2027 (el resto). El decreto-ley está pendiente de
convalidación.

## 3. Lo que hace CerenGEST con esto (P23)

Expide sin envío, sin QR, sin firma y sin declaración: **no es ninguno de los dos tipos.** Es un programa propio que
se usa antes de que la obligación entre en vigor, y se acerca al estándar en lo que protege:
- cada factura guarda su registro de alta (y, si se anula, su registro de anulación) en el formato oficial,
  comprobado contra los esquemas de la AEAT, con la huella SHA-256 encadenada de su especificación;
- nada expedido se cambia ni se borra, ni desde el programa, ni desde la base, ni desde otro equipo;
- del PDF original se guarda su SHA-256.

Para cuando obligue, lo más sencillo para unas 65 facturas al año es VERI\*FACTU (el prototipo de P21 ya envió bien
al entorno de pruebas): la cadena ya está hecha. El tipo «no verificable» es el más caro (firma con el certificado en
cada factura, registro de eventos y conservación).

## Para la asesoría

1. Si usar este programa propio hasta el 6/10/2028 tiene sanción (art. 29.2.j y 201 bis de la Ley General
   Tributaria, en vigor desde 2021).
2. Si una factura ya entregada al cliente se puede anular o hay que rectificarla siempre.
3. En qué trimestre va el IVA de una proforma cobrada antes de expedir su factura.
4. Cómo arreglar dos facturas entregadas con el mismo número (si llegara a pasar con dos equipos sin conexión).
5. Cuánto tiempo y cómo conservar el PDF y el registro de cada factura.
