"""Genera el consolidado final descargando el reporte de columna final desde SGES.

Reutiliza la sesión compartida de SGES y las esperas inteligentes del flujo
de SIMAT: no hay tiempos de espera fijos; cada paso avanza apenas el DOM o la
descarga están listos.
"""

from __future__ import annotations

import os
import sys
import time
from pathlib import Path

from selenium.common.exceptions import (
    InvalidSessionIdException,
    StaleElementReferenceException,
    TimeoutException,
    WebDriverException,
)
from selenium.webdriver.common.by import By
from selenium.webdriver.remote.webdriver import WebDriver
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import WebDriverWait

from simat.sesion import abrir_navegador, esperar_carga_completa, hacer_clic, iniciar_sesion
from sincronizar_matriculas_sges import CredencialesSGES, obtener_credenciales_sges

TIEMPO_ESPERA_ELEMENTO = 15
INTERVALO_BUSQUEDA = 0.5
TIEMPO_ESPERA_DESCARGA = 120
INTERVALO_DESCARGA = 0.2

SELECTOR_PESTANA_ACADEMICO = (
    By.XPATH,
    "//a[contains(@href, 'index.php?opcion=4')]",
)
SELECTOR_ENLACE_COLUMNA_FINAL = (
    By.CSS_SELECTOR,
    "table tr td a[href*='index.php?reporte=13']",
)
EXTENSIONES_DESCARGA = {".xlsx", ".xls", ".csv", ".zip", ".pdf", ".txt"}


def obtener_carpeta_descarga() -> str:
    """Ruta de ``consolidados/`` junto al proyecto o al ejecutable."""
    if getattr(sys, "frozen", False):
        base = Path(sys.executable).resolve().parent
    else:
        base = Path(__file__).resolve().parent
    return str(base / "consolidados")


CARPETA_DESCARGA = obtener_carpeta_descarga()


def esperar_elemento(
    driver: WebDriver,
    locator: tuple[str, str],
    *,
    clickable: bool = False,
    timeout: int = TIEMPO_ESPERA_ELEMENTO,
):
    """Espera inteligente del DOM; responde apenas el elemento está listo."""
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
    """Hace clic reintentando ante elementos obsoletos (stale)."""
    limite = time.monotonic() + timeout
    ultimo_error: Exception | None = None
    while time.monotonic() < limite:
        restante = max(1, int(limite - time.monotonic()))
        try:
            elemento = esperar_elemento(
                driver, locator, clickable=True, timeout=restante
            )
            hacer_clic(driver, elemento)
            return
        except (StaleElementReferenceException, InvalidSessionIdException) as error:
            ultimo_error = error
    if ultimo_error is not None:
        raise ultimo_error


def _archivos_descarga(carpeta: Path) -> set[Path]:
    return {
        ruta
        for ruta in carpeta.iterdir()
        if ruta.is_file()
        and ruta.suffix.lower() in EXTENSIONES_DESCARGA
        and not ruta.name.startswith(".")
    }


def _hay_descargas_en_progreso(carpeta: Path) -> bool:
    return bool(
        list(carpeta.glob("*.crdownload")) + list(carpeta.glob("*.tmp"))
    )


def esperar_descarga(
    directorio: str | Path,
    *,
    archivos_previos: set[Path] | None = None,
    timeout: int = TIEMPO_ESPERA_DESCARGA,
) -> Path:
    """Devuelve apenas aparece un archivo nuevo y completo en la carpeta."""
    carpeta = Path(directorio)
    carpeta.mkdir(parents=True, exist_ok=True)
    previos = set(archivos_previos or ())
    limite = time.monotonic() + timeout

    while time.monotonic() < limite:
        if not _hay_descargas_en_progreso(carpeta):
            nuevos = [
                ruta
                for ruta in _archivos_descarga(carpeta) - previos
                if ruta.is_file()
            ]
            if nuevos:
                return max(nuevos, key=lambda ruta: ruta.stat().st_mtime)
        time.sleep(INTERVALO_DESCARGA)

    raise TimeoutError(
        f"No se detectó una descarga completa en {carpeta} "
        f"tras {timeout} segundos."
    )


