"""Esquema de la base de una entidad y sus migraciones.

Cada migración es una lista de sentencias SQL. La versión aplicada se guarda en
`metadatos.version_esquema`. Nunca se edita una migración ya publicada: los
cambios van en una migración nueva al final de la lista.

Convenciones:
- Identificadores de registro: texto (UUIDv7), para que dos equipos puedan crear
  registros sin conexión sin chocar al sincronizar.
- Importes: enteros en céntimos (`*_cent`). Nunca coma flotante.
- Fechas: texto ISO 8601 (AAAA-MM-DD, o con hora en UTC).
"""

from __future__ import annotations

import re

from .bd import ahora, nuevo_id, transaccion  # noqa: F401  (nuevo_id se reexporta)

_M1 = """
CREATE TABLE usuarios (
    id          TEXT PRIMARY KEY,
    nombre      TEXT NOT NULL,
    creado      TEXT NOT NULL
);

CREATE TABLE dispositivos (
    id          TEXT PRIMARY KEY,
    usuario_id  TEXT NOT NULL REFERENCES usuarios(id),
    nombre      TEXT NOT NULL,
    creado      TEXT NOT NULL
);

-- Clientes, proveedores, promotores... Una misma persona puede ser varias cosas.
CREATE TABLE terceros (
    id            TEXT PRIMARY KEY,
    codigo        TEXT,                        -- código heredado del Excel (C_001)
    tipo_persona  TEXT NOT NULL DEFAULT 'fisica'
                  CHECK (tipo_persona IN ('fisica', 'juridica')),
    nombre        TEXT NOT NULL,               -- nombre completo o razón social
    nif           TEXT,                        -- normalizado, sin guiones
    direccion     TEXT,
    cp            TEXT,
    municipio     TEXT,
    provincia     TEXT,
    pais          TEXT NOT NULL DEFAULT 'ES',
    telefono      TEXT,
    email         TEXT,
    notas         TEXT,
    es_cliente    INTEGER NOT NULL DEFAULT 0,
    es_proveedor  INTEGER NOT NULL DEFAULT 0,
    baja          INTEGER NOT NULL DEFAULT 0,
    creado        TEXT NOT NULL,
    modificado    TEXT NOT NULL
);
CREATE INDEX terceros_nif ON terceros(nif);
CREATE INDEX terceros_codigo ON terceros(codigo);
CREATE INDEX terceros_nombre ON terceros(nombre COLLATE NOCASE);

-- Catálogo de técnicos que firman (del estudio y colaboradores habituales).
CREATE TABLE tecnicos (
    id             TEXT PRIMARY KEY,
    tercero_id     TEXT REFERENCES terceros(id),  -- si además es tercero (factura, etc.)
    nombre         TEXT NOT NULL,
    nif            TEXT,
    titulacion     TEXT,                          -- Arquitecto, Arquitecto técnico...
    colegio        TEXT,                          -- COA Granada, COAAT...
    num_colegiado  TEXT,
    interno        INTEGER NOT NULL DEFAULT 0,    -- 1 = del estudio
    activo         INTEGER NOT NULL DEFAULT 1,
    creado         TEXT NOT NULL,
    modificado     TEXT NOT NULL
);

CREATE TABLE expedientes (
    id                 TEXT PRIMARY KEY,
    -- Sin UNIQUE: dos equipos sin conexión podrían usar el mismo código; la
    -- sincronización lo detecta y avisa (ver sincronizacion.codigos_duplicados).
    codigo             TEXT NOT NULL,             -- E25_001
    titulo             TEXT NOT NULL,
    tipo_encargo       TEXT,                      -- CEE_PISO, PROY_VIV...
    estado             TEXT NOT NULL DEFAULT 'presupuesto'
                       CHECK (estado IN ('presupuesto', 'encargo', 'terminado',
                                         'rechazado', 'archivado')),
    cliente_id         TEXT REFERENCES terceros(id),
    procedencia        TEXT,                      -- TECNOCASA, web, recomendación...
    fecha_alta         TEXT NOT NULL,
    fecha_visita       TEXT,
    importe_cent       INTEGER,                   -- precio presupuestado (IVA incl.)
    notas              TEXT,
    creado             TEXT NOT NULL,
    modificado         TEXT NOT NULL
);
CREATE INDEX expedientes_cliente ON expedientes(cliente_id);
CREATE INDEX expedientes_codigo ON expedientes(codigo);

-- Promotores y representantes de cada expediente (puede haber varios).
CREATE TABLE expediente_personas (
    expediente_id  TEXT NOT NULL REFERENCES expedientes(id),
    tercero_id     TEXT NOT NULL REFERENCES terceros(id),
    papel          TEXT NOT NULL CHECK (papel IN ('promotor', 'representante')),
    orden          INTEGER NOT NULL DEFAULT 1,
    PRIMARY KEY (expediente_id, tercero_id, papel)
);

-- Técnicos asignados a cada expediente con su papel.
CREATE TABLE expediente_tecnicos (
    expediente_id  TEXT NOT NULL REFERENCES expedientes(id),
    tecnico_id     TEXT NOT NULL REFERENCES tecnicos(id),
    papel          TEXT NOT NULL,   -- proyectista, director_obra, director_ejecucion,
                                    -- coordinador_seguridad, otro
    PRIMARY KEY (expediente_id, tecnico_id, papel)
);

-- Catálogo de campos de la ficha: el nombre fijo es el que usan las plantillas.
CREATE TABLE campos_ficha (
    campo          TEXT PRIMARY KEY,   -- emplazamiento.ref_catastral
    etiqueta       TEXT NOT NULL,
    bloque         TEXT NOT NULL,      -- emplazamiento, obra, urbanismo, propio
    tipo           TEXT NOT NULL CHECK (tipo IN ('texto', 'numero', 'importe', 'fecha', 'lista', 'si_no')),
    opciones       TEXT,               -- para 'lista': valores separados por '|'
    unidad         TEXT,               -- m², €, plantas...
    por_fase       INTEGER NOT NULL DEFAULT 0,  -- 1 = puede variar entre fases
    tipos_encargo  TEXT,               -- NULL = todos; si no, lista separada por '|'
    orden          INTEGER NOT NULL DEFAULT 0
);

-- Valores de la ficha. fase = '' para el valor general.
CREATE TABLE expediente_datos (
    expediente_id  TEXT NOT NULL REFERENCES expedientes(id),
    campo          TEXT NOT NULL REFERENCES campos_ficha(campo),
    fase           TEXT NOT NULL DEFAULT '',   -- '', basico, ejecucion, final_obra...
    valor          TEXT,
    modificado     TEXT NOT NULL,
    PRIMARY KEY (expediente_id, campo, fase)
);

-- Plan de cuentas (códigos compatibles con el PGC para poder activarlo después).
CREATE TABLE cuentas (
    codigo   TEXT PRIMARY KEY,
    nombre   TEXT NOT NULL,
    tipo     TEXT NOT NULL CHECK (tipo IN ('activo', 'pasivo', 'patrimonio', 'ingreso', 'gasto')),
    activa   INTEGER NOT NULL DEFAULT 1
);

-- Asientos y apuntes: solo se añaden. Una corrección es un asiento de anulación.
CREATE TABLE asientos (
    id              TEXT PRIMARY KEY,
    fecha           TEXT NOT NULL,
    concepto        TEXT NOT NULL,
    anula_a         TEXT REFERENCES asientos(id),
    origen          TEXT,           -- factura_emitida, banco, manual...
    origen_id       TEXT,
    usuario_id      TEXT,
    creado          TEXT NOT NULL
);
CREATE INDEX asientos_fecha ON asientos(fecha);
CREATE UNIQUE INDEX asientos_una_anulacion ON asientos(anula_a) WHERE anula_a IS NOT NULL;

CREATE TABLE apuntes (
    id              TEXT PRIMARY KEY,
    asiento_id      TEXT NOT NULL REFERENCES asientos(id),
    linea           INTEGER NOT NULL,
    cuenta          TEXT NOT NULL REFERENCES cuentas(codigo),
    debe_cent       INTEGER NOT NULL DEFAULT 0 CHECK (debe_cent >= 0),
    haber_cent      INTEGER NOT NULL DEFAULT 0 CHECK (haber_cent >= 0),
    tercero_id      TEXT REFERENCES terceros(id),
    expediente_id   TEXT REFERENCES expedientes(id),
    concepto        TEXT,
    CHECK ((debe_cent = 0) <> (haber_cent = 0)),
    UNIQUE (asiento_id, linea)
);
CREATE INDEX apuntes_cuenta ON apuntes(cuenta);
CREATE INDEX apuntes_expediente ON apuntes(expediente_id);

CREATE TRIGGER asientos_no_modificar BEFORE UPDATE ON asientos
BEGIN SELECT RAISE(ABORT, 'Los asientos no se modifican: registra un asiento de anulación.'); END;
CREATE TRIGGER asientos_no_borrar BEFORE DELETE ON asientos
BEGIN SELECT RAISE(ABORT, 'Los asientos no se borran: registra un asiento de anulación.'); END;
CREATE TRIGGER apuntes_no_modificar BEFORE UPDATE ON apuntes
BEGIN SELECT RAISE(ABORT, 'Los apuntes no se modifican: registra un asiento de anulación.'); END;
CREATE TRIGGER apuntes_no_borrar BEFORE DELETE ON apuntes
BEGIN SELECT RAISE(ABORT, 'Los apuntes no se borran: registra un asiento de anulación.'); END;
"""

# (campo, etiqueta, bloque, tipo, opciones, unidad, por_fase, orden)
CAMPOS_FICHA_INICIALES = [
    ("emplazamiento.direccion", "Dirección", "emplazamiento", "texto", None, None, 0, 10),
    ("emplazamiento.cp", "Código postal", "emplazamiento", "texto", None, None, 0, 20),
    ("emplazamiento.municipio", "Municipio", "emplazamiento", "texto", None, None, 0, 30),
    ("emplazamiento.provincia", "Provincia", "emplazamiento", "texto", None, None, 0, 40),
    ("emplazamiento.ref_catastral", "Referencia catastral", "emplazamiento", "texto", None, None, 0, 50),
    ("emplazamiento.utm_x", "Coordenada UTM X", "emplazamiento", "numero", None, "m", 0, 60),
    ("emplazamiento.utm_y", "Coordenada UTM Y", "emplazamiento", "numero", None, "m", 0, 70),
    ("obra.tipo_intervencion", "Tipo de intervención", "obra", "lista",
     "obra_nueva|ampliacion|reforma|rehabilitacion|demolicion|cambio_uso|legalizacion|otro", None, 0, 10),
    ("obra.uso", "Uso", "obra", "lista",
     "residencial|comercial|oficinas|industrial|dotacional|agricola|otro", None, 0, 20),
    ("obra.num_viviendas", "Número de viviendas", "obra", "numero", None, None, 1, 30),
    ("obra.plantas_sobre_rasante", "Plantas sobre rasante", "obra", "numero", None, "plantas", 1, 40),
    ("obra.plantas_bajo_rasante", "Plantas bajo rasante", "obra", "numero", None, "plantas", 1, 50),
    ("obra.sup_construida", "Superficie construida", "obra", "numero", None, "m²", 1, 60),
    ("obra.sup_util", "Superficie útil", "obra", "numero", None, "m²", 1, 70),
    ("obra.pem", "Presupuesto de ejecución material", "obra", "importe", None, "€", 1, 80),
    ("obra.plazo_meses", "Plazo de ejecución", "obra", "numero", None, "meses", 1, 90),
    ("urbanismo.clasificacion", "Clasificación del suelo", "urbanismo", "lista",
     "urbano_consolidado|urbano_no_consolidado|urbanizable|no_urbanizable", None, 0, 10),
    ("urbanismo.planeamiento", "Planeamiento vigente", "urbanismo", "texto", None, None, 0, 20),
    ("urbanismo.calificacion", "Calificación / ordenanza", "urbanismo", "texto", None, None, 0, 30),
    ("urbanismo.sup_parcela", "Superficie de parcela", "urbanismo", "numero", None, "m²", 0, 40),
]

# Plan de cuentas inicial, con códigos del PGC.
CUENTAS_INICIALES = [
    ("100", "Capital / fondo de la comunidad", "patrimonio"),
    ("129", "Resultado del ejercicio", "patrimonio"),
    ("216", "Mobiliario", "activo"),
    ("217", "Equipos para procesos de información", "activo"),
    ("2816", "Amortización acumulada de mobiliario", "activo"),
    ("2817", "Amortización acumulada de equipos informáticos", "activo"),
    ("400", "Proveedores", "pasivo"),
    ("410", "Acreedores por prestaciones de servicios", "pasivo"),
    ("430", "Clientes", "activo"),
    ("465", "Remuneraciones pendientes de pago", "pasivo"),
    ("4709", "HP deudora por devolución de impuestos", "activo"),
    ("472", "HP IVA soportado", "activo"),
    ("473", "HP retenciones y pagos a cuenta", "activo"),
    ("4751", "HP acreedora por retenciones practicadas", "pasivo"),
    ("4750", "HP acreedora por IVA", "pasivo"),
    ("476", "Organismos de la Seguridad Social, acreedores", "pasivo"),
    ("477", "HP IVA repercutido", "pasivo"),
    ("551", "Cuenta corriente con socios", "activo"),
    ("554", "Cuenta corriente con entidades vinculadas", "activo"),
    ("570", "Caja", "activo"),
    ("572", "Bancos", "activo"),
    ("600", "Compras", "gasto"),
    ("621", "Arrendamientos y cánones", "gasto"),
    ("622", "Reparaciones y conservación", "gasto"),
    ("623", "Servicios de profesionales independientes", "gasto"),
    ("624", "Transportes", "gasto"),
    ("625", "Primas de seguros", "gasto"),
    ("626", "Servicios bancarios", "gasto"),
    ("627", "Publicidad y relaciones públicas", "gasto"),
    ("628", "Suministros", "gasto"),
    ("629", "Otros servicios", "gasto"),
    ("631", "Otros tributos", "gasto"),
    ("640", "Sueldos y salarios", "gasto"),
    ("642", "Seguridad Social a cargo de la empresa", "gasto"),
    ("681", "Amortización del inmovilizado material", "gasto"),
    ("705", "Prestaciones de servicios", "ingreso"),
    ("759", "Ingresos por servicios diversos", "ingreso"),
    ("769", "Otros ingresos financieros", "ingreso"),
]


def _semillas_m1(con) -> None:
    con.executemany(
        "INSERT INTO campos_ficha (campo, etiqueta, bloque, tipo, opciones, unidad, por_fase, orden)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        CAMPOS_FICHA_INICIALES,
    )
    con.executemany("INSERT INTO cuentas (codigo, nombre, tipo) VALUES (?, ?, ?)", CUENTAS_INICIALES)


# Tablas internas de la sincronización (no se sincronizan ellas mismas).
_M2 = """
-- Cambios hechos en este equipo pendientes de pasar al diario.
CREATE TABLE sync_cambios (
    seq      INTEGER PRIMARY KEY AUTOINCREMENT,
    tabla    TEXT NOT NULL,
    op       TEXT NOT NULL CHECK (op IN ('alta', 'cambio', 'baja')),
    antes    TEXT,
    despues  TEXT
);

-- Versión (reloj) de cada campo de cada registro: gana el cambio más reciente.
-- columna = '*' marca un registro borrado.
CREATE TABLE sync_versiones (
    tabla    TEXT NOT NULL,
    pk       TEXT NOT NULL,
    columna  TEXT NOT NULL,
    hlc      TEXT NOT NULL,
    PRIMARY KEY (tabla, pk, columna)
);

-- Hasta dónde se ha leído cada diario.
CREATE TABLE sync_lecturas (
    archivo   TEXT PRIMARY KEY,   -- ruta relativa: usuario/dispositivo.cglog
    posicion  INTEGER NOT NULL
);

-- 1 mientras se aplican cambios recibidos, para no volver a capturarlos.
CREATE TABLE sync_control (
    id        INTEGER PRIMARY KEY CHECK (id = 1),
    aplicando INTEGER NOT NULL DEFAULT 0
);
INSERT INTO sync_control (id, aplicando) VALUES (1, 0);
"""

# Fase 2: calculadora de honorarios, presupuestos y horas.
_M3 = """
-- Parámetros de la calculadora por año (tarifa, km, RC, IVA, redondeo...).
CREATE TABLE calc_parametros (
    anio   INTEGER NOT NULL,
    clave  TEXT NOT NULL,
    valor  TEXT NOT NULL,
    PRIMARY KEY (anio, clave)
);

-- Coste hora del despacho: personal e indirectos, por año.
CREATE TABLE calc_coste_personal (
    id               TEXT PRIMARY KEY,
    anio             INTEGER NOT NULL,
    grupo            TEXT NOT NULL,
    coste_anual      REAL NOT NULL,
    jornada_h        REAL NOT NULL,
    pct_facturable   REAL NOT NULL,
    personas         REAL NOT NULL DEFAULT 1
);
CREATE TABLE calc_coste_indirecto (
    id            TEXT PRIMARY KEY,
    anio          INTEGER NOT NULL,
    concepto      TEXT NOT NULL,
    importe       REAL NOT NULL,
    periodicidad  TEXT NOT NULL CHECK (periodicidad IN ('mensual', 'trimestral', 'anual'))
);

CREATE TABLE tipos_encargo (
    codigo          TEXT PRIMARY KEY,           -- IEE_ITE, PROYECTO_DO...
    descripcion     TEXT NOT NULL,
    viajes_defecto  REAL NOT NULL DEFAULT 0,
    unidades        TEXT,                        -- qué son las «unidades»
    grupo_fases     TEXT NOT NULL DEFAULT 'TRABAJO',
    contraste       TEXT,
    activo          INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE fases_facturacion (
    grupo   TEXT NOT NULL,
    orden   INTEGER NOT NULL,
    nombre  TEXT NOT NULL,
    pct     REAL NOT NULL,
    PRIMARY KEY (grupo, orden)
);

-- Presupuestos: cada uno guarda los datos de entrada y el resultado congelado.
CREATE TABLE presupuestos (
    id               TEXT PRIMARY KEY,
    expediente_id    TEXT NOT NULL REFERENCES expedientes(id),
    version          INTEGER NOT NULL,
    fecha            TEXT NOT NULL,
    estado           TEXT NOT NULL DEFAULT 'borrador'
                     CHECK (estado IN ('borrador', 'enviado', 'aceptado', 'rechazado', 'sustituido')),
    validez_dias     INTEGER NOT NULL DEFAULT 30,
    fecha_envio      TEXT,
    fecha_respuesta  TEXT,
    responsable_id   TEXT REFERENCES personas_equipo(id),
    entrada          TEXT NOT NULL,     -- JSON con los datos de la calculadora
    resultado        TEXT NOT NULL,     -- JSON con el cálculo completo
    horas_total      REAL NOT NULL,
    base_cent        INTEGER NOT NULL,
    iva_cent         INTEGER NOT NULL,
    suplidos_cent    INTEGER NOT NULL DEFAULT 0,
    total_cent       INTEGER NOT NULL,
    notas            TEXT,
    creado           TEXT NOT NULL,
    modificado       TEXT NOT NULL
);
CREATE INDEX presupuestos_expediente ON presupuestos(expediente_id, version);
CREATE INDEX presupuestos_estado ON presupuestos(estado);

-- Hitos de facturación del presupuesto aceptado (se facturarán en la fase 5).
CREATE TABLE hitos_facturacion (
    id              TEXT PRIMARY KEY,
    expediente_id   TEXT NOT NULL REFERENCES expedientes(id),
    presupuesto_id  TEXT NOT NULL REFERENCES presupuestos(id),
    orden           INTEGER NOT NULL,
    nombre          TEXT NOT NULL,
    pct             REAL NOT NULL,
    importe_cent    INTEGER NOT NULL,
    estado          TEXT NOT NULL DEFAULT 'pendiente' CHECK (estado IN ('pendiente', 'facturado', 'anulado')),
    factura_ref     TEXT
);
CREATE INDEX hitos_expediente ON hitos_facturacion(expediente_id);

-- Equipo y partes de horas.
CREATE TABLE personas_equipo (
    id               TEXT PRIMARY KEY,
    nombre           TEXT NOT NULL,
    rol              TEXT,
    horas_semana     REAL NOT NULL DEFAULT 40,   -- horas facturables por semana
    coste_hora_cent  INTEGER,
    usuario_id       TEXT REFERENCES usuarios(id),
    activo           INTEGER NOT NULL DEFAULT 1,
    creado           TEXT NOT NULL
);

CREATE TABLE actividades (
    codigo       TEXT PRIMARY KEY,               -- GESTION, COMERCIAL, FORMACION
    descripcion  TEXT NOT NULL,
    activo       INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE partes_horas (
    id             TEXT PRIMARY KEY,
    fecha          TEXT NOT NULL,
    persona_id     TEXT NOT NULL REFERENCES personas_equipo(id),
    expediente_id  TEXT REFERENCES expedientes(id),
    actividad      TEXT REFERENCES actividades(codigo),
    tipo           TEXT NOT NULL CHECK (tipo IN ('TECNICO', 'IMPREVISTO', 'VIAJE', 'GESTION')),
    horas          REAL NOT NULL CHECK (horas > 0 AND horas <= 24),
    nota           TEXT,
    creado         TEXT NOT NULL,
    CHECK ((expediente_id IS NULL) <> (actividad IS NULL))
);
CREATE INDEX partes_expediente ON partes_horas(expediente_id);
CREATE INDEX partes_persona_fecha ON partes_horas(persona_id, fecha);
"""


