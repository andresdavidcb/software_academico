"""Crea la plantilla CSV para asignaci?n de grupos."""

from __future__ import annotations

import csv
from pathlib import Path

RUTA_SEDES = Path("modelo") / "sedes.csv"
RUTA_PLANTILLA = Path("modelo") / "asignacion_grupo.csv"
COLUMNAS = ["Grado", "Grupo", "Nombre_grupo", "Docente"]
GRADOS = list(range(-2, 12))  # -2..11


def cargar_sedes(ruta: str | Path = RUTA_SEDES) -> list[dict[str, str]]:
    """Carga las sedes desde el CSV modelo/sedes.csv."""
    ruta_csv = Path(ruta)
    with ruta_csv.open("r", encoding="utf-8-sig", newline="") as archivo:
        lector = csv.DictReader(archivo)
        return [dict(fila) for fila in lector]


def construir_nombre_grupo(grado: int, abreviatura: str) -> str:
    """Construye el nombre del grupo seg?n el grado y la abreviatura de sede."""
    if grado == -2:
        prefijo = "PRE"
    elif grado == -1:
        prefijo = "JDN"
    else:
        prefijo = str(grado)
    return f"{prefijo}-{abreviatura}"


def generar_asignacion_grupos(
    sedes: list[dict[str, str]],
    grados: list[int] | None = None,
) -> list[dict[str, str]]:
    """Genera la lista de asignaci?n de grupos por sede y grado."""
    grados_a_usar = GRADOS if grados is None else grados
    filas: list[dict[str, str]] = []
    for sede in sedes:
        abreviatura = (sede.get("abreviatura") or "").strip()
        for grado in grados_a_usar:
            filas.append(
                {
                    "Grado": str(grado),
                    "Grupo": abreviatura,
                    "Nombre_grupo": construir_nombre_grupo(grado, abreviatura),
                    "Docente": "",
                }
            )
    return filas


def crear_plantilla_asignacion_grupo(
    ruta: str | Path = RUTA_PLANTILLA,
    filas: list[dict[str, str]] | None = None,
) -> Path:
    """Crea asignacion_grupo.csv con las columnas requeridas."""
    ruta_csv = Path(ruta)
    filas_a_escribir = filas or []
    with ruta_csv.open("w", encoding="utf-8-sig", newline="") as archivo:
        escritor = csv.DictWriter(archivo, fieldnames=COLUMNAS)
        escritor.writeheader()
        escritor.writerows(filas_a_escribir)
    print(f"Plantilla creada: {ruta_csv}")
    return ruta_csv


def main() -> None:
    sedes = cargar_sedes()
    filas = generar_asignacion_grupos(sedes)
    crear_plantilla_asignacion_grupo(RUTA_PLANTILLA, filas)
    print(f"Sedes cargadas: {len(sedes)}")
    print(f"Filas generadas: {len(filas)}")


if __name__ == "__main__":
    main()
