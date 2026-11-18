# P13B · Cálculo de nóminas

**Objetivo:** que CerenGEST calcule las nóminas de los empleados y becarios a partir del convenio, en lugar de
apuntarlas ya hechas. Añadida el 18/11/2026 a petición de David (quiere calcularlas él; es autorizado RED).

**Depende de:** P13 (fichas de personal, operación «Nómina del mes» con su asiento, 111 y 190). **Desbloquea:** nada.

Leer antes: `docs/decisiones.md`, sección «P13»; `cerengest/personal.py`.

## Reglas

- El cálculo es una propuesta que revisa un socio antes de apuntar la nómina (como todo lo automático).
- Parte de P13: `empleados` (grupo de cotización, categoría, convenio, salario, situación familiar), «Nómina del mes»
  con sus importes en `datos` (bruto, SS del trabajador, IRPF, SS de la empresa) y el 190 con clave A.
- Las tablas (convenio, bases y tipos de cotización, retenciones) son por año y editables: nunca fijas en el código.
- Lo que se presenta a la Seguridad Social y a Hacienda lo presenta David; CerenGEST prepara los datos.

## Ronda de definición con David

1. Convenio: el estatal de empresas de ingeniería y oficinas de estudios técnicos (decidido en P13). ¿Tablas de qué
   años? ¿Pluses o complementos propios del estudio?
2. Pagas extra: ¿prorrateadas en cada nómina o en junio y diciembre?
3. ¿Qué prepara CerenGEST para SILTRA (David es autorizado RED): solo los importes para teclearlos o también algún
   archivo? Hay que estudiar antes qué admite SILTRA hoy (cálculo de la Seguridad Social, ficheros de bases).
4. Becarios en prácticas: ¿remuneradas o no? (cotización especial desde el 1/1/2024).

## Tareas (alcance por defecto, a confirmar en la ronda)

1. **Tablas por año:** salario base por grupo y nivel del convenio, pluses, número de pagas; bases mínimas y máximas
   por grupo de cotización; tipos de cotización de empresa y trabajador (contingencias comunes, desempleo, FOGASA,
   formación profesional, mecanismo de equidad intergeneracional); tablas de la retención de IRPF.
2. **Datos del trabajador para la retención:** los del modelo 145 (situación familiar, descendientes, discapacidad,
   pensiones…), con fecha de comunicación.
3. **Cálculo de la nómina del mes:** devengos (base, pluses, prorrata de pagas o paga extra), base de cotización,
   cuotas del trabajador y de la empresa, retención con el procedimiento oficial de la AEAT (regularización a lo largo
   del año), líquido. Casos: alta o baja a mitad de mes, tiempo parcial, becarios. Lo calculado rellena la
   «Nómina del mes» de P13.
4. **Recibo de salarios en PDF** con el modelo oficial (Orden ESS/2098/2014).
5. **Datos para SILTRA y para el 111/190**, según lo que se decida en la ronda.

## Criterios de aceptación

- Nóminas de ejemplo calculadas a mano (con las tablas vigentes) coinciden al céntimo, incluida la retención.
- Una nómina calculada se apunta con su asiento y entra en el 111 y el 190.
- Suite completa en verde.

## Fuera de alcance

Comunicaciones a la Seguridad Social o a Hacienda desde CerenGEST (las hace David con sus certificados), contratos.

## Ideas para después

(vacío)
