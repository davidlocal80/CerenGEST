"""Expedientes y su ficha de datos generales.

La ficha guarda cada dato con un nombre fijo (p. ej. `obra.pem`). Los datos
marcados «por fase» pueden tener un valor distinto en cada fase (básico,
ejecución, final de obra...); al leer una fase, lo que no tenga valor propio se
toma del valor general.
"""

from __future__ import annotations

import json
import re
from datetime import date
from decimal import Decimal, InvalidOperation

from .bd import ahora, nuevo_id, transaccion
from .terceros import DatoInvalido

ESTADOS = ("presupuesto", "encargo", "terminado", "rechazado", "archivado")
PAPELES_PERSONA = ("promotor", "representante")
PAPELES_TECNICO = (
    "proyectista", "director_obra", "director_ejecucion", "coordinador_seguridad", "otro",
)
FASES = ("", "basico", "ejecucion", "final_obra")

_CAMPOS_EXPEDIENTE = {
    "codigo", "titulo", "tipo_encargo", "categoria", "estado", "cliente_id", "procedencia",
    "fecha_alta", "fecha_visita", "importe_cent", "notas", "responsable_id", "fecha_entrega",
}


def crear_expediente(con, codigo: str, titulo: str, **datos) -> str:
    datos = {"codigo": codigo.strip(), "titulo": titulo.strip(), **datos}
    sobran = set(datos) - _CAMPOS_EXPEDIENTE
    if sobran:
        raise DatoInvalido(f"Campos desconocidos: {', '.join(sorted(sobran))}.")
    if not datos["codigo"] or not datos["titulo"]:
        raise DatoInvalido("El código y el título del expediente son obligatorios.")
    if datos.get("estado", "presupuesto") not in ESTADOS:
        raise DatoInvalido(f"Estado no válido: {datos['estado']}.")
    from . import categorias

    if not datos.get("categoria"):
        datos["categoria"] = categorias.de_tipo(datos.get("tipo_encargo"))
    if datos["categoria"] and not categorias.existe(con, datos["categoria"]):
        raise DatoInvalido(f"Categoría de encargo desconocida: {datos['categoria']}.")
    datos.setdefault("fecha_alta", date.today().isoformat())
    datos.update(id=nuevo_id(), creado=ahora(), modificado=ahora())
    columnas = ", ".join(datos)
    huecos = ", ".join("?" for _ in datos)
    with transaccion(con):
        if con.execute("SELECT 1 FROM expedientes WHERE codigo = ?", (datos["codigo"],)).fetchone():
            raise DatoInvalido(f"Ya existe el expediente {datos['codigo']}.", "codigo")
        con.execute(f"INSERT INTO expedientes ({columnas}) VALUES ({huecos})", list(datos.values()))
    return datos["id"]


def cambiar_categoria(con, id_expediente: str, categoria: str | None) -> None:
    from . import categorias

    categoria = categoria or None
    if categoria and not categorias.existe(con, categoria):
        raise DatoInvalido(f"Categoría de encargo desconocida: {categoria}.")
    with transaccion(con):
        con.execute("UPDATE expedientes SET categoria = ?, modificado = ? WHERE id = ?",
                    (categoria, ahora(), id_expediente))


def cambiar_estado(con, id_expediente: str, estado: str, fecha: str | None = None) -> None:
    """Cambia el estado. P7: anota cuándo se aceptó el encargo y cuándo terminó (para saber qué clientes están
    activos cada año): la fecha de encargo se pone la primera vez que pasa a «encargo»; la de fin, al terminarlo o
    archivarlo, y se quita si vuelve a «encargo»."""
    if estado not in ESTADOS:
        raise DatoInvalido(f"Estado no válido: {estado}.")
    fecha = fecha or date.today().isoformat()
    with transaccion(con):
        con.execute(
            "UPDATE expedientes SET estado = ?, modificado = ? WHERE id = ?",
            (estado, ahora(), id_expediente),
        )
        if estado == "encargo":
            con.execute("UPDATE expedientes SET fecha_encargo = COALESCE(fecha_encargo, ?), fecha_fin = NULL"
                        " WHERE id = ?", (fecha, id_expediente))
            from .seguimiento import copiar_pasos

            copiar_pasos(con, id_expediente)          # P9: la lista de pasos de su tipo de encargo
        elif estado in ("terminado", "archivado"):
            con.execute("UPDATE expedientes SET fecha_fin = COALESCE(fecha_fin, ?) WHERE id = ?"
                        " AND fecha_encargo IS NOT NULL", (fecha, id_expediente))



