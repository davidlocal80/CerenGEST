"""Expedientes y su ficha de datos generales.

La ficha guarda cada dato con un nombre fijo (p. ej. `obra.pem`). Los datos
marcados «por fase» pueden tener un valor distinto en cada fase (básico,
ejecución, final de obra...); al leer una fase, lo que no tenga valor propio se
toma del valor general.
"""

from __future__ import annotations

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
    "fecha_alta", "fecha_visita", "importe_cent", "notas",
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


def cambiar_estado(con, id_expediente: str, estado: str) -> None:
    if estado not in ESTADOS:
        raise DatoInvalido(f"Estado no válido: {estado}.")
    with transaccion(con):
        con.execute(
            "UPDATE expedientes SET estado = ?, modificado = ? WHERE id = ?",
            (estado, ahora(), id_expediente),
        )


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
    """Guarda un dato de la ficha. Valor vacío = borrar el dato."""
    if fase not in FASES:
        raise DatoInvalido(f"Fase no válida: {fase}.")
    campo = con.execute("SELECT * FROM campos_ficha WHERE campo = ?", (nombre_campo,)).fetchone()
    if campo is None:
        raise DatoInvalido(f"Campo desconocido: {nombre_campo}.")
    if fase and not campo["por_fase"]:
        raise DatoInvalido(f"{campo['etiqueta']} no varía por fase: guárdalo como dato general.")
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


def ficha(con, id_expediente: str, fase: str = "") -> dict[str, str]:
    """Todos los datos del expediente con nombre fijo, listos para plantillas.

    Incluye los de la ficha, el expediente, el cliente, los promotores y los técnicos.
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

    # Valor general primero; el de la fase pedida lo sobrescribe.
    filas = con.execute(
        "SELECT campo, fase, valor FROM expediente_datos WHERE expediente_id = ? AND fase IN ('', ?)"
        " ORDER BY fase",
        (id_expediente, fase),
    ).fetchall()
    for f in filas:
        datos[f["campo"]] = f["valor"]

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
