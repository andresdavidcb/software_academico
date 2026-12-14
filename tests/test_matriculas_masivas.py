from unittest.mock import Mock

import pytest
from selenium.common.exceptions import TimeoutException
from selenium.webdriver.common.by import By

import matriculas_masivas as modulo
from matriculas_masivas import (
    SELECTOR_BOTON_BUSCAR,
    SELECTOR_BOTON_GUARDAR,
    SELECTOR_GRADO,
    SELECTOR_GRUPO,
    SELECTOR_JORNADA,
    SELECTOR_MENU_MATRICULA,
    SELECTOR_SELECCIONAR_TODO,
    TEXTO_SUBMENU_MATRICULAS,
    VALOR_GRUPO,
    VALOR_JORNADA_UNICA,
    navegar_a_matriculas_masivas,
)


def test_selector_del_menu_matricula() -> None:
    assert SELECTOR_MENU_MATRICULA == (
        By.XPATH,
        '//*[@id="menu$MenuDropDown$6"]',
    )


def test_selectores_de_matricula() -> None:
    assert SELECTOR_JORNADA == (By.CSS_SELECTOR, 'select[name="menuJornadaSede"]')
    assert SELECTOR_GRADO == (By.CSS_SELECTOR, 'select[name="menuGradoSede"]')
    assert SELECTOR_GRUPO[0] == By.XPATH
    assert "tr[4]/td[4]" in SELECTOR_GRUPO[1]
    assert SELECTOR_BOTON_BUSCAR[1].endswith("input[3]")
    assert SELECTOR_SELECCIONAR_TODO[1].endswith("tr[9]/td[1]/div/input")
    assert SELECTOR_BOTON_GUARDAR[1].endswith("input[2]")


