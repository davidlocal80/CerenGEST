import pytest

from cerengest.nif import NifInvalido, validar


@pytest.mark.parametrize(
    "texto, esperado, tipo",
    [
        ("12345678Z", "12345678Z", "dni"),
        ("12345678-z", "12345678Z", "dni"),
        ("1234567L", "01234567L", "dni"),
        ("X1234567L", "X1234567L", "nie"),
        ("Y-1234567-X", "Y1234567X", "nie"),
        ("B12345674", "B12345674", "cif"),   # S.L.: control numérico
        ("Q2818002D", "Q2818002D", "cif"),   # organismo público: control letra
        ("E 1234567 4", "E12345674", "cif"),  # comunidad de bienes
        ("ESB12345674", "B12345674", "cif"),  # NIF-IVA intracomunitario
    ],
)
def test_validos(texto, esperado, tipo):
    nif = validar(texto)
    assert nif.valor == esperado
    assert nif.tipo == tipo


@pytest.mark.parametrize(
    "texto",
    ["", "12345678A", "X1234567A", "B12345675", "Q2818002E", "ABC", "123456789"],
)
def test_invalidos(texto):
    with pytest.raises(NifInvalido):
        validar(texto)
