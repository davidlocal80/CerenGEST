"""P23: lo expedido con dos equipos que sincronizan, y una alteración hecha por fuera del programa."""

from __future__ import annotations

from contextlib import contextmanager
from datetime import date, datetime, timedelta, timezone

import pytest

from cerengest import claves, entidad
from cerengest import expedicion as ex
from cerengest import expedientes as exp
from cerengest import facturas_expedidas as fx
from cerengest import proformas as pf
from cerengest import sincronizacion as sync
from cerengest import terceros as ter
from cerengest import usuarios as us
from conftest import equipo_nuevo

MADRID = timezone(timedelta(hours=1))


def momento(dia: str, hora: int = 10) -> datetime:
    return datetime.fromisoformat(f"{dia}T{hora:02d}:00:00").replace(tzinfo=MADRID)


def sinc(con):
    return sync.sincronizar(con, claves.leer_de_almacen("ceren"))


@pytest.fixture
def entorno(tmp_path, monkeypatch):
    archivos = {n: tmp_path / f"equipo_{n}.json" for n in ("a", "b")}

    @contextmanager
    def en(nombre):
        """Lo que se hace dentro, como en ese equipo (cada uno con su archivo del equipo)."""
        monkeypatch.setenv("CERENGEST_EQUIPO", str(archivos[nombre]))
        yield

    dropbox = tmp_path / "Dropbox" / "CerenGEST"
    dropbox.mkdir(parents=True)
    with en("a"):
        a, recuperacion = entidad.crear_entidad(tmp_path / "pcA", "ceren", "CEREN Arquitectura C.B.",
                                                "comunidad_bienes")
        with a:
            for clave, valor in (("nif", "E12345674"), ("direccion", "C/ Mayor 1"), ("cp", "37001"),
                                 ("municipio", "Salamanca")):
                a.execute("INSERT INTO metadatos (clave, valor) VALUES (?, ?) ON CONFLICT(clave) DO UPDATE SET"
                          " valor = excluded.valor", (clave, valor))
        id_c = ter.crear_tercero(a, codigo="C_001", nombre="María López", nif="12345678Z", es_cliente=1,
                                 direccion="C/ Olivo 12", cp="18151", municipio="Ogíjares")
        id_e = exp.crear_expediente(a, "E26_001", "Vivienda en Ogíjares", cliente_id=id_c)
        us.crear(a, "david", "David", "socio")
        us.crear(a, "miguel", "Miguel", "socio")
        sync.vincular(a, dropbox, "david", nombre_dispositivo="PC estudio")
        ex.fijar_inicio(a, "F26_", 1, "david", hoy=date(2026, 11, 25))
        proformas = [pf.crear(a, id_e, concepto=f"Hito {n}", base_cent=100000 * n, iva_pct=21, fecha="2026-11-20")
                     for n in (1, 2, 3)]
        sinc(a)
    with en("b"):
        equipo_nuevo()
        b = entidad.unirse_a_entidad(tmp_path / "pcB", dropbox, "ceren", recuperacion, "miguel", "Portátil")
        sinc(b)
    with en("a"):
        sinc(a)
    yield {"a": a, "b": b, "en": en, "proformas": proformas}
    a.close()
    b.close()


