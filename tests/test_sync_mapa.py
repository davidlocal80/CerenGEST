"""P6 · A2: compartimentos y claves de la sincronización."""

import pytest

from cerengest import expedientes as exp
from cerengest import sincronizacion as sync
from cerengest import sync_mapa as mapa
from cerengest import usuarios


def test_toda_tabla_tiene_compartimento(con):
    tablas = set(sync.tablas_sincronizadas(con))
    assert sorted(tablas - set(mapa.MAPA)) == [], "Tablas sin compartimento: añádelas a sync_mapa.MAPA"
    assert sorted(set(mapa.MAPA) - tablas) == [], "Tablas del mapa que ya no existen"


def test_modulos_y_columnas_del_mapa_existen(con):
    for tabla, s in mapa.MAPA.items():
        assert s.modulo == mapa.ADMIN or s.modulo in usuarios.MODULOS, tabla
        columnas = {f[1] for f in con.execute(f"PRAGMA table_info({tabla})")}
        if s.expediente and "→" in s.expediente:
            columna, padre = s.expediente.split("→")
            assert columna in columnas and "expediente_id" in {f[1] for f in con.execute(f"PRAGMA table_info({padre})")}
        elif s.expediente:
            assert s.expediente in columnas, tabla
        # los módulos sin expediente no se reparten por expediente
        if s.modulo in usuarios.MODULOS_SIN_EXPEDIENTE:
            assert s.expediente is None, tabla
    for tabla, grupos in mapa.GRUPOS.items():
        columnas = {f[1] for f in con.execute(f"PRAGMA table_info({tabla})")}
        for g in grupos:
            assert g <= columnas, (tabla, g - columnas)


def test_compartimento_de_cada_fila(con):
    id_e = exp.crear_expediente(con, "E26_001", "Uno")
    assert mapa.compartimento_de(con, "expedientes", {"id": id_e}) == f"exp:{id_e}:expedientes"
    assert mapa.compartimento_de(con, "presupuestos", {"expediente_id": id_e}) == f"exp:{id_e}:honorarios"
    assert mapa.compartimento_de(con, "terceros", {"id": "x"}) == "mod:clientes"
    assert mapa.compartimento_de(con, "usuarios", {"id": "david"}) == "admin"
    assert mapa.compartimento_de(con, "operaciones", {"expediente_id": id_e}) == "mod:contabilidad"
    assert mapa.compartimento_de(con, "partes_horas", {"expediente_id": None}) == "mod:horas"
    assert mapa.compartimento_de(con, "partes_horas", {"expediente_id": id_e}) == f"exp:{id_e}:horas"
    con.execute("INSERT INTO notas_expediente (id, expediente_id, fecha, clase, creado, modificado)"
                " VALUES ('n1', ?, '2026-01-01',"
                " 'nota', 'x', 'x')", (id_e,))
    assert mapa.compartimento_de(con, "notas_adjuntos", {"nota_id": "n1"}) == f"exp:{id_e}:expedientes"
    assert mapa.compartimento_de(con, "notas_adjuntos", {"nota_id": "no-existe"}) is None
    assert mapa.compartimento_de(con, "presupuestos", {"expediente_id": None}) is None
    with pytest.raises(mapa.SinCompartimento):
        mapa.compartimento_de(con, "tabla_inventada", {})


def test_nombres_de_compartimento():
    assert mapa.partes("admin") == ("admin", None)
    assert mapa.partes("mod:contabilidad") == ("contabilidad", None)
    assert mapa.partes("exp:0193-abc:obra") == ("obra", "0193-abc")
    assert mapa.nombre("obra", "0193-abc") == "exp:0193-abc:obra"


def test_claves_distintas_por_compartimento_y_epoca():
    maestra = bytes(range(32))
    a = mapa.clave(maestra, "mod:contabilidad")
    assert a == mapa.clave(maestra, "mod:contabilidad", 1)
    assert a != mapa.clave(maestra, "mod:clientes")
    assert a != mapa.clave(maestra, "mod:contabilidad", 2)
    assert len(mapa.etiqueta(a)) == 16 and mapa.etiqueta(a) != mapa.etiqueta(mapa.clave(maestra, "admin"))


def test_columnas_que_viajan_juntas():
    assert mapa.ampliar_con_grupos("iva_lineas", {"cuota_cent"}) == {"base_cent", "pct", "cuota_cent"}
    assert mapa.ampliar_con_grupos("iva_lineas", {"fecha"}) == {"fecha"}
    assert mapa.ampliar_con_grupos("terceros", {"nombre"}) == {"nombre"}
