import pytest
from selenium.common.exceptions import WebDriverException

from simat import sesion
from simat.sesion import Credenciales, abrir_navegador, obtener_credenciales


def test_obtener_credenciales_lee_y_limpia_el_entorno(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("SIMAT_URL", " https://simat.test/ ")
    monkeypatch.setenv("SIMAT_USUARIO", " usuario ")
    monkeypatch.setenv("SIMAT_CONTRASENA", "secreta")

    assert obtener_credenciales() == Credenciales(
        url="https://simat.test/",
        usuario="usuario",
        contrasena="secreta",
    )


def test_obtener_credenciales_faltantes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    for nombre in ("SIMAT_URL", "SIMAT_USUARIO", "SIMAT_CONTRASENA"):
        monkeypatch.setenv(nombre, "")

    with pytest.raises(ValueError, match="SIMAT_URL"):
        obtener_credenciales()


def test_abrir_navegador_traduce_el_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fallar():
        raise WebDriverException("driver no disponible")

    monkeypatch.setattr(sesion.webdriver, "Chrome", fallar)

    with pytest.raises(RuntimeError, match="No se pudo iniciar Chrome"):
        abrir_navegador()
