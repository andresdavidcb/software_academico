"""Plantilla común para los procesos que se ejecutan en SIMAT."""

from __future__ import annotations

from abc import ABC, abstractmethod
from pathlib import Path

from selenium.webdriver.remote.webdriver import WebDriver

from simat.sesion import (
    Credenciales,
    abrir_navegador,
    iniciar_sesion,
    obtener_credenciales,
)


class ProcesoError(RuntimeError):
    """Fallo cuyo mensaje se puede mostrar tal cual a la persona."""


class ProcesoSimat(ABC):
    """Base de los procesos que necesitan una sesión en SIMAT.

    ``ejecutar`` se encarga del ciclo de vida común: preparar los datos,
    cargar credenciales, abrir Chrome, iniciar sesión, delegar el trabajo a
    ``procesar`` y cerrar el navegador. Las subclases solo implementan el
    trabajo específico de cada proceso.
    """

    def __init__(
        self,
        credenciales: Credenciales | None = None,
        directorio_descarga: str | Path | None = None,
    ) -> None:
        self.credenciales = credenciales
        self.directorio_descarga = directorio_descarga

    def ejecutar(self, esperar_enter: bool = True) -> None:
        """Ejecuta el proceso completo.

        ``esperar_enter=False`` permite llamarlo desde una interfaz
        gráfica, donde no se debe bloquear esperando una tecla.
        """
        if not self.preparar():
            return

        credenciales = self.credenciales or obtener_credenciales()
        driver = abrir_navegador(self.directorio_descarga)
        try:
            if iniciar_sesion(driver, credenciales):
                self.procesar(driver)
            else:
                print("No se continuará con la navegación.")
            if esperar_enter:
                input("Presiona Enter para cerrar el navegador...")
        finally:
            driver.quit()

    def preparar(self) -> bool:
        """Carga los datos antes de abrir el navegador.

        Devuelve ``False`` para cancelar el proceso sin abrir Chrome.
        """
        return True

    @abstractmethod
    def procesar(self, driver: WebDriver) -> None:
        """Ejecuta el trabajo específico con la sesión ya iniciada."""
