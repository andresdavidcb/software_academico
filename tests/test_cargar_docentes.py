"""Pruebas de la nómina de docentes (sin navegador ni SGES)."""

from __future__ import annotations

from unittest.mock import Mock

import pytest
from selenium.common.exceptions import TimeoutException, WebDriverException

import cargar_docentes
import simat.sesion
import sincronizar_matriculas_sges
from cargar_docentes import cargar_docentes_sges, extraer_tabla_docentes, guardar_docentes_csv

ENCABEZADO = ("Id", "Nombre", "Tipo de usuario", "Correo")
FILAS = [
    ("101", "Ana David", "Docente", "a@x.co"),
    ("102", "Luis Rojas", "Administrador", "l@x.co"),
    ("103", "Marta Docente", "Estudiante", "m@x.co"),
    ("104", "José Peña", " DOCENTE&nbsp;", "j@x.co"),
    ("105", "Rosa Gil", "Docente Directivo", "r@x.co"),
    ("106", "Sin tipo", "", "s@x.co"),
]
DOCENTES = [{"Id": "101", "Nombre": "Ana David"}, {"Id": "104", "Nombre": "José Peña"}]


def _html(filas, encabezado=ENCABEZADO, etiqueta="th") -> str:
    def fila(valores, celda="td"):
        return "<tr>" + "".join(f"<{celda}>{v}</{celda}>" for v in valores) + "</tr>"

    cabecera = fila(encabezado, etiqueta) if encabezado else ""
    cuerpo = "".join(fila(f) for f in filas)
    return f'<div class="art-postcontent"><table>{cabecera}{cuerpo}</table></div>'


@pytest.mark.parametrize("etiqueta", ["th", "td"])
def test_solo_incluye_usuarios_de_tipo_docente(etiqueta) -> None:
    assert extraer_tabla_docentes(_html(FILAS, etiqueta=etiqueta)) == DOCENTES


def test_sin_encabezado_no_pierde_al_primer_docente() -> None:
    assert extraer_tabla_docentes(_html(FILAS, encabezado=None)) == DOCENTES


def test_filas_sin_columna_de_tipo_se_omiten() -> None:
    assert extraer_tabla_docentes(_html([("101", "Ana")])) == []


def test_el_csv_no_incluye_el_tipo(tmp_path) -> None:
    ruta = guardar_docentes_csv(extraer_tabla_docentes(_html(FILAS)), tmp_path / "docentes.csv")
    assert ruta.read_text(encoding="utf-8-sig") == "Id,Nombre\n101,Ana David\n104,José Peña\n"


def test_sin_docentes_conserva_la_nomina_anterior(monkeypatch) -> None:
    guardar, guardar_bd = Mock(), Mock(return_value=2)
    monkeypatch.setattr(cargar_docentes, "guardar_docentes", guardar_bd)
    monkeypatch.setattr(cargar_docentes, "guardar_docentes_csv", guardar)
    monkeypatch.setattr(cargar_docentes, "WebDriverWait", Mock())
    monkeypatch.setattr(cargar_docentes, "hacer_clic", Mock())
    monkeypatch.setattr(cargar_docentes, "aceptar_alerta_si_existe", Mock())
    monkeypatch.setattr(simat.sesion, "iniciar_sesion", Mock(return_value=True))
    monkeypatch.setattr(sincronizar_matriculas_sges, "obtener_credenciales_sges", Mock())
    with pytest.raises(ValueError, match="Docente"):
        cargar_docentes_sges(Mock(page_source=_html(FILAS[1:3])))
    guardar.assert_not_called()
    guardar_bd.assert_not_called()

    cargar_docentes_sges(Mock(page_source=_html(FILAS)))
    guardar.assert_called_once_with(DOCENTES)
    guardar_bd.assert_called_once_with(DOCENTES)

    # Con el CSV abierto en Excel, la carga termina: los datos están en la base local.
    guardar.side_effect = PermissionError
    cargar_docentes_sges(Mock(page_source=_html(FILAS)))


@pytest.mark.parametrize("error", [ValueError("x"), TimeoutException(), WebDriverException()])
def test_un_fallo_llega_a_la_interfaz(monkeypatch, error) -> None:
    monkeypatch.setattr(cargar_docentes, "cargar_docentes_sges", Mock(side_effect=error))
    with pytest.raises(type(error)):
        cargar_docentes.CargadorDocentesSGES().ejecutar()
