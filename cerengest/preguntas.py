"""Preguntar a los datos (P19, tarea 7).

Una pregunta en lenguaje llano («¿cuánto facturamos a ayuntamientos en 2026?») se convierte en una consulta y su
resultado se enseña en una tabla, **sin que salgan los datos del ordenador**:

1. A Claude solo se le manda la pregunta y la descripción de las vistas que puede usar quien pregunta (nombres de
   vistas y de columnas, sin ninguna fila). Con la misma configuración, aviso y tope de gasto que el lector (fase 6).
2. Claude devuelve una consulta y una frase que dice qué calcula. CerenGEST la comprueba: una sola sentencia que
   empieza por SELECT o WITH, sin comentarios, sin consultas recursivas y sin dar a una subconsulta el nombre de una
   vista.
3. La ejecuta con la base **en solo lectura** (`PRAGMA query_only`) y con un **autorizador de SQLite** que solo deja
   leer las vistas permitidas (y, dentro de cada vista, solo lo que esa vista lee), solo funciones de una lista
   cerrada, un tope de trabajo y un tope de filas. Si algo no pasa, se dice y no se ejecuta.
4. Cada pregunta queda anotada (`preguntas_datos`: pregunta, consulta, si se ejecutó y cuántas filas; nunca las
   filas) y su gasto, en `uso_lector`.

Las vistas son temporales (se crean en la conexión al usarlas, no en una migración) y cada una exige su módulo. Quien
solo ve sus expedientes asignados no usa esta pantalla (tampoco puede tener el módulo de paneles).
"""

from __future__ import annotations

import re
import threading
from datetime import date
from decimal import Decimal

import sqlcipher3

from .bd import ahora, nuevo_id, transaccion
from .terceros import DatoInvalido

TOPE_FILAS = 500
TOPE_PASOS = 20_000                 # llamadas del vigilante, cada 1.000 instrucciones de SQLite
LARGO_MAXIMO = 4000

_TIPO_CLIENTE = ("CASE WHEN t.id IS NULL THEN NULL WHEN t.es_administracion = 1 THEN 'administracion'"
                 " WHEN t.tipo_persona = 'juridica' THEN 'empresa' ELSE 'particular' END")
_BASE = "(SELECT COALESCE(SUM(l.base_cent), 0) FROM main.iva_lineas l WHERE l.operacion_id = o.id)"
TIPOS_GASTO = ("gasto_factura", "gasto_sin_factura", "compra_ue", "servicio_extranjero", "importacion", "multa",
               "rectificativa_recibida")

