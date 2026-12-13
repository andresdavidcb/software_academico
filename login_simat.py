"""Compatibilidad: ejecuta el reporte de reprobados.

Este archivo se conserva para no romper invocaciones anteriores. Toda la
lógica vive en ``reportar_reprobados.py`` y en el paquete ``simat``, así que
no se duplica aquí.

Uso recomendado: ``python main.py`` (interfaz) o
``python reportar_reprobados.py`` (consola).
"""

from reportar_reprobados import main

if __name__ == "__main__":
    main()
