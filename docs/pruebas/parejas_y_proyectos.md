# Pruebas a mano de P25: parejas y familias, vínculos con varias entidades, proyectos e inversiones

Con entidades **de prueba** con identificadores nuevos (nunca «demo», «ceren» ni «ceren_prueba») o con la demo
aislada `cerengest-p25` (puerto 8779, `.claude/pruebas/lanzador_p25.py`: la comunidad de la demo, la entidad de una
socia y su pareja, ya vinculadas, con el almacén de claves en memoria; usuario «socia», contraseña en el propio
guion). Nada de esto se hace con los datos reales hasta que lo de prueba haya salido bien.

## 1. Crear una pareja o familia

1. Pantalla de entidades → «Crear una entidad»: tipo «Pareja, familia o grupo (sin NIF)», «Es de prueba».
2. **Debe:** de partida, «Pareja o familia: organizarse» (economía, bancos, agenda, paneles, proyectos y
   configuración). No sale Contabilidad como área entera ni ningún modelo; `/contabilidad/modelos` escrito a mano da
   «no encontrado».
3. Configuración → Plan de cuentas: da de alta a los dos miembros con su porcentaje (por ejemplo 50 y 50) y el NIF de
   cada uno en su ficha.

## 2. Lo común y el reparto

1. Apunta una aportación de cada miembro al banco común, un gasto pagado con el banco común y otro que paga un miembro
   de su bolsillo («Quién paga»).
2. Economía personal → «Reparto entre los miembros».
3. **Debe:** «Lo común» es lo gastado menos lo ingresado; a cada uno le toca su porcentaje (al céntimo, el redondeo al
   último); «Ha puesto» es lo aportado más lo pagado de su bolsillo; el saldo dice quién debe a quién.

## 3. Vincular la pareja con la entidad de cada miembro

1. En la pareja: Configuración → «Vínculos con los miembros». Apunta el **identificador** (empieza por «G-») y, en la
   fila de un miembro, «Vincular con su entidad»: sale un código una sola vez.
2. En la entidad de ese miembro: Configuración → «Vínculos con otras entidades» → «Vincular con otra entidad»: nombre
   de la pareja, el identificador y el código.
3. Haz lo mismo con su comunidad, si la tiene (la comunidad sigue vinculando desde Modelos de impuestos, como en P15).
4. **Debe:** la persona ve las dos entidades, cada una con su motivo y su cuenta (la primera, la 5521; la segunda,
   una subcuenta suya). Con un código mal, no vincula.

## 4. Lo que va a la renta

1. En la pareja, apunta un ingreso «Dividendos e intereses» con su retención. En «Vínculos con los miembros», año
   completo → «Publicar» en la fila del miembro vinculado.
2. En la entidad del miembro: «Vínculos con otras entidades» → «Traer» (de la carpeta de exportaciones o de un
   archivo).
3. Modelos de impuestos → «Resumen para la renta» (o Economía personal → «Resumen para la renta», si la persona no
   lleva el módulo de impuestos).
4. **Debe:** «Lo que te atribuye la comunidad» y «Lo que te atribuyen tu pareja o tu familia» salen por separado,
   cada uno con su origen. Lo de la pareja (su porcentaje del íntegro y de la retención) **no** entra en el 130.
   Cotéjalo a mano.

## 5. Un movimiento que no se cuenta dos veces

1. En la entidad del miembro: importa un extracto de su banco y, en un pago que es de la pareja (una cena), «Es de
   (la pareja)».
2. En la pareja: Contabilidad → «Bancos» → «De la otra entidad» → «Traerlos a la bandeja» → «Confirmar»: se abre el
   gasto de casa pagado por ese miembro; elige la categoría y apúntalo.
3. **Debe:** en la entidad del miembro no es un gasto suyo (su panel no lo cuenta; su cuenta con la pareja dice que
   la pareja le debe); en la pareja es un gasto común que ese miembro ha puesto. Traerlo otra vez no lo duplica.
4. Al revés: en la pareja, un pago del banco común que es de un miembro → «Es de (miembro)»; en su entidad,
   «Confirmar».

## 6. Un viaje como proyecto

1. Economía personal → «Proyectos» → «Proyecto nuevo»: tipo viaje, fechas.
2. En su ficha: partidas con lo previsto (alojamiento, transporte…), una tarea con fecha y un documento.
3. «Apuntar un gasto del proyecto»: elige el proyecto y la partida en «Proyecto».
4. **Debe:** lo gastado frente a lo previsto por partida; en una pareja, «Quién paga qué»; la tarea y las fechas
   salen en la agenda; el documento se guarda en `Proyectos/<código>/` de la carpeta de documentos. Ningún modelo.
5. «Reparto propio del proyecto» (en una pareja): pon 100 % a uno. En «Reparto entre los miembros», lo del proyecto
   le toca entero a él.

## 7. Inversiones

1. Economía personal → «Inversiones» → «Inversión nueva».
2. «Meto dinero en una inversión»; después «Saco dinero de una inversión» con la ganancia o la pérdida que diga el
   banco (y la retención, si la hay); «Anotar lo que vale».
3. **Debe:** meter dinero no es un gasto; al sacar, lo que sale de lo invertido es lo que entra más la retención menos
   la ganancia; la ganancia o la pérdida sale en el resumen para la renta (y, en una pareja, en lo que se publica a
   cada miembro). En un plan de pensiones, el resumen avisa de que sus límites se confirman con la asesoría.

## 8. Lo que no debe cambiar

- En CEREN (o en la demo) no hay «Vínculos con otras entidades», «Proyectos», «Inversiones» ni «Reparto entre los
  miembros»; la imputación de P15 sigue en Modelos de impuestos y funciona igual.