def _semillas_m3(con) -> None:
    con.executemany(
        "INSERT INTO actividades (codigo, descripcion) VALUES (?, ?)",
        [
            ("GESTION", "Administración, facturas, correo general"),
            ("COMERCIAL", "Presupuestos, visitas comerciales, web"),
            ("FORMACION", "Cursos, jornadas, estudio de normativa"),
        ],
    )


# Documentos generados desde plantillas Word (presupuesto, hoja de encargo...).
_M4 = """
CREATE TABLE documentos (
    id              TEXT PRIMARY KEY,
    expediente_id   TEXT NOT NULL REFERENCES expedientes(id),
    presupuesto_id  TEXT REFERENCES presupuestos(id),
    plantilla       TEXT NOT NULL,      -- nombre del archivo de plantilla
    archivo         TEXT NOT NULL,      -- nombre del archivo generado (sin ruta)
    generado        TEXT NOT NULL,
    usuario_id      TEXT
);
CREATE INDEX documentos_expediente ON documentos(expediente_id);
"""

# Estimaciones de PEM (método del estudio) con su comparación con los colegios.
_M5 = """
CREATE TABLE pem_estimaciones (
    id             TEXT PRIMARY KEY,
    expediente_id  TEXT NOT NULL REFERENCES expedientes(id),
    fecha          TEXT NOT NULL,
    entrada        TEXT NOT NULL,
    resultado      TEXT NOT NULL,
    pem_cent       INTEGER NOT NULL,
    creado         TEXT NOT NULL
);
CREATE INDEX pem_estimaciones_expediente ON pem_estimaciones(expediente_id, creado);
"""

# Costes reales de obras (adjudicaciones, liquidaciones): fuente propia para el PEM.
_M6 = """
CREATE TABLE obras_coste (
    id             TEXT PRIMARY KEY,
    expediente_id  TEXT REFERENCES expedientes(id),
    fecha          TEXT NOT NULL,          -- AAAA-MM del precio (oferta, adjudicación o liquidación)
    codigo_ine     TEXT,                   -- municipio de la obra
    tipologia      TEXT NOT NULL,          -- claves de pem.TIPOLOGIAS
    calidad        TEXT NOT NULL CHECK (calidad IN ('basica', 'media', 'alta')),
    superficie     REAL NOT NULL CHECK (superficie > 0),
    importe_cent   INTEGER NOT NULL CHECK (importe_cent > 0),
    tipo_importe   TEXT NOT NULL CHECK (tipo_importe IN ('PEM', 'PEC', 'PEC_IVA')),
    iva_pct        REAL NOT NULL DEFAULT 10,
    origen         TEXT,                   -- oferta, adjudicación, liquidación...
    notas          TEXT,
    creado         TEXT NOT NULL
);
CREATE INDEX obras_coste_tipologia ON obras_coste(tipologia, calidad);
"""

# Categorías de encargo (desplegable del expediente) y categoría de cada expediente.
_M7 = """
CREATE TABLE categorias_encargo (
    codigo  TEXT PRIMARY KEY,               -- EDIFICACION, CEE, ITE_IEE...
    nombre  TEXT NOT NULL,                  -- lo que se ve en el desplegable
    orden   INTEGER NOT NULL DEFAULT 0,
    activa  INTEGER NOT NULL DEFAULT 1      -- 0 = ya no se ofrece al crear
);
ALTER TABLE expedientes ADD COLUMN categoria TEXT REFERENCES categorias_encargo(codigo);
CREATE INDEX expedientes_categoria ON expedientes(categoria);
"""


def _semillas_m7(con) -> None:
    from . import categorias

    categorias.sembrar(con)
    for id_e, tipo in con.execute("SELECT id, tipo_encargo FROM expedientes WHERE tipo_encargo IS NOT NULL").fetchall():
        con.execute("UPDATE expedientes SET categoria = ? WHERE id = ?", (categorias.de_tipo(tipo), id_e))


# Facturas proforma: sin validez fiscal (no son facturas Verifactu); se sustituyen por la
# factura que se emite en la aplicación de la AEAT y se conservan como control interno.
_M8 = """
CREATE TABLE proformas (
    id             TEXT PRIMARY KEY,
    expediente_id  TEXT NOT NULL REFERENCES expedientes(id),
    hito_id        TEXT REFERENCES hitos_facturacion(id),
    numero         TEXT NOT NULL,              -- PF26_001 (serie propia, nunca la de facturas)
    fecha          TEXT NOT NULL,
    concepto       TEXT NOT NULL,
    base_cent      INTEGER NOT NULL,
    iva_pct        REAL NOT NULL,
    iva_cent       INTEGER NOT NULL,
    suplidos_cent  INTEGER NOT NULL DEFAULT 0, -- tasas pagadas por cuenta del cliente (sin IVA)
    total_cent     INTEGER NOT NULL,
    estado         TEXT NOT NULL DEFAULT 'emitida' CHECK (estado IN ('emitida', 'facturada', 'anulada')),
    factura_ref    TEXT,                       -- número de la factura real que la sustituye
    notas          TEXT,
    creado         TEXT NOT NULL,
    modificado     TEXT NOT NULL
);
CREATE INDEX proformas_expediente ON proformas(expediente_id);
CREATE INDEX proformas_numero ON proformas(numero);
"""


# Contabilidad para no contables: «bolsas» (cuentas en lenguaje llano con sus palabras)
# y operaciones guiadas, cada una con el asiento de partida doble que genera.
_M9 = """
CREATE TABLE bolsas (
    codigo   TEXT PRIMARY KEY,          -- banco, clientes, socio_david...
    nombre   TEXT NOT NULL,             -- lo que se ve: «BBVA CEREN», «Clientes»
    clase    TEXT NOT NULL,             -- banco, clientes, suplidos, proveedores, socio, hacienda, gastos, ingresos, otros
    cuentas  TEXT NOT NULL,             -- prefijos de cuenta separados por '|' (gana el más largo)
    orden    INTEGER NOT NULL DEFAULT 0,
    activa   INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE operaciones (
    id             TEXT PRIMARY KEY,
    tipo           TEXT NOT NULL,       -- factura_emitida, cobro, gasto_factura...
    fecha          TEXT NOT NULL,
    concepto       TEXT NOT NULL,
    importe_cent   INTEGER NOT NULL,    -- importe principal (total a cobrar, a pagar, traspasado...)
    datos          TEXT NOT NULL,       -- lo escrito en el formulario (JSON)
    asiento_id     TEXT NOT NULL REFERENCES asientos(id),
    expediente_id  TEXT REFERENCES expedientes(id),
    tercero_id     TEXT REFERENCES terceros(id),
    referencia     TEXT,                -- nº de factura, trimestre...
    vinculo_id     TEXT REFERENCES operaciones(id),  -- factura que se cobra, gasto que se paga
    pendiente      INTEGER NOT NULL DEFAULT 0,       -- 1 = factura sin cobrar o gasto sin pagar al apuntarla
    grupo          TEXT,                -- grupo de gasto: comunes, arquitectura, exenta
    estado         TEXT NOT NULL DEFAULT 'activa' CHECK (estado IN ('activa', 'deshecha')),
    usuario_id     TEXT,
    creado         TEXT NOT NULL
);
CREATE INDEX operaciones_fecha ON operaciones(fecha);
CREATE INDEX operaciones_vinculo ON operaciones(vinculo_id);
CREATE INDEX operaciones_expediente ON operaciones(expediente_id);
"""


def _semillas_m9(con) -> None:
    from . import operaciones

    operaciones.sembrar(con)


# Participación de los socios, IVA desglosado por tipo (303, 390 y libros registro),
# bienes de inversión con su amortización y documento del presupuesto enviado.
_M10 = """
ALTER TABLE bolsas ADD COLUMN participacion TEXT;    -- % del socio en la comunidad («50»)

CREATE TABLE iva_lineas (
    id            TEXT PRIMARY KEY,
    operacion_id  TEXT NOT NULL REFERENCES operaciones(id),
    lado          TEXT NOT NULL CHECK (lado IN ('repercutido', 'soportado')),
    fecha         TEXT NOT NULL,
    base_cent     INTEGER NOT NULL,
    pct           TEXT NOT NULL,                     -- «21», «10», «4», «0»
    cuota_cent    INTEGER NOT NULL,
    deducible     INTEGER NOT NULL DEFAULT 1,
    inversion     INTEGER NOT NULL DEFAULT 0         -- 1 = bien de inversión (casillas propias del 303/390)
);
CREATE INDEX iva_lineas_operacion ON iva_lineas(operacion_id);
CREATE INDEX iva_lineas_fecha ON iva_lineas(fecha);

CREATE TABLE bienes (
    id            TEXT PRIMARY KEY,
    operacion_id  TEXT REFERENCES operaciones(id),   -- el gasto con el que se compró
    nombre        TEXT NOT NULL,
    cuenta        TEXT NOT NULL,                     -- 206, 214, 215, 216, 217
    fecha_alta    TEXT NOT NULL,                     -- puesta en funcionamiento
    valor_cent    INTEGER NOT NULL,                  -- lo que se amortiza (sin IVA deducible)
    pct_anual     TEXT NOT NULL,                     -- coeficiente anual («26»); «100» = escaso valor
    escaso_valor  INTEGER NOT NULL DEFAULT 0,
    fecha_baja    TEXT,
    estado        TEXT NOT NULL DEFAULT 'activo' CHECK (estado IN ('activo', 'baja', 'anulado')),
    notas         TEXT,
    creado        TEXT NOT NULL
);

ALTER TABLE presupuestos ADD COLUMN documento_enviado_id TEXT REFERENCES documentos(id);
"""


def _semillas_m10(con) -> None:
    from . import operaciones

    operaciones.sembrar(con)
    operaciones.rellenar_iva_lineas(con)


# Ejercicios: cierre manual (regularización a la 129 y reparto a los socios) y reapertura con motivo.
_M11 = """
CREATE TABLE ejercicios (
    anio        INTEGER PRIMARY KEY,
    estado      TEXT NOT NULL CHECK (estado IN ('abierto', 'cerrado')),
    modificado  TEXT NOT NULL
);

CREATE TABLE ejercicios_historial (
    id             TEXT PRIMARY KEY,
    anio           INTEGER NOT NULL,
    accion         TEXT NOT NULL CHECK (accion IN ('cierre', 'reapertura')),
    motivo         TEXT,
    resultado_cent INTEGER,
    usuario_id     TEXT,
    momento        TEXT NOT NULL
);
CREATE INDEX ejercicios_historial_anio ON ejercicios_historial(anio);
"""


def _semillas_m11(con) -> None:
    # Antes el cierre era un único año en metadatos («cerrado hasta»): pasa a la tabla.
    fila = con.execute("SELECT valor FROM metadatos WHERE clave = 'ejercicio_cerrado_hasta'").fetchone()
    if fila:
        con.execute("INSERT OR IGNORE INTO ejercicios (anio, estado, modificado) VALUES (?, 'cerrado', ?)",
                    (int(fila[0]), ahora()))


# Cuenta 118: gastos de CEREN que paga y asume un socio (aportación, no deuda).
def _semillas_m12(con) -> None:
    from . import operaciones

    operaciones.sembrar(con)


# Dos cuentas por socio: corriente (551x) y retribución y resultado (557x).
def _semillas_m13(con) -> None:
    from . import operaciones

    operaciones.separar_cuentas_socios(con)


# Cuenta de aportaciones de cada socio (118x): lo que paga de su bolsillo y CEREN no le devuelve.
_M14 = """
ALTER TABLE bolsas ADD COLUMN cuenta_aportaciones TEXT;
"""


def _semillas_m14(con) -> None:
    from . import operaciones

    operaciones.cuentas_aportaciones_socios(con)


# Fase 5: proformas con retención y enlazadas con su factura; cobro de una proforma como anticipo (438).
_M15 = """
ALTER TABLE proformas ADD COLUMN ret_pct REAL NOT NULL DEFAULT 0;
ALTER TABLE proformas ADD COLUMN ret_cent INTEGER NOT NULL DEFAULT 0;
ALTER TABLE proformas ADD COLUMN factura_op_id TEXT REFERENCES operaciones(id);
"""


def _semillas_m15(con) -> None:
    from . import operaciones

    operaciones.sembrar(con)
    # Los anticipos de clientes cuentan en la bolsa de clientes (rebajan lo que nos deben).
    con.execute("UPDATE bolsas SET cuentas = '430|438' WHERE codigo = 'clientes' AND cuentas = '430'")


# Clientes que exigen su número de pedido en la factura; la proforma lo lleva.
_M16 = """
ALTER TABLE terceros ADD COLUMN exige_pedido INTEGER NOT NULL DEFAULT 0;
ALTER TABLE proformas ADD COLUMN pedido TEXT;
"""


# Proforma desglosada en hasta 3 líneas (descripción e importe), para aclarar al cliente qué se le factura.
_M17 = """
ALTER TABLE proformas ADD COLUMN lineas TEXT;
"""


# Fase 6: facturas y tickets recibidos (bandeja), vivienda afecta de los socios y sus gastos.
_M18 = """
CREATE TABLE documentos_recibidos (
    id            TEXT PRIMARY KEY,
    hash          TEXT NOT NULL,              -- sha256 del archivo: evita duplicados
    nombre        TEXT NOT NULL,              -- nombre original
    ruta          TEXT NOT NULL,              -- relativa a la carpeta de recibidos de cada equipo
    tipo          TEXT NOT NULL DEFAULT 'factura' CHECK (tipo IN ('factura', 'ticket', 'vivienda')),
    estado        TEXT NOT NULL DEFAULT 'pendiente' CHECK (estado IN ('pendiente', 'validado', 'descartado')),
    origen        TEXT NOT NULL DEFAULT 'subido',   -- subido, entrada, correo...
    recibido      TEXT NOT NULL,
    lectura       TEXT,                       -- JSON: lo leído del documento (propuesta)
    operacion_id  TEXT REFERENCES operaciones(id),
    gasto_vivienda_id TEXT,
    validado_por  TEXT,
    validado_en   TEXT,
    notas         TEXT,
    modificado    TEXT NOT NULL
);
CREATE INDEX documentos_recibidos_hash ON documentos_recibidos(hash);
CREATE INDEX documentos_recibidos_estado ON documentos_recibidos(estado);

CREATE TABLE viviendas_afectas (
    id          TEXT PRIMARY KEY,
    socio       TEXT NOT NULL,                -- código de la bolsa del socio (socio_david)
    m2_total    REAL NOT NULL,
    m2_afectos  REAL NOT NULL,
    desde       TEXT NOT NULL,
    hasta       TEXT,
    notas       TEXT,
    creado      TEXT NOT NULL
);

CREATE TABLE gastos_vivienda (
    id              TEXT PRIMARY KEY,
    socio           TEXT NOT NULL,
    fecha           TEXT NOT NULL,
    concepto        TEXT NOT NULL,
    clase           TEXT NOT NULL CHECK (clase IN ('suministro', 'inmueble')),
    importe_cent    INTEGER NOT NULL,
    deducible_cent  INTEGER NOT NULL,
    documento_id    TEXT REFERENCES documentos_recibidos(id),
    estado          TEXT NOT NULL DEFAULT 'activo' CHECK (estado IN ('activo', 'anulado')),
    creado          TEXT NOT NULL
);
CREATE INDEX gastos_vivienda_socio ON gastos_vivienda(socio, fecha);
"""


def _semillas_m18(con) -> None:
    from . import operaciones

    operaciones.sembrar(con)


# Avisos de facturas recurrentes que faltan: los que se deciden ignorar.
_M19 = """
CREATE TABLE avisos_ignorados (
    clave    TEXT NOT NULL,
    periodo  TEXT NOT NULL,
    creado   TEXT NOT NULL,
    PRIMARY KEY (clave, periodo)
);
"""

_M20 = """
CREATE TABLE uso_lector (
    id              TEXT PRIMARY KEY,
    fecha           TEXT NOT NULL,
    documento_id    TEXT,
    forma           TEXT NOT NULL,          -- api | claude_code
    tokens_entrada  INTEGER NOT NULL DEFAULT 0,
    tokens_salida   INTEGER NOT NULL DEFAULT 0,
    coste_micro     INTEGER NOT NULL DEFAULT 0   -- millonésimas de dólar
);
"""

# Operaciones internacionales: régimen de cada línea de IVA (casillas del 303/390 y 349) y
# comprobaciones del NIF-IVA de los proveedores de la UE en VIES.
_M21 = """
ALTER TABLE iva_lineas ADD COLUMN regimen TEXT NOT NULL DEFAULT 'interior'
    CHECK (regimen IN ('interior', 'ue_bienes', 'ue_servicios', 'isp_extranjero', 'importacion'));

CREATE TABLE comprobaciones_vies (
    id          TEXT PRIMARY KEY,
    tercero_id  TEXT REFERENCES terceros(id),
    nif         TEXT NOT NULL,                 -- con prefijo del país: DE123456789
    fecha       TEXT NOT NULL,
    valido      INTEGER NOT NULL,
    nombre      TEXT,                          -- lo que devuelve VIES
    direccion   TEXT,
    respuesta   TEXT                           -- JSON completo, como prueba
);
CREATE INDEX comprobaciones_vies_nif ON comprobaciones_vies(nif, fecha);
"""

# Fase 7, bancos: extractos importados, sus movimientos, con qué operaciones se han apuntado y las
# reglas aprendidas para proponer la clasificación. El id de cada movimiento se deriva del banco y
# de su clave, así que dos equipos que importen el mismo extracto generan la misma fila.
_M22 = """
ALTER TABLE bolsas ADD COLUMN iban TEXT;            -- para reconocer el banco de cada extracto

CREATE TABLE extractos (
    id          TEXT PRIMARY KEY,
    banco       TEXT NOT NULL REFERENCES bolsas(codigo),
    nombre      TEXT NOT NULL,                     -- nombre del archivo subido
    ruta        TEXT,                              -- copia archivada (relativa a la carpeta de recibidos)
    formato     TEXT NOT NULL,                     -- norma43, bbva_historico, bbva_ultimos, arquia, excel
    desde       TEXT,
    hasta       TEXT,
    nuevos      INTEGER NOT NULL DEFAULT 0,
    repetidos   INTEGER NOT NULL DEFAULT 0,
    importado   TEXT NOT NULL
);

CREATE TABLE movimientos_banco (
    id            TEXT PRIMARY KEY,                -- derivado de banco + clave
    banco         TEXT NOT NULL REFERENCES bolsas(codigo),
    clave         TEXT NOT NULL,                   -- fecha|importe|orden del día con ese importe
    fecha         TEXT NOT NULL,                   -- fecha contable (de la operación)
    fecha_valor   TEXT,
    orden         INTEGER NOT NULL DEFAULT 0,      -- orden dentro del día, como en el extracto
    importe_cent  INTEGER NOT NULL,                -- + entra, − sale
    saldo_cent    INTEGER,                         -- saldo tras el movimiento, si el extracto lo trae
    concepto      TEXT,
    contraparte   TEXT,                            -- ordenante o beneficiario
    observaciones TEXT,
    codigo        TEXT,                            -- concepto del banco (Norma 43)
    referencia    TEXT,
    extracto_id   TEXT REFERENCES extractos(id),
    estado        TEXT NOT NULL DEFAULT 'pendiente' CHECK (estado IN ('pendiente', 'apuntado', 'ignorado')),
    nota          TEXT,
    creado        TEXT NOT NULL,
    modificado    TEXT NOT NULL
);
CREATE INDEX movimientos_banco_estado ON movimientos_banco(estado, banco, fecha);

CREATE TABLE movimiento_operaciones (
    movimiento_id  TEXT NOT NULL REFERENCES movimientos_banco(id),
    operacion_id   TEXT NOT NULL REFERENCES operaciones(id),
    PRIMARY KEY (movimiento_id, operacion_id)
);
CREATE INDEX movimiento_operaciones_op ON movimiento_operaciones(operacion_id);

CREATE TABLE reglas_banco (
    id          TEXT PRIMARY KEY,                  -- derivado del patrón y el sentido
    patron      TEXT NOT NULL,                     -- texto normalizado del ordenante o del concepto
    sentido     TEXT NOT NULL CHECK (sentido IN ('entra', 'sale')),
    tipo        TEXT NOT NULL,                     -- tipo de operación
    datos       TEXT NOT NULL,                     -- lo que se repite (proveedor, tipo de gasto, socio...)
    veces       INTEGER NOT NULL DEFAULT 1,
    modificado  TEXT NOT NULL
);
"""