def cambiar_visita(con, id_expediente: str, fecha: str | None) -> None:
    """P17: fecha de la visita al encargo (vacía la quita)."""
    if not con.execute("SELECT 1 FROM expedientes WHERE id = ?", (id_expediente,)).fetchone():
        raise DatoInvalido("Ese expediente no existe.")
    valor = (fecha or "").strip() or None
    if valor:
        try:
            valor = date.fromisoformat(valor).isoformat()
        except ValueError as exc:
            raise DatoInvalido("Escribe una fecha válida.", campo="fecha") from exc
    with transaccion(con):
        con.execute("UPDATE expedientes SET fecha_visita = ?, modificado = ? WHERE id = ?",
                    (valor, ahora(), id_expediente))


def cambiar_planificacion(con, id_expediente: str, **datos) -> None:
    """Responsable, plazo y opciones de planificación del expediente (P3). Solo cambia lo que se pasa.

    - `fecha_entrega`: la primera que se pone queda también como plazo inicial (para ver cuánto se amplía).
    - `horas_faltan`: corrección a mano de las horas pendientes, con la fecha de hoy; vacío la quita.
    - `plan_paralelo` exige `plan_horas_semana`.
    """
    fila = con.execute("SELECT * FROM expedientes WHERE id = ?", (id_expediente,)).fetchone()
    if fila is None:
        raise DatoInvalido("Ese expediente no existe.")
    cambios: dict = {}

    def fecha(campo):
        valor = (datos[campo] or "").strip()
        if not valor:
            return None
        try:
            return date.fromisoformat(valor).isoformat()
        except ValueError as exc:
            raise DatoInvalido("Escribe una fecha válida.", campo=campo) from exc

    def numero(campo, nombre):
        valor = str(datos[campo] or "").strip()
        if not valor:
            return None
        try:
            n = leer_numero(valor)
        except Exception as exc:
            raise DatoInvalido(f"{nombre}: «{valor}» no es un número.", campo=campo) from exc
        if n < 0:
            raise DatoInvalido(f"{nombre}: no puede ser negativo.", campo=campo)
        return float(n)

    if "responsable_id" in datos:
        r = datos["responsable_id"] or None
        if r and not con.execute("SELECT 1 FROM personas_equipo WHERE id = ?", (r,)).fetchone():
            raise DatoInvalido("Esa persona del estudio no existe.", campo="responsable_id")
        cambios["responsable_id"] = r
    if "fecha_entrega" in datos:
        cambios["fecha_entrega"] = fecha("fecha_entrega")
        if cambios["fecha_entrega"] and not fila["fecha_entrega_inicial"]:
            cambios["fecha_entrega_inicial"] = cambios["fecha_entrega"]
    if "plan_no_antes" in datos:
        cambios["plan_no_antes"] = fecha("plan_no_antes")
    if "horas_faltan" in datos:
        h = numero("horas_faltan", "Horas que faltan")
        if h != fila["horas_faltan"]:
            cambios["horas_faltan"] = h
            cambios["horas_faltan_fecha"] = date.today().isoformat() if h is not None else None
    if "plan_horas_semana" in datos:
        h = numero("plan_horas_semana", "Horas por semana")
        if h == 0:
            raise DatoInvalido("Horas por semana: déjalo vacío o pon más de 0.", campo="plan_horas_semana")
        cambios["plan_horas_semana"] = h
    if "plan_paralelo" in datos:
        cambios["plan_paralelo"] = 1 if datos["plan_paralelo"] else 0
    horas_semana = cambios.get("plan_horas_semana", fila["plan_horas_semana"])
    if cambios.get("plan_paralelo", fila["plan_paralelo"]) and not horas_semana:
        raise DatoInvalido("Para llevarlo en paralelo, di cuántas horas por semana se le dedican.",
                           campo="plan_horas_semana")
    if not cambios:
        return
    cambios["modificado"] = ahora()
    with transaccion(con):
        con.execute(f"UPDATE expedientes SET {', '.join(f'{c} = ?' for c in cambios)} WHERE id = ?",
                    [*cambios.values(), id_expediente])


