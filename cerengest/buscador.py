"""Buscador general (P4, tarea 4).

Busca en expedientes (código, título, emplazamiento), clientes y proveedores (nombre, NIF, población), presupuestos
(código del expediente y versión), facturas emitidas y recibidas (número) y proformas (número). Sin tildes ni
mayúsculas, todas las palabras escritas. Solo devuelve lo de los módulos y expedientes que el usuario puede ver.
"""

from __future__ import annotations

import unicodedata

from . import terceros as ter
from . import usuarios as us

LIMITE = 15


def _plano(texto) -> str:
    t = unicodedata.normalize("NFKD", str(texto or "")).encode("ascii", "ignore").decode()
    return " ".join(t.lower().split())


def _casa(palabras: list[str], *campos) -> bool:
    texto = " ".join(_plano(c) for c in campos if c)
    return all(p in texto for p in palabras)


def buscar(con, texto: str, usuario: str | None) -> dict[str, list[dict]]:
    palabras = _plano(texto).split()
    grupos: dict[str, list[dict]] = {"expedientes": [], "terceros": [], "presupuestos": [], "facturas": [],
                                      "proformas": []}
    if not palabras or not usuario:
        return grupos
    niveles = us.permisos(con, usuario)
    sql_alcance, params = us.filtro_expedientes(con, usuario)

    if niveles.get("expedientes", 0) >= 1:
        filas = con.execute(
            """SELECT e.id, e.codigo, e.titulo, e.estado, t.nombre AS cliente,
                      (SELECT group_concat(valor, ' ') FROM expediente_datos d WHERE d.expediente_id = e.id AND d.fase = ''
                       AND d.campo IN ('emplazamiento.direccion', 'emplazamiento.municipio',
                                       'emplazamiento.ref_catastral')) AS emplazamiento
               FROM expedientes e LEFT JOIN terceros t ON t.id = e.cliente_id WHERE 1 = 1""" + sql_alcance
            + " ORDER BY e.codigo DESC", params).fetchall()
        grupos["expedientes"] = [dict(f) for f in filas
                                 if _casa(palabras, f["codigo"], f["titulo"], f["emplazamiento"], f["cliente"])][:LIMITE]

    if niveles.get("clientes", 0) >= 1:
        grupos["terceros"] = ter.buscar(con, texto, limite=LIMITE)

    visibles = us.expedientes_visibles(con, usuario)          # None = todos
    def visible(id_e):
        return visibles is None or id_e in visibles

    if niveles.get("honorarios", 0) >= 1:
        for f in con.execute("""SELECT p.id, p.version, p.estado, p.fecha, p.total_cent, p.expediente_id, e.codigo,
                                       e.titulo FROM presupuestos p JOIN expedientes e ON e.id = p.expediente_id
                                ORDER BY p.fecha DESC"""):
            if visible(f["expediente_id"]) and _casa(palabras, f["codigo"], f"v{f['version']}", f["titulo"]):
                grupos["presupuestos"].append(dict(f))
                if len(grupos["presupuestos"]) >= LIMITE:
                    break
        for f in con.execute("""SELECT pf.id, pf.numero, pf.fecha, pf.total_cent, pf.expediente_id, e.codigo
                                FROM proformas pf JOIN expedientes e ON e.id = pf.expediente_id ORDER BY pf.fecha DESC"""):
            if visible(f["expediente_id"]) and _casa(palabras, f["numero"], f["codigo"]):
                grupos["proformas"].append(dict(f))
                if len(grupos["proformas"]) >= LIMITE:
                    break

    if niveles.get("contabilidad", 0) >= 1:
        for f in con.execute("""SELECT o.id, o.tipo, o.fecha, o.referencia, o.concepto, o.importe_cent, t.nombre AS tercero
                                FROM operaciones o LEFT JOIN terceros t ON t.id = o.tercero_id
                                WHERE o.estado = 'activa' AND COALESCE(o.referencia, '') <> ''
                                AND o.tipo IN ('factura_emitida', 'gasto_factura') ORDER BY o.fecha DESC"""):
            if _casa(palabras, f["referencia"], f["tercero"]):
                grupos["facturas"].append(dict(f))
                if len(grupos["facturas"]) >= LIMITE:
                    break
    return grupos
