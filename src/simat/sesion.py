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
from pathlib import Path

from selenium import webdriver
from selenium.common.exceptions import TimeoutException, WebDriverException
from selenium.webdriver.chrome.options import Options as ChromeOptions
from selenium.webdriver.common.by import By
from selenium.webdriver.remote.webdriver import WebDriver
from selenium.webdriver.remote.webelement import WebElement
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import WebDriverWait

from simat.entorno import cargar_env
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

# Búsqueda y selección de la institución en páginas con el finder de
# instituciones (por ejemplo "Registrar Reprobados" y matrículas masivas).
# Se normaliza la grafía porque el portal usa "Buscar Instituciones" en
# unas páginas y "Buscar instituciones" en otras.
SELECTOR_BUSCAR_INSTITUCIONES = (
    By.XPATH,
    "//input[contains(translate(@value, "
    "'ABCDEFGHIJKLMNOPQRSTUVWXYZ', 'abcdefghijklmnopqrstuvwxyz'), "
    "'buscar institu')]",
)
# Enlace/casilla de selección de la institución en los resultados de búsqueda.
# XPath concreto reportado para el portal; se mantiene el patrón genérico como
# respaldo en la lógica de búsqueda.
SELECTOR_SELECCIONAR_INSTITUCION = (
    By.XPATH,
    '//*[@id="mainDiv"]/table/tbody/tr[2]/td/form/table[3]/tbody/tr/td/table'
    '/tbody/tr[4]/td/span/table/tbody/tr[2]/td[5]/a',
)
SELECTOR_CASILLAS = (
    By.CSS_SELECTOR,
    'input[type="checkbox"], input[type="radio"]',
)


@dataclass(frozen=True)
class Credenciales:
    """Datos de acceso al portal SIMAT."""

    url: str
    usuario: str
    contrasena: str


# Dirección oficial, la misma para todas las instituciones. SIMAT_URL la reemplaza.
URL_SIMAT = "https://www.sistemamatriculas.gov.co/simat/app"


def obtener_credenciales() -> Credenciales:
    """Carga URL y credenciales de SIMAT.

    Prioridad: configuración local en ``modelo/edusync.db`` (contraseña protegida
    con DPAPI). Si no hay usuario/contraseña configurados, cae al archivo ``.env``.
    """
    cargar_env()
    url = os.getenv("SIMAT_URL", "").strip() or URL_SIMAT
    usuario = os.getenv("SIMAT_USUARIO", "").strip()
    contrasena = os.getenv("SIMAT_CONTRASENA", "")

    try:
        from simat.configuracion import obtener_credenciales_portal

        configuradas = obtener_credenciales_portal("SIMAT")
        if (configuradas.usuario or "").strip() and configuradas.contrasena:
            usuario = configuradas.usuario.strip()
            contrasena = configuradas.contrasena
    except Exception:
        pass

    faltantes = []
    if not usuario:
        faltantes.append("SIMAT_USUARIO (o Configuración)")
    if not contrasena:
        faltantes.append("SIMAT_CONTRASENA (o Configuración)")
    if faltantes:
        raise ValueError(
            "Faltan datos de configuración de SIMAT: "
            + ", ".join(faltantes)
            + ". Configúralos en la sección Configuración o en el archivo .env."
        )

    return Credenciales(url=url, usuario=usuario, contrasena=contrasena)


def abrir_navegador(
    directorio_descarga: str | Path | None = None,
) -> webdriver.Chrome:
    """Abre Chrome y traduce el error si el driver no puede iniciarse.

    Si se indica ``directorio_descarga``, configura Chrome para guardar
    archivos allí sin mostrar el diálogo de descarga.
    """
    options = ChromeOptions()
    if directorio_descarga is not None:
        ruta = str(Path(directorio_descarga).resolve())
        Path(ruta).mkdir(parents=True, exist_ok=True)
        options.add_experimental_option(
            "prefs",
            {
                "download.default_directory": ruta,
                "download.prompt_for_download": False,
                "download.directory_upgrade": True,
                "safebrowsing.enabled": True,
            },
        )

    try:
        try:
            return webdriver.Chrome(options=options)
        except TypeError:
            # Compatibilidad con dobles de prueba sin parámetro options.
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


