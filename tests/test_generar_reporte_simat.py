import datetime as dt
from unittest.mock import Mock

import generar_reporte_simat as modulo


def test_order_elements_criteria_incrementa_anio_en_diciembre(
    monkeypatch,
) -> None:
    driver = Mock()
    anno_field = Mock()
    clics = []

    def fake_esperar(d, locator, *, clickable=False, timeout=modulo.TIEMPO_ESPERA_ELEMENTO):
        assert d is driver
        assert locator == (modulo.By.NAME, "annoField")
        assert clickable is True
        return anno_field

    monkeypatch.setattr(modulo, "clic_elemento", lambda d, locator: clics.append(locator))
    monkeypatch.setattr(modulo, "esperar_elemento", fake_esperar)
    monkeypatch.setattr(
        modulo.dt,
        "datetime",
        Mock(now=Mock(return_value=Mock(year=2026, month=12))),
    )

    modulo.order_elements_criteria(driver)

    # 14 opciones + 14 botones de carga + 2 guardados = 30 clics
    assert len(clics) == 30
    assert clics[0] == (
        modulo.By.CSS_SELECTOR,
        ".available-cell select option[value='1']",
    )
    assert clics[-1] == (modulo.By.NAME, "Guardar")
    anno_field.clear.assert_called_once()
    anno_field.send_keys.assert_called_once_with("2027")


def test_almacenar_consulta_nombra_con_fecha_actual(
    monkeypatch,
) -> None:
    driver = Mock()
    campo_nombre = Mock()
    clics = []

    def fake_esperar(d, locator, *, clickable=False, timeout=modulo.TIEMPO_ESPERA_ELEMENTO):
        assert locator == (modulo.By.NAME, "$TextField$1")
        assert clickable is True
        return campo_nombre

    monkeypatch.setattr(modulo, "clic_elemento", lambda d, locator: clics.append(locator))
    monkeypatch.setattr(modulo, "esperar_elemento", fake_esperar)
    monkeypatch.setattr(modulo, "save_click", lambda d: clics.append(("save",)))
    class FechaFija(dt.datetime):
        @classmethod
        def now(cls, tz=None):
            return cls(2026, 12, 15, 14, 5, 9)

    monkeypatch.setattr(modulo.dt, "datetime", FechaFija)

    modulo.almacenar_consulta(driver)

    assert clics == [modulo.SELECTOR_ALMACENAR_CONSULTA, ("save",)]
    campo_nombre.clear.assert_called_once()
    campo_nombre.send_keys.assert_called_once_with(
        "reporte_matriculas_2026-12-15_14-05-09"
    )


def test_hacer_clic_generar_usa_selector_indicado(monkeypatch) -> None:
    driver = Mock()
    clics = []
    monkeypatch.setattr(modulo, "clic_elemento", lambda d, locator: clics.append((d, locator)))

    modulo.hacer_clic_generar(driver)

    assert clics == [(driver, modulo.SELECTOR_BOTON_GENERAR)]


def test_generar_reportes_ejecuta_flujo_completo(monkeypatch) -> None:
    driver = Mock()
    llamadas = []

    monkeypatch.setattr(modulo, "get_report_links", lambda d: llamadas.append("links"))
    monkeypatch.setattr(modulo, "custom_search", lambda d: llamadas.append("search"))
    monkeypatch.setattr(modulo, "order_elements_criteria", lambda d: llamadas.append("order"))
    monkeypatch.setattr(modulo, "almacenar_consulta", lambda d: llamadas.append("consulta"))
    monkeypatch.setattr(modulo, "hacer_clic_generar", lambda d: llamadas.append("generar"))
    monkeypatch.setattr(
        modulo, "abrir_procesos_por_lotes", lambda d: llamadas.append("lotes")
    )
    monkeypatch.setattr(
        modulo,
        "rellenar_anio_procesos_por_lotes",
        lambda d: llamadas.append("anio_lotes"),
    )
    monkeypatch.setattr(
        modulo,
        "buscar_procesos_por_lotes",
        lambda d: llamadas.append("buscar_lotes"),
    )
    monkeypatch.setattr(
        modulo,
        "obtener_primer_resultado_procesos",
        lambda d: llamadas.append("primer_resultado") or "Resultado",
    )
    monkeypatch.setattr(
        modulo,
        "descargar_y_descomprimir_resultado",
        lambda d, texto: llamadas.append(("descargar", texto)),
    )

    modulo.generar_reportes(driver)

    assert llamadas == [
        "links",
        "search",
        "order",
        "consulta",
        "generar",
        "lotes",
        "anio_lotes",
        "buscar_lotes",
        "primer_resultado",
        ("descargar", "Resultado"),
    ]


