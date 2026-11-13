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

from .bd import nuevo_id, transaccion  # noqa: F401  (nuevo_id se reexporta)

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

# (sql, función de datos iniciales o None)
MIGRACIONES = [
    (_M1, _semillas_m1),
    (_M2, None),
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
        with transaccion(con):
            for sentencia in _dividir(sql):
                con.execute(sentencia)
            if semillas:
                semillas(con)
            con.execute(
                "INSERT INTO metadatos (clave, valor) VALUES ('version_esquema', ?)"
                " ON CONFLICT(clave) DO UPDATE SET valor = excluded.valor",
                (str(n + 1),),
            )
    if actual < VERSION_ACTUAL:
        # Las tablas o columnas pueden haber cambiado: rehacer la captura de cambios.
        from .sincronizacion import regenerar_disparadores

        regenerar_disparadores(con)
    return VERSION_ACTUAL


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
