"""P7, tarea 5: clientes y proveedores activos."""

import re

from cerengest import entidad
from cerengest import expedientes as exp
from cerengest import operaciones as op
from cerengest import terceros as ter
from cerengest.contabilidad import Linea, registrar_asiento


def _nombres(filas):
    return [f["nombre"] for f in filas]


def test_cliente_activo_entre_encargo_y_fin(con):
    largo = ter.crear_tercero(con, nombre="Cliente largo", es_cliente=1)
    corto = ter.crear_tercero(con, nombre="Cliente corto", es_cliente=1)
    ter.crear_tercero(con, nombre="Solo presupuesto", es_cliente=1)
    e1 = exp.crear_expediente(con, "E24_001", "Obra larga", cliente_id=largo)
    e2 = exp.crear_expediente(con, "E25_001", "CEE", cliente_id=corto)
    # aceptado en 2024 y terminado dos años después: activo en 2024, 2025 y 2026
    exp.cambiar_estado(con, e1, "encargo", "2024-06-01")
    exp.cambiar_estado(con, e1, "terminado", "2026-03-15")
    exp.cambiar_estado(con, e2, "encargo", "2025-02-01")
    exp.cambiar_estado(con, e2, "terminado", "2025-02-20")
    assert _nombres(ter.clientes_activos(con, 2023)) == []
    assert _nombres(ter.clientes_activos(con, 2024)) == ["Cliente largo"]
    assert _nombres(ter.clientes_activos(con, 2025)) == ["Cliente corto", "Cliente largo"]
    assert _nombres(ter.clientes_activos(con, 2026)) == ["Cliente largo"]
    assert _nombres(ter.clientes_activos(con, 2027)) == []


def test_fechas_de_encargo_y_fin(con):
    e = exp.crear_expediente(con, "E26_001", "Uno")
    exp.cambiar_estado(con, e, "encargo", "2026-01-10")
    exp.cambiar_estado(con, e, "encargo", "2026-05-10")           # no cambia la primera fecha de encargo
    exp.cambiar_estado(con, e, "terminado", "2026-06-01")
    exp.cambiar_estado(con, e, "archivado", "2026-09-01")         # el fin es el de cuando terminó
    f = con.execute("SELECT fecha_encargo, fecha_fin FROM expedientes WHERE id = ?", (e,)).fetchone()
    assert tuple(f) == ("2026-01-10", "2026-06-01")
    exp.cambiar_estado(con, e, "encargo", "2026-10-01")           # se reabre: sin fin
    assert con.execute("SELECT fecha_fin FROM expedientes WHERE id = ?", (e,)).fetchone()[0] is None
    r = exp.crear_expediente(con, "E26_002", "Rechazado")
    exp.cambiar_estado(con, r, "archivado", "2026-02-01")          # nunca fue encargo: sin fechas
    assert tuple(con.execute("SELECT fecha_encargo, fecha_fin FROM expedientes WHERE id = ?", (r,)).fetchone()) == (
        None, None)


def test_proveedor_activo(con):
    op.nuevo_banco(con, "Arquia")
    reciente = ter.crear_tercero(con, nombre="Con gasto del año anterior", es_proveedor=1)
    viejo = ter.crear_tercero(con, nombre="Sin nada desde hace años", es_proveedor=1)
    deudor = ter.crear_tercero(con, nombre="Sin operaciones pero con saldo", es_proveedor=1)
    gasto = {"total": "121", "iva_pct": "21", "tipo_gasto": "628", "banco": "banco_arquia"}
    op.apuntar(con, "gasto_factura", {**gasto, "fecha": "2025-03-01", "tercero": reciente})
    op.apuntar(con, "gasto_factura", {**gasto, "fecha": "2022-03-01", "tercero": viejo})
    # saldo pendiente (un anticipo que nos debe devolver), apuntado fuera de una operación
    registrar_asiento(con, "2021-01-10", "Anticipo", [Linea("410", debe_cent=5000, tercero_id=deudor),
                                                       Linea("570", haber_cent=5000)])
    assert _nombres(ter.proveedores_activos(con, 2026)) == ["Con gasto del año anterior",
                                                            "Sin operaciones pero con saldo"]
    assert _nombres(ter.proveedores_activos(con, 2027)) == ["Sin operaciones pero con saldo"]


def test_migracion_m45_rellena_las_fechas(tmp_path, monkeypatch):
    from cerengest import esquema

    monkeypatch.setattr(esquema, "VERSION_ACTUAL", 44)
    con, _ = entidad.crear_entidad(tmp_path, "m45", "M45", "comunidad_bienes")
    ids = {}
    for codigo, estado, alta in (("E1", "encargo", "2025-01-05"), ("E2", "terminado", "2024-02-01"),
                                 ("E3", "archivado", "2024-03-01"), ("E4", "presupuesto", "2026-01-01")):
        ids[codigo] = exp.crear_expediente(con, codigo, codigo)
        con.execute("UPDATE expedientes SET estado = ?, fecha_alta = ?, modificado = '2025-07-07T10:00:00'"
                    " WHERE id = ?", (estado, alta, ids[codigo]))
    con.execute("INSERT INTO presupuestos (id, expediente_id, version, fecha, estado, fecha_respuesta, entrada,"
                " resultado, horas_total, base_cent, iva_cent, total_cent, creado, modificado)"
                " VALUES ('p1', ?, 1, '2025-01-05', 'aceptado', '2025-01-20', '{}', '{}', 0, 0, 0, 0, 'x', 'x')",
                (ids["E1"],))
    monkeypatch.setattr(esquema, "VERSION_ACTUAL", len(esquema.MIGRACIONES))
    esquema.migrar(con)
    f = {c: tuple(con.execute("SELECT fecha_encargo, fecha_fin FROM expedientes WHERE id = ?", (i,)).fetchone())
         for c, i in ids.items()}
    assert f == {"E1": ("2025-01-20", None), "E2": ("2024-02-01", "2025-07-07"), "E3": (None, None),
                 "E4": (None, None)}
    con.close()


def test_lista_de_clientes_activos(con, entrar):
    from cerengest.web import crear_app

    activo = ter.crear_tercero(con, nombre="Comunidad activa", es_cliente=1)
    ter.crear_tercero(con, nombre="Cliente antiguo", es_cliente=1)
    ter.crear_tercero(con, nombre="Papelería", es_proveedor=1)
    e = exp.crear_expediente(con, "E26_001", "ITE", cliente_id=activo)
    exp.cambiar_estado(con, e, "encargo", "2026-02-01")
    c = entrar(crear_app(con))
    html = c.get("/terceros?anio=2026").get_data(as_text=True)
    assert "Comunidad activa" in html and "Cliente antiguo" not in html and "Papelería" not in html
    html = c.get("/terceros?tipo=clientes&anio=2026").get_data(as_text=True)
    assert "Cliente antiguo" in html and re.search(r"Cliente antiguo.*?inactivo", html, re.S)
    assert "Papelería" in c.get("/terceros?tipo=proveedores").get_data(as_text=True)
    assert "Cliente antiguo" in c.get("/terceros?q=antiguo").get_data(as_text=True)    # buscar: entre todos
