"""Lectura del consolidado de estudiantes en Excel.

El archivo `Estudiantes_Consolidado_Final.xlsx` contiene una fila por
estudiante con su identificación, datos académicos y situación. Este módulo
se encarga de leerlo y de filtrar los estudiantes reprobados.
"""

from __future__ import annotations

import unicodedata
from dataclasses import dataclass
from pathlib import Path

from openpyxl import load_workbook

RUTA_CONSOLIDADO = (
    Path("consolidados") / "Estudiantes_Consolidado_Final.xlsx"
)

COLUMNA_IDENTIFICACION = "Identificación"
COLUMNA_ESTUDIANTE = "Estudiante"
COLUMNA_GRUPO = "Grupo"
COLUMNA_SITUACION = "Situación Académica"
SITUACION_REPROBADO = "Reprobado"


@dataclass(frozen=True)
class Estudiante:
    """Datos mínimos de un estudiante leídos del consolidado."""

    identificacion: str
    nombre: str
    grupo: str
    situacion: str


def _normalizar(texto: object) -> str:
    """Pasa el texto a minúsculas, sin tildes y con espacios simples."""
    if texto is None:
        return ""
    limpio = " ".join(str(texto).split())
    return "".join(
        caracter
        for caracter in unicodedata.normalize("NFD", limpio.lower())
        if unicodedata.category(caracter) != "Mn"
    )


def _texto_documento(valor: object) -> str:
    """Convierte una celda de identificación en un documento sin decimales."""
    if valor is None:
        return ""
    if isinstance(valor, float) and valor.is_integer():
        return str(int(valor))
    return str(valor).strip()


def _indice(
    encabezado: dict[str, int], nombre: str, obligatorio: bool
) -> int | None:
    indice = encabezado.get(_normalizar(nombre))
    if indice is None and obligatorio:
        raise ValueError(
            "El consolidado no tiene la columna obligatoria "
            f"'{nombre}'. Columnas encontradas: "
            + ", ".join(sorted(encabezado))
        )
    return indice


def _valor(fila: tuple[object, ...], indice: int | None) -> object:
    if indice is None or indice >= len(fila):
        return None
    return fila[indice]


def leer_estudiantes(
    ruta: str | Path = RUTA_CONSOLIDADO,
) -> list[Estudiante]:
    """Lee todos los estudiantes del consolidado.

    Las identificaciones vacías o repetidas se descartan para no buscar dos
    veces al mismo estudiante en el portal.
    """
    ruta = Path(ruta)
    if not ruta.is_file():
        raise FileNotFoundError(f"No existe el consolidado: {ruta}")

    libro = load_workbook(ruta, read_only=True, data_only=True)
    try:
        filas = libro.active.iter_rows(values_only=True)
        encabezado_fila = next(filas, None)
        if encabezado_fila is None:
            return []

        encabezado = {
            _normalizar(nombre): posicion
            for posicion, nombre in enumerate(encabezado_fila)
        }
        indice_identificacion = _indice(
            encabezado, COLUMNA_IDENTIFICACION, obligatorio=True
        )
        indice_situacion = _indice(
            encabezado, COLUMNA_SITUACION, obligatorio=True
        )
        indice_nombre = _indice(
            encabezado, COLUMNA_ESTUDIANTE, obligatorio=False
        )
        indice_grupo = _indice(encabezado, COLUMNA_GRUPO, obligatorio=False)

        estudiantes: list[Estudiante] = []
        vistos: set[str] = set()
        for fila in filas:
            identificacion = _texto_documento(
                _valor(fila, indice_identificacion)
            )
            if not identificacion or identificacion in vistos:
                continue
            vistos.add(identificacion)
            estudiantes.append(
                Estudiante(
                    identificacion=identificacion,
                    nombre=str(_valor(fila, indice_nombre) or "").strip(),
                    grupo=str(_valor(fila, indice_grupo) or "").strip(),
                    situacion=str(
                        _valor(fila, indice_situacion) or ""
                    ).strip(),
                )
            )
        return estudiantes
    finally:
        libro.close()


def leer_reprobados(
    ruta: str | Path = RUTA_CONSOLIDADO,
) -> list[Estudiante]:
    """Devuelve solo los estudiantes cuya situación es "Reprobado"."""
    buscada = _normalizar(SITUACION_REPROBADO)
    return [
        estudiante
        for estudiante in leer_estudiantes(ruta)
        if _normalizar(estudiante.situacion) == buscada
    ]