VISTAS = {
    "vista_expedientes": {
        "modulo": "expedientes", "descripcion": "Expedientes (presupuestos y encargos), uno por fila.",
        "columnas": {"codigo": "código del expediente (E26_014)", "titulo": "título",
                     "estado": "presupuesto, encargo, terminado, rechazado o archivado", "categoria": "categoría",
                     "tipo_encargo": "código del tipo de encargo (CEE_PISO, PROYECTO_DO…)",
                     "procedencia": "de dónde vino el encargo", "cliente": "nombre del cliente",
                     "tipo_cliente": "particular, empresa o administracion",
                     "municipio": "municipio de la obra", "provincia": "provincia de la obra",
                     "fecha_alta": "fecha de alta (AAAA-MM-DD)", "fecha_encargo": "fecha en que se aceptó",
                     "fecha_fin": "fecha en que se terminó"},
        "sql": f"""SELECT e.codigo, e.titulo, e.estado, k.nombre AS categoria, e.tipo_encargo, e.procedencia,
                   t.nombre AS cliente, {_TIPO_CLIENTE} AS tipo_cliente,
                   (SELECT d.valor FROM main.expediente_datos d WHERE d.expediente_id = e.id
                    AND d.campo = 'emplazamiento.municipio' LIMIT 1) AS municipio,
                   (SELECT d.valor FROM main.expediente_datos d WHERE d.expediente_id = e.id
                    AND d.campo = 'emplazamiento.provincia' LIMIT 1) AS provincia,
                   e.fecha_alta, e.fecha_encargo, e.fecha_fin
                   FROM main.expedientes e LEFT JOIN main.terceros t ON t.id = e.cliente_id
                   LEFT JOIN main.categorias_encargo k ON k.codigo = e.categoria"""},
    "vista_presupuestos": {
        "modulo": "honorarios", "descripcion": "Presupuestos (cada versión es una fila).",
        "columnas": {"expediente": "código del expediente", "version": "número de versión", "fecha": "fecha",
                     "estado": "borrador, enviado, aceptado, rechazado o sustituido", "fecha_envio": "fecha de envío",
                     "fecha_respuesta": "fecha de la respuesta del cliente", "tipo_encargo": "código del tipo",
                     "procedencia": "procedencia del expediente", "horas": "horas presupuestadas",
                     "base_cent": "base sin IVA, en céntimos", "total_cent": "total con IVA, en céntimos"},
        "sql": """SELECT e.codigo AS expediente, p.version, p.fecha, p.estado, p.fecha_envio, p.fecha_respuesta,
                  json_extract(p.entrada, '$.tipo') AS tipo_encargo, e.procedencia, p.horas_total AS horas,
                  p.base_cent, p.total_cent
                  FROM main.presupuestos p JOIN main.expedientes e ON e.id = p.expediente_id"""},
    "vista_facturas_emitidas": {
        "modulo": "contabilidad", "descripcion": "Facturas emitidas y rectificativas (vivas), una por fila.",
        "columnas": {"fecha": "fecha de la factura", "numero": "número", "clase": "factura o rectificativa",
                     "expediente": "código del expediente", "cliente": "nombre del cliente",
                     "tipo_cliente": "particular, empresa o administracion", "base_cent": "base, en céntimos",
                     "total_cent": "total con IVA, en céntimos",
                     "pendiente_cent": "lo que falta por cobrar, en céntimos"},
        "sql": f"""SELECT o.fecha, o.referencia AS numero,
                   CASE o.tipo WHEN 'factura_emitida' THEN 'factura' ELSE 'rectificativa' END AS clase,
                   e.codigo AS expediente, t.nombre AS cliente, {_TIPO_CLIENTE} AS tipo_cliente,
                   {_BASE} AS base_cent, o.importe_cent AS total_cent,
                   CASE WHEN o.pendiente = 1 THEN o.importe_cent - COALESCE((SELECT SUM(x.importe_cent)
                        FROM main.operaciones x WHERE x.vinculo_id = o.id AND x.estado = 'activa'), 0)
                        ELSE 0 END AS pendiente_cent
                   FROM main.operaciones o LEFT JOIN main.expedientes e ON e.id = o.expediente_id
                   LEFT JOIN main.terceros t ON t.id = o.tercero_id
                   WHERE o.tipo IN ('factura_emitida', 'rectificativa_emitida') AND o.estado = 'activa'"""},
    "vista_cobros": {
        "modulo": "contabilidad", "descripcion": "Cobros de clientes, uno por fila.",
        "columnas": {"fecha": "fecha del cobro", "cliente": "nombre del cliente", "factura": "número de la factura",
                     "expediente": "código del expediente", "importe_cent": "importe cobrado, en céntimos"},
        "sql": """SELECT o.fecha, t.nombre AS cliente, f.referencia AS factura, e.codigo AS expediente,
                  o.importe_cent
                  FROM main.operaciones o LEFT JOIN main.operaciones f ON f.id = o.vinculo_id
                  LEFT JOIN main.terceros t ON t.id = COALESCE(o.tercero_id, f.tercero_id)
                  LEFT JOIN main.expedientes e ON e.id = COALESCE(o.expediente_id, f.expediente_id)
                  WHERE o.tipo IN ('cobro', 'cobro_proforma') AND o.estado = 'activa'"""},
    "vista_gastos": {
        "modulo": "contabilidad", "descripcion": "Gastos de la actividad (no los personales), uno por fila.",
        "columnas": {"fecha": "fecha", "tipo": "clase de gasto", "concepto": "concepto", "proveedor": "proveedor",
                     "expediente": "código del expediente, si es de uno", "base_cent": "base, en céntimos",
                     "total_cent": "total, en céntimos"},
        "sql": f"""SELECT o.fecha, o.tipo, o.concepto, t.nombre AS proveedor, e.codigo AS expediente,
                   {_BASE} AS base_cent, o.importe_cent AS total_cent
                   FROM main.operaciones o LEFT JOIN main.terceros t ON t.id = o.tercero_id
                   LEFT JOIN main.expedientes e ON e.id = o.expediente_id
                   WHERE o.tipo IN ({', '.join(repr(x) for x in TIPOS_GASTO)}) AND o.estado = 'activa'
                   AND o.ambito = 'actividad'"""},
    "vista_horas": {
        "modulo": "horas", "descripcion": "Partes de horas, uno por fila.",
        "columnas": {"fecha": "día trabajado", "persona": "quién", "expediente": "código del expediente (vacío si "
                     "no es de ninguno)", "actividad": "actividad sin expediente (GESTION, COMERCIAL…)",
                     "tipo": "TECNICO, IMPREVISTO o VIAJE", "horas": "horas"},
        "sql": """SELECT h.fecha, p.nombre AS persona, e.codigo AS expediente, h.actividad, h.tipo, h.horas
                  FROM main.partes_horas h LEFT JOIN main.personas_equipo p ON p.id = h.persona_id
                  LEFT JOIN main.expedientes e ON e.id = h.expediente_id"""},
    "vista_tareas": {
        "modulo": "obra", "descripcion": "Tareas del estudio (sin las anuladas), una por fila.",
        "columnas": {"titulo": "qué hay que hacer", "expediente": "código del expediente (vacío si es del estudio)",
                     "persona": "a quién está asignada", "estado": "pendiente, en_curso, en_espera o hecha",
                     "prioridad": "alta, normal o baja", "vence": "fecha de vencimiento",
                     "dia_previsto": "día previsto", "horas_previstas": "horas previstas",
                     "terminada": "cuándo se terminó"},
        "sql": """SELECT t.titulo, e.codigo AS expediente, p.nombre AS persona, t.estado, t.prioridad, t.vence,
                  t.dia_previsto, t.horas_previstas, substr(t.terminada, 1, 10) AS terminada
                  FROM main.tareas t LEFT JOIN main.expedientes e ON e.id = t.expediente_id
                  LEFT JOIN main.personas_equipo p ON p.id = t.persona_id WHERE t.estado <> 'anulada'"""},
}

