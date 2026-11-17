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


def test_otro_equipo_sin_clave_usa_recuperacion(tmp_path):
    con, recuperacion = entidad.crear_entidad(tmp_path, "david", "David", "persona_fisica")
    con.close()
    claves.borrar_de_almacen("david")  # simula un PC nuevo
    ruta = entidad.ruta_entidad(tmp_path, "david")

    with pytest.raises(entidad.ClaveNoDisponible):
        entidad.abrir_entidad(ruta)

    tecleada = recuperacion.lower().replace("-", " ")
    entidad.restaurar_con_recuperacion(ruta, tecleada).close()
    entidad.abrir_entidad(ruta).close()  # ya está en el almacén


def test_recuperacion_con_error_de_tecleo():
    texto = claves.a_recuperacion(claves.generar_clave())
    grupos = texto.split("-")
    grupos[3] = "AAAA" if grupos[3] != "AAAA" else "BBBB"
    with pytest.raises(claves.ClaveRecuperacionInvalida):
        claves.desde_recuperacion("-".join(grupos))


def test_cambiar_clave_invalida_la_anterior(tmp_path):
    con, recuperacion_vieja = entidad.crear_entidad(tmp_path, "ceren", "CEREN", "comunidad_bienes")
    nueva = entidad.cambiar_clave(con, "ceren")
    con.close()
    ruta = entidad.ruta_entidad(tmp_path, "ceren")

    with pytest.raises(entidad.ClaveIncorrecta):
        entidad.abrir_entidad(ruta, claves.desde_recuperacion(recuperacion_vieja))
    entidad.abrir_entidad(ruta, claves.desde_recuperacion(nueva)).close()
    entidad.abrir_entidad(ruta).close()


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

