# Probar a mano las personas físicas (P15)

Lo que las pruebas automáticas no cubren: las entidades de verdad, el formulario de la AEAT y el Excel real. Hazlo
primero con una copia o con la demo; nada de esto sale del ordenador.

## 1. Crear tu entidad y vincularla con la comunidad

1. En «Entidades» → «Crear una entidad»: nombre, tipo **Persona física**, código (por ejemplo `david`), qué vas a
   usar y tu usuario y contraseña de administrador. Imprime y guarda su clave de recuperación.
2. En tu entidad, Configuración → Datos del estudio: tu **NIF** (sin él no se puede vincular ni preparar el 130).
3. Configuración → Opciones de la persona: deja marcado lo que te corresponda (economía personal, modalidad
   simplificada, gastos ligados a la comunidad en tu 130).
4. Cambia a la entidad de la comunidad. Comprueba que tu NIF está en Configuración → Plan de cuentas (tu fila de
   socio) y el de la comunidad en Datos del estudio.
5. Contabilidad → Modelos de impuestos → «Publicar la imputación de cada socio» → en tu fila, **Vincular con su
   entidad**. Apunta el código: solo se enseña una vez.
6. Vuelve a tu entidad → Modelos de impuestos → «Imputación de la comunidad» → **Vincular con una comunidad**:
   nombre, NIF de la comunidad y el código.

Comprueba: en la entidad de la comunidad tu fila dice «Su entidad está vinculada»; en la tuya aparece la comunidad.

## 2. Publicar y traer una imputación

1. En la comunidad: «Publicar imputación» del trimestre. El aviso dice dónde queda el archivo
   (`exportaciones\imputaciones\imputacion_<socio>_<año>_<periodo>.cgimp`).
2. En tu entidad: «Imputación de la comunidad» → **Traer**. Compara las cifras con la tabla «Datos para el 130 de
   cada socio» de la comunidad: tienen que ser las mismas.
3. Cambia un dato en la comunidad (un gasto del trimestre), comprueba que avisa «los datos han cambiado», vuelve a
   publicar y tráela otra vez: la anterior pasa al historial.
4. Para Miguel (sin entidad): «Informe para imprimir» de su fila.

## 3. El 130

1. En tu entidad: Modelos de impuestos → 130 del trimestre. Revisa «De dónde sale» (tu actividad, la comunidad, los
   gastos de difícil justificación con un solo tope).
2. **Cotéjalo con un 130 que ya hayas presentado** (el mismo trimestre): las casillas 01, 02, 03, 04, 06 y 07.
3. Autoriza el borrador y descarga el fichero (`130_<año>_<trimestre>.txt`). En la sede de la AEAT, abre el formulario
   del modelo 130 e **importa el fichero** (o copia las casillas). Comprueba que se cargan tu NIF y tu nombre (en
   Datos del estudio tiene que ir como «Apellido1 Apellido2 Nombre») y que el resultado que calcula el formulario
   coincide con la casilla 19 **antes de firmar nada**. Si no coincide o el formulario rechaza el fichero, no
   presentes y anota el mensaje o en qué casilla se separan.
4. Si en tu caso aplica, escribe el rendimiento neto del año anterior (minoración, casilla 13) y la deducción por
   vivienda (casilla 16) y repite el cotejo.

Sin verificar: la complementaria del 130 y la deducción por vivienda no se han contrastado con un caso real.

## 4. Vivienda afecta

1. Si tu vivienda está anotada en la comunidad: allí, Plan de cuentas → «Gastos de su vivienda» → **Llevar a su
   entidad**. En la tuya: Contabilidad → Gastos de la vivienda → «Traer lo que se anotó en la comunidad».
2. Guarda una afectación nueva con el reparto real del despacho entre la comunidad y tu actividad (pendiente de lo
   que diga la asesoría) y anota un recibo: mira cómo se reparte lo deducible.
3. A mano, fuera del programa: declarar la afectación en el censo (modelo 036).

## 5. Economía personal

Apunta un gasto personal, uno compartido al 50 % y su cobro, un ingreso con retención (dividendos) y un traspaso
entre cuentas. Mira el panel anual, el presupuesto y que nada de eso aparece en el 130 ni en el IVA.

## 6. Migración del Excel personal

Con CerenGEST cerrado y la entidad ya creada (mejor una de prueba la primera vez):

```
.venv\Scripts\python.exe -m cerengest.migracion_personal datos_prueba\CUENTAS_<nombre>_<año>.xlsm --entidad <id>
```

Deja junto al Excel `…_migracion.xlsx` con cuatro cosas: la comparación con el Excel (hoja ANUAL y cada cuenta),
las dudas con su columna «Decisión», los criterios aplicados y el resumen. Con la copia de 2025 los doce totales
coinciden; lo que queda por mirar son las dudas:

- las filas **sin cuenta** (van a un banco «Sin cuenta (Excel)»: llévalas a su cuenta o corrige el Excel);
- las **facturas**, que el Excel no numera (van con un número provisional y un cliente genérico);
- las filas con la **fecha de otro año** (se apuntan en el mes de su bloque).

Las decisiones se escriben en `<excel>.decisiones.json`, por número de fila (`{"25": "no_importar"}`), y se vuelve a
importar en una entidad vacía. La migración no se puede repetir sobre la misma entidad: duplicaría los apuntes.
