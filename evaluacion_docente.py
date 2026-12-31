"""Evaluación docente en el portal Humano en línea.

Recorre los docentes del Excel de evaluaciones: busca a cada uno en la evaluación del
último año y abre sus evidencias. Aún no registra nada: esos pasos se agregarán en
``registrar_evidencias`` y ``registrar_evaluacion``.

Si el portal pide un captcha, el proceso espera a que la persona lo resuelva en Chrome;
nunca intenta resolverlo ni evitarlo.
"""

from __future__ import annotations

import os
import re
import time
from collections.abc import Callable

from selenium.common.exceptions import (
    NoSuchElementException,
    StaleElementReferenceException,
    TimeoutException,
)
from selenium.webdriver.common.by import By
from selenium.webdriver.remote.webdriver import WebDriver
from selenium.webdriver.remote.webelement import WebElement
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import Select, WebDriverWait

from simat.entorno import cargar_env
from simat.evaluaciones import DocenteEvaluado, leer_docentes
from simat.proceso import ProcesoError
from simat.sesion import (
    Credenciales,
    abrir_navegador,
    escribir,
    esperar_carga_completa,
    hacer_clic,
)

TIMEOUT = 30
# La búsqueda ya terminó: si el docente no está, no hace falta esperar más.
TIMEOUT_RESULTADO = 8
# Tiempo para que la persona resuelva el captcha.
TIMEOUT_VERIFICACION = 300
MAX_FALLOS_VISIBLES = 10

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

# Menú izquierdo del portal, una vez iniciada la sesión.
MENU_EVALUACION = (By.XPATH, '//*[@id="PanelIzquierdoUC1_pnlEvaluacion"]/div/div/a')
ENLACE_EVALUACION_DOCENTES = (By.XPATH, '//*[@id="PanelIzquierdoUC1_lkEvaluacionDocente"]')

LISTA_EVALUACIONES = (By.XPATH, '//*[@id="ctl12_ddlCodEvaluacion"]')
CAMPO_EMPLEADO = (By.XPATH, '//*[@id="ctl12_txtCodEmpleado"]')
BOTON_BUSCAR = (By.XPATH, '//*[@id="ctl12_btnBuscar"]')
# El número de fila (ctl03) cambia según el resultado; se elige la fila del docente.
BOTONES_EVIDENCIA = (
    By.XPATH,
    '//*[starts-with(@id, "ctl12_dgEvaluacionEmpleadoFlt_ctl") and contains(@id, "_cmdEvidencia")]',
)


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


def _esperar_elemento(
    driver: WebDriver, selector: tuple[str, str], mensaje: str
) -> WebElement:
    try:
        return WebDriverWait(driver, TIMEOUT).until(EC.element_to_be_clickable(selector))
    except TimeoutException as error:
        raise ProcesoError(mensaje) from error


def _esperar_opcion(driver: WebDriver, selector: tuple[str, str], nombre: str) -> WebElement:
    return _esperar_elemento(
        driver, selector, f"No se encontró la opción «{nombre}» en el menú de Humano en línea."
    )


def abrir_evaluacion_docentes(driver: WebDriver) -> None:
    """Entra a Evaluación de desempeño > Evaluación docentes desde el menú izquierdo."""
    menu = _esperar_opcion(driver, MENU_EVALUACION, "Evaluación de desempeño")
    # Si el submenú ya está desplegado, otro clic lo cerraría.
    if not any(e.is_displayed() for e in driver.find_elements(*ENLACE_EVALUACION_DOCENTES)):
        hacer_clic(driver, menu)

    enlace = _esperar_opcion(driver, ENLACE_EVALUACION_DOCENTES, "Evaluación docentes")
    ventanas = set(driver.window_handles)
    hacer_clic(driver, enlace)
    nuevas = set(driver.window_handles) - ventanas
    if nuevas:
        driver.switch_to.window(nuevas.pop())
    esperar_carga_completa(driver)
    print("Evaluación docentes abierta en Humano en línea.")


