import csv
import datetime as dt
import sys
import time
import zipfile
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Font
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.table import Table, TableStyleInfo

from selenium.common.exceptions import StaleElementReferenceException
from selenium.webdriver.common.by import By
from selenium.webdriver.remote.webdriver import WebDriver
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import WebDriverWait

from simat.proceso import ProcesoSimat
from simat.texto import normalizar

# Espera inteligente: responde apenas aparece el elemento, pero tolera
# cargas lentas reintentando cada segundo hasta 15 segundos.
TIEMPO_ESPERA_ELEMENTO = 15
INTERVALO_BUSQUEDA = 1
TIEMPO_ESPERA_DESCARGA = 120

DIRECTORIO_REPORTES = Path("reportes")

SELECTOR_ALMACENAR_CONSULTA = (
    By.CSS_SELECTOR,
    'input[type="submit"][name="$Submit$5"]',
)
SELECTOR_BOTON_GENERAR = (
    By.XPATH,
    '//*[@id="mainDiv"]/table/tbody/tr[2]/td/form/table[3]'
    '/tbody/tr/td/table/tbody/tr[2]/td/span/table'
    '/tbody/tr[2]/td[3]/a[1]/img',
)
SELECTOR_MENU_ADMIN = (By.ID, "menu$MenuDropDown$0")
SELECTOR_SUBMENU_PROCESOS_LOTES = (
    By.CSS_SELECTOR,
    r"#menu\$MenuItem\$38 > td:nth-child(4) > a",
)
SELECTOR_ANIO_PROCESOS_LOTES = (
    By.XPATH,
    '//*[@id="mainDiv"]/table/tbody/tr[2]/td/form/table[2]'
    '/tbody/tr[1]/td[3]/div/input',
)
SELECTOR_BUSCAR_PROCESOS_LOTES = (
    By.XPATH,
    '//*[@id="mainDiv"]/table/tbody/tr[2]/td/form/table[1]'
    '/tbody/tr/td/div/table/tbody/tr/td/div/input[3]',
)
SELECTOR_PRIMER_RESULTADO_PROCESOS = (
    By.XPATH,
    "(//td[contains(@class,'errorFileNameColumnValue')]//a)[1]",
)


def obtener_anio_consulta() -> int:
    """Calcula el a?o de consulta (diciembre incrementa al siguiente a?o)."""
    now = dt.datetime.now()
    return now.year + (1 if now.month == 12 else 0)


def esperar_elemento(
    driver: WebDriver,
    locator: tuple[str, str],
    *,
    clickable: bool = False,
    timeout: int = TIEMPO_ESPERA_ELEMENTO,
):
    """Espera un elemento del DOM; reintenta cada segundo hasta el máximo."""
    condicion = (
        EC.element_to_be_clickable(locator)
        if clickable
        else EC.presence_of_element_located(locator)
    )
    return WebDriverWait(
        driver,
        timeout,
        poll_frequency=INTERVALO_BUSQUEDA,
        ignored_exceptions=(StaleElementReferenceException,),
    ).until(condicion)


def clic_elemento(
    driver: WebDriver,
    locator: tuple[str, str],
    *,
    timeout: int = TIEMPO_ESPERA_ELEMENTO,
) -> None:
    """Espera a que el elemento sea clicable y hace clic.

    Reintenta ante referencias obsoletas (stale), comunes cuando SIMAT
    redibuja el men?/DOM tras una carga.
    """
    fin = dt.datetime.now().timestamp() + timeout
    ultimo_error = None
    while dt.datetime.now().timestamp() < fin:
        restante = max(1, int(fin - dt.datetime.now().timestamp()))
        try:
            esperar_elemento(
                driver, locator, clickable=True, timeout=restante
            ).click()
            return
        except StaleElementReferenceException as error:
            ultimo_error = error
    if ultimo_error is not None:
        raise ultimo_error
    esperar_elemento(driver, locator, clickable=True, timeout=timeout).click()


def save_click(driver: WebDriver) -> None:
    clic_elemento(driver, (By.NAME, "Guardar"))


def get_report_links(driver: WebDriver) -> None:
    clic_elemento(driver, (By.ID, "menu$MenuDropDown$7"))
    clic_elemento(driver, (By.ID, "menu$MenuItem$121"))