FUNCIONES = frozenset({
    "count", "sum", "total", "avg", "min", "max", "round", "abs", "coalesce", "ifnull", "nullif", "iif", "substr",
    "substring", "lower", "upper", "length", "trim", "ltrim", "rtrim", "replace", "instr", "date", "strftime",
    "julianday", "printf", "format", "group_concat", "like", "glob", "sign"})

AVISO = ("Sale del ordenador tu pregunta y la descripción de las vistas que puedes consultar (nombres de vistas y de "
         "columnas). No sale ningún dato: la consulta se hace aquí.")


# --- Vistas -------------------------------------------------------------------------------------------------------

def permitidas(niveles: dict) -> dict:
    return {n: v for n, v in VISTAS.items() if niveles.get(v["modulo"], 0) >= 1}


def asegurar_vistas(con) -> None:
    """Crea (o rehace) las vistas temporales en esta conexión. Temporales: no van a la base ni a la sincronización."""
    for nombre, v in VISTAS.items():
        con.execute(f"DROP VIEW IF EXISTS temp.{nombre}")
        con.execute(f"CREATE TEMP VIEW {nombre} AS {v['sql']}")


def _lecturas(con, nombre: str) -> set[tuple[str, str]]:
    """Las (tabla, columna) que lee una vista: lo único de las tablas que se deja leer a través de ella."""
    leidas: set[tuple[str, str]] = set()

    def anotar(accion, a1, a2, _db, _origen):
        if accion == sqlcipher3.SQLITE_READ:
            leidas.add((a1, a2))
        return sqlcipher3.SQLITE_OK

    con.set_authorizer(anotar)
    try:
        con.execute(f"SELECT * FROM {nombre} LIMIT 0").fetchall()
    finally:
        con.set_authorizer(None)
    return leidas


def descripcion(vistas: dict) -> str:
    """Lo que se le manda a Claude: nombres y columnas, sin filas."""
    partes = []
    for nombre, v in vistas.items():
        columnas = "\n".join(f"  - {c}: {d}" for c, d in v["columnas"].items())
        partes.append(f"{nombre}: {v['descripcion']}\n{columnas}")
    return "\n\n".join(partes)


