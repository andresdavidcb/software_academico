"""Sincroniza matrículas en SGES reutilizando el patrón de navegación de SIMAT."""

from __future__ import annotations

import datetime as dt
import os
import re
import sys
from dataclasses import dataclass

from selenium.common.exceptions import InvalidSessionIdException, TimeoutException, WebDriverException
from selenium.webdriver.common.by import By
from selenium.webdriver.remote.webdriver import WebDriver
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import Select, WebDriverWait

from simat.entorno import cargar_env
from simat.sesion import aceptar_alerta_si_existe, abrir_navegador, hacer_clic, iniciar_sesion

TIMEOUT = 30
SELECTOR_BOTON_CONFIGURAR = (
    By.CSS_SELECTOR,
    "div.dashboard ul li td a[href*='opcion=6'], "
    "div.dashboard a[href*='opcion=6'], "
    "#pannelDash a[href*='opcion=6']",
)
XPATH_BOTON_CONFIGURAR = (
    "//div[contains(@class,'dashboard')]//a[contains(@href,'opcion=6')]"
    " | //a[contains(@href,'opcion=6') and contains(normalize-space(.),'Configurar')]"
    " | //*[@id='pannelDash']/div/ul/font/li[7]/a"
)
XPATH_ANIO_ESCOLAR = (
    '//*[@id="art-main"]/div[6]/div[10]/div[1]/div/div[2]/div[2]'
    '/div/div[1]/div[2]/table/tbody/tr/td/table[1]/tbody/tr[12]/td[2]'
)
XPATH_BOTON_CONFIGURAR_ANIO = (
    '//*[@id="art-main"]/div[6]/div[10]/div[1]/div/div[2]/div[2]'
    '/div/div[1]/div[2]/table/tbody/tr/td/table[1]/tbody/tr[2]/td[3]/a'
)

XPATH_SELECT_ANIO = (
    '//*[@id="art-main"]/div[6]/div[10]/div[1]/div/div[2]/div[2]/div/div[1]/div[2]/table/tbody/tr/td/form/table/tbody/tr[11]/td[2]/select'
)
XPATH_BOTON_ENVIAR_ANIO = (
    '//*[@id="art-main"]/div[6]/div[10]/div[1]/div/div[2]/div[2]'
    '/div/div[1]/div[2]/table/tbody/tr/td/form/p/input'
)

@dataclass(frozen=True)
class CredencialesSGES:
    """Datos de acceso al portal SGES, le?dos desde `.env`."""

    url: str
    usuario: str
    contrasena: str


def obtener_credenciales_sges() -> CredencialesSGES:
    """Carga URL y credenciales SGES.

    Prioridad: configuraci?n local en ``modelo/edusync.db`` (contrase?a protegida
    con DPAPI). Si no hay usuario/contrase?a configurados, cae al archivo ``.env``.
    """
    cargar_env()
    url = os.getenv("SGES_URL", "").strip()
    usuario = os.getenv("SGES_USUARIO_ADMIN", "").strip()
    contrasena = os.getenv("SGES_CONTRASENA", "")

    try:
        from simat.configuracion import obtener_credenciales_portal

        configuradas = obtener_credenciales_portal("SGES")
        if (configuradas.url or "").strip():
            url = configuradas.url.strip()
        if (configuradas.usuario or "").strip() and configuradas.contrasena:
            usuario = configuradas.usuario.strip()
            contrasena = configuradas.contrasena
    except Exception:
        pass

    faltantes = []
    if not url:
        faltantes.append("SGES_URL")
    if not usuario:
        faltantes.append("SGES_USUARIO_ADMIN (o Configuraci?n)")
    if not contrasena:
        faltantes.append("SGES_CONTRASENA (o Configuraci?n)")
    if faltantes:
        raise ValueError(
            "Faltan datos de configuraci?n de SGES: "
            + ", ".join(faltantes)
            + ". Config?ralos en la secci?n Configuraci?n o en el archivo .env."
        )
    return CredencialesSGES(url=url, usuario=usuario, contrasena=contrasena)


def obtener_anio_escolar_esperado(fecha: dt.date | None = None) -> int:
    """Devuelve el año lectivo esperado (diciembre => a?o siguiente)."""
    actual = fecha or dt.date.today()
    return actual.year + 1 if actual.month == 12 else actual.year


def extraer_anio_desde_texto(texto: str) -> int:
    """Extrae un a?o de 4 dígitos desde un texto."""
    coincidencia = re.search(r"(20\d{2})", texto or "")
    if not coincidencia:
        raise ValueError(
            f"No se pudo detectar el a?o escolar en el texto: {texto!r}"
        )
    return int(coincidencia.group(1))