def custom_search(driver: WebDriver) -> None:
    clic_elemento(driver, (By.NAME, "$Checkbox"))

    for index in range(0, 53):
        clic_elemento(driver, (By.NAME, f"$Checkbox${index}"))

    save_click(driver)


def order_elements_criteria(driver: WebDriver) -> None:
    """Personal information"""
    """Social economic information"""
    """Academic"""

    # elements = driver.find_element(By.CLASS_NAME, "available-cell")
    # print(elements.text)

    list_values = [1, 6, 18, 3, 27, 39, 5, 16, 4, 31, 30, 33, 29, 52]
    for value in list_values:
        clic_elemento(
            driver,
            (By.CSS_SELECTOR, f".available-cell select option[value='{value}']"),
        )

        clic_elemento(driver, (By.NAME, "camposList$selectImage"))

    save_click(driver)

    year_field = esperar_elemento(driver, (By.NAME, "annoField"), clickable=True)
    current_year = obtener_anio_consulta()
    # current_year = "2023"
    year_field.clear()
    year_field.send_keys(str(current_year))
    save_click(driver)


def store_query(driver: WebDriver) -> None:
    """Guarda la consulta con un nombre único."""
    almacenar_consulta(driver)


def almacenar_consulta(driver: WebDriver) -> None:
    """Almacena la consulta con nombre basado en la fecha actual."""
    clic_elemento(driver, SELECTOR_ALMACENAR_CONSULTA)

    fecha_actual = dt.datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
    nombre_consulta = f"reporte_matriculas_{fecha_actual}"
    field_query_name = esperar_elemento(
        driver, (By.NAME, "$TextField$1"), clickable=True
    )
    field_query_name.clear()
    field_query_name.send_keys(nombre_consulta)

    save_click(driver)


def hacer_clic_generar(driver: WebDriver) -> None:
    """Hace clic en el botón 'Generar' del formulario."""
    clic_elemento(driver, SELECTOR_BOTON_GENERAR)


def abrir_procesos_por_lotes(driver: WebDriver) -> None:
    """Abre Administración > Procesos por lotes."""
    clic_elemento(driver, SELECTOR_MENU_ADMIN)
    clic_elemento(driver, SELECTOR_SUBMENU_PROCESOS_LOTES)


def rellenar_anio_procesos_por_lotes(driver: WebDriver) -> None:
    """Rellena el año en Procesos por lotes con el año de consulta."""
    campo = esperar_elemento(
        driver, SELECTOR_ANIO_PROCESOS_LOTES, clickable=True
    )
    current_year = obtener_anio_consulta()
    campo.clear()
    campo.send_keys(str(current_year))
    # Espera a que el proceso termine de registrarse y recarga la vista.
    time.sleep(30)
    driver.refresh()
    campo = esperar_elemento(
        driver, SELECTOR_ANIO_PROCESOS_LOTES, clickable=True
    )
    campo.clear()
    campo.send_keys(str(current_year))


def buscar_procesos_por_lotes(driver: WebDriver) -> None:
    """Hace clic en Buscar en Procesos por lotes."""
    clic_elemento(driver, SELECTOR_BUSCAR_PROCESOS_LOTES)


def obtener_primer_resultado_procesos(driver: WebDriver) -> str:
    """Obtiene y muestra el texto del primer resultado en Procesos por lotes."""
    enlace = esperar_elemento(driver, SELECTOR_PRIMER_RESULTADO_PROCESOS)
    texto = (enlace.text or enlace.get_attribute("textContent") or "").strip()
    print(f"Primer resultado en Procesos por lotes: {texto}")
    return texto


def esperar_descarga(
    directorio: str | Path,
    *,
    timeout: int = TIEMPO_ESPERA_DESCARGA,
    archivos_previos: set[Path] | None = None,
) -> Path:
    """Espera a que termine una descarga .zip en el directorio indicado."""
    carpeta = Path(directorio)
    carpeta.mkdir(parents=True, exist_ok=True)
    previos = archivos_previos or set()
    limite = time.time() + timeout

    while time.time() < limite:
        temporales = list(carpeta.glob("*.crdownload")) + list(
            carpeta.glob("*.tmp")
        )
        candidatos = [
            ruta
            for ruta in carpeta.glob("*.zip")
            if ruta not in previos and ruta.is_file()
        ]
        if candidatos and not temporales:
            ultimo = max(candidatos, key=lambda ruta: ruta.stat().st_mtime)
            return ultimo
        time.sleep(1)

    raise TimeoutError(
        f"No se detectó una descarga .zip completa en {carpeta} "
        f"tras {timeout} segundos."
    )


