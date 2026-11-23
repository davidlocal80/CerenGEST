"""Prototipo de VERI*FACTU (P21): ¿podría CerenGEST expedir las facturas cumpliendo el reglamento?

**No es parte del programa.** CerenGEST no emite facturas: ninguna pantalla, ruta, tabla ni permiso usa este paquete,
el instalador lo deja fuera (`empaquetado/construir.py`) y una prueba vigila que nada de fuera lo importe. Sirve
para comprobar, con datos inventados, que se sabe generar lo que pide la norma (registro de alta y de anulación,
huella encadenada, QR) y para preparar un envío al entorno de **pruebas** de la AEAT, que hace una persona a mano.
Lo que salga de aquí va al informe `docs/verifactu/informe.md`; emitir de verdad sería otra decisión.
"""
