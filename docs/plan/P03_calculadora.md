# P3 · Calculadora y honorarios: C3 a C7

**Objetivo:** terminar el bloque «Calculadora y honorarios» de la revisión de David: personas del estudio, coste hora
editable por año, registro de presupuestos, calibración con horas reales y planificación.

**Depende de:** P0. **Desbloquea:** P4.

Leer antes: `docs/decisiones.md`, de «Revisión a fondo de David (15/11/2026)» hasta «Calculadora, cambios del final
de la tarde». Copia del Excel de referencia: `datos_prueba/HONORARIOS_2026_2.xlsx` (hojas COSTE HORA, EQUIPO,
REGISTRO 2026, PLANIFICACION, PARTES HORAS, RESUMEN HORAS).

## Reglas de este bloque (no se discuten)

- Ningún nombre de herramienta: «estimación baja», «estimación alta», «urbanismo».
- No se reintroducen horas fijas por tipo de encargo. Las tareas se eligen en cada presupuesto; el tipo solo sugiere.
- Coeficientes de las estimaciones fijos e invisibles (baja y urbanismo × 0,917266645; alta × 1,02116675).
- Precios: importe base (euros de 2025) × factor de actualización del año, escrito a mano. Sin IPC automático.
- El importe definitivo del presupuesto lo fija el estudio; horas y precio calculado son referencias.
- Un presupuesto guardado no cambia aunque cambie la configuración (guarda copia de entrada y resultado).

## Estado de partida

- C1 y C2 hechos (M27–M30). Formas de cálculo: PEM y superficies, urbanismo, tareas, precio cerrado, horas a mano;
  urgencia, visado, impresión, hitos por presupuesto. Código: `calculadora.py`, `calculadora_inicial.py`,
  `estimacion_baja.py`, `estimacion_alta.py`, `urbanismo.py`, `visado.py`, `presupuestos.py`, `web/fase2.py`,
  plantillas `calculadora.html` y `calculadora_config.html`.
- **C3** (plantillas de tareas claras): el catálogo `catalogo_tareas` ya tiene unidad, horas fijas y horas por
  unidad, y se edita en Configuración. Falta solo comprobarlo y darlo por cerrado.
- **C6** (presupuesto en .docx): ya existe el botón «Documento Word / PDF» en el presupuesto. Falta comprobarlo.
- **C4:** técnicos (`tecnicos`, pantalla «Técnicos») y equipo (`personas_equipo`, pantalla «Equipo y coste hora»)
  van por separado.
- **C5:** `calc_coste_personal` y `calc_coste_indirecto` se cargan de `calculadora_inicial.py` y no se pueden editar
  en la aplicación; `calculadora_config.html` solo enseña el coste hora resultante.
- **C7:** hay lista de presupuestos con estadísticas de aceptación por procedencia y tipo (`presupuestos.estadisticas`)
  y una calibración por tipo de encargo en la pantalla Horas (`horas.calibracion`). No hay planificación.
- Los expedientes no tienen responsable ni fecha de entrega.

## Tareas

1. **Cerrar C3 y C6 (directa).** Recorrer en la demo: Configuración → Calculadora → Catálogo de tareas (cabeceras
   «Unidad», «Horas fijas», «Horas por unidad», con una línea de ayuda que explique que horas = fijas + por unidad
   × cantidad) y, en un presupuesto, «Documento Word / PDF». Corregir solo textos confusos. Anotar el cierre.
2. **C4 · Personas del estudio.**
   - Una sola pantalla, «Configuración → Personas del estudio», sustituye a «Técnicos» y a «Equipo y coste hora».
     Tres grupos: personas del estudio (apuntan horas), técnicos del estudio que firman, y colaboradores externos
     (técnicos sin horas).
   - Modelo: se conservan las dos tablas (muchas otras apuntan a ellas) y se enlazan:
     `ALTER TABLE tecnicos ADD COLUMN persona_id TEXT REFERENCES personas_equipo(id)`. Una persona del estudio que
     firma tiene fila en las dos. La migración enlaza las que coincidan por nombre (sin distinguir mayúsculas ni
     tildes) con `interno = 1`; las dudosas no se enlazan y se listan en la pantalla para enlazarlas a mano.
   - Datos de la persona: nombre, rol, usuario (si tiene), horas semanales, activa; si firma: titulación, colegio,
     nº de colegiado, NIF.
   - Disponibilidad: `festivos (fecha PRIMARY KEY, nombre)` y
     `ausencias (id, persona_id, desde, hasta, motivo)`; motivo en lista: vacaciones, baja, formación, otro.
     Los festivos se escriben a mano o se copian del año anterior; no se descargan de ningún sitio.
   - Coste por año: `personas_coste (persona_id, anio, coste_anual_cent, jornada_h, pct_facturable,
     PRIMARY KEY (persona_id, anio))`. Coste hora de la persona = coste anual / (jornada × % facturable).
   - Pruebas: enlace de la migración, capacidad semanal descontando festivos y ausencias, alta de colaborador
     externo sin horas.