# Fase 8, modelos: cada presentación (borrador autorizado y, después, presentado) con la copia fija
# de sus casillas. Una vez presentado, sus cuentas quedan bloqueadas en su periodo.
_M23 = """
ALTER TABLE bolsas ADD COLUMN nif TEXT;              -- NIF de cada socio (130, 184)
ALTER TABLE bolsas ADD COLUMN nombre_fiscal TEXT;    -- «Apellido1 Apellido2 Nombre»

CREATE TABLE presentaciones (
    id              TEXT PRIMARY KEY,
    modelo          TEXT NOT NULL,                     -- 303, 111, 349...
    ejercicio       INTEGER NOT NULL,
    periodo         TEXT NOT NULL,                     -- 1T..4T, 0A (anual)
    desde           TEXT NOT NULL,
    hasta           TEXT NOT NULL,
    cuentas         TEXT NOT NULL DEFAULT '',          -- prefijos que se bloquean al presentar: «472|477»
    estado          TEXT NOT NULL CHECK (estado IN ('autorizado', 'sustituido', 'presentado')),
    datos           TEXT NOT NULL,                     -- copia fija: casillas, registros, opciones (JSON)
    huella          TEXT NOT NULL,                     -- para saber si los datos han cambiado después
    autorizado_por  TEXT,
    autorizado_en   TEXT NOT NULL,
    justificante    TEXT,
    presentado_en   TEXT,
    operacion_id    TEXT REFERENCES operaciones(id),   -- el pago o la compensación apuntados
    notas           TEXT
);
CREATE INDEX presentaciones_modelo ON presentaciones(modelo, ejercicio, periodo, estado);
"""


# Domicilio fiscal de cada socio (modelo 184: domicilio y provincia del comunero)
_M24 = """
ALTER TABLE bolsas ADD COLUMN domicilio TEXT;
ALTER TABLE bolsas ADD COLUMN cp TEXT;
"""


# Rectificar lo presentado: se abre a propósito (con motivo), se corrige y se presenta la
# rectificativa, complementaria o sustitutiva, que guarda a cuál sustituye.
_M25 = """
ALTER TABLE presentaciones ADD COLUMN abierta INTEGER NOT NULL DEFAULT 0;   -- 1 = abierta para rectificar
ALTER TABLE presentaciones ADD COLUMN rectifica_a TEXT REFERENCES presentaciones(id);
ALTER TABLE presentaciones ADD COLUMN motivo_rectificacion TEXT;
"""


# Tipo de identificador del cliente o proveedor (nif, nif_iva, pasaporte, documento_pais,
# certificado_residencia, otro; ver nif.TIPOS_IDENTIFICADOR). NULL = sin identificador o sin saber.
_M26 = """
ALTER TABLE terceros ADD COLUMN tipo_identificador TEXT;
"""


def _semillas_m26(con) -> None:
    from . import nif as nifmod

    for id_t, nif, pais in con.execute("SELECT id, nif, pais FROM terceros WHERE nif IS NOT NULL AND nif <> ''").fetchall():
        try:
            tipo = nifmod.tipo_identificador(nifmod.validar(nif, pais))
        except nifmod.NifInvalido:
            tipo = None
        if tipo:
            con.execute("UPDATE terceros SET tipo_identificador = ? WHERE id = ?", (tipo, id_t))


# Cada tipo de encargo de la calculadora lleva a una forma de cálculo y pertenece a una categoría del
# expediente. Precio cerrado: importe fijo + importe por unidad (CEE de piso, tasaciones…).
_M27 = """
ALTER TABLE tipos_encargo ADD COLUMN metodo TEXT NOT NULL DEFAULT 'tareas'
    CHECK (metodo IN ('superficie', 'urbanismo', 'tareas', 'precio'));
ALTER TABLE tipos_encargo ADD COLUMN categoria TEXT REFERENCES categorias_encargo(codigo);
ALTER TABLE tipos_encargo ADD COLUMN documento_urbanismo TEXT;   -- clave de urbanismo.DOCUMENTOS
CREATE TABLE calc_precios (
    anio        INTEGER NOT NULL,
    tipo        TEXT NOT NULL REFERENCES tipos_encargo(codigo),
    fijo        REAL NOT NULL DEFAULT 0,      -- € de 2025 sin IVA (× factor de actualización)
    por_unidad  REAL NOT NULL DEFAULT 0,      -- € de 2025 sin IVA por cada unidad del tipo
    PRIMARY KEY (anio, tipo)
);
"""


# Fases de edificación que incluye cada tipo (JSON {fase: tanto por uno}); NULL = todas.
# Así «Dirección de obra» se abre solo con dirección y liquidación.
_M28 = """
ALTER TABLE tipos_encargo ADD COLUMN fases TEXT;
"""


# Catálogo de tareas: se eligen en cada presupuesto (con su cantidad); cada tipo de encargo propone
# unas marcadas. Sustituye a las tareas fijas por tipo.
_M29 = """
CREATE TABLE catalogo_tareas (
    id            TEXT PRIMARY KEY,
    categoria     TEXT REFERENCES categorias_encargo(codigo),   -- NULL = común a todas
    nombre        TEXT NOT NULL,
    unidad        TEXT NOT NULL DEFAULT '',     -- m², vivienda, visita… ('' = tarea fija)
    horas_fijas   REAL NOT NULL DEFAULT 0,
    horas_unidad  REAL NOT NULL DEFAULT 0,
    nota          TEXT,
    orden         INTEGER NOT NULL DEFAULT 0,
    activo        INTEGER NOT NULL DEFAULT 1
);
CREATE INDEX catalogo_tareas_categoria ON catalogo_tareas(categoria, orden);
CREATE TABLE tareas_sugeridas (
    tipo      TEXT NOT NULL REFERENCES tipos_encargo(codigo),
    tarea_id  TEXT NOT NULL REFERENCES catalogo_tareas(id),
    orden     INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (tipo, tarea_id)
);
"""


def _semillas_m29(con) -> None:
    """Quita las tablas que ya no crea ninguna migración (configuración antigua de la calculadora,
    que ahora está en el programa) y los parámetros que ya no existen, y pone la configuración
    inicial de la calculadora en lo que falte."""
    from . import calculadora

    creadas = {n for sql, _ in MIGRACIONES for n in re.findall(r"CREATE TABLE (\w+)", sql)}
    for nombre, in con.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall():
        if nombre not in creadas and nombre != "metadatos" and not nombre.startswith(("sqlite_", "sync_")):
            con.execute(f"DROP TABLE {nombre}")
    claves = ", ".join(f"'{c}'" for c in calculadora.PARAMETROS)
    # (los módulos del PEM, «pem_…», se guardan en la misma tabla y se conservan)
    con.execute(f"DELETE FROM calc_parametros WHERE clave NOT IN ({claves}) AND substr(clave, 1, 4) <> 'pem_'")
    calculadora.cargar_configuracion_inicial(con)   # solo lo que falte


# Horas por m² de las tareas de proyecto, calibradas para que una vivienda de 200 m² con dirección de
# obra (15 visitas) salga en unas 380 h. Solo se cambian las que siguen con el valor de partida.
_CALIBRADO_M30 = {
    "Toma de datos y levantamiento del estado actual": (0.01, 0.05),
    "Estudio previo / anteproyecto": (0.02, 0.12),
    "Proyecto básico": (0.05, 0.27),
    "Proyecto de ejecución (memoria, CTE, planos, detalles)": (0.1, 0.6),
    "Mediciones y presupuesto": (0.02, 0.12),
    "Estudio de seguridad y salud y gestión de residuos": (0.005, 0.03),
    "Certificado final, libro del edificio y liquidación": (0.005, 0.03),
    "Cambios del cliente durante el proyecto": (0.02, 0.1),
    "Modificados y soluciones en obra": (0.01, 0.05),
}


def _semillas_m30(con) -> None:
    from . import calculadora_inicial as ini

    for nombre, (antes, ahora) in _CALIBRADO_M30.items():
        con.execute("UPDATE catalogo_tareas SET horas_unidad = ? WHERE nombre = ? AND categoria = 'EDIFICACION'"
                    " AND unidad = 'm²' AND abs(horas_unidad - ?) < 1e-9", (ahora, nombre, antes))
    # tareas propuestas a los tipos de edificación que aún no proponen ninguna
    for tipo in ("PROYECTO_BASICO", "PROYECTO_BASICO_EJECUCION", "DIRECCION_OBRA", "LEGALIZACION"):
        if (not con.execute("SELECT 1 FROM tipos_encargo WHERE codigo = ?", (tipo,)).fetchone()
                or con.execute("SELECT 1 FROM tareas_sugeridas WHERE tipo = ?", (tipo,)).fetchone()):
            continue
        for orden, i in enumerate(ini.SUGERIDAS[tipo], start=1):
            fila = con.execute("SELECT id FROM catalogo_tareas WHERE nombre = ? AND activo = 1"
                               " AND categoria IS ? ORDER BY orden LIMIT 1",
                               (ini.TAREAS[i][1], ini.TAREAS[i][0])).fetchone()
            if fila:
                con.execute("INSERT OR IGNORE INTO tareas_sugeridas (tipo, tarea_id, orden) VALUES (?, ?, ?)",
                            (tipo, fila[0], orden))


# P2: usuarios con perfil, permisos por módulo, expedientes asignados e historial de cambios.
_M31 = """
ALTER TABLE usuarios ADD COLUMN perfil TEXT NOT NULL DEFAULT 'socio'
    CHECK (perfil IN ('socio', 'empleado', 'colaborador', 'asesoria'));
ALTER TABLE usuarios ADD COLUMN alcance TEXT NOT NULL DEFAULT 'todos' CHECK (alcance IN ('todos', 'asignados'));
ALTER TABLE usuarios ADD COLUMN activo INTEGER NOT NULL DEFAULT 1;
ALTER TABLE usuarios ADD COLUMN contrasena TEXT;
ALTER TABLE usuarios ADD COLUMN email TEXT;
CREATE TABLE usuario_permisos (
    usuario_id TEXT NOT NULL REFERENCES usuarios(id),
    modulo     TEXT NOT NULL,
    nivel      INTEGER NOT NULL CHECK (nivel IN (0, 1, 2)),
    PRIMARY KEY (usuario_id, modulo)
);
CREATE TABLE usuario_expedientes (
    usuario_id    TEXT NOT NULL REFERENCES usuarios(id),
    expediente_id TEXT NOT NULL REFERENCES expedientes(id),
    desde         TEXT NOT NULL,
    PRIMARY KEY (usuario_id, expediente_id)
);
CREATE INDEX usuario_expedientes_expediente ON usuario_expedientes(expediente_id);
ALTER TABLE sync_control ADD COLUMN usuario TEXT;
CREATE TABLE sync_historial (
    seq         INTEGER PRIMARY KEY AUTOINCREMENT,
    momento     TEXT NOT NULL,
    usuario     TEXT,
    dispositivo TEXT,
    tabla       TEXT NOT NULL,
    pk          TEXT NOT NULL,
    op          TEXT NOT NULL,
    antes       TEXT,
    despues     TEXT
);
CREATE INDEX sync_historial_fila ON sync_historial(tabla, pk);
CREATE INDEX sync_historial_momento ON sync_historial(momento);
CREATE TRIGGER historial_no_se_cambia BEFORE UPDATE ON sync_historial
BEGIN SELECT RAISE(ABORT, 'El historial de cambios no se puede modificar.'); END;
CREATE TRIGGER historial_no_se_borra BEFORE DELETE ON sync_historial
BEGIN SELECT RAISE(ABORT, 'El historial de cambios no se puede borrar.'); END;
"""


# P3: personas del estudio, disponibilidad, coste por persona y año, y planificación de expedientes.
_M32 = """
ALTER TABLE tecnicos ADD COLUMN persona_id TEXT REFERENCES personas_equipo(id);
CREATE TABLE festivos (
    fecha   TEXT PRIMARY KEY,
    nombre  TEXT NOT NULL
);
CREATE TABLE ausencias (
    id          TEXT PRIMARY KEY,
    persona_id  TEXT NOT NULL REFERENCES personas_equipo(id),
    desde       TEXT NOT NULL,
    hasta       TEXT NOT NULL,
    motivo      TEXT NOT NULL CHECK (motivo IN ('vacaciones', 'baja', 'formacion', 'otro')),
    nota        TEXT,
    CHECK (hasta >= desde)
);
CREATE INDEX ausencias_persona ON ausencias(persona_id, desde);
CREATE TABLE personas_coste (
    persona_id        TEXT NOT NULL REFERENCES personas_equipo(id),
    anio              INTEGER NOT NULL,
    coste_anual_cent  INTEGER NOT NULL CHECK (coste_anual_cent >= 0),
    jornada_h         REAL NOT NULL CHECK (jornada_h > 0),
    pct_facturable    REAL NOT NULL CHECK (pct_facturable > 0 AND pct_facturable <= 1),
    PRIMARY KEY (persona_id, anio)
);
ALTER TABLE expedientes ADD COLUMN responsable_id TEXT REFERENCES personas_equipo(id);
ALTER TABLE expedientes ADD COLUMN fecha_entrega TEXT;
ALTER TABLE expedientes ADD COLUMN fecha_entrega_inicial TEXT;
ALTER TABLE expedientes ADD COLUMN horas_faltan REAL;
ALTER TABLE expedientes ADD COLUMN horas_faltan_fecha TEXT;
ALTER TABLE expedientes ADD COLUMN plan_orden INTEGER;
ALTER TABLE expedientes ADD COLUMN plan_no_antes TEXT;
ALTER TABLE expedientes ADD COLUMN plan_horas_semana REAL;
ALTER TABLE expedientes ADD COLUMN plan_paralelo INTEGER NOT NULL DEFAULT 0;
"""


def _semillas_m32(con) -> None:
    """Enlaza cada técnico del estudio con la persona del equipo del mismo nombre, si solo hay una."""
    from .personas import normalizar_nombre

    personas: dict[str, list[str]] = {}
    for id_persona, nombre in con.execute("SELECT id, nombre FROM personas_equipo").fetchall():
        personas.setdefault(normalizar_nombre(nombre), []).append(id_persona)
    for id_tecnico, nombre in con.execute(
            "SELECT id, nombre FROM tecnicos WHERE interno = 1 AND persona_id IS NULL").fetchall():
        candidatas = personas.get(normalizar_nombre(nombre), [])
        if len(candidatas) == 1:
            con.execute("UPDATE tecnicos SET persona_id = ? WHERE id = ?", (candidatas[0], id_tecnico))


# P3B: ficha única con versiones, casillas de la ficha según la categoría y campos que ya no se piden.
_M33 = """
CREATE TABLE ficha_versiones (
    id             TEXT PRIMARY KEY,
    expediente_id  TEXT NOT NULL REFERENCES expedientes(id),
    version        INTEGER NOT NULL,
    fecha          TEXT NOT NULL,
    motivo         TEXT NOT NULL,
    datos          TEXT NOT NULL,     -- JSON {campo: valor} con todos los valores de ese momento
    creado         TEXT NOT NULL
);
CREATE INDEX ficha_versiones_expediente ON ficha_versiones(expediente_id, version);
ALTER TABLE campos_ficha ADD COLUMN activo INTEGER NOT NULL DEFAULT 1;
UPDATE campos_ficha SET activo = 0 WHERE campo IN ('emplazamiento.utm_x', 'emplazamiento.utm_y');
ALTER TABLE categorias_encargo ADD COLUMN con_promotor INTEGER NOT NULL DEFAULT 0;
ALTER TABLE categorias_encargo ADD COLUMN con_obra INTEGER NOT NULL DEFAULT 0;
ALTER TABLE categorias_encargo ADD COLUMN con_urbanismo INTEGER NOT NULL DEFAULT 0;
"""


def _semillas_m33(con) -> None:
    from .ficha import migrar_fases

    migrar_fases(con)


# P3B: perfiles de partida de empleado y colaborador (solo para quien seguía con los antiguos).
def _semillas_m34(con) -> None:
    from .usuarios import actualizar_perfiles_de_partida

    actualizar_perfiles_de_partida(con)


# P3C: superficies y usos del expediente (clasificación única) y módulos de PEM por año.
_M35 = """
CREATE TABLE tipologias_edificio (
    codigo       TEXT PRIMARY KEY,           -- VIV_UNI_AISLADA, LOCAL…
    nombre       TEXT NOT NULL,
    coeficiente  REAL NOT NULL DEFAULT 1,    -- sobre el módulo de la unifamiliar aislada
    orden        INTEGER NOT NULL DEFAULT 0,
    activa       INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE expediente_superficies (
    id                  TEXT PRIMARY KEY,
    expediente_id       TEXT NOT NULL REFERENCES expedientes(id),
    orden               INTEGER NOT NULL,
    tipologia           TEXT NOT NULL REFERENCES tipologias_edificio(codigo),
    clase               TEXT NOT NULL CHECK (clase IN ('distribuida', 'no_distribuida', 'porches', 'garaje',
                                                       'piscina', 'urbanizacion')),
    intervencion        TEXT NOT NULL CHECK (intervencion IN ('obra_nueva', 'ampliacion', 'reforma',
                                                              'rehabilitacion', 'demolicion')),
    grado               TEXT CHECK (grado IS NULL OR grado IN ('completa', 'instalaciones_acabados', 'acabados',
                                                                'energetica')),
    m2                  REAL NOT NULL CHECK (m2 > 0),
    concepto            TEXT,
    cerrado_tres_lados  INTEGER NOT NULL DEFAULT 0,
    revisar             INTEGER NOT NULL DEFAULT 0    -- 1 = la migración no supo clasificarla
);
CREATE INDEX expediente_superficies_expediente ON expediente_superficies(expediente_id, orden);
CREATE TABLE pem_modulos (
    anio         INTEGER NOT NULL,
    clase        TEXT NOT NULL,              -- las clases de superficie y «demolicion»
    modulo_cent  INTEGER NOT NULL CHECK (modulo_cent >= 0),   -- euros de 2025 (× factor del año)
    PRIMARY KEY (anio, clase)
);
INSERT INTO campos_ficha (campo, etiqueta, bloque, tipo, opciones, unidad, por_fase, orden)
VALUES ('obra.calidad', 'Calidad', 'obra', 'lista', 'basica|media|alta', NULL, 0, 25);
UPDATE campos_ficha SET activo = 0 WHERE campo IN ('obra.uso', 'obra.sup_construida');   -- salen de las superficies
"""


def _semillas_m35(con) -> None:
    from .superficies import migrar

    migrar(con)


# P3C: hitos con plazo, fecha prevista y horas; fases de edificación nuevas.
_M36 = """
ALTER TABLE hitos_facturacion ADD COLUMN depende_estudio INTEGER NOT NULL DEFAULT 1;
ALTER TABLE hitos_facturacion ADD COLUMN semanas REAL;
ALTER TABLE hitos_facturacion ADD COLUMN fecha_prevista TEXT;
ALTER TABLE hitos_facturacion ADD COLUMN horas REAL;
"""
_EDIF_ANTES_DE_P3C = [("Estudio previo", 0.05), ("Anteproyecto", 0.2), ("Proyecto básico", 0.15),
                      ("Proyecto de ejecución", 0.3), ("Dirección de obra", 0.25), ("Liquidación de obra", 0.05)]


