import pytest

from cerengest import claves, entidad


def test_crear_y_reabrir_con_almacen(tmp_path):
    con, recuperacion = entidad.crear_entidad(tmp_path, "ceren", "CEREN Arquitectura C.B.", "comunidad_bienes")
    con.close()

    con = entidad.abrir_entidad(entidad.ruta_entidad(tmp_path, "ceren"))
    datos = entidad.info(con)
    assert datos.nombre == "CEREN Arquitectura C.B."
    assert datos.tipo == "comunidad_bienes"
    assert datos.version_esquema == entidad.esquema.VERSION_ACTUAL
    assert len(recuperacion.split("-")) == 14


def test_archivo_esta_cifrado(tmp_path):
    con, _ = entidad.crear_entidad(tmp_path, "ceren", "CEREN Arquitectura C.B.", "comunidad_bienes")
    con.close()
    contenido = entidad.ruta_entidad(tmp_path, "ceren").read_bytes()
    assert not contenido.startswith(b"SQLite format 3")
    assert b"CEREN" not in contenido
    assert b"metadatos" not in contenido


def test_clave_incorrecta(tmp_path):
    con, _ = entidad.crear_entidad(tmp_path, "ceren", "CEREN", "comunidad_bienes")
    con.close()
    with pytest.raises(entidad.ClaveIncorrecta):
        entidad.abrir_entidad(entidad.ruta_entidad(tmp_path, "ceren"), claves.generar_clave())


def test_equipo_sin_la_maestra_la_recupera_con_la_clave_de_recuperacion(tmp_path):
    con, recuperacion = entidad.crear_entidad(tmp_path, "david", "David", "persona_fisica")
    con.close()
    claves.borrar_de_almacen("david")  # este equipo se queda sin la maestra (la local sigue)
    ruta = entidad.ruta_entidad(tmp_path, "david")
    entidad.abrir_entidad(ruta).close()  # la base se abre con la local

    tecleada = recuperacion.lower().replace("-", " ")
    entidad.restaurar_con_recuperacion(ruta, tecleada).close()
    assert claves.leer_de_almacen("david") == claves.desde_recuperacion(recuperacion)


def test_recuperacion_con_error_de_tecleo():
    texto = claves.a_recuperacion(claves.generar_clave())
    grupos = texto.split("-")
    grupos[3] = "AAAA" if grupos[3] != "AAAA" else "BBBB"
    with pytest.raises(claves.ClaveRecuperacionInvalida):
        claves.desde_recuperacion("-".join(grupos))


def test_no_sobrescribe_entidad_existente(tmp_path):
    entidad.crear_entidad(tmp_path, "ceren", "CEREN", "comunidad_bienes")[0].close()
    with pytest.raises(entidad.ErrorEntidad):
        entidad.crear_entidad(tmp_path, "ceren", "Otra", "comunidad_bienes")


def test_id_no_valido(tmp_path):
    with pytest.raises(entidad.ErrorEntidad):
        entidad.crear_entidad(tmp_path, "CEREN Arquitectura", "X", "comunidad_bienes")


def test_el_almacen_no_pisa_la_clave_de_otra_base(tmp_path):
    """15/11/2026: una segunda demo con el mismo id pisó la clave de la primera, que dejó de abrirse."""
    entidad.crear_entidad(tmp_path / "a", "demo", "Demo A", "comunidad_bienes")[0].close()
    clave_a = claves.leer_de_almacen("demo")
    with pytest.raises(claves.ClaveYaExiste, match="otra clave para «demo»"):
        entidad.crear_entidad(tmp_path / "b", "demo", "Demo B", "comunidad_bienes")
    assert not entidad.ruta_entidad(tmp_path / "b", "demo").exists()
    assert claves.leer_de_almacen("demo") == clave_a
    entidad.abrir_entidad(entidad.ruta_entidad(tmp_path / "a", "demo")).close()


