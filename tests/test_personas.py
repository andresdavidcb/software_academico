"""Pruebas de la tabla personas y del listado editable de docentes."""

from __future__ import annotations

import sqlite3
from contextlib import closing
from unittest.mock import Mock

import pytest

from menu_docentes import DocentesControlador, DocentesModelo
from simat import configuracion, personas
from simat.personas import DatoInvalidoError, actualizar_persona, guardar_docentes, listar_personas
from textos import TextosDocentes

REGISTROS = [{"Id": "7", "Nombre": "Rosa Gil"}, {"Id": "120", "Nombre": "ana david"}]


@pytest.fixture(autouse=True)
def base(monkeypatch, tmp_path):
    """Base temporal; nunca usa la real."""
    monkeypatch.setenv("EDUSYNC_MODELO_DIR", str(tmp_path))
    monkeypatch.setattr(configuracion, "cargar_env", lambda: None)
    return tmp_path


def _persona(persona_id):
    return next(p for p in listar_personas() if p.id == persona_id)


def test_catalogos_iniciales() -> None:
    esperado = {
        "tipo_documento": {1: "Cédula de ciudadanía", 2: "Pasaporte"},
        "rol": {1: "Docente", 2: "Directivo", 3: "Admin"},
        "tipo_nombramiento": {1: "Propiedad", 2: "Provisionalidad"},
    }
    assert personas.obtener_catalogos() == esperado
    assert personas.obtener_catalogos() == esperado  # No se duplican al reabrir.


def test_docentes_nuevos_con_valores_por_defecto() -> None:
    assert guardar_docentes(REGISTROS) == 2
    assert [p.nombre for p in listar_personas()] == ["ana david", "Rosa Gil"]
    assert _persona(7) == personas.Persona(7, "Rosa Gil", 1, "", 1, 1)


def test_recargar_conserva_lo_editado_y_agrega_los_nuevos() -> None:
    guardar_docentes(REGISTROS)
    actualizar_persona(7, "nombre", "  Rosa   Gil Mora ")
    actualizar_persona(7, "numero_documento", "0012.345")
    assert guardar_docentes([*REGISTROS, {"Id": "9", "Nombre": "Luis"}]) == 1
    assert (_persona(7).nombre, _persona(7).numero_documento) == ("Rosa Gil Mora", "0012345")
    assert len(listar_personas()) == 3


def test_numero_documento_es_unico_pero_puede_faltar_en_varios() -> None:
    guardar_docentes(REGISTROS)
    actualizar_persona(7, "numero_documento", "12.345")
    with pytest.raises(DatoInvalidoError, match="Rosa Gil"):
        actualizar_persona(120, "numero_documento", "12 345")
    actualizar_persona(7, "numero_documento", "12345")  # El propio número no es repetido.
    actualizar_persona(7, "numero_documento", "")
    assert _persona(7).numero_documento == _persona(120).numero_documento == ""


@pytest.mark.parametrize(
    "campo,valor", [("nombre", "  "), ("numero_documento", "AB12"), ("numero_documento", "1/2")]
)
def test_datos_invalidos(campo, valor) -> None:
    guardar_docentes(REGISTROS)
    antes = _persona(7)
    with pytest.raises(DatoInvalidoError):
        actualizar_persona(7, campo, valor)
    assert _persona(7) == antes


def test_pasaporte_admite_letras_y_no_vuelve_a_cedula() -> None:
    guardar_docentes(REGISTROS)
    actualizar_persona(7, "tipo_documento", 2)
    actualizar_persona(7, "numero_documento", "ab12")
    assert _persona(7).numero_documento == "AB12"
    with pytest.raises(DatoInvalidoError, match="cédula"):
        actualizar_persona(7, "tipo_documento", 1)


def test_la_base_rechaza_referencias_inexistentes() -> None:
    guardar_docentes(REGISTROS)
    with pytest.raises(sqlite3.IntegrityError):
        actualizar_persona(7, "rol", 99)
    with pytest.raises(ValueError):
        actualizar_persona(7, "id", 1)
    with closing(personas._abrir()) as c, pytest.raises(sqlite3.IntegrityError):
        c.execute("DELETE FROM roles_personas WHERE id = 1")


def test_controlador_guarda_y_explica_los_errores(monkeypatch) -> None:
    guardar_docentes(REGISTROS)
    ctrl = DocentesControlador(
        modelo=DocentesModelo(), colores={}, modelo_config=Mock(), modelo_procesos=Mock(),
        dialogos=Mock(), callbacks=Mock(),
    )
    ctrl.vista = Mock()
    mensaje = ctrl.vista.listado.mostrar_mensaje
    ctrl.editar_docente(7, "nombre", "Rosa Mora")
    mensaje.assert_called_with("Dato guardado: Rosa Mora.")
    ctrl.vista.listado.seleccionar.assert_called_once_with(7)
    ctrl.editar_docente(7, "nombre", "")
    mensaje.assert_called_with("El nombre no puede quedar vacío.", error=True)
    monkeypatch.setattr("menu_docentes.registrar_error", Mock())
    ctrl.editar_docente(7, "rol", 99)
    mensaje.assert_called_with(TextosDocentes.ERROR_GUARDAR, error=True)
