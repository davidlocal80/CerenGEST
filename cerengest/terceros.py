"""Terceros (clientes, proveedores, promotores) y catálogo de técnicos."""

from __future__ import annotations

from . import nif as nifmod
from .bd import ahora, nuevo_id, transaccion

_CAMPOS_TERCERO = {
    "codigo", "tipo_persona", "nombre", "nif", "direccion", "cp", "municipio",
    "provincia", "pais", "telefono", "email", "notas", "es_cliente", "es_proveedor", "baja",
}
_CAMPOS_TECNICO = {
    "tercero_id", "nombre", "nif", "titulacion", "colegio", "num_colegiado", "interno", "activo",
}


class DatoInvalido(ValueError):
    pass


def _preparar_nif(datos: dict) -> None:
    """Normaliza el NIF. Si no es válido, se rechaza: mejor corregirlo al darlo de alta."""
    if datos.get("nif"):
        try:
            nif = nifmod.validar(datos["nif"])
        except nifmod.NifInvalido as exc:
            raise DatoInvalido(f"NIF {datos['nif']}: {exc}") from exc
        datos["nif"] = nif.valor
        if "tipo_persona" not in datos:
            datos["tipo_persona"] = "juridica" if nif.tipo == "cif" else "fisica"


def _comprobar_campos(datos: dict, permitidos: set[str]) -> None:
    sobran = set(datos) - permitidos
    if sobran:
        raise DatoInvalido(f"Campos desconocidos: {', '.join(sorted(sobran))}.")


def crear_tercero(con, **datos) -> str:
    _comprobar_campos(datos, _CAMPOS_TERCERO)
    if not (datos.get("nombre") or "").strip():
        raise DatoInvalido("El nombre es obligatorio.")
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


def modificar_tercero(con, id_tercero: str, **cambios) -> None:
    _comprobar_campos(cambios, _CAMPOS_TERCERO)
    if "nombre" in cambios and not (cambios["nombre"] or "").strip():
        raise DatoInvalido("El nombre es obligatorio.")
    _preparar_nif(cambios)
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
