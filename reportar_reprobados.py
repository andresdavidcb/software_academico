"""Reporte de estudiantes reprobados en el portal SIMAT.

La sesión (credenciales, login, esperas y alertas) es común a todos los
procesos y vive en ``simat.sesion``; el ciclo de vida del navegador está en
``simat.proceso``. Este módulo solo implementa lo propio de reprobados.
"""

from __future__ import annotations

import sys
from collections.abc import Callable
from pathlib import Path

from selenium.common.exceptions import TimeoutException, WebDriverException
from selenium.webdriver.common.by import By
from selenium.webdriver.remote.webdriver import WebDriver
from selenium.webdriver.remote.webelement import WebElement
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import WebDriverWait

from simat.consolidado import (
    RUTA_CONSOLIDADO,
    Estudiante,
    leer_reprobados,
)
from simat.proceso import ProcesoSimat
from simat.reportes import (
    RUTA_COINCIDENCIAS,
    agregar_coincidencias_csv,
    leer_identificaciones_coincidencias,
)
from simat.sesion import (
    TIMEOUT,
    abrir_menu_matricula,
    aceptar_alerta_si_existe,
    escribir,
    esperar_carga_completa,
    esperar_dom_estable,
    esperar_enlace_por_texto,
    hacer_clic,
)
from simat.texto import normalizar

# Botón y casilla de la institución en la página "Registrar Reprobados".
SELECTOR_BUSCAR_INSTITUCIONES = (
    By.XPATH,
    "//input[@value='Buscar Instituciones']",
)
# Enlace de selección de la institución en los resultados de búsqueda.
# Toma la primera institución encontrada. Si en el futuro se necesita fijar
# una institución concreta, agregar el filtro por su identificador `sp`:
#   "//a[contains(@href, 'BusqInstRep/$FinderInstituciones.$DirectLink') "
#   "and contains(@href, 'sp=S223855001275')]"
SELECTOR_CASILLA_INSTITUCION = (
    By.XPATH,
    "//a[contains(@href, 'BusqInstRep/$FinderInstituciones.$DirectLink')]",
)

# Formulario de búsqueda de estudiantes en la página de reprobados.
# El campo recibe el número de documento y el botón ejecuta la búsqueda.
SELECTOR_CAMPO_DOCUMENTO = (
    By.XPATH,
    '//*[@id="mainDiv"]/table/tbody/tr[2]/td/form/table[2]'
    '/tbody/tr[4]/td[4]/span/div/input',
)
SELECTOR_BOTON_BUSCAR_ESTUDIANTE = (
    By.XPATH,
    '//*[@id="mainDiv"]/table/tbody/tr[2]/td/form/table[1]'
    '/tbody/tr/td/div/table/tbody/tr/td/div/input[3]',
)
# Casillas de verificación de la tabla de resultados.
SELECTOR_CHECKBOXES = (
    By.CSS_SELECTOR,
    '#mainDiv input[type="checkbox"]',
)
SELECTOR_CHECKBOXES_XPATH = (
    By.XPATH,
    '//*[@id="mainDiv"]//input[@type="checkbox"]',
)
# Respaldo: casilla "Reprobar" dentro de la tabla de resultados.
SELECTOR_CHECKBOX_REPROBAR_EXACTO = (
    By.XPATH,
    '//*[@id="mainDiv"]/table/tbody/tr[2]/td/form/table[2]'
    '/tbody/tr[12]/td/span/table/tbody/tr[2]/td[1]/input',
)
# Botón Guardar del formulario de reprobados.
SELECTOR_BOTON_GUARDAR = (
    By.XPATH,
    '//*[@id="mainDiv"]/table/tbody/tr[2]/td/form/table[1]'
    '/tbody/tr/td/div/table/tbody/tr/td/div/input[2]',
)


def navegar_a_reportar_reprobados(driver: WebDriver) -> None:
    """Entra al módulo Matrícula y abre el submenú Registrar Reprobados."""
    abrir_menu_matricula(driver)

    enlace_reprobados = esperar_enlace_por_texto(
        driver, "reprobad", excluir=("anular",)
    )
    hacer_clic(driver, enlace_reprobados)
    print(
        f"Submenú Reprobados abierto. URL: {driver.current_url} "
        f"| Título: {driver.title}"
    )

    boton_buscar = WebDriverWait(driver, TIMEOUT).until(
        EC.element_to_be_clickable(SELECTOR_BUSCAR_INSTITUCIONES)
    )
    hacer_clic(driver, boton_buscar)
    print("Búsqueda de instituciones ejecutada.")

    casilla_institucion = WebDriverWait(driver, TIMEOUT).until(
        EC.element_to_be_clickable(SELECTOR_CASILLA_INSTITUCION)
    )
    hacer_clic(driver, casilla_institucion)
    esperar_carga_completa(driver)
    print(f"Institución seleccionada. URL: {driver.current_url}")


