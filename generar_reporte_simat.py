import datetime as dt
import sys
import time
import zipfile
from pathlib import Path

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
    """Abre Administraci?n > Procesos por lotes."""
    clic_elemento(driver, SELECTOR_MENU_ADMIN)
    clic_elemento(driver, SELECTOR_SUBMENU_PROCESOS_LOTES)


def rellenar_anio_procesos_por_lotes(driver: WebDriver) -> None:
    """Rellena el a?o en Procesos por lotes con el a?o de consulta."""
    campo = esperar_elemento(
        driver, SELECTOR_ANIO_PROCESOS_LOTES, clickable=True
    )
    current_year = obtener_anio_consulta()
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
        f"No se detect? una descarga .zip completa en {carpeta} "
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
    descomprimir_zip(archivo_zip, carpeta)
    return archivo_zip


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
    # store_query(driver)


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
