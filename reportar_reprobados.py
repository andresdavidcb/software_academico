"""Automatización de inicio de sesión y navegación en SIMAT con Selenium.

Las credenciales y la URL se leen desde el archivo `.env`.
"""

import os
import sys
import time
import unicodedata
from collections.abc import Callable
from pathlib import Path

from dotenv import load_dotenv
from selenium import webdriver
from selenium.common.exceptions import TimeoutException, WebDriverException
from selenium.webdriver.common.by import By
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import WebDriverWait

from simat.consolidado import (
    RUTA_CONSOLIDADO,
    Estudiante,
    leer_reprobados,
)
from simat.reportes import (
    RUTA_COINCIDENCIAS,
    agregar_coincidencias_csv,
    leer_identificaciones_coincidencias,
)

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


def obtener_credenciales() -> tuple[str, str, str]:
    """Carga la URL y las credenciales desde `.env`.

    Devuelve una tupla ``(url, usuario, contrasena)``.
    """
    load_dotenv()

    url = os.getenv("SIMAT_URL", "").strip()
    usuario = os.getenv("SIMAT_USUARIO", "").strip()
    contrasena = os.getenv("SIMAT_CONTRASENA", "")

    valores = {
        "SIMAT_URL": url,
        "SIMAT_USUARIO": usuario,
        "SIMAT_CONTRASENA": contrasena,
    }
    faltantes = [nombre for nombre, valor in valores.items() if not valor]
    if faltantes:
        sys.exit(
            "Faltan variables en el archivo .env: " + ", ".join(faltantes)
        )

    return url, usuario, contrasena


def _normalizar(texto: str) -> str:
    """Pasa el texto a minúsculas, sin tildes y con espacios simples."""
    texto = " ".join(texto.split())
    return "".join(
        caracter
        for caracter in unicodedata.normalize("NFD", texto.lower())
        if unicodedata.category(caracter) != "Mn"
    )


def _esperar_elemento_por_texto(
    driver: webdriver.Chrome,
    selector: tuple[str, str],
    texto: str,
    exacto: bool = False,
):
    """Espera un elemento visible cuyo texto coincida (sin tildes)."""
    buscado = _normalizar(texto)

    def buscar(d: webdriver.Chrome):
        for elemento in d.find_elements(*selector):
            contenido = _normalizar(
                elemento.get_attribute("textContent") or ""
            )
            coincide = contenido == buscado if exacto else buscado in contenido
            if coincide and elemento.is_displayed() and elemento.is_enabled():
                return elemento
        return False

    return WebDriverWait(driver, TIMEOUT).until(buscar)


def iniciar_sesion(
    driver: webdriver.Chrome, url: str, usuario: str, contrasena: str
) -> bool:
    """Completa el formulario de login y envía el formulario.

    Devuelve ``True`` si el formulario desapareció, señal de login correcto.
    """
    driver.get(url)
    wait = WebDriverWait(driver, TIMEOUT)

    campo_usuario = wait.until(
        EC.visibility_of_element_located(SELECTOR_USUARIO)
    )
    campo_usuario.clear()
    campo_usuario.send_keys(usuario)

    campo_contrasena = wait.until(
        EC.visibility_of_element_located(SELECTOR_CONTRASENA)
    )
    campo_contrasena.clear()
    campo_contrasena.send_keys(contrasena)

    boton_entrar = wait.until(
        EC.element_to_be_clickable(SELECTOR_BOTON_ENTRAR)
    )
    boton_entrar.click()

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

    WebDriverWait(driver, TIMEOUT).until(
        lambda d: d.execute_script("return document.readyState") == "complete"
    )
    print(
        f"Sesión iniciada. URL actual: {driver.current_url} "
        f"| Título: {driver.title}"
    )
    return True


