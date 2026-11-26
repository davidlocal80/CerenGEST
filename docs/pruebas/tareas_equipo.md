# Probar a mano P18: tareas, equipo y producción

Con el programa instalado (cuando esté el instalador nuevo) o con la demo. Lo de la demo está inventado; con los
datos de verdad, usa un expediente tuyo en encargo. Unos 45 minutos.

## 1. Tareas y tablero

1. Encargos → **Tareas** → «Tarea nueva»: una tarea de un expediente tuyo, para ti, con día previsto, vencimiento y
   horas. Otra sin expediente («del estudio»).
   **Debe salir:** las dos en «Pendiente»; la que tiene día, también en la agenda ese día.
2. En la tarjeta, pulsa «En curso»; después **arrástrala** con el ratón a «En espera» y, dentro de una columna, encima
   de otra tarjeta.
   **Debe salir:** cambia de columna y queda en el puesto donde la sueltas (el arrastre no se pudo probar con un ratón
   de verdad: es la prueba que falta).
3. «Lista para imprimir» → Ctrl+P.
   **Debe salir:** una tabla sin menú ni filtros.
4. En el expediente → pestaña **Seguimiento** → en un paso pendiente, «Convertir en tarea». Termina esa tarea
   (columna «Hecha»).
   **Debe salir:** el paso queda hecho con la fecha de hoy y la nota «Tarea terminada: …».
5. En la agenda, abre una anotación de clase «Tarea» → «Pasar a tarea».
   **Debe salir:** la tarea en el tablero y la anotación, anulada.
6. Horas → apunta un parte de ese expediente eligiendo la tarea.
   **Debe salir:** en la ficha de la tarea, las horas apuntadas frente a las previstas.

## 2. Plan de la semana

1. Encargos → **Plan de la semana**: pon dos tareas el mismo día a una persona con más horas de las que tiene.
   **Debe salir:** ese día en rojo, «sobrecargado», y el aviso arriba. Un festivo o una ausencia aprobada salen con su
   nombre y sin horas; una reunión con hora resta su duración.
2. En una tarjeta, cambia el día y la persona → «Mover».
   **Debe salir:** pasa a su nueva casilla.

## 3. Ausencias con visto bueno

1. Configuración → Datos del estudio → «Ausencias» → marca **«Las ausencias necesitan el visto bueno de un socio»**.
2. Entra como un usuario que no sea socio y esté ligado a una persona; en la agenda (vista de día), apunta unas
   vacaciones.
   **Debe salir:** «Queda solicitada…»; en la agenda, con trazo discontinuo y «(solicitada)»; la planificación no cambia.
3. Como socio: en Inicio, el aviso «ausencias esperando tu visto bueno» → Gestión → Agenda → **Ausencias y vacaciones** →
   «Aprobar».
   **Debe salir:** la planificación ya las descuenta; al solicitante le sale en Inicio que está aprobada.
4. Apunta un día de **teletrabajo**.
   **Debe salir:** en la agenda, aparte (letra W), y no quita horas en el plan de la semana.
5. En «Ausencias y vacaciones», el saldo de cada persona. Cambia los días que le tocan en Personas del estudio.
   **Debe salir:** cuenta solo días laborables (sin festivos).

## 4. Producción del mes

1. Contabilidad → **Producción del mes** → «Rellenar las casillas vacías con la propuesta» y corrige lo que haga falta
   → «Guardar el avance».
   **Debe salir:** lo producido del mes = honorarios del hito × lo que avanza. Nada se guarda sin pulsar el botón.
2. «Informe de producción» de un trimestre: compara con lo que tú calculas y con lo facturado.
   **Debe salir:** obra en curso = producido − facturado (o, al revés, facturado por adelantado).
3. Paneles → Panel del estudio: el bloque «Producción frente a facturado».

## 5. Subcontratos y hoja de pedido

1. En el expediente → «Presupuestos y facturación» → «Subcontrato nuevo»: un colaborador, el trabajo y el importe sin
   IVA, contratado.
2. Contabilidad → «Gasto con factura» de ese colaborador con ese expediente.
   **Debe salir:** «Factura ligada al subcontrato…» y, en el expediente, lo facturado y lo que queda. Si se pasa de lo
   contratado, el aviso.
3. «Hoja de pedido (Word)», también con «en PDF».
   **Debe salir:** el Word en la carpeta del expediente con el colaborador, el trabajo, el importe y la forma de pago;
   el PDF, si Word está instalado (no verificado aquí).

## 6. Pedirle una tarea a Claude

Con la entrada para Claude encendida (`docs/pruebas/entrada_claude.md`): «Ponme una tarea para el jueves: medir la
planta baja de <expediente>, unas tres horas».
**Debe salir:** una propuesta en Importación de datos → Propuestas de Claude; al confirmarla, la tarea en el tablero, tuya.
