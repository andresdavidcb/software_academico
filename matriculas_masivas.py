"""Matrículas masivas en el portal SIMAT.

Reutiliza la sesión compartida (``simat.proceso`` y ``simat.sesion``),
navega a **Promoción y matrícula oficial**, selecciona la institución y
recorre las sedes de la columna **Ver sede**. Por cada sede ejecuta
``matricular_por_grado``.
"""

from __future__ import annotations

import sys

from selenium.common.exceptions import (
    NoSuchElementException,
    TimeoutException,
    WebDriverException,
)
from selenium.webdriver.common.by import By
from selenium.webdriver.remote.webdriver import WebDriver
from selenium.webdriver.remote.webelement import WebElement
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import Select, WebDriverWait

from simat.proceso import ProcesoSimat
from simat.sesion import (
    TIMEOUT,
    SELECTOR_CASILLAS,
    aceptar_alerta_si_existe,
    abrir_menu_matricula,
    casilla_en_columna,
    esperar_carga_completa,
    esperar_dom_estable,
    esperar_enlace_por_texto,
    hacer_clic,
    seleccionar_institucion,
)
from simat.texto import normalizar

# Menú superior "Matrícula" en el portal.
SELECTOR_MENU_MATRICULA = (By.XPATH, '//*[@id="menu$MenuDropDown$6"]')
TEXTO_SUBMENU_MATRICULAS = "Promoción y matrícula oficial"

# Selección de institución (resultado de "Buscar instituciones").
SELECTOR_SELECCIONAR_INSTITUCION = (
    By.XPATH,
    '//*[@id="mainDiv"]/table/tbody/tr[2]/td/form/table[3]/tbody/tr/td/table'
    '/tbody/tr[4]/td/span/table/tbody/tr[2]/td[5]/a',
)

# Formulario de matrícula por sede.
SELECTOR_JORNADA = (By.CSS_SELECTOR, 'select[name="menuJornadaSede"]')
SELECTOR_GRADO = (By.CSS_SELECTOR, 'select[name="menuGradoSede"]')
SELECTOR_GRUPO = (
    By.XPATH,
    '//*[@id="mainDiv"]/table/tbody/tr[2]/td/form/table[3]'
    '/tbody/tr/td/table/tbody/tr[4]/td[4]/div/select',
)
SELECTOR_BOTON_BUSCAR = (
    By.XPATH,
    '//*[@id="mainDiv"]/table/tbody/tr[2]/td/form/table[1]'
    '/tbody/tr/td/div/table/tbody/tr/td/div/input[3]',
)
SELECTOR_SELECCIONAR_TODO = (
    By.XPATH,
    '//*[@id="mainDiv"]/table/tbody/tr[2]/td/form/table[3]'
    '/tbody/tr/td/table/tbody/tr[9]/td[1]/div/input',
)
SELECTOR_BOTON_GUARDAR = (
    By.XPATH,
    '//*[@id="mainDiv"]/table/tbody/tr[2]/td/form/table[1]'
    '/tbody/tr/td/div/table/tbody/tr/td/div/input[2]',
)

# Casillas/enlaces de "Ver sede" en la tabla de sedes.
# Estructura observada: td.buttonColumnValue > a[href*="MatriculaAlumnos/$FinderSedes.$DirectLink&sp="]
SELECTOR_SEDES = (
    By.XPATH,
    "//td[contains(@class,'buttonColumnValue')]"
    "//a[contains(@href, 'MatriculaAlumnos/$FinderSedes.$DirectLink')"
    " and contains(@href, 'sp=')]",
)
# Pestaña/enlace para volver al listado de sedes.
SELECTOR_PESTANA_SEDE = (
    By.XPATH,
    '//*[@id="mainDiv"]/table/tbody/tr[2]/td/form/table[2]/tbody/tr[1]/td/table'
    '/tbody/tr/td[3]/a',
)

VALOR_JORNADA_UNICA = "ÚNICA"
VALOR_GRUPO = "1"
GRADO_INICIAL = 2


class MatriculadorMasivo(ProcesoSimat):
    """Proceso de matrículas masivas por sede y por grado."""

    def procesar(self, driver: WebDriver) -> None:
        """Navega al módulo, elige la institución y recorre las sedes."""
        navegar_a_matriculas_masivas(driver)
        recorrer_sedes(driver)

    def matricular_por_grado(self, driver: WebDriver) -> None:
        """Matricula los grados de la sede seleccionada."""
        matricular_por_grado(driver)


