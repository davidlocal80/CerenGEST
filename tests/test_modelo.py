import pytest
import sqlcipher3

from cerengest import contabilidad as cont
from cerengest import expedientes as exp
from cerengest import terceros as ter
from cerengest.contabilidad import Linea
from cerengest.terceros import DatoInvalido


# --- Terceros y técnicos ---------------------------------------------------

def test_tercero_normaliza_nif_y_busca(con):
    id_t = ter.crear_tercero(con, codigo="C_001", nombre="María López García", nif="12345678-z", es_cliente=1)
    fila = con.execute("SELECT * FROM terceros WHERE id = ?", (id_t,)).fetchone()
    assert fila["nif"] == "12345678Z"
    assert fila["tipo_persona"] == "fisica"
    assert [t["id"] for t in ter.buscar_terceros(con, "lópez")] == [id_t]
    assert [t["id"] for t in ter.buscar_terceros(con, "12345678-Z")] == [id_t]


def test_tercero_con_nif_erroneo_se_rechaza(con):
    with pytest.raises(DatoInvalido, match="letra"):
        ter.crear_tercero(con, nombre="X", nif="12345678A")


def test_tercero_con_documento_extranjero(con):
    """Pasaporte o documento de otro país: se guarda tal cual, con su tipo y su país."""
    id_t = ter.crear_tercero(con, nombre="John Smith", nif="ab 123456", tipo_identificador="pasaporte", pais="us")
    fila = con.execute("SELECT * FROM terceros WHERE id = ?", (id_t,)).fetchone()
    assert (fila["nif"], fila["tipo_identificador"], fila["pais"], fila["tipo_persona"]) == (
        "AB123456", "pasaporte", "US", "fisica")
    # sin tipo, se deduce del NIF; y al vaciar el identificador se vacía también su tipo
    id_e = ter.crear_tercero(con, nombre="Lisboa Lda", nif="PT123456789")
    assert con.execute("SELECT tipo_identificador, pais FROM terceros WHERE id = ?", (id_e,)).fetchone()[:] == (
        "nif_iva", "PT")
    ter.modificar_tercero(con, id_e, nif="")
    assert con.execute("SELECT nif, tipo_identificador FROM terceros WHERE id = ?", (id_e,)).fetchone()[:] == (
        None, None)
    # NIF español elegido pero mal escrito: se rechaza señalando la casilla
    with pytest.raises(DatoInvalido) as exc:
        ter.crear_tercero(con, nombre="X", nif="AB123456", tipo_identificador="nif")
    assert exc.value.campo == "nif"


def test_cif_marca_persona_juridica(con):
    id_t = ter.crear_tercero(con, nombre="Construcciones Sur S.L.", nif="B12345674")
    assert con.execute("SELECT tipo_persona FROM terceros WHERE id = ?", (id_t,)).fetchone()[0] == "juridica"


def test_catalogo_tecnicos(con):
    ter.crear_tecnico(con, nombre="Colaborador", titulacion="Arquitecto técnico")
    ter.crear_tecnico(con, nombre="David", titulacion="Arquitecto", colegio="COA", num_colegiado="1234", interno=1)
    assert [t["nombre"] for t in ter.tecnicos_activos(con)] == ["David", "Colaborador"]


# --- Expedientes y ficha ----------------------------------------------------

@pytest.fixture
def expediente(con):
    cliente = ter.crear_tercero(con, nombre="María López García", nif="12345678Z", municipio="Ogíjares")
    id_e = exp.crear_expediente(con, "E26_041", "Vivienda unifamiliar en Ogíjares",
                                tipo_encargo="PROY_VIV", cliente_id=cliente)
    exp.asignar_persona(con, id_e, cliente, "promotor")
    tec = ter.crear_tecnico(con, nombre="David", titulacion="Arquitecto", num_colegiado="1234", interno=1)
    exp.asignar_tecnico(con, id_e, tec, "proyectista")
    exp.asignar_tecnico(con, id_e, tec, "director_obra")
    return id_e


def test_codigo_expediente_unico(con, expediente):
    with pytest.raises(DatoInvalido, match="Ya existe"):
        exp.crear_expediente(con, "E26_041", "Otro")


def test_ficha_reune_todos_los_datos(con, expediente):
    exp.fijar_dato(con, expediente, "emplazamiento.ref_catastral", "1234567VG4113S")
    exp.fijar_dato(con, expediente, "obra.tipo_intervencion", "obra_nueva")
    f = exp.ficha(con, expediente)
    assert f["expediente.codigo"] == "E26_041"
    assert f["promotor.nombre"] == "María López García"
    assert f["promotor.nif"] == "12345678Z"
    assert f["proyectista.num_colegiado"] == "1234"
    assert f["director_obra.nombre"] == "David"
    assert f["emplazamiento.ref_catastral"] == "1234567VG4113S"


