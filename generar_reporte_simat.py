import datetime as dt
import sys

from selenium.webdriver.common.by import By
from selenium.webdriver.remote.webdriver import WebDriver

from simat.proceso import ProcesoSimat


def save_click(driver: WebDriver) -> None:
    save_btn = driver.find_element(By.NAME, "Guardar")
    save_btn.click()


def get_report_links(driver: WebDriver) -> None:
    link1 = driver.find_element(By.ID, "menu$MenuDropDown$7")
    link1.click()
    link2 = driver.find_element(By.ID, "menu$MenuItem$121")
    link2.click()


def custom_search(driver: WebDriver) -> None:
    d0 = driver.find_element(By.NAME, "$Checkbox")
    d0.click()

    for index in range(0, 53):
        d = driver.find_element(By.NAME, f"$Checkbox${index}")
        d.click()

    save_click(driver)


def order_elements_criteria(driver: WebDriver) -> None:
    """Personal information"""
    """Social economic information"""
    """Academic"""

    # elements = driver.find_element(By.CLASS_NAME, "available-cell")
    # print(elements.text)

    list_values = [1, 6, 18, 3, 27, 39, 5, 16, 4, 31, 30, 33, 29, 52]
    for value in list_values:
        element = driver.find_element(
            By.CSS_SELECTOR,
            f".available-cell select option[value='{value}']",
        )
        element.click()

        charge_item_btn = driver.find_element(By.NAME, "camposList$selectImage")
        charge_item_btn.click()

    save_click(driver)

    year_field = driver.find_element(By.NAME, "annoField")
    now = dt.datetime.now()
    current_year = now.strftime("%Y")
    # current_year = "2023"
    year_field.send_keys(current_year)
    save_click(driver)


def store_query(driver: WebDriver) -> None:
    store_btn = driver.find_element(By.NAME, "$Submit$5")
    store_btn.click()
    now = dt.datetime.now()
    query_name = f"Consulta_{now.year}{now.month}{now.day}-{now.hour}{now.min}"
    field_query_name = driver.find_element(By.NAME, "$TextField$1")
    field_query_name.send_keys(query_name)

    save_click(driver)


def generar_reportes(driver: WebDriver) -> None:
    """Ejecuta el flujo completo de generaci?n de reportes SIMAT."""
    get_report_links(driver)
    custom_search(driver)
    order_elements_criteria(driver)
    # store_query(driver)


class GeneradorReportesSimat(ProcesoSimat):
    """Proceso que genera reportes en SIMAT usando la sesión compartida."""

    def procesar(self, driver: WebDriver) -> None:
        generar_reportes(driver)


def main() -> None:
    try:
        GeneradorReportesSimat().ejecutar()
    except (OSError, ValueError, RuntimeError) as error:
        sys.exit(str(error))


if __name__ == "__main__":
    main()
