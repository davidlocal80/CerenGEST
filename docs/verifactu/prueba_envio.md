# Envío al entorno de pruebas de la AEAT (P21, tarea 5)

23/11/2026, con David delante. Lo envió él desde su terminal con las órdenes de `cerengest/verifactu/envio.py`; la
sesión no vio ni tocó el certificado. Dirección: `https://prewww1.aeat.es/wlpl/TIKE-CONT/ws/SistemaFacturacion/VerifactuSOAP`
(entorno de pruebas). Los archivos enviados y recibidos están en `.claude/pruebas/verifactu/`, fuera de git.

- **Certificado:** el de **representante de CEREN ARQUITECTURA C.B.** (entidad sin personalidad jurídica), a nombre de
  David, expedido por la FNMT, en el almacén de Windows. Se usó tal cual desde PowerShell 5.1, sin exportarlo.
- **Emisor (obligado):** CEREN, con su NIF. **Facturas:** inventadas, serie `PRUEBA-CG-`, 1.000,00 € y 500,00 € de base
  con el 21 % de IVA.
- **Contenido de cada envío:** dos altas encadenadas y la anulación de la segunda.

## Primer envío (19:34): rechazado por el cliente

Cliente inventado con NIF de pruebas (89890002E).

| Registro | Estado | Motivo |
|---|---|---|
| Alta `PRUEBA-CG-202611231934141` | Incorrecto | 1239: error en el bloque Destinatario, «El NIF no está identificado en el censo de la AEAT» |
| Alta `PRUEBA-CG-202611231934142` | Incorrecto | 1239, igual |
| Anulación `PRUEBA-CG-202611231934142` | Incorrecto | 3002: «No existe el registro de facturación» (el alta se había rechazado) |

Estado del envío: Incorrecto; sin CSV; espera para el siguiente, 60 s.

**Qué se aprende:** el certificado de representante de la comunidad de bienes se admite para enviar en su nombre; el
entorno de pruebas **sí comprueba el NIF del cliente contra el censo**; un registro rechazado no existe para la AEAT y
no se puede anular.

## Segundo envío (19:38): correcto

Cliente: David (persona física, su NIF), para que el NIF esté en el censo sin ser un cliente de verdad.

| Registro | Estado |
|---|---|
| Alta `PRUEBA-CG-202611231938311` | **Correcto** |
| Alta `PRUEBA-CG-202611231938312` | **Correcto** |
| Anulación `PRUEBA-CG-202611231938312` | **Correcto** |

Estado del envío: **Correcto**; CSV `A-VSPYSYT5XF8DSS`; espera para el siguiente, 60 s.

**Qué se aprende:** la AEAT da por buenos el registro de alta, el de anulación, la cadena y la huella del prototipo (una
huella que no coincide con la que calcula la AEAT deja el registro «aceptado con errores»; ninguno ha salido así). La
anulación de una factura recién expedida funciona.

Nota: el primer envío dejó en el entorno de pruebas una cadena que empezaba en registros rechazados; el segundo empezó
otra con `PrimerRegistro = S` y la AEAT no lo ha objetado. Cómo debe seguir la cadena de un sistema de verdad tras un
registro rechazado (sobre el rechazado o sobre el último aceptado) queda por confirmar en el documento de
validaciones de la AEAT, que no se ha leído.
