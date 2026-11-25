"""Movimientos del banco que son de la otra entidad vinculada (P24).

En los dos sentidos del vínculo de P15 (la comunidad y la entidad de un socio):

- **En el origen**, un movimiento del extracto se marca «es de (la otra)». Se apunta contra la cuenta que hay entre
  las dos: en la comunidad, la cuenta corriente del socio (los tipos de siempre: `socio_retira` como préstamo o
  devolución si sale, `socio_aporta` si entra); en la entidad de la persona, «Cuenta con la comunidad» (5521,
  `es_de_la_comunidad`). Y sale un archivo cifrado con la clave del vínculo a la carpeta de exportaciones, como las
  imputaciones: lo trae una persona en la otra entidad.
- **En el destino**, el archivo se trae a una bandeja (`movimientos_entre`, una sola vez por movimiento) y alguien
  lo confirma o lo rechaza. La persona lo confirma como algo suyo (`de_la_comunidad`, contra «lo personal»); la
  comunidad, con el formulario de siempre, pagado o cobrado por el socio, con su factura si la tiene.
- **Nunca el mismo extracto en las dos:** el archivo lleva el IBAN del banco de origen; si se importa un extracto
  de esa cuenta en la otra entidad, se avisa.

Entre entidades solo pasa ese archivo, y solo cuando una persona lo pide.
"""

from __future__ import annotations

from pathlib import Path

from . import imputaciones as imp
from .bd import ahora, transaccion, usuario_actual
from .terceros import DatoInvalido

CLASE = "movimiento"


def _papel(con) -> str:
    """El papel del vínculo de esta entidad: «socio» en la de una persona, «comunidad» en la comunidad."""
    from . import operaciones as op

    return "socio" if op.es_persona(con) else "comunidad"


def otras(con) -> list:
    """Vínculos activos a los que se puede mandar un movimiento desde esta entidad."""
    return imp.vinculos(con, _papel(con))


def nombre_archivo(id_op: str) -> str:
    return f"movimiento_{id_op}{imp.EXTENSION}"


def marcar(con, id_m: str, id_vinculo: str, carpeta: Path | str | None) -> dict:
    """El movimiento `id_m` del extracto es de la otra entidad: se apunta y se escribe su archivo.
    Devuelve {"operacion", "ruta"} (ruta None sin carpeta de exportaciones)."""
    from . import bancos
    from . import operaciones as op

    mov = bancos.obtener(con, id_m)
    if mov["estado"] != "pendiente":
        raise DatoInvalido("Ese movimiento ya está apuntado o ignorado.")
    vinculo = next((v for v in otras(con) if v["id"] == id_vinculo), None)
    if vinculo is None:
        raise DatoInvalido("Elige la entidad vinculada.")
    sale = mov["importe_cent"] < 0
    importe = f"{abs(mov['importe_cent']) / 100:.2f}".replace(".", ",")
    concepto = (mov["concepto"] or "").strip() or "Movimiento del banco"
    if _papel(con) == "socio":                 # P25: contra la cuenta de esa entidad vinculada
        tipo, datos = "es_de_la_comunidad", {"fecha": mov["fecha"], "importe": importe, "banco": mov["banco"],
                                             "sentido": "sale" if sale else "entra", "concepto": concepto,
                                             "vinculo": vinculo["id"]}
    else:
        tipo = "socio_retira" if sale else "socio_aporta"
        datos = {"fecha": mov["fecha"], "importe": importe, "banco": mov["banco"], "socio": vinculo["socio"],
                 "concepto": f"Es de {vinculo['nombre']}: {concepto}", **({"corriente": "1"} if sale else {})}
    iban = con.execute("SELECT iban FROM bolsas WHERE codigo = ?", (mov["banco"],)).fetchone()
    with transaccion(con):
        id_op = op.apuntar(con, tipo, datos)
        bancos._enlazar(con, id_m, id_op)
    contenido = {"clase": CLASE, "origen": _papel(con), "id": id_op, "sentido": "sale" if sale else "entra", "fecha": mov["fecha"],
                 "importe_cent": abs(mov["importe_cent"]), "concepto": concepto,
                 "iban_origen": iban[0] if iban else None, "enviado_en": ahora()}
    ruta = None
    if carpeta:
        destino = Path(carpeta) / imp.SUBCARPETA
        destino.mkdir(parents=True, exist_ok=True)
        ruta = destino / nombre_archivo(id_op)
        ruta.write_bytes(imp.cifrar(vinculo, contenido))
    return {"operacion": id_op, "ruta": ruta}


# --- En el destino: traer, confirmar y rechazar ----------------------------------------------------------------

def _papel_destino(con) -> str:
    return _papel(con)


def en_carpeta(con, carpeta: Path | str | None) -> list[dict]:
    """Archivos de movimientos de la carpeta de exportaciones que son para esta entidad y aún no están en la
    bandeja. Solo lee."""
    if not carpeta or not (Path(carpeta) / imp.SUBCARPETA).is_dir():
        return []
    ya = {f[0] for f in con.execute("SELECT id FROM movimientos_entre")}
    salida = []
    for ruta in sorted((Path(carpeta) / imp.SUBCARPETA).glob(f"movimiento_*{imp.EXTENSION}")):
        try:
            vinculo, contenido = imp.descifrar(con, ruta.read_bytes(), _papel_destino(con))
        except (DatoInvalido, OSError):
            continue
        # la clave del vínculo es la misma en las dos: lo que manda esta entidad no es para ella
        if (contenido.get("clase") == CLASE and contenido.get("origen") != _papel(con)
                and contenido.get("id") not in ya):
            salida.append({"archivo": ruta.name, "de": vinculo["nombre"], **contenido})
    return salida