def descomprimir_zip(
    ruta_zip: str | Path,
    directorio_destino: str | Path | None = None,
) -> Path:
    """Descomprime un archivo .zip y devuelve la carpeta de salida."""
    archivo = Path(ruta_zip)
    destino = Path(directorio_destino) if directorio_destino else archivo.parent
    destino.mkdir(parents=True, exist_ok=True)

    with zipfile.ZipFile(archivo) as zip_ref:
        zip_ref.extractall(destino)

    print(f"Archivo descomprimido en: {destino}")
    return destino


def convertir_txt_a_csv(ruta_txt: str | Path) -> Path:
    """Cambia la extensión de un archivo .txt a .csv."""
    ruta = Path(ruta_txt)
    ruta_csv = ruta.with_suffix(".csv")
    ruta.replace(ruta_csv)
    print(f"Archivo convertido a CSV: {ruta_csv}")
    return ruta_csv


def _indice_columna(encabezados: list[str], nombre: str) -> int | None:
    objetivo = normalizar(nombre)
    for indice, encabezado in enumerate(encabezados, start=1):
        if normalizar(str(encabezado)) == objetivo:
            return indice
    return None


def csv_a_excel_columnas_a_n(
    ruta_csv: str | Path,
    ruta_excel: str | Path | None = None,
    *,
    max_columna: int = 14,
) -> Path:
    """Crea un .xlsx desde el CSV conservando solo columnas A-N."""
    csv_path = Path(ruta_csv)
    excel_path = Path(ruta_excel) if ruta_excel else csv_path.with_suffix(".xlsx")

    workbook = Workbook()
    hoja = workbook.active
    hoja.title = "Reporte"

    contenido = None
    for encoding in ("utf-8-sig", "utf-8", "latin-1", "cp1252"):
        try:
            contenido = csv_path.read_text(encoding=encoding)
            break
        except UnicodeDecodeError:
            continue
    if contenido is None:
        contenido = csv_path.read_text(encoding="latin-1", errors="replace")

    muestra = contenido[:4096]
    delimitador = None
    try:
        dialecto = csv.Sniffer().sniff(muestra, delimiters=",;\t|")
        delimitador = dialecto.delimiter
    except csv.Error:
        primera = muestra.splitlines()[0] if muestra.splitlines() else muestra
        candidatos = [";", ",", "\t", "|"]
        delimitador = max(candidatos, key=lambda d: primera.count(d))
        if primera.count(delimitador) == 0:
            delimitador = ","
    lector = csv.reader(contenido.splitlines(), delimiter=delimitador)
    for fila in lector:
        recortada = fila[:max_columna]
        hoja.append(recortada)

    max_fila = hoja.max_row
    max_col = hoja.max_column
    if max_fila >= 1 and max_col >= 1:
        encabezados = [celda.value for celda in hoja[1]]
        columna_grupo = _indice_columna(encabezados, "grupo")
        if columna_grupo is not None and max_fila > 2:
            filas = list(hoja.iter_rows(min_row=2, max_row=max_fila, values_only=True))
            filas_ordenadas = sorted(
                filas,
                key=lambda fila: (
                    str(fila[columna_grupo - 1]).strip().lower()
                    if len(fila) >= columna_grupo and fila[columna_grupo - 1] is not None
                    else ""
                ),
            )
            for i, fila in enumerate(filas_ordenadas, start=2):
                for j, valor in enumerate(fila, start=1):
                    hoja.cell(row=i, column=j, value=valor)

        ultima_columna = get_column_letter(max_col)
        referencia = f"A1:{ultima_columna}{max_fila}"
        tabla = Table(displayName="ReporteSIMAT", ref=referencia)
        tabla.tableStyleInfo = TableStyleInfo(
            name="TableStyleMedium2",
            showFirstColumn=False,
            showLastColumn=False,
            showRowStripes=True,
            showColumnStripes=False,
        )
        hoja.add_table(tabla)
        hoja.auto_filter.ref = referencia

        for celda in hoja[1]:
            celda.font = Font(bold=True)
        hoja.freeze_panes = "A2"

    workbook.save(excel_path)
    print(f"Archivo Excel creado: {excel_path}")
    return excel_path