def abrir_menu_matricula(
    driver: WebDriver,
    selector: tuple[str, str] | None = None,
) -> None:
    """Abre el menú superior "Matrícula" del portal.

    ``selector`` permite fijar el menú con un XPath concreto (por ejemplo,
    el id ``menu$MenuDropDown$6``). Si no se indica o no aparece, se busca
    por su texto.
    """
    menu = None
    if selector is not None:
        try:
            menu = WebDriverWait(driver, TIMEOUT).until(
                EC.element_to_be_clickable(selector)
            )
        except (TimeoutException, WebDriverException):
            menu = None

    if menu is None:
        menu = esperar_elemento_por_texto(
            driver, SELECTOR_MENUS, "matricula", exacto=True
        )

    hacer_clic(driver, menu)
    print("Menú Matrícula abierto.")


def casilla_en_columna(casilla: WebElement, etiqueta: str) -> bool:
    """Indica si la casilla está bajo una columna con ese encabezado."""
    buscada = normalizar(etiqueta)
    try:
        fila = casilla.find_element(By.XPATH, "./ancestor::tr[1]")
        tabla = fila.find_element(By.XPATH, "./ancestor::table[1]")
        celdas = fila.find_elements(By.XPATH, "./td")
        celda = casilla.find_element(By.XPATH, "./ancestor::td[1]")
        posicion = celdas.index(celda)
    except (WebDriverException, ValueError):
        return False

    for fila_encabezado in tabla.find_elements(By.XPATH, ".//tr")[:3]:
        if fila_encabezado == fila:
            continue
        celdas_encabezado = fila_encabezado.find_elements(
            By.XPATH, "./th|./td"
        )
        if len(celdas_encabezado) <= posicion:
            continue
        if buscada in normalizar(celdas_encabezado[posicion].text):
            return True
    return False


def _casilla_de_encabezado(casilla: WebElement) -> bool:
    """Indica si la casilla está en un encabezado de tabla."""
    try:
        casilla.find_element(
            By.XPATH, "./ancestor::th[1] | ./ancestor::thead[1]"
        )
        return True
    except WebDriverException:
        pass

    try:
        fila = casilla.find_element(By.XPATH, "./ancestor::tr[1]")
    except WebDriverException:
        return False
    return bool(fila.find_elements(By.XPATH, "./th"))


def _contexto(elemento: WebElement) -> str:
    """Texto y atributos cercanos a un elemento, para comparar etiquetas."""
    partes = [
        elemento.get_attribute(nombre) or ""
        for nombre in ("name", "id", "value", "title", "aria-label")
    ]
    try:
        fila = elemento.find_element(By.XPATH, "./ancestor::tr[1]")
        partes.append(fila.text)
    except WebDriverException:
        pass

    # La etiqueta "Seleccionar" puede estar en un <label> contenedor, en un
    # hermano o asociada por el atributo for/id.
    try:
        etiquetas = elemento.find_elements(
            By.XPATH,
            "./ancestor::label[1] | ./following-sibling::label[1]",
        )
        partes.extend(etiqueta.text for etiqueta in etiquetas)
        identificador = elemento.get_attribute("id")
        if identificador:
            for etiqueta in elemento.find_elements(By.XPATH, "//label"):
                if etiqueta.get_attribute("for") == identificador:
                    partes.append(etiqueta.text)
    except WebDriverException:
        pass

    return normalizar(" ".join(partes))