3. **C5 · Coste hora editable por año.**
   - En «Calculadora y tarifas anuales», bloque «Coste hora de {año}» con dos tablas editables:
     costes directos (las personas con su `personas_coste`; si el año no tiene ninguna, se usan las filas de
     `calc_coste_personal`, como hoy) e indirectos (`calc_coste_indirecto`: concepto, importe, periodicidad).
     Conceptos de partida: cuotas de autónomos / Seguridad Social, alquiler o coworking, suministros, seguros (sin
     RC), software, asesoría, colegio, financieros, otros.
   - Botón «Copiar del año anterior» (solo si el año está vacío).
   - Botón «Proponer desde la contabilidad de {año − 1}»: suma lo gastado por tipo de gasto y lo reparte en los
     conceptos (621 → alquiler; 628 → suministros; 625 → seguros; 629 y 206 → software; 623 → asesoría y
     colaboradores, que se enseñan aparte para elegir; 626 → financieros; resto → otros). Enseña la propuesta al lado
     de lo actual y se acepta línea a línea. Nunca sobrescribe sin confirmación.
   - `calculadora.Config.coste_directo_hora` usa `personas_coste` cuando existe. Un año sin datos usa los del último
     año anterior (como los precios).
   - Los importes de estas tablas nuevas, en céntimos. Las columnas `REAL` antiguas se quedan.
   - Pruebas: coste hora con dos personas y tres indirectos calculado a mano; año sin datos; propuesta desde una
     contabilidad de ejemplo.
4. **C7a · Registro de presupuestos.** En «Presupuestos»: filtros por año, estado, categoría, responsable y
   procedencia; columnas de fecha de envío y de respuesta, días sin respuesta, horas, base, €/h; totales del filtro;
   botón «Exportar a Excel» (a la carpeta de exportaciones). Mantener las estadísticas de aceptación.
5. **C7b · Calibración.** Pantalla propia «Gestión → Calibración» (sale de Horas): por expediente terminado, horas
   presupuestadas, rentables y apuntadas, desviación y €/h real; agregada por tipo de encargo y por categoría, con
   el consejo actual. Los porcentajes del consejo se calculan con `Decimal`, no con `round()` sobre `float`.
   Solo informa: no cambia el catálogo de tareas.
6. **C7c · Planificación.**
   - Datos nuevos del expediente: `responsable_id` (persona del estudio) y `fecha_entrega` (plazo comprometido).
     Se editan en la cabecera del expediente; al aceptar un presupuesto se propone como responsable el del
     presupuesto.
   - Horas pendientes de un expediente en estado «encargo» = horas del presupuesto aceptado − horas apuntadas
     (mínimo 0). Se puede corregir a mano («horas que faltan», con fecha de la corrección).
   - Capacidad semanal de cada persona = horas semanales × % facturable − festivos y ausencias de esa semana.
   - Reparto: por persona, los expedientes se ordenan por fecha de entrega (los que no tienen, al final, por código)
     y se llenan las semanas desde la actual hasta agotar las horas pendientes. Resultado por expediente: semana
     prevista de fin y retraso respecto a la entrega. Resultado por persona: carga de cada semana en % de capacidad.
   - Pantalla «Gestión → Planificación»: una fila por expediente y una columna por semana (16 semanas), barras
     hechas con celdas de tabla y CSS (sin librerías), marca de la fecha de entrega, color si hay retraso; debajo,
     carga semanal por persona. Filtro por persona.
   - Lógica en `cerengest/planificacion.py`, pura (recibe datos, devuelve el plan) y con pruebas de: dos expedientes
     con una persona, semana con festivo, ausencia, expediente sin entrega, retraso.
   - Antes de programarla, comparar con la hoja PLANIFICACION del Excel y decir a David en qué se diferencia.
7. **Pendientes de David (solo si ha contestado).** Horas de las tareas del DERRIBO y fases de facturación de
   LEGALIZACION: son datos de `calculadora_inicial.py` más una migración que actualice las bases existentes solo
   donde sigan los valores de partida (como M30).

## Esquema

Una migración (la siguiente libre) con: `tecnicos.persona_id`, `festivos`, `ausencias`, `personas_coste`,
`expedientes.responsable_id`, `expedientes.fecha_entrega`, `expedientes.horas_faltan` y
`expedientes.horas_faltan_fecha`. Añadir los campos nuevos a `expedientes.CAMPOS` editables.

## Criterios de aceptación

- En la demo: una persona con 40 h semanales, dos encargos y una semana de vacaciones produce un plan coherente a
  mano.
- Cambiar el coste de una persona en 2027 cambia el coste hora de 2027 y no el de los presupuestos ya guardados.
- «Técnicos» y «Equipo y coste hora» ya no están en el menú; sus datos están en «Personas del estudio».
- Suite completa en verde; `test_todas_las_pantallas` incluye las pantallas nuevas.

## No tocar sin que David lo pida (puntos dudosos anotados el 16/11/2026)

Visado e impresión dentro de la base imponible y sin descuento; la urgencia sube la RC; con todo en «Medio» la
estimación alta suma complejidad; tarifas de visado del COAL de 2018; hitos que coinciden con los del grupo tratados
como «los del tipo». Se le recuerdan al cerrar la fase.

## Fuera de alcance

Importar el histórico de presupuestos desde 2013. Enviar correos de seguimiento (P8). Diseño visual nuevo.

## Ideas para después

- Planificación: mover y alargar las barras arrastrándolas con el ratón (sin librerías; hoy se hace con el formulario).
- Planificación: avisar en Inicio de los encargos con retraso o ajustados.
- Planificación: un expediente repartido entre varias personas (hoy, un responsable por expediente).
- Coste hora: pasar `calc_coste_indirecto` a céntimos (hoy euros con decimales, calculados con `Decimal`).
- Festivos móviles (Semana Santa) al copiar de un año a otro: hoy se corrigen a mano.
