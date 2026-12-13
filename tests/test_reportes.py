import csv
from pathlib import Path

from simat.consolidado import Estudiante
from simat.reportes import (
    agregar_coincidencias_csv,
    leer_identificaciones_coincidencias,
)


def leer_csv(ruta: Path) -> list[list[str]]:
    with ruta.open(encoding="utf-8-sig", newline="") as archivo:
        return list(csv.reader(archivo))


def test_agregar_crea_csv_con_encabezado(tmp_path: Path) -> None:
    ruta = agregar_coincidencias_csv(
        tmp_path / "coincidencias.csv",
        [Estudiante("1068", "UNO, DOS", "0-ALM", "Reprobado")],
    )

    assert ruta.read_bytes().startswith(b"\xef\xbb\xbf")
    assert leer_csv(ruta) == [
        ["Identificación", "Estudiante", "Grupo"],
        ["1068", "UNO, DOS", "0-ALM"],
    ]


def test_agregar_conserva_existentes_y_evita_duplicados(
    tmp_path: Path,
) -> None:
    ruta = tmp_path / "coincidencias.csv"
    agregar_coincidencias_csv(
        ruta, [Estudiante("1068", "UNO", "0-ALM", "Reprobado")]
    )

    agregar_coincidencias_csv(
        ruta,
        [
            Estudiante("1068", "UNO REPETIDO", "0-ALM", "Reprobado"),
            Estudiante("1070", "DOS", "0-COM", "Reprobado"),
            Estudiante("1070", "DOS REPETIDO", "0-COM", "Reprobado"),
        ],
    )

    assert leer_csv(ruta) == [
        ["Identificación", "Estudiante", "Grupo"],
        ["1068", "UNO", "0-ALM"],
        ["1070", "DOS", "0-COM"],
    ]


def test_leer_identificaciones_ignora_encabezado_y_vacias(
    tmp_path: Path,
) -> None:
    ruta = tmp_path / "coincidencias.csv"
    ruta.write_text(
        "\ufeffIdentificación,Estudiante,Grupo\n"
        "1068,UNO,0-ALM\n"
        ",,\n"
        "1070,DOS,0-COM\n",
        encoding="utf-8",
    )

    assert leer_identificaciones_coincidencias(ruta) == {"1068", "1070"}


def test_leer_identificaciones_sin_archivo(tmp_path: Path) -> None:
    assert (
        leer_identificaciones_coincidencias(tmp_path / "no_existe.csv")
        == set()
    )


def test_agregar_sin_estudiantes_crea_encabezado(tmp_path: Path) -> None:
    ruta = agregar_coincidencias_csv(tmp_path / "vacio.csv", [])

    assert leer_csv(ruta) == [["Identificación", "Estudiante", "Grupo"]]
