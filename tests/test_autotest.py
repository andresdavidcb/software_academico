"""Pruebas del arranque: abrir la interfaz o ejecutar una autoprueba."""

from pathlib import Path
from unittest.mock import Mock

import pytest

import autotest
import main


@pytest.mark.parametrize("opcion", ["--check-login", "--check-deps", "--check-ia"])
def test_autotest_no_abre_la_interfaz(monkeypatch, opcion) -> None:
    prueba, ventana = Mock(return_value=2), Mock()
    monkeypatch.setitem(autotest.AUTOTESTS, opcion, (prueba, "defecto.json"))
    monkeypatch.setattr(main, "InterfazReporte", ventana)
    monkeypatch.setattr(main.sys, "argv", ["EduSync.exe", opcion, "otra.json"])
    assert main.main() == 2
    prueba.assert_called_once_with(Path("otra.json"))
    monkeypatch.setattr(main.sys, "argv", ["EduSync.exe", opcion])
    main.main()
    prueba.assert_called_with(Path("defecto.json"))
    ventana.assert_not_called()


def test_sin_opciones_abre_la_interfaz(monkeypatch) -> None:
    ventana = Mock()
    monkeypatch.setattr(main, "InterfazReporte", ventana)
    monkeypatch.setattr(main.sys, "argv", ["main.py"])
    assert main.main() == 0
    ventana.return_value.mainloop.assert_called_once_with()