def test_buscar_procesos_por_lotes_usa_xpath_indicado(monkeypatch) -> None:
    driver = Mock()
    clics = []
    monkeypatch.setattr(modulo, "clic_elemento", lambda d, locator: clics.append(locator))

    modulo.buscar_procesos_por_lotes(driver)

    assert clics == [modulo.SELECTOR_BUSCAR_PROCESOS_LOTES]


def test_obtener_primer_resultado_procesos_muestra_texto(
    monkeypatch, capsys
) -> None:
    driver = Mock()
    enlace = Mock()
    enlace.text = "reporte_matriculas_2026-12-15_14-05-09.xlsx"
    enlace.get_attribute.return_value = enlace.text

    monkeypatch.setattr(
        modulo,
        "esperar_elemento",
        lambda d, locator, clickable=False, timeout=modulo.TIEMPO_ESPERA_ELEMENTO: enlace,
    )

    texto = modulo.obtener_primer_resultado_procesos(driver)

    assert texto == "reporte_matriculas_2026-12-15_14-05-09.xlsx"
    capturado = capsys.readouterr().out
    assert "Primer resultado en Procesos por lotes: reporte_matriculas_2026-12-15_14-05-09.xlsx" in capturado


def test_rellenar_anio_procesos_por_lotes_usa_xpath_y_current_year(
    monkeypatch,
) -> None:
    driver = Mock()
    campo = Mock()
    sleeps = []

    def fake_esperar(d, locator, *, clickable=False, timeout=modulo.TIEMPO_ESPERA_ELEMENTO):
        assert d is driver
        assert locator == modulo.SELECTOR_ANIO_PROCESOS_LOTES
        assert clickable is True
        return campo

    monkeypatch.setattr(modulo, "esperar_elemento", fake_esperar)
    monkeypatch.setattr(modulo, "obtener_anio_consulta", lambda: 2027)
    monkeypatch.setattr(modulo.time, "sleep", lambda s: sleeps.append(s))

    modulo.rellenar_anio_procesos_por_lotes(driver)

    assert sleeps == [30]
    driver.refresh.assert_called_once()
    assert campo.clear.call_count == 2
    assert campo.send_keys.call_count == 2
    campo.send_keys.assert_called_with("2027")


def test_abrir_procesos_por_lotes_usa_selectores_indicados(monkeypatch) -> None:
    driver = Mock()
    clics = []
    monkeypatch.setattr(modulo, "clic_elemento", lambda d, locator: clics.append(locator))

    modulo.abrir_procesos_por_lotes(driver)

    assert clics == [
        modulo.SELECTOR_MENU_ADMIN,
        modulo.SELECTOR_SUBMENU_PROCESOS_LOTES,
    ]


def test_clic_elemento_reintenta_si_el_elemento_queda_obsoleto(monkeypatch) -> None:
    driver = Mock()
    elemento_viejo = Mock()
    elemento_viejo.click.side_effect = modulo.StaleElementReferenceException("stale")
    elemento_nuevo = Mock()
    esperas = iter([elemento_viejo, elemento_nuevo])

    monkeypatch.setattr(
        modulo,
        "esperar_elemento",
        lambda d, locator, clickable=False, timeout=15: next(esperas),
    )

    modulo.clic_elemento(driver, ("id", "x"))

    elemento_nuevo.click.assert_called_once()


def test_esperar_elemento_usa_espera_inteligente(monkeypatch) -> None:
    driver = Mock()
    capturado = {}

    class FakeWait:
        def __init__(self, d, timeout, poll_frequency, ignored_exceptions=None):
            capturado["driver"] = d
            capturado["timeout"] = timeout
            capturado["poll_frequency"] = poll_frequency
            capturado["ignored_exceptions"] = ignored_exceptions

        def until(self, condicion):
            capturado["condicion"] = condicion
            return "elemento"

    monkeypatch.setattr(modulo, "WebDriverWait", FakeWait)
    monkeypatch.setattr(
        modulo.EC,
        "element_to_be_clickable",
        lambda locator: ("clickable", locator),
    )

    resultado = modulo.esperar_elemento(
        driver, ("id", "x"), clickable=True
    )

    assert resultado == "elemento"
    assert capturado == {
        "driver": driver,
        "timeout": 15,
        "poll_frequency": 1,
        "ignored_exceptions": (modulo.StaleElementReferenceException,),
        "condicion": ("clickable", ("id", "x")),
    }


