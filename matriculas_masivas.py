"""Matrículas masivas en el portal SIMAT.

Por ahora reutiliza la sesión compartida (``simat.proceso`` y
``simat.sesion``): carga credenciales, abre Chrome, inicia sesión y deja el
punto de extensión ``procesar`` listo para implementar el flujo de matrícula.
"""

from __future__ import annotations

import sys

from selenium.webdriver.remote.webdriver import WebDriver

from simat.proceso import ProcesoSimat


class MatriculadorMasivo(ProcesoSimat):
    """Proceso de matrículas masivas (flujo en construcción)."""

    def procesar(self, driver: WebDriver) -> None:
        """Continúa con la navegación propia de matrículas masivas."""
        navegar_a_matriculas_masivas(driver)


def navegar_a_matriculas_masivas(driver: WebDriver) -> None:
    """Abre el módulo de matrículas masivas.

    Pendiente: definir en el portal el submenú de Matrícula y el formulario
    que se debe diligenciar. La sesión ya está iniciada cuando se llega aquí.
    """
    print(
        "Sesión iniciada. El flujo de matrículas masivas aún no está "
        "implementado."
    )


def main() -> None:
    """Punto de entrada para ejecución directa del módulo."""
    try:
        MatriculadorMasivo().ejecutar()
    except (OSError, ValueError, RuntimeError) as error:
        sys.exit(str(error))


if __name__ == "__main__":
    main()