def configurar_anio_escolar(driver: WebDriver, anio_esperado: int) -> None:
    """Configura el a?o escolar en SGES seleccionando el a?o esperado."""
    boton = WebDriverWait(driver, TIMEOUT).until(
        EC.element_to_be_clickable((By.XPATH, XPATH_BOTON_CONFIGURAR_ANIO))
    )
    hacer_clic(driver, boton)
    print("Bot?n de configuraci?n de a?o escolar presionado.")

    campo = WebDriverWait(driver, TIMEOUT).until(
        EC.element_to_be_clickable((By.XPATH, XPATH_SELECT_ANIO))
    )
    Select(campo).select_by_value(str(anio_esperado))
    print(f"A?o escolar seleccionado: {anio_esperado}")

    boton_enviar = WebDriverWait(driver, TIMEOUT).until(
        EC.element_to_be_clickable((By.XPATH, XPATH_BOTON_ENVIAR_ANIO))
    )
    hacer_clic(driver, boton_enviar)
    print("Cambios de a?o escolar enviados.")

    texto_alerta = aceptar_alerta_si_existe(driver, espera=10)
    if texto_alerta is not None:
        print(f"Alerta aceptada (Enter): {texto_alerta}")


def verificar_anio_escolar(driver: WebDriver, fecha: dt.date | None = None) -> int:
    """Valida que el año escolar mostrado en SGES corresponda al esperado."""
    elemento = WebDriverWait(driver, TIMEOUT).until(
        EC.visibility_of_element_located((By.XPATH, XPATH_ANIO_ESCOLAR))
    )
    texto = (elemento.text or elemento.get_attribute("textContent") or "").strip()
    anio_detectado = extraer_anio_desde_texto(texto)
    print(f"Año escolar detectado en SGES: {anio_detectado}")

    anio_esperado = obtener_anio_escolar_esperado(fecha)
    if anio_detectado != anio_esperado:
        print(
            f"El año escolar detectado ({anio_detectado}) no coincide con el esperado ({anio_esperado})."
        )
        configurar_anio_escolar(driver,anio_esperado)
    return anio_detectado


def _navegador_disponible(driver: WebDriver) -> bool:
    try:
        _ = driver.current_url
        return True
    except (InvalidSessionIdException, WebDriverException):
        return False


def abrir_configuracion(driver: WebDriver) -> None:
    """Abre la opci?n Configurar en el panel de SGES."""
    if not _navegador_disponible(driver):
        print("El navegador ya no est? disponible antes de abrir Configurar.")
        return

    try:
        boton = WebDriverWait(driver, 10).until(
            EC.element_to_be_clickable(SELECTOR_BOTON_CONFIGURAR)
        )
    except (TimeoutException, WebDriverException):
        try:
            boton = WebDriverWait(driver, 5).until(
                EC.element_to_be_clickable((By.XPATH, XPATH_BOTON_CONFIGURAR))
            )
        except (TimeoutException, InvalidSessionIdException, WebDriverException) as error:
            if not _navegador_disponible(driver):
                print("El navegador se cerr? antes de poder abrir Configurar.")
                return
            raise RuntimeError("No se encontr? el bot?n Configurar en SGES.") from error

    try:
        hacer_clic(driver, boton)
        print("Opci?n Configurar abierta.")
    except (InvalidSessionIdException, WebDriverException):
        print("El navegador se cerr? durante la navegaci?n a Configurar.")


def sincronizar_matriculas(driver: WebDriver) -> None:
    """Punto de extensi?n para el flujo de sincronizaci?n en SGES."""
    print(f"Sesi?n SGES lista. URL actual: {driver.current_url}")
    abrir_configuracion(driver)
    verificar_anio_escolar(driver)


class SincronizadorMatriculasSGES:
    """Proceso que navega a SGES con las credenciales del .env."""

    def __init__(self, credenciales: CredencialesSGES | None = None) -> None:
        self.credenciales = credenciales

    def ejecutar(self, esperar_enter: bool = True) -> None:
        credenciales = self.credenciales or obtener_credenciales_sges()
        driver = abrir_navegador()
        try:
            # iniciar_sesion usa atributos url/usuario/contrasena.
            if iniciar_sesion(driver, credenciales):
                sincronizar_matriculas(driver)
            else:
                print("No se continuó con la navegación SGES.")
            if esperar_enter:
                input("Presiona Enter para cerrar el navegador...")
        finally:
            try:
                driver.quit()
            except Exception:
                pass


def main() -> None:
    try:
        SincronizadorMatriculasSGES().ejecutar()
    except (OSError, ValueError, RuntimeError) as error:
        sys.exit(str(error))


if __name__ == "__main__":
    main()