def navegar_a_reportar_reprobados(driver: webdriver.Chrome) -> None:
    """Entra al módulo Matrícula y abre el submenú Registrar Reprobados."""
    menu_matriculas = _esperar_elemento_por_texto(
        driver, SELECTOR_MENUS, "matricula", exacto=True
    )
    menu_matriculas.click()
    print("Menú Matrícula abierto.")

    def buscar_reprobados(d: webdriver.Chrome):
        for elemento in d.find_elements(*SELECTOR_ENLACES):
            contenido = _normalizar(
                elemento.get_attribute("textContent") or ""
            )
            if (
                "reprobad" in contenido
                and "anular" not in contenido
                and elemento.is_displayed()
                and elemento.is_enabled()
            ):
                return elemento
        return False

    enlace_reprobados = WebDriverWait(driver, TIMEOUT).until(
        buscar_reprobados
    )
    enlace_reprobados.click()
    print(
        f"Submenú Reprobados abierto. URL: {driver.current_url} "
        f"| Título: {driver.title}"
    )

    boton_buscar = WebDriverWait(driver, TIMEOUT).until(
        EC.element_to_be_clickable(SELECTOR_BUSCAR_INSTITUCIONES)
    )
    boton_buscar.click()
    print("Búsqueda de instituciones ejecutada.")

    casilla_institucion = WebDriverWait(driver, TIMEOUT).until(
        EC.element_to_be_clickable(SELECTOR_CASILLA_INSTITUCION)
    )
    casilla_institucion.click()
    WebDriverWait(driver, TIMEOUT).until(
        lambda d: d.execute_script("return document.readyState") == "complete"
    )
    print(f"Institución seleccionada. URL: {driver.current_url}")


def _esperar_carga_completa(driver: webdriver.Chrome) -> None:
    """Espera a que el documento actual termine de cargar."""
    WebDriverWait(driver, TIMEOUT).until(
        lambda d: d.execute_script("return document.readyState") == "complete"
    )