def navegar_a_matriculas_masivas(driver: WebDriver) -> None:
    """Abre Matrícula → "Promoción y matrícula oficial" y elige institución."""
    abrir_menu_matricula(driver, SELECTOR_MENU_MATRICULA)

    submenu = esperar_enlace_por_texto(driver, TEXTO_SUBMENU_MATRICULAS)
    hacer_clic(driver, submenu)
    print(f"Submenú '{TEXTO_SUBMENU_MATRICULAS}' abierto.")

    esperar_carga_completa(driver)
    esperar_dom_estable(driver)

    seleccionar_institucion(driver, SELECTOR_SELECCIONAR_INSTITUCION)
    print(
        f"URL: {driver.current_url} | Título: {driver.title}. "
        "Formulario de matrícula listo."
    )


def seleccionar_opcion(
    driver: WebDriver,
    selector: tuple[str, str],
    value: str | None = None,
    texto: str | None = None,
) -> None:
    """Selecciona una opción por valor o por texto, sin depender de tildes."""
    elemento = WebDriverWait(driver, TIMEOUT).until(
        EC.presence_of_element_located(selector)
    )
    lista = Select(elemento)

    if texto is not None:
        buscado = normalizar(texto)
        for opcion in lista.options:
            valor = opcion.get_attribute("value") or ""
            if (
                buscado in normalizar(opcion.text)
                or buscado == normalizar(valor)
            ):
                lista.select_by_value(valor)
                break
        else:
            try:
                lista.select_by_visible_text(texto)
            except NoSuchElementException as error:
                raise ValueError(
                    f"No existe la opción '{texto}' en {selector[1]}"
                ) from error
    elif value is not None:
        try:
            lista.select_by_value(value)
        except NoSuchElementException as error:
            raise ValueError(
                f"No existe la opción con value='{value}' en {selector[1]}"
            ) from error
    else:
        raise ValueError("Debe indicar `value` o `texto`.")

    esperar_dom_estable(driver)


def valores_grado(driver: WebDriver) -> list[str]:
    """Devuelve los valores numéricos de grado desde el inicial (2)."""
    elemento = WebDriverWait(driver, TIMEOUT).until(
        EC.presence_of_element_located(SELECTOR_GRADO)
    )
    valores: set[int] = set()
    for opcion in Select(elemento).options:
        valor = (opcion.get_attribute("value") or "").strip()
        if valor.isdigit() and int(valor) >= GRADO_INICIAL:
            valores.add(int(valor))
    return [str(valor) for valor in sorted(valores)]


def buscar_matriculados(driver: WebDriver) -> None:
    """Presiona el botón Buscar y espera a que carguen los resultados."""
    boton = WebDriverWait(driver, TIMEOUT).until(
        EC.element_to_be_clickable(SELECTOR_BOTON_BUSCAR)
    )
    hacer_clic(driver, boton)
    esperar_dom_estable(driver)


def cantidad_registros(driver: WebDriver) -> int:
    """Cuenta las filas de datos de la tabla de resultados."""
    controles = driver.find_elements(*SELECTOR_SELECCIONAR_TODO)
    if not controles:
        return 0

    try:
        tabla = controles[0].find_element(By.XPATH, "./ancestor::table[1]")
        fila_control = controles[0].find_element(
            By.XPATH, "./ancestor::tr[1]"
        )
    except WebDriverException:
        return 0

    total = 0
    for fila in tabla.find_elements(By.XPATH, "./tbody/tr | ./tr"):
        if fila == fila_control:
            continue
        if fila.find_elements(By.XPATH, "./th"):
            continue
        if any(
            celda.text.strip()
            for celda in fila.find_elements(By.XPATH, "./td")
        ):
            total += 1
    return total


def guardar_matricula(driver: WebDriver) -> None:
    """Presiona Guardar, acepta alertas y espera el resultado del portal."""
    boton = WebDriverWait(driver, TIMEOUT).until(
        EC.element_to_be_clickable(SELECTOR_BOTON_GUARDAR)
    )
    hacer_clic(driver, boton)

    alerta = aceptar_alerta_si_existe(driver, espera=0)
    if alerta:
        print(f"Alerta del portal al guardar: {alerta}")

    try:
        WebDriverWait(driver, 10).until(EC.staleness_of(boton))
    except TimeoutException:
        pass
    try:
        esperar_carga_completa(driver)
    except WebDriverException:
        pass
    esperar_dom_estable(driver)


