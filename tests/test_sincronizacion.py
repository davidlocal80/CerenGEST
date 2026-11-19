"""Varios «PCs» (carpetas distintas) que comparten una carpeta «Dropbox» de prueba."""

import time

import pytest
import sqlcipher3

from cerengest import claves, entidad
from cerengest import contabilidad as cont
from cerengest import expedientes as exp
from cerengest import sincronizacion as sync
from cerengest import terceros as ter
from cerengest.contabilidad import Linea
from conftest import equipo_nuevo

TABLAS_NEGOCIO = ["terceros", "tecnicos", "expedientes", "expediente_personas", "expediente_tecnicos",
                  "expediente_datos", "asientos", "apuntes", "cuentas", "campos_ficha"]


def volcado(con, tablas=TABLAS_NEGOCIO):
    return {t: sorted(tuple(f) for f in con.execute(f"SELECT * FROM {t}").fetchall()) for t in tablas}


def sinc(con):
    return sync.sincronizar(con, claves.leer_de_almacen("ceren"))


@pytest.fixture
def entorno(tmp_path):
    dropbox = tmp_path / "Dropbox" / "CerenGEST"
    dropbox.mkdir(parents=True)
    a, recuperacion = entidad.crear_entidad(tmp_path / "pcA", "ceren", "CEREN Arquitectura C.B.", "comunidad_bienes")
    # Datos creados ANTES de vincular: deben llegar igualmente a los demás.
    ter.crear_tercero(a, codigo="C_001", nombre="María López", nif="12345678Z", es_cliente=1)
    sync.vincular(a, dropbox, "david", nombre_dispositivo="PC estudio")
    sinc(a)
    equipo_nuevo()
    b = entidad.unirse_a_entidad(tmp_path / "pcB", dropbox, "ceren", recuperacion, "socio", "Portátil")
    yield {"a": a, "b": b, "dropbox": dropbox, "recuperacion": recuperacion, "tmp": tmp_path}
    a.close()
    b.close()


def _tercero(con, codigo):
    return con.execute("SELECT * FROM terceros WHERE codigo = ?", (codigo,)).fetchone()


def test_equipo_nuevo_reconstruye_la_entidad(entorno):
    a, b = entorno["a"], entorno["b"]
    assert entidad.info(b).nombre == "CEREN Arquitectura C.B."
    assert _tercero(b, "C_001")["nombre"] == "María López"
    assert volcado(a) == volcado(b)


def test_cambios_en_ambos_sentidos(entorno):
    a, b = entorno["a"], entorno["b"]
    id_e = exp.crear_expediente(a, "E26_001", "Vivienda en Ogíjares", cliente_id=_tercero(a, "C_001")["id"])
    exp.fijar_dato(a, id_e, "obra.pem", "245.000")
    ter.crear_tercero(b, codigo="C_002", nombre="Construcciones Sur S.L.", nif="B12345674")
    sinc(a); sinc(b); sinc(a)
    assert volcado(a) == volcado(b)
    assert exp.ficha(b, id_e)["obra.pem"] == "245000"
    assert _tercero(a, "C_002")["tipo_persona"] == "juridica"


def test_cambios_en_campos_distintos_se_conservan(entorno):
    a, b = entorno["a"], entorno["b"]
    id_t = _tercero(a, "C_001")["id"]
    ter.modificar_tercero(a, id_t, telefono="958000000")
    ter.modificar_tercero(b, id_t, email="maria@example.com")
    sinc(a); sinc(b); sinc(a)
    for con in (a, b):
        fila = _tercero(con, "C_001")
        assert (fila["telefono"], fila["email"]) == ("958000000", "maria@example.com")


def test_mismo_campo_gana_el_ultimo(entorno):
    a, b = entorno["a"], entorno["b"]
    id_t = _tercero(a, "C_001")["id"]
    ter.modificar_tercero(a, id_t, telefono="111")
    sinc(a)
    time.sleep(0.005)
    ter.modificar_tercero(b, id_t, telefono="222")  # b aún no ha recibido el de a
    sinc(b); sinc(a)
    assert _tercero(a, "C_001")["telefono"] == _tercero(b, "C_001")["telefono"] == "222"


def test_borrados_se_replican(entorno):
    a, b = entorno["a"], entorno["b"]
    id_e = exp.crear_expediente(a, "E26_002", "Reforma")
    exp.fijar_dato(a, id_e, "urbanismo.calificacion", "UAS")
    sinc(a); sinc(b)
    assert exp.ficha(b, id_e)["urbanismo.calificacion"] == "UAS"
    exp.fijar_dato(b, id_e, "urbanismo.calificacion", "")
    sinc(b); sinc(a)
    assert "urbanismo.calificacion" not in exp.ficha(a, id_e)