def asignar_persona(con, id_expediente: str, id_tercero: str, papel: str = "promotor", orden: int = 1):
    if papel not in PAPELES_PERSONA:
        raise DatoInvalido(f"Papel no válido: {papel}.")
    with transaccion(con):
        con.execute(
            "INSERT OR REPLACE INTO expediente_personas VALUES (?, ?, ?, ?)",
            (id_expediente, id_tercero, papel, orden),
        )


def asignar_tecnico(con, id_expediente: str, id_tecnico: str, papel: str) -> None:
    if papel not in PAPELES_TECNICO:
        raise DatoInvalido(f"Papel no válido: {papel}.")
    with transaccion(con):
        con.execute(
            "INSERT OR IGNORE INTO expediente_tecnicos VALUES (?, ?, ?)",
            (id_expediente, id_tecnico, papel),
        )


def leer_numero(texto: str) -> Decimal:
    """Lee un número escrito a la española o con punto decimal.

    «245.000» → 245000 · «245.000,50» → 245000.50 · «186,40» → 186.40 · «186.4» → 186.4
    """
    texto = texto.strip().replace(" ", "").replace("€", "")
    if "," in texto:
        texto = texto.replace(".", "").replace(",", ".")
    elif re.fullmatch(r"-?\d{1,3}(\.\d{3})+", texto):
        texto = texto.replace(".", "")
    return Decimal(texto)


def quitar_persona(con, id_expediente: str, id_tercero: str, papel: str) -> None:
    with transaccion(con):
        con.execute(
            "DELETE FROM expediente_personas WHERE expediente_id = ? AND tercero_id = ? AND papel = ?",
            (id_expediente, id_tercero, papel),
        )


def quitar_tecnico(con, id_expediente: str, id_tecnico: str, papel: str) -> None:
    with transaccion(con):
        con.execute(
            "DELETE FROM expediente_tecnicos WHERE expediente_id = ? AND tecnico_id = ? AND papel = ?",
            (id_expediente, id_tecnico, papel),
        )


def siguiente_codigo(con, anio: int | None = None) -> str:
    """Propone el siguiente código con el formato del estudio: E26_001, E26_002..."""
    anio = anio or date.today().year
    prefijo = f"E{anio % 100:02d}_"
    filas = con.execute("SELECT codigo FROM expedientes WHERE codigo LIKE ?", (prefijo + "%",)).fetchall()
    numeros = [int(f[0][len(prefijo):]) for f in filas if f[0][len(prefijo):].isdigit()]
    return f"{prefijo}{max(numeros, default=0) + 1:03d}"


def _validar_valor(campo, valor) -> str | None:
    """Comprueba el valor según el tipo del campo y lo devuelve como texto."""
    if valor is None or valor == "":
        return None
    tipo = campo["tipo"]
    texto = str(valor).strip()
    if tipo in ("numero", "importe"):
        try:
            numero = leer_numero(texto)
        except InvalidOperation as exc:
            raise DatoInvalido(f"{campo['etiqueta']}: «{valor}» no es un número.") from exc
        return str(numero)
    if tipo == "fecha":
        try:
            return date.fromisoformat(texto).isoformat()
        except ValueError as exc:
            raise DatoInvalido(f"{campo['etiqueta']}: la fecha debe ser AAAA-MM-DD.") from exc
    if tipo == "lista":
        opciones = (campo["opciones"] or "").split("|")
        if texto not in opciones:
            raise DatoInvalido(f"{campo['etiqueta']}: «{valor}» no está entre {', '.join(opciones)}.")
    if tipo == "si_no" and texto not in ("si", "no"):
        raise DatoInvalido(f"{campo['etiqueta']}: debe ser «si» o «no».")
    return texto


