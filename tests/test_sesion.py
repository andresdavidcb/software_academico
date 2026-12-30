from unittest.mock import Mock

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
    # Aislar de la BD local: sin credenciales guardadas debe usar .env.
    from simat.configuracion import CredencialesPortal

    monkeypatch.setattr(
        "simat.configuracion.obtener_credenciales_portal",
        lambda portal: CredencialesPortal(portal=portal, url="", usuario="", contrasena=""),
    )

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
    from simat.configuracion import CredencialesPortal

    monkeypatch.setattr(
        "simat.configuracion.obtener_credenciales_portal",
        lambda portal: CredencialesPortal(portal=portal, url="", usuario="", contrasena=""),
    )

    with pytest.raises(ValueError, match="SIMAT_USUARIO"):
        obtener_credenciales()


def test_simat_usa_la_direccion_oficial_sin_env(monkeypatch: pytest.MonkeyPatch) -> None:
    from simat.configuracion import CredencialesPortal

    monkeypatch.setenv("SIMAT_URL", "")
    monkeypatch.setattr(
        "simat.configuracion.obtener_credenciales_portal",
        lambda portal: CredencialesPortal(portal=portal, url="", usuario="u", contrasena="c"),
    )
    assert obtener_credenciales() == Credenciales(sesion.URL_SIMAT, "u", "c")


def test_abrir_navegador_traduce_el_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fallar():
        raise WebDriverException("driver no disponible")

    monkeypatch.setattr(sesion.webdriver, "Chrome", fallar)

    with pytest.raises(RuntimeError, match="No se pudo iniciar Chrome"):
        abrir_navegador()


def test_casilla_en_columna_detecta_encabezado() -> None:
    casilla = Mock()
    fila = Mock()
    tabla = Mock()
    celda = Mock()
    otra_celda = Mock()
    codigo = Mock()
    codigo.text = "Código"
    seleccionar = Mock()
    seleccionar.text = "Seleccionar"
    encabezado = Mock()
    encabezado.find_elements.return_value = [codigo, seleccionar]

    casilla.find_element.side_effect = [fila, celda]
    fila.find_element.return_value = tabla
    fila.find_elements.return_value = [otra_celda, celda]
    tabla.find_elements.return_value = [encabezado]

    assert sesion.casilla_en_columna(casilla, "Seleccionar")


def test_seleccionar_institucion_clica_buscar_y_casilla(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    driver = Mock()
    boton = Mock()
    casilla = Mock()
    resultados = iter([boton, casilla])

    class EsperaFalsa:
        def __init__(self, *args, **kwargs) -> None:
            pass

        def until(self, condicion):
            return next(resultados)

    clics = []
    monkeypatch.setattr(sesion, "WebDriverWait", EsperaFalsa)
    monkeypatch.setattr(
        sesion, "hacer_clic", lambda d, elemento: clics.append(elemento)
    )
    monkeypatch.setattr(
        sesion,
        "esperar_carga_completa",
        lambda d: clics.append("carga"),
    )

    sesion.seleccionar_institucion(driver)

    assert clics == [boton, casilla, "carga"]


def test_selector_buscar_instituciones_ignora_mayusculas() -> None:
    xpath = sesion.SELECTOR_BUSCAR_INSTITUCIONES[1]

    assert "translate(" in xpath
    assert "buscar institu" in xpath


def test_seleccionar_institucion_reintenta_casilla_no_marcada(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    driver = Mock()
    boton = Mock()
    casilla = Mock()
    casilla.get_attribute.return_value = "checkbox"
    casilla.is_selected.side_effect = [False, False, True]
    casilla.find_element.side_effect = WebDriverException("sin etiqueta")
    resultados = iter([boton, casilla])

    class EsperaFalsa:
        def __init__(self, *args, **kwargs) -> None:
            pass

        def until(self, condicion):
            return next(resultados)

    monkeypatch.setattr(sesion, "WebDriverWait", EsperaFalsa)
    monkeypatch.setattr(sesion, "hacer_clic", lambda d, elemento: None)
    monkeypatch.setattr(sesion, "esperar_carga_completa", lambda d: None)

    sesion.seleccionar_institucion(driver)

    driver.execute_script.assert_called_once()