def _semillas_m36(con) -> None:
    from . import calculadora_inicial as ini
    from .hitos import depende_del_estudio

    for id_h, nombre in con.execute("SELECT id, nombre FROM hitos_facturacion").fetchall():
        if not depende_del_estudio(nombre):
            con.execute("UPDATE hitos_facturacion SET depende_estudio = 0 WHERE id = ?", (id_h,))
    # Fases de edificación: solo si siguen las de partida (como M30).
    actuales = [(n, round(p, 6)) for n, p in con.execute(
        "SELECT nombre, pct FROM fases_facturacion WHERE grupo = 'EDIF' ORDER BY orden")]
    if actuales == [(n, round(p, 6)) for n, p in _EDIF_ANTES_DE_P3C]:
        con.execute("DELETE FROM fases_facturacion WHERE grupo = 'EDIF'")
        for i, (nombre, pct) in enumerate(ini.FASES_FACTURACION["EDIF"], start=1):
            con.execute("INSERT INTO fases_facturacion VALUES ('EDIF', ?, ?, ?)", (i, nombre, pct))


# P4: procedencias, bloc de notas, autopromoción y varios epígrafes del IAE y del CNAE.
_M37 = """
CREATE TABLE procedencias (
    codigo  TEXT PRIMARY KEY,
    nombre  TEXT NOT NULL,
    activa  INTEGER NOT NULL DEFAULT 1,
    orden   INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE notas_expediente (
    id             TEXT PRIMARY KEY,
    expediente_id  TEXT NOT NULL REFERENCES expedientes(id),
    fecha          TEXT NOT NULL,
    clase          TEXT NOT NULL CHECK (clase IN ('reunion', 'llamada', 'visita', 'correo', 'nota')),
    texto          TEXT NOT NULL DEFAULT '',
    resumen        TEXT,                  -- «Resumen de lo hablado» (audio), escrito a mano
    anulada        INTEGER NOT NULL DEFAULT 0,
    usuario_id     TEXT,
    creado         TEXT NOT NULL,
    modificado     TEXT NOT NULL
);
CREATE INDEX notas_expediente_fecha ON notas_expediente(expediente_id, fecha);
CREATE TABLE notas_adjuntos (
    id             TEXT PRIMARY KEY,
    nota_id        TEXT NOT NULL REFERENCES notas_expediente(id),
    archivo        TEXT NOT NULL,         -- nombre del archivo dentro de <carpeta del expediente>/Notas/
    clase          TEXT NOT NULL CHECK (clase IN ('imagen', 'audio', 'documento')),
    transcripcion  TEXT,
    creado         TEXT NOT NULL
);
CREATE INDEX notas_adjuntos_nota ON notas_adjuntos(nota_id);
CREATE TABLE autopromocion (
    id             TEXT PRIMARY KEY,
    expediente_id  TEXT NOT NULL REFERENCES expedientes(id),
    version        INTEGER NOT NULL,
    fecha          TEXT NOT NULL,
    datos          TEXT NOT NULL,         -- JSON con las partidas, porcentajes e importes
    creado         TEXT NOT NULL
);
CREATE INDEX autopromocion_expediente ON autopromocion(expediente_id, version);
CREATE TABLE actividades_estudio (
    id           TEXT PRIMARY KEY,
    clase        TEXT NOT NULL CHECK (clase IN ('iae', 'cnae')),
    codigo       TEXT NOT NULL,
    descripcion  TEXT,
    principal    INTEGER NOT NULL DEFAULT 0
);
"""


def _semillas_m37(con) -> None:
    from . import actividades_estudio, procedencias

    procedencias.migrar(con)
    actividades_estudio.migrar(con)


def _semillas_m27(con) -> None:
    from . import calculadora, calculadora_inicial, urbanismo

    for codigo, in con.execute("SELECT codigo FROM tipos_encargo").fetchall():
        categoria = calculadora.categoria_por_defecto(con, codigo)
        con.execute("UPDATE tipos_encargo SET categoria = ?, metodo = ?, documento_urbanismo = ? WHERE codigo = ?",
                    (categoria, calculadora.metodo_por_defecto(codigo, categoria), urbanismo.documento_de(codigo),
                     codigo))
        if codigo in calculadora_inicial.PRECIOS:
            fijo, por_unidad = calculadora_inicial.PRECIOS[codigo]
            con.execute("INSERT OR IGNORE INTO calc_precios (anio, tipo, fijo, por_unidad) VALUES (2025, ?, ?, ?)",
                        (codigo, float(fijo), float(por_unidad)))


def _semillas_m23(con) -> None:
    from . import operaciones

    operaciones.sembrar(con)      # cuenta 4700 (IVA a devolver)
    con.execute("UPDATE bolsas SET cuentas = cuentas || '|4700' WHERE codigo = 'hacienda_iva'"
                " AND '|' || cuentas || '|' NOT LIKE '%|4700|%'")


def _semillas_m22(con) -> None:
    from . import operaciones

    operaciones.sembrar(con)      # cuentas 668 y 768 (diferencias de cambio)


# P6: los datos iniciales de la calculadora pasan a id fijo (iguales en todos los equipos). Solo las filas que
# coinciden por su clave natural con la configuración inicial; las creadas por el usuario conservan su id.
def _semillas_m38(con) -> None:
    from . import calculadora as calc
    from . import calculadora_inicial as ini

    con.execute("PRAGMA defer_foreign_keys = ON")
    cambios: list[tuple[str, str, str]] = []      # (tabla, id antiguo, id fijo)
    for categoria, nombre, *_ in ini.TAREAS:
        fila = con.execute("SELECT id FROM catalogo_tareas WHERE nombre = ? AND (categoria IS ? OR categoria IS NULL)"
                           " ORDER BY categoria IS NULL, orden LIMIT 1", (nombre, categoria)).fetchone()
        if fila:
            cambios.append(("catalogo_tareas", fila[0], calc.id_tarea_inicial(categoria, nombre)))
    for tabla, campo, valores, funcion in (
        ("calc_coste_personal", "grupo", [c["grupo"] for c in ini.COSTE_PERSONAL], calc.id_coste_personal),
        ("calc_coste_indirecto", "concepto", [c["concepto"] for c in ini.COSTE_INDIRECTO], calc.id_coste_indirecto),
    ):
        for valor in valores:
            for id_viejo, anio in con.execute(f"SELECT id, anio FROM {tabla} WHERE {campo} = ?", (valor,)).fetchall():
                cambios.append((tabla, id_viejo, funcion(anio, valor)))
    for tabla, viejo, nuevo in cambios:
        if viejo == nuevo or con.execute(f"SELECT 1 FROM {tabla} WHERE id = ?", (nuevo,)).fetchone():
            continue
        con.execute(f"UPDATE {tabla} SET id = ? WHERE id = ?", (nuevo, viejo))
        if tabla == "catalogo_tareas":
            con.execute("UPDATE tareas_sugeridas SET tarea_id = ? WHERE tarea_id = ?", (nuevo, viejo))
            # los presupuestos guardan en su entrada el id de las tareas elegidas (un UUID no se repite)
            con.execute("UPDATE presupuestos SET entrada = replace(entrada, ?, ?) WHERE instr(entrada, ?) > 0",
                        (viejo, nuevo, viejo))


# P6: diario versión 2. Clave pública de firma de cada equipo, épocas de los compartimentos (y anuncio de los
# compartimentos de expediente que se van usando), lecturas encadenadas y avisos de la sincronización (locales).
# No hay compatibilidad con el diario versión 1: se olvida lo leído (cambian las rutas, con la generación).
_M39 = """
ALTER TABLE dispositivos ADD COLUMN clave_firma TEXT;
CREATE TABLE compartimento_epocas (
    compartimento  TEXT NOT NULL,     -- admin, mod:<módulo>, exp:<expediente>:<módulo>
    epoca          INTEGER NOT NULL,
    desde_hlc      TEXT NOT NULL,
    PRIMARY KEY (compartimento, epoca)
);
DELETE FROM sync_lecturas;
ALTER TABLE sync_lecturas ADD COLUMN seq INTEGER NOT NULL DEFAULT 0;
ALTER TABLE sync_lecturas ADD COLUMN hash TEXT NOT NULL DEFAULT '0000000000000000';
CREATE TABLE sync_avisos (
    id              INTEGER PRIMARY KEY,
    momento         TEXT NOT NULL,
    clase           TEXT NOT NULL CHECK (clase IN ('archivo', 'reloj', 'referencias', 'cruzado', 'ilegible')),
    texto           TEXT NOT NULL,
    archivo         TEXT,
    tabla           TEXT,
    pk              TEXT,
    campo           TEXT,
    valor_aqui      TEXT,
    valor_ganador   TEXT,
    usuario         TEXT,
    dispositivo     TEXT,
    hlc             TEXT,
    revisado        TEXT              -- cuándo lo dio por visto una persona
);
CREATE INDEX sync_avisos_pendientes ON sync_avisos(revisado, clase);
"""


# P6, parte B: equipos con acceso limitado (colaboradores).
# - `dispositivos`: activo, clave pública de recepción (X25519, para los paquetes de acceso) y quién lo aprobó.
# - `intercambios`: carpeta de intercambio de Dropbox de cada colaborador (decisión de David del 17/11/2026).
# - `accesos_periodos`: qué permisos y expedientes tenía cada usuario y desde/hasta cuándo (lo que escribe un
#   equipo limitado se valida con los permisos del momento del evento).
# - `expediente_contactos`: lo que ve un colaborador en lugar de la ficha de los clientes.
# - `claves_anteriores`: maestras anteriores a una rotación (para restaurar copias antiguas).
# Locales: orden de llegada de cada versión (para reenviar a los colaboradores lo nuevo, llegue cuando llegue),
# lo reenviado a cada colaborador y los paquetes escritos; los avisos admiten la clase «acceso».
_M40 = """
ALTER TABLE dispositivos ADD COLUMN activo INTEGER NOT NULL DEFAULT 1;
ALTER TABLE dispositivos ADD COLUMN clave_recepcion TEXT;
ALTER TABLE dispositivos ADD COLUMN aprobado_por TEXT;
ALTER TABLE dispositivos ADD COLUMN aprobado TEXT;
CREATE TABLE intercambios (
    usuario_id  TEXT PRIMARY KEY REFERENCES usuarios(id),
    carpeta     TEXT NOT NULL            -- nombre de la carpeta, al lado de la de sincronización
);
CREATE TABLE accesos_periodos (
    id          TEXT PRIMARY KEY,
    usuario_id  TEXT NOT NULL REFERENCES usuarios(id),
    desde       TEXT NOT NULL,
    hasta       TEXT,                    -- NULL: vigente
    activo      INTEGER NOT NULL,
    perfil      TEXT NOT NULL,
    niveles     TEXT NOT NULL,           -- JSON {módulo: nivel}
    expedientes TEXT                     -- JSON [ids] o NULL si ve todos
);
CREATE INDEX accesos_periodos_usuario ON accesos_periodos(usuario_id, desde);
CREATE TABLE expediente_contactos (
    id             TEXT PRIMARY KEY,
    expediente_id  TEXT NOT NULL REFERENCES expedientes(id),
    papel          TEXT NOT NULL,
    nombre         TEXT NOT NULL,
    telefono       TEXT,
    email          TEXT,
    orden          INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX expediente_contactos_expediente ON expediente_contactos(expediente_id);
CREATE TABLE claves_anteriores (
    generacion  INTEGER PRIMARY KEY,     -- generación en la que se usó
    huella      TEXT NOT NULL,
    clave       TEXT NOT NULL,           -- hex; la base va cifrada y en el diario solo viaja con la clave admin
    hasta       TEXT NOT NULL
);
ALTER TABLE sync_versiones ADD COLUMN orden INTEGER;
CREATE TABLE sync_contador (
    id  INTEGER PRIMARY KEY CHECK (id = 1),
    n   INTEGER NOT NULL
);
INSERT INTO sync_contador (id, n) SELECT 1, coalesce(max(rowid), 0) FROM sync_versiones;
UPDATE sync_versiones SET orden = rowid;
CREATE INDEX sync_versiones_orden ON sync_versiones(orden);
CREATE TRIGGER orden_versiones_alta AFTER INSERT ON sync_versiones
BEGIN
    UPDATE sync_contador SET n = n + 1 WHERE id = 1;
    UPDATE sync_versiones SET orden = (SELECT n FROM sync_contador WHERE id = 1) WHERE rowid = NEW.rowid;
END;
CREATE TRIGGER orden_versiones_cambio AFTER UPDATE OF hlc ON sync_versiones WHEN NEW.hlc IS NOT OLD.hlc
BEGIN
    UPDATE sync_contador SET n = n + 1 WHERE id = 1;
    UPDATE sync_versiones SET orden = (SELECT n FROM sync_contador WHERE id = 1) WHERE rowid = NEW.rowid;
END;
CREATE TABLE sync_reenvios (
    usuario     TEXT PRIMARY KEY,        -- colaborador al que se reenvía
    generacion  INTEGER NOT NULL,
    seq         INTEGER NOT NULL DEFAULT 0,
    hash        TEXT NOT NULL DEFAULT '0000000000000000',
    orden       INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE sync_reenvio_compartimentos (
    usuario        TEXT NOT NULL,
    compartimento  TEXT NOT NULL,
    PRIMARY KEY (usuario, compartimento)
);
CREATE TABLE sync_paquetes (
    destino  TEXT PRIMARY KEY,
    huella   TEXT NOT NULL
);
CREATE TABLE sync_avisos_nueva (
    id              INTEGER PRIMARY KEY,
    momento         TEXT NOT NULL,
    clase           TEXT NOT NULL CHECK (clase IN ('archivo', 'reloj', 'referencias', 'cruzado', 'ilegible',
                                                   'acceso')),
    texto           TEXT NOT NULL,
    archivo         TEXT,
    tabla           TEXT,
    pk              TEXT,
    campo           TEXT,
    valor_aqui      TEXT,
    valor_ganador   TEXT,
    usuario         TEXT,
    dispositivo     TEXT,
    hlc             TEXT,
    revisado        TEXT
);
INSERT INTO sync_avisos_nueva SELECT * FROM sync_avisos;
DROP TABLE sync_avisos;
ALTER TABLE sync_avisos_nueva RENAME TO sync_avisos;
CREATE INDEX sync_avisos_pendientes ON sync_avisos(revisado, clase);
"""


def _semillas_m40(con) -> None:
    """Un periodo de acceso abierto para cada usuario que ya existe (desde que se creó)."""
    from . import sync_accesos

    for (usuario,) in con.execute("SELECT id FROM usuarios").fetchall():
        sync_accesos.anotar_periodo(con, usuario, desde="0000-00-00T00:00:00+00:00")


# P17: agenda y dietario. Las fechas de otros módulos no se copian aquí: se leen de su tabla cada vez.
_M41 = """
CREATE TABLE agenda_eventos (
    id            TEXT PRIMARY KEY,
    clase         TEXT NOT NULL CHECK (clase IN ('reunion', 'visita', 'llamada', 'tarea', 'recordatorio', 'formacion',
                                                 'otro')),
    titulo        TEXT NOT NULL,
    fecha         TEXT NOT NULL,
    fecha_fin     TEXT,
    hora_inicio   TEXT,
    hora_fin      TEXT,
    lugar         TEXT,
    nota          TEXT,
    expediente_id TEXT REFERENCES expedientes(id),
    tercero_id    TEXT REFERENCES terceros(id),
    con_quien     TEXT,
    visibilidad   TEXT NOT NULL DEFAULT 'estudio' CHECK (visibilidad IN ('privado', 'participantes', 'estudio')),
    repeticion    TEXT NOT NULL DEFAULT '' CHECK (repeticion IN ('', 'semanal', 'mensual', 'anual')),
    repite_hasta  TEXT,
    aviso_dias    INTEGER NOT NULL DEFAULT 0 CHECK (aviso_dias >= 0),
    estado        TEXT NOT NULL DEFAULT 'pendiente' CHECK (estado IN ('pendiente', 'hecha', 'anulada')),
    usuario_id    TEXT NOT NULL,
    creado        TEXT NOT NULL,
    modificado    TEXT NOT NULL
);
CREATE INDEX agenda_eventos_fecha ON agenda_eventos(fecha);
CREATE INDEX agenda_eventos_expediente ON agenda_eventos(expediente_id);
CREATE TABLE agenda_participantes (
    evento_id  TEXT NOT NULL REFERENCES agenda_eventos(id),
    persona_id TEXT NOT NULL REFERENCES personas_equipo(id),
    PRIMARY KEY (evento_id, persona_id)
);
CREATE TABLE agenda_excepciones (
    evento_id         TEXT NOT NULL REFERENCES agenda_eventos(id),
    fecha             TEXT NOT NULL,
    anulada           INTEGER NOT NULL DEFAULT 0,
    nueva_fecha       TEXT,
    nueva_hora_inicio TEXT,
    nueva_hora_fin    TEXT,
    nota              TEXT,
    PRIMARY KEY (evento_id, fecha)
);
CREATE TABLE agenda_notas_dia (
    usuario_id TEXT NOT NULL,
    fecha      TEXT NOT NULL,
    texto      TEXT NOT NULL,
    modificado TEXT NOT NULL,
    PRIMARY KEY (usuario_id, fecha)
);
CREATE TABLE agenda_preferencias (
    usuario_id TEXT PRIMARY KEY,
    filtros    TEXT NOT NULL
);
CREATE TABLE agenda_calendario_fiscal (
    anio    INTEGER NOT NULL,
    modelo  TEXT NOT NULL,
    periodo TEXT NOT NULL,
    fecha   TEXT NOT NULL,
    PRIMARY KEY (anio, modelo, periodo)
);
"""


# P17 (David, 18/11/2026): la nota del día es personal, pero se puede compartir con el resto del estudio; y el último
# día para domiciliar el pago de cada modelo (vacío = no se domicilia).
_M42 = """
ALTER TABLE agenda_notas_dia ADD COLUMN compartida INTEGER NOT NULL DEFAULT 0;
ALTER TABLE agenda_calendario_fiscal ADD COLUMN domiciliacion TEXT;
"""



# P7: tipo de gasto «Vehículo» (cuenta 6295).
def _semillas_m43(con) -> None:
    from . import operaciones

    operaciones.sembrar(con)


# P7: los recibos de la vivienda se marcan «de un socio» (de cuál) en la bandeja de recibidos; los ya anotados toman
# el socio de su gasto de la vivienda.
_M44 = """
ALTER TABLE documentos_recibidos ADD COLUMN socio TEXT;
UPDATE documentos_recibidos SET socio = (SELECT g.socio FROM gastos_vivienda g WHERE g.id = gasto_vivienda_id)
 WHERE gasto_vivienda_id IS NOT NULL;
"""


# P7: cuándo se aceptó el encargo y cuándo terminó (clientes activos de cada año). Los expedientes que ya existen:
# el encargo, con la fecha de respuesta del presupuesto aceptado y, si no hay, la de alta (los archivados sin
# presupuesto aceptado no se sabe si llegaron a encargo: se quedan sin fecha); el fin, con su última modificación.
_M45 = """
ALTER TABLE expedientes ADD COLUMN fecha_encargo TEXT;
ALTER TABLE expedientes ADD COLUMN fecha_fin TEXT;
UPDATE expedientes SET fecha_encargo = COALESCE(
    (SELECT MAX(p.fecha_respuesta) FROM presupuestos p WHERE p.expediente_id = expedientes.id AND p.estado = 'aceptado'),
    CASE WHEN estado IN ('encargo', 'terminado') THEN fecha_alta END)
 WHERE estado IN ('encargo', 'terminado', 'archivado');
UPDATE expedientes SET fecha_fin = substr(modificado, 1, 10)
 WHERE estado IN ('terminado', 'archivado') AND fecha_encargo IS NOT NULL;
"""


# P7: tipos de operación que faltan. Las líneas de IVA de una factura rectificativa se marcan (van a las casillas de
# modificación de bases y cuotas o de rectificación de deducciones); préstamos recibidos; cuentas nuevas.
_M46 = """
ALTER TABLE iva_lineas ADD COLUMN rectificacion INTEGER NOT NULL DEFAULT 0;
CREATE TABLE prestamos (
    id           TEXT PRIMARY KEY,
    operacion_id TEXT REFERENCES operaciones(id),     -- la operación con la que se recibió
    nombre       TEXT NOT NULL,
    banco        TEXT NOT NULL,                       -- bolsa del banco en que entró
    fecha        TEXT NOT NULL,
    capital_cent INTEGER NOT NULL,
    cuenta       TEXT NOT NULL,                       -- 170 (largo plazo) o 520 (corto plazo)
    estado       TEXT NOT NULL DEFAULT 'vivo' CHECK (estado IN ('vivo', 'anulado'))
);
"""


def _semillas_m46(con) -> None:
    from . import operaciones

    operaciones.sembrar(con)