def traer(con, carpeta: Path | str | None) -> int:
    """Trae a la bandeja todos los movimientos nuevos de la carpeta. Devuelve cuántos."""
    nuevos = 0
    for c in en_carpeta(con, carpeta):
        vinculo, _ = imp.descifrar(con, (Path(carpeta) / imp.SUBCARPETA / c["archivo"]).read_bytes(),
                                   _papel_destino(con))
        with transaccion(con):
            hecho = con.execute(
                "INSERT OR IGNORE INTO movimientos_entre (id, vinculo_id, sentido, fecha, importe_cent, concepto,"
                " iban_origen, recibido) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (c["id"], vinculo["id"], c["sentido"], c["fecha"], int(c["importe_cent"]), c.get("concepto"),
                 c.get("iban_origen"), ahora())).rowcount
        nuevos += hecho
    return nuevos


def bandeja(con, *, todos: bool = False) -> list:
    sql = ("SELECT m.*, v.nombre AS de, v.socio FROM movimientos_entre m JOIN vinculos_entidad v ON v.id = m.vinculo_id"
           + ("" if todos else " WHERE m.estado = 'pendiente'") + " ORDER BY m.fecha DESC, m.recibido DESC")
    return con.execute(sql).fetchall()


def obtener(con, id_e: str):
    fila = con.execute("SELECT m.*, v.nombre AS de, v.socio FROM movimientos_entre m"
                       " JOIN vinculos_entidad v ON v.id = m.vinculo_id WHERE m.id = ?", (id_e,)).fetchone()
    if fila is None:
        raise DatoInvalido("Ese movimiento no está en la bandeja.")
    return fila


def _resolver(con, id_e: str, estado: str, id_op: str | None) -> None:
    cambiados = con.execute("UPDATE movimientos_entre SET estado = ?, operacion_id = ?, resuelto = ?, resuelto_por = ?"
                            " WHERE id = ? AND estado = 'pendiente'",
                            (estado, id_op, ahora(), usuario_actual.get(), id_e)).rowcount
    if not cambiados:
        raise DatoInvalido("Ese movimiento ya está confirmado o rechazado.")


def confirmar_persona(con, id_e: str) -> str:
    """En la entidad de la persona: lo que la comunidad pagó o cobró es suyo (contra «lo personal»)."""
    from . import operaciones as op

    m = obtener(con, id_e)
    if m["estado"] != "pendiente":
        raise DatoInvalido("Ese movimiento ya está confirmado o rechazado.")
    with transaccion(con):
        id_op = op.apuntar(con, "de_la_comunidad", {
            "fecha": m["fecha"], "importe": f"{m['importe_cent'] / 100:.2f}".replace(".", ","),
            "sentido": m["sentido"], "concepto": m["concepto"] or "", "vinculo": m["vinculo_id"]})
        _resolver(con, id_e, "confirmado", id_op)
    return id_op


def formulario_comunidad(con, id_e: str) -> tuple[str, dict]:
    """En la comunidad: (tipo, datos) del formulario de siempre, pagado o cobrado por el socio. Si el socio pagó algo
    de la comunidad, un gasto (con factura si la tiene); si cobró algo de la comunidad, un cobro."""
    from . import operaciones as op

    m = obtener(con, id_e)
    importe = f"{m['importe_cent'] / 100:.2f}".replace(".", ",")
    if op.es_grupo(con):        # P25: en una pareja o familia, un gasto o un ingreso de lo común que hizo el miembro
        tipo = "gasto_personal" if m["sentido"] == "sale" else "ingreso_personal"
        return tipo, {"fecha": m["fecha"], "importe": importe, "banco": m["socio"], "concepto": m["concepto"] or ""}
    if m["sentido"] == "sale":
        return "gasto_sin_factura", {"fecha": m["fecha"], "importe": importe, "banco": m["socio"],
                                     "concepto": m["concepto"] or ""}
    return "cobro", {"fecha": m["fecha"], "importe": importe, "banco": m["socio"]}


def confirmar_con(con, id_e: str, id_op: str) -> None:
    """En la comunidad, tras apuntarlo con su formulario."""
    with transaccion(con):
        _resolver(con, id_e, "confirmado", id_op)


def rechazar(con, id_e: str) -> None:
    with transaccion(con):
        _resolver(con, id_e, "rechazado", None)


def iban_de_la_otra(con, iban: str | None) -> str | None:
    """Si un extracto es de una cuenta de la otra entidad (por los movimientos que han llegado de ella), su nombre."""
    if not iban:
        return None
    fila = con.execute("SELECT v.nombre FROM movimientos_entre m JOIN vinculos_entidad v ON v.id = m.vinculo_id"
                       " WHERE replace(upper(m.iban_origen), ' ', '') = replace(upper(?), ' ', '') LIMIT 1",
                       (iban,)).fetchone()
    return fila[0] if fila else None
