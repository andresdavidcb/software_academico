from unittest.mock import Mock

import pytest

import reportar_reprobados as modulo


def test_navegar_a_reprobados_usa_la_institucion_comun(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    driver = Mock()
    driver.current_url = "https://simat.test/reprobados"
    driver.title = "Reprobados"
    enlace = object()
    llamadas = []

    monkeypatch.setattr(
        modulo, "abrir_menu_matricula", lambda d: llamadas.append("menu")
    )
    monkeypatch.setattr(
        modulo,
        "esperar_enlace_por_texto",
        lambda d, texto, excluir=(): enlace,
    )
    monkeypatch.setattr(
        modulo, "hacer_clic", lambda d, elemento: llamadas.append(elemento)
    )
    monkeypatch.setattr(
        modulo,
        "seleccionar_institucion",
        lambda d: llamadas.append("institucion"),
    )

    modulo.navegar_a_reportar_reprobados(driver)

    assert llamadas == ["menu", enlace, "institucion"]
