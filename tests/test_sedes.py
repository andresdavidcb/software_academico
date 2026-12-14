from pathlib import Path

import pytest

from simat.sedes import Sede, buscar_sede, leer_sedes


def test_leer_sedes_normaliza_encabezado_y_quita_duplicados(
    tmp_path: Path,
) -> None:
    ruta = tmp_path / "sedes.csv"
    ruta.write_text(
        "\ufeffCódigo,Nombre\n"
        "PRE,Preescolar\n"
        "ALM,Almacén\n"
        "PRE,Repetida\n"
        ",Sin código\n"
        ",,\n",
        encoding="utf-8",
    )

    assert leer_sedes(ruta) == [
        Sede("PRE", "Preescolar"),
        Sede("ALM", "Almacén"),
    ]


def test_leer_sedes_acepta_punto_y_coma(tmp_path: Path) -> None:
    ruta = tmp_path / "sedes.csv"
    ruta.write_text(
        "codigo;nombre\nR3;Rural Tres\n",
        encoding="utf-8",
    )

    assert leer_sedes(ruta) == [Sede("R3", "Rural Tres")]


def test_leer_sedes_columnas_alternativas(tmp_path: Path) -> None:
    ruta = tmp_path / "sedes.csv"
    ruta.write_text(
        "ID,Nombre Sede\n1,Sede Uno\n",
        encoding="utf-8",
    )

    assert leer_sedes(ruta) == [Sede("1", "Sede Uno")]


def test_leer_sedes_archivo_inexistente(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        leer_sedes(tmp_path / "no_existe.csv")


def test_leer_sedes_sin_columnas_obligatorias(tmp_path: Path) -> None:
    ruta = tmp_path / "sedes.csv"
    ruta.write_text("municipio,direccion\nCali,Calle 1\n", encoding="utf-8")

    with pytest.raises(ValueError, match="código"):
        leer_sedes(ruta)


def test_leer_sedes_archivo_vacio(tmp_path: Path) -> None:
    ruta = tmp_path / "sedes.csv"
    ruta.write_text("", encoding="utf-8")

    assert leer_sedes(ruta) == []


def test_buscar_sede_ignora_mayusculas_y_tildes() -> None:
    sedes = [Sede("PRE", "Preescolar"), Sede("ALM", "Almacén")]

    assert buscar_sede(sedes, " pre ") == sedes[0]
    assert buscar_sede(sedes, "alm") == sedes[1]
    assert buscar_sede(sedes, "no-existe") is None
