# CerenGEST

ERP propio del estudio CEREN Arquitectura C.B. (contabilidad, gestión de expedientes y fiscalidad española), multientidad.

Documento completo de requisitos: https://claude.ai/artifact/ASGrZWPxf7L8FNn8uieJuC
Resumen de decisiones: docs/decisiones.md

## Decisiones de arquitectura
- Arquitectura B: base de datos local + scripts Python + interfaz como aplicación web local (navegador, sin servidor externo). Excel solo para informes y exportaciones; la calculadora de honorarios se integra en CerenGEST.
- Documentos: plantillas Word editables con huecos de nombre fijo, rellenadas por CerenGEST y guardadas en PDF con Word.
- Contabilidad usable por no contables: operaciones en lenguaje llano; CerenGEST genera el asiento.
- Base de datos: SQLite cifrada (SQLCipher). Una base por entidad (CEREN, David, familiares…), cada una con su clave.
- Sincronización: Dropbox. En Dropbox solo hay diarios de cambios cifrados: una carpeta por usuario y un archivo por dispositivo; nunca se modifican apuntes, solo se añaden. Cada PC reconstruye su copia local.
- Entidades autocontenidas y portables; exportación cifrada, copias automáticas y clave de recuperación.
- Facturas emitidas: aplicación Verifactu de la AEAT; el sistema solo las importa (servicio web de consulta). El sistema NO emite facturas.
- Facturas recibidas: cadena de fuentes (XML, consulta AEAT como destinatario, QR, lector local, Claude API como último recurso, intercambiable y con tope de gasto).
- Contabilidad de partida doble desde el inicio (PGC activable en el futuro).

## Reglas de trabajo en esta carpeta
- Trabajar solo dentro de D:\CerenGEST. No leer ni escribir fuera.
- datos_prueba/ contiene copias de los Excel originales; nunca tocar los originales en Dropbox.
- Idioma: español en interfaz, documentación y nombres de negocio.
- Antes de cambios grandes, proponer el plan y esperar confirmación.

## Fases
1. Núcleo (modelo de datos, base cifrada, diarios, migración) · 2. Presupuestos, expedientes, horas, carpetas, PDF y hoja de encargo · 3. Archivo (Outlook clásico, fotos, versiones, impresos colegiales) · 4. Seguimiento de obra · 5. Facturas emitidas · 6. Facturas recibidas · 7. Bancos y contabilidad · 8. Clasificación fiscal y modelos · 9. Paneles · 10. Personal y nóminas · 11. Facturae · 12. Resto de entidades.
