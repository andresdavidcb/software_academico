from pathlib import Path
from unittest.mock import Mock, patch

import pytest
from selenium.common.exceptions import InvalidSessionIdException

import consolidados_sges as modulo
from sincronizar_matriculas_sges import CredencialesSGES


def test_obtener_credenciales_sges_para_consolidado(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("SGES_URL", " https://sges.test/ ")
    monkeypatch.setenv("SGES_USUARIO_ADMIN", " admin ")
    monkeypatch.setenv("SGES_CONTRASENA", "secreta")

    assert modulo.obtener_credenciales_sges() == CredencialesSGES(
        url="https://sges.test/", usuario="admin", contrasena="secreta"
    )


def test_esperar_descarga_devuelve_archivo_completo_sin_espera_fija(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    (tmp_path / "Notas_antiguo.xlsx").write_text("previo", encoding="utf-8")

    def simular_descarga(_segundos: float) -> None:
        (tmp_path / "Notas_nuevo.xlsx").write_text("nuevo", encoding="utf-8")

    monkeypatch.setattr(modulo.time, "sleep", simular_descarga)

    ruta = modulo.esperar_descarga(
        tmp_path, archivos_previos={tmp_path / "Notas_antiguo.xlsx"}
    )
    assert ruta.name == "Notas_nuevo.xlsx"


def test_ejecutar_robot_reutiliza_iniciar_sesion_sges(tmp_path: Path) -> None:
    driver = Mock()
    credenciales = CredencialesSGES("https://sges.test/", "admin", "secreta")

    with (
        patch.object(modulo, "abrir_navegador", return_value=driver) as abrir,
        patch.object(modulo, "iniciar_sesion", return_value=True) as login,
        patch.object(modulo, "ir_a_pestana_academico") as pestana,
        patch.object(modulo, "descargar_columna_final", return_value=2) as descargas,
        patch.object(modulo, "esperar_descargas_finalizadas"),
    ):
        total = modulo.ejecutar_robot(str(tmp_path), credenciales)

    assert total == 2
    abrir.assert_called_once_with(str(tmp_path))
    login.assert_called_once_with(driver, credenciales)
    pestana.assert_called_once_with(driver)
    descargas.assert_called_once()
    assert descargas.call_args.args == (driver, str(tmp_path))
    assert descargas.call_args.kwargs["limpiar_antes"] is False
    assert callable(descargas.call_args.kwargs["reconectar"])
    driver.quit.assert_called_once()


def test_generador_consolidado_final_delega_en_robot() -> None:
    with patch.object(modulo, "ejecutar_robot", return_value=3) as robot:
        modulo.GeneradorConsolidadoFinal("consolidados/test").ejecutar(
            esperar_enter=False
        )

    robot.assert_called_once_with("consolidados/test", None, limpiar_antes=False)


def test_descargar_columna_final_cuenta_enlaces_visibles(tmp_path: Path) -> None:
    driver = Mock()
    enlace = Mock()
    enlace.is_displayed.return_value = True
    enlace.is_enabled.return_value = True
    driver.find_elements.return_value = [enlace]
    archivo = tmp_path / "Notas_grupo.xlsx"

    with (
        patch.object(modulo, "esperar_elemento"),
        patch.object(modulo, "esperar_descarga", return_value=archivo),
    ):
        total = modulo.descargar_columna_final(driver, tmp_path)

    assert total == 1
    assert "reporte=13" in driver.find_elements.call_args.args[1]


def test_omite_descarga_cuando_el_archivo_ya_existe(tmp_path: Path) -> None:
    (tmp_path / "Notas_grupo_1.xlsx").write_text("previo", encoding="utf-8")
    driver = Mock()
    enlace = Mock()
    enlace.is_displayed.return_value = True
    enlace.is_enabled.return_value = True
    driver.find_elements.return_value = [enlace]

    with (
        patch.object(modulo, "esperar_elemento"),
        patch.object(
            modulo, "_consultar_nombre_descarga", return_value="Notas_grupo_1.xlsx"
        ),
        patch.object(modulo, "esperar_descarga") as esperar,
    ):
        total = modulo.descargar_columna_final(driver, tmp_path)

    assert total == 0
    esperar.assert_not_called()
    driver.execute_script.assert_not_called()


def test_descarga_solo_los_archivos_faltantes(tmp_path: Path) -> None:
    (tmp_path / "Notas_1.xlsx").write_text("previo", encoding="utf-8")
    driver = Mock()
    enlaces = [Mock(), Mock()]
    for enlace in enlaces:
        enlace.is_displayed.return_value = True
        enlace.is_enabled.return_value = True
    driver.find_elements.return_value = enlaces
    nuevo = tmp_path / "Notas_2.xlsx"

    with (
        patch.object(modulo, "esperar_elemento"),
        patch.object(
            modulo,
            "_consultar_nombre_descarga",
            side_effect=["Notas_1.xlsx", "Notas_2.xlsx"],
        ),
        patch.object(modulo, "esperar_descarga", return_value=nuevo) as esperar,
    ):
        total = modulo.descargar_columna_final(driver, tmp_path)

    assert total == 1
    esperar.assert_called_once()
    clics = [
        llamada.args[1]
        for llamada in driver.execute_script.call_args_list
        if "click" in llamada.args[0]
    ]
    assert clics == [enlaces[1]]


def test_limpiar_antes_borra_todo_y_descarga_nuevamente(tmp_path: Path) -> None:
    (tmp_path / "Notas_1.xlsx").write_text("previo", encoding="utf-8")
    (tmp_path / "subcarpeta").mkdir()
    (tmp_path / "subcarpeta" / "otro.csv").write_text("x", encoding="utf-8")
    driver = Mock()
    enlace = Mock()
    enlace.is_displayed.return_value = True
    enlace.is_enabled.return_value = True
    driver.find_elements.return_value = [enlace]
    nuevo = tmp_path / "Notas_1.xlsx"

    with (
        patch.object(modulo, "esperar_elemento"),
        patch.object(
            modulo, "_consultar_nombre_descarga", return_value="Notas_1.xlsx"
        ),
        patch.object(modulo, "esperar_descarga", return_value=nuevo) as esperar,
    ):
        total = modulo.descargar_columna_final(driver, tmp_path, limpiar_antes=True)

    assert total == 1
    assert not (tmp_path / "subcarpeta").exists()
    assert not (tmp_path / "Notas_1.xlsx").exists()  # el mock no la recrea
    esperar.assert_called_once()


def test_reconecta_y_continua_tras_caida_de_sesion(tmp_path: Path) -> None:
    driver_caido = Mock()
    driver_nuevo = Mock()
    enlace = Mock()
    enlace.is_displayed.return_value = True
    enlace.is_enabled.return_value = True
    driver_caido.find_elements.return_value = [enlace]
    driver_nuevo.find_elements.return_value = [enlace]
    archivo = tmp_path / "Notas_nuevo.xlsx"

    with (
        patch.object(modulo, "esperar_elemento"),
        patch.object(modulo, "_consultar_nombre_descarga", return_value=None),
        patch.object(
            modulo,
            "esperar_descarga",
            side_effect=[InvalidSessionIdException("sesión caída"), archivo],
        ),
    ):
        total = modulo.descargar_columna_final(
            driver_caido,
            tmp_path,
            reconectar=Mock(return_value=driver_nuevo),
        )

    assert total == 1


def test_consultar_nombre_descarga_lee_content_disposition() -> None:
    driver = Mock()
    driver.current_url = "https://sges.test/index.php?opcion=4"
    driver.get_cookies.return_value = [{"name": "PHPSESSID", "value": "abc"}]
    enlace = Mock()
    enlace.get_attribute.return_value = "index.php?reporte=13&id=7"
    respuesta = Mock()
    respuesta.headers = {
        "Content-Disposition": 'attachment; filename="Consolidado_2026.xlsx"'
    }
    respuesta.__enter__ = Mock(return_value=respuesta)
    respuesta.__exit__ = Mock(return_value=False)

    with patch.object(modulo, "urlopen", return_value=respuesta) as urlopen:
        nombre = modulo._consultar_nombre_descarga(driver, enlace)

    assert nombre == "Consolidado_2026.xlsx"
    peticion = urlopen.call_args.args[0]
    assert peticion.get_method() == "HEAD"
    assert peticion.get_header("Cookie") == "PHPSESSID=abc"
