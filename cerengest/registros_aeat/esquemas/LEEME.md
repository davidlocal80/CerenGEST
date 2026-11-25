# Esquemas oficiales de VERI*FACTU (versión 1.0)

Descargados el 23/11/2026 del entorno de pruebas de la AEAT, tal como los enlaza el anexo I de la «Descripción del
servicio web» (v1.0.3, 28/07/2025):

`https://prewww2.aeat.es/static_files/common/internet/dep/aplicaciones/es/aeat/tikeV1.0/cont/ws/<archivo>`

Ese mismo día se compararon con los de producción
(`https://www2.agenciatributaria.gob.es/static_files/common/internet/dep/aplicaciones/es/aeat/tikeV1.0/cont/ws/`):
son idénticos byte a byte, salvo `SuministroLR.xsd`, que en producción lleva un espacio más al final de una línea.

No se editan. Git los guarda sin tocar los finales de línea (`.gitattributes`), para que las huellas de abajo sigan
valiendo. La firma XML que importa `SuministroInformacion.xsd` (`xmldsig-core-schema.xsd`, del W3C) se lee de
`cerengest/referencias/facturae/`, sin salir a la red.

| Archivo | Bytes | SHA-256 |
|---|---|---|
| `ConsultaLR.xsd` | 3886 | `bf2cdb8fc4b95b291757a72b76d8fffca06a6d30d9329122ca2fd6b2d5f8f1b1` |
| `RespuestaConsultaLR.xsd` | 10058 | `de35063acb8d9ba0d6ae51acc6b595de9c2b12333250e95e13108ef5f2670d45` |
| `RespuestaSuministro.xsd` | 6259 | `82acf80f785643caac13087aae66808ed721a13f08ca5218cf8ae81b695549ef` |
| `SistemaFacturacion.wsdl` | 8780 | `05919120708ff7650612fa6683c9336eaf919335d9a4db10e86759190af48602` |
| `SuministroInformacion.xsd` | 49540 | `ee4c1655175644de44c4c25055ffeb8e5f4bb4bc3834ce8254d4222ef18c8aa1` |
| `SuministroLR.xsd` | 1573 | `cbdac8d427cc5ab5d77ca48974cab0f35d6bb819c4c66db361681e3710aeba36` |