def test_guardar_la_misma_clave_otra_vez_no_falla_y_sustituir_es_a_proposito():
    a, b = claves.generar_clave(), claves.generar_clave()
    claves.guardar_en_almacen("x1", a)
    claves.guardar_en_almacen("x1", a)
    with pytest.raises(claves.ClaveYaExiste):
        claves.guardar_en_almacen("x1", b)
    claves.guardar_en_almacen("x1", b, sustituir=True)
    assert claves.leer_de_almacen("x1") == b


def test_recuperacion_no_pisa_otra_clave_sin_confirmar(tmp_path):
    con, recuperacion = entidad.crear_entidad(tmp_path, "david", "David", "persona_fisica")
    con.close()
    claves.guardar_en_almacen("david", claves.generar_clave(), sustituir=True)  # otra base «david» en este equipo
    ruta = entidad.ruta_entidad(tmp_path, "david")
    with pytest.raises(claves.ClaveYaExiste):
        entidad.restaurar_con_recuperacion(ruta, recuperacion)
    entidad.restaurar_con_recuperacion(ruta, recuperacion, sustituir=True).close()
    entidad.abrir_entidad(ruta).close()


# --- P5: clave local y clave maestra ---------------------------------------------------------------------------------

def _base_antigua(carpeta, id_entidad="ceren"):
    """Base como las de antes de P5: cifrada con la maestra y sin clave local en el almacén."""
    con, recuperacion = entidad.crear_entidad(carpeta, id_entidad, "CEREN", "comunidad_bienes")
    maestra = claves.leer_de_almacen(id_entidad)
    entidad._rekey(con, maestra)
    con.execute("DELETE FROM metadatos WHERE clave = 'huella_maestra'")
    con.close()
    claves.borrar_local(id_entidad)
    return entidad.ruta_entidad(carpeta, id_entidad), maestra, recuperacion


def _abre_con(ruta, clave):
    try:
        entidad._conectar(ruta, clave).close()
        return True
    except entidad.ClaveIncorrecta:
        return False


def test_la_base_nueva_va_con_clave_local_distinta_de_la_maestra(tmp_path):
    con, recuperacion = entidad.crear_entidad(tmp_path, "ceren", "CEREN", "comunidad_bienes")
    con.close()
    ruta = entidad.ruta_entidad(tmp_path, "ceren")
    maestra, local = claves.leer_de_almacen("ceren"), claves.leer_local("ceren")
    assert maestra == claves.desde_recuperacion(recuperacion)
    assert local and local != maestra
    assert _abre_con(ruta, local) and not _abre_con(ruta, maestra)


def test_base_antigua_pasa_a_clave_local_al_abrir(tmp_path):
    ruta, maestra, _ = _base_antigua(tmp_path)
    con = entidad.abrir_entidad(ruta)
    assert entidad.info(con).nombre == "CEREN"
    con.close()
    local = claves.leer_local("ceren")
    assert local and _abre_con(ruta, local) and not _abre_con(ruta, maestra)
    assert claves.leer_de_almacen("ceren") == maestra
    entidad.abrir_entidad(ruta).close()


def test_conversion_cortada_tras_guardar_la_clave_y_antes_del_rekey(tmp_path, monkeypatch):
    ruta, maestra, _ = _base_antigua(tmp_path)

    def corte(con, clave):
        raise OSError("corte de luz")

    monkeypatch.setattr(entidad, "_rekey", corte)
    with pytest.raises(OSError):
        entidad.abrir_entidad(ruta)
    guardada = claves.leer_local("ceren")
    assert guardada and _abre_con(ruta, maestra)       # la base sigue con la maestra
    monkeypatch.undo()
    entidad.abrir_entidad(ruta).close()                 # el siguiente arranque repite y termina
    assert claves.leer_local("ceren") == guardada and _abre_con(ruta, guardada)