# P7 (petición de David): remesas de cobro por domiciliación. IBAN y mandato SEPA de cada cliente; remesas con su
# clase (cobro; P11 añadirá las de pago) y sus líneas.
_M47 = """
ALTER TABLE terceros ADD COLUMN iban TEXT;
ALTER TABLE terceros ADD COLUMN mandato_ref TEXT;
ALTER TABLE terceros ADD COLUMN mandato_fecha TEXT;
CREATE TABLE remesas (
    id           TEXT PRIMARY KEY,
    clase        TEXT NOT NULL CHECK (clase IN ('cobro', 'pago')),
    fecha_cargo  TEXT NOT NULL,                  -- cobros: fecha de cargo; pagos: de ejecución
    banco        TEXT NOT NULL,                  -- bolsa del banco de abono o de cargo
    estado       TEXT NOT NULL DEFAULT 'preparada' CHECK (estado IN ('preparada', 'anulada')),
    mensaje_id   TEXT NOT NULL,
    archivo      TEXT NOT NULL,                  -- nombre del archivo en la carpeta de exportaciones de ese equipo
    n            INTEGER NOT NULL,
    total_cent   INTEGER NOT NULL,
    creado       TEXT NOT NULL
);
CREATE TABLE remesa_lineas (
    id            TEXT PRIMARY KEY,
    remesa_id     TEXT NOT NULL REFERENCES remesas(id),
    operacion_id  TEXT NOT NULL REFERENCES operaciones(id),
    tercero_id    TEXT REFERENCES terceros(id),
    importe_cent  INTEGER NOT NULL,
    referencia    TEXT NOT NULL,
    mandato_ref   TEXT,
    mandato_fecha TEXT,
    iban          TEXT NOT NULL
);
CREATE INDEX remesa_lineas_remesa ON remesa_lineas(remesa_id);
"""


# P10: vencimientos y reclamación de cobros. Días de pago de cada cliente o proveedor (vacío = 30); reclamaciones
# hechas y sus plantillas (una fila por nivel; sin fila, la de CerenGEST).
_M48 = """
ALTER TABLE terceros ADD COLUMN dias_pago INTEGER;
CREATE TABLE reclamaciones (
    id            TEXT PRIMARY KEY,
    operacion_id  TEXT NOT NULL REFERENCES operaciones(id),
    fecha         TEXT NOT NULL,
    nivel         INTEGER NOT NULL CHECK (nivel IN (1, 2, 3)),
    nota          TEXT,
    usuario_id    TEXT,
    creado        TEXT NOT NULL
);
CREATE INDEX reclamaciones_operacion ON reclamaciones(operacion_id);
CREATE TABLE reclamacion_plantillas (
    nivel       TEXT PRIMARY KEY CHECK (nivel IN ('1', '2', '3')),
    asunto      TEXT NOT NULL,
    cuerpo      TEXT NOT NULL,
    modificado  TEXT NOT NULL
);
"""


# P11: tesorería y presupuesto anual. Ajustes de la previsión (colchón, retiradas habituales de los socios) y el
# presupuesto de cada año por tipo de gasto o de ingreso (id fijo «año:tipo», igual en todos los equipos).
_M49 = """
CREATE TABLE tesoreria_ajustes (
    clave       TEXT PRIMARY KEY CHECK (clave IN ('colchon_cent', 'retiradas_mes_cent')),
    valor       INTEGER,
    modificado  TEXT NOT NULL
);
CREATE TABLE presupuesto_anual (
    id            TEXT PRIMARY KEY,               -- «2027:628»
    anio          INTEGER NOT NULL,
    tipo          TEXT NOT NULL,                  -- cuenta del tipo de gasto o de ingreso (628, 705…)
    importe_cent  INTEGER NOT NULL,
    modificado    TEXT NOT NULL,
    UNIQUE (anio, tipo)
);
"""


# P13: personal (módulo «personal», solo socios), registro de jornada que no admite cambios ni borrados (se corrige
# con una fila nueva que sustituye a la anterior), consentimientos y plazos de conservación (protección de datos),
# y terceros anonimizados (no se borran).
_M50 = """
CREATE TABLE empleados (
    id                    TEXT PRIMARY KEY,
    persona_id            TEXT NOT NULL UNIQUE REFERENCES personas_equipo(id),
    clase                 TEXT NOT NULL DEFAULT 'empleado' CHECK (clase IN ('empleado', 'becario')),
    nombre_fiscal         TEXT,                          -- apellidos y nombre, como en el DNI
    nif                   TEXT,
    nss                   TEXT,                          -- número de afiliación a la Seguridad Social
    anio_nacimiento       INTEGER,
    situacion_familiar    INTEGER NOT NULL DEFAULT 3 CHECK (situacion_familiar IN (1, 2, 3)),   -- modelo 190
    cp                    TEXT,
    fecha_alta            TEXT NOT NULL,
    fecha_baja            TEXT,
    contrato              INTEGER NOT NULL DEFAULT 1 CHECK (contrato IN (1, 2)),   -- 190: general / menos de un año
    convenio              TEXT,
    categoria             TEXT,
    grupo_cotizacion      INTEGER CHECK (grupo_cotizacion BETWEEN 1 AND 11),
    jornada_horas_semana  REAL,
    salario_anual_cent    INTEGER,
    practicas_remuneradas INTEGER NOT NULL DEFAULT 0,
    contrato_archivo      TEXT,                          -- en la carpeta de personal de este equipo
    notas                 TEXT,
    creado                TEXT NOT NULL,
    modificado            TEXT NOT NULL
);
CREATE TABLE practicas_dias (
    id           TEXT PRIMARY KEY,                       -- «<empleado>:2026-11»
    empleado_id  TEXT NOT NULL REFERENCES empleados(id),
    mes          TEXT NOT NULL,
    dias         INTEGER NOT NULL CHECK (dias BETWEEN 0 AND 31),
    modificado   TEXT NOT NULL
);
CREATE TABLE jornadas (
    id           TEXT PRIMARY KEY,
    empleado_id  TEXT NOT NULL REFERENCES empleados(id),
    fecha        TEXT NOT NULL,
    entrada      TEXT NOT NULL,                          -- HH:MM
    salida       TEXT,                                   -- vacía mientras está dentro
    pausa_min    INTEGER NOT NULL DEFAULT 0,
    nota         TEXT,
    sustituye_a  TEXT REFERENCES jornadas(id),           -- corrección: esta fila sustituye a otra
    motivo       TEXT,                                   -- por qué se corrige
    usuario_id   TEXT,
    creado       TEXT NOT NULL
);
CREATE INDEX jornadas_empleado ON jornadas(empleado_id, fecha);
CREATE TRIGGER jornadas_no_modificar BEFORE UPDATE ON jornadas
BEGIN SELECT RAISE(ABORT, 'El registro de jornada no se modifica: se corrige con una fila nueva.'); END;
CREATE TRIGGER jornadas_no_borrar BEFORE DELETE ON jornadas
BEGIN SELECT RAISE(ABORT, 'El registro de jornada no se borra (hay que conservarlo cuatro años).'); END;
CREATE TABLE consentimientos (
    id          TEXT PRIMARY KEY,
    tercero_id  TEXT NOT NULL REFERENCES terceros(id),
    fecha       TEXT NOT NULL,
    clase       TEXT NOT NULL CHECK (clase IN ('informacion', 'hoja_encargo', 'comunicaciones', 'imagenes', 'otro')),
    documento   TEXT,
    nota        TEXT,
    creado      TEXT NOT NULL
);
CREATE INDEX consentimientos_tercero ON consentimientos(tercero_id);
CREATE TABLE conservacion_plazos (
    clase       TEXT PRIMARY KEY CHECK (clase IN ('contabilidad', 'obra', 'presupuestos', 'personal')),
    anios       INTEGER NOT NULL CHECK (anios BETWEEN 1 AND 50),
    modificado  TEXT NOT NULL
);
ALTER TABLE terceros ADD COLUMN anonimizado TEXT;
"""


# P13 (corrección de David): el registro de jornada no es un dato de personal sino de horas, como los partes: cuelga de
# la persona del estudio y va en el compartimento «horas», para que cada empleado fiche desde su equipo sin la clave
# de personal. Quién ficha (y hasta cuándo) se marca en la persona del estudio, sin ningún dato sensible.
_M51 = """
ALTER TABLE personas_equipo ADD COLUMN ficha_jornada INTEGER NOT NULL DEFAULT 0;
ALTER TABLE personas_equipo ADD COLUMN ficha_hasta TEXT;
CREATE TABLE jornadas_nueva (
    id           TEXT PRIMARY KEY,
    persona_id   TEXT NOT NULL REFERENCES personas_equipo(id),
    fecha        TEXT NOT NULL,
    entrada      TEXT NOT NULL,
    salida       TEXT,
    pausa_min    INTEGER NOT NULL DEFAULT 0,
    nota         TEXT,
    sustituye_a  TEXT REFERENCES jornadas_nueva(id),
    motivo       TEXT,
    usuario_id   TEXT,
    creado       TEXT NOT NULL
);
INSERT INTO jornadas_nueva (id, persona_id, fecha, entrada, salida, pausa_min, nota, sustituye_a, motivo, usuario_id,
                            creado)
    SELECT j.id, e.persona_id, j.fecha, j.entrada, j.salida, j.pausa_min, j.nota, j.sustituye_a, j.motivo, j.usuario_id,
           j.creado FROM jornadas j JOIN empleados e ON e.id = j.empleado_id ORDER BY j.creado, j.rowid;
DROP TABLE jornadas;
ALTER TABLE jornadas_nueva RENAME TO jornadas;
CREATE INDEX jornadas_persona ON jornadas(persona_id, fecha);
CREATE TRIGGER jornadas_no_modificar BEFORE UPDATE ON jornadas
BEGIN SELECT RAISE(ABORT, 'El registro de jornada no se modifica: se corrige con una fila nueva.'); END;
CREATE TRIGGER jornadas_no_borrar BEFORE DELETE ON jornadas
BEGIN SELECT RAISE(ABORT, 'El registro de jornada no se borra (hay que conservarlo cuatro años).'); END;
UPDATE personas_equipo SET ficha_jornada = 1,
       ficha_hasta = (SELECT e.fecha_baja FROM empleados e WHERE e.persona_id = personas_equipo.id)
 WHERE id IN (SELECT persona_id FROM empleados WHERE clase = 'empleado');
"""


# P13B: cálculo de nóminas. Tablas por año, editables y con su fuente (parámetros de cotización e IRPF, convenios y
# sus niveles), y en la ficha del trabajador el convenio y nivel, las pagas y los datos del modelo 145. Todo en el
# compartimento «personal». La nómina calculada se guarda en la operación «Nómina del mes» (datos.calculo).
_M52 = """
CREATE TABLE nomina_parametros (
    id          TEXT PRIMARY KEY,                       -- «2026:cc_empresa»; año 0 = datos fijos (CCC, autorizado RED)
    anio        INTEGER NOT NULL,
    clave       TEXT NOT NULL,
    valor       TEXT NOT NULL,
    fuente      TEXT,
    estado      TEXT NOT NULL DEFAULT 'vigente' CHECK (estado IN ('vigente', 'revisar', 'pendiente')),
    modificado  TEXT NOT NULL
);
CREATE TABLE convenios (
    id                 TEXT PRIMARY KEY,
    nombre             TEXT NOT NULL,
    codigo             TEXT,                             -- código del registro de convenios
    ambito             TEXT,
    pagas_extra        INTEGER NOT NULL DEFAULT 2,
    meses_pagas        TEXT NOT NULL DEFAULT '07,12',
    devengo_pagas      TEXT NOT NULL DEFAULT 'semestral' CHECK (devengo_pagas IN ('semestral', 'anual')),
    horas_semana       REAL NOT NULL DEFAULT 40,         -- jornada completa, para el coeficiente de tiempo parcial
    jornada_anual      REAL,
    plus_convenio_pct  REAL,                             -- % del salario anual (oficinas de Salamanca)
    estado             TEXT NOT NULL DEFAULT 'vigente' CHECK (estado IN ('vigente', 'revisar', 'pendiente')),
    fuente             TEXT,
    notas              TEXT,
    modificado         TEXT NOT NULL
);
CREATE TABLE convenio_tablas (
    id               TEXT PRIMARY KEY,                   -- «ingenieria:2026:1»
    convenio_id      TEXT NOT NULL REFERENCES convenios(id),
    anio             INTEGER NOT NULL,
    nivel            TEXT NOT NULL,
    descripcion      TEXT,
    orden            INTEGER NOT NULL DEFAULT 0,
    base_mes_cent    INTEGER,
    base_dia_cent    INTEGER,
    plus_anual_cent  INTEGER,                            -- plus de convenio al año, en 12 meses
    paga_extra_cent  INTEGER,                            -- cada paga extra; si falta, el salario del mes
    vacaciones_cent  INTEGER,
    plus_mes_cent    INTEGER,                            -- pluses fijos al mes (actividad, transporte…)
    plus_dia_cent    INTEGER,                            -- pluses por día trabajado
    fuente           TEXT,
    estado           TEXT NOT NULL DEFAULT 'vigente' CHECK (estado IN ('vigente', 'revisar', 'pendiente')),
    modificado       TEXT NOT NULL
);
CREATE INDEX convenio_tablas_anio ON convenio_tablas(convenio_id, anio);
ALTER TABLE empleados ADD COLUMN convenio_id TEXT REFERENCES convenios(id);
ALTER TABLE empleados ADD COLUMN nivel TEXT;
ALTER TABLE empleados ADD COLUMN por_dias INTEGER NOT NULL DEFAULT 0;          -- salario diario (construcción)
ALTER TABLE empleados ADD COLUMN prorrata_pagas INTEGER NOT NULL DEFAULT 0;
ALTER TABLE empleados ADD COLUMN temporal INTEGER NOT NULL DEFAULT 0;          -- contrato temporal (desempleo)
ALTER TABLE empleados ADD COLUMN complemento_mes_cent INTEGER;                 -- mejora voluntaria, antigüedad…
ALTER TABLE empleados ADD COLUMN datos_145 TEXT;                               -- JSON: descendientes, ascendientes…
ALTER TABLE empleados ADD COLUMN fecha_145 TEXT;
"""


def _semillas_m52(con) -> None:
    from .nominas_tablas import cargar_referencia

    cargar_referencia(con)


# P8: carpeta de cada expediente (ruta relativa a la carpeta de expedientes de cada equipo) y estructura de
# subcarpetas por categoría de encargo.
_M53 = """
ALTER TABLE expedientes ADD COLUMN carpeta TEXT;
CREATE TABLE estructuras_carpeta (
    categoria      TEXT PRIMARY KEY,           -- código de categorias_encargo
    raiz           TEXT NOT NULL,              -- carpeta raíz de la categoría; admite {anio} y un «*»
    subcarpetas    TEXT NOT NULL DEFAULT '',   -- una por línea, con «/» para anidar
    carpeta_fotos  TEXT NOT NULL DEFAULT 'Fotos'
);
"""


def _semillas_m53(con) -> None:
    from .archivo import sembrar

    sembrar(con)


# P8: correos archivados en el expediente (sin UNIQUE en id_outlook: dos equipos podrían archivar el mismo a la vez y
# la sincronización no debe atascarse; el programa no deja archivarlo dos veces) y plantillas de correo editables.
_M54 = """
CREATE TABLE correos (
    id             TEXT PRIMARY KEY,
    expediente_id  TEXT NOT NULL REFERENCES expedientes(id),
    fecha          TEXT NOT NULL,
    de             TEXT,
    para           TEXT,
    asunto         TEXT,
    carpeta        TEXT NOT NULL,              -- relativa a <expediente>/Correos
    id_outlook     TEXT NOT NULL,              -- Message-ID de internet (o EntryID)
    sentido        TEXT NOT NULL DEFAULT 'recibido' CHECK (sentido IN ('recibido', 'enviado')),
    adjuntos       TEXT,                       -- nombres de los adjuntos guardados, uno por línea
    creado         TEXT NOT NULL
);
CREATE INDEX correos_expediente ON correos(expediente_id);
CREATE INDEX correos_id_outlook ON correos(id_outlook);
CREATE TABLE plantillas_correo (
    clave   TEXT PRIMARY KEY,
    asunto  TEXT NOT NULL,
    cuerpo  TEXT NOT NULL
);
"""

# P8 (añadido por David): chats de WhatsApp exportados y archivados en el expediente. El texto está en
# <expediente>/<carpeta>/chat.txt; aquí, solo el resumen para la ficha.
_M55 = """
CREATE TABLE whatsapp_chats (
    id             TEXT PRIMARY KEY,
    expediente_id  TEXT NOT NULL REFERENCES expedientes(id),
    nombre         TEXT NOT NULL,              -- nombre del chat (contacto o número)
    carpeta        TEXT NOT NULL,              -- relativa a la carpeta del expediente
    mensajes       INTEGER NOT NULL DEFAULT 0,
    primero        TEXT,
    ultimo         TEXT,
    importado      TEXT NOT NULL
);
CREATE INDEX whatsapp_chats_expediente ON whatsapp_chats(expediente_id);
"""

# P8: registro de entregas del expediente (Entregas/vNN_AAAA-MM-DD/).
_M56 = """
CREATE TABLE entregas (
    id             TEXT PRIMARY KEY,
    expediente_id  TEXT NOT NULL REFERENCES expedientes(id),
    fecha          TEXT NOT NULL,
    version        INTEGER NOT NULL,
    descripcion    TEXT NOT NULL,
    carpeta        TEXT NOT NULL,              -- relativa a la carpeta del expediente
    archivos       TEXT NOT NULL DEFAULT '',   -- nombres copiados, uno por línea
    usuario_id     TEXT,
    creado         TEXT NOT NULL
);
CREATE INDEX entregas_expediente ON entregas(expediente_id);
"""

# P9: pasos por tipo de encargo (lista de partida por categoría y pasos de cada expediente).
_M57 = """
CREATE TABLE pasos_plantilla (
    id         TEXT PRIMARY KEY,                -- id_fijo('paso', categoría, posición)
    categoria  TEXT NOT NULL,
    orden      INTEGER NOT NULL,
    texto      TEXT NOT NULL,
    activo     INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE expediente_pasos (
    id             TEXT PRIMARY KEY,
    expediente_id  TEXT NOT NULL REFERENCES expedientes(id),
    orden          INTEGER NOT NULL,
    texto          TEXT NOT NULL,
    hecho          INTEGER NOT NULL DEFAULT 0,
    fecha          TEXT,
    usuario_id     TEXT,
    nota           TEXT,
    anulado        INTEGER NOT NULL DEFAULT 0,
    creado         TEXT NOT NULL,
    modificado     TEXT
);
CREATE INDEX expediente_pasos_expediente ON expediente_pasos(expediente_id, orden);
"""


_M58 = """
CREATE TABLE plazos (
    id             TEXT PRIMARY KEY,
    expediente_id  TEXT NOT NULL REFERENCES expedientes(id),
    clase          TEXT NOT NULL CHECK (clase IN ('licencia', 'visado', 'caducidad', 'entrega', 'requerimiento',
                                                  'otro')),
    descripcion    TEXT NOT NULL,
    fecha          TEXT NOT NULL,
    aviso_dias     INTEGER NOT NULL DEFAULT 7,
    estado         TEXT NOT NULL DEFAULT 'pendiente' CHECK (estado IN ('pendiente', 'cumplido', 'anulado')),
    nota           TEXT,
    creado         TEXT NOT NULL,
    modificado     TEXT
);
CREATE INDEX plazos_expediente ON plazos(expediente_id);
CREATE INDEX plazos_fecha ON plazos(fecha);
CREATE TABLE tramites (
    id                  TEXT PRIMARY KEY,
    expediente_id       TEXT NOT NULL REFERENCES expedientes(id),
    organismo           TEXT NOT NULL,
    asunto              TEXT NOT NULL,
    estado              TEXT NOT NULL DEFAULT 'preparando'
                        CHECK (estado IN ('preparando', 'presentado', 'requerimiento', 'resuelto', 'archivado')),
    fecha_presentacion  TEXT,
    numero_registro     TEXT,
    proxima_revision    TEXT,
    nota                TEXT,
    creado              TEXT NOT NULL,
    modificado          TEXT
);
CREATE INDEX tramites_expediente ON tramites(expediente_id);
"""