def _es_checkbox_reprobar(checkbox: WebElement) -> bool:
    """Determina si una casilla pertenece a la columna "Reprobar"."""
    tipo = (checkbox.get_attribute("type") or "").strip().lower()
    if tipo != "checkbox":
        return False

    atributos = " ".join(
        checkbox.get_attribute(nombre) or ""
        for nombre in ("name", "id", "value", "title", "aria-label")
    )
    if "reprobar" in normalizar(atributos):
        return True

    try:
        fila = checkbox.find_element(By.XPATH, "./ancestor::tr[1]")
        if "reprobar" in normalizar(fila.text):
            return True
        tabla = fila.find_element(By.XPATH, "./ancestor::table[1]")
        celdas = fila.find_elements(By.XPATH, "./td")
        celda = checkbox.find_element(By.XPATH, "./ancestor::td[1]")
        posicion = celdas.index(celda)
    except (WebDriverException, ValueError):
        return False

    # Si la etiqueta está en el encabezado de la tabla, se compara la
    # posición de la columna del checkbox con la del encabezado.
    for fila_encabezado in tabla.find_elements(By.XPATH, ".//tr")[:3]:
        celdas_encabezado = fila_encabezado.find_elements(
            By.XPATH, "./th|./td"
        )
        if len(celdas_encabezado) <= posicion:
            continue
        if "reprobar" in normalizar(celdas_encabezado[posicion].text):
            return True
    return False


def _marcar_checkbox(driver: WebDriver, checkbox: WebElement) -> None:
    """Marca la casilla y espera a que el portal se estabilice."""
    if checkbox.is_selected():
        return
    hacer_clic(driver, checkbox)
    esperar_dom_estable(driver)


def seleccionar_checkbox_reprobar(
    driver: WebDriver, documento: str
) -> bool:
    """Marca la casilla "Reprobar" del estudiante buscado.

    Primero busca una casilla ``type="checkbox"`` asociada a la columna
    "Reprobar". Si no la encuentra, usa el XPath exacto de respaldo.
    Devuelve ``False`` si la tabla de resultados está vacía.
    """
    checkboxes = driver.find_elements(*SELECTOR_CHECKBOXES)
    if not checkboxes:
        checkboxes = driver.find_elements(*SELECTOR_CHECKBOXES_XPATH)

    candidatos = []
    for checkbox in checkboxes:
        if not checkbox.is_displayed() or not checkbox.is_enabled():
            continue
        if _es_checkbox_reprobar(checkbox):
            candidatos.append(checkbox)

    if not candidatos:
        for checkbox in driver.find_elements(
            *SELECTOR_CHECKBOX_REPROBAR_EXACTO
        ):
            tipo = (checkbox.get_attribute("type") or "").strip().lower()
            if tipo not in ("", "checkbox"):
                continue
            if not checkbox.is_displayed() or not checkbox.is_enabled():
                continue
            _marcar_checkbox(driver, checkbox)
            return True
        return False

    def texto_fila(checkbox: WebElement) -> str:
        try:
            fila = checkbox.find_element(By.XPATH, "./ancestor::tr[1]")
            return fila.text
        except WebDriverException:
            return ""

    coincidentes = [
        checkbox
        for checkbox in candidatos
        if documento in texto_fila(checkbox)
    ]
    if coincidentes:
        elegido = coincidentes[0]
    elif len(candidatos) == 1:
        elegido = candidatos[0]
    else:
        print(
            "La tabla de resultados tiene varias filas y ninguna "
            f"contiene el documento {documento}; no se marca."
        )
        return False

    _marcar_checkbox(driver, elegido)
    return True


def guardar_reprobado(driver: WebDriver) -> None:
    """Hace clic en el botón Guardar y espera el resultado del portal."""
    boton = WebDriverWait(driver, TIMEOUT).until(
        EC.element_to_be_clickable(SELECTOR_BOTON_GUARDAR)
    )
    hacer_clic(driver, boton)

    # Puede aparecer una confirmación inmediata antes de guardar.
    alerta = aceptar_alerta_si_existe(driver, espera=0)
    if alerta:
        print(f"Alerta del portal al guardar: {alerta}")

    # El guardado puede recargar la página o actualizar una zona por AJAX.
    try:
        WebDriverWait(driver, 10).until(EC.staleness_of(boton))
    except TimeoutException:
        pass

    try:
        esperar_carga_completa(driver)
    except WebDriverException:
        pass
    esperar_dom_estable(driver)