def test_conversion_cortada_tras_el_rekey(tmp_path, monkeypatch):
    ruta, maestra, _ = _base_antigua(tmp_path)
    original = entidad._rekey

    def rekey_y_corte(con, clave):
        original(con, clave)
        raise OSError("corte de luz")

    monkeypatch.setattr(entidad, "_rekey", rekey_y_corte)
    with pytest.raises(OSError):
        entidad.abrir_entidad(ruta)
    monkeypatch.undo()
    con = entidad.abrir_entidad(ruta)
    assert entidad.info(con).id == "ceren"
    con.close()
    assert not _abre_con(ruta, maestra)


def test_rotar_la_clave_local(tmp_path):
    con, recuperacion = entidad.crear_entidad(tmp_path, "ceren", "CEREN", "comunidad_bienes")
    ruta = entidad.ruta_entidad(tmp_path, "ceren")
    anterior = claves.leer_local("ceren")
    entidad.rotar_clave_local(con, ruta)
    assert entidad.info(con).nombre == "CEREN"          # la conexión sigue valiendo
    con.close()
    nueva = claves.leer_local("ceren")
    assert nueva != anterior and _abre_con(ruta, nueva) and not _abre_con(ruta, anterior)
    assert claves.leer_local_provisional("ceren") is None
    assert claves.leer_de_almacen("ceren") == claves.desde_recuperacion(recuperacion)  # la maestra no cambia
    entidad.abrir_entidad(ruta).close()


@pytest.mark.parametrize("momento", ["antes_del_rekey", "tras_el_rekey", "antes_de_promover"])
def test_rotacion_cortada_siempre_se_abre(tmp_path, monkeypatch, momento):
    con, _ = entidad.crear_entidad(tmp_path, "ceren", "CEREN", "comunidad_bienes")
    ruta = entidad.ruta_entidad(tmp_path, "ceren")
    original_rekey = entidad._rekey

    def corte(*_a, **_k):
        raise OSError("corte de luz")

    if momento == "antes_del_rekey":
        monkeypatch.setattr(entidad, "_rekey", corte)
    elif momento == "tras_el_rekey":
        monkeypatch.setattr(entidad, "_rekey", lambda c, k: (original_rekey(c, k), corte()))
    else:
        monkeypatch.setattr(claves, "guardar_local", corte)
    with pytest.raises(OSError):
        entidad.rotar_clave_local(con, ruta)
    con.close()
    monkeypatch.undo()
    con = entidad.abrir_entidad(ruta)
    assert entidad.info(con).id == "ceren"
    con.close()
    assert claves.leer_local_provisional("ceren") is None
    assert _abre_con(ruta, claves.leer_local("ceren"))


def test_recuperacion_en_otro_equipo_con_base_antigua(tmp_path):
    ruta, maestra, recuperacion = _base_antigua(tmp_path)
    claves.borrar_de_almacen("ceren")                    # otro equipo: el almacén está vacío
    with pytest.raises(entidad.ClaveNoDisponible):
        entidad.abrir_entidad(ruta)
    entidad.restaurar_con_recuperacion(ruta, recuperacion).close()
    assert claves.leer_de_almacen("ceren") == maestra and claves.leer_local("ceren")
    entidad.abrir_entidad(ruta).close()


def test_recuperacion_sin_la_clave_local_no_abre_y_lo_explica(tmp_path):
    con, recuperacion = entidad.crear_entidad(tmp_path, "ceren", "CEREN", "comunidad_bienes")
    con.close()
    claves.borrar_local("ceren")
    claves.borrar_de_almacen("ceren")
    with pytest.raises(entidad.ClaveIncorrecta, match="restaura una copia"):
        entidad.restaurar_con_recuperacion(entidad.ruta_entidad(tmp_path, "ceren"), recuperacion)


def test_recuperacion_de_otra_entidad_se_rechaza_por_la_huella(tmp_path):
    con, _ = entidad.crear_entidad(tmp_path / "a", "ceren", "CEREN", "comunidad_bienes")
    con.close()
    claves.borrar_de_almacen("ceren")
    otra = claves.a_recuperacion(claves.generar_clave())
    with pytest.raises(entidad.ClaveIncorrecta, match="no es la de esta entidad"):
        entidad.restaurar_con_recuperacion(entidad.ruta_entidad(tmp_path / "a", "ceren"), otra)
    assert claves.leer_de_almacen("ceren") is None


