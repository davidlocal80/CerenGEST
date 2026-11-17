# P3C · Superficies y usos una sola vez, PEM dentro del presupuesto y plazos por hitos

**Objetivo:** que las superficies y los usos se escriban **una vez, en el expediente**, con una clasificación única
que sirva a todas las calculadoras; que el PEM se estime **dentro** del presupuesto de edificación; que los plazos
se den **por hitos de facturación**; y ver en el resumen de contabilidad los cobros esperados.

**Depende de:** P3B (expediente en bloques, ficha única). **Desbloquea:** P4.

Leer antes: en `docs/decisiones.md`, «Calculadora, cambios del final de la tarde», «P3…» y «Peticiones de David del
17/11/2026». Código: `pem.py`, `costes.py`, `estimacion_baja.py`, `estimacion_alta.py`, `calculadora.py`,
`presupuestos.py`, `carga_trabajo.py`, plantillas `pem.html`, `calculadora.html`, `costes_obras.html`.

## Reglas de esta fase (además de las de P3)

- Ningún nombre de herramienta: «estimación baja», «estimación alta», «urbanismo».
- Las superficies y usos **solo se escriben en el expediente**. Las calculadoras los leen; si se cambian desde el
  presupuesto, se guardan en el expediente (es el mismo dato).
- Un presupuesto guardado no cambia: guarda copia de las superficies que usó.
- Los coeficientes de las estimaciones baja y alta siguen fijos e invisibles. Lo que cambia es **cómo se elige**
  su tipología: sale de la clasificación única, no de sus listas.

## Lo que hay hoy: usos y superficies se piden en 8 sitios con 6 listas distintas

| Dónde | Qué pide | Lista |
|---|---|---|
| Ficha del expediente, «Obra» (y por fase) | uso, tipo de intervención, superficie construida y útil, nº de viviendas | 7 usos; 8 intervenciones |
| Calculadora, «Superficie y usos» (por PEM y superficies) | hasta 4 filas: m², uso · tipología, intervención | estimación baja: 14 usos y ~60 tipologías; 6 intervenciones |
| Calculadora, «PEM y tipología» | PEM y tipología | estimación alta: 17 tipologías |
| Calculadora (por tareas y por horas) | superficie | — |
| Estimación del PEM (`pem.html`, «Partidas») | por partida: tipo, concepto, m², módulo y **grado de rehabilitación en todas las filas** | 5 tipos de partida; 4 grados |
| Estimación del PEM | tipología y calidad | `pem.TIPOLOGIAS`: 10 |
| Comparación con el colegio | municipio, provincia (la tipología sale de la anterior) | coeficientes COACYLE y COAL |
| Costes de obras (registro de obras reales) | tipología, calidad, superficie | `pem.TIPOLOGIAS` |

Además, la estimación del PEM se abre en otra pestaña desde el presupuesto y «atrás» lleva a la lista de
expedientes sin guardar.

## La clasificación única (propuesta para David)

Cada fila de **«Superficies y usos» del expediente** tiene cuatro datos:

1. **Tipología** (lo que es el edificio o la parte): vivienda unifamiliar aislada · vivienda unifamiliar pareada o
   en hilera · vivienda plurifamiliar (bloque abierto) · vivienda plurifamiliar (manzana cerrada) · residencial
   público (hotel, residencia, albergue) · local comercial · oficinas · nave o almacén · equipamiento (docente,
   sanitario, deportivo, cultural) · otro. Nave y equipamiento son tipologías distintas (David, 17/11/2026). Lista editable en Configuración (nombre y activa), con id fijo.
2. **Clase de superficie** (lo que de verdad fija el €/m², como pidió David): distribuida · no distribuida ·
   porches y terrazas cubiertas · garaje · piscina (m² de lámina) · urbanización de la parcela. Fija.
3. **Intervención**: obra nueva · ampliación · reforma · rehabilitación · demolición. Solo «rehabilitación» pide
   además el **grado** (completa · instalaciones y acabados · acabados · energética); en las demás no aparece.
4. **m²** (construidos; los porches se escriben con su superficie real: el 50 % lo aplica el módulo).

Más dos datos del expediente que ya están en la ficha y se usan en las estimaciones: **nº de viviendas** y
**calidad** (básica, media, alta; nueva, en «Obra»).

Lo que hoy es «Uso» y «Superficie construida / útil» de la ficha pasa a calcularse: uso = tipología de la fila
con más m²; superficie construida = suma de distribuida + no distribuida + porches + garaje (sin piscina ni
urbanización). La superficie útil sigue escrita a mano.

**Correspondencias** (tabla en `cerengest/clasificacion.py`, con pruebas; nunca a la vista como tal):

