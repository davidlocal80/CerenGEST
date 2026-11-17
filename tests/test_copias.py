import shutil
from datetime import date, datetime, timedelta

import openpyxl
import pytest
from conftest import equipo_nuevo
import sqlcipher3

from cerengest import claves, copias, entidad
from cerengest import sincronizacion as sync
from cerengest import terceros as ter


def _clave():
    return claves.leer_de_almacen("prueba")


def test_copia_cifrada_y_legible(con, tmp_path):
    ter.crear_tercero(con, nombre="Cliente Reconocible", nif="12345678Z")
    copia = copias.hacer_copia(con, tmp_path / "copias", _clave())
    assert copia.ruta.name.startswith("prueba_")
    assert b"Reconocible" not in copia.ruta.read_bytes()
    otra = entidad.abrir_entidad(copia.ruta, _clave())
    assert otra.execute("SELECT nombre FROM terceros").fetchone()[0] == "Cliente Reconocible"
    otra.close()


def test_copia_si_toca_solo_una_al_dia(con, tmp_path):
    assert copias.copia_si_toca(con, tmp_path, _clave()) is not None
    assert copias.copia_si_toca(con, tmp_path, _clave()) is None
    assert len(copias.listar(tmp_path, "prueba")) == 1


def _copias_falsas(carpeta, momentos):
    destino = carpeta / "prueba"
    destino.mkdir(parents=True)
    for m in momentos:
        (destino / f"prueba_{m:%Y-%m-%d_%H%M%S}.cgdb").write_bytes(b"x")


def test_rotacion_abuelo_padre_hijo(tmp_path):
    hoy = datetime(2026, 11, 13, 9, 0, 0)
    # Dos copias diarias durante 400 días
    momentos = [hoy - timedelta(days=d, hours=h) for d in range(400) for h in (0, 5)]
    _copias_falsas(tmp_path, momentos)
    copias.rotar(tmp_path, "prueba")
    quedan = copias.listar(tmp_path, "prueba")
    dias = {c.momento.date() for c in quedan}
    # las 7 más recientes por día (una por día, la última de cada día)
    for d in range(7):
        assert (hoy - timedelta(days=d)).date() in dias
    assert len({c.momento.isocalendar()[:2] for c in quedan}) >= 4
    assert len({(c.momento.year, c.momento.month) for c in quedan}) == 12
    assert len(quedan) <= 7 + 4 + 12
    assert all(c.momento.hour == 9 for c in quedan)  # la última de cada día


def test_rotacion_con_pocas_copias_no_borra(tmp_path):
    _copias_falsas(tmp_path, [datetime(2026, 11, d, 9) for d in (1, 5, 12)])
    assert copias.rotar(tmp_path, "prueba") == []


@pytest.mark.lenta
def test_exportar_con_contrasena_e_importar(con, tmp_path, almacen_memoria):
    clave_original = _clave()
    ter.crear_tercero(con, nombre="Cliente exportado")
    sync_dir = tmp_path / "dbx"
    sync_dir.mkdir()
    sync.vincular(con, sync_dir, "david")
    archivo = copias.exportar_con_contrasena(con, tmp_path / "salida" / "prueba.cgexp", "una contraseña larga")
    equipo_nuevo()  # se importa en otro equipo (en este ya están las claves de «prueba»)
    with pytest.raises(copias.ErrorCopia, match="Contraseña incorrecta"):
        copias.importar_exportacion(archivo, "otra contraseña xx", tmp_path / "pc2")
    nueva, recuperacion = copias.importar_exportacion(archivo, "una contraseña larga", tmp_path / "pc2")
    assert nueva.execute("SELECT nombre FROM terceros").fetchone()[0] == "Cliente exportado"
    assert sync.configuracion(nueva) is None  # no se lleva la carpeta de Dropbox de este equipo
    assert nueva.execute("SELECT count(*) FROM sync_cambios").fetchone()[0] == 0
    assert claves.desde_recuperacion(recuperacion) != clave_original  # clave nueva
    nueva.close()


def test_contrasena_corta(con, tmp_path):
    with pytest.raises(copias.ErrorCopia, match="10 caracteres"):
        copias.exportar_con_contrasena(con, tmp_path / "x.cgexp", "corta")


def test_exportar_excel(con, tmp_path):
    ter.crear_tercero(con, nombre="María López", nif="12345678Z")
    ruta = copias.exportar_excel(con, tmp_path / "abierto.xlsx")
    libro = openpyxl.load_workbook(ruta)
    assert "terceros" in libro.sheetnames and "asientos" in libro.sheetnames
    hoja = libro["terceros"]
    cabecera = [c.value for c in hoja[1]]
    assert hoja.cell(2, cabecera.index("nombre") + 1).value == "María López"


