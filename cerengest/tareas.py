"""Tareas del estudio (P18): quién hace qué, con su tablero y su plan de la semana.

Una tarea puede ser de un expediente o del estudio en general. Es del módulo `obra` («Seguimiento de encargos»), que
ya tienen empleados y colaboradores; quien solo ve sus expedientes asignados ve solo las tareas de esos expedientes
(las que no son de ninguno no le llegan ni a la pantalla ni a su equipo).

- **Estados:** pendiente, en curso, en espera y hecha son las columnas del tablero; anulada la quita (no se borra).
- **Orden:** cada tarea tiene su puesto dentro de su columna; al cambiar de columna va al final, salvo que se diga
  delante de cuál.
- **De dónde sale:** de un paso del encargo (al terminarla, el paso queda hecho), de un correo archivado, de una nota
  del bloc o de una anotación de clase «tarea» de la agenda (que queda anulada para no salir dos veces).
- **Horas:** un parte de horas de un expediente puede decir a qué tarea fue; la tarea enseña lo apuntado frente a lo
  previsto.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from .bd import ahora, nuevo_id, transaccion, usuario_actual
from .terceros import DatoInvalido

ESTADOS = {"pendiente": "Pendiente", "en_curso": "En curso", "en_espera": "En espera", "hecha": "Hecha",
           "anulada": "Anulada"}
COLUMNAS = ("pendiente", "en_curso", "en_espera", "hecha")
ABIERTAS = ("pendiente", "en_curso", "en_espera")
PRIORIDADES = {"alta": "Alta", "normal": "Normal", "baja": "Baja"}
ORIGENES = {"paso": "Paso del encargo", "correo": "Correo archivado", "nota": "Nota del bloc",
            "agenda": "Anotación de la agenda"}
LARGO_TITULO = 200

_CAMPOS = ("titulo", "detalle", "expediente_id", "persona_id", "vence", "dia_previsto", "horas_previstas", "prioridad")


# --- Comprobaciones ---------------------------------------------------------------------------------------------------

def _texto(valor) -> str | None:
    return (str(valor).strip() or None) if valor is not None else None


def _fecha(valor, campo: str) -> str | None:
    valor = _texto(valor)
    if not valor:
        return None
    try:
        return date.fromisoformat(valor).isoformat()
    except ValueError as ex:
        raise DatoInvalido("Fecha no válida (AAAA-MM-DD).", campo=campo) from ex


def _horas(valor) -> float | None:
    valor = _texto(valor)
    if not valor:
        return None
    try:
        h = Decimal(valor.replace(",", "."))
    except ArithmeticError as ex:
        raise DatoInvalido("Escribe las horas con un número (1,5).", campo="horas_previstas") from ex
    if not 0 < h <= 1000:
        raise DatoInvalido("Las horas previstas, entre 0 y 1000.", campo="horas_previstas")
    return float(h)        # horas, no dinero: la columna es REAL como en los partes de horas


def _limpiar(con, datos: dict) -> dict:
    d = {k: datos.get(k) for k in _CAMPOS if k in datos}
    if "titulo" in d:
        d["titulo"] = _texto(d["titulo"])
        if not d["titulo"]:
            raise DatoInvalido("Escribe qué hay que hacer.", campo="titulo")
        if len(d["titulo"]) > LARGO_TITULO:
            raise DatoInvalido(f"El título, en menos de {LARGO_TITULO} letras (el resto, en el detalle).",
                               campo="titulo")
    if "detalle" in d:
        d["detalle"] = _texto(d["detalle"])
    if "expediente_id" in d:
        d["expediente_id"] = _texto(d["expediente_id"])
        if d["expediente_id"] and not con.execute("SELECT 1 FROM expedientes WHERE id = ?",
                                                  (d["expediente_id"],)).fetchone():
            raise DatoInvalido("No existe ese expediente.", campo="expediente_id")
    if "persona_id" in d:
        d["persona_id"] = _texto(d["persona_id"])
        if d["persona_id"] and not con.execute("SELECT 1 FROM personas_equipo WHERE id = ?",
                                               (d["persona_id"],)).fetchone():
            raise DatoInvalido("Elige una persona del estudio.", campo="persona_id")
    for campo in ("vence", "dia_previsto"):
        if campo in d:
            d[campo] = _fecha(d[campo], campo)
    if "horas_previstas" in d:
        d["horas_previstas"] = _horas(d["horas_previstas"])
    if "prioridad" in d:
        d["prioridad"] = _texto(d["prioridad"]) or "normal"
        if d["prioridad"] not in PRIORIDADES:
            raise DatoInvalido("Prioridad: alta, normal o baja.", campo="prioridad")
    return d


def obtener(con, id_tarea: str):
    fila = con.execute("SELECT * FROM tareas WHERE id = ?", (id_tarea or "",)).fetchone()
    if fila is None:
        raise DatoInvalido("Esa tarea no existe.")
    return fila


def _al_final(con, estado: str) -> int:
    return con.execute("SELECT COALESCE(MAX(orden), 0) + 1 FROM tareas WHERE estado = ?", (estado,)).fetchone()[0]


# --- Crear y cambiar --------------------------------------------------------------------------------------------------

def crear(con, titulo: str, *, detalle=None, expediente_id=None, persona_id=None, vence=None, dia_previsto=None,
          horas_previstas=None, prioridad="normal", origen: str | None = None, origen_id: str | None = None) -> str:
    d = _limpiar(con, dict(titulo=titulo, detalle=detalle, expediente_id=expediente_id, persona_id=persona_id,
                           vence=vence, dia_previsto=dia_previsto, horas_previstas=horas_previstas,
                           prioridad=prioridad))
    if origen is not None and origen not in ORIGENES:
        raise DatoInvalido("Origen desconocido.")
    id_t = nuevo_id()
    marca = ahora()
    with transaccion(con):
        con.execute(
            """INSERT INTO tareas (id, titulo, detalle, expediente_id, persona_id, creada_por, vence, dia_previsto,
                   horas_previstas, prioridad, estado, orden, origen, origen_id, creada, modificada)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'pendiente', ?, ?, ?, ?, ?)""",
            (id_t, d["titulo"], d["detalle"], d["expediente_id"], d["persona_id"], usuario_actual.get(), d["vence"],
             d["dia_previsto"], d["horas_previstas"], d["prioridad"], _al_final(con, "pendiente"), origen, origen_id,
             marca, marca))
    return id_t


def guardar(con, id_tarea: str, datos: dict) -> None:
    """Cambia los datos de una tarea (no su estado: eso es `mover`)."""
    t = obtener(con, id_tarea)
    if t["estado"] == "anulada":
        raise DatoInvalido("Esa tarea está anulada: recupérala antes de cambiarla.")
    d = _limpiar(con, datos)
    if t["origen"] == "paso" and "expediente_id" in d and d["expediente_id"] != t["expediente_id"]:
        raise DatoInvalido("Esta tarea sale de un paso de su encargo: no se cambia de expediente.",
                           campo="expediente_id")
    if (d.get("expediente_id", t["expediente_id"]) != t["expediente_id"]
            and con.execute("SELECT 1 FROM partes_horas WHERE tarea_id = ?", (id_tarea,)).fetchone()):
        raise DatoInvalido("Ya tiene horas apuntadas en su expediente: no se cambia de expediente.",
                           campo="expediente_id")
    cambios = {k: v for k, v in d.items() if v != t[k]}
    if not cambios:
        return
    with transaccion(con):
        con.execute(f"UPDATE tareas SET {', '.join(f'{c} = ?' for c in cambios)}, modificada = ? WHERE id = ?",
                    [*cambios.values(), ahora(), id_tarea])


def mover(con, id_tarea: str, estado: str, antes_de: str | None = None, *, hoy: date | None = None) -> None:
    """Pasa la tarea a la columna `estado` (o la recoloca en la suya), delante de `antes_de` o al final.

    Al pasar a «hecha» queda la marca de cuándo y, si salió de un paso del encargo, el paso se marca hecho. Al
    reabrirla, el paso no se toca (puede haberse hecho por otro camino)."""
    if estado not in ESTADOS:
        raise DatoInvalido("Estado desconocido.")
    t = obtener(con, id_tarea)
    if t["estado"] == "anulada" and estado != "pendiente":
        raise DatoInvalido("Una tarea anulada solo se puede recuperar como pendiente.")
    with transaccion(con):
        marca = ahora()
        terminada = t["terminada"]
        if estado == "hecha" and t["estado"] != "hecha":
            terminada = marca
        elif estado != "hecha":
            terminada = None
        if estado == "anulada":
            con.execute("UPDATE tareas SET estado = 'anulada', terminada = NULL, modificada = ? WHERE id = ?",
                        (marca, id_tarea))
            return
        columna = [f[0] for f in con.execute("SELECT id FROM tareas WHERE estado = ? AND id <> ? ORDER BY orden, creada",
                                             (estado, id_tarea))]
        puesto = columna.index(antes_de) if antes_de in columna else len(columna)
        columna.insert(puesto, id_tarea)
        for n, id_c in enumerate(columna, start=1):
            if id_c == id_tarea:
                con.execute("UPDATE tareas SET estado = ?, orden = ?, terminada = ?, modificada = ? WHERE id = ?",
                            (estado, n, terminada, marca, id_tarea))
            else:
                con.execute("UPDATE tareas SET orden = ? WHERE id = ? AND orden <> ?", (n, id_c, n))
        if estado == "hecha" and t["estado"] != "hecha" and t["origen"] == "paso" and t["origen_id"]:
            from . import seguimiento

            paso = con.execute("SELECT hecho, anulado FROM expediente_pasos WHERE id = ?", (t["origen_id"],)).fetchone()
            if paso is not None and not paso["hecho"] and not paso["anulado"]:
                seguimiento.marcar_paso(con, t["origen_id"], True, (hoy or date.today()).isoformat(),
                                        f"Tarea terminada: {t['titulo']}")


def anular(con, id_tarea: str) -> None:
    mover(con, id_tarea, "anulada")


def comentar(con, id_tarea: str, texto: str) -> str:
    obtener(con, id_tarea)
    texto = _texto(texto)
    if not texto:
        raise DatoInvalido("Escribe el comentario.", campo="texto")
    id_c = nuevo_id()
    with transaccion(con):
        con.execute("INSERT INTO tarea_comentarios (id, tarea_id, texto, usuario_id, creado) VALUES (?, ?, ?, ?, ?)",
                    (id_c, id_tarea, texto, usuario_actual.get(), ahora()))
    return id_c


def comentarios(con, id_tarea: str):
    return con.execute("""SELECT c.*, COALESCE(u.nombre, c.usuario_id) AS quien FROM tarea_comentarios c
                          LEFT JOIN usuarios u ON u.id = c.usuario_id WHERE c.tarea_id = ? ORDER BY c.creado""",
                       (id_tarea,)).fetchall()


# --- Altas rápidas desde otro sitio -----------------------------------------------------------------------------------

def _abierta_de(con, origen: str, origen_id: str):
    return con.execute(f"SELECT id FROM tareas WHERE origen = ? AND origen_id = ? AND estado IN {ABIERTAS}",
                       (origen, origen_id)).fetchone()


def desde_paso(con, id_paso: str, persona_id: str | None = None) -> str:
    """«Convertir en tarea» un paso del encargo: al terminar la tarea, el paso se marca hecho."""
    p = con.execute("SELECT * FROM expediente_pasos WHERE id = ?", (id_paso or "",)).fetchone()
    if p is None or p["anulado"]:
        raise DatoInvalido("Ese paso no existe.")
    if p["hecho"]:
        raise DatoInvalido("Ese paso ya está hecho.")
    if _abierta_de(con, "paso", id_paso):
        raise DatoInvalido("Ese paso ya tiene una tarea abierta.")
    if persona_id is None:
        fila = con.execute("SELECT responsable_id FROM expedientes WHERE id = ?", (p["expediente_id"],)).fetchone()
        persona_id = fila[0] if fila else None
    return crear(con, p["texto"], expediente_id=p["expediente_id"], persona_id=persona_id, origen="paso",
                 origen_id=id_paso)


def desde_correo(con, id_correo: str, persona_id: str | None = None) -> str:
    c = con.execute("SELECT * FROM correos WHERE id = ?", (id_correo or "",)).fetchone()
    if c is None:
        raise DatoInvalido("Ese correo no existe.")
    if _abierta_de(con, "correo", id_correo):
        raise DatoInvalido("Ese correo ya tiene una tarea abierta.")
    asunto = (c["asunto"] or "(sin asunto)").strip()
    quien = c["de"] if c["sentido"] == "recibido" else f"para {c['para'] or ''}"
    return crear(con, f"Correo: {asunto}"[:LARGO_TITULO], expediente_id=c["expediente_id"], persona_id=persona_id,
                 detalle=f"{quien} · {c['fecha'][:10]}", origen="correo", origen_id=id_correo)


def desde_nota(con, id_nota: str, persona_id: str | None = None) -> str:
    n = con.execute("SELECT * FROM notas_expediente WHERE id = ?", (id_nota or "",)).fetchone()
    if n is None or n["anulada"]:
        raise DatoInvalido("Esa nota no existe.")
    if _abierta_de(con, "nota", id_nota):
        raise DatoInvalido("Esa nota ya tiene una tarea abierta.")
    texto = (n["texto"] or n["resumen"] or "").strip()
    primera = texto.splitlines()[0] if texto else f"Nota del {n['fecha']}"
    return crear(con, primera[:LARGO_TITULO], expediente_id=n["expediente_id"], persona_id=persona_id,
                 detalle=texto if texto != primera else None, origen="nota", origen_id=id_nota)


def desde_anotacion(con, id_evento: str, ctx) -> str:
    """«Pasar a tarea» una anotación de clase «tarea» de la agenda. La anotación queda anulada (no se borra), así no
    sale dos veces en la agenda."""
    from . import agenda_anotaciones as an

    fila = an.obtener(con, id_evento)
    if fila["clase"] != "tarea" or fila["estado"] != "pendiente":
        raise DatoInvalido("Solo se pasan a tarea las anotaciones de clase «tarea» pendientes.")
    if fila["repeticion"]:
        raise DatoInvalido("Una anotación que se repite no se pasa a tarea.")
    if not ctx.puede("obra", 2):
        raise DatoInvalido("Para crear tareas hace falta el permiso de edición del seguimiento de encargos.")
    persona = con.execute("SELECT persona_id FROM agenda_participantes WHERE evento_id = ? ORDER BY persona_id LIMIT 1",
                          (id_evento,)).fetchone()
    with transaccion(con):
        id_t = crear(con, fila["titulo"], detalle=fila["nota"], expediente_id=fila["expediente_id"],
                     persona_id=persona[0] if persona else ctx.persona, vence=fila["fecha"], origen="agenda",
                     origen_id=id_evento)
        an.anular(con, id_evento, ctx)
    return id_t


# --- Consultas --------------------------------------------------------------------------------------------------------

_SELECT = """SELECT t.*, e.codigo, e.titulo AS expediente_titulo, p.nombre AS persona,
                    (SELECT COALESCE(SUM(h.horas), 0) FROM partes_horas h WHERE h.tarea_id = t.id) AS horas_apuntadas
             FROM tareas t LEFT JOIN expedientes e ON e.id = t.expediente_id
             LEFT JOIN personas_equipo p ON p.id = t.persona_id"""


def lista(con, filtro: str = "", params=(), *, persona: str | None = None, expediente: str | None = None,
          estados=COLUMNAS, desde: str | None = None, hasta: str | None = None):
    """Tareas visibles (`filtro`: el alcance del usuario sobre `t.expediente_id`), por columna y puesto.

    `desde`/`hasta`: solo las que tienen día previsto en ese intervalo."""
    sql = _SELECT + f" WHERE t.estado IN ({', '.join('?' for _ in estados)})" + filtro
    valores = [*estados, *params]
    if persona == "-":
        sql += " AND t.persona_id IS NULL"
    elif persona:
        sql += " AND t.persona_id = ?"
        valores.append(persona)
    if expediente == "-":
        sql += " AND t.expediente_id IS NULL"
    elif expediente:
        sql += " AND t.expediente_id = ?"
        valores.append(expediente)
    if desde:
        sql += " AND t.dia_previsto >= ?"
        valores.append(desde)
    if hasta:
        sql += " AND t.dia_previsto <= ?"
        valores.append(hasta)
    return con.execute(sql + " ORDER BY t.orden, t.creada", valores).fetchall()


def ficha(con, id_tarea: str):
    fila = con.execute(_SELECT + " WHERE t.id = ?", (id_tarea,)).fetchone()
    if fila is None:
        raise DatoInvalido("Esa tarea no existe.")
    return fila


def de_expediente(con, id_expediente: str, *, cerradas: bool = False):
    estados = (*COLUMNAS, "anulada") if cerradas else ABIERTAS
    return lista(con, " AND t.expediente_id = ?", [id_expediente], estados=estados)


def abiertas_de_pasos(con, id_expediente: str) -> dict[str, str]:
    """{paso: tarea} de los pasos de un expediente que tienen una tarea abierta."""
    return dict(con.execute(f"SELECT origen_id, id FROM tareas WHERE origen = 'paso' AND expediente_id = ?"
                            f" AND estado IN {ABIERTAS}", (id_expediente,)).fetchall())


def para_horas(con, filtro: str = "", params=()):
    """Tareas abiertas de expediente para elegir al apuntar un parte (las visibles)."""
    return con.execute(f"""SELECT t.id, t.titulo, t.expediente_id, e.codigo FROM tareas t
                           JOIN expedientes e ON e.id = t.expediente_id
                           WHERE t.estado IN {ABIERTAS}{filtro} ORDER BY e.codigo DESC, t.orden""",
                       list(params)).fetchall()


def vencida(t, hoy: date | None = None) -> bool:
    return bool(t["vence"] and t["estado"] in ABIERTAS and t["vence"] < (hoy or date.today()).isoformat())
