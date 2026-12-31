"""Evaluación docente en el portal Humano en línea.

Recorre los docentes del Excel de evaluaciones: busca a cada uno en la evaluación del
último año y registra las evidencias que falten. La evaluación está pendiente
(``registrar_evaluacion``).

Si el portal pide un captcha, el proceso espera a que la persona lo resuelva en Chrome;
nunca intenta resolverlo ni evitarlo.
"""

from __future__ import annotations

import os
import re
import time
from collections.abc import Callable
from datetime import date

from selenium.common.exceptions import (
    NoSuchElementException,
    StaleElementReferenceException,
    TimeoutException,
)
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.remote.webdriver import WebDriver
from selenium.webdriver.remote.webelement import WebElement
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import Select, WebDriverWait

from modelo_procesos import registrar_error
from simat.entorno import cargar_env
from simat.evaluaciones import DocenteEvaluado, leer_docentes
from simat.proceso import ProcesoError
from simat.sesion import (
    Credenciales,
    abrir_navegador,
    aceptar_alerta_si_existe,
    escribir,
    esperar_carga_completa,
    hacer_clic,
)
from simat.texto import normalizar

TIMEOUT = 30
# Con la página ya en reposo, margen para que aparezca la fila del docente.
TIMEOUT_RESULTADO = 8
# Con la página ya en reposo, margen para que Nuevo muestre el formulario.
TIMEOUT_FORMULARIO = 8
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
BOTONES_ENVIO = (By.CSS_SELECTOR, '[type="submit"]')
# El número de fila (ctl03) cambia según el resultado; se elige la fila del docente.
BOTONES_EVIDENCIA = (
    By.XPATH,
    '//*[starts-with(@id, "ctl12_dgEvaluacionEmpleadoFlt_ctl") and contains(@id, "_cmdEvidencia")]',
)

ENLACE_NUEVA_EVIDENCIA = (By.XPATH, '//*[@id="ctl12_lkbNuevo"]')
CASILLA_CONTINUAR = (By.ID, "ctl12_chkContinuarInsertando")
CAMPO_EVIDENCIA = (By.XPATH, '//*[@id="ctl12_txtEvidencia"]')
CAMPO_FECHA = (By.XPATH, '//*[@id="ctl12_txtFechaInclusion"]')
BOTON_ACEPTAR = (By.XPATH, '//*[@id="ctl12_btnAceptar"]')
FORMATO_FECHA = "%d/%m/%Y"
# Fija y no la de hoy: el portal solo acepta fechas dentro del periodo evaluado.
# Hay que cambiarla cada año.
FECHA_INCLUSION = date(2026, 11, 30)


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


# beforeunload avisa que la página ya se está yendo, aunque la siguiente aún no llegue.
_VIGILAR_SALIDA = """
if (window.edusyncSaliendo === undefined) {
    window.edusyncSaliendo = false;
    window.addEventListener('beforeunload', function () { window.edusyncSaliendo = true; });
}
"""
_EN_REPOSO = """
var parcial = window.Sys && Sys.WebForms && Sys.WebForms.PageRequestManager
    && Sys.WebForms.PageRequestManager.getInstance().get_isInAsyncPostBack();
return document.readyState === 'complete' && !window.edusyncSaliendo && !parcial
    && !(window.jQuery && jQuery.active);
"""


def _esperar_reposo(driver: WebDriver) -> None:
    """Espera a que la página termine de cargar y no tenga peticiones en curso.

    Exige dos lecturas seguidas: una recarga puede empezar un instante después del clic.
    """
    seguidas = 0

    def en_reposo(d: WebDriver) -> bool:
        nonlocal seguidas
        seguidas = seguidas + 1 if d.execute_script(_EN_REPOSO) else 0
        return seguidas >= 2

    time.sleep(0.2)
    WebDriverWait(driver, TIMEOUT, poll_frequency=0.3).until(en_reposo)


