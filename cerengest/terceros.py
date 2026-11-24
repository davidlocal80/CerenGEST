"""Terceros (clientes, proveedores, promotores) y catálogo de técnicos."""

from __future__ import annotations

from . import nif as nifmod
from .bd import ahora, nuevo_id, transaccion

_CAMPOS_TERCERO = {
    "codigo", "tipo_persona", "nombre", "nif", "direccion", "cp", "municipio",
    "provincia", "pais", "telefono", "email", "notas", "es_cliente", "es_proveedor", "baja", "exige_pedido",
    "tipo_identificador", "dias_pago", "posible_cliente",
}
_CAMPOS_TECNICO = {
    "tercero_id", "nombre", "nif", "titulacion", "colegio", "num_colegiado", "interno", "activo",
}


class DatoInvalido(ValueError):
    """Error de un dato escrito por el usuario. `campo` dice qué casilla hay que corregir, si se sabe."""

    def __init__(self, mensaje: str, campo: str | None = None):
        super().__init__(mensaje)
        self.campo = campo


def _preparar_nif(datos: dict, pais_actual: str | None = None, tipo_actual: str | None = None) -> None:
    """Normaliza el NIF, su tipo y el país. Si no es válido, se rechaza: mejor corregirlo al darlo de alta.

    Un NIF-IVA de otro país de la UE (DE…, FR…) pone ese país si no se ha dicho otro. Con pasaporte,
    documento del país, certificado de residencia u otro documento no se comprueba el formato.
    """
    if datos.get("pais") is not None:
        datos["pais"] = (datos["pais"] or "ES").strip().upper()[:2] or "ES"
    if "tipo_identificador" in datos:
        datos["tipo_identificador"] = datos["tipo_identificador"] or None
        if datos["tipo_identificador"] and datos["tipo_identificador"] not in nifmod.TIPOS_IDENTIFICADOR:
            raise DatoInvalido(f"Tipo de identificador desconocido: {datos['tipo_identificador']}.",
                               "tipo_identificador")
    if "nif" in datos and not datos["nif"]:
        datos["nif"] = None
        datos["tipo_identificador"] = None
    if datos.get("nif"):
        tipo = datos["tipo_identificador"] if "tipo_identificador" in datos else tipo_actual
        try:
            nif = nifmod.validar(datos["nif"], datos.get("pais") or pais_actual, tipo)
        except nifmod.NifInvalido as exc:
            raise DatoInvalido(f"Identificador {datos['nif']}: {exc}", "nif") from exc
        datos["nif"] = nif.valor
        datos["tipo_identificador"] = tipo or nifmod.tipo_identificador(nif)
        if nif.tipo == "ue" and (datos.get("pais") or pais_actual or "ES") == "ES":
            datos["pais"] = nifmod.PAIS_DEL_PREFIJO.get(nif.valor[:2], nif.valor[:2])
        elif (nif.tipo == "extranjero" and not tipo and nif.valor.startswith("GB")
              and (datos.get("pais") or pais_actual or "ES") == "ES"):
            datos["pais"] = "GB"
        if "tipo_persona" not in datos:
            juridica = nif.tipo in ("cif", "ue", "extranjero") and datos["tipo_identificador"] != "pasaporte"
            datos["tipo_persona"] = "juridica" if juridica else "fisica"


def _comprobar_campos(datos: dict, permitidos: set[str]) -> None:
    sobran = set(datos) - permitidos
    if sobran:
        raise DatoInvalido(f"Campos desconocidos: {', '.join(sorted(sobran))}.")


def crear_tercero(con, **datos) -> str:
    _comprobar_campos(datos, _CAMPOS_TERCERO)
    if not (datos.get("nombre") or "").strip():
        raise DatoInvalido("El nombre es obligatorio.", "nombre")
    _dias_pago(datos)
    _preparar_nif(datos)
    datos.update(id=nuevo_id(), creado=ahora(), modificado=ahora())
    columnas = ", ".join(datos)
    huecos = ", ".join("?" for _ in datos)
    with transaccion(con):
        if datos.get("codigo") and con.execute(
            "SELECT 1 FROM terceros WHERE codigo = ?", (datos["codigo"],)
        ).fetchone():
            raise DatoInvalido(f"Ya existe un tercero con el código {datos['codigo']}.")
        con.execute(f"INSERT INTO terceros ({columnas}) VALUES ({huecos})", list(datos.values()))
    return datos["id"]


