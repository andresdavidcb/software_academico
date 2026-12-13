"""Utilidades de texto compartidas por los módulos de la aplicación."""

from __future__ import annotations

import unicodedata


def normalizar(texto: object) -> str:
    """Pasa el texto a minúsculas, sin tildes y con espacios simples.

    Se usa para comparar textos del portal y del consolidado sin depender
    de mayúsculas, tildes o espacios repetidos.
    """
    if texto is None:
        return ""
    limpio = " ".join(str(texto).split())
    return "".join(
        caracter
        for caracter in unicodedata.normalize("NFD", limpio.lower())
        if unicodedata.category(caracter) != "Mn"
    )