def test_asientos_se_replican_y_siguen_inmutables(entorno):
    a, b = entorno["a"], entorno["b"]
    id_as = cont.registrar_asiento(a, "2026-03-10", "Factura 2026-001",
                                   [Linea("430", debe_cent=121000), Linea("705", haber_cent=100000),
                                    Linea("477", haber_cent=21000)])
    cont.anular_asiento(a, id_as, "2026-03-11", "error")
    sinc(a); sinc(b)
    assert b.execute("SELECT count(*) FROM asientos").fetchone()[0] == 2
    assert cont.saldo(b, "430") == 0
    with pytest.raises(sqlcipher3.IntegrityError):
        b.execute("DELETE FROM apuntes")


def test_cierre_de_ejercicio_se_replica(entorno):
    a, b = entorno["a"], entorno["b"]
    cont.cerrar_ejercicio(a, 2025)
    sinc(a); sinc(b)
    with pytest.raises(Exception, match="cerrado"):
        cont.registrar_asiento(b, "2025-06-01", "X", [Linea("430", debe_cent=1), Linea("705", haber_cent=1)])


def test_reapertura_de_ejercicio_se_replica(entorno):
    from datetime import date

    from cerengest import ejercicios

    a, b = entorno["a"], entorno["b"]
    ejercicios.cerrar(a, 2025, hoy=date(2026, 2, 1))
    sinc(a); sinc(b)
    assert ejercicios.estado(b, 2025) == "cerrado"
    ejercicios.reabrir(a, 2025, "Falta una factura")
    sinc(a); sinc(b)
    assert ejercicios.estado(b, 2025) == "abierto"
    assert [h["accion"] for h in ejercicios.historial(b, 2025)] == ["reapertura", "cierre"]
    cont.registrar_asiento(b, "2025-06-01", "X", [Linea("430", debe_cent=1), Linea("705", haber_cent=1)])


def test_codigo_duplicado_sin_conexion_se_avisa(entorno):
    a, b = entorno["a"], entorno["b"]
    exp.crear_expediente(a, "E26_042", "Encargo en el PC del estudio")
    exp.crear_expediente(b, "E26_042", "Encargo en el portátil")
    sinc(a)
    informe = sinc(b)
    assert informe.duplicados == [("expedientes", "E26_042", 2)]
    assert sinc(a).duplicados == [("expedientes", "E26_042", 2)]
    assert volcado(a) == volcado(b)  # no se pierde ninguno de los dos


def test_la_configuracion_local_no_se_sincroniza(entorno):
    a, b = entorno["a"], entorno["b"]
    sinc(a); sinc(b)
    assert sync.configuracion(a).dispositivo != sync.configuracion(b).dispositivo
    assert sync.configuracion(b).usuario == "socio"


def test_linea_a_medio_descargar_se_espera(entorno):
    a, b, dropbox = entorno["a"], entorno["b"], entorno["dropbox"]
    ter.crear_tercero(a, codigo="C_003", nombre="Cliente nuevo")
    sinc(a)
    diario = sync.configuracion(a).diario_propio
    contenido = diario.read_bytes()
    diario.write_bytes(contenido[: len(contenido) - 40])  # Dropbox aún no ha bajado el final
    sinc(b)
    assert _tercero(b, "C_003") is None
    diario.write_bytes(contenido)
    sinc(b)
    assert _tercero(b, "C_003")["nombre"] == "Cliente nuevo"


def test_copias_en_conflicto_se_ignoran(entorno):
    a, dropbox = entorno["a"], entorno["dropbox"]
    carpeta = sync.configuracion(a).diario_propio.parent
    (carpeta / "PC (copia en conflicto de Dropbox).cglog").write_text("basura\n")
    (dropbox / "ceren" / "g1" / "notas.txt").write_text("hola")
    assert sinc(a).avisos == []


def test_diario_manipulado_se_detecta(entorno):
    a, b = entorno["a"], entorno["b"]
    ter.crear_tercero(a, codigo="C_004", nombre="X")
    sinc(a)
    diario = sync.configuracion(a).diario_propio
    lineas = diario.read_text().splitlines()
    partes = lineas[-1].split(":")
    partes[4] = partes[4][:-8] + "AAAAAA=="
    lineas[-1] = ":".join(partes)
    diario.write_text("\n".join(lineas) + "\n", newline="\n")
    informe = sinc(b)
    assert informe.avisos and "manipulada" in informe.avisos[0]
    assert _tercero(b, "C_004") is None