# --- Comprobar y ejecutar ----------------------------------------------------------------------------------------

_DEFINE_VISTA = re.compile(r"""["`\[]?vista_\w*["`\]]?\s*(\([^)]*\))?\s+as\s*\(""", re.I)


def comprobar(consulta: str) -> str:
    """Lo que se puede ver sin ejecutar. Devuelve la consulta limpia o lanza DatoInvalido con el motivo en llano."""
    texto = (consulta or "").strip()
    while texto.endswith(";"):
        texto = texto[:-1].rstrip()
    if not texto:
        raise DatoInvalido("Claude no ha propuesto ninguna consulta.")
    if len(texto) > LARGO_MAXIMO:
        raise DatoInvalido("La consulta es demasiado larga.")
    if "--" in texto or "/*" in texto:
        raise DatoInvalido("La consulta lleva comentarios: no se ejecuta.")
    if ";" in re.sub(r"'(?:[^']|'')*'", "", texto):
        raise DatoInvalido("La consulta tiene más de una sentencia: no se ejecuta.")
    if not re.match(r"(select|with)\b", texto, re.I):
        raise DatoInvalido("Solo se ejecutan consultas de lectura (SELECT).")
    if re.search(r"\bwith\s+recursive\b", texto, re.I):
        raise DatoInvalido("No se admiten consultas recursivas.")
    if _DEFINE_VISTA.search(texto):
        raise DatoInvalido("La consulta da a una subconsulta el nombre de una vista: no se ejecuta.")
    return texto


class Rechazada(DatoInvalido):
    """Lo que el autorizador no deja hacer."""


def ejecutar(con, consulta: str, vistas: dict, tope: int = TOPE_FILAS) -> dict:
    """Ejecuta una consulta ya comprobada, en solo lectura y solo sobre `vistas`. Devuelve columnas, filas (como mucho
    `tope`) y si se ha recortado."""
    texto = comprobar(consulta)
    asegurar_vistas(con)
    permitidas_ = set(vistas)
    lecturas = {n: _lecturas(con, n) for n in permitidas_}
    hilo = threading.get_ident()
    motivo: list[str] = []

    def autorizar(accion, a1, a2, _db, origen):
        if threading.get_ident() != hilo:          # otro hilo con esta conexión (no debería haberlo): no se toca
            return sqlcipher3.SQLITE_OK
        if accion == sqlcipher3.SQLITE_SELECT:
            return sqlcipher3.SQLITE_OK
        if accion == sqlcipher3.SQLITE_READ:
            if a1 in permitidas_ or (origen in permitidas_ and (a1, a2) in lecturas[origen]):
                return sqlcipher3.SQLITE_OK
            if origen in VISTAS:
                motivo.append(f"usa «{origen}», que es de un módulo que no tienes")
            else:
                motivo.append(f"lee «{a1}», que no es ninguna de tus vistas")
            return sqlcipher3.SQLITE_DENY
        if accion == sqlcipher3.SQLITE_FUNCTION:
            if origen in permitidas_ or (a2 or "").lower() in FUNCIONES:
                return sqlcipher3.SQLITE_OK
            motivo.append(f"usa la función «{a2}», que no está permitida")
            return sqlcipher3.SQLITE_DENY
        motivo.append("intenta algo que no es leer")
        return sqlcipher3.SQLITE_DENY

    pasos = [0]

    def vigilar():
        pasos[0] += 1
        return 1 if pasos[0] > TOPE_PASOS else 0

    con.execute("PRAGMA query_only = ON")
    con.set_authorizer(autorizar)
    con.set_progress_handler(vigilar, 1000)
    try:
        cursor = con.execute(texto)
        filas = cursor.fetchmany(tope + 1)
        columnas = [d[0] for d in cursor.description or []]
    except sqlcipher3.DatabaseError as exc:
        if motivo:
            raise Rechazada("La consulta " + motivo[0] + ": no se ejecuta.") from exc
        if pasos[0] > TOPE_PASOS:
            raise DatoInvalido("La consulta tarda demasiado: se ha parado.") from exc
        raise DatoInvalido(f"La consulta no es válida: {exc}") from exc
    finally:
        con.set_progress_handler(None, 0)
        con.set_authorizer(None)
        con.execute("PRAGMA query_only = OFF")
    return {"columnas": columnas, "filas": [tuple(f) for f in filas[:tope]], "recortado": len(filas) > tope}