def esperar_descargas_finalizadas(
    directorio: str | Path,
    *,
    timeout: int = TIEMPO_ESPERA_DESCARGA,
) -> None:
    """Espera a que no queden descargas temporales, sin espera fija."""
    carpeta = Path(directorio)
    limite = time.monotonic() + timeout
    while time.monotonic() < limite:
        if not _hay_descargas_en_progreso(carpeta):
            return
        time.sleep(INTERVALO_DESCARGA)


def ir_a_pestana_academico(driver: WebDriver) -> None:
    """Abre la pestaña Académico de SGES."""
    clic_elemento(driver, SELECTOR_PESTANA_ACADEMICO)
    esperar_carga_completa(driver)


def descargar_columna_final(
    driver: WebDriver,
    carpeta_descarga: str | Path,
) -> int:
    """Descarga cada enlace de columna final con espera inteligente."""
    carpeta = Path(carpeta_descarga)
    carpeta.mkdir(parents=True, exist_ok=True)
    esperar_elemento(driver, SELECTOR_ENLACE_COLUMNA_FINAL)
    total_enlaces = len(driver.find_elements(*SELECTOR_ENLACE_COLUMNA_FINAL))
    previos = _archivos_descarga(carpeta)
    descargas = 0

    for indice in range(total_enlaces):
        try:
            enlaces = driver.find_elements(*SELECTOR_ENLACE_COLUMNA_FINAL)
            if indice >= len(enlaces):
                continue
            enlace = enlaces[indice]
            if not (enlace.is_displayed() and enlace.is_enabled()):
                continue
            driver.execute_script(
                "arguments[0].scrollIntoView({block: 'center'});", enlace
            )
            driver.execute_script("arguments[0].click();", enlace)
            archivo = esperar_descarga(carpeta, archivos_previos=previos)
            previos.add(archivo)
            descargas += 1
            print(f"Descarga completada: {archivo.name}")
        except (TimeoutException, StaleElementReferenceException, WebDriverException) as error:
            print(f"No se completó la descarga del enlace {indice + 1}: {error}")

    return descargas


def ejecutar_robot(
    carpeta_descarga: str | None = None,
    credenciales: CredencialesSGES | None = None,
) -> int:
    carpeta = carpeta_descarga or obtener_carpeta_descarga()
    os.makedirs(carpeta, exist_ok=True)
    credenciales = credenciales or obtener_credenciales_sges()
    driver = abrir_navegador(carpeta)
    total_descargas = 0
    try:
        if iniciar_sesion(driver, credenciales):
            ir_a_pestana_academico(driver)
            total_descargas = descargar_columna_final(driver, carpeta)
            esperar_descargas_finalizadas(carpeta)
            print(
                f"[consolidados_sges] Descargas completadas: "
                f"{total_descargas} en '{carpeta}'."
            )
        else:
            print("No se continuó con la navegación en SGES.")
    finally:
        try:
            driver.quit()
        except Exception:
            pass
    return total_descargas


class GeneradorConsolidadoFinal:
    """Proceso ejecutable desde la interfaz gráfica de EduSync."""

    def __init__(
        self,
        carpeta_descarga: str | None = None,
        credenciales: CredencialesSGES | None = None,
    ) -> None:
        self.carpeta_descarga = carpeta_descarga
        self.credenciales = credenciales

    def ejecutar(self, esperar_enter: bool = True) -> None:
        ejecutar_robot(self.carpeta_descarga, self.credenciales)
        if esperar_enter:
            input("Presiona Enter para cerrar el navegador...")


if __name__ == "__main__":
    GeneradorConsolidadoFinal().ejecutar()
