"""Genera el consolidado final descargando el reporte de columna final desde SGES.

Reutiliza la sesión compartida de SGES y las esperas inteligentes del flujo
de SIMAT: no hay tiempos de espera fijos; cada paso avanza apenas el DOM o la
descarga están listos.
"""

from __future__ import annotations

import os
import shutil
import sys
import time
from collections.abc import Callable
from email.message import Message
from pathlib import Path
from urllib.parse import unquote, urljoin
from urllib.request import Request, urlopen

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


def _nombre_de_content_disposition(headers) -> str | None:
    """Extrae el nombre de archivo de la cabecera Content-Disposition."""
    valor = headers.get("Content-Disposition")
    if not valor:
        return None
    mensaje = Message()
    mensaje["Content-Disposition"] = valor
    nombre = mensaje.get_filename()
    if nombre:
        return Path(unquote(nombre)).name or None
    return None


def _consultar_nombre_descarga(driver: WebDriver, enlace) -> str | None:
    """Obtiene por cabeceras el nombre del archivo que devolverá el enlace.

    Se intenta HEAD y, si el servidor no lo soporta, GET leyendo únicamente
    las cabeceras (sin descargar el cuerpo). Permite omitir enlaces cuyo
    archivo ya existe en ``consolidados/`` antes de hacer clic.
    """
    try:
        href = enlace.get_attribute("href")
        if not href:
            return None
        url = urljoin(driver.current_url, href)
        cookie_header = "; ".join(
            f"{cookie['name']}={cookie['value']}" for cookie in driver.get_cookies()
        )
        cabeceras = {"Cookie": cookie_header, "User-Agent": "EduSync"}
        for metodo in ("HEAD", "GET"):
            peticion = Request(url, headers=cabeceras, method=metodo)
            with urlopen(peticion, timeout=10) as respuesta:
                nombre = _nombre_de_content_disposition(respuesta.headers)
                if nombre:
                    return nombre
    except Exception:
        return None
    return None


def _limpiar_descargas_incompletas(carpeta: Path) -> None:
    """Elimina archivos temporales de descargas interrumpidas anteriormente."""
    for patron in ("*.crdownload", "*.tmp"):
        for temporal in carpeta.glob(patron):
            try:
                temporal.unlink()
            except OSError:
                pass


def _limpiar_carpeta_consolidados(carpeta: str | Path) -> int:
    """Borra todo el contenido de ``consolidados/`` antes de re-descargar."""
    ruta = Path(carpeta)
    if not ruta.is_dir():
        return 0
    eliminados = 0
    for elemento in ruta.iterdir():
        try:
            if elemento.is_dir():
                shutil.rmtree(elemento)
            else:
                elemento.unlink()
            eliminados += 1
        except OSError:
            continue
    return eliminados