def test_navegar_abre_menu_y_submenu(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    driver = Mock()
    driver.current_url = "https://simat.test/matriculas"
    driver.title = "Matrículas"
    submenu = object()
    llamadas = []

    monkeypatch.setattr(
        modulo,
        "abrir_menu_matricula",
        lambda d, selector=None: llamadas.append(("menu", d, selector)),
    )
    monkeypatch.setattr(
        modulo,
        "esperar_enlace_por_texto",
        lambda d, texto, excluir=(): (
            llamadas.append(("buscar", d, texto)) or submenu
        ),
    )
    monkeypatch.setattr(
        modulo,
        "hacer_clic",
        lambda d, elemento: llamadas.append(("clic", d, elemento)),
    )
    monkeypatch.setattr(
        modulo,
        "esperar_carga_completa",
        lambda d: llamadas.append(("carga", d)),
    )
    monkeypatch.setattr(
        modulo,
        "esperar_dom_estable",
        lambda d: llamadas.append(("estable", d)),
    )
    monkeypatch.setattr(
        modulo,
        "seleccionar_institucion",
        lambda d, selector=None: llamadas.append(("institucion", d, selector)),
    )

    navegar_a_matriculas_masivas(driver)

    assert llamadas == [
        ("menu", driver, SELECTOR_MENU_MATRICULA),
        ("buscar", driver, TEXTO_SUBMENU_MATRICULAS),
        ("clic", driver, submenu),
        ("carga", driver),
        ("estable", driver),
        ("institucion", driver, modulo.SELECTOR_SELECCIONAR_INSTITUCION),
    ]


def _opcion(valor: str, texto: str = "") -> Mock:
    opcion = Mock()
    opcion.get_attribute.return_value = valor
    opcion.text = texto or valor
    return opcion


def test_seleccionar_opcion_por_texto_normalizado(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    driver = Mock()
    select_el = Mock()
    opcion_vacia = _opcion("", "--")
    opcion_unica = _opcion("J1", "UNICA")
    llamadas = []

    class SelectFalso:
        def __init__(self, elemento):
            self.options = [opcion_vacia, opcion_unica]
            assert elemento is select_el

        def select_by_value(self, valor):
            llamadas.append(("value", valor))

        def select_by_visible_text(self, texto):
            llamadas.append(("texto", texto))

    class EsperaFalsa:
        def __init__(self, *args, **kwargs):
            pass

        def until(self, condicion):
            return select_el

    monkeypatch.setattr(modulo, "WebDriverWait", EsperaFalsa)
    monkeypatch.setattr(modulo, "Select", SelectFalso)
    monkeypatch.setattr(modulo, "esperar_dom_estable", lambda d: None)

    modulo.seleccionar_opcion(driver, SELECTOR_JORNADA, texto=VALOR_JORNADA_UNICA)

    assert llamadas == [("value", "J1")]


def test_valores_grado_desde_2(monkeypatch: pytest.MonkeyPatch) -> None:
    driver = Mock()
    select_el = Mock()

    class SelectFalso:
        def __init__(self, elemento):
            self.options = [
                _opcion("-1"),
                _opcion("0"),
                _opcion("1"),
                _opcion("2"),
                _opcion("5"),
                _opcion("3"),
            ]

    class EsperaFalsa:
        def __init__(self, *args, **kwargs):
            pass

        def until(self, condicion):
            return select_el

    monkeypatch.setattr(modulo, "WebDriverWait", EsperaFalsa)
    monkeypatch.setattr(modulo, "Select", SelectFalso)

    assert modulo.valores_grado(driver) == ["2", "3", "5"]


def test_cantidad_registros_ignora_encabezado() -> None:
    driver = Mock()
    control = Mock()
    tabla = Mock()
    fila_control = Mock()
    fila_encabezado = Mock()
    fila_vacia = Mock()
    fila_dato = Mock()
    celda_th = Mock()
    celda_vacia = Mock()
    celda_vacia.text = "   "
    celda_dato = Mock()
    celda_dato.text = "123"

    control.find_element.side_effect = [tabla, fila_control]
    tabla.find_elements.return_value = [
        fila_encabezado,
        fila_control,
        fila_vacia,
        fila_dato,
    ]
    fila_encabezado.find_elements.side_effect = [[celda_th], [celda_th]]
    fila_vacia.find_elements.side_effect = [[], [celda_vacia]]
    fila_dato.find_elements.side_effect = [[], [celda_dato]]
    driver.find_elements.return_value = [control]

    assert modulo.cantidad_registros(driver) == 1


def test_matricular_por_grado_ignora_sin_registros(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    driver = Mock()
    llamadas = []

    monkeypatch.setattr(
        modulo,
        "seleccionar_opcion",
        lambda d, selector, value=None, texto=None: llamadas.append(
            ("select", selector, value, texto)
        ),
    )
    monkeypatch.setattr(modulo, "valores_grado", lambda d: ["2", "3"])
    monkeypatch.setattr(
        modulo,
        "buscar_matriculados",
        lambda d: llamadas.append(("buscar",)),
    )
    monkeypatch.setattr(modulo, "cantidad_registros", lambda d: 0)
    monkeypatch.setattr(
        modulo,
        "guardar_matricula",
        lambda d: llamadas.append(("guardar",)),
    )

    modulo.matricular_por_grado(driver)

    assert ("select", SELECTOR_JORNADA, None, VALOR_JORNADA_UNICA) in llamadas
    assert ("select", SELECTOR_GRADO, "2", None) in llamadas
    assert ("select", SELECTOR_GRUPO, VALOR_GRUPO, None) in llamadas
    assert ("select", SELECTOR_GRADO, "3", None) in llamadas
    assert ("guardar",) not in llamadas
    assert llamadas.count(("buscar",)) == 2


def test_matricular_por_grado_guarda_cuando_hay_registros(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    driver = Mock()
    control = Mock()
    llamadas = []

    class EsperaFalsa:
        def __init__(self, *args, **kwargs):
            pass

        def until(self, condicion):
            return control

    monkeypatch.setattr(modulo, "seleccionar_opcion", lambda *a, **k: None)
    monkeypatch.setattr(modulo, "valores_grado", lambda d: ["2"])
    monkeypatch.setattr(modulo, "buscar_matriculados", lambda d: None)
    monkeypatch.setattr(modulo, "cantidad_registros", lambda d: 4)
    monkeypatch.setattr(modulo, "WebDriverWait", EsperaFalsa)
    monkeypatch.setattr(
        modulo,
        "hacer_clic",
        lambda d, elemento: llamadas.append(("clic", elemento)),
    )
    monkeypatch.setattr(
        modulo,
        "guardar_matricula",
        lambda d: llamadas.append(("guardar",)),
    )

    modulo.matricular_por_grado(driver)

    assert llamadas == [("clic", control), ("guardar",)]


def test_obtener_casillas_ver_sede_por_href() -> None:
    driver = Mock()
    a1 = Mock()
    a1.is_displayed.return_value = True
    a1.is_enabled.return_value = True
    a2 = Mock()
    a2.is_displayed.return_value = False
    a2.is_enabled.return_value = True
    driver.find_elements.return_value = [a1, a2]

    assert modulo.obtener_casillas_ver_sede(driver) == [a1]


def test_recorrer_sedes_matricula_y_vuelve(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    driver = Mock()
    c1 = Mock()
    c2 = Mock()
    llamadas = []
    respuestas = [[c1, c2], [c1, c2], [c1, c2]]

    monkeypatch.setattr(
        modulo,
        "obtener_casillas_ver_sede",
        lambda d: respuestas.pop(0) if respuestas else [c1, c2],
    )
    monkeypatch.setattr(
        modulo,
        "hacer_clic",
        lambda d, elemento: llamadas.append(("clic", elemento)),
    )
    monkeypatch.setattr(
        modulo,
        "esperar_dom_estable",
        lambda d: llamadas.append(("estable",)),
    )
    monkeypatch.setattr(
        modulo,
        "matricular_por_grado",
        lambda d: llamadas.append(("grado",)),
    )
    monkeypatch.setattr(
        modulo,
        "volver_a_sedes",
        lambda d: llamadas.append(("volver",)),
    )

    modulo.recorrer_sedes(driver)

    assert llamadas == [
        ("clic", c1),
        ("estable",),
        ("grado",),
        ("volver",),
        ("clic", c2),
        ("estable",),
        ("grado",),
        ("volver",),
    ]


def test_recorrer_sedes_sin_casillas(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    driver = Mock()
    monkeypatch.setattr(modulo, "obtener_casillas_ver_sede", lambda d: [])

    modulo.recorrer_sedes(driver)

    assert "No se encontraron controles 'Ver sede'" in capsys.readouterr().out
