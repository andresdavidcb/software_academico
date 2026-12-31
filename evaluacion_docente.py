"""Evaluación docente en el portal Humano en línea.

Por ahora solo inicia sesión, muestra el portal unos segundos y cierra el navegador.
Los pasos de la evaluación se agregarán en ``EvaluadorDocente.procesar``.

Si el portal pide un captcha, el proceso espera a que la persona lo resuelva en Chrome;
nunca intenta resolverlo ni evitarlo.
"""

from __future__ import annotations

import os
import time
from collections.abc import Callable

from selenium.common.exceptions import StaleElementReferenceException
from selenium.webdriver.common.by import By
from selenium.webdriver.remote.webdriver import WebDriver
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import WebDriverWait

from simat.entorno import cargar_env
from simat.proceso import ProcesoError
from simat.sesion import (
    Credenciales,
    abrir_navegador,
    escribir,
    esperar_carga_completa,
    hacer_clic,
)

TIMEOUT = 30
SEGUNDOS_VISIBLE = 10
# Tiempo para que la persona resuelva el captcha.
TIMEOUT_VERIFICACION = 300

# Portal de la Secretaría de Educación de Córdoba. HUMANO_EN_LINEA_URL la reemplaza.
URL_HUMANO = (
    "https://rrhh.gestionsecretariasdeeducacion.gov.co/humanoEL/Ingresar.aspx?Ent=Cordoba"
)

ID_USUARIO = "IngresarUC1_txtUsuario"
ID_CONTRASENA = "IngresarUC1_txtClave"
# El mismo botón sirve para los dos pasos; data-panel indica en cuál está.
SELECTOR_SIGUIENTE = (By.CSS_SELECTOR, "button.btn-siguiente")
SELECTOR_CAPTCHA = (
    By.CSS_SELECTOR,
    'iframe[src*="recaptcha"], iframe[src*="hcaptcha"], '
    'iframe[src*="challenges.cloudflare.com"], img[src*="captcha" i]',
)
SELECTOR_PASO_CONTRASENA = (By.CSS_SELECTOR, 'button.btn-siguiente[data-panel="clave"]')


def obtener_credenciales_humano() -> Credenciales:
    """Lee el acceso guardado en Configuración > Humano en línea."""
    from simat.configuracion import obtener_credenciales_portal

    cargar_env()
    guardadas = obtener_credenciales_portal("HUMANO")
    usuario = (guardadas.usuario or "").strip()
    if not usuario or not guardadas.contrasena:
        raise ProcesoError(
            "Faltan los datos de Humano en línea. Complétalos en la sección Configuración."
        )
    return Credenciales(
        url=os.getenv("HUMANO_EN_LINEA_URL", "").strip() or URL_HUMANO,
        usuario=usuario,
        contrasena=guardadas.contrasena,
    )


def _captcha_visible(driver: WebDriver) -> bool:
    """True si hay una verificación a la vista (la insignia de reCAPTCHA no cuenta)."""
    for elemento in driver.find_elements(*SELECTOR_CAPTCHA):
        try:
            if elemento.is_displayed() and not elemento.find_elements(
                By.XPATH, "./ancestor::*[contains(@class, 'grecaptcha-badge')]"
            ):
                return True
        except StaleElementReferenceException:
            continue
    return False


def _mensaje_rechazo(driver: WebDriver, id_campo: str) -> str:
    for etiqueta in driver.find_elements(By.ID, f"{id_campo}-error"):
        try:
            if etiqueta.is_displayed() and etiqueta.text.strip():
                return etiqueta.text.strip()
        except StaleElementReferenceException:
            continue
    return ""