def test_los_dos_equipos_expiden_el_mismo_numero_sin_conexion(entorno):
    a, b, en, p = entorno["a"], entorno["b"], entorno["en"], entorno["proformas"]
    assert us.es_socio(a, "david") and us.es_socio(b, "miguel")
    with en("a"):
        fa = ex.expedir(a, p[0], usuario="david", momento=momento("2026-11-25", 10))
    with en("b"):
        fb = ex.expedir(b, p[1], usuario="miguel", momento=momento("2026-11-25", 11))
    with en("a"):
        sinc(a)
    with en("b"):
        sinc(b)
    with en("a"):
        sinc(a)
    for con in (a, b):
        # No se pierde ninguna: las dos con el mismo número, y el aviso.
        refs = sorted(r[0] for r in con.execute("SELECT referencia FROM facturas_expedidas"))
        assert refs == ["F26_001", "F26_001"]
        assert [r["referencia"] for r in fx.repetidas(con)] == ["F26_001"]
        assert any("F26_001 está expedida 2 veces" in t for t in fx.avisos(con))
        cadena = fx.comprobar_cadena(con)
        assert cadena["bien"] and cadena["ramas"] == [{"desde": "el principio", "registros": ["F26_001", "F26_001"]}]
    # El arreglo: anular la que no se ha entregado y expedirla de nuevo, con el número siguiente.
    with en("b"):
        ex.anular(b, fb, "Número repetido con la del otro equipo", usuario="miguel",
                  momento=momento("2026-11-25", 12))
        nueva = ex.expedir(b, p[1], usuario="miguel", momento=momento("2026-11-25", 13))
        assert b.execute("SELECT referencia FROM facturas_expedidas WHERE id = ?", (nueva,)).fetchone()[0] == "F26_002"
        sinc(b)
    with en("a"):
        sinc(a)
        assert not any("expedida" in t and "veces" in t for t in fx.avisos(a))
        assert fx.comprobar_cadena(a)["bien"]
    assert fa != fb


def test_un_cambio_que_llega_de_otro_equipo_no_se_aplica(entorno):
    a, b, en, p = entorno["a"], entorno["b"], entorno["en"], entorno["proformas"]
    with en("a"):
        id_f = ex.expedir(a, p[0], usuario="david", momento=momento("2026-11-25", 10))
        sinc(a)
    with en("b"):
        sinc(b)
        # Alguien quita los disparadores de su base y cambia la factura y su registro por fuera del programa.
        with b:
            b.execute("DROP TRIGGER facturas_expedidas_no_modificar")
            b.execute("DROP TRIGGER registros_facturacion_no_borrar")
            b.execute("UPDATE facturas_expedidas SET base_cent = 1, total_factura_cent = 2 WHERE id = ?", (id_f,))
            b.execute("DELETE FROM registros_facturacion WHERE factura_id = ?", (id_f,))
        # Su propia comprobación lo detecta.
        fallos = fx.comprobar_cadena(b)["fallos"]
        assert any("no tiene su registro de alta" in t for t in fallos)
        sinc(b)
    with en("a"):
        sinc(a)
        f = a.execute("SELECT * FROM facturas_expedidas WHERE id = ?", (id_f,)).fetchone()
        assert (f["base_cent"], f["total_factura_cent"]) == (100000, 121000)
        assert a.execute("SELECT count(*) FROM registros_facturacion WHERE factura_id = ?", (id_f,)).fetchone()[0] == 1
        assert fx.comprobar_cadena(a)["bien"]
        assert any("ha intentado cambiar o borrar" in t for t in fx.avisos(a))
        # El resto de lo que manda ese equipo se sigue aplicando.
        with en("b"):
            ter.crear_tercero(b, codigo="C_009", nombre="Otro cliente", nif="B12345674")
            sinc(b)
        sinc(a)
        assert a.execute("SELECT 1 FROM terceros WHERE codigo = 'C_009'").fetchone()


def test_la_comprobacion_detecta_una_alteracion_hecha_por_fuera(entorno):
    a, en, p = entorno["a"], entorno["en"], entorno["proformas"]
    with en("a"):
        ex.expedir(a, p[0], usuario="david", momento=momento("2026-11-25", 10))
        id_f = ex.expedir(a, p[1], usuario="david", momento=momento("2026-11-25", 11))
        assert fx.comprobar_cadena(a)["bien"]
        with a:
            a.execute("DROP TRIGGER registros_facturacion_no_modificar")
            a.execute("UPDATE registros_facturacion SET xml = replace(xml, '<sf:CuotaTotal>420.00',"
                      " '<sf:CuotaTotal>42.00') WHERE factura_id = ?", (id_f,))
        fallos = fx.comprobar_cadena(a)["fallos"]
        assert any("la huella no corresponde" in t for t in fallos)
