# CerenGEST

ERP propio del estudio CEREN Arquitectura C.B. (contabilidad, gestión de expedientes y fiscalidad española), multientidad.

Documento completo de requisitos: https://claude.ai/artifact/ASGrZWPxf7L8FNn8uieJuC (copia local: docs/requisitos.md)
Resumen de decisiones: docs/decisiones.md

## Plan de trabajo (desde el 16/11/2026)
- Todo el trabajo pendiente está en docs/plan/, por fases P0–P20. Antes de tocar nada, leer docs/plan/README.md
  (orden, estado y cómo trabajar una fase), docs/plan/convenciones.md y el archivo de la fase que toque.
- Una fase por sesión de trabajo. No ampliar su alcance ni reabrir lo ya decidido.
- Al cerrar una fase: anotar lo hecho en docs/decisiones.md y actualizar la tabla de estado de docs/plan/README.md.

## Decisiones de arquitectura
- Arquitectura B: base de datos local + scripts Python + interfaz como aplicación web local (navegador, sin servidor externo). Excel solo para informes y exportaciones; la calculadora de honorarios se integra en CerenGEST.
- Documentos: plantillas Word editables con huecos de nombre fijo, rellenadas por CerenGEST y guardadas en PDF con Word.
- Contabilidad usable por no contables: operaciones en lenguaje llano; CerenGEST genera el asiento.
- Base de datos: SQLite cifrada (SQLCipher). Una base por entidad (CEREN, David, familiares…), cada una con su clave.
- Sincronización: Dropbox. En Dropbox solo hay diarios de cambios cifrados: una carpeta por usuario y un archivo por dispositivo; nunca se modifican apuntes, solo se añaden. Cada PC reconstruye su copia local.
- Entidades autocontenidas y portables; exportación cifrada, copias automáticas y clave de recuperación.
- Facturas emitidas (cambiado por David el 25/11/2026, fase P23): CerenGEST expide las facturas desde la proforma,
  sin VERI*FACTU, a partir del número que fije un socio; antes de ese número se expedían en la aplicación de la AEAT y
  se apuntaban a mano. Sigue prohibido: enviar nada a la AEAT; poner el código QR o la leyenda VERI*FACTU; firmar
  las facturas; que expida el programa solo, una tarea al arrancar o Claude (solo una persona, en pantalla); cambiar
  o borrar una factura expedida (se corrige con una rectificativa o se anula con un registro de anulación) y volver
  a usar un número.
- Facturas recibidas: cadena de fuentes (XML, consulta AEAT como destinatario, QR, lector local, Claude API como último recurso, intercambiable y con tope de gasto).
- Contabilidad de partida doble desde el inicio (PGC activable en el futuro).

## Reglas de trabajo en esta carpeta
- El proyecto está en C:\CerenGEST1 (disco SSD) desde el 17/11/2026. Trabajar solo dentro de C:\CerenGEST1.
  D:\CerenGEST (disco mecánico) queda solo para copias de seguridad (D:\CerenGEST\copias); no se trabaja allí.
  No leer ni escribir fuera de esas dos carpetas.
- datos_prueba/ contiene copias de los Excel originales; nunca tocar los originales en Dropbox.
- Idioma: español en interfaz, documentación y nombres de negocio.
- Antes de cambios grandes, proponer el plan y esperar confirmación.

## Seguridad y permisos (decidido el 16/11/2026)
- Permisos por módulo y por expediente: cada usuario entra solo a sus módulos; los de acceso limitado, solo a los
  expedientes asignados. Los colaboradores trabajan en su equipo sin las claves de lo demás.
- Toda tabla nueva pertenece a un módulo; toda ruta nueva declara su módulo; un GET nunca escribe.

## Fases (numeración original; la vigente es la de docs/plan/)
1. Núcleo (modelo de datos, base cifrada, diarios, migración) · 2. Presupuestos, expedientes, horas, carpetas, PDF y hoja de encargo · 3. Archivo (Outlook clásico, fotos, versiones, impresos colegiales) · 4. Seguimiento de obra · 5. Facturas emitidas · 6. Facturas recibidas · 7. Bancos y contabilidad · 8. Clasificación fiscal y modelos · 9. Paneles · 10. Personal y nóminas · 11. Facturae · 12. Resto de entidades.