def _actuar_y_esperar(driver: WebDriver, accion: Callable[[], None]) -> None:
    """Ejecuta ``accion`` y espera la recarga (completa o parcial) que provoque."""
    driver.execute_script(_VIGILAR_SALIDA)
    ventanas = set(driver.window_handles)
    accion()
    nuevas = set(driver.window_handles) - ventanas
    if nuevas:
        driver.switch_to.window(nuevas.pop())
    _esperar_reposo(driver)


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
            _actuar_y_esperar(driver, lambda: lista.select_by_index(indice))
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


def _boton_buscar(driver: WebDriver, alternativo: bool) -> WebElement | None:
    """Botón Buscar por su id o, como alternativa, por ``type="submit"``.

    El alternativo debe decir «buscar» aunque sea el único de la página: mientras carga,
    el único visible podría ser guardar o eliminar.
    """
    por_id = [b for b in driver.find_elements(*BOTON_BUSCAR) if b.is_displayed()]
    envios = [b for b in driver.find_elements(*BOTONES_ENVIO) if b.is_displayed()]
    candidatos = [
        b
        for b in envios
        if "buscar"
        in " ".join(
            [b.text] + [b.get_attribute(a) or "" for a in ("value", "id", "name", "title")]
        ).lower()
    ]
    orden = candidatos + por_id if alternativo else por_id + candidatos
    return next((b for b in orden if b.is_enabled()), None)


def _buscar_docente(driver: WebDriver, documento: str, alternativo: bool) -> None:
    campo = _esperar_elemento(
        driver, CAMPO_EMPLEADO, "No se encontró el campo Empleado en Humano en línea."
    )
    hacer_clic(driver, campo)
    escribir(campo, documento)
    # Salir del campo puede recargar la página. Si eso ocurriera al pulsar Buscar, el clic
    # se perdería: se provoca antes y se espera.
    _actuar_y_esperar(driver, lambda: campo.send_keys(Keys.TAB))
    try:
        buscar = WebDriverWait(
            driver, TIMEOUT, ignored_exceptions=[StaleElementReferenceException]
        ).until(lambda d: _boton_buscar(d, alternativo))
    except TimeoutException as error:
        raise ProcesoError("No se encontró el botón Buscar en Humano en línea.") from error
    _actuar_y_esperar(driver, lambda: hacer_clic(driver, buscar))


def _diagnostico_busqueda(driver: WebDriver) -> str:
    """Estado de la página para el registro de errores, sin datos personales."""
    return str(
        driver.execute_script(
            """var c = document.getElementById('ctl12_txtCodEmpleado');
            return JSON.stringify({
                campo: c && {largo: c.value.length, onchange: c.getAttribute('onchange')},
                envios: Array.from(document.querySelectorAll('[type=submit]')).slice(0, 15)
                    .map(function (b) { return [b.id, b.getAttribute('onclick')]; }),
                filas: document.querySelectorAll('[id*=dgEvaluacionEmpleado] tr').length,
                marcos: document.querySelectorAll('iframe').length
            });"""
        )
    )


def abrir_evidencias(driver: WebDriver, docente: DocenteEvaluado) -> None:
    """Busca al docente y abre sus evidencias; nunca abre las de otra persona."""
    boton = None
    for alternativo in (False, True):
        try:
            _buscar_docente(driver, docente.documento, alternativo)
            boton = WebDriverWait(
                driver, TIMEOUT_RESULTADO, ignored_exceptions=[StaleElementReferenceException]
            ).until(lambda d: _boton_evidencia(d, docente.documento))
            break
        except (TimeoutException, StaleElementReferenceException):
            continue
    if boton is None:
        raise ProcesoError(
            "La búsqueda mostró resultados, pero ninguno con ese documento."
            if driver.find_elements(*BOTONES_EVIDENCIA)
            else "No aparece en la evaluación seleccionada."
        ) from RuntimeError(_diagnostico_busqueda(driver))
    try:
        _actuar_y_esperar(driver, lambda: hacer_clic(driver, boton))
    except TimeoutException as error:
        raise ProcesoError("Humano en línea no abrió las evidencias.") from error