# P9: diario de obra. Las entradas y sus adjuntos no se cambian ni se borran (se corrigen con otra entrada).
_M59 = """
CREATE TABLE obras (
    expediente_id          TEXT PRIMARY KEY REFERENCES expedientes(id),
    fecha_inicio           TEXT,
    fecha_fin_prevista     TEXT,
    fecha_fin              TEXT,
    contratista            TEXT,
    importe_contrata_cent  INTEGER,
    control_economico      INTEGER NOT NULL DEFAULT 0,
    estado                 TEXT NOT NULL DEFAULT 'en_curso'
                           CHECK (estado IN ('preparacion', 'en_curso', 'parada', 'terminada')),
    modificado             TEXT
);
CREATE TABLE obra_diario (
    id              TEXT PRIMARY KEY,
    expediente_id   TEXT NOT NULL REFERENCES expedientes(id),
    fecha           TEXT NOT NULL,
    clase           TEXT NOT NULL CHECK (clase IN ('visita', 'orden', 'asistencia', 'incidencia', 'reunion', 'nota')),
    texto           TEXT NOT NULL,
    asistentes      TEXT,
    proxima_visita  TEXT,
    corrige_a       TEXT REFERENCES obra_diario(id),
    usuario_id      TEXT,
    creado          TEXT NOT NULL
);
CREATE INDEX obra_diario_expediente ON obra_diario(expediente_id, fecha);
CREATE TABLE obra_adjuntos (
    id          TEXT PRIMARY KEY,
    entrada_id  TEXT NOT NULL REFERENCES obra_diario(id),
    archivo     TEXT NOT NULL,                 -- relativo a la carpeta de obra del expediente
    clase       TEXT NOT NULL CHECK (clase IN ('foto', 'audio', 'documento')),
    creado      TEXT NOT NULL
);
CREATE INDEX obra_adjuntos_entrada ON obra_adjuntos(entrada_id);
CREATE TRIGGER obra_diario_no_modificar BEFORE UPDATE ON obra_diario
BEGIN SELECT RAISE(ABORT, 'El diario de obra no se modifica: se corrige con una entrada nueva.'); END;
CREATE TRIGGER obra_diario_no_borrar BEFORE DELETE ON obra_diario
BEGIN SELECT RAISE(ABORT, 'El diario de obra no se borra: se corrige con una entrada nueva.'); END;
CREATE TRIGGER obra_adjuntos_no_modificar BEFORE UPDATE ON obra_adjuntos
BEGIN SELECT RAISE(ABORT, 'Los adjuntos del diario de obra no se modifican.'); END;
CREATE TRIGGER obra_adjuntos_no_borrar BEFORE DELETE ON obra_adjuntos
BEGIN SELECT RAISE(ABORT, 'Los adjuntos del diario de obra no se borran.'); END;
"""


# P9: actas de visita (borrador y documento generado) y certificaciones de las obras con control económico.
_M60 = """
CREATE TABLE obra_actas (
    id             TEXT PRIMARY KEY,
    expediente_id  TEXT NOT NULL REFERENCES expedientes(id),
    entrada_id     TEXT NOT NULL REFERENCES obra_diario(id),
    cuerpo         TEXT NOT NULL,
    archivo        TEXT,                       -- .docx relativo a la carpeta de obra (vacío = borrador)
    pdf            INTEGER NOT NULL DEFAULT 0,
    usuario_id     TEXT,
    creado         TEXT NOT NULL,
    modificado     TEXT
);
CREATE INDEX obra_actas_entrada ON obra_actas(entrada_id);
CREATE TABLE certificaciones (
    id             TEXT PRIMARY KEY,
    expediente_id  TEXT NOT NULL REFERENCES expedientes(id),
    numero         INTEGER NOT NULL,
    fecha          TEXT NOT NULL,
    importe_cent   INTEGER NOT NULL,
    nota           TEXT,
    anulada        INTEGER NOT NULL DEFAULT 0,
    creado         TEXT NOT NULL
);
CREATE INDEX certificaciones_expediente ON certificaciones(expediente_id);
"""


# P9: aviso de facturación al hacer un paso (hito ligado a un paso) y obras declaradas al seguro de RC.
_M61 = """
ALTER TABLE hitos_facturacion ADD COLUMN paso_id TEXT;
CREATE TABLE obras_rc (
    id                  TEXT PRIMARY KEY,
    expediente_id       TEXT NOT NULL REFERENCES expedientes(id),
    anio                INTEGER NOT NULL,
    pem_cent            INTEGER,
    fecha_visado        TEXT,
    fecha_inicio        TEXT,
    fecha_fin           TEXT,
    coautoria_pct       TEXT NOT NULL DEFAULT '100',
    clase_intervencion  TEXT,
    uso                 TEXT,
    superficie          TEXT,
    municipio           TEXT,
    nota                TEXT,
    creado              TEXT NOT NULL,
    modificado          TEXT
);
CREATE INDEX obras_rc_anio ON obras_rc(anio);
"""

# P20, parte 1: lo que llega del móvil en un archivo de texto (partes de horas y fichajes). Una fila por línea ya
# apuntada, con su huella, para no apuntarla dos veces al volver a recoger el mismo archivo.
_M62 = """
CREATE TABLE importaciones_movil (
    id          TEXT PRIMARY KEY,
    clase       TEXT NOT NULL CHECK (clase IN ('horas', 'jornada')),
    persona_id  TEXT NOT NULL REFERENCES personas_equipo(id),
    archivo     TEXT NOT NULL,
    linea       INTEGER NOT NULL,
    huella      TEXT NOT NULL,
    resultado   TEXT,
    usuario_id  TEXT,
    creado      TEXT NOT NULL
);
CREATE INDEX importaciones_movil_huella ON importaciones_movil(clase, persona_id, huella);
"""


# P16: versión del programa con la que cada equipo mandó su último cambio. Propia de cada equipo (no se
# sincroniza): se rellena al recibir. `version_programa` vacía = un programa anterior a que la versión viajara.
_M63 = """
CREATE TABLE sync_equipos (
    dispositivo       TEXT PRIMARY KEY,
    version_programa  TEXT,
    momento           TEXT NOT NULL
);
"""


# P16: tareas de cada enero. Solo se guarda lo que alguien marca; la lista es del programa (tareas_anuales.py).
# El id es fijo (año y tarea): si dos equipos marcan la misma, queda una sola fila.
_M64 = """
CREATE TABLE tareas_anuales (
    id          TEXT PRIMARY KEY,
    anio        INTEGER NOT NULL,
    codigo      TEXT NOT NULL,
    hecha       INTEGER NOT NULL DEFAULT 1 CHECK (hecha IN (0, 1)),
    usuario_id  TEXT,
    momento     TEXT NOT NULL,
    nota        TEXT
);
CREATE INDEX tareas_anuales_anio ON tareas_anuales(anio);
"""


# P14: Facturae para administraciones, como cambio de formato de una factura ya emitida en la AEAT. El cliente que
# es una administración lleva sus códigos DIR3 (oficina contable, órgano gestor, unidad tramitadora y, si lo pide,
# órgano proponente). `facturae` anota el archivo generado desde una operación «Factura emitida» (uno por factura:
# el id es fijo, para que dos equipos no dejen dos filas) y su seguimiento en FACe, que se apunta a mano. Aquí no
# hay numeración ni registro de facturación: la serie y el número son los que puso la AEAT, leídos de su PDF.
_M65 = """
ALTER TABLE terceros ADD COLUMN es_administracion INTEGER NOT NULL DEFAULT 0;
ALTER TABLE terceros ADD COLUMN dir3_contable TEXT;
ALTER TABLE terceros ADD COLUMN dir3_gestor TEXT;
ALTER TABLE terceros ADD COLUMN dir3_tramitadora TEXT;
ALTER TABLE terceros ADD COLUMN dir3_proponente TEXT;
CREATE TABLE facturae (
    id            TEXT PRIMARY KEY,
    operacion_id  TEXT NOT NULL REFERENCES operaciones(id),
    serie         TEXT NOT NULL,                 -- tal como la escribe la AEAT (puede ir vacía)
    numero        TEXT NOT NULL,                 -- tal como lo escribe la AEAT, con sus ceros
    total_cent    INTEGER NOT NULL,
    archivo       TEXT NOT NULL,                 -- nombre del XML (sin ruta), sin firmar
    pdf           TEXT NOT NULL,                 -- nombre del PDF de la AEAT guardado a su lado: el original
    pdf_sha256    TEXT NOT NULL,
    estado        TEXT NOT NULL DEFAULT 'generada' CHECK (estado IN (
                      'generada', 'subida', 'registrada', 'registrada_rcf', 'en_tramite', 'pagada', 'rechazada',
                      'anulacion_solicitada', 'anulada')),
    fecha_subida  TEXT,
    registro      TEXT,                          -- número de registro del justificante de FACe
    csv           TEXT,                          -- código seguro de verificación del justificante
    nota          TEXT,
    usuario_id    TEXT,
    generado      TEXT NOT NULL,
    modificado    TEXT NOT NULL
);
CREATE UNIQUE INDEX facturae_operacion ON facturae(operacion_id);
"""


# P22: la entrada para Claude. Lo que Claude prepara es siempre una propuesta: no cambia nada del estudio hasta que
# una persona la confirma en pantalla (y entonces se apunta con la función de siempre). `datos` es lo que propuso,
# tal como llegó, y no se cambia; lo corregido al confirmar va en `apuntado`. Las propuestas no se borran: se
# descartan y queda el rastro. `equipo` es el ordenador donde se pidió: solo ahí se confirma (en los demás se ve).
# `claude_lecturas` anota cada consulta que hace Claude (qué, de quién y cuántas filas se llevó; no su contenido).
_M66 = """
CREATE TABLE claude_propuestas (
    id             TEXT PRIMARY KEY,
    accion         TEXT NOT NULL CHECK (accion IN ('diario_obra', 'parte_horas', 'nota_expediente', 'proforma_hito',
                                                   'anotacion_agenda')),
    modulo         TEXT NOT NULL,                -- el módulo que hace falta para verla y confirmarla
    expediente_id  TEXT REFERENCES expedientes(id),
    datos          TEXT NOT NULL,                -- lo propuesto (JSON)
    peticion       TEXT,                         -- lo que pidió la persona, contado por Claude
    de_documento   INTEGER NOT NULL DEFAULT 0,   -- 1: sale de un documento que leyó Claude, no de lo dictado
    estado         TEXT NOT NULL DEFAULT 'pendiente' CHECK (estado IN ('pendiente', 'confirmada', 'descartada')),
    pedido_por     TEXT NOT NULL,                -- el usuario que tenía encendida la entrada
    preparado_por  TEXT NOT NULL DEFAULT 'Claude',
    equipo         TEXT NOT NULL,
    creado         TEXT NOT NULL,
    resuelto_por   TEXT,
    resuelto       TEXT,
    apuntado       TEXT,                         -- lo que se apuntó (JSON), si se corrigió algo al confirmar
    tabla_creada   TEXT,
    id_creado      TEXT
);
CREATE INDEX claude_propuestas_estado ON claude_propuestas(estado, creado);
CREATE TRIGGER claude_propuestas_no_borrar BEFORE DELETE ON claude_propuestas
BEGIN SELECT RAISE(ABORT, 'Las propuestas de Claude no se borran: se descartan y queda el rastro.'); END;
CREATE TRIGGER claude_propuestas_lo_propuesto
BEFORE UPDATE OF accion, datos, peticion, de_documento, pedido_por, preparado_por, equipo, creado ON claude_propuestas
BEGIN SELECT RAISE(ABORT, 'Lo que propuso Claude no se cambia: se corrige al confirmar.'); END;
CREATE TRIGGER claude_propuestas_resuelta BEFORE UPDATE ON claude_propuestas WHEN OLD.estado <> 'pendiente'
BEGIN SELECT RAISE(ABORT, 'Esa propuesta ya está confirmada o descartada.'); END;
CREATE TABLE claude_lecturas (
    id        TEXT PRIMARY KEY,
    momento   TEXT NOT NULL,
    usuario   TEXT NOT NULL,
    consulta  TEXT NOT NULL,
    detalle   TEXT,
    filas     INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX claude_lecturas_momento ON claude_lecturas(momento);
CREATE TRIGGER claude_lecturas_no_modificar BEFORE UPDATE ON claude_lecturas
BEGIN SELECT RAISE(ABORT, 'El registro de lo que lee Claude no se modifica.'); END;
CREATE TRIGGER claude_lecturas_no_borrar BEFORE DELETE ON claude_lecturas
BEGIN SELECT RAISE(ABORT, 'El registro de lo que lee Claude no se borra.'); END;
"""


# P15: personas físicas, economía personal e imputaciones entre entidades.
# - `operaciones.ambito`: de la actividad o de lo personal (una persona física lleva las dos cosas en su entidad).
# - `persona_ajustes`: opciones de una persona física (economía personal, modalidad simplificada...).
# - `vinculos_entidad`: el vínculo entre una comunidad y la entidad de un socio, acordado una vez con un código.
#   `secreto` sale de ese código y cifra los archivos que pasan de una a otra. `papel` es lo que es ESTA entidad.
# - `imputaciones`: lo que la comunidad publica para un socio («publicada») y lo que el socio trae («recibida»).
#   No se cambia: una nueva del mismo periodo deja la anterior como «sustituida» (el historial).
# - `modelo_datos`: casillas que la persona escribe a mano en un modelo (130: minoración y deducción por vivienda).
# - Vivienda afecta en la entidad de una persona: qué parte del despacho es para la comunidad (el resto, para su
#   actividad propia) y, de cada recibo, cuánto de lo deducible toca a la comunidad.
# - Economía personal: categorías (con su tratamiento en la renta) y presupuesto mensual por categoría.
_M67 = """
ALTER TABLE operaciones ADD COLUMN ambito TEXT NOT NULL DEFAULT 'actividad'
    CHECK (ambito IN ('actividad', 'personal'));
CREATE INDEX operaciones_ambito ON operaciones(ambito, fecha);

CREATE TABLE persona_ajustes (
    clave       TEXT PRIMARY KEY,
    valor       TEXT NOT NULL,
    modificado  TEXT NOT NULL
);

CREATE TABLE vinculos_entidad (
    id             TEXT PRIMARY KEY,
    papel          TEXT NOT NULL CHECK (papel IN ('comunidad', 'socio')),
    socio          TEXT,                         -- papel «comunidad»: código de la bolsa del socio
    nif_comunidad  TEXT NOT NULL,
    nif_socio      TEXT NOT NULL,
    nombre         TEXT NOT NULL,                -- cómo se llama la otra parte, para la pantalla
    secreto        TEXT NOT NULL,                -- sale del código acordado; nunca se enseña
    estado         TEXT NOT NULL DEFAULT 'activo' CHECK (estado IN ('activo', 'anulado')),
    vivienda_traspasada  TEXT,                   -- día en que la vivienda del socio pasó a su entidad
    creado         TEXT NOT NULL
);

CREATE TABLE imputaciones (
    id             TEXT PRIMARY KEY,
    vinculo_id     TEXT REFERENCES vinculos_entidad(id),
    sentido        TEXT NOT NULL CHECK (sentido IN ('publicada', 'recibida')),
    socio          TEXT,                         -- en la comunidad: código de la bolsa del socio
    ejercicio      INTEGER NOT NULL,
    periodo        TEXT NOT NULL CHECK (periodo IN ('1T', '2T', '3T', '4T', '0A')),
    datos          TEXT NOT NULL,                -- JSON: lo atribuido al socio, acumulado hasta el final del periodo
    huella         TEXT NOT NULL,
    estado         TEXT NOT NULL DEFAULT 'vigente' CHECK (estado IN ('vigente', 'sustituida')),
    publicada_en   TEXT NOT NULL,
    publicada_por  TEXT,
    recibida_en    TEXT,
    creado         TEXT NOT NULL
);
CREATE INDEX imputaciones_periodo ON imputaciones(sentido, ejercicio, periodo);
CREATE TRIGGER imputaciones_no_borrar BEFORE DELETE ON imputaciones
BEGIN SELECT RAISE(ABORT, 'Una imputación no se borra: queda en el historial.'); END;
CREATE TRIGGER imputaciones_no_cambiar BEFORE UPDATE ON imputaciones
WHEN NEW.datos IS NOT OLD.datos OR NEW.huella IS NOT OLD.huella OR NEW.sentido IS NOT OLD.sentido
  OR NEW.ejercicio IS NOT OLD.ejercicio OR NEW.periodo IS NOT OLD.periodo OR NEW.vinculo_id IS NOT OLD.vinculo_id
BEGIN SELECT RAISE(ABORT, 'Una imputación no se cambia: se publica otra y la anterior queda en el historial.'); END;

CREATE TABLE modelo_datos (
    id            TEXT PRIMARY KEY,
    modelo        TEXT NOT NULL,
    ejercicio     INTEGER NOT NULL,
    periodo       TEXT NOT NULL,
    casilla       TEXT NOT NULL,
    importe_cent  INTEGER NOT NULL,
    modificado    TEXT NOT NULL
);

ALTER TABLE viviendas_afectas ADD COLUMN pct_comunidad TEXT;
ALTER TABLE gastos_vivienda ADD COLUMN deducible_comunidad_cent INTEGER NOT NULL DEFAULT 0;

CREATE TABLE categorias_personales (
    id           TEXT PRIMARY KEY,
    nombre       TEXT NOT NULL,
    sentido      TEXT NOT NULL CHECK (sentido IN ('gasto', 'ingreso')),
    clase        TEXT NOT NULL CHECK (clase IN ('fijo', 'variable', 'compartido', 'ocasional', 'ingreso')),
    tratamiento  TEXT NOT NULL DEFAULT 'ninguno' CHECK (tratamiento IN (
                     'ninguno', 'capital_mobiliario', 'juego', 'venta_objeto', 'donacion', 'propina')),
    orden        INTEGER NOT NULL DEFAULT 0,
    activa       INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE presupuesto_personal (
    id            TEXT PRIMARY KEY,
    anio          INTEGER NOT NULL,
    categoria_id  TEXT NOT NULL REFERENCES categorias_personales(id),
    mes_cent      INTEGER NOT NULL,
    modificado    TEXT NOT NULL
);
"""


# P18: tareas del estudio, con o sin expediente (módulo «obra»). Las tareas se anulan, no se borran. `orden` es el
# puesto dentro de su columna del tablero. `origen` dice de dónde salió (un paso del encargo, un correo archivado, una
# nota del bloc o una anotación de la agenda) y `origen_id` cuál: al terminar una tarea que salió de un paso, el paso
# se marca hecho. Cada parte de horas de un expediente puede decir a qué tarea fue (`partes_horas.tarea_id`).
_M68 = """
CREATE TABLE tareas (
    id               TEXT PRIMARY KEY,
    titulo           TEXT NOT NULL,
    detalle          TEXT,
    expediente_id    TEXT REFERENCES expedientes(id),
    persona_id       TEXT REFERENCES personas_equipo(id),
    creada_por       TEXT,
    vence            TEXT,
    dia_previsto     TEXT,
    horas_previstas  REAL CHECK (horas_previstas IS NULL OR horas_previstas > 0),
    prioridad        TEXT NOT NULL DEFAULT 'normal' CHECK (prioridad IN ('alta', 'normal', 'baja')),
    estado           TEXT NOT NULL DEFAULT 'pendiente'
                     CHECK (estado IN ('pendiente', 'en_curso', 'en_espera', 'hecha', 'anulada')),
    orden            INTEGER NOT NULL DEFAULT 0,
    origen           TEXT CHECK (origen IS NULL OR origen IN ('paso', 'correo', 'nota', 'agenda')),
    origen_id        TEXT,
    creada           TEXT NOT NULL,
    modificada       TEXT NOT NULL,
    terminada        TEXT
);
CREATE INDEX tareas_estado ON tareas(estado, orden);
CREATE INDEX tareas_expediente ON tareas(expediente_id);
CREATE INDEX tareas_persona_dia ON tareas(persona_id, dia_previsto);
CREATE TRIGGER tareas_no_borrar BEFORE DELETE ON tareas
BEGIN SELECT RAISE(ABORT, 'Las tareas no se borran: se anulan.'); END;
CREATE TABLE tarea_comentarios (
    id          TEXT PRIMARY KEY,
    tarea_id    TEXT NOT NULL REFERENCES tareas(id),
    texto       TEXT NOT NULL,
    usuario_id  TEXT,
    creado      TEXT NOT NULL
);
CREATE INDEX tarea_comentarios_tarea ON tarea_comentarios(tarea_id, creado);
ALTER TABLE partes_horas ADD COLUMN tarea_id TEXT REFERENCES tareas(id);
CREATE INDEX partes_tarea ON partes_horas(tarea_id);
"""