def matricular_por_grado(driver: WebDriver) -> None:
    """Recorre los grados de la sede activa: jornada, grado, grupo y guardar."""
    seleccionar_opcion(
        driver, SELECTOR_JORNADA, texto=VALOR_JORNADA_UNICA
    )
    grados = valores_grado(driver)
    print(f"Grados a procesar: {', '.join(grados) or 'ninguno'}")

    for grado in grados:
        etiqueta = f"Grado value={grado}"
        try:
            seleccionar_opcion(driver, SELECTOR_GRADO, value=grado)
            seleccionar_opcion(driver, SELECTOR_GRUPO, value=VALOR_GRUPO)

            buscar_matriculados(driver)
            if cantidad_registros(driver) == 0:
                print(f"{etiqueta}: sin registros, se ignora.")
                continue

            control = WebDriverWait(driver, TIMEOUT).until(
                EC.element_to_be_clickable(SELECTOR_SELECCIONAR_TODO)
            )
            hacer_clic(driver, control)
            guardar_matricula(driver)
            print(f"{etiqueta}: registros seleccionados y guardados.")
        except (TimeoutException, WebDriverException, ValueError) as error:
            print(f"{etiqueta}: error al matricular: {error}")


def obtener_casillas_ver_sede(driver: WebDriver) -> list[WebElement]:
    """Devuelve los controles visibles para abrir una sede."""
    casillas = []
    for casilla in driver.find_elements(*SELECTOR_SEDES):
        if not casilla.is_displayed() or not casilla.is_enabled():
            continue
        casillas.append(casilla)
    if casillas:
        return casillas

    # Respaldo: casillas/radios bajo una columna "Ver sede".
    for casilla in driver.find_elements(*SELECTOR_CASILLAS):
        if not casilla.is_displayed() or not casilla.is_enabled():
            continue
        if casilla_en_columna(casilla, "Ver sede"):
            casillas.append(casilla)
    return casillas


def volver_a_sedes(driver: WebDriver) -> None:
    """Regresa al listado de sedes usando la pestaña/enlace de sede."""
    pestana = WebDriverWait(driver, TIMEOUT).until(
        EC.element_to_be_clickable(SELECTOR_PESTANA_SEDE)
    )
    hacer_clic(driver, pestana)
    esperar_carga_completa(driver)
    esperar_dom_estable(driver)


def recorrer_sedes(driver: WebDriver) -> None:
    """Recorre sedes y matricula cada grado en cada sede."""
    total = len(obtener_casillas_ver_sede(driver))
    print(f"Sedes encontradas en 'Ver sede': {total}")
    if not total:
        print(
            "No se encontraron controles 'Ver sede'. "
            "Revisa el HTML de la tabla de sedes."
        )
        return

    for posicion in range(1, total + 1):
        casillas = obtener_casillas_ver_sede(driver)
        if len(casillas) < posicion:
            print(
                f"Solo se encontraron {len(casillas)} sedes al volver "
                f"a la tabla; se detiene en la posición {posicion}."
            )
            break

        casilla = casillas[posicion - 1]
        try:
            hacer_clic(driver, casilla)
            esperar_dom_estable(driver)
        except WebDriverException:
            casillas = obtener_casillas_ver_sede(driver)
            if len(casillas) < posicion:
                print(
                    f"No se pudo recuperar la sede {posicion}/{total} "
                    "tras recarga; se omite."
                )
                continue
            hacer_clic(driver, casillas[posicion - 1])
            esperar_dom_estable(driver)

        print(f"Sede {posicion}/{total} seleccionada.")
        matricular_por_grado(driver)
        volver_a_sedes(driver)

# def matricular_por_sedes(driver: WebDriver) -> None:
#     """Selecciona una sede a la vez y matricula todos sus grados."""
#     total = len(obtener_casillas_ver_sede(driver))
#     print(f"Sedes encontradas en 'Ver sede': {total}")
#     if not total:
#         print(
#             "No se encontraron casillas 'Ver sede'. "
#             "Revisa el HTML de la tabla de sedes."
#         )
#         return
#
#     for posicion in range(1, total + 1):
#         casillas = obtener_casillas_ver_sede(driver)
#         if len(casillas) < posicion:
#             print(
#                 f"Solo se encontraron {len(casillas)} sedes al volver "
#                 f"a la tabla; se detiene en la posición {posicion}."
#             )
#             break
#         casilla = casillas[posicion - 1]
#         try:
#             if not casilla.is_selected():
#                 hacer_clic(driver, casilla)
#                 esperar_dom_estable(driver)
#         except WebDriverException:
#             casillas = obtener_casillas_ver_sede(driver)
#             if len(casillas) < posicion:
#                 print(
#                     f"No se pudo recuperar la sede {posicion}/{total} "
#                     "tras recarga; se omite."
#                 )
#                 continue
#             casilla = casillas[posicion - 1]
#             hacer_clic(driver, casilla)
#             esperar_dom_estable(driver)
#
#         print(f"Sede {posicion}/{total} seleccionada.")
#         matricular_por_grado(driver)


def main() -> None:
    """Punto de entrada para ejecución directa del módulo."""
    try:
        MatriculadorMasivo().ejecutar()
    except (OSError, ValueError, RuntimeError) as error:
        sys.exit(str(error))


if __name__ == "__main__":
    main()
