from pathlib import Path

import pytest
from openpyxl import Workbook

from simat.consolidado import leer_estudiantes, leer_reprobados

ENCABEZADO = [
    "Identificación",
    "Estudiante",
    "Nivel",
    "Grado",
    "Grupo",
    "Sede",
    "Situación Académica",
]


def crear_consolidado(
    ruta: Path, filas: list[tuple[object, ...]], encabezado=ENCABEZADO
) -> Path:
    libro = Workbook()
    hoja = libro.active
    hoja.append(encabezado)
    for fila in filas:
        hoja.append(fila)
    libro.save(ruta)
    return ruta


def test_leer_reprobados_filtra_normaliza_y_quita_duplicados(
    tmp_path: Path,
) -> None:
    ruta = crear_consolidado(
        tmp_path / "consolidado.xlsx",
        [
            ("1068", "UNO", "preescolar", "0", "0-ALM", "ALM", "Reprobado"),
            ("1069", "DOS", "preescolar", "0", "0-ALM", "ALM", "Promovido"),
            ("1070", "TRES", "preescolar", "0", "0-COM", "COM", "REPROBADO"),
            ("1071", "CUATRO", "preescolar", "0", "0-COM", "COM", "reprobado"),
            ("", "SIN DOC", "preescolar", "0", "0-COM", "COM", "Reprobado"),
            ("1068", "DUP", "preescolar", "0", "0-ALM", "ALM", "Reprobado"),
            (1068826312, "NUM", "preescolar", "0", "0-COM", "COM", "Reprobado"),
        ],
    )

    reprobados = leer_reprobados(ruta)

    assert [e.identificacion for e in reprobados] == [
        "1068",
        "1070",
        "1071",
        "1068826312",
    ]
    assert reprobados[0].nombre == "UNO"
    assert reprobados[0].grupo == "0-ALM"
    assert reprobados[0].situacion == "Reprobado"


def test_leer_estudiantes_sin_columna_obligatoria(tmp_path: Path) -> None:
    ruta = crear_consolidado(
        tmp_path / "sin_situacion.xlsx",
        [("1068", "UNO", "preescolar", "0", "0-ALM", "ALM")],
        encabezado=[
            "Identificación",
            "Estudiante",
            "Nivel",
            "Grado",
            "Grupo",
            "Sede",
        ],
    )

    with pytest.raises(ValueError, match="Situación Académica"):
        leer_estudiantes(ruta)


def test_leer_estudiantes_archivo_inexistente(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        leer_estudiantes(tmp_path / "no_existe.xlsx")