def procesar_zip_reporte(
    ruta_zip: str | Path,
    directorio_destino: str | Path | None = None,
) -> Path:
    """Descomprime el reporte, genera CSV/XLSX (A-N) y elimina temporales."""
    archivo = Path(ruta_zip)
    destino = Path(directorio_destino) if directorio_destino else archivo.parent
    destino.mkdir(parents=True, exist_ok=True)

    with zipfile.ZipFile(archivo) as zip_ref:
        nombres = [Path(nombre).name for nombre in zip_ref.namelist() if nombre]
        zip_ref.extractall(destino)

    ruta_csv: Path | None = None
    for nombre in nombres:
        extraido = destino / nombre
        if extraido.is_file() and extraido.suffix.lower() == ".txt":
            ruta_csv = convertir_txt_a_csv(extraido)
            break

    if ruta_csv is None:
        txts = sorted(destino.glob("*.txt"))
        if txts:
            ruta_csv = convertir_txt_a_csv(txts[0])

    # Limpieza solicitada: borrar zip y txt.
    if archivo.exists():
        archivo.unlink()
        print(f"Archivo ZIP eliminado: {archivo}")
    for txt in destino.glob("*.txt"):
        txt.unlink(missing_ok=True)

    if ruta_csv is None:
        raise FileNotFoundError(
            f"No se encontró un archivo .txt al descomprimir {archivo}"
        )

    fecha_actual = dt.datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
    ruta_excel = destino / f"matricula_inicial_{fecha_actual}.xlsx"
    ruta_excel = csv_a_excel_columnas_a_n(ruta_csv, ruta_excel)
    return ruta_excel


def descargar_y_descomprimir_resultado(
    driver: WebDriver,
    texto_resultado: str,
    directorio: str | Path = DIRECTORIO_REPORTES,
) -> Path | None:
    """Descarga y descomprime el resultado si el enlace indica 'Resultado'."""
    if normalizar(texto_resultado) != "resultado":
        print(
            "El primer resultado no es 'Resultado'; no se descarga el archivo."
        )
        return None

    carpeta = Path(directorio)
    carpeta.mkdir(parents=True, exist_ok=True)
    archivos_previos = {ruta for ruta in carpeta.glob("*.zip") if ruta.is_file()}

    enlace = esperar_elemento(driver, SELECTOR_PRIMER_RESULTADO_PROCESOS)
    enlace.click()
    print(f"Descargando resultado en: {carpeta.resolve()}")

    archivo_zip = esperar_descarga(carpeta, archivos_previos=archivos_previos)
    print(f"Descarga completada: {archivo_zip}")
    return procesar_zip_reporte(archivo_zip, carpeta)


def generar_reportes(driver: WebDriver) -> None:
    """Ejecuta el flujo completo de generaci?n de reportes SIMAT."""
    get_report_links(driver)
    custom_search(driver)
    order_elements_criteria(driver)
    almacenar_consulta(driver)
    hacer_clic_generar(driver)
    abrir_procesos_por_lotes(driver)
    rellenar_anio_procesos_por_lotes(driver)
    buscar_procesos_por_lotes(driver)
    texto_resultado = obtener_primer_resultado_procesos(driver)
    descargar_y_descomprimir_resultado(driver, texto_resultado)


class GeneradorReportesSimat(ProcesoSimat):
    """Proceso que genera reportes en SIMAT usando la sesi?n compartida."""

    def __init__(self) -> None:
        super().__init__(directorio_descarga=DIRECTORIO_REPORTES)

    def procesar(self, driver: WebDriver) -> None:
        generar_reportes(driver)


def main() -> None:
    try:
        GeneradorReportesSimat().ejecutar()
    except (OSError, ValueError, RuntimeError) as error:
        sys.exit(str(error))


if __name__ == "__main__":
    main()