def _buscar_institucion(driver: WebDriver) -> WebElement | bool:
    """Busca la primera casilla o enlace "Seleccionar" de los resultados."""
    for casilla in driver.find_elements(*SELECTOR_CASILLAS):
        if not casilla.is_displayed() or not casilla.is_enabled():
            continue
        # Descarta encabezados: casillas dentro de <th>/<thead> o filas con
        # celdas <th> (por ejemplo, "Seleccionar todos").
        if _casilla_de_encabezado(casilla):
            continue

        contexto = _contexto(casilla)
        if "seleccion" in contexto and "todo" not in contexto:
            return casilla
        if casilla_en_columna(casilla, "seleccion"):
            return casilla

    for enlace in driver.find_elements(*SELECTOR_ENLACES):
        contenido = normalizar(enlace.get_attribute("textContent") or "")
        if "seleccion" not in contenido:
            continue
        if enlace.is_displayed() and enlace.is_enabled():
            return enlace

    for enlace in driver.find_elements(*SELECTOR_SELECCIONAR_INSTITUCION):
        if enlace.is_displayed() and enlace.is_enabled():
            return enlace

    # Último recurso: primera casilla de una fila de datos, aunque el
    # encabezado no diga "Seleccionar". Se descartan la cabecera y las
    # casillas de "seleccionar todos".
    for casilla in driver.find_elements(*SELECTOR_CASILLAS):
        if not casilla.is_displayed() or not casilla.is_enabled():
            continue
        if _casilla_de_encabezado(casilla):
            continue
        try:
            fila = casilla.find_element(By.XPATH, "./ancestor::tr[1]")
            tabla = fila.find_element(By.XPATH, "./ancestor::table[1]")
            filas = tabla.find_elements(By.XPATH, ".//tr")
        except WebDriverException:
            continue
        if filas and filas[0] == fila:
            continue
        if "todo" in _contexto(casilla):
            continue
        return casilla

    return False


def seleccionar_institucion(
    driver: WebDriver,
    selector_seleccionar: tuple[str, str] | None = None,
) -> None:
    """Hace clic en "Buscar Instituciones" y elige la primera institución.

    Se acepta tanto una casilla de verificación "Seleccionar" como el enlace
    de selección del finder de instituciones.
    """
    boton = WebDriverWait(driver, TIMEOUT).until(
        EC.element_to_be_clickable(SELECTOR_BUSCAR_INSTITUCIONES)
    )
    hacer_clic(driver, boton)
    print("Búsqueda de instituciones ejecutada.")

    if selector_seleccionar is not None:
        try:
            elemento = WebDriverWait(driver, TIMEOUT).until(
                EC.element_to_be_clickable(selector_seleccionar)
            )
        except (TimeoutException, WebDriverException):
            elemento = WebDriverWait(driver, TIMEOUT).until(_buscar_institucion)
    else:
        elemento = WebDriverWait(driver, TIMEOUT).until(_buscar_institucion)
    try:
        es_casilla = (
            elemento.get_attribute("type") or ""
        ).strip().lower() == "checkbox"
    except WebDriverException:
        es_casilla = False

    if es_casilla:
        try:
            if elemento.is_selected():
                print("La casilla 'Seleccionar' ya estaba marcada.")
                esperar_carga_completa(driver)
                return
        except WebDriverException:
            pass

    hacer_clic(driver, elemento)

    # Si el clic no dejó marcada la casilla, se reintenta por JavaScript y,
    # como último recurso, se hace clic en su etiqueta asociada.
    if es_casilla:
        try:
            marcada = elemento.is_selected()
            if not marcada:
                driver.execute_script("arguments[0].click();", elemento)
                print("La casilla no quedó marcada; se reintentó el clic.")
                marcada = elemento.is_selected()

            if not marcada:
                try:
                    etiqueta = elemento.find_element(
                        By.XPATH,
                        "./ancestor::label[1] "
                        "| ./following-sibling::label[1]",
                    )
                    driver.execute_script("arguments[0].click();", etiqueta)
                    marcada = elemento.is_selected()
                except WebDriverException:
                    pass

            print(f"Casilla marcada: {marcada}.")
            if not marcada:
                print(
                    "ADVERTENCIA: no se pudo marcar la casilla "
                    "'Seleccionar'. Revisa el HTML de la tabla."
                )
        except WebDriverException:
            pass

    esperar_carga_completa(driver)
    print(f"Institución seleccionada. URL: {driver.current_url}")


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
