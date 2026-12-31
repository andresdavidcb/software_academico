"""Pruebas de la lectura del Excel de evaluaciones (datos ficticios)."""

from __future__ import annotations

import pytest
from openpyxl import Workbook

from simat.evaluaciones import DocenteEvaluado, leer_docentes
from simat.proceso import ProcesoError


def _excel(tmp_path, filas, hoja="Docentes", evidencias=(("Documento", "Evidencia"),)):
    libro = Workbook()  # la primera hoja queda vacía, como en la descarga de Google
    destino = libro.create_sheet(hoja)
    for fila in filas:
        destino.append(fila)
    destino = libro.create_sheet("Evidencias")
    for fila in evidencias:
        destino.append(fila)
    ruta = tmp_path / "evaluaciones.xlsx"
    libro.save(ruta)
    return ruta


def test_lee_por_nombre_de_columna_sin_repetir(tmp_path) -> None:
    ruta = _excel(
        tmp_path,
        [["Docente", "DOCUMENTO"], ["ANA", "111"], ["LUIS", 222.0], [None, None], ["ANA", "111"]],
    )
    assert leer_docentes(ruta) == [DocenteEvaluado("111", "ANA"), DocenteEvaluado("222", "LUIS")]


@pytest.mark.parametrize(
    "filas,hoja,mensaje",
    [
        ([["Documento", "Docente"], ["1", "A"]], "Otra", "no tiene datos"),
        ([["Cédula"], ["1"]], "Docentes", "columna"),
        ([["Documento", "Docente"]], "Docentes", "no tiene docentes"),
        ([["Documento", "Docente"], ["12-3", "A"]], "Docentes", "fila 2"),
    ],
)
def test_archivo_incorrecto_se_explica(tmp_path, filas, hoja, mensaje) -> None:
    with pytest.raises(ProcesoError, match=mensaje):
        leer_docentes(_excel(tmp_path, filas, hoja))


def test_archivo_ausente_o_danado(tmp_path) -> None:
    with pytest.raises(ProcesoError, match="No se encontró"):
        leer_docentes(tmp_path / "no.xlsx")
    danado = tmp_path / "malo.xlsx"
    danado.write_text("no es excel", encoding="utf-8")
    with pytest.raises(ProcesoError, match="No se pudo leer"):
        leer_docentes(danado)


def test_cada_docente_recibe_solo_sus_evidencias(tmp_path) -> None:
    ruta = _excel(
        tmp_path,
        [["Documento", "Docente"], ["111", "ANA"], [222, "LUIS"], ["333", "EVA"]],
        evidencias=[
            ["Documento", "N.º", "Evidencia", "Tipo"],
            ["111", "E1", "Plan  de\nárea", "Documental"],
            [222.0, "E1", "Acta", "Documental"],
            ["111", "E2", "PLAN DE AREA", "Documental"],
            ["111", "E3", "Fotos", "Documental"],
            ["111", "E4", None, "Documental"],
        ],
    )
    assert [d.evidencias for d in leer_docentes(ruta)] == [("Plan de área", "Fotos"), ("Acta",), ()]