# P18: ausencias con visto bueno (opcional) y teletrabajo. `estado`: aprobada (las que ya había y todas mientras el
# interruptor «necesitan el visto bueno de un socio» esté apagado), solicitada o rechazada; solo las aprobadas restan
# capacidad, y el teletrabajo nunca. El motivo nuevo obliga a rehacer la tabla (la lista cerrada va en un CHECK).
# `personas_equipo.dias_vacaciones`: días laborables de vacaciones al año (vacío = 22, el valor de partida).
_M69 = """
CREATE TABLE ausencias_nueva (
    id              TEXT PRIMARY KEY,
    persona_id      TEXT NOT NULL REFERENCES personas_equipo(id),
    desde           TEXT NOT NULL,
    hasta           TEXT NOT NULL,
    motivo          TEXT NOT NULL CHECK (motivo IN ('vacaciones', 'baja', 'formacion', 'teletrabajo', 'otro')),
    nota            TEXT,
    estado          TEXT NOT NULL DEFAULT 'aprobada' CHECK (estado IN ('aprobada', 'solicitada', 'rechazada')),
    pedida_por      TEXT,
    resuelta_por    TEXT,
    resuelta_fecha  TEXT,
    nota_resolucion TEXT,
    CHECK (hasta >= desde)
);
INSERT INTO ausencias_nueva (id, persona_id, desde, hasta, motivo, nota)
    SELECT id, persona_id, desde, hasta, motivo, nota FROM ausencias;
DROP TABLE ausencias;
ALTER TABLE ausencias_nueva RENAME TO ausencias;
CREATE INDEX ausencias_persona ON ausencias(persona_id, desde);
CREATE INDEX ausencias_estado ON ausencias(estado);
ALTER TABLE personas_equipo ADD COLUMN dias_vacaciones INTEGER CHECK (dias_vacaciones IS NULL OR dias_vacaciones >= 0);
"""


# P18: producción del mes. Avance acumulado de cada hito del estudio al final de cada mes, en tanto por ciento (texto
# con el número exacto, como los demás porcentajes de dinero: nunca coma flotante). Una fila por hito y mes con id fijo
# (`bd.id_fijo("produccion", hito, mes)`), así dos equipos que anoten el mismo mes no la duplican. Módulo honorarios.
_M70 = """
CREATE TABLE produccion (
    id             TEXT PRIMARY KEY,
    expediente_id  TEXT NOT NULL REFERENCES expedientes(id),
    hito_id        TEXT NOT NULL REFERENCES hitos_facturacion(id),
    mes            TEXT NOT NULL,
    pct_avance     TEXT NOT NULL,
    nota           TEXT,
    usuario_id     TEXT,
    creado         TEXT NOT NULL,
    UNIQUE (hito_id, mes)
);
CREATE INDEX produccion_expediente ON produccion(expediente_id, mes);
"""


# P18: subcontratos y pedidos a colaboradores o proveedores dentro de un expediente (módulo honorarios). Importe en
# céntimos, sin IVA. `subcontrato_gastos` liga cada factura del proveedor (una operación de gasto con factura) a su
# subcontrato; una factura, como mucho, a uno.
_M71 = """
CREATE TABLE subcontratos (
    id             TEXT PRIMARY KEY,
    expediente_id  TEXT NOT NULL REFERENCES expedientes(id),
    tercero_id     TEXT NOT NULL REFERENCES terceros(id),
    concepto       TEXT NOT NULL,
    importe_cent   INTEGER NOT NULL CHECK (importe_cent > 0),
    fecha          TEXT NOT NULL,
    estado         TEXT NOT NULL DEFAULT 'propuesto'
                   CHECK (estado IN ('propuesto', 'contratado', 'terminado', 'anulado')),
    forma_pago     TEXT,
    nota           TEXT,
    documento_id   TEXT REFERENCES documentos(id),
    usuario_id     TEXT,
    creado         TEXT NOT NULL,
    modificado     TEXT NOT NULL
);
CREATE INDEX subcontratos_expediente ON subcontratos(expediente_id);
CREATE INDEX subcontratos_tercero ON subcontratos(tercero_id, expediente_id);
CREATE TRIGGER subcontratos_no_borrar BEFORE DELETE ON subcontratos
BEGIN SELECT RAISE(ABORT, 'Los subcontratos no se borran: se anulan.'); END;
CREATE TABLE subcontrato_gastos (
    id              TEXT PRIMARY KEY,
    subcontrato_id  TEXT NOT NULL REFERENCES subcontratos(id),
    operacion_id    TEXT NOT NULL UNIQUE REFERENCES operaciones(id),
    usuario_id      TEXT,
    creado          TEXT NOT NULL
);
"""


# P18: Claude puede proponer una tarea (decisión de David, 24/11/2026). La lista cerrada de acciones va en un CHECK, así
# que se rehace `claude_propuestas` con sus disparadores (los mismos de M66) y la acción nueva «tarea». DROP TABLE no
# dispara los disparadores de borrado.
_M72 = """
CREATE TABLE claude_propuestas_nueva (
    id             TEXT PRIMARY KEY,
    accion         TEXT NOT NULL CHECK (accion IN ('diario_obra', 'parte_horas', 'nota_expediente', 'proforma_hito',
                                                   'anotacion_agenda', 'tarea')),
    modulo         TEXT NOT NULL,
    expediente_id  TEXT REFERENCES expedientes(id),
    datos          TEXT NOT NULL,
    peticion       TEXT,
    de_documento   INTEGER NOT NULL DEFAULT 0,
    estado         TEXT NOT NULL DEFAULT 'pendiente' CHECK (estado IN ('pendiente', 'confirmada', 'descartada')),
    pedido_por     TEXT NOT NULL,
    preparado_por  TEXT NOT NULL DEFAULT 'Claude',
    equipo         TEXT NOT NULL,
    creado         TEXT NOT NULL,
    resuelto_por   TEXT,
    resuelto       TEXT,
    apuntado       TEXT,
    tabla_creada   TEXT,
    id_creado      TEXT
);
INSERT INTO claude_propuestas_nueva SELECT id, accion, modulo, expediente_id, datos, peticion, de_documento, estado,
    pedido_por, preparado_por, equipo, creado, resuelto_por, resuelto, apuntado, tabla_creada, id_creado
    FROM claude_propuestas;
DROP TABLE claude_propuestas;
ALTER TABLE claude_propuestas_nueva RENAME TO claude_propuestas;
CREATE INDEX claude_propuestas_estado ON claude_propuestas(estado, creado);
CREATE TRIGGER claude_propuestas_no_borrar BEFORE DELETE ON claude_propuestas
BEGIN SELECT RAISE(ABORT, 'Las propuestas de Claude no se borran: se descartan y queda el rastro.'); END;
CREATE TRIGGER claude_propuestas_lo_propuesto
BEFORE UPDATE OF accion, datos, peticion, de_documento, pedido_por, preparado_por, equipo, creado ON claude_propuestas
BEGIN SELECT RAISE(ABORT, 'Lo que propuso Claude no se cambia: se corrige al confirmar.'); END;
CREATE TRIGGER claude_propuestas_resuelta BEFORE UPDATE ON claude_propuestas WHEN OLD.estado <> 'pendiente'
BEGIN SELECT RAISE(ABORT, 'Esa propuesta ya está confirmada o descartada.'); END;
"""


# P19: oportunidades. Lo comercial de un expediente en presupuesto va en una tabla aparte, una fila por expediente
# con id fijo (`bd.id_fijo("oportunidad", expediente)`), y no en columnas de `expedientes`: así pertenece al módulo de
# honorarios y no llega a quien solo tiene el de expedientes (un colaborador). `probabilidad` en tanto por ciento (texto
# con el número exacto; vacía = la de partida, calculada); `etapa_fijada` vacía = la calculada. `motivos_perdida`:
# lista editable con códigos fijos. `terceros.posible_cliente`: alta de un contacto que aún no tiene expediente.
_M73 = """
CREATE TABLE motivos_perdida (
    codigo  TEXT PRIMARY KEY,
    nombre  TEXT NOT NULL,
    activo  INTEGER NOT NULL DEFAULT 1,
    orden   INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE oportunidades (
    id                 TEXT PRIMARY KEY,
    expediente_id      TEXT NOT NULL REFERENCES expedientes(id),
    probabilidad       TEXT,
    decision_prevista  TEXT,
    etapa_fijada       TEXT CHECK (etapa_fijada IS NULL OR etapa_fijada IN ('contacto', 'visita', 'enviado',
                                                                            'negociacion')),
    motivo_perdida     TEXT REFERENCES motivos_perdida(codigo),
    nota_perdida       TEXT,
    modificado         TEXT NOT NULL
);
CREATE INDEX oportunidades_expediente ON oportunidades(expediente_id);
ALTER TABLE terceros ADD COLUMN posible_cliente INTEGER NOT NULL DEFAULT 0;
"""


# P19: currículum de proyectos. `curriculum_proyectos`: una fila por expediente (id fijo) con lo que sale en el
# currículum; un dato vacío = el propuesto desde la ficha (así, si se corrige la ficha, el currículum la sigue).
# `curriculum_fotos`: hasta seis fotos por expediente, por su ruta relativa a la carpeta del expediente y con su orden.
# `curriculum_selecciones`: selecciones guardadas con nombre (filtros, expedientes elegidos en orden, formato y texto
# de presentación). Consentimiento nuevo «publicacion» (rehacer la tabla: la lista cerrada va en un CHECK).
_M74 = """
CREATE TABLE curriculum_proyectos (
    id            TEXT PRIMARY KEY,
    expediente_id TEXT NOT NULL REFERENCES expedientes(id),
    incluir       INTEGER NOT NULL DEFAULT 0,
    titulo        TEXT,
    descripcion   TEXT,
    anio          INTEGER,
    municipio     TEXT,
    provincia     TEXT,
    uso           TEXT,
    superficie    TEXT,
    pem_cent      INTEGER,
    papel         TEXT,
    premios       TEXT,
    modificado    TEXT NOT NULL
);
CREATE INDEX curriculum_proyectos_expediente ON curriculum_proyectos(expediente_id);
CREATE TABLE curriculum_fotos (
    id            TEXT PRIMARY KEY,
    expediente_id TEXT NOT NULL REFERENCES expedientes(id),
    ruta          TEXT NOT NULL,
    orden         INTEGER NOT NULL DEFAULT 0,
    creado        TEXT NOT NULL
);
CREATE INDEX curriculum_fotos_expediente ON curriculum_fotos(expediente_id, orden);
CREATE TABLE curriculum_selecciones (
    id            TEXT PRIMARY KEY,
    nombre        TEXT NOT NULL,
    filtros       TEXT NOT NULL DEFAULT '{}',
    expedientes   TEXT NOT NULL DEFAULT '[]',
    formato       TEXT NOT NULL DEFAULT 'fichas' CHECK (formato IN ('fichas', 'tabla')),
    presentacion  TEXT,
    usuario_id    TEXT,
    creado        TEXT NOT NULL,
    modificado    TEXT NOT NULL
);
CREATE TABLE consentimientos_nueva (
    id          TEXT PRIMARY KEY,
    tercero_id  TEXT NOT NULL REFERENCES terceros(id),
    fecha       TEXT NOT NULL,
    clase       TEXT NOT NULL CHECK (clase IN ('informacion', 'hoja_encargo', 'comunicaciones', 'imagenes',
                                               'publicacion', 'otro')),
    documento   TEXT,
    nota        TEXT,
    creado      TEXT NOT NULL
);
INSERT INTO consentimientos_nueva SELECT id, tercero_id, fecha, clase, documento, nota, creado FROM consentimientos;
DROP TABLE consentimientos;
ALTER TABLE consentimientos_nueva RENAME TO consentimientos;
CREATE INDEX consentimientos_tercero ON consentimientos(tercero_id);
"""


# P19: peticiones de consentimiento que el estudio ha preparado (borrador en Outlook). La respuesta se anota a mano como
# un consentimiento en la ficha; una petición sin consentimiento anotado después de su fecha sigue pendiente hasta que
# llega o se cierra a mano. `clases`: las pedidas, separadas por comas. Módulo clientes.
_M75 = """
CREATE TABLE peticiones_consentimiento (
    id          TEXT PRIMARY KEY,
    tercero_id  TEXT NOT NULL REFERENCES terceros(id),
    fecha       TEXT NOT NULL,
    clases      TEXT NOT NULL,
    para        TEXT,
    estado      TEXT NOT NULL DEFAULT 'pendiente' CHECK (estado IN ('pendiente', 'cerrada')),
    recordada   TEXT,
    nota        TEXT,
    usuario_id  TEXT,
    creado      TEXT NOT NULL,
    modificado  TEXT NOT NULL
);
CREATE INDEX peticiones_consentimiento_tercero ON peticiones_consentimiento(tercero_id, fecha);
"""


# P19: registro de «Preguntar a los datos»: la pregunta, la consulta que propuso Claude, si se ejecutó o por qué no y
# cuántas filas salieron (nunca las filas). Las vistas que consulta no van en ninguna migración: se crean al usarlas,
# temporales, para poder cambiarlas sin tocar el esquema. Módulo paneles.
_M76 = """
CREATE TABLE preguntas_datos (
    id           TEXT PRIMARY KEY,
    pregunta     TEXT NOT NULL,
    consulta     TEXT,
    explicacion  TEXT,
    vistas       TEXT NOT NULL,
    estado       TEXT NOT NULL CHECK (estado IN ('ejecutada', 'rechazada', 'error')),
    motivo       TEXT,
    filas        INTEGER,
    usuario_id   TEXT,
    creado       TEXT NOT NULL
);
CREATE INDEX preguntas_datos_creado ON preguntas_datos(creado);
"""


# Repaso de noviembre (nóminas): cada nivel de un convenio puede llevar el grupo de cotización que le corresponde y las
# categorías profesionales que agrupa (separadas por «;»). La ficha de personal los propone al elegir el nivel. Los
# grupos de partida son una propuesta de CerenGEST, a revisar en «Tablas de nóminas»; solo se ponen en los niveles que
# no tengan grupo.
_M77 = """
ALTER TABLE convenio_tablas ADD COLUMN grupo_cotizacion INTEGER
    CHECK (grupo_cotizacion IS NULL OR grupo_cotizacion BETWEEN 1 AND 11);
ALTER TABLE convenio_tablas ADD COLUMN categorias TEXT;
"""


# P23: facturas expedidas por CerenGEST (decisión de David del 25/11/2026), módulo de contabilidad. Lo expedido no se
# cambia ni se borra: ni desde el programa, ni desde la base (estos disparadores), ni desde otro equipo
# (`sincronizacion.TABLAS_INALTERABLES`). Sin índices únicos: si dos equipos sin conexión expiden el mismo número, al
# sincronizar se conservan las dos y se avisa. Sin claves ajenas, por lo mismo (lo roto se avisa al sincronizar).
_M78 = """
CREATE TABLE facturas_expedidas (
    id                     TEXT PRIMARY KEY,
    clase                  TEXT NOT NULL CHECK (clase IN ('factura', 'rectificativa')),
    serie                  TEXT NOT NULL,          -- «F27_», «R27_»
    numero                 INTEGER NOT NULL CHECK (numero > 0),
    referencia             TEXT NOT NULL,          -- «F27_001»
    fecha                  TEXT NOT NULL,          -- de expedición: la del día
    tipo_factura           TEXT NOT NULL CHECK (tipo_factura IN ('F1', 'R1', 'R2', 'R3', 'R4')),
    tipo_rectificativa     TEXT CHECK (tipo_rectificativa IS NULL OR tipo_rectificativa IN ('I', 'S')),
    rectifica_operacion_id TEXT,                   -- el apunte de la factura que rectifica
    rectifica_id           TEXT,                   -- esa factura, si se expidió aquí
    proforma_id            TEXT,
    expediente_id          TEXT,
    tercero_id             TEXT,
    operacion_id           TEXT,                   -- su apunte (una rectificativa que solo corrige datos no tiene)
    base_cent              INTEGER NOT NULL,
    cuota_cent             INTEGER NOT NULL,
    retencion_cent         INTEGER NOT NULL DEFAULT 0,
    suplidos_cent          INTEGER NOT NULL DEFAULT 0,
    total_factura_cent     INTEGER NOT NULL,       -- base + IVA (el del registro)
    total_pagar_cent       INTEGER NOT NULL,       -- con la retención y los suplidos
    datos                  TEXT NOT NULL,          -- la foto completa de lo expedido (JSON)
    usuario_id             TEXT,
    dispositivo            TEXT,
    creado                 TEXT NOT NULL
);
CREATE INDEX facturas_expedidas_serie ON facturas_expedidas(serie, numero);
CREATE INDEX facturas_expedidas_operacion ON facturas_expedidas(operacion_id);

-- La cadena: registros de alta y de anulación en el formato oficial de la AEAT, con su huella encadenada.
CREATE TABLE registros_facturacion (
    id              TEXT PRIMARY KEY,
    tipo            TEXT NOT NULL CHECK (tipo IN ('alta', 'anulacion')),
    factura_id      TEXT NOT NULL,
    anterior_id     TEXT,                          -- NULL: el primero de la cadena
    huella_anterior TEXT,
    huella          TEXT NOT NULL,
    momento         TEXT NOT NULL,                 -- FechaHoraHusoGenRegistro
    xml             TEXT NOT NULL,
    motivo          TEXT,                          -- de una anulación
    usuario_id      TEXT,
    dispositivo     TEXT,
    creado          TEXT NOT NULL
);
CREATE INDEX registros_facturacion_factura ON registros_facturacion(factura_id);
CREATE INDEX registros_facturacion_anterior ON registros_facturacion(anterior_id);

-- Cada documento sacado de una factura: el primero es el original; los demás, copias. Con su SHA-256.
CREATE TABLE facturas_documentos (
    id          TEXT PRIMARY KEY,
    factura_id  TEXT NOT NULL,
    clase       TEXT NOT NULL CHECK (clase IN ('original', 'copia')),
    archivo     TEXT NOT NULL,
    sha256      TEXT NOT NULL,
    usuario_id  TEXT,
    creado      TEXT NOT NULL
);
CREATE INDEX facturas_documentos_factura ON facturas_documentos(factura_id);

-- Cuándo se entregó una factura al cliente (una entregada ya no se anula: se rectifica).
CREATE TABLE facturas_entregas (
    id          TEXT PRIMARY KEY,
    factura_id  TEXT NOT NULL,
    medio       TEXT NOT NULL CHECK (medio IN ('correo', 'otro')),
    nota        TEXT,
    usuario_id  TEXT,
    creado      TEXT NOT NULL
);
CREATE INDEX facturas_entregas_factura ON facturas_entregas(factura_id);

-- Desde qué número numera el programa (lo fija un socio) y el interruptor de la extensión de Chrome.
CREATE TABLE facturacion_ajustes (
    id                  TEXT PRIMARY KEY CHECK (id = 'unico'),
    primera_serie       TEXT,
    primera_numero      INTEGER,
    primera_rect_numero INTEGER,
    fijado_por          TEXT,
    fijado              TEXT,
    extension_aeat      INTEGER NOT NULL DEFAULT 0,
    modificado          TEXT
);

CREATE TRIGGER facturas_expedidas_no_modificar BEFORE UPDATE ON facturas_expedidas
BEGIN SELECT RAISE(ABORT, 'Una factura expedida no se modifica: se corrige con una rectificativa.'); END;
CREATE TRIGGER facturas_expedidas_no_borrar BEFORE DELETE ON facturas_expedidas
BEGIN SELECT RAISE(ABORT, 'Una factura expedida no se borra: se anula con un registro de anulación.'); END;
CREATE TRIGGER registros_facturacion_no_modificar BEFORE UPDATE ON registros_facturacion
BEGIN SELECT RAISE(ABORT, 'Los registros de facturación no se modifican.'); END;
CREATE TRIGGER registros_facturacion_no_borrar BEFORE DELETE ON registros_facturacion
BEGIN SELECT RAISE(ABORT, 'Los registros de facturación no se borran.'); END;
CREATE TRIGGER facturas_documentos_no_modificar BEFORE UPDATE ON facturas_documentos
BEGIN SELECT RAISE(ABORT, 'Lo anotado de los documentos de una factura no se modifica.'); END;
CREATE TRIGGER facturas_documentos_no_borrar BEFORE DELETE ON facturas_documentos
BEGIN SELECT RAISE(ABORT, 'Lo anotado de los documentos de una factura no se borra.'); END;
CREATE TRIGGER facturas_entregas_no_modificar BEFORE UPDATE ON facturas_entregas
BEGIN SELECT RAISE(ABORT, 'Las entregas de una factura no se modifican.'); END;
CREATE TRIGGER facturas_entregas_no_borrar BEFORE DELETE ON facturas_entregas
BEGIN SELECT RAISE(ABORT, 'Las entregas de una factura no se borran.'); END;
-- La primera factura del programa no cambia cuando ya hay alguna expedida (lo que llega de otro equipo se aplica: el
-- programa lo vigila).
CREATE TRIGGER facturacion_primera_fija BEFORE UPDATE OF primera_serie, primera_numero, primera_rect_numero
ON facturacion_ajustes
WHEN (SELECT aplicando FROM sync_control WHERE id = 1) = 0 AND EXISTS (SELECT 1 FROM facturas_expedidas)
     AND (NEW.primera_serie IS NOT OLD.primera_serie OR NEW.primera_numero IS NOT OLD.primera_numero
          OR NEW.primera_rect_numero IS NOT OLD.primera_rect_numero)
BEGIN SELECT RAISE(ABORT, 'Ya hay facturas expedidas: la primera factura del programa ya no se cambia.'); END;

-- Aviso nuevo de la sincronización: otro equipo ha intentado cambiar o borrar algo de lo expedido.
CREATE TABLE sync_avisos_nueva (
    id              INTEGER PRIMARY KEY,
    momento         TEXT NOT NULL,
    clase           TEXT NOT NULL CHECK (clase IN ('archivo', 'reloj', 'referencias', 'cruzado', 'ilegible',
                                                   'acceso', 'inalterable')),
    texto           TEXT NOT NULL,
    archivo         TEXT,
    tabla           TEXT,
    pk              TEXT,
    campo           TEXT,
    valor_aqui      TEXT,
    valor_ganador   TEXT,
    usuario         TEXT,
    dispositivo     TEXT,
    hlc             TEXT,
    revisado        TEXT
);
INSERT INTO sync_avisos_nueva SELECT * FROM sync_avisos;
DROP TABLE sync_avisos;
ALTER TABLE sync_avisos_nueva RENAME TO sync_avisos;
CREATE INDEX sync_avisos_pendientes ON sync_avisos(revisado, clase);
"""