# --- P5: copia antes de migrar el esquema ----------------------------------------------------------------------------

def _bajar_version(ruta, n):
    """Simula una base de un programa anterior: solo se toca el número de versión (las migraciones no se repiten
    en la prueba porque se sustituye la lista)."""
    con = entidad.abrir_entidad(ruta)
    con.execute("UPDATE metadatos SET valor = ? WHERE clave = 'version_esquema'", (str(n),))
    con.close()


def test_copia_antes_de_migrar(tmp_path, monkeypatch):
    con, _ = entidad.crear_entidad(tmp_path, "ceren", "CEREN", "comunidad_bienes")
    con.close()
    ruta = entidad.ruta_entidad(tmp_path, "ceren")
    actual = entidad.esquema.VERSION_ACTUAL
    _bajar_version(ruta, actual - 1)
    aplicadas = []
    monkeypatch.setattr(entidad.esquema, "MIGRACIONES",
                        entidad.esquema.MIGRACIONES[:-1] + [("SELECT 1;", lambda c: aplicadas.append(1))])
    entidad.abrir_entidad(ruta).close()
    assert aplicadas == [1]
    copias_ = list((tmp_path / "antes-de-migrar").iterdir())
    assert len(copias_) == 1 and copias_[0].name.startswith(f"ceren_M{actual - 1:02d}_")
    assert (copias_[0] / "ceren.cgdb").exists()
    # La copia es la base de antes de migrar
    v = entidad._conectar(copias_[0] / "ceren.cgdb", claves.leer_local("ceren"))
    assert v.execute("SELECT valor FROM metadatos WHERE clave = 'version_esquema'").fetchone()[0] == str(actual - 1)
    v.close()
    entidad.abrir_entidad(ruta).close()  # ya al día: no hace otra
    assert len(list((tmp_path / "antes-de-migrar").iterdir())) == 1


def test_si_la_migracion_falla_dice_donde_esta_la_copia(tmp_path, monkeypatch):
    con, _ = entidad.crear_entidad(tmp_path, "ceren", "CEREN", "comunidad_bienes")
    con.close()
    ruta = entidad.ruta_entidad(tmp_path, "ceren")
    _bajar_version(ruta, entidad.esquema.VERSION_ACTUAL - 1)

    def falla(c):
        raise RuntimeError("migración rota")

    monkeypatch.setattr(entidad.esquema, "MIGRACIONES", entidad.esquema.MIGRACIONES[:-1] + [("SELECT 1;", falla)])
    with pytest.raises(entidad.ErrorEntidad, match="antes-de-migrar"):
        entidad.abrir_entidad(ruta)


def test_se_conservan_las_cinco_ultimas_copias_de_antes_de_migrar(tmp_path):
    con, _ = entidad.crear_entidad(tmp_path, "ceren", "CEREN", "comunidad_bienes")
    ruta = entidad.ruta_entidad(tmp_path, "ceren")
    raiz = tmp_path / "antes-de-migrar"
    for i in range(6):
        (raiz / f"ceren_M{30 + i:02d}_2026-01-0{i + 1}_090000").mkdir(parents=True)
    (raiz / "otra_M30_2026-01-01_090000").mkdir()
    nueva = entidad.copiar_antes_de_migrar(con, ruta, 37)
    con.close()
    quedan = sorted(c.name for c in raiz.iterdir())
    assert len([q for q in quedan if q.startswith("ceren_")]) == 5
    assert nueva.name in quedan and "otra_M30_2026-01-01_090000" in quedan
    assert "ceren_M30_2026-01-01_090000" not in quedan and "ceren_M31_2026-01-02_090000" not in quedan

