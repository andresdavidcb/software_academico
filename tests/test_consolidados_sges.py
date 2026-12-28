from pathlib import Path
from unittest.mock import Mock, patch

import pytest
from openpyxl import Workbook, load_workbook
from selenium.common.exceptions import InvalidSessionIdException

import consolidados_sges as modulo
from sincronizar_matriculas_sges import CredencialesSGES


def test_obtener_credenciales_sges_para_consolidado(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Las credenciales SGES se leen de la configuración local (BD), no del .env.
    from simat.configuracion import CredencialesPortal

    monkeypatch.setattr(
        "simat.configuracion.obtener_credenciales_portal",
        lambda portal: CredencialesPortal(
            portal=portal,
            url=" https://sges.test/ ",
            usuario=" admin ",
            contrasena="secreta",
        ),
    )

    assert modulo.obtener_credenciales_sges() == CredencialesSGES(
        url="https://sges.test/", usuario="admin", contrasena="secreta"
    )


def test_obtener_credenciales_sges_faltantes_muestra_configuracion(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from simat.configuracion import CredencialesPortal

    monkeypatch.setattr(
        "simat.configuracion.obtener_credenciales_portal",
        lambda portal: CredencialesPortal(portal=portal, url="", usuario="", contrasena=""),
    )

    with pytest.raises(ValueError, match="Configuraci"):
        modulo.obtener_credenciales_sges()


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
        patch.object(modulo, "generar_estudiantes_consolidado") as generar,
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
    generar.assert_called_once_with(str(tmp_path))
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


def _crear_planilla(
    ruta: Path, grupo: str, estudiantes: list[tuple[object, str, str]]
) -> None:
    """Crea una planilla con la estructura de los reportes de SGES."""
    libro = Workbook()
    hoja = libro.active
    hoja.title = grupo
    hoja.append(("INSTITUCIÓN EDUCATIVA DIVINO NIÑO",))
    hoja.append(("PERIODO:", "FINAL"))
    hoja.append(("GRUPO:", grupo))
    hoja.append(("SEDE:", "Sede de prueba"))
    hoja.append(("AÑO LECTIVO:", 2026))
    hoja.append((f"PLANILLA CONDENSADA DE NOTAS GRUPO {grupo}",))
    hoja.append(())
    encabezado = ["Identificación", "Estudiante", "Sexo"] + ["Materia"] * 12 + [
        "Situación Académica"
    ]
    hoja.append(tuple(encabezado))
    for identificacion, nombre, situacion in estudiantes:
        fila = [identificacion, nombre, "F"] + [4.0] * 12 + [situacion]
        hoja.append(tuple(fila))
    hoja.append(())
    hoja.append(("PLANILLA CONDENSADA DE INASISTENCIAS",))
    hoja.append(("Identificación", "Estudiante"))
    hoja.append((1234567890, "IGNORADO DE INASISTENCIAS"))
    libro.save(ruta)


def test_generar_estudiantes_consolidado_desde_planillas(tmp_path: Path) -> None:
    _crear_planilla(
        tmp_path / "Notas_grupo_0-ALM.xlsx",
        "0-ALM",
        [(1068826206.0, "DIAZ NEGRETE LUIS ÁNGEL", "Promovido")],
    )
    _crear_planilla(
        tmp_path / "Notas_grupo_3-R3.xlsx",
        "3-R3",
        [
            ("No se obtuvieron resultados", "AVILA BAQUERO ANA TIVIDAD", "Retirado"),
            (1013365409, "SOTELO CASTELLANO PAULINA", "Trasladado"),
        ],
    )
    _crear_planilla(
        tmp_path / "Notas_grupo_10-DIV.xlsx",
        "10-DIV",
        [(1138081143, "ALVAREZ GUTIERREZ YARLEIDIS PATRICIA", "Reprobado")],
    )

    salida = modulo.generar_estudiantes_consolidado(tmp_path)

    assert salida.name == "Estudiantes_Consolidado_Final.xlsx"
    libro = load_workbook(salida, read_only=True, data_only=True)
    assert libro.sheetnames == ["Estudiantes"]
    filas = list(libro.active.iter_rows(values_only=True))
    libro.close()

    assert filas[0] == modulo.ENCABEZADO_CONSOLIDADO
    # Orden alfabético de los nombres de planilla, igual al consolidado original.
    assert filas[1:] == [
        ("1068826206", "DIAZ NEGRETE LUIS ÁNGEL", "preescolar", "0", "0-ALM", "ALM", "Promovido"),
        ("1138081143", "ALVAREZ GUTIERREZ YARLEIDIS PATRICIA", "media", "10", "10-DIV", "DIV", "Reprobado"),
        ("No se obtuvieron resultados", "AVILA BAQUERO ANA TIVIDAD", "primaria", "3", "3-R3", "R3", "Retirado"),
        ("1013365409", "SOTELO CASTELLANO PAULINA", "primaria", "3", "3-R3", "R3", "Trasladado"),
    ]


def test_generar_estudiantes_consolidado_sin_planillas_falla(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        modulo.generar_estudiantes_consolidado(tmp_path)


def test_nivel_por_grado() -> None:
    assert modulo._nivel_por_grado("0") == "preescolar"
    assert modulo._nivel_por_grado("PRE") == "preescolar"
    assert modulo._nivel_por_grado("JDN") == "preescolar"
    assert modulo._nivel_por_grado("5") == "primaria"
    assert modulo._nivel_por_grado("9") == "secundaria"
    assert modulo._nivel_por_grado("11") == "media"
