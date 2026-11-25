# Probar a mano P26: nóminas por cantidades, ausencias en un solo sitio y arreglos

Con la demo del lanzador (trae una empleada, «Delineante (ejemplo)», con el convenio de oficinas de Salamanca y precios
del convenio **inventados** para 2026) o con una entidad de pruebas. Nada de esto toca las nóminas ya apuntadas. Unos
40 minutos.

## 1. Precios del convenio

1. Configuración → Personal y nóminas → **Tablas de nóminas** → elige el convenio de oficinas de Salamanca, año 2026.
   **Debe salir:** el bloque «Precios del convenio de 2026» con una fila por precio (hora extra, recargo, kilómetro,
   dietas y teletrabajo), cada uno con su estado y su fuente; en la demo, los inventados dicen «Inventado para la
   demostración». En el convenio, la casilla «Jornada anual».
2. Escribe un precio sin fuente y pulsa «Guardar».
   **Debe salir:** «Escribe de dónde sale: el boletín y la página», y no se guarda. Con fuente, queda «A revisar».
3. «Copiar la tabla» de 2026 a 2027.
   **Debe salir:** la tabla y los precios de 2027, todos «A revisar» y con la fuente «Copiado de 2026: …».

## 2. La nómina por cantidades

1. En la ficha de la delineante → la nómina de marzo de 2026. Escribe **6** horas extra, **120** km y **2** medias
   dietas en España → «Volver a calcular».
   **Debe salir:** cada línea con su cuenta: horas extra «6 h × 21,35 €; salario del convenio 21.163,31 € ÷ 1.735 h al
   año = 12,20 € + 75 %» (128,10 €), kilometraje exento «120 km × 0,26 €» (31,20 €) y que tributa «120 km × 0,04 €»
   (4,80 €), y media dieta «2 días × 20,00 €» (40,00 €). Bases: contingencias comunes 1.768,41 € y AT 1.896,51 €.
2. Pon **1** dieta completa en España.
   **Debe salir:** «Dieta completa en España exento (1 días × 53,34 €)» y «que tributa (1 días × 6,66 €)».
3. Pon horas compensadas con descanso.
   **Debe salir:** un aviso de que se anotan y no se pagan; ninguna línea nueva.
4. Abre «Cambiar un importe a mano», escribe un importe para «Kilometraje» sin motivo.
   **Debe salir:** te lleva a la ficha con el aviso «escribe por qué se cambia el importe a mano». Con motivo, la línea
   dice «importe a mano: …».
5. Si la persona ficha la jornada y ha hecho más horas que su jornada en el mes, en «Horas extra» sale el registro
   del mes y «Usar estas horas como horas extra». Púlsalo.
   **Debe salir:** las horas pasan a la casilla y a la nómina; el enlace desaparece.
6. Con un día de teletrabajo apuntado en el mes (Ausencias y vacaciones), abre la nómina sin tocar nada.
   **Debe salir:** «Días de teletrabajo» ya relleno con esos días y «Gastos de teletrabajo (… días × 3,00 €…)».
7. «Apuntar esta nómina» y saca el **recibo de salarios** (Word) y el **fichero CRA** del mes.
   **Debe salir:** en el recibo, el kilometraje que tributa entre las percepciones **no** salariales; en el CRA, el
   concepto 0050 dos veces: «E» (31,20) e «I» (4,80). **Sin verificar:** que SILTRA lo acepte así.
8. Datos del estudio → «Listas y textos» → «Kilometraje en las nóminas»: pon un precio. Quita el del convenio en
   Tablas de nóminas y recalcula.
   **Debe salir:** el kilometraje con «precio del estudio».

## 3. Ausencias en un solo sitio

1. Como empleado (no socio): Gestión → **Ausencias y vacaciones** → «Pedir vacaciones o una ausencia».
   **Debe salir:** solo puede pedir las suyas; con el visto bueno encendido, quedan «Solicitada».
2. Como socio, en la misma pantalla: «Aprobar»; apunta una ausencia de otra persona; cambia los días de vacaciones
   de alguien («Guardar» en «Le tocan»); elige una persona en «Persona».
   **Debe salir:** todo sin salir de la pantalla; con una persona elegida, solo las suyas.
3. Quita una ausencia con «×».
   **Debe salir:** el empleado solo ve «×» en las suyas; el socio, en todas.
4. Configuración → **Personas del estudio**.
   **Debe salir:** ya no hay formulario ni lista de ausencias ni días de vacaciones; cada persona tiene «Ausencias de
   esta persona», que lleva a la pantalla de antes ya filtrada.
5. Configuración → Personal y nóminas → una ficha.
   **Debe salir:** «Vacaciones de 2026» con el saldo, para leer, y el enlace a Ausencias y vacaciones.

## 4. Calculadora, lector con Claude y tareas del año

1. Configuración → **Calculadora y tarifas anuales** → «Precios de 2026».
   **Debe salir:** los dos certificados energéticos de vivienda con **un solo** precio cada uno, sin «CEE_PISO: € por
   unidad». Un tipo de precio cerrado con unidades lleva «+ € por cada una (…)» junto a su precio.
2. Configuración → **Este equipo** → «Lector con Claude».
   **Debe salir:** «Se usará … (de dónde sale)» si lo encuentra; si no, las tres salidas: instalarlo aparte con la
   orden oficial e iniciar sesión, escribir la ruta, o la API. En tu equipo ya hay uno en
   `C:\Users\david\.local\bin\claude.exe`: debería decir «la instalación aparte».
3. Configuración → **Tareas del año**.
   **Debe salir:** la tarea «Tablas y precios del convenio de 2026», con el enlace a Tablas de nóminas y los pasos de
   `convenios/LEEME.md`.