def test_dato_por_fase_hereda_el_general(con, expediente):
    exp.fijar_dato(con, expediente, "obra.pem", "230.000")
    exp.fijar_dato(con, expediente, "obra.pem", "245.000,50", fase="ejecucion")
    exp.fijar_dato(con, expediente, "obra.sup_construida", "186,40")
    assert exp.ficha(con, expediente)["obra.pem"] == "230000"
    assert exp.ficha(con, expediente, "basico")["obra.pem"] == "230000"
    assert exp.ficha(con, expediente, "ejecucion")["obra.pem"] == "245000.50"
    assert exp.ficha(con, expediente, "ejecucion")["obra.sup_construida"] == "186.40"


def test_dato_que_no_varia_por_fase(con, expediente):
    with pytest.raises(DatoInvalido, match="no varía por fase"):
        exp.fijar_dato(con, expediente, "emplazamiento.direccion", "C/ Olivo 12", fase="ejecucion")


def test_validacion_de_tipos(con, expediente):
    with pytest.raises(DatoInvalido, match="no es un número"):
        exp.fijar_dato(con, expediente, "obra.pem", "mucho")
    with pytest.raises(DatoInvalido, match="no está entre"):
        exp.fijar_dato(con, expediente, "obra.uso", "castillo")
    with pytest.raises(DatoInvalido, match="desconocido"):
        exp.fijar_dato(con, expediente, "obra.inventado", "1")


def test_borrar_dato_con_valor_vacio(con, expediente):
    exp.fijar_dato(con, expediente, "urbanismo.calificacion", "UAS")
    exp.fijar_dato(con, expediente, "urbanismo.calificacion", "")
    assert "urbanismo.calificacion" not in exp.ficha(con, expediente)


# --- Contabilidad -------------------------------------------------------------

def _factura(con, fecha="2026-03-10"):
    # Factura de 1.000 € + 21 % IVA − 15 % IRPF
    return cont.registrar_asiento(con, fecha, "Factura 2026-001", [
        Linea("430", debe_cent=106000),
        Linea("473", debe_cent=15000),
        Linea("705", haber_cent=100000),
        Linea("477", haber_cent=21000),
    ])


def test_asiento_cuadrado_y_saldos(con):
    _factura(con)
    assert cont.saldo(con, "430") == 106000
    assert cont.saldo(con, "705") == -100000
    assert cont.saldo(con, "4") == 106000 + 15000 - 21000


def test_asiento_descuadrado_no_se_guarda(con):
    with pytest.raises(cont.AsientoDescuadrado):
        cont.registrar_asiento(con, "2026-03-10", "Mal", [Linea("430", debe_cent=100), Linea("705", haber_cent=99)])
    assert con.execute("SELECT count(*) FROM asientos").fetchone()[0] == 0


def test_cuenta_inexistente_deshace_todo(con):
    with pytest.raises(DatoInvalido, match="no existe"):
        cont.registrar_asiento(con, "2026-03-10", "X", [Linea("430", debe_cent=100), Linea("999", haber_cent=100)])
    assert con.execute("SELECT count(*) FROM asientos").fetchone()[0] == 0


def test_asientos_no_se_pueden_modificar_ni_borrar(con):
    id_a = _factura(con)
    with pytest.raises(sqlcipher3.IntegrityError, match="no se modifican"):
        con.execute("UPDATE apuntes SET debe_cent = 1 WHERE asiento_id = ?", (id_a,))
    with pytest.raises(sqlcipher3.IntegrityError, match="no se borran"):
        con.execute("DELETE FROM asientos WHERE id = ?", (id_a,))


def test_anulacion_deja_saldo_a_cero_y_solo_una_vez(con):
    id_a = _factura(con)
    cont.anular_asiento(con, id_a, "2026-03-11", "importe equivocado")
    assert cont.saldo(con, "430") == 0
    assert cont.saldo(con, "7") == 0
    with pytest.raises(DatoInvalido, match="ya está anulado"):
        cont.anular_asiento(con, id_a, "2026-03-12", "otra vez")


def test_ejercicio_cerrado(con):
    cont.cerrar_ejercicio(con, 2025)
    with pytest.raises(DatoInvalido, match="cerrado"):
        _factura(con, "2025-12-31")
    _factura(con, "2026-01-02")


@pytest.mark.parametrize("texto, cent", [("1.234,56", 123456), ("1234.56", 123456), ("21", 2100), ("0,5", 50)])
def test_a_centimos(texto, cent):
    assert cont.a_centimos(texto) == cent


def test_a_centimos_rechaza_tres_decimales():
    with pytest.raises(DatoInvalido):
        cont.a_centimos("1,234")