| Clase | Estimación baja (uso · tipología) | Estimación alta | PEM y colegio |
|---|---|---|---|
| distribuida | según tipología (vivienda unifamiliar → Residencial · Unifamiliar; plurifamiliar → Residencial · Plurifamiliar; local → Comercial · Local terminado; oficinas → Oficina; nave → Naves industriales; residencial público → Hostelería · Hotel 2*/3*; equipamiento → el de su tipo) | unifamiliar aislada / en hilera según nº de viviendas; plurifamiliar bloque o manzana según nº; oficinas; local | módulo de «distribuida» × coeficiente de la tipología; colegio con su tipología (`pem.TIPOLOGIAS`) |
| no distribuida | la de la tipología con la intervención | «Almacenes y trasteros en vivienda…» | módulo de «no distribuida» |
| porches | como no distribuida, al 50 % de m² | como no distribuida | módulo de «no distribuida» al 50 % |
| garaje | Aparcamiento · Bajo rasante | «Garaje en vivienda unifamiliar / plurifamiliar» | módulo de «garaje» |
| piscina | Deportivo · Piscina descubierta | no entra | módulo de «piscina» |
| urbanización | Urbanización · Ajardinamiento | no entra | módulo de «urbanización» |

Intervención → estimación baja: obra nueva y ampliación «Nueva planta»; reforma «Reforma general»; rehabilitación
«Rehabilitación general» (o «parcial» con grado de acabados o energética); demolición, aparte (módulo de
demolición). Grado → COACYLE con sus coeficientes actuales.

## Estado de partida

- Ver la tabla de arriba. La ficha del expediente ya es única (P3B). Plazo del presupuesto: un solo «Plazo de
  entrega (semanas)» (`Entrada.plazo_semanas`), que al aceptar propone la fecha de entrega del expediente (P3).
- Fases de facturación de edificación (`calculadora_inicial.FASES_FACTURACION['EDIF']`): estudio previo 5 %,
  anteproyecto 20 %, proyecto básico 15 %, proyecto de ejecución 30 %, dirección de obra 25 %, liquidación 5 %.
- Hitos (`hitos_facturacion`): nombre, %, importe y estado; sin fecha ni plazo; no se editan en el expediente.
- La planificación (P3) reparte las horas pendientes hasta una única fecha de entrega.

## Tareas

1. **Clasificación única y «Superficies y usos» del expediente.**
   - `cerengest/clasificacion.py`: tipologías (tabla `tipologias_edificio` con ids fijos), clases, intervenciones,
     grados y las correspondencias de arriba, con una prueba por fila de la tabla.
   - Tabla `expediente_superficies (id, expediente_id, orden, tipologia, clase, intervencion, grado, m2, concepto)`
     y en la ficha `obra.calidad`. Bloque «Superficies y usos» en «Datos» del expediente (filas editables, total por
     clase). Entra en las versiones de la ficha (P3B).
   - Migración: de cada expediente, crear las filas a partir de (por este orden) su última estimación de PEM
     guardada, el último presupuesto por superficies (filas de uso) o la ficha (uso + superficie construida como
     una fila «distribuida»). Lo que no encaje se deja en «otro» con el concepto original y se lista para revisarlo.
     Los presupuestos guardados no se tocan.
2. **Módulos de PEM editables por año.**
   - `pem_modulos (anio, clase, modulo_cent)` y `tipologias_edificio.coeficiente` (sobre el módulo de distribuida;
     unifamiliar aislada = 1). Euros de 2025 × factor de actualización, como los precios. Un año sin datos usa el
     anterior; editable directamente (como el coste hora tras P3B).
   - De partida, los módulos del estudio (distribuida 1.700, no distribuida 1.100, demolición 100) y propuestas
     para garaje, piscina y urbanización sacadas de las fuentes de `costes_referencia.json`; los coeficientes de
     tipología, de las proporciones entre fuentes. **Se enseñan a David antes de fijarlos.**
   - En Configuración → Calculadora: matriz de módulos y coeficientes, con la mediana de las fuentes al lado.
3. **PEM dentro del presupuesto de edificación.**
   - En los presupuestos «por PEM y superficies», un bloque **«Estimación del PEM»** en la misma pantalla: las filas
     de «Superficies y usos» del expediente (editables ahí mismo; al calcular se guardan en el expediente), el
     módulo de cada fila (el de la tabla o uno escrito para este presupuesto), PEM total y €/m², y debajo, plegada, la
     comparación con el colegio. El PEM resultante alimenta la estimación alta y queda en la ficha (`obra.pem`) al
     guardar el presupuesto.
   - La tipología de la estimación baja y la de la alta ya no se piden: salen de las filas. Se quitan «Superficie y
     usos» (4 filas) y «PEM y tipología» de la calculadora.
   - La pantalla `pem.html` desaparece como pantalla aparte; su dirección lleva al bloque del presupuesto vigente o
     a «Superficies y usos» del expediente. «Costes de obras» usa la misma tipología y clase.
   - En presupuestos por tareas y por horas, la superficie se lee de las filas (suma de construida) y se puede
     cambiar solo para ese presupuesto.