# P26: precios del convenio por año para calcular la nómina por cantidades (horas, kilómetros y días). Cada dato es
# una fila con su fuente (boletín y página) y su estado, como los parámetros del año. El precio de la hora extra puede
# ir por nivel (construcción) o para todo el convenio (nivel vacío). Compartimento «personal».
_M79 = """
CREATE TABLE convenio_precios (
    id            TEXT PRIMARY KEY,                     -- «oficinas_sa:2026:km», «construccion_sa:2026:hora_extra:V»
    convenio_id   TEXT NOT NULL REFERENCES convenios(id),
    anio          INTEGER NOT NULL,
    clave         TEXT NOT NULL CHECK (clave IN ('hora_extra', 'hora_extra_fm', 'recargo_hora_extra_pct',
                      'recargo_hora_extra_fm_pct', 'km', 'dieta_media', 'dieta_completa', 'dieta_media_extranjero',
                      'dieta_completa_extranjero', 'teletrabajo_dia', 'teletrabajo_mes')),
    nivel         TEXT,                                 -- solo la hora extra; vacío = todos los niveles
    importe_cent  INTEGER,                              -- los importes
    pct           TEXT,                                 -- los recargos (tanto por ciento)
    fuente        TEXT,
    estado        TEXT NOT NULL DEFAULT 'revisar' CHECK (estado IN ('vigente', 'revisar', 'pendiente')),
    modificado    TEXT NOT NULL
);
CREATE INDEX convenio_precios_anio ON convenio_precios(convenio_id, anio);
"""


# P24: módulos activos de cada entidad (sin fila, activo), y bancos y facturas recibidas con permiso propio: quien
# tenía contabilidad conserva el mismo nivel en los tres. La casilla «economía personal» de una persona (P15) pasa a
# ser el módulo «economia».
_M80 = """
CREATE TABLE entidad_modulos (
    modulo      TEXT PRIMARY KEY,
    activo      INTEGER NOT NULL CHECK (activo IN (0, 1)),
    modificado  TEXT NOT NULL
);
INSERT OR IGNORE INTO usuario_permisos (usuario_id, modulo, nivel)
    SELECT usuario_id, 'bancos', nivel FROM usuario_permisos WHERE modulo = 'contabilidad';
INSERT OR IGNORE INTO usuario_permisos (usuario_id, modulo, nivel)
    SELECT usuario_id, 'recibidas', nivel FROM usuario_permisos WHERE modulo = 'contabilidad';
INSERT OR IGNORE INTO entidad_modulos (modulo, activo, modificado)
    SELECT 'economia', 0, modificado FROM persona_ajustes WHERE clave = 'economia_personal' AND valor = '0';
"""


# P24: invitaciones para unirse a la entidad. No se guarda el código: solo su verificador (clave HMAC derivada del
# código), con el que se comprueban la solicitud del equipo nuevo y el paquete que recibe.
_M81 = """
CREATE TABLE invitaciones (
    id              TEXT PRIMARY KEY,
    usuario_id      TEXT NOT NULL REFERENCES usuarios(id),
    verificador     TEXT NOT NULL,
    creada          TEXT NOT NULL,
    caduca          TEXT NOT NULL,
    estado          TEXT NOT NULL DEFAULT 'pendiente' CHECK (estado IN ('pendiente', 'usada', 'anulada')),
    dispositivo_id  TEXT,
    creada_por      TEXT,
    usada           TEXT,
    modificado      TEXT NOT NULL
);
CREATE INDEX invitaciones_usuario ON invitaciones(usuario_id, estado);
"""


# P24: movimientos del banco que son de la otra entidad vinculada (P15), llegados por el archivo del vínculo y
# pendientes de confirmar o rechazar; y la cuenta de una persona con su comunidad.
_M82 = """
CREATE TABLE movimientos_entre (
    id            TEXT PRIMARY KEY,                -- el de la operación de origen (una sola vez)
    vinculo_id    TEXT NOT NULL REFERENCES vinculos_entidad(id),
    sentido       TEXT NOT NULL CHECK (sentido IN ('sale', 'entra')),   -- visto desde el banco de origen
    fecha         TEXT NOT NULL,
    importe_cent  INTEGER NOT NULL CHECK (importe_cent > 0),
    concepto      TEXT,
    iban_origen   TEXT,
    estado        TEXT NOT NULL DEFAULT 'pendiente' CHECK (estado IN ('pendiente', 'confirmado', 'rechazado')),
    operacion_id  TEXT,
    recibido      TEXT NOT NULL,
    resuelto      TEXT,
    resuelto_por  TEXT
);
INSERT OR IGNORE INTO cuentas (codigo, nombre, tipo)
    SELECT '5521', 'Cuenta con la comunidad', 'activo' FROM metadatos
    WHERE clave = 'tipo' AND valor = 'persona_fisica';
"""


# P25: vínculos de una persona con varias entidades (una comunidad, una pareja o familia). Se amplía la tabla de P15 sin
# rehacerla: los vínculos de antes siguen valiendo, sus archivos se siguen abriendo y quedan con motivo «empresa».
# - `motivo`: por qué está ligada la persona (empresa, pareja, familia u otro).
# - `cuenta`: en la entidad de la persona, su cuenta con la otra entidad (5521 y sus subcuentas). Sin dato, la 5521
#   (la única que había en P24).
_M83 = """
ALTER TABLE vinculos_entidad ADD COLUMN motivo TEXT NOT NULL DEFAULT 'empresa'
    CHECK (motivo IN ('empresa', 'pareja', 'familia', 'otro'));
ALTER TABLE vinculos_entidad ADD COLUMN cuenta TEXT;
"""


# P25: proyectos de una persona o de una pareja o familia (un viaje, una reforma, una inversión). No son expedientes.
# - `reparto`: en una pareja o familia, los porcentajes propios del proyecto (JSON código del miembro → %); sin dato,
#   los de los miembros.
# - Lo gastado no se guarda aquí: son los gastos e ingresos de casa que llevan el proyecto en sus datos.
# - Los documentos van en la carpeta de documentos de la entidad, en `Proyectos/<código>/`, con el nombre que pone el
#   programa; aquí solo su nombre.
_M84 = """
CREATE TABLE proyectos (
    id          TEXT PRIMARY KEY,
    codigo      TEXT NOT NULL UNIQUE,
    nombre      TEXT NOT NULL,
    tipo        TEXT NOT NULL CHECK (tipo IN ('viaje', 'reforma', 'inversion', 'otro')),
    estado      TEXT NOT NULL DEFAULT 'abierto' CHECK (estado IN ('abierto', 'terminado', 'anulado')),
    desde       TEXT,
    hasta       TEXT,
    reparto     TEXT,
    notas       TEXT,
    creado      TEXT NOT NULL,
    modificado  TEXT NOT NULL
);
CREATE TABLE proyecto_partidas (
    id             TEXT PRIMARY KEY,
    proyecto_id    TEXT NOT NULL REFERENCES proyectos(id),
    nombre         TEXT NOT NULL,
    previsto_cent  INTEGER NOT NULL DEFAULT 0 CHECK (previsto_cent >= 0),
    orden          INTEGER NOT NULL DEFAULT 0,
    creado         TEXT NOT NULL
);
CREATE INDEX proyecto_partidas_proyecto ON proyecto_partidas(proyecto_id);
CREATE TABLE proyecto_tareas (
    id           TEXT PRIMARY KEY,
    proyecto_id  TEXT NOT NULL REFERENCES proyectos(id),
    texto        TEXT NOT NULL,
    fecha        TEXT,
    hecha        TEXT,
    creado       TEXT NOT NULL
);
CREATE INDEX proyecto_tareas_proyecto ON proyecto_tareas(proyecto_id);
CREATE TABLE proyecto_documentos (
    id           TEXT PRIMARY KEY,
    proyecto_id  TEXT NOT NULL REFERENCES proyectos(id),
    nombre       TEXT NOT NULL,
    archivo      TEXT NOT NULL,
    tamano       INTEGER,
    subido       TEXT NOT NULL,
    subido_por   TEXT
);
CREATE INDEX proyecto_documentos_proyecto ON proyecto_documentos(proyecto_id);
"""

# P25: inversiones de una persona o de una pareja o familia. Lo que se mete y se saca son operaciones (cuenta 250, con
# la inversión en sus datos); aquí, cada inversión y los valores que se anotan a mano. La cuenta y la bolsa, solo en
# las entidades de una persona o de un grupo (la comunidad no cambia).
_M85 = """
CREATE TABLE inversiones (
    id           TEXT PRIMARY KEY,
    nombre       TEXT NOT NULL,
    clase        TEXT NOT NULL CHECK (clase IN ('deposito', 'fondo', 'acciones', 'plan_pensiones', 'otra')),
    entidad      TEXT,
    proyecto_id  TEXT REFERENCES proyectos(id),
    estado       TEXT NOT NULL DEFAULT 'abierta' CHECK (estado IN ('abierta', 'cerrada')),
    notas        TEXT,
    creado       TEXT NOT NULL
);
CREATE TABLE inversion_valores (
    id            TEXT PRIMARY KEY,
    inversion_id  TEXT NOT NULL REFERENCES inversiones(id),
    fecha         TEXT NOT NULL,
    valor_cent    INTEGER NOT NULL CHECK (valor_cent >= 0),
    nota          TEXT,
    creado        TEXT NOT NULL
);
CREATE INDEX inversion_valores_inversion ON inversion_valores(inversion_id, fecha);
INSERT OR IGNORE INTO cuentas (codigo, nombre, tipo)
    SELECT '250', 'Inversiones financieras', 'activo' FROM metadatos
    WHERE clave = 'tipo' AND valor IN ('persona_fisica', 'grupo');
INSERT OR IGNORE INTO bolsas (codigo, nombre, clase, cuentas, orden)
    SELECT 'inversiones', 'Inversiones', 'otros', '250', 57 FROM metadatos
    WHERE clave = 'tipo' AND valor IN ('persona_fisica', 'grupo');
"""


# P27 (David, 26/11/2026): los correos y los chats de WhatsApp van con el cliente o el proveedor y, si se elige, con uno
# de sus expedientes. `expediente_id` deja de ser obligatorio y entra `tercero_id`; al menos uno de los dos. Lo ya
# archivado se queda con su expediente (y en su carpeta) y toma el cliente de ese expediente. DROP TABLE no dispara los
# disparadores de borrado; `migrar` rehace los de la sincronización.
_M86 = """
CREATE TABLE correos_nueva (
    id             TEXT PRIMARY KEY,
    tercero_id     TEXT REFERENCES terceros(id),
    expediente_id  TEXT REFERENCES expedientes(id),
    fecha          TEXT NOT NULL,
    de             TEXT,
    para           TEXT,
    asunto         TEXT,
    carpeta        TEXT NOT NULL,              -- con expediente: relativa a <expediente>/Correos; sin él, relativa
                                               -- a <expedientes>/_Clientes y proveedores
    id_outlook     TEXT NOT NULL,              -- Message-ID de internet (o EntryID)
    sentido        TEXT NOT NULL DEFAULT 'recibido' CHECK (sentido IN ('recibido', 'enviado')),
    adjuntos       TEXT,                       -- nombres de los adjuntos guardados, uno por línea
    creado         TEXT NOT NULL,
    CHECK (tercero_id IS NOT NULL OR expediente_id IS NOT NULL)
);
INSERT INTO correos_nueva (id, tercero_id, expediente_id, fecha, de, para, asunto, carpeta, id_outlook, sentido,
                           adjuntos, creado)
    SELECT c.id, (SELECT e.cliente_id FROM expedientes e WHERE e.id = c.expediente_id), c.expediente_id, c.fecha,
           c.de, c.para, c.asunto, c.carpeta, c.id_outlook, c.sentido, c.adjuntos, c.creado
    FROM correos c;
DROP TABLE correos;
ALTER TABLE correos_nueva RENAME TO correos;
CREATE INDEX correos_expediente ON correos(expediente_id);
CREATE INDEX correos_tercero ON correos(tercero_id);
CREATE INDEX correos_id_outlook ON correos(id_outlook);
CREATE TABLE whatsapp_chats_nueva (
    id             TEXT PRIMARY KEY,
    tercero_id     TEXT REFERENCES terceros(id),
    expediente_id  TEXT REFERENCES expedientes(id),
    nombre         TEXT NOT NULL,              -- nombre del chat (contacto o número)
    carpeta        TEXT NOT NULL,              -- con expediente: relativa a su carpeta; sin él, relativa a
                                               -- <expedientes>/_Clientes y proveedores
    mensajes       INTEGER NOT NULL DEFAULT 0,
    primero        TEXT,
    ultimo         TEXT,
    importado      TEXT NOT NULL,
    CHECK (tercero_id IS NOT NULL OR expediente_id IS NOT NULL)
);
INSERT INTO whatsapp_chats_nueva (id, tercero_id, expediente_id, nombre, carpeta, mensajes, primero, ultimo, importado)
    SELECT w.id, (SELECT e.cliente_id FROM expedientes e WHERE e.id = w.expediente_id), w.expediente_id, w.nombre,
           w.carpeta, w.mensajes, w.primero, w.ultimo, w.importado
    FROM whatsapp_chats w;
DROP TABLE whatsapp_chats;
ALTER TABLE whatsapp_chats_nueva RENAME TO whatsapp_chats;
CREATE INDEX whatsapp_chats_expediente ON whatsapp_chats(expediente_id);
CREATE INDEX whatsapp_chats_tercero ON whatsapp_chats(tercero_id);
"""

def _semillas_m79(con) -> None:
    from .nominas_precios import cargar_referencia

    cargar_referencia(con)


def _semillas_m77(con) -> None:
    from .nominas_tablas import proponer_grupos

    proponer_grupos(con)


def _semillas_m73(con) -> None:
    from .oportunidades import sembrar

    sembrar(con)


def _semillas_m57(con) -> None:
    from .seguimiento import sembrar

    sembrar(con)


# (sql, función de datos iniciales o None)
MIGRACIONES = [
    (_M1, _semillas_m1),
    (_M2, None),
    (_M3, _semillas_m3),
    (_M4, None),
    (_M5, None),
    (_M6, None),
    (_M7, _semillas_m7),
    (_M8, None),
    (_M9, _semillas_m9),
    (_M10, _semillas_m10),
    (_M11, _semillas_m11),
    ("", _semillas_m12),
    ("", _semillas_m13),
    (_M14, _semillas_m14),
    (_M15, _semillas_m15),
    (_M16, None),
    (_M17, None),
    (_M18, _semillas_m18),
    (_M19, None),
    (_M20, None),
    (_M21, None),
    (_M22, _semillas_m22),
    (_M23, _semillas_m23),
    (_M24, None),
    (_M25, None),
    (_M26, _semillas_m26),
    (_M27, _semillas_m27),
    (_M28, None),
    (_M29, _semillas_m29),
    ("", _semillas_m30),
    (_M31, None),
    (_M32, _semillas_m32),
    (_M33, _semillas_m33),
    ("", _semillas_m34),
    (_M35, _semillas_m35),
    (_M36, _semillas_m36),
    (_M37, _semillas_m37),
    ("", _semillas_m38),
    (_M39, None),
    (_M40, _semillas_m40),
    (_M41, None),
    (_M42, None),
    ("", _semillas_m43),
    (_M44, None),
    (_M45, None),
    (_M46, _semillas_m46),
    (_M47, None),
    (_M48, None),
    (_M49, None),
    (_M50, None),
    (_M51, None),
    (_M52, _semillas_m52),
    (_M53, _semillas_m53),
    (_M54, None),
    (_M55, None),
    (_M56, None),
    (_M57, _semillas_m57),
    (_M58, None),
    (_M59, None),
    (_M60, None),
    (_M61, None),
    (_M62, None),
    (_M63, None),
    (_M64, None),
    (_M65, None),
    (_M66, None),
    (_M67, None),
    (_M68, None),
    (_M69, None),
    (_M70, None),
    (_M71, None),
    (_M72, None),
    (_M73, _semillas_m73),
    (_M74, None),
    (_M75, None),
    (_M76, None),
    (_M77, _semillas_m77),
    (_M78, None),
    (_M79, _semillas_m79),
    (_M80, None),
    (_M81, None),
    (_M82, None),
    (_M83, None),
    (_M84, None),
    (_M85, None),
    (_M86, None),
]

VERSION_ACTUAL = len(MIGRACIONES)


def version(con) -> int:
    fila = con.execute("SELECT valor FROM metadatos WHERE clave = 'version_esquema'").fetchone()
    return int(fila[0]) if fila else 0


def migrar(con) -> int:
    """Aplica las migraciones pendientes. Devuelve la versión final."""
    actual = version(con)
    if actual > VERSION_ACTUAL:
        raise RuntimeError(
            f"La base está en la versión {actual} del esquema y este programa solo conoce "
            f"hasta la {VERSION_ACTUAL}. Actualiza CerenGEST."
        )
    for n in range(actual, VERSION_ACTUAL):
        sql, semillas = MIGRACIONES[n]
        # Cada migración entera en una transacción: o se aplica completa o nada.
        # Lo que hace una migración no va al diario: todos los equipos aplican las mismas migraciones y
        # llegan al mismo resultado (el diario lleva solo los cambios de las personas).
        with transaccion(con):
            captura = _pausar_captura(con)
            for sentencia in _dividir(sql):
                con.execute(sentencia)
            if semillas:
                semillas(con)
            con.execute(
                "INSERT INTO metadatos (clave, valor) VALUES ('version_esquema', ?)"
                " ON CONFLICT(clave) DO UPDATE SET valor = excluded.valor",
                (str(n + 1),),
            )
            if captura:
                con.execute("UPDATE sync_control SET aplicando = 0 WHERE id = 1")
    if actual < VERSION_ACTUAL:
        # Las tablas o columnas pueden haber cambiado: rehacer la captura de cambios.
        from .sincronizacion import regenerar_disparadores

        regenerar_disparadores(con)
    return VERSION_ACTUAL


def _pausar_captura(con) -> bool:
    """Pone `sync_control.aplicando = 1` (los disparadores no anotan nada). False si la base aún no la tiene."""
    if not con.execute("SELECT 1 FROM sqlite_master WHERE name = 'sync_control'").fetchone():
        return False
    con.execute("UPDATE sync_control SET aplicando = 1 WHERE id = 1")
    return True


def _dividir(sql: str) -> list[str]:
    """Divide un guion SQL en sentencias completas (respeta BEGIN...END de los triggers)."""
    import sqlcipher3

    sentencias, actual = [], ""
    for linea in sql.splitlines(keepends=True):
        if linea.strip().startswith("--"):
            continue
        actual += linea
        if sqlcipher3.complete_statement(actual):
            if actual.strip():
                sentencias.append(actual.strip())
            actual = ""
    if actual.strip():
        raise ValueError(f"SQL incompleto en migración: {actual[:80]}")
    return sentencias
