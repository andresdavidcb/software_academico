"""Punto de entrada del proyecto: abre la interfaz gráfica."""

import sys

from autotest import ejecutar_autotest
from interfaz import InterfazReporte


def main() -> int:
    codigo = ejecutar_autotest(sys.argv[1:])
    if codigo is not None:
        return codigo
    InterfazReporte().mainloop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