def test_diario_recortado_se_detecta(entorno):
    a, b = entorno["a"], entorno["b"]
    sinc(b)
    diario = sync.configuracion(a).diario_propio
    diario.write_text("")
    informe = sinc(b)
    assert informe.avisos and "más corto" in informe.avisos[0]


def test_no_se_puede_crear_dos_veces_la_misma_entidad_en_dropbox(entorno, tmp_path):
    equipo_nuevo()
    otra, _ = entidad.crear_entidad(tmp_path / "pcX", "ceren", "Otra CEREN", "comunidad_bienes")
    with pytest.raises(sync.ErrorSincronizacion, match="únete"):
        sync.vincular(otra, entorno["dropbox"], "david")
    otra.close()


def test_tercer_equipo_tarde_obtiene_lo_mismo(entorno):
    a, b = entorno["a"], entorno["b"]
    id_e = exp.crear_expediente(a, "E26_010", "Nave agrícola")
    exp.fijar_dato(a, id_e, "obra.pem", "100000")
    exp.fijar_dato(b, id_e if False else exp.crear_expediente(b, "E26_011", "CEE piso"), "obra.uso", "residencial")
    ter.modificar_tercero(b, _tercero(b, "C_001")["id"], telefono="600000000")
    sinc(a); sinc(b); sinc(a)
    equipo_nuevo()
    c = entidad.unirse_a_entidad(entorno["tmp"] / "pcC", entorno["dropbox"], "ceren",
                                 entorno["recuperacion"], "david", "Casa")
    assert volcado(c) == volcado(a) == volcado(b)
    c.close()


def test_sin_cambios_no_escribe_nada(entorno):
    a = entorno["a"]
    sinc(a)
    diario = sync.configuracion(a).diario_propio
    tamano = diario.stat().st_size
    informe = sinc(a)
    assert informe.enviados == 0
    assert diario.stat().st_size == tamano


def test_el_diario_esta_cifrado(entorno):
    a = entorno["a"]
    ter.crear_tercero(a, codigo="C_005", nombre="Nombre Muy Reconocible", nif="X1234567L")
    sinc(a)
    texto = sync.configuracion(a).diario_propio.read_text()
    assert "Reconocible" not in texto
    assert "X1234567L" not in texto


# --- P6 · A1: datos iniciales iguales en todos los equipos ---------------------------------------

def volcado_completo(con):
    """Todas las tablas sincronizadas, fila a fila (de `metadatos`, solo lo que se sincroniza)."""
    datos = {}
    for t in sync.tablas_sincronizadas(con):
        filtro = ""
        if t == "metadatos":
            filtro = " WHERE clave IN (" + ", ".join(f"'{c}'" for c in sync.METADATOS_SINCRONIZADOS) + ")"
        datos[t] = sorted(tuple(f) for f in con.execute(f"SELECT * FROM {t}{filtro}").fetchall())
    return datos


def test_al_unirse_todas_las_tablas_quedan_identicas(entorno):
    a, b = entorno["a"], entorno["b"]
    sinc(a)                                   # A recibe el usuario y el equipo de B
    va, vb = volcado_completo(a), volcado_completo(b)
    distintas = [t for t in va if va[t] != vb[t]]
    assert distintas == []
    assert len(va["catalogo_tareas"]) > 100 and len(va["calc_coste_indirecto"]) > 5


def _base_en_version(tmp_path, monkeypatch, version, nombre="vieja"):
    from cerengest import esquema

    monkeypatch.setattr(esquema, "VERSION_ACTUAL", version)
    con, recuperacion = entidad.crear_entidad(tmp_path / nombre, nombre, "Vieja", "comunidad_bienes")
    monkeypatch.setattr(esquema, "VERSION_ACTUAL", len(esquema.MIGRACIONES))
    return con, recuperacion