def _dias_pago(datos: dict) -> None:
    """P10: días de pago (vacío = los de CerenGEST, 30)."""
    if "dias_pago" not in datos:
        return
    v = str(datos["dias_pago"] if datos["dias_pago"] is not None else "").strip()
    if not v:
        datos["dias_pago"] = None
    elif not v.isdigit() or int(v) > 365:
        raise DatoInvalido("Días de pago: un número de 0 a 365.", "dias_pago")
    else:
        datos["dias_pago"] = int(v)


def modificar_tercero(con, id_tercero: str, **cambios) -> None:
    _comprobar_campos(cambios, _CAMPOS_TERCERO)
    _dias_pago(cambios)
    if "nombre" in cambios and not (cambios["nombre"] or "").strip():
        raise DatoInvalido("El nombre es obligatorio.", "nombre")
    actual = con.execute("SELECT pais, tipo_identificador FROM terceros WHERE id = ?", (id_tercero,)).fetchone()
    _preparar_nif(cambios, actual[0] if actual else None, actual[1] if actual else None)
    if not cambios:
        return
    cambios["modificado"] = ahora()
    asignaciones = ", ".join(f"{c} = ?" for c in cambios)
    with transaccion(con):
        cur = con.execute(
            f"UPDATE terceros SET {asignaciones} WHERE id = ?", [*cambios.values(), id_tercero]
        )
        if cur.rowcount == 0:
            raise DatoInvalido("No existe ese tercero.")


def buscar_terceros(con, texto: str, limite: int = 50):
    """Busca por nombre, NIF o código (sin distinguir mayúsculas)."""
    patron = f"%{texto.strip()}%"
    nif_normal = nifmod.normalizar(texto)
    return con.execute(
        """SELECT * FROM terceros
           WHERE baja = 0 AND (nombre LIKE ? OR codigo LIKE ? OR nif LIKE ?)
           ORDER BY nombre COLLATE NOCASE LIMIT ?""",
        (patron, patron, f"%{nif_normal}%", limite),
    ).fetchall()


def crear_tecnico(con, **datos) -> str:
    _comprobar_campos(datos, _CAMPOS_TECNICO)
    if not (datos.get("nombre") or "").strip():
        raise DatoInvalido("El nombre del técnico es obligatorio.")
    if datos.get("nif"):
        _preparar_nif(datos)
        datos.pop("tipo_persona", None)
    datos.update(id=nuevo_id(), creado=ahora(), modificado=ahora())
    columnas = ", ".join(datos)
    huecos = ", ".join("?" for _ in datos)
    with transaccion(con):
        con.execute(f"INSERT INTO tecnicos ({columnas}) VALUES ({huecos})", list(datos.values()))
    return datos["id"]


def tecnicos_activos(con):
    return con.execute(
        "SELECT * FROM tecnicos WHERE activo = 1 ORDER BY interno DESC, nombre COLLATE NOCASE"
    ).fetchall()


def _plano(texto: str | None) -> str:
    """Minúsculas y sin tildes, para buscar «perez» y encontrar «Pérez»."""
    import unicodedata

    t = unicodedata.normalize("NFKD", texto or "").encode("ascii", "ignore").decode()
    return t.lower()


def buscar(con, texto: str, *, tipo: str = "", limite: int = 15) -> list[dict]:
    """Terceros cuyo nombre, NIF, código o población contienen todas las palabras escritas.

    Primero los que empiezan por lo escrito. tipo = «clientes» o «proveedores» deja solo esos (P3B: David quiere
    los desplegables separados; un tercero que es las dos cosas sale en los dos).
    """
    palabras = _plano(texto).split()
    if not palabras:
        return []
    filas = con.execute("SELECT id, codigo, nombre, nif, municipio, es_cliente, es_proveedor, posible_cliente"
                        " FROM terceros WHERE baja = 0").fetchall()
    encontrados = []
    for f in filas:
        nombre = _plano(f["nombre"])
        texto_fila = " ".join(_plano(x) for x in (f["nombre"], f["nif"], f["codigo"], f["municipio"]) if x)
        # P19: un posible cliente sale entre los clientes, para poder abrirle su primer expediente
        if ((tipo == "clientes" and not (f["es_cliente"] or f["posible_cliente"]))
                or (tipo == "proveedores" and not f["es_proveedor"])):
            continue
        if all(p in texto_fila for p in palabras):
            encontrados.append(((not nombre.startswith(palabras[0]), nombre), f))
    encontrados.sort(key=lambda x: x[0])
    return [{"id": f["id"], "nombre": f["nombre"], "nif": f["nif"] or "", "municipio": f["municipio"] or ""}
            for _, f in encontrados[:limite]]


