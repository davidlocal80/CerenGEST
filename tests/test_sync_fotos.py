"""P6 · A4: fotos consolidadas y alta de un equipo de socio desde la foto."""

import os
from datetime import date

import pytest
import sqlcipher3

from cerengest import claves, copias, entidad
from cerengest import expedientes as exp
from cerengest import sincronizacion as sync
from cerengest import sync_fotos as fotos
from cerengest import terceros as ter
from conftest import equipo_nuevo
from test_sincronizacion import volcado_completo


def sinc(con):
    return sync.sincronizar(con, claves.leer_de_almacen("ceren"))


@pytest.fixture
def origen(tmp_path):
    dropbox = tmp_path / "Dropbox"
    dropbox.mkdir()
    a, recuperacion = entidad.crear_entidad(tmp_path / "pcA", "ceren", "CEREN", "comunidad_bienes")
    ter.crear_tercero(a, codigo="C_001", nombre="Antes de vincular")
    a.execute("INSERT INTO metadatos (clave, valor) VALUES ('clave_extension', 'secreto-de-este-equipo')")
    sync.vincular(a, dropbox, "david")
    yield {"a": a, "dropbox": dropbox, "recuperacion": recuperacion, "tmp": tmp_path,
           "maestra": claves.desde_recuperacion(recuperacion)}
    a.close()


def _abrir_foto(ruta, maestra):
    con = sqlcipher3.connect(str(ruta))
    con.execute(f"PRAGMA key = \"x'{maestra.hex()}'\"")
    return con


def test_la_primera_sincronizacion_hace_la_foto(origen):
    a, maestra = origen["a"], origen["maestra"]
    sinc(a)
    cfg = sync.configuracion(a)
    (foto,) = fotos.mas_recientes(cfg.carpeta_generacion)
    assert foto.name == f"{date.today():%Y-%m}_{cfg.dispositivo}.cgfoto"
    assert not fotos.toca(cfg)
    con = _abrir_foto(foto, maestra)
    meta = dict(con.execute("SELECT clave, valor FROM metadatos").fetchall())
    assert meta["nombre"] == "CEREN" and "huella_maestra" in meta
    assert "clave_extension" not in meta and "sync_carpeta" not in meta and "sync_dispositivo" not in meta
    assert con.execute("SELECT count(*) FROM terceros").fetchone()[0] == 1
    # el diario del propio equipo, leído hasta donde llegaba
    (pos, seq) = con.execute("SELECT posicion, seq FROM sync_lecturas").fetchone()
    assert pos == cfg.diario_propio.stat().st_size and seq == int(sync._meta(a, "sync_seq"))
    con.close()
    # sin clave, no se lee
    with pytest.raises(sqlcipher3.DatabaseError):
        _abrir_foto(foto, claves.generar_clave()).execute("SELECT 1 FROM metadatos").fetchone()


def test_una_foto_al_mes(origen):
    a = origen["a"]
    sinc(a)
    cfg = sync.configuracion(a)
    assert not fotos.toca(cfg)
    assert fotos.toca(cfg, hoy=date(2099, 1, 1))


def test_se_conservan_tres_por_equipo(tmp_path):
    g = tmp_path / "g1"
    (g / "_fotos").mkdir(parents=True)
    for mes in ("2026-01", "2026-02", "2026-03", "2026-04", "2026-05"):
        for disp in ("equipo-a", "equipo-b"):
            (g / "_fotos" / f"{mes}_{disp}.cgfoto").write_bytes(b"x")
    (g / "_fotos" / "otra cosa.txt").write_text("no se toca")
    quitadas = fotos.podar(g)
    assert len(quitadas) == 4
    quedan = sorted(p.name for p in (g / "_fotos").iterdir())
    assert quedan[0] == "2026-03_equipo-a.cgfoto" and "otra cosa.txt" in quedan and len(quedan) == 7


def test_sin_foto_no_se_puede_unir(origen):
    import shutil

    sinc(origen["a"])
    shutil.rmtree(sync.configuracion(origen["a"]).carpeta_generacion / "_fotos")
    equipo_nuevo()
    with pytest.raises(entidad.ErrorEntidad, match="ninguna foto"):
        entidad.unirse_a_entidad(origen["tmp"] / "pcB", origen["dropbox"], "ceren", origen["recuperacion"], "socio")
    assert not entidad.ruta_entidad(origen["tmp"] / "pcB", "ceren").exists()


def test_unirse_desde_foto_antigua_mas_diarios(origen):
    a = origen["a"]
    sinc(a)                                                    # foto con lo de entonces
    id_e = exp.crear_expediente(a, "E26_001", "Después de la foto")
    exp.fijar_dato(a, id_e, "obra.pem", "100000")
    id_t = a.execute("SELECT id FROM terceros WHERE codigo = 'C_001'").fetchone()[0]
    ter.modificar_tercero(a, id_t, telefono="958000000")
    sinc(a)                                                    # solo diario: la foto del mes ya está
    assert len(fotos.mas_recientes(sync.configuracion(a).carpeta_generacion)) == 1
    equipo_nuevo()
    b = entidad.unirse_a_entidad(origen["tmp"] / "pcB", origen["dropbox"], "ceren", origen["recuperacion"],
                                 "socio", "Portátil")
    sinc(a)
    assert volcado_completo(b) == volcado_completo(a)
    # B no hereda lo propio del equipo A
    assert sync._meta(b, "clave_extension") is None
    assert sync.configuracion(b).dispositivo != sync.configuracion(a).dispositivo
    b.close()


def test_si_la_foto_mas_reciente_esta_danada_usa_la_anterior(origen):
    a = origen["a"]
    sinc(a)
    cfg = sync.configuracion(a)
    (buena,) = fotos.mas_recientes(cfg.carpeta_generacion)
    danada = buena.with_name(f"2099-12_{cfg.dispositivo}.cgfoto")
    danada.write_bytes(os.urandom(4096))
    equipo_nuevo()
    b = entidad.unirse_a_entidad(origen["tmp"] / "pcB", origen["dropbox"], "ceren", origen["recuperacion"], "socio")
    assert b.execute("SELECT nombre FROM terceros WHERE codigo = 'C_001'").fetchone()[0] == "Antes de vincular"
    b.close()


def test_restaurar_una_copia_de_una_base_sincronizada(origen):
    a, maestra, tmp = origen["a"], origen["maestra"], origen["tmp"]
    sinc(a)
    copia = copias.hacer_copia(a, tmp / "copias", maestra)
    ter.crear_tercero(a, codigo="C_002", nombre="Después de la copia")
    sinc(a)
    antiguo = sync.configuracion(a).dispositivo
    a.close()
    copias.restaurar(copia.ruta, tmp / "pcA", maestra)
    a = entidad.abrir_entidad(entidad.ruta_entidad(tmp / "pcA", "ceren"))
    origen["a"] = a
    assert sync.configuracion(a).dispositivo != antiguo
    informe = sinc(a)
    assert informe.avisos == []
    assert a.execute("SELECT nombre FROM terceros WHERE codigo = 'C_002'").fetchone()[0] == "Después de la copia"
    ter.crear_tercero(a, codigo="C_003", nombre="Tras restaurar")
    assert sinc(a).enviados > 0
