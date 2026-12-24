from pathlib import Path
from unittest.mock import Mock, patch

import pytest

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
    descargas.assert_called_once_with(driver, str(tmp_path))
    driver.quit.assert_called_once()


def test_generador_consolidado_final_delega_en_robot() -> None:
    with patch.object(modulo, "ejecutar_robot", return_value=3) as robot:
        modulo.GeneradorConsolidadoFinal("consolidados/test").ejecutar(
            esperar_enter=False
        )

    robot.assert_called_once_with("consolidados/test", None)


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
