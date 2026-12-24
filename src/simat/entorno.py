"""Carga del archivo ``.env`` compatible con el ejecutable de EduSync.

Cuando la aplicación se distribuye con PyInstaller, el directorio de trabajo
puede no coincidir con el directorio donde está ``EduSync.exe``. Esta función
busca ``.env`` junto al ejecutable antes de recurrir al directorio actual.
"""

from __future__ import annotations

import sys
from pathlib import Path

from dotenv import load_dotenv


def cargar_env() -> Path | None:
    """Carga variables de entorno desde ``.env`` y devuelve la ruta usada."""
    if getattr(sys, "frozen", False):
        base = Path(sys.executable).resolve().parent
        candidatos = [base / ".env", Path.cwd() / ".env"]
    else:
        raiz = Path(__file__).resolve().parents[2]
        candidatos = [raiz / ".env", Path.cwd() / ".env"]

    for ruta in candidatos:
        if ruta.is_file():
            load_dotenv(dotenv_path=ruta, override=False)
            return ruta

    load_dotenv(override=False)
    return None
