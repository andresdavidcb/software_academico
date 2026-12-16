from unittest.mock import Mock

import pytest

from simat import proceso as modulo
from simat.proceso import ProcesoSimat
from simat.sesion import Credenciales

CREDENCIALES = Credenciales("https://simat.test/", "usuario", "secreta")


class ProcesoFalso(ProcesoSimat):
    """Proceso mínimo para probar el ciclo de vida de la clase base."""

    def __init__(self, listo: bool = True) -> None:
        super().__init__(CREDENCIALES)
        self.listo = listo
        self.procesado = False

    def preparar(self) -> bool:
        return self.listo

    def procesar(self, driver) -> None:
        self.procesado = True


def test_ejecutar_inicia_sesion_procesa_y_cierra(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    driver = Mock()
    llamadas = []
    monkeypatch.setattr(
        modulo, "abrir_navegador", lambda directorio_descarga=None: driver
    )
    monkeypatch.setattr(
        modulo,
        "iniciar_sesion",
        lambda d, c: llamadas.append((d, c)) or True,
    )

    proceso = ProcesoFalso()
    proceso.ejecutar(esperar_enter=False)

    assert proceso.procesado
    assert llamadas == [(driver, CREDENCIALES)]
    driver.quit.assert_called_once()


def test_preparar_falso_no_abre_navegador(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    abrir = Mock()
    monkeypatch.setattr(modulo, "abrir_navegador", lambda directorio_descarga=None: abrir())

    ProcesoFalso(listo=False).ejecutar(esperar_enter=False)

    abrir.assert_not_called()


def test_login_fallido_no_procesa_pero_cierra(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    driver = Mock()
    monkeypatch.setattr(
        modulo, "abrir_navegador", lambda directorio_descarga=None: driver
    )
    monkeypatch.setattr(modulo, "iniciar_sesion", lambda d, c: False)

    proceso = ProcesoFalso()
    proceso.ejecutar(esperar_enter=False)

    assert not proceso.procesado
    driver.quit.assert_called_once()


def test_procesos_concretos_heredan_la_base() -> None:
    from matriculas_masivas import MatriculadorMasivo
    from reportar_reprobados import ReportadorReprobados

    assert issubclass(ReportadorReprobados, ProcesoSimat)
    assert issubclass(MatriculadorMasivo, ProcesoSimat)