def _indice_ultimo_anio(opciones: list[tuple[str, str]]) -> int | None:
    """Índice de la opción (valor, texto) del año más reciente.

    Si ninguna muestra un año, la última. Ignora las que no tienen valor («Seleccione»).
    """
    candidatas = [
        (max(map(int, re.findall(r"(?<!\d)20\d{2}(?!\d)", texto)), default=0), indice)
        for indice, (valor, texto) in enumerate(opciones)
        if valor.strip()
    ]
    return max(candidatas)[1] if candidatas else None


def _actuar_y_esperar(
    driver: WebDriver, elemento: WebElement, accion: Callable[[], None]
) -> None:
    """Ejecuta ``accion`` y, si el elemento recarga la página, espera a que termine."""
    atributos = " ".join(
        elemento.get_attribute(a) or "" for a in ("onchange", "onclick", "href")
    )
    # Cubre __doPostBack y WebForm_DoPostBackWithOptions.
    recarga = "dopostback" in atributos.lower() or (
        elemento.get_attribute("type") in ("submit", "image")
    )
    # La marca desaparece si carga otra página; si la recarga es parcial, avisa endRequest.
    driver.execute_script(
        """window.edusyncEspera = true;
        if (window.Sys && Sys.WebForms && Sys.WebForms.PageRequestManager)
            Sys.WebForms.PageRequestManager.getInstance().add_endRequest(
                function () { window.edusyncEspera = false; });"""
    )
    ventanas = set(driver.window_handles)
    accion()
    if recarga:
        WebDriverWait(driver, TIMEOUT).until(
            lambda d: len(d.window_handles) > len(ventanas)
            or d.execute_script("return !window.edusyncEspera")
        )
    nuevas = set(driver.window_handles) - ventanas
    if nuevas:
        driver.switch_to.window(nuevas.pop())
    if recarga or nuevas:
        esperar_carga_completa(driver)


def seleccionar_ultima_evaluacion(driver: WebDriver) -> str:
    """Elige la evaluación del año más reciente y devuelve su texto."""

    def leer(d: WebDriver):
        try:
            lista = Select(d.find_element(*LISTA_EVALUACIONES))
            opciones = [
                (o.get_attribute("value") or "", (o.get_attribute("textContent") or "").strip())
                for o in lista.options
            ]
        except (NoSuchElementException, StaleElementReferenceException):
            return False
        indice = _indice_ultimo_anio(opciones)
        return False if indice is None else (lista, indice, *opciones[indice])

    try:
        lista, indice, valor, texto = WebDriverWait(driver, TIMEOUT).until(leer)
    except TimeoutException as error:
        raise ProcesoError(
            "No se encontró la lista de evaluaciones en Humano en línea o está vacía."
        ) from error

    try:
        if lista.first_selected_option.get_attribute("value") != valor:
            _actuar_y_esperar(
                driver,
                driver.find_element(*LISTA_EVALUACIONES),
                lambda: lista.select_by_index(indice),
            )
        # Se comprueba en la página actual: la recarga pudo reemplazar la lista.
        WebDriverWait(driver, TIMEOUT).until(
            lambda d: d.find_element(*LISTA_EVALUACIONES).get_property("value") == valor
        )
    except TimeoutException as error:
        raise ProcesoError(
            f"Humano en línea no dejó seleccionar la evaluación «{texto}»."
        ) from error
    print(f"Evaluación seleccionada: {texto}")
    return texto


def _numeros(texto: str) -> set[str]:
    """Números completos del texto, sin separadores de miles ni ceros iniciales."""
    return {
        n.lstrip("0") for n in re.findall(r"\d+", re.sub(r"(?<=\d)[.,](?=\d{3})", "", texto))
    }


def _boton_evidencia(driver: WebDriver, documento: str) -> WebElement | None:
    """Botón Evidencias de la fila que muestra exactamente ese documento."""
    for boton in driver.find_elements(*BOTONES_EVIDENCIA):
        fila = boton.find_element(By.XPATH, "./ancestor::tr[1]")
        if documento.lstrip("0") in _numeros(fila.get_attribute("textContent") or ""):
            return boton
    return None