def descargar_columna_final(
    driver: WebDriver,
    carpeta_descarga: str | Path,
    *,
    limpiar_antes: bool = False,
    reconectar: Callable[[], WebDriver | None] | None = None,
) -> int:
    """Descarga los archivos faltantes; omite los que ya existen.

    Si ``limpiar_antes`` es True (opción "Descargar nuevamente y reemplazarlos"),
    borra primero todo el contenido de la carpeta. Si la sesión cae a mitad del
    proceso y se proporciona ``reconectar``, abre una nueva sesión y continúa
    desde el enlace siguiente sin volver a descargar los archivos ya guardados.
    """
    carpeta = Path(carpeta_descarga)
    carpeta.mkdir(parents=True, exist_ok=True)
    if limpiar_antes:
        borrados = _limpiar_carpeta_consolidados(carpeta)
        print(f"[consolidados_sges] Se eliminaron {borrados} archivos previos.")
    else:
        _limpiar_descargas_incompletas(carpeta)

    esperar_elemento(driver, SELECTOR_ENLACE_COLUMNA_FINAL)
    total_enlaces = len(driver.find_elements(*SELECTOR_ENLACE_COLUMNA_FINAL))
    previos = _archivos_descarga(carpeta)
    descargas = 0
    omitidos = 0

    for indice in range(total_enlaces):
        for intento in range(3):
            try:
                enlaces = driver.find_elements(*SELECTOR_ENLACE_COLUMNA_FINAL)
                if indice >= len(enlaces):
                    break
                enlace = enlaces[indice]
                if not (enlace.is_displayed() and enlace.is_enabled()):
                    break

                nombre_esperado = _consultar_nombre_descarga(driver, enlace)
                if nombre_esperado and (carpeta / nombre_esperado).is_file():
                    omitidos += 1
                    print(f"[consolidados_sges] Omitido (ya existe): {nombre_esperado}")
                    break

                driver.execute_script(
                    "arguments[0].scrollIntoView({block: 'center'});", enlace
                )
                driver.execute_script("arguments[0].click();", enlace)
                archivo = esperar_descarga(carpeta, archivos_previos=previos)
                previos.add(archivo)
                descargas += 1
                print(f"[consolidados_sges] Descarga completada: {archivo.name}")
                break
            except (InvalidSessionIdException, WebDriverException) as error:
                if reconectar is not None and intento < 2:
                    print(
                        f"[consolidados_sges] Sesión interrumpida en el enlace "
                        f"{indice + 1}; reconectando ({intento + 1}/2)..."
                    )
                    nuevo_driver = reconectar()
                    if nuevo_driver is not None:
                        driver = nuevo_driver
                        continue
                print(f"No se completó la descarga del enlace {indice + 1}: {error}")
                break
            except (TimeoutException, StaleElementReferenceException) as error:
                print(f"No se completó la descarga del enlace {indice + 1}: {error}")
                break

    print(
        f"[consolidados_sges] Nuevas descargas: {descargas}; "
        f"omitidas: {omitidos}."
    )
    return descargas


def _abrir_sesion_sges(
    carpeta: str, credenciales: CredencialesSGES
) -> WebDriver | None:
    """Abre el navegador, inicia sesión en SGES y entra a la pestaña Académico."""
    driver = abrir_navegador(carpeta)
    try:
        if not iniciar_sesion(driver, credenciales):
            print("No se continuó con la navegación en SGES.")
            return None
        ir_a_pestana_academico(driver)
        return driver
    except Exception:
        try:
            driver.quit()
        except Exception:
            pass
        raise


def ejecutar_robot(
    carpeta_descarga: str | None = None,
    credenciales: CredencialesSGES | None = None,
    *,
    limpiar_antes: bool = False,
) -> int:
    carpeta = carpeta_descarga or obtener_carpeta_descarga()
    os.makedirs(carpeta, exist_ok=True)
    credenciales = credenciales or obtener_credenciales_sges()
    sesiones: list[WebDriver] = []

    def reconectar() -> WebDriver | None:
        try:
            sesiones[-1].quit()
        except Exception:
            pass
        try:
            nuevo = _abrir_sesion_sges(carpeta, credenciales)
        except Exception as error:
            print(f"[consolidados_sges] No se pudo reconectar: {error}")
            return None
        if nuevo is not None:
            sesiones.append(nuevo)
        return nuevo

    try:
        driver = _abrir_sesion_sges(carpeta, credenciales)
        if driver is None:
            return 0
        sesiones.append(driver)
        total_descargas = descargar_columna_final(
            driver, carpeta, limpiar_antes=limpiar_antes, reconectar=reconectar
        )
        esperar_descargas_finalizadas(carpeta)
        print(
            f"[consolidados_sges] Descargas completadas: "
            f"{total_descargas} en '{carpeta}'."
        )
        return total_descargas
    finally:
        for sesion in sesiones:
            try:
                sesion.quit()
            except Exception:
                pass


class GeneradorConsolidadoFinal:
    """Proceso ejecutable desde la interfaz gráfica de EduSync."""

    def __init__(
        self,
        carpeta_descarga: str | None = None,
        credenciales: CredencialesSGES | None = None,
        *,
        limpiar_antes: bool = False,
    ) -> None:
        self.carpeta_descarga = carpeta_descarga
        self.credenciales = credenciales
        self.limpiar_antes = limpiar_antes

    def ejecutar(self, esperar_enter: bool = True) -> None:
        ejecutar_robot(
            self.carpeta_descarga,
            self.credenciales,
            limpiar_antes=self.limpiar_antes,
        )
        if esperar_enter:
            input("Presiona Enter para cerrar el navegador...")


if __name__ == "__main__":
    GeneradorConsolidadoFinal().ejecutar()