def test_descargar_y_descomprimir_resultado_si_es_resultado(
    monkeypatch, tmp_path
) -> None:
    driver = Mock()
    enlace = Mock()
    creado = {}

    def fake_esperar_descarga(carpeta, archivos_previos=None):
        creado["carpeta"] = carpeta
        creado["previos"] = archivos_previos
        return tmp_path / "reporte.zip"

    def fake_procesar(ruta_zip, carpeta):
        creado["zip"] = ruta_zip
        creado["destino"] = carpeta
        return tmp_path / "reporte.csv"

    monkeypatch.setattr(
        modulo,
        "esperar_elemento",
        lambda d, locator, clickable=False, timeout=modulo.TIEMPO_ESPERA_ELEMENTO: enlace,
    )
    monkeypatch.setattr(modulo, "esperar_descarga", fake_esperar_descarga)
    monkeypatch.setattr(modulo, "procesar_zip_reporte", fake_procesar)

    resultado = modulo.descargar_y_descomprimir_resultado(
        driver, "Resultado", directorio=tmp_path
    )

    enlace.click.assert_called_once()
    assert resultado == tmp_path / "reporte.csv"
    assert creado["carpeta"] == tmp_path
    assert creado["zip"] == tmp_path / "reporte.zip"
    assert creado["destino"] == tmp_path


def test_descargar_y_descomprimir_resultado_ignora_otro_texto(
    monkeypatch, tmp_path
) -> None:
    driver = Mock()
    monkeypatch.setattr(
        modulo,
        "esperar_elemento",
        lambda *a, **k: (_ for _ in ()).throw(AssertionError("no debe esperar")),
    )

    resultado = modulo.descargar_y_descomprimir_resultado(
        driver, "En proceso", directorio=tmp_path
    )

    assert resultado is None


def test_procesar_zip_reporte_convierte_txt_a_csv_xlsx_y_limpia(
    tmp_path, monkeypatch
) -> None:
    zip_path = tmp_path / "archivo.zip"
    contenido = (
        "Nombre,Grupo,Edad,c4,c5,c6,c7,c8,c9,c10,c11,c12,c13,c14,c15,c16\n"
        "Ana,2A,10,4,5,6,7,8,9,10,11,12,13,14,15,16\n"
        "Luis,1A,11,4,5,6,7,8,9,10,11,12,13,14,15,16\n"
    )
    with modulo.zipfile.ZipFile(zip_path, "w") as zf:
        zf.writestr("proc9448955.txt", contenido)

    class FechaFija(dt.datetime):
        @classmethod
        def now(cls, tz=None):
            return cls(2026, 12, 15, 14, 5, 9)

    monkeypatch.setattr(modulo.dt, "datetime", FechaFija)

    resultado = modulo.procesar_zip_reporte(zip_path, tmp_path)

    csv_path = tmp_path / "proc9448955.csv"
    xlsx_path = tmp_path / "matricula_inicial_2026-12-15_14-05-09.xlsx"
    assert resultado == xlsx_path
    assert csv_path.exists()
    assert xlsx_path.exists()
    assert not zip_path.exists()
    assert not (tmp_path / "proc9448955.txt").exists()

    from openpyxl import load_workbook

    wb = load_workbook(xlsx_path)
    ws = wb.active
    assert ws.max_column == 14
    assert [ws.cell(1, c).value for c in range(1, 15)] == [
        "Nombre", "Grupo", "Edad", "c4", "c5", "c6", "c7",
        "c8", "c9", "c10", "c11", "c12", "c13", "c14",
    ]
    # Ordenado por Grupo (columna B) ascendente.
    assert [ws.cell(2, c).value for c in range(1, 4)] == ["Luis", "1A", "11"]
    assert [ws.cell(3, c).value for c in range(1, 4)] == ["Ana", "2A", "10"]
    assert len(ws.tables) == 1
    tabla = next(iter(ws.tables.values()))
    assert tabla.ref == "A1:N3"
    assert ws.auto_filter.ref == "A1:N3"

