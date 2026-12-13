"""Sesión compartida de Selenium con el portal SIMAT.

Aquí viven las operaciones comunes a todos los procesos de la aplicación:
cargar credenciales, abrir Chrome, iniciar sesión, hacer clic/escribir y
esperar a que el portal (Tapestry) termine de actualizar el DOM.

Los procesos concretos (reportar reprobados, matrículas masivas, etc.)
importan estas funciones en lugar de duplicarlas.
"""

from __future__ import annotations

import os
import time
from dataclasses import dataclass

from dotenv import load_dotenv
from selenium import webdriver
from selenium.common.exceptions import TimeoutException, WebDriverException
from selenium.webdriver.common.by import By
from selenium.webdriver.remote.webdriver import WebDriver
from selenium.webdriver.remote.webelement import WebElement
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import WebDriverWait

from simat.texto import normalizar

TIMEOUT = 30

SELECTOR_USUARIO = (By.CSS_SELECTOR, 'input[type="text"]')
SELECTOR_CONTRASENA = (By.CSS_SELECTOR, 'input[type="password"]')
# El portal real usa un botón type="image" (name="imageField").
# Se deja type="submit" primero por si el formulario cambia.
SELECTOR_BOTON_ENTRAR = (
    By.CSS_SELECTOR,
    '[type="submit"], input[type="image"], input[name="imageField"]',
)

# El menú posterior al login es dinámico (Tapestry): el enlace superior
# "Matrícula" es un div desplegable y sus opciones están ocultas hasta abrirlo.
# Por eso se localizan por su texto, no por ruta de URL.
SELECTOR_MENUS = (By.CSS_SELECTOR, "div.menuDropDown")
SELECTOR_ENLACES = (By.CSS_SELECTOR, "a")


@dataclass(frozen=True)
class Credenciales:
    """Datos de acceso al portal, normalmente leídos desde `.env`."""

    url: str
    usuario: str
    contrasena: str


def obtener_credenciales() -> Credenciales:
    """Carga la URL y las credenciales desde `.env`.

    Lanza ``ValueError`` si falta alguna variable obligatoria.
    """
    load_dotenv()

    valores = {
        "SIMAT_URL": os.getenv("SIMAT_URL", "").strip(),
        "SIMAT_USUARIO": os.getenv("SIMAT_USUARIO", "").strip(),
        "SIMAT_CONTRASENA": os.getenv("SIMAT_CONTRASENA", ""),
    }
    faltantes = [nombre for nombre, valor in valores.items() if not valor]
    if faltantes:
        raise ValueError(
            "Faltan variables en el archivo .env: " + ", ".join(faltantes)
        )

    return Credenciales(
        url=valores["SIMAT_URL"],
        usuario=valores["SIMAT_USUARIO"],
        contrasena=valores["SIMAT_CONTRASENA"],
    )


def abrir_navegador() -> webdriver.Chrome:
    """Abre Chrome y traduce el error si el driver no puede iniciarse."""
    try:
        return webdriver.Chrome()
    except WebDriverException as error:
        raise RuntimeError(f"No se pudo iniciar Chrome: {error}") from error


def escribir(elemento: WebElement, texto: str) -> None:
    """Limpia un campo de texto y escribe el valor indicado."""
    elemento.clear()
    elemento.send_keys(texto)


def hacer_clic(driver: WebDriver, elemento: WebElement) -> None:
    """Desplaza el elemento a la vista y hace clic, con respaldo por JS."""
    driver.execute_script(
        "arguments[0].scrollIntoView({block: 'center'});", elemento
    )
    try:
        elemento.click()
    except WebDriverException:
        driver.execute_script("arguments[0].click();", elemento)


def esperar_carga_completa(
    driver: WebDriver, timeout: int = TIMEOUT
) -> None:
    """Espera a que el documento actual termine de cargar."""
    WebDriverWait(driver, timeout).until(
        lambda d: d.execute_script("return document.readyState") == "complete"
    )


def esperar_elemento_por_texto(
    driver: WebDriver,
    selector: tuple[str, str],
    texto: str,
    exacto: bool = False,
) -> WebElement:
    """Espera un elemento visible cuyo texto coincida (sin tildes)."""
    buscado = normalizar(texto)

    def buscar(d: WebDriver) -> WebElement | bool:
        for elemento in d.find_elements(*selector):
            contenido = normalizar(
                elemento.get_attribute("textContent") or ""
            )
            coincide = contenido == buscado if exacto else buscado in contenido
            if coincide and elemento.is_displayed() and elemento.is_enabled():
                return elemento
        return False

    return WebDriverWait(driver, TIMEOUT).until(buscar)


