"""Lectura del Excel con las evaluaciones que diligenciaron los docentes.

Es el único lugar que conoce el archivo: cuando las respuestas vengan del formulario web,
solo cambiará este módulo (ver ``docs/plan_formulario_web_docentes.md``).
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from openpyxl import Workbook, load_workbook

from simat.configuracion import ruta_carpeta_modelo
from simat.proceso import ProcesoError
from simat.texto import normalizar

NOMBRE_ARCHIVO = "evaluaciones_docentes.xlsx"
HOJA_DOCENTES = "Docentes"
HOJA_EVIDENCIAS = "Evidencias"
COLUMNA_DOCUMENTO = "Documento"
COLUMNA_NOMBRE = "Docente"
COLUMNA_EVIDENCIA = "Evidencia"


@dataclass(frozen=True)
class DocenteEvaluado:
    documento: str
    nombre: str
    evidencias: tuple[str, ...] = ()


def ruta_evaluaciones() -> Path:
    return ruta_carpeta_modelo() / NOMBRE_ARCHIVO


def _documento(valor: object) -> str:
    """Documento como texto; Excel puede guardarlo como número (123 o 123.0)."""
    if isinstance(valor, float) and valor.is_integer():
        valor = int(valor)
    return str(valor if valor is not None else "").strip()


def _leer_hoja(
    libro: Workbook, nombre: str, columnas: tuple[str, ...]
) -> list[tuple[str, ...]]:
    """Valores de ``columnas``, ubicadas por su título; la primera es el documento.

    Omite las filas sin documento.
    """
    hoja = next((h for h in libro.worksheets if normalizar(h.title) == normalizar(nombre)), None)
    filas = list(hoja.iter_rows(values_only=True)) if hoja is not None else []
    if not filas:
        raise ProcesoError(f"El Excel de evaluaciones no tiene datos en la hoja «{nombre}».")

    titulos = [normalizar(t) for t in filas[0]]
    for columna in columnas:
        if normalizar(columna) not in titulos:
            raise ProcesoError(f"La hoja «{nombre}» no tiene la columna «{columna}».")
    indices = [titulos.index(normalizar(c)) for c in columnas]

    registros = []
    for numero, fila in enumerate(filas[1:], start=2):
        documento = _documento(fila[indices[0]])
        if not documento:
            continue
        if not documento.isdecimal():
            raise ProcesoError(
                f"El documento de la fila {numero} de «{nombre}» debe tener solo números."
            )
        # Espacios simples: los campos del portal son de una sola línea.
        otros = (" ".join(str(fila[i] or "").split()) for i in indices[1:])
        registros.append((documento, *otros))
    return registros


def leer_docentes(ruta: Path | None = None) -> list[DocenteEvaluado]:
    """Docentes de la hoja «Docentes» con sus evidencias, en orden y sin repetir."""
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
        docentes = _leer_hoja(libro, HOJA_DOCENTES, (COLUMNA_DOCUMENTO, COLUMNA_NOMBRE))
        evidencias = _leer_hoja(libro, HOJA_EVIDENCIAS, (COLUMNA_DOCUMENTO, COLUMNA_EVIDENCIA))
    finally:
        libro.close()
    if not docentes:
        raise ProcesoError(f"La hoja «{HOJA_DOCENTES}» no tiene docentes para evaluar.")

    por_docente: dict[str, dict[str, str]] = {}
    for documento, texto in evidencias:
        if texto:
            por_docente.setdefault(documento, {}).setdefault(normalizar(texto), texto)
    unicos: dict[str, DocenteEvaluado] = {}
    for documento, nombre in docentes:
        textos = tuple(por_docente.get(documento, {}).values())
        unicos.setdefault(documento, DocenteEvaluado(documento, nombre, textos))
    return list(unicos.values())