def abrir_evidencias(driver: WebDriver, docente: DocenteEvaluado) -> None:
    """Busca al docente y abre sus evidencias; nunca abre las de otra persona."""
    campo = _esperar_elemento(
        driver, CAMPO_EMPLEADO, "No se encontró el campo Empleado en Humano en línea."
    )
    hacer_clic(driver, campo)
    escribir(campo, docente.documento)
    buscar = _esperar_elemento(
        driver, BOTON_BUSCAR, "No se encontró el botón Buscar en Humano en línea."
    )
    try:
        _actuar_y_esperar(driver, buscar, lambda: hacer_clic(driver, buscar))
    except TimeoutException as error:
        raise ProcesoError("Humano en línea no respondió al buscar.") from error

    try:
        boton = WebDriverWait(
            driver, TIMEOUT_RESULTADO, ignored_exceptions=[StaleElementReferenceException]
        ).until(lambda d: _boton_evidencia(d, docente.documento))
    except TimeoutException as error:
        raise ProcesoError(
            "La búsqueda mostró resultados, pero ninguno con ese documento."
            if driver.find_elements(*BOTONES_EVIDENCIA)
            else "No aparece en la evaluación seleccionada."
        ) from error
    try:
        _actuar_y_esperar(driver, boton, lambda: hacer_clic(driver, boton))
    except TimeoutException as error:
        raise ProcesoError("Humano en línea no abrió las evidencias.") from error


def registrar_evidencias(driver: WebDriver, docente: DocenteEvaluado) -> None:
    """Abre las evidencias del docente (falta registrarlas)."""
    abrir_evidencias(driver, docente)


def registrar_evaluacion(driver: WebDriver, docente: DocenteEvaluado) -> None:
    """Pendiente: registrar porcentajes, contribuciones y criterios."""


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
        docentes = leer_docentes()  # antes de abrir Chrome: si falta el archivo, se avisa ya
        driver = abrir_navegador()
        try:
            iniciar_sesion_humano(driver, credenciales, self.al_verificar)
            self.procesar(driver, docentes)
            if esperar_enter:
                input("Presiona Enter para cerrar el navegador...")
        finally:
            driver.quit()

    def procesar(self, driver: WebDriver, docentes: list[DocenteEvaluado]) -> None:
        """Recorre los docentes; si uno falla, sigue con los demás y lo informa al final."""
        principal = driver.current_window_handle
        fallos: list[str] = []
        for numero, docente in enumerate(docentes, start=1):
            print(f"Docente {numero} de {len(docentes)}: {docente.documento}")
            try:
                self._procesar_docente(driver, docente)
            except ProcesoError as error:
                print(f"  {error}")
                fallos.append(f"{docente.documento} {docente.nombre}".strip() + f": {error}")
            finally:
                for ventana in driver.window_handles:
                    if ventana != principal:
                        driver.switch_to.window(ventana)
                        driver.close()
                driver.switch_to.window(principal)
        if fallos:
            raise ProcesoError(
                f"No se completaron {len(fallos)} de {len(docentes)} docentes:\n\n"
                + "\n".join(fallos[:MAX_FALLOS_VISIBLES])
                + (
                    f"\n… y {len(fallos) - MAX_FALLOS_VISIBLES} más."
                    if len(fallos) > MAX_FALLOS_VISIBLES
                    else ""
                )
            )

    def _procesar_docente(self, driver: WebDriver, docente: DocenteEvaluado) -> None:
        # Se vuelve a entrar por el menú para que cada docente parta de la misma página.
        abrir_evaluacion_docentes(driver)
        seleccionar_ultima_evaluacion(driver)
        registrar_evidencias(driver, docente)
        registrar_evaluacion(driver, docente)


if __name__ == "__main__":
    EvaluadorDocente().ejecutar()