def esperar_enlace_por_texto(
    driver: WebDriver,
    texto: str,
    excluir: tuple[str, ...] = (),
) -> WebElement:
    """Espera un enlace visible que contenga ``texto`` y no ``excluir``."""
    buscado = normalizar(texto)
    excluidos = tuple(normalizar(item) for item in excluir)

    def buscar(d: WebDriver) -> WebElement | bool:
        for elemento in d.find_elements(*SELECTOR_ENLACES):
            contenido = normalizar(
                elemento.get_attribute("textContent") or ""
            )
            if buscado not in contenido:
                continue
            if any(item in contenido for item in excluidos):
                continue
            if elemento.is_displayed() and elemento.is_enabled():
                return elemento
        return False

    return WebDriverWait(driver, TIMEOUT).until(buscar)


def abrir_menu_matricula(driver: WebDriver) -> None:
    """Abre el menú superior "Matrícula" del portal."""
    menu = esperar_elemento_por_texto(
        driver, SELECTOR_MENUS, "matricula", exacto=True
    )
    hacer_clic(driver, menu)
    print("Menú Matrícula abierto.")


def aceptar_alerta_si_existe(
    driver: WebDriver, espera: float = 2
) -> str | None:
    """Acepta una alerta del navegador si aparece y devuelve su texto."""
    if espera > 0:
        try:
            WebDriverWait(driver, espera).until(EC.alert_is_present())
        except (TimeoutException, WebDriverException):
            return None
    try:
        alerta = driver.switch_to.alert
        texto = alerta.text
        alerta.accept()
    except WebDriverException:
        return None
    return texto


def esperar_dom_estable(
    driver: WebDriver, timeout: int = 10
) -> None:
    """Espera a que el HTML deje de cambiar tras una búsqueda.

    Tapestry puede recargar la página completa o actualizar solo una zona
    por AJAX; en ambos casos el HTML termina estabilizándose.
    """
    anterior = None
    estables = 0
    limite = time.monotonic() + timeout
    while time.monotonic() < limite:
        try:
            actual = driver.execute_script(
                "return document.documentElement.outerHTML"
            )
        except WebDriverException:
            # Una alerta del portal bloquea la ejecución de JavaScript.
            alerta = aceptar_alerta_si_existe(driver, espera=0)
            if alerta:
                print(f"Alerta del portal: {alerta}")
            actual = None
        if actual is not None and actual == anterior:
            estables += 1
            if estables >= 3:
                return
        else:
            estables = 0
        anterior = actual
        time.sleep(0.4)


def iniciar_sesion(driver: WebDriver, credenciales: Credenciales) -> bool:
    """Completa el formulario de login y envía el formulario.

    Devuelve ``True`` si el formulario desapareció, señal de login correcto.
    """
    driver.get(credenciales.url)
    wait = WebDriverWait(driver, TIMEOUT)

    campo_usuario = wait.until(
        EC.visibility_of_element_located(SELECTOR_USUARIO)
    )
    escribir(campo_usuario, credenciales.usuario)

    campo_contrasena = wait.until(
        EC.visibility_of_element_located(SELECTOR_CONTRASENA)
    )
    escribir(campo_contrasena, credenciales.contrasena)

    boton_entrar = wait.until(
        EC.element_to_be_clickable(SELECTOR_BOTON_ENTRAR)
    )
    hacer_clic(driver, boton_entrar)

    # El portal no cambia de URL al iniciar sesión: se detecta porque el
    # formulario desaparece y sus campos quedan obsoletos.
    try:
        WebDriverWait(driver, TIMEOUT).until(
            EC.staleness_of(campo_contrasena)
        )
    except TimeoutException:
        print(
            "No se pudo confirmar el inicio de sesión. "
            "Revisa las credenciales o el portal."
        )
        return False

    esperar_carga_completa(driver)
    print(
        f"Sesión iniciada. URL actual: {driver.current_url} "
        f"| Título: {driver.title}"
    )
    return True