def _esperar_dom_estable(
    driver: webdriver.Chrome, timeout: int = 10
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
            alerta = _aceptar_alerta_si_existe(driver, espera=0)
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


def _es_checkbox_reprobar(checkbox) -> bool:
    """Determina si una casilla pertenece a la columna "Reprobar"."""
    tipo = (checkbox.get_attribute("type") or "").strip().lower()
    if tipo != "checkbox":
        return False

    atributos = " ".join(
        checkbox.get_attribute(nombre) or ""
        for nombre in ("name", "id", "value", "title", "aria-label")
    )
    if "reprobar" in _normalizar(atributos):
        return True

    try:
        fila = checkbox.find_element(By.XPATH, "./ancestor::tr[1]")
        if "reprobar" in _normalizar(fila.text):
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
        if "reprobar" in _normalizar(celdas_encabezado[posicion].text):
            return True
    return False


def _marcar_checkbox(driver: webdriver.Chrome, checkbox) -> None:
    """Marca la casilla y espera a que el portal se estabilice."""
    if checkbox.is_selected():
        return
    driver.execute_script(
        "arguments[0].scrollIntoView({block: 'center'});", checkbox
    )
    try:
        checkbox.click()
    except WebDriverException:
        driver.execute_script("arguments[0].click();", checkbox)
    _esperar_dom_estable(driver)


def seleccionar_checkbox_reprobar(
    driver: webdriver.Chrome, documento: str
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

    def texto_fila(checkbox) -> str:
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


def _aceptar_alerta_si_existe(
    driver: webdriver.Chrome, espera: float = 2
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


def guardar_reprobado(driver: webdriver.Chrome) -> None:
    """Hace clic en el botón Guardar y espera el resultado del portal."""
    boton = WebDriverWait(driver, TIMEOUT).until(
        EC.element_to_be_clickable(SELECTOR_BOTON_GUARDAR)
    )
    driver.execute_script(
        "arguments[0].scrollIntoView({block: 'center'});", boton
    )
    boton.click()

    # Puede aparecer una confirmación inmediata antes de guardar.
    alerta = _aceptar_alerta_si_existe(driver, espera=0)
    if alerta:
        print(f"Alerta del portal al guardar: {alerta}")

    # El guardado puede recargar la página o actualizar una zona por AJAX.
    try:
        WebDriverWait(driver, 10).until(EC.staleness_of(boton))
    except TimeoutException:
        pass

    try:
        _esperar_carga_completa(driver)
    except WebDriverException:
        pass
    _esperar_dom_estable(driver)


def buscar_y_marcar(driver: webdriver.Chrome, documento: str) -> bool:
    """Busca el documento y marca "Reprobar" solo si hay resultados."""
    alerta = _aceptar_alerta_si_existe(driver, espera=0)
    if alerta:
        print(f"Alerta pendiente del portal: {alerta}")

    campo = WebDriverWait(driver, TIMEOUT).until(
        EC.element_to_be_clickable(SELECTOR_CAMPO_DOCUMENTO)
    )
    campo.clear()
    campo.send_keys(documento)

    boton = WebDriverWait(driver, TIMEOUT).until(
        EC.element_to_be_clickable(SELECTOR_BOTON_BUSCAR_ESTUDIANTE)
    )
    boton.click()

    # La búsqueda puede recargar la página o actualizar solo una zona por
    # AJAX (Tapestry). Se espera a que el HTML vuelva a quedar estable.
    try:
        WebDriverWait(driver, 10).until(EC.staleness_of(campo))
    except TimeoutException:
        pass
    _esperar_carga_completa(driver)
    _esperar_dom_estable(driver)

    if not seleccionar_checkbox_reprobar(driver, documento):
        return False
    guardar_reprobado(driver)
    return True


def procesar_reprobados(
    driver: webdriver.Chrome,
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


class ReportadorReprobados:
    """Orquesta el proceso de reportar reprobados en el portal.

    Encapsula la lectura de pendientes, el ciclo de búsqueda y guardado en
    Selenium, y la actualización incremental del CSV de coincidencias.
    """

    def __init__(
        self,
        ruta_consolidado: str | Path = RUTA_CONSOLIDADO,
        ruta_csv: str | Path = RUTA_COINCIDENCIAS,
    ) -> None:
        self.ruta_consolidado = Path(ruta_consolidado)
        self.ruta_csv = Path(ruta_csv)

    def ejecutar(self, esperar_enter: bool = True) -> None:
        """Ejecuta el ciclo completo del reporte.

        ``esperar_enter=False`` permite llamarlo desde una interfaz
        gráfica, donde no se debe bloquear esperando una tecla.
        """
        url, usuario, contrasena = obtener_credenciales()

        try:
            estudiantes = leer_reprobados(self.ruta_consolidado)
            ya_registrados = leer_identificaciones_coincidencias(
                self.ruta_csv
            )
        except (OSError, ValueError) as error:
            sys.exit(str(error))

        pendientes = [
            estudiante
            for estudiante in estudiantes
            if estudiante.identificacion not in ya_registrados
        ]
        print(
            f"Reprobados en el consolidado: {len(estudiantes)} | "
            f"Ya en el CSV: {len(estudiantes) - len(pendientes)} | "
            f"Por buscar: {len(pendientes)}"
        )
        if not pendientes:
            print("No hay estudiantes reprobados nuevos por buscar.")
            return

        try:
            driver = webdriver.Chrome()
        except WebDriverException as error:
            sys.exit(f"No se pudo iniciar Chrome: {error}")

        try:
            if iniciar_sesion(driver, url, usuario, contrasena):
                navegar_a_reportar_reprobados(driver)
                procesar_reprobados(
                    driver, pendientes, al_encontrar=self._registrar
                )
            else:
                print("No se continuará con la navegación.")
            if esperar_enter:
                input("Presiona Enter para cerrar el navegador...")
        finally:
            driver.quit()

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
    ReportadorReprobados().ejecutar()


if __name__ == "__main__":
    main()
