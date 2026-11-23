RESPUESTA A LA CONSULTA A LA AGENCIA TRIBUTARIA
(recibida el 23/11/2026; las preguntas están en `consulta_aeat.md`)

Origen: texto aportado por David el 23/11/2026. Falta anotar aquí de dónde sale exactamente (respuesta escrita de
INFORMA+, con su número de consulta, u otra vía), porque de eso depende cuánto ampara. Varias respuestas están
redactadas como opinión («yo evitaría», «no trataría») y la del punto 8 se corrigió el mismo día, así que hasta que
conste el origen se toman como criterio orientativo, no como contestación vinculante. Lo que decide el punto 8 es
el certificado de situación censal de CEREN: el epígrafe y la sección que figuren allí.

---

1. Extensión y programa interno. En principio no son sistemas informáticos de facturación sujetos al RD 1007/2023,
   si realmente no expiden facturas ni generan registros de facturación. El sistema que expide es la aplicación de
   la AEAT. Hay una zona gris si la extensión llegara a controlar automáticamente la expedición.

2. Proformas. Pueden quedar fuera del concepto de factura fiscal. La AEAT admite expresamente proformas o
   borradores sin QR. El número P26_001 es admisible si queda claramente separado de la numeración fiscal.

3. Representación propia de la factura. En principio es posible, con el mismo contenido, número, fecha y QR. No
   hay regla que obligue a entregar solo el PDF de la AEAT. Debe ser una copia fiel, no una segunda factura ni una
   modificación posterior.

4. Facturae y FACe. La aplicación gratuita no genera Facturae ni tramita FACe. Para una Administración, lo más
   seguro es usar Facturae. Generar después un Facturae con los mismos datos no debería ser una segunda factura si
   es mera representación, pero esta combinación no está resuelta expresamente y tiene un riesgo interpretativo
   que se aconseja evitar en facturas nuevas.

5. Consulta por servicio web. Existe un servicio web de consulta de registros VERI*FACTU, para el emisor y para el
   destinatario, que devuelve XML. La aplicación gratuita no exporta los registros para seguir facturando en otro
   sistema.

6. Series. Se pueden crear series distintas por año y separadas para rectificativas. La aplicación exige que el
   número de factura sea solo numérico: «F26_001» no puede ser el número completo; «F26» puede ser la serie y
   «00000001» el número.

7. Compras de hasta 150 € con el IVA cobrado por ventanilla única de importación. Ese IVA no se trata como
   deducible en el 303: no es IVA a la importación liquidado con DUA. Es distinto de una importación con DUA o H7 y
   de una factura española entre empresarios correctamente repercutida.

8. Modelo 390 (respuesta corregida el mismo día; la primera decía clave A05 y epígrafe 411, y no vale para CEREN).
   CEREN, como comunidad de bienes, está en la **sección primera** del IAE, epígrafe **843.2**, «servicios técnicos
   de arquitectura y urbanismo» (Real Decreto Legislativo 1175/1990). El 411, «arquitectos», es de la sección
   segunda y no es el del alta de una comunidad de bienes. Con ese alta, la clave coherente en el 390 es **A03**.
   La naturaleza empresarial es solo a efectos del IAE: en el IRPF las actividades profesionales de las entidades
   en atribución de rentas siguen siendo profesionales. Por eso:
   - Modelo 184: el rendimiento se declara como profesional.
   - Modelo 130: reglas de las actividades profesionales.
   - Retenciones: el alta en el 843.2 no quita por sí sola las retenciones de los clientes.
   - Gastos de difícil justificación: los de la estimación directa simplificada, con el límite por comunero.

9. Inversión del sujeto pasivo. No se anotan además en el libro de facturas expedidas. Van al libro de facturas
   recibidas, con el IVA devengado y el deducible. En adquisiciones intracomunitarias, clave 09.

---

SIN CONTESTAR (preguntas que la respuesta no toca)

- 4 d) Si una comunidad de bienes está obligada a facturar electrónicamente a las Administraciones.
- 5 c) Qué certificado hace falta para la consulta por servicio web en una entidad sin personalidad jurídica.
- 6 b) Si la aplicación controla los números repetidos dentro de una serie.
- 6 c) Si los dos comuneros pueden expedir con su certificado, por apoderamiento, compartiendo series.
- 7) Con qué documento se justifica la compra.

---

QUÉ SUPONE PARA CERENGEST (comprobado en el código el 23/11/2026)

| Punto | Cómo está el programa | Qué cambia |
|---|---|---|
| 1 | La extensión rellena el formulario y nunca pulsa «Validar/Generar Factura» ni «Guardar borrador» (`extension_chrome/rellenar.js`, lista `PROHIBIDOS`) | Nada. Esa lista no se toca nunca: es lo que mantiene a CerenGEST fuera de la zona gris |
| 2 | Proformas con serie propia P26_, sin QR y con la mención de que no tienen validez fiscal | Nada |
| 3 | No existe la copia de la factura con formato del estudio | Se puede hacer si David la quiere: copia fiel, con el QR leído de la factura de la AEAT |
| 4 | P14 bloqueada | Sigue bloqueada. La AEAT no la prohíbe, pero tampoco la ampara. Decide David: quitarla del plan o esperar a una contestación expresa |
| 5 | Importar facturas de la AEAT, aplazada (P10, tareas 1 y 2) | El servicio existe para emitidas y recibidas. Sigue aplazada hasta que se emita con VERI*FACTU y se sepa qué certificado vale (5 c) |
| 6 | La referencia «F26_001» ya se parte en serie «F26_» y número «001» (`aeat_extension.py`); la extensión avisa si la AEAT rellena el número con ceros | Nada en el programa. Al crear la serie en la AEAT, comprobar que admite el guion bajo; si no, la serie sería «F26» y habría que cambiar el corte |
| 7 | No hay tipo de operación para estas compras (quedaron fuera a la espera de la asesoría) | Se apuntan como gasto por el total, sin IVA deducible. Contrastarlo con la asesoría (su pregunta 5) |
| 8 | El 390 pone A03 por defecto; el 184 declara el rendimiento como profesional (tipo 5) con el epígrafe del estudio | La clave se queda en A03. El epígrafe se escribe en Datos del estudio como figure en el certificado de situación censal (843.2); en los ficheros del 390 y del 184 va solo con cifras (8432). Por contrastar con la asesoría: que el 184 admite tipo 5 con un epígrafe de la sección primera |
| 9 | Solo en el libro de recibidas | Nada. La clave 09 es del libro registro: comprobar al exportar los libros para la asesoría |