def _esperar_paso(
    driver: WebDriver,
    id_campo: str,
    avanzo: Callable[[WebDriver], object],
    al_verificar: Callable[[bool], None],
) -> None:
    """Espera a que el portal avance, o lanza ``ProcesoError`` con el motivo.

    Mientras haya un captcha a la vista, el plazo se amplía para que la persona lo
    resuelva. Un rechazo tampoco interrumpe: la persona puede corregirlo en Chrome.
    """
    limite = time.monotonic() + TIMEOUT
    verificando = False
    while not avanzo(driver):
        if _captcha_visible(driver):
            if not verificando:
                verificando = True
                limite = time.monotonic() + TIMEOUT_VERIFICACION
                al_verificar(True)
        else:
            if verificando:
                verificando = False
                limite = time.monotonic() + TIMEOUT
                al_verificar(False)
            rechazo = _mensaje_rechazo(driver, id_campo)
            if rechazo:
                raise ProcesoError(f"Humano en línea rechazó el acceso: {rechazo}")
        if time.monotonic() >= limite:
            raise ProcesoError(
                "No se completó la verificación de Humano en línea a tiempo."
                if verificando
                else "Humano en línea no respondió al iniciar sesión. Intenta más tarde."
            )
        time.sleep(0.5)
    if verificando:
        al_verificar(False)


def _en_formulario(driver: WebDriver) -> bool:
    return bool(driver.find_elements(By.ID, ID_CONTRASENA))


def iniciar_sesion_humano(
    driver: WebDriver,
    credenciales: Credenciales,
    al_verificar: Callable[[bool], None] = lambda _pendiente: None,
) -> None:
    """Inicia sesión en dos pasos (código y contraseña) o lanza ``ProcesoError``.

    ``al_verificar`` recibe ``True`` cuando aparece un captcha y ``False`` al resolverse.
    """
    driver.get(credenciales.url)
    wait = WebDriverWait(driver, TIMEOUT)

    escribir(
        wait.until(EC.element_to_be_clickable((By.ID, ID_USUARIO))), credenciales.usuario
    )
    hacer_clic(driver, driver.find_element(*SELECTOR_SIGUIENTE))
    _esperar_paso(
        driver,
        ID_USUARIO,
        # Tras un captcha, la persona podría terminar de ingresar por su cuenta.
        lambda d: d.find_elements(*SELECTOR_PASO_CONTRASENA) or not _en_formulario(d),
        al_verificar,
    )

    if _en_formulario(driver):
        campo = wait.until(EC.element_to_be_clickable((By.ID, ID_CONTRASENA)))
        escribir(campo, credenciales.contrasena)
        hacer_clic(driver, driver.find_element(*SELECTOR_SIGUIENTE))
        _esperar_paso(driver, ID_CONTRASENA, EC.staleness_of(campo), al_verificar)

    esperar_carga_completa(driver)
    if _en_formulario(driver):
        raise ProcesoError("Humano en línea volvió a mostrar el formulario de acceso.")
    # Por si la verificación aparece ya dentro del portal.
    _esperar_paso(driver, ID_CONTRASENA, lambda d: not _captcha_visible(d), al_verificar)
    print("Sesión iniciada en Humano en línea.")


class EvaluadorDocente:
    """Proceso ejecutable desde la interfaz para la evaluación docente."""

    def __init__(
        self,
        credenciales: Credenciales | None = None,
        *,
        al_verificar: Callable[[bool], None] = lambda _pendiente: None,
    ) -> None:
        self.credenciales = credenciales
        self.al_verificar = al_verificar

    def ejecutar(self, esperar_enter: bool = False) -> None:
        credenciales = self.credenciales or obtener_credenciales_humano()
        driver = abrir_navegador()
        try:
            iniciar_sesion_humano(driver, credenciales, self.al_verificar)
            self.procesar(driver)
            if esperar_enter:
                input("Presiona Enter para cerrar el navegador...")
        finally:
            driver.quit()

    def procesar(self, driver: WebDriver) -> None:
        """Muestra el portal con la sesión iniciada (los demás pasos están pendientes)."""
        time.sleep(SEGUNDOS_VISIBLE)


if __name__ == "__main__":
    EvaluadorDocente().ejecutar()
