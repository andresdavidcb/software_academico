"""Lectura y actualización del reporte de coincidencias."""

from __future__ import annotations

import csv
from pathlib import Path

from simat.consolidado import Estudiante

RUTA_COINCIDENCIAS = (
    Path("consolidados") / "Estudiantes_Reprobados_Coincidencias.csv"
)
ENCABEZADO = ("Identificación", "Estudiante", "Grupo")


def _leer_filas(ruta: Path) -> tuple[list[str], list[list[str]]]:
    """Devuelve ``(encabezado, filas)`` del CSV, o valores vacíos."""
    if not ruta.is_file():
        return list(ENCABEZADO), []

    with ruta.open("r", encoding="utf-8-sig", newline="") as archivo:
        filas = [
            fila
            for fila in csv.reader(archivo)
            if any(valor.strip() for valor in fila)
        ]

    if not filas:
        return list(ENCABEZADO), []
    if filas[0] and "identificaci" in filas[0][0].strip().lower():
        return filas[0], filas[1:]
    return list(ENCABEZADO), filas


def leer_identificaciones_coincidencias(
    ruta: str | Path = RUTA_COINCIDENCIAS,
) -> set[str]:
    """Devuelve las identificaciones que ya están en el CSV."""
    _, filas = _leer_filas(Path(ruta))
    return {
        fila[0].strip() for fila in filas if fila and fila[0].strip()
    }


def agregar_coincidencias_csv(
    ruta: str | Path, estudiantes: list[Estudiante]
) -> Path:
    """Agrega al CSV los estudiantes que aún no estén registrados.

    Conserva las filas existentes y evita duplicados por identificación.
    Si el archivo no existe, lo crea con su encabezado.
    """
    ruta = Path(ruta)
    encabezado, filas = _leer_filas(ruta)
    registrados = {
        fila[0].strip() for fila in filas if fila and fila[0].strip()
    }

    for estudiante in estudiantes:
        if estudiante.identificacion in registrados:
            continue
        registrados.add(estudiante.identificacion)
        filas.append(
            [
                estudiante.identificacion,
                estudiante.nombre,
                estudiante.grupo,
            ]
        )

    ruta.parent.mkdir(parents=True, exist_ok=True)
    with ruta.open("w", encoding="utf-8-sig", newline="") as archivo:
        escritor = csv.writer(archivo)
        escritor.writerow(encabezado)
        escritor.writerows(filas)
    return ruta