# --- Preguntar ----------------------------------------------------------------------------------------------------------

INSTRUCCIONES = (
    "Eres el asistente de consultas de CerenGEST, el programa de gestión de un estudio de arquitectura español. "
    "Recibes una pregunta en español y la lista de vistas de SQLite (solo lectura) que se pueden consultar, con sus "
    "columnas. Escribe UNA sola consulta SELECT de SQLite que responda a la pregunta usando solo esas vistas y "
    "columnas. Reglas: solo SELECT (o WITH … SELECT, sin RECURSIVE); sin comentarios ni punto y coma; no pongas a "
    "una subconsulta un nombre que empiece por «vista_»; las fechas son texto AAAA-MM-DD (usa substr, date o "
    "strftime); los importes están en céntimos, en columnas que acaban en _cent: no los conviertas y, si los sumas, "
    "llama al resultado con un nombre que también acabe en _cent. Si la pregunta no se puede responder con esas "
    "vistas, deja la consulta vacía y dilo en la explicación. Devuelve solo un objeto JSON con dos claves: "
    "\"consulta\" y \"explicacion\" (una frase en llano que diga qué calcula la consulta, por ejemplo «Suma de las "
    "facturas emitidas en 2026 a clientes que son administración»).")


def _claude(con, instrucciones: str, texto: str, referencia: str) -> str:
    """El paso que sale del ordenador (se sustituye en las pruebas)."""
    from . import lector_claude

    return lector_claude.redactar(con, instrucciones, texto, referencia)


def disponible() -> str | None:
    from . import lector_claude

    motivo = lector_claude.disponible()
    return motivo.replace("Leer con Claude", "Usar Claude") if motivo else None