def _formulario_abierto(driver: WebDriver) -> bool:
    """True si está el formulario de evidencia.

    No basta con ver el campo Evidencia: la lista tiene otro con el mismo identificador.
    La casilla solo se busca, sin exigir que se vea, porque puede estar oculta por el diseño.
    """
    return bool(driver.find_elements(*CASILLA_CONTINUAR)) and any(
        b.is_displayed() for b in driver.find_elements(*BOTON_ACEPTAR)
    )


def _diagnostico_controles(driver: WebDriver) -> str:
    """Controles de la página para el registro de errores, sin los datos escritos."""
    return str(
        driver.execute_script(
            """return JSON.stringify({titulo: document.title,
                marcos: document.querySelectorAll('iframe').length,
                controles: Array.from(document.querySelectorAll(
                    'a[id^=ctl], input[id^=ctl], select[id^=ctl], textarea[id^=ctl], button'))
                    .slice(0, 60)
                    .map(function (e) { return e.id + (e.offsetParent ? '' : ' (oculto)'); })});"""
        )
    )


def abrir_nueva_evidencia(driver: WebDriver) -> None:
    """Pulsa Nuevo hasta que se abra el formulario de evidencia; no guarda nada."""
    for _intento in range(3):
        nuevo = _esperar_elemento(
            driver, ENLACE_NUEVA_EVIDENCIA, "No se encontró el botón Nuevo en Evidencias."
        )
        try:
            _actuar_y_esperar(driver, lambda: hacer_clic(driver, nuevo))
            WebDriverWait(
                driver,
                TIMEOUT_FORMULARIO,
                ignored_exceptions=[StaleElementReferenceException],
            ).until(_formulario_abierto)
            return
        except TimeoutException:
            continue
    raise ProcesoError(
        "Se pulsó Nuevo, pero Humano en línea no abrió el formulario de evidencia."
    ) from RuntimeError(_diagnostico_controles(driver))


class RegistroNoConfirmado(ProcesoError):
    """No se pudo confirmar lo guardado: seguir podría repetir el error en cada docente."""


def _abrir_pagina(driver: WebDriver, numero: int) -> bool:
    """Abre esa página de la tabla; False si no hay un enlace con ese número."""
    for enlace in driver.find_elements(
        By.XPATH,
        f'//table//a[contains(@href, "__doPostBack") and normalize-space()="{numero}"]',
    ):
        if enlace.is_displayed():
            _actuar_y_esperar(driver, lambda: hacer_clic(driver, enlace))
            return True
    return False


def leer_evidencias_registradas(driver: WebDriver) -> set[str]:
    """Textos (normalizados) de las tablas de Evidencias, en todas sus páginas."""
    textos: set[str] = set()
    _abrir_pagina(driver, 1)  # tras guardar, la lista puede quedar en otra página
    pagina = 1
    while True:
        celdas = driver.execute_script(
            """return Array.from(document.querySelectorAll('td'))
                .filter(function (c) { return !c.querySelector('td'); })
                .map(function (c) { return c.textContent; });"""
        )
        textos |= {normalizar(c) for c in celdas}
        pagina += 1
        if not _abrir_pagina(driver, pagina):
            return textos


def _llenar(driver: WebDriver, selector: tuple[str, str], texto: str, nombre: str) -> None:
    """Escribe el texto y comprueba que el portal lo conservó completo."""
    campo = _esperar_elemento(driver, selector, f"No se encontró el campo {nombre}.")
    if campo.get_attribute("type") == "date":
        dia, mes, anio = texto.split("/")
        texto = f"{anio}-{mes}-{dia}"
        driver.execute_script("arguments[0].value = arguments[1];", campo, texto)
    else:
        escribir(campo, texto)
    _actuar_y_esperar(driver, lambda: campo.send_keys(Keys.TAB))
    quedo = driver.find_element(*selector).get_property("value") or ""
    if normalizar(quedo) != normalizar(texto):
        raise ProcesoError(
            f"Humano en línea no aceptó el campo {nombre}: se escribió «{texto}» y quedó «{quedo}»."
        )