def alta_rapida(con, nombre: str, tipo: str) -> dict:
    """Alta desde un desplegable (P3B): el proveedor o cliente con ese nombre; si ya existe con otro papel (un
    cliente que ahora es proveedor), se le añade el papel en vez de duplicarlo."""
    if tipo not in ("clientes", "proveedores"):
        raise DatoInvalido("Tipo de tercero no válido.")
    nombre = " ".join((nombre or "").split())
    if not nombre:
        raise DatoInvalido("Escribe el nombre.", campo="nombre")
    columna = "es_cliente" if tipo == "clientes" else "es_proveedor"
    for f in con.execute("SELECT id, nombre FROM terceros WHERE baja = 0").fetchall():
        if " ".join(_plano(f["nombre"]).split()) == _plano(nombre):
            with transaccion(con):
                con.execute(f"UPDATE terceros SET {columna} = 1, modificado = ? WHERE id = ?", (ahora(), f["id"]))
            return {"id": f["id"], "nombre": f["nombre"], "nuevo": False}
    id_t = crear_tercero(con, nombre=nombre, pais="ES", **{columna: 1})
    return {"id": id_t, "nombre": nombre, "nuevo": True}


def por_nif(con, nif: str):
    """El tercero activo con ese NIF (ya normalizado), si existe."""
    return con.execute("SELECT * FROM terceros WHERE nif = ? AND baja = 0", (nif,)).fetchone()


def crear_cliente_si_no_existe(con, **datos) -> str:
    """Da de alta un cliente nuevo; si su NIF ya está en la base, avisa en vez de duplicarlo."""
    if datos.get("nif"):
        _preparar_nif(datos)
        existente = por_nif(con, datos["nif"])
        if existente:
            raise DatoInvalido(f"Ya existe «{existente['nombre']}» con el NIF {datos['nif']}: "
                               "búscalo en la lista en lugar de crearlo de nuevo.", "nif")
    return crear_tercero(con, es_cliente=1, **datos)


# --- Clientes y proveedores activos (P7, tarea 5) --------------------------------------------------------------------

def clientes_activos(con, anio: int) -> list:
    """Clientes con algún expediente que en ese año estuvo entre aceptado (encargo) y terminado."""
    return con.execute(
        """SELECT * FROM terceros WHERE id IN (
               SELECT cliente_id FROM expedientes WHERE cliente_id IS NOT NULL AND fecha_encargo IS NOT NULL
               AND fecha_encargo <= ? AND (fecha_fin IS NULL OR fecha_fin >= ?))
           ORDER BY nombre COLLATE NOCASE""", (f"{anio}-12-31", f"{anio}-01-01")).fetchall()


def proveedores_activos(con, anio: int) -> list:
    """Proveedores con alguna operación en ese año o en el anterior, o con saldo pendiente (en cualquier sentido)."""
    return con.execute(
        """SELECT * FROM terceros WHERE es_proveedor = 1 AND (
               id IN (SELECT tercero_id FROM operaciones WHERE estado = 'activa' AND tercero_id IS NOT NULL
                      AND substr(fecha, 1, 4) IN (?, ?))
               OR id IN (SELECT tercero_id FROM apuntes WHERE tercero_id IS NOT NULL
                         AND (cuenta LIKE '40%' OR cuenta LIKE '41%')
                         GROUP BY tercero_id HAVING SUM(debe_cent - haber_cent) <> 0))
           ORDER BY nombre COLLATE NOCASE""", (str(anio), str(anio - 1))).fetchall()
