"""Lectura del Excel con las evaluaciones que diligenciaron los docentes.

Es el único lugar que conoce el archivo: cuando las respuestas vengan del formulario web,
solo cambiará este módulo (ver ``docs/plan_formulario_web_docentes.md``).
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from openpyxl import load_workbook

from simat.configuracion import ruta_carpeta_modelo
from simat.proceso import ProcesoError
from simat.texto import normalizar

NOMBRE_ARCHIVO = "evaluaciones_docentes.xlsx"
HOJA_DOCENTES = "Docentes"
COLUMNA_DOCUMENTO = "Documento"
COLUMNA_NOMBRE = "Docente"


@dataclass(frozen=True)
class DocenteEvaluado:
    documento: str
    nombre: str


def ruta_evaluaciones() -> Path:
    return ruta_carpeta_modelo() / NOMBRE_ARCHIVO


def _documento(valor: object) -> str:
    """Documento como texto; Excel puede guardarlo como número (123 o 123.0)."""
    if isinstance(valor, float) and valor.is_integer():
        valor = int(valor)
    return str(valor if valor is not None else "").strip()


def leer_docentes(ruta: Path | None = None) -> list[DocenteEvaluado]:
    """Docentes de la hoja «Docentes», en orden y sin repetir documentos."""
    ruta = ruta or ruta_evaluaciones()
    try:
        libro = load_workbook(ruta, read_only=True, data_only=True)
    except FileNotFoundError as error:
        raise ProcesoError(f"No se encontró el archivo de evaluaciones: {ruta}") from error
    except PermissionError as error:
        raise ProcesoError(f"Cierra {ruta.name} en Excel e inténtalo de nuevo.") from error
    except Exception as error:
        raise ProcesoError(f"No se pudo leer {ruta.name}. Descárgalo de nuevo.") from error

    try:
        hoja = next(
            (h for h in libro.worksheets if normalizar(h.title) == normalizar(HOJA_DOCENTES)),
            None,
        )
        filas = list(hoja.iter_rows(values_only=True)) if hoja is not None else []
    finally:
        libro.close()
    if not filas:
        raise ProcesoError(f"{ruta.name} no tiene datos en la hoja «{HOJA_DOCENTES}».")

    titulos = [normalizar(t) for t in filas[0]]
    if normalizar(COLUMNA_DOCUMENTO) not in titulos:
        raise ProcesoError(
            f"La hoja «{HOJA_DOCENTES}» no tiene la columna «{COLUMNA_DOCUMENTO}»."
        )
    col_documento = titulos.index(normalizar(COLUMNA_DOCUMENTO))
    col_nombre = (
        titulos.index(normalizar(COLUMNA_NOMBRE))
        if normalizar(COLUMNA_NOMBRE) in titulos
        else None
    )

    docentes: dict[str, DocenteEvaluado] = {}
    for numero, fila in enumerate(filas[1:], start=2):
        documento = _documento(fila[col_documento])
        if not documento:
            continue
        if not documento.isdecimal():
            raise ProcesoError(
                f"El documento de la fila {numero} de «{HOJA_DOCENTES}» debe tener solo números."
            )
        nombre = "" if col_nombre is None else str(fila[col_nombre] or "").strip()
        docentes.setdefault(documento, DocenteEvaluado(documento, nombre))
    if not docentes:
        raise ProcesoError(f"La hoja «{HOJA_DOCENTES}» no tiene docentes para evaluar.")
    return list(docentes.values())