def _guardar_evidencia(
    driver: WebDriver, texto: str, fecha: date, *, continuar: bool
) -> None:
    """Guarda una evidencia; con ``continuar`` el portal deja el formulario abierto."""
    if not _formulario_abierto(driver):
        abrir_nueva_evidencia(driver)
    casilla = driver.find_element(*CASILLA_CONTINUAR)
    if casilla.is_selected() != continuar:
        _actuar_y_esperar(driver, lambda: hacer_clic(driver, casilla))
    _llenar(driver, CAMPO_EVIDENCIA, texto, "Evidencia")
    _llenar(driver, CAMPO_FECHA, fecha.strftime(FORMATO_FECHA), "Fecha de inclusión")

    aceptar = _esperar_elemento(driver, BOTON_ACEPTAR, "No se encontró el botón Aceptar.")

    def pulsar() -> None:
        hacer_clic(driver, aceptar)
        aviso = aceptar_alerta_si_existe(driver, espera=0.5)
        if aviso:
            print(f"  Aviso del portal: {aviso}")

    _actuar_y_esperar(driver, pulsar)


def registrar_evidencias(driver: WebDriver, docente: DocenteEvaluado) -> None:
    """Registra las evidencias que falten, desde la lista de Evidencias del docente.

    Omite las que el portal ya muestra. Las guarda seguidas en el mismo formulario; la
    última se guarda sin «Continuar insertando» para que el portal vuelva a la lista, donde
    se confirma el resultado.
    """
    if not docente.evidencias:
        raise ProcesoError("No tiene evidencias en el Excel.")
    registradas = leer_evidencias_registradas(driver)
    pendientes = [e for e in docente.evidencias if normalizar(e) not in registradas]
    print(f"  Evidencias: {len(docente.evidencias)}, por registrar: {len(pendientes)}")
    if not pendientes:
        return
    for numero, texto in enumerate(pendientes, start=1):
        _guardar_evidencia(
            driver, texto, FECHA_INCLUSION, continuar=numero < len(pendientes)
        )

    try:
        WebDriverWait(
            driver, TIMEOUT_FORMULARIO, ignored_exceptions=[StaleElementReferenceException]
        ).until(lambda d: not _formulario_abierto(d))
    except TimeoutException as error:
        raise RegistroNoConfirmado(
            "El formulario siguió abierto después de guardar la última evidencia. "
            "Revisa las evidencias en Humano en línea antes de ejecutar de nuevo."
        ) from error
    if not driver.find_elements(*ENLACE_NUEVA_EVIDENCIA):
        print("  El portal no volvió a la lista: no se pudo confirmar lo guardado.")
        return
    registradas = leer_evidencias_registradas(driver)
    faltan = [e for e in pendientes if normalizar(e) not in registradas]
    if len(faltan) == len(pendientes):
        raise RegistroNoConfirmado(
            "Se enviaron las evidencias, pero no aparecen en la lista del portal. "
            "Revísalas en Humano en línea antes de ejecutar de nuevo."
        )
    if faltan:
        raise ProcesoError(
            f"{len(faltan)} de {len(pendientes)} evidencias enviadas no aparecen en el portal."
        )
    print(f"  Evidencias confirmadas en el portal: {len(pendientes)}")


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
                self._procesar_docente(driver, docente, principal)
            except ProcesoError as error:
                print(f"  {error}")
                registrar_error(error)
                fallos.append(f"{docente.documento} {docente.nombre}".strip() + f": {error}")
                if isinstance(error, RegistroNoConfirmado):
                    break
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

    def _procesar_docente(
        self, driver: WebDriver, docente: DocenteEvaluado, principal: str
    ) -> None:
        """Evidencias y después evaluación, entrando una sola vez a cada una."""
        # Siempre por el menú y en la ventana principal, para partir de la misma página.
        for ventana in driver.window_handles:
            if ventana != principal:
                driver.switch_to.window(ventana)
                driver.close()
        driver.switch_to.window(principal)
        abrir_evaluacion_docentes(driver)
        seleccionar_ultima_evaluacion(driver)
        abrir_evidencias(driver, docente)
        registrar_evidencias(driver, docente)
        registrar_evaluacion(driver, docente)


if __name__ == "__main__":
    EvaluadorDocente().ejecutar()