def test_restaurar(tmp_path):
    con, _ = entidad.crear_entidad(tmp_path / "pc", "prueba", "Prueba", "comunidad_bienes")
    ter.crear_tercero(con, nombre="Antes de la copia")
    copia = copias.hacer_copia(con, tmp_path / "copias", _clave())
    ter.crear_tercero(con, nombre="Después de la copia")
    con.close()

    ruta = copias.restaurar(copia.ruta, tmp_path / "pc", _clave())
    con = entidad.abrir_entidad(ruta)
    nombres = [f[0] for f in con.execute("SELECT nombre FROM terceros")]
    assert nombres == ["Antes de la copia"]
    con.close()
    # La base anterior queda apartada, con sus datos
    apartada = next((tmp_path / "pc").glob("prueba.cgdb.antes-de-restaurar-*[0-9]"))
    v = sqlcipher3.connect(str(apartada))
    v.execute(f"PRAGMA key = \"x'{claves.leer_local('prueba').hex()}'\"")
    assert v.execute("SELECT count(*) FROM terceros").fetchone()[0] == 2
    v.close()


def test_copia_con_clave_equivocada_no_se_restaura(con, tmp_path):
    copia = copias.hacer_copia(con, tmp_path / "copias", _clave())
    with pytest.raises(copias.ErrorCopia):
        copias.restaurar(copia.ruta, tmp_path / "pc2", claves.generar_clave())


def test_la_copia_va_con_la_maestra_y_no_con_la_local(con, tmp_path):
    copia = copias.hacer_copia(con, tmp_path / "copias", _clave())
    for clave, abre in ((_clave(), True), (claves.leer_local("prueba"), False)):
        v = sqlcipher3.connect(str(copia.ruta))
        v.execute(f"PRAGMA key = \"x'{clave.hex()}'\"")
        try:
            v.execute("SELECT count(*) FROM metadatos").fetchone()
            assert abre
        except sqlcipher3.DatabaseError:
            assert not abre
        finally:
            v.close()


def test_perder_el_equipo_y_restaurar_en_otro_con_la_recuperacion(tmp_path):
    """Extremo a extremo: crear, apuntar, copia; el equipo A desaparece (datos y almacén); en el B, con solo la
    copia y la clave de recuperación, está todo."""
    from cerengest import contabilidad as cont
    from cerengest.contabilidad import Linea

    a, recuperacion = entidad.crear_entidad(tmp_path / "pcA", "ceren", "CEREN", "comunidad_bienes")
    ter.crear_tercero(a, nombre="Cliente de A")
    cont.registrar_asiento(a, "2026-11-17", "Prueba", [Linea("572", debe_cent=10000), Linea("100", haber_cent=10000)])
    copia = copias.hacer_copia(a, tmp_path / "copias", claves.leer_de_almacen("ceren"))
    local_a = claves.leer_local("ceren")
    a.close()
    shutil.rmtree(tmp_path / "pcA")

    equipo_nuevo()
    ruta = copias.restaurar(copia.ruta, tmp_path / "pcB", claves.desde_recuperacion(recuperacion))
    b = entidad.abrir_entidad(ruta)
    assert b.execute("SELECT nombre FROM terceros").fetchone()[0] == "Cliente de A"
    assert b.execute("SELECT sum(debe_cent) - sum(haber_cent) FROM apuntes").fetchone()[0] == 0
    assert b.execute("SELECT count(*) FROM apuntes").fetchone()[0] == 2
    b.close()
    assert claves.leer_local("ceren") not in (None, local_a)
    assert claves.leer_de_almacen("ceren") == claves.desde_recuperacion(recuperacion)


def test_las_copias_de_antes_de_p5_se_restauran(tmp_path):
    """Antes de P5 la base y sus copias iban con una sola clave, que hoy es la maestra."""
    a, recuperacion = entidad.crear_entidad(tmp_path / "pc", "ceren", "CEREN", "comunidad_bienes")
    ter.crear_tercero(a, nombre="De antes")
    maestra = claves.leer_de_almacen("ceren")
    entidad._rekey(a, maestra)  # la base como antes de P5
    carpeta = copias.carpeta_de(tmp_path / "copias", "ceren")
    carpeta.mkdir(parents=True)
    vieja = carpeta / "ceren_2026-11-01_090000.cgdb"
    destino = sqlcipher3.connect(str(vieja))
    destino.execute(f"PRAGMA key = \"x'{maestra.hex()}'\"")
    a.backup(destino)
    destino.close()
    a.close()
    ruta = copias.restaurar(vieja, tmp_path / "pc", maestra)
    b = entidad.abrir_entidad(ruta)
    assert b.execute("SELECT nombre FROM terceros").fetchone()[0] == "De antes"
    b.close()