4. **Hitos con plazo.**
   - Fases de edificación de partida (decidido por David el 17/11/2026): provisión de fondos 15 % (mínimo),
     proyecto básico 25 %, proyecto de ejecución 25 %, dirección de obra 25 %, liquidación 10 %. Migración solo donde sigan
     los valores de partida (como M30).
   - Cada fase de facturación tiene **«depende del estudio»** (sí: provisión de fondos, básico, ejecución, trabajo;
     no: dirección de obra, liquidación, recepción) y, en el presupuesto, **semanas** (desde la aceptación o desde
     el hito anterior) solo para las que dependen del estudio. Las demás se facturan cuando ocurran (P9 marcará el
     paso), sin fecha prevista.
   - Las horas del presupuesto se reparten por fases (las estimaciones baja y alta ya dan horas por fase; en tareas y
     horas, según el porcentaje de la fase), y se guardan en cada hito.
   - `hitos_facturacion` gana `depende_estudio`, `semanas`, `fecha_prevista` (calculada al aceptar, editable) y
     `horas`. Se editan en el expediente («Presupuestos y facturación»): nombre, %, importe, fecha prevista; los
     facturados no se tocan (esto es P4, tarea 4, que se hace aquí y se borra de P4).
   - Se quita «Plazo de entrega (semanas)» del presupuesto: la entrega es la del próximo hito pendiente que depende
     del estudio.
5. **Planificación por hitos.** En `carga_trabajo.py`, cada expediente se planifica por sus hitos pendientes que
   dependen del estudio: horas del hito (menos lo apuntado, en orden) con su fecha prevista como entrega. El Gantt
   enseña una barra por hito («E26_004 · Proyecto básico», «… · Proyecto de ejecución») y la marca ◆ en cada fecha.
   Pasado el último hito propio, el expediente sale de la planificación (lo de obra no está en nuestras manos), salvo
   que tenga horas por semana «en paralelo» (dirección de obra). La fecha límite del expediente (P3) sigue como
   tope general y aviso.
6. **Cobros esperados en el resumen de contabilidad.** Bloque «Cobros esperados» en Contabilidad → Resumen: hitos
   pendientes con fecha prevista (de la tarea 4, o fin previsto de la planificación) agrupados por mes (6 meses), con
   base, IVA y total, más los hitos sin fecha («cuando avance la obra») aparte. Cada línea abre el expediente.
   Es una estimación y lo dice. P11 lo reutiliza para la previsión de tesorería.

## Esquema

Una migración (la siguiente libre): `tipologias_edificio`, `expediente_superficies`, `pem_modulos`, columnas nuevas de
`hitos_facturacion` y de `fases_facturacion` (`depende_estudio`), y los datos migrados de la tarea 1.

## Criterios de aceptación

- En un expediente nuevo de edificación, las superficies se escriben una vez («Datos») y el presupuesto por PEM y
  superficies las usa sin pedirlas; cambiar una superficie en el presupuesto la cambia en el expediente.
- El grado de rehabilitación solo aparece en las filas de rehabilitación.
- Calcular el PEM no saca de la pantalla del presupuesto; un presupuesto guardado conserva su PEM aunque luego
  cambien las superficies.
- Un presupuesto de edificación aceptado crea cinco hitos; básico y ejecución con fecha prevista; dirección de obra
  y liquidación sin ella. La planificación enseña dos barras y deja de planificar tras ejecución.
- El resumen de contabilidad enseña los cobros esperados de esos hitos en su mes.
- Tras migrar la demo, ningún presupuesto guardado cambia de importe.
- Suite completa en verde.

## Pendiente de confirmar (ronda corta con David antes de programar)

- Lista de tipologías y clases de superficie: aceptada el 17/11/2026 (nave y equipamiento, separadas).
- Fases de edificación: decididas el 17/11/2026 (15/25/25/25/10). Queda por saber si el estudio previo o el
  anteproyecto se facturan alguna vez aparte (por defecto, no: se pueden añadir a mano en el presupuesto).
- Módulos de partida de garaje (850 €/m²), piscina (800 €/m² de lámina) y urbanización (150 €/m²): aceptados por
  David el 17/11/2026; fuentes en `docs/decisiones.md` («Módulos de PEM: propuesta con fuentes»). Coeficientes por tipología
  (tarea 2): se enseñan al hacer la fase.

## Fuera de alcance

Mediciones por partidas de obra (no son partidas: son superficies por clase). Fechas de obra (P9).

## Ideas para después

(vacío)
