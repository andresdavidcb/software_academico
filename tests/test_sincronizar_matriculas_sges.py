import datetime as dt
from unittest.mock import Mock

import sincronizar_matriculas_sges as modulo


def test_obtener_anio_escolar_esperado_diciembre_siguiente() -> None:
    assert modulo.obtener_anio_escolar_esperado(dt.date(2026, 12, 16)) == 2027


def test_obtener_anio_escolar_esperado_otro_mes_actual() -> None:
    assert modulo.obtener_anio_escolar_esperado(dt.date(2026, 3, 1)) == 2026


def test_extraer_anio_desde_texto() -> None:
    assert modulo.extraer_anio_desde_texto("A?o lectivo 2027") == 2027


def test_verificar_anio_escolar_imprime_y_valida(monkeypatch, capsys) -> None:
    driver = Mock()
    elemento = Mock()
    elemento.text = "2027"
    elemento.get_attribute.return_value = "2027"

    wait = Mock()
    wait.until.return_value = elemento
    monkeypatch.setattr(modulo, "WebDriverWait", lambda d, t: wait)

    anio = modulo.verificar_anio_escolar(driver, fecha=dt.date(2026, 12, 16))

    assert anio == 2027
    wait.until.assert_called_once()
    assert "A?o escolar detectado en SGES: 2027" in capsys.readouterr().out