def test_m38_pasa_a_id_fijo_los_datos_iniciales(tmp_path, monkeypatch):
    from cerengest import calculadora as calc
    from cerengest import calculadora_inicial as ini
    from cerengest import esquema

    # En M37 los datos iniciales tenían ids aleatorios: se simulan cambiándolos.
    con, _ = _base_en_version(tmp_path, monkeypatch, 37)
    viejos = {}
    con.execute("BEGIN")
    con.execute("PRAGMA defer_foreign_keys = ON")
    for (id_,) in con.execute("SELECT id FROM catalogo_tareas").fetchall():
        nuevo = "viejo-" + id_[:8]
        viejos[id_] = nuevo
        con.execute("UPDATE catalogo_tareas SET id = ? WHERE id = ?", (nuevo, id_))
        con.execute("UPDATE tareas_sugeridas SET tarea_id = ? WHERE tarea_id = ?", (nuevo, id_))
    con.execute("UPDATE calc_coste_indirecto SET id = 'viejo-' || id")
    con.execute("UPDATE calc_coste_personal SET id = 'viejo-' || id")
    con.execute("COMMIT")
    primera = ini.TAREAS[0]
    id_viejo = con.execute("SELECT id FROM catalogo_tareas WHERE nombre = ?", (primera[1],)).fetchone()[0]
    # una tarea propia del usuario y un presupuesto que eligió la primera tarea
    propia = calc.guardar_tarea(con, None, None, "Tarea propia", "", 1, 0)
    id_e = exp.crear_expediente(con, "E26_001", "Uno")
    con.execute("INSERT INTO presupuestos (id, expediente_id, version, fecha, entrada, resultado, horas_total,"
                " base_cent, iva_cent, total_cent, creado, modificado) VALUES ('p1', ?, 1, '2026-01-01', ?, '{}',"
                " 0, 0, 0, 0, 'x', 'x')", (id_e, f'{{"tareas": [{{"id": "{id_viejo}"}}]}}'))

    esquema.migrar(con)

    fijo = calc.id_tarea_inicial(primera[0], primera[1])
    assert con.execute("SELECT nombre FROM catalogo_tareas WHERE id = ?", (fijo,)).fetchone()[0] == primera[1]
    assert not con.execute("SELECT 1 FROM catalogo_tareas WHERE id LIKE 'viejo-%'").fetchone()
    assert not con.execute("SELECT 1 FROM tareas_sugeridas WHERE tarea_id LIKE 'viejo-%'").fetchone()
    assert con.execute("SELECT count(*) FROM tareas_sugeridas").fetchone()[0] > 100
    assert con.execute("SELECT 1 FROM catalogo_tareas WHERE id = ?", (propia,)).fetchone()   # la propia, igual
    assert fijo in con.execute("SELECT entrada FROM presupuestos WHERE id = 'p1'").fetchone()[0]
    c = ini.COSTE_INDIRECTO[0]
    assert con.execute("SELECT 1 FROM calc_coste_indirecto WHERE id = ?",
                       (calc.id_coste_indirecto(2025, c["concepto"]),)).fetchone()
    assert not con.execute("SELECT 1 FROM calc_coste_personal WHERE id LIKE 'viejo-%'").fetchone()
    assert con.execute("PRAGMA foreign_key_check").fetchall() == []
    con.close()


def test_las_migraciones_no_van_al_diario(tmp_path, monkeypatch):
    from cerengest import esquema

    con, _ = _base_en_version(tmp_path, monkeypatch, 37)      # con los disparadores de captura ya puestos
    assert con.execute("SELECT count(*) FROM sync_cambios").fetchone()[0] == 0
    esquema.migrar(con)
    assert con.execute("SELECT count(*) FROM sync_cambios").fetchone()[0] == 0
    assert con.execute("SELECT aplicando FROM sync_control").fetchone()[0] == 0
    ter.crear_tercero(con, codigo="C_001", nombre="Cliente")          # lo de las personas, sí
    assert con.execute("SELECT count(*) FROM sync_cambios").fetchone()[0] == 1
    con.close()


def test_jornadas_se_replican_y_siguen_inmutables(entorno):
    """Los fichajes (P13) solo se añaden: entrada, salida y corrección llegan al otro equipo y un tercero que se une
    tarde reconstruye lo mismo, sin que la sincronización intente modificar ninguna fila."""
    from datetime import datetime

    from cerengest import jornada, personas

    a, b = entorno["a"], entorno["b"]
    p = personas.crear(a, "Empleada de prueba")
    jornada.marcar(a, p, True)
    jornada.fichar(a, p, datetime(2026, 11, 19, 8, 0))
    _, salida = jornada.fichar(a, p, datetime(2026, 11, 19, 15, 0))
    sinc(a); sinc(b)
    jornada.corregir(b, salida, "08:00", "15:30", "30", "Olvidó la pausa")
    sinc(b); sinc(a); sinc(b); sinc(a)
    filas = lambda con: sorted(tuple(f) for f in con.execute("SELECT * FROM jornadas"))   # noqa: E731
    assert len(filas(a)) == 3 and filas(a) == filas(b)
    equipo_nuevo()
    c = entidad.unirse_a_entidad(entorno["tmp"] / "pcC", entorno["dropbox"], "ceren",
                                 entorno["recuperacion"], "david", "Casa")
    assert filas(c) == filas(a)
    sinc(c); sinc(a)
    with pytest.raises(sqlcipher3.IntegrityError):
        b.execute("UPDATE jornadas SET salida = '23:00'")
    c.close()
