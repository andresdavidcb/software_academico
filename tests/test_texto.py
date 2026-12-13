from simat.texto import normalizar


def test_normalizar_quita_tildes_mayusculas_y_espacios() -> None:
    assert normalizar("  Matrícula\tMASIVA ") == "matricula masiva"
    assert normalizar("Situación Académica") == "situacion academica"


def test_normalizar_acepta_none_y_numeros() -> None:
    assert normalizar(None) == ""
    assert normalizar(1068826312) == "1068826312"