def buscar_y_marcar(driver: WebDriver, documento: str) -> bool:
    """Busca el documento y marca "Reprobar" solo si hay resultados."""
    alerta = aceptar_alerta_si_existe(driver, espera=0)
    if alerta:
        print(f"Alerta pendiente del portal: {alerta}")

    campo = WebDriverWait(driver, TIMEOUT).until(
        EC.element_to_be_clickable(SELECTOR_CAMPO_DOCUMENTO)
    )
    escribir(campo, documento)

    boton = WebDriverWait(driver, TIMEOUT).until(
        EC.element_to_be_clickable(SELECTOR_BOTON_BUSCAR_ESTUDIANTE)
    )
    hacer_clic(driver, boton)

    # La búsqueda puede recargar la página o actualizar solo una zona por
    # AJAX (Tapestry). Se espera a que el HTML vuelva a quedar estable.
    try:
        WebDriverWait(driver, 10).until(EC.staleness_of(campo))
    except TimeoutException:
        pass
    esperar_carga_completa(driver)
    esperar_dom_estable(driver)

    if not seleccionar_checkbox_reprobar(driver, documento):
        return False
    guardar_reprobado(driver)
    return True


def procesar_reprobados(
    driver: WebDriver,
    estudiantes: list[Estudiante],
    al_encontrar: Callable[[Estudiante], None] | None = None,
) -> tuple[list[Estudiante], list[str]]:
    """Busca y marca cada reprobado.

    Devuelve las coincidencias encontradas y los documentos que fallaron.
    ``al_encontrar`` se ejecuta por cada estudiante encontrado y guardado.
    """
    print(f"Estudiantes reprobados a buscar: {len(estudiantes)}")
    coincidencias: list[Estudiante] = []
    errores: list[str] = []

    for posicion, estudiante in enumerate(estudiantes, start=1):
        etiqueta = (
            f"[{posicion}/{len(estudiantes)}] "
            f"{estudiante.identificacion}"
        )
        if estudiante.nombre:
            etiqueta += f" - {estudiante.nombre}"
        try:
            if buscar_y_marcar(driver, estudiante.identificacion):
                coincidencias.append(estudiante)
                if al_encontrar is not None:
                    al_encontrar(estudiante)
                print(
                    f"{etiqueta}: encontrado, 'Reprobar' marcado "
                    "y guardado."
                )
            else:
                print(
                    f"{etiqueta}: sin resultados en la tabla, se ignora."
                )
        except (TimeoutException, WebDriverException) as error:
            print(f"{etiqueta}: error al buscar: {error}")
            errores.append(estudiante.identificacion)

    print(f"Coincidencias: {len(coincidencias)} de {len(estudiantes)}.")
    if errores:
        print(
            "Documentos con error (revisar manualmente): "
            + ", ".join(errores)
        )
    return coincidencias, errores


class ReportadorReprobados(ProcesoSimat):
    """Orquesta el proceso de reportar reprobados en el portal.

    Hereda de ``ProcesoSimat`` el ciclo de vida del navegador y el login;
    aquí solo se cargan los pendientes, se navega al módulo y se registra
    cada estudiante guardado en el CSV.
    """

    def __init__(
        self,
        ruta_consolidado: str | Path = RUTA_CONSOLIDADO,
        ruta_csv: str | Path = RUTA_COINCIDENCIAS,
        credenciales=None,
    ) -> None:
        super().__init__(credenciales)
        self.ruta_consolidado = Path(ruta_consolidado)
        self.ruta_csv = Path(ruta_csv)
        self.pendientes: list[Estudiante] = []

    def preparar(self) -> bool:
        """Lee el consolidado y calcula los reprobados aún no registrados."""
        estudiantes = leer_reprobados(self.ruta_consolidado)
        ya_registrados = leer_identificaciones_coincidencias(self.ruta_csv)

        self.pendientes = [
            estudiante
            for estudiante in estudiantes
            if estudiante.identificacion not in ya_registrados
        ]
        print(
            f"Reprobados en el consolidado: {len(estudiantes)} | "
            f"Ya en el CSV: {len(estudiantes) - len(self.pendientes)} | "
            f"Por buscar: {len(self.pendientes)}"
        )
        if not self.pendientes:
            print("No hay estudiantes reprobados nuevos por buscar.")
            return False
        return True

    def procesar(self, driver: WebDriver) -> None:
        """Navega al módulo y busca/marca cada reprobado pendiente."""
        navegar_a_reportar_reprobados(driver)
        procesar_reprobados(
            driver, self.pendientes, al_encontrar=self._registrar
        )

    def _registrar(self, estudiante: Estudiante) -> None:
        """Agrega al CSV el estudiante recién guardado en el portal."""
        try:
            ruta = agregar_coincidencias_csv(
                self.ruta_csv, [estudiante]
            )
        except (OSError, ValueError) as error:
            print(f"No se pudo actualizar el CSV: {error}")
        else:
            print(f"CSV actualizado: {ruta}")


def main() -> None:
    """Punto de entrada para ejecución directa del módulo."""
    try:
        ReportadorReprobados().ejecutar()
    except (OSError, ValueError, RuntimeError) as error:
        sys.exit(str(error))


if __name__ == "__main__":
    main()