def fijar_dato(con, id_expediente: str, nombre_campo: str, valor, fase: str = "") -> None:
    """Guarda un dato de la ficha. Valor vacío = borrar el dato.

    Desde P3B la ficha es única (sin fases): para conservar cómo estaba se guarda una versión (`ficha.py`)."""
    if fase:
        raise DatoInvalido("La ficha ya no va por fases: guarda una versión para conservar la anterior.")
    campo = con.execute("SELECT * FROM campos_ficha WHERE campo = ?", (nombre_campo,)).fetchone()
    if campo is None:
        raise DatoInvalido(f"Campo desconocido: {nombre_campo}.")
    texto = _validar_valor(campo, valor)
    with transaccion(con):
        if texto is None:
            con.execute(
                "DELETE FROM expediente_datos WHERE expediente_id = ? AND campo = ? AND fase = ?",
                (id_expediente, nombre_campo, fase),
            )
        else:
            con.execute(
                """INSERT INTO expediente_datos (expediente_id, campo, fase, valor, modificado)
                   VALUES (?, ?, ?, ?, ?)
                   ON CONFLICT (expediente_id, campo, fase)
                   DO UPDATE SET valor = excluded.valor, modificado = excluded.modificado""",
                (id_expediente, nombre_campo, fase, texto, ahora()),
            )


def ficha(con, id_expediente: str, fase: str = "", version: str | None = None) -> dict[str, str]:
    """Todos los datos del expediente con nombre fijo, listos para plantillas.

    Incluye los de la ficha, el expediente, el cliente, los promotores y los técnicos. `fase` ya no se usa (P3B);
    con `version` (id de `ficha_versiones`), los datos de la ficha son los de esa versión.
    """
    exp = con.execute("SELECT * FROM expedientes WHERE id = ?", (id_expediente,)).fetchone()
    if exp is None:
        raise DatoInvalido("No existe ese expediente.")
    datos: dict[str, str] = {
        "expediente.codigo": exp["codigo"],
        "expediente.titulo": exp["titulo"],
        "expediente.tipo_encargo": exp["tipo_encargo"] or "",
        "expediente.categoria": (con.execute("SELECT nombre FROM categorias_encargo WHERE codigo = ?",
                                             (exp["categoria"],)).fetchone() or [""])[0],
        "expediente.fecha_alta": exp["fecha_alta"],
    }

    from . import ficha as ficha_mod

    v = ficha_mod.version(con, version) if version else None
    if v is not None and v["expediente_id"] == id_expediente:
        datos.update(json.loads(v["datos"]))
    else:
        datos.update(ficha_mod.vigentes(con, id_expediente))

    personas = con.execute(
        """SELECT ep.papel, t.* FROM expediente_personas ep JOIN terceros t ON t.id = ep.tercero_id
           WHERE ep.expediente_id = ? ORDER BY ep.papel, ep.orden""",
        (id_expediente,),
    ).fetchall()
    contador: dict[str, int] = {}
    for p in personas:
        n = contador[p["papel"]] = contador.get(p["papel"], 0) + 1
        prefijo = p["papel"] if n == 1 else f"{p['papel']}{n}"
        for c in ("nombre", "nif", "direccion", "cp", "municipio", "provincia", "telefono", "email"):
            datos[f"{prefijo}.{c}"] = p[c] or ""

    tecnicos = con.execute(
        """SELECT et.papel, t.* FROM expediente_tecnicos et JOIN tecnicos t ON t.id = et.tecnico_id
           WHERE et.expediente_id = ? ORDER BY et.papel, t.nombre""",
        (id_expediente,),
    ).fetchall()
    for t in tecnicos:
        for c in ("nombre", "nif", "titulacion", "colegio", "num_colegiado"):
            datos.setdefault(f"{t['papel']}.{c}", t[c] or "")
    return datos
