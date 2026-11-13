import pytest

from cerengest import categorias as cat
from cerengest import expedientes as exp
from cerengest.terceros import DatoInvalido


@pytest.mark.parametrize("tipo, categoria", [
    ("CEE_PISO", "CEE"), ("CEE_EDIFICIO", "CEE"), ("IEE", "ITE_IEE"), ("IEE_ITE", "ITE_IEE"),
    ("PROYECTO", "EDIFICACION"), ("PROYECTO_DO", "EDIFICACION"), ("PROY_VIV", "EDIFICACION"),
    ("LICENCIA", "LICENCIAS"), ("LICENCIA_DR", "LICENCIAS"), ("INFORME", "INFORMES"), ("TASACION", "INFORMES"),
    ("LEVANTAMIENTO", "INFORMES"), ("URB_ED", "URBANISMO"), ("DOCENCIA", "DOCENCIA"), ("BREEAM", "BREEAM"),
    ("Concursos", "CONCURSOS"), ("OTROS", "OTROS"), ("TIPO", "OTROS"), (None, None), ("", None),
])
def test_categoria_de_cada_tipo(tipo, categoria):
    assert cat.de_tipo(tipo) == categoria


def test_lista_inicial(con):
    assert [k["nombre"] for k in cat.lista(con)] == [
        "Edificación", "CEE", "ITE-IEE", "Licencias", "Urbanismo", "Informes", "Docencia", "Concursos",
        "BREEAM", "Otros"]


def test_crear_expediente_con_categoria(con):
    a = exp.crear_expediente(con, "E26_101", "Vivienda", categoria="EDIFICACION")
    b = exp.crear_expediente(con, "E26_102", "Piso", tipo_encargo="CEE_PISO")   # se deduce
    fila = lambda i: con.execute("SELECT categoria FROM expedientes WHERE id = ?", (i,)).fetchone()[0]  # noqa: E731
    assert (fila(a), fila(b)) == ("EDIFICACION", "CEE")
    with pytest.raises(DatoInvalido):
        exp.crear_expediente(con, "E26_103", "X", categoria="NADA")
    exp.cambiar_categoria(con, a, "BREEAM")
    assert fila(a) == "BREEAM"
    assert exp.ficha(con, a)["expediente.categoria"] == "BREEAM"


def test_configurar_la_lista(con):
    codigo = cat.crear(con, "Peritaciones")
    assert codigo == "PERITACIONES" and cat.existe(con, codigo)
    with pytest.raises(DatoInvalido):
        cat.crear(con, "peritaciones")
    cat.cambiar(con, "DOCENCIA", activa=False)
    cat.cambiar(con, "ITE_IEE", nombre="ITE / IEE")
    assert "DOCENCIA" not in {k["codigo"] for k in cat.lista(con)}
    assert cat.nombres(con)["ITE_IEE"] == "ITE / IEE"
    # una categoría oculta sigue valiendo para los expedientes que ya la tienen
    exp.crear_expediente(con, "E26_104", "Curso", categoria="DOCENCIA")


def test_migracion_asigna_categoria_a_lo_que_ya_habia(con):
    from cerengest import esquema
    from cerengest.bd import ahora, nuevo_id

    # expedientes que ya existían antes de la migración 7 (sin categoría)
    for codigo, tipo in (("E24_100", "CEE_PISO"), ("E23_135", "PROYECTO"), ("E22_001", None)):
        con.execute("INSERT INTO expedientes (id, codigo, titulo, tipo_encargo, fecha_alta, creado, modificado)"
                    " VALUES (?, ?, 'X', ?, '2024-10-01', ?, ?)", (nuevo_id(), codigo, tipo, ahora(), ahora()))
    esquema._semillas_m7(con)   # INSERT OR IGNORE: repetirla no duplica categorías
    assert dict(con.execute("SELECT codigo, categoria FROM expedientes").fetchall()) == {
        "E24_100": "CEE", "E23_135": "EDIFICACION", "E22_001": None}
    assert con.execute("SELECT count(*) FROM categorias_encargo").fetchone()[0] == 10