def _anotar(con, id_p: str, pregunta: str, vistas: dict, usuario, *, consulta=None, explicacion=None,
            estado: str, motivo=None, filas=None) -> None:
    with transaccion(con):
        con.execute("""INSERT INTO preguntas_datos (id, pregunta, consulta, explicacion, vistas, estado, motivo, filas,
                       usuario_id, creado) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    (id_p, pregunta, consulta, explicacion, ",".join(vistas), estado, motivo, filas, usuario, ahora()))


def preguntar(con, pregunta: str, niveles: dict, usuario: str | None = None, hoy: date | None = None) -> dict:
    """Manda la pregunta (y la descripción de las vistas permitidas) a Claude, comprueba y ejecuta lo que devuelve.
    Devuelve {id, pregunta, consulta, explicacion, columnas, filas, recortado, error}."""
    from .lector_claude import _json

    pregunta = " ".join((pregunta or "").split())
    if not pregunta:
        raise DatoInvalido("Escribe la pregunta.", campo="pregunta")
    if len(pregunta) > 500:
        raise DatoInvalido("La pregunta es demasiado larga (como mucho 500 caracteres).", campo="pregunta")
    vistas = permitidas(niveles)
    if not vistas:
        raise DatoInvalido("No tienes ninguno de los módulos de los que salen las vistas.")
    motivo = disponible()
    if motivo:
        raise DatoInvalido(motivo)
    id_p = nuevo_id()
    texto = f"Hoy es {(hoy or date.today()).isoformat()}.\n\nPregunta: {pregunta}\n\nVistas:\n{descripcion(vistas)}"
    respuesta = _claude(con, INSTRUCCIONES, texto, f"pregunta:{id_p}")
    try:
        datos = _json(respuesta)
    except DatoInvalido:
        _anotar(con, id_p, pregunta, vistas, usuario, estado="error", motivo="Claude no ha devuelto una consulta.")
        raise DatoInvalido("Claude no ha devuelto una consulta. Prueba a escribir la pregunta de otra forma.")
    consulta = str(datos.get("consulta") or "").strip()
    explicacion = str(datos.get("explicacion") or "").strip()[:500]
    salida = {"id": id_p, "pregunta": pregunta, "consulta": consulta, "explicacion": explicacion, "columnas": [],
              "filas": [], "recortado": False, "error": None}
    try:
        r = ejecutar(con, consulta, vistas)
    except DatoInvalido as exc:
        estado = "rechazada" if consulta and (isinstance(exc, Rechazada) or not _pasa(consulta)) else "error"
        salida["error"] = str(exc) if consulta else (explicacion or str(exc))
        _anotar(con, id_p, pregunta, vistas, usuario, consulta=consulta or None, explicacion=explicacion or None,
                estado=estado, motivo=str(exc))
        return salida
    salida.update(r)
    _anotar(con, id_p, pregunta, vistas, usuario, consulta=consulta, explicacion=explicacion, estado="ejecutada",
            filas=len(r["filas"]))
    return salida


def _pasa(consulta: str) -> bool:
    try:
        comprobar(consulta)
        return True
    except DatoInvalido:
        return False


def recientes(con, usuario: str | None = None, limite: int = 15) -> list:
    return con.execute("SELECT * FROM preguntas_datos WHERE usuario_id IS ? ORDER BY creado DESC LIMIT ?",
                       (usuario, limite)).fetchall()


def repetir(con, id_pregunta: str, niveles: dict, usuario: str | None) -> dict:
    """Vuelve a ejecutar aquí una consulta ya hecha (sin preguntar a Claude): para verla otra vez o sacarla a Excel.
    Con las vistas que tiene ahora quien la repite."""
    p = con.execute("SELECT * FROM preguntas_datos WHERE id = ?", (id_pregunta,)).fetchone()
    if p is None or p["usuario_id"] != usuario or p["estado"] != "ejecutada":
        raise DatoInvalido("Esa consulta no está disponible.")
    r = ejecutar(con, p["consulta"], permitidas(niveles))
    return {"id": p["id"], "pregunta": p["pregunta"], "consulta": p["consulta"], "explicacion": p["explicacion"],
            "error": None, **r}


# --- Presentación ----------------------------------------------------------------------------------------------------

def es_importe(columna: str) -> bool:
    return columna.lower().endswith("_cent")


def titulo_columna(columna: str) -> str:
    return (columna[:-5] + " (€)" if es_importe(columna) else columna).replace("_", " ")


def valor(columna: str, v):
    """Para la pantalla y el Excel: los céntimos, en euros (Decimal, sin coma flotante)."""
    if v is None:
        return None
    if es_importe(columna) and isinstance(v, (int, float)) and not isinstance(v, bool):
        return Decimal(str(v)) / 100
    return v


def celdas(resultado: dict) -> list[list[tuple[str, bool]]]:
    """Las filas como texto para la pantalla: (texto, es un número). Los importes, en euros al céntimo."""
    from decimal import ROUND_HALF_UP

    from . import formato
    from .documentos import numero

    salida = []
    for fila in resultado["filas"]:
        linea = []
        for c, v in zip(resultado["columnas"], fila):
            if v is None:
                linea.append(("", False))
            elif es_importe(c) and isinstance(v, (int, float)) and not isinstance(v, bool):
                cent = Decimal(str(v)).quantize(Decimal(1), rounding=ROUND_HALF_UP)
                linea.append((formato.euros(int(cent)), True))
            elif isinstance(v, (int, float)) and not isinstance(v, bool):
                linea.append((numero(Decimal(str(v)).quantize(Decimal("0.01")) if isinstance(v, float) else v), True))
            else:
                linea.append((str(v), False))
        salida.append(linea)
    return salida


def excel(resultado: dict) -> bytes:
    import io

    from openpyxl import Workbook

    from .excel import anadir_fila

    libro = Workbook()
    hoja = libro.active
    hoja.title = "Resultado"
    anadir_fila(hoja, [resultado["pregunta"]])
    anadir_fila(hoja, [resultado["explicacion"] or ""])
    anadir_fila(hoja, [])
    anadir_fila(hoja, [titulo_columna(c) for c in resultado["columnas"]])
    for fila in resultado["filas"]:
        anadir_fila(hoja, [valor(c, v) for c, v in zip(resultado["columnas"], fila)])
    salida = io.BytesIO()
    libro.save(salida)
    return salida.getvalue()
