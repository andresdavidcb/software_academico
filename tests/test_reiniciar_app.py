"""Pruebas del script que deja la aplicación como la primera vez."""

from __future__ import annotations

import gc
import importlib.util
import os
from pathlib import Path

import pytest

from simat import configuracion

RUTA = Path(__file__).resolve().parents[1] / "scripts" / "reiniciar_app.py"
spec = importlib.util.spec_from_file_location("reiniciar_app", RUTA)
reiniciar_app = importlib.util.module_from_spec(spec)
spec.loader.exec_module(reiniciar_app)


def _ejecutar(argumentos: list[str]) -> int:
    """Lanza el script con las conexiones de la prueba cerradas (app cerrada)."""
    gc.collect()
    return reiniciar_app.main(argumentos)


@pytest.fixture
def modelo(monkeypatch, tmp_path) -> Path:
    """Carpeta temporal con una configuración guardada; nunca usa la real."""
    carpeta = tmp_path / "modelo"
    monkeypatch.setenv("EDUSYNC_MODELO_DIR", str(carpeta))
    monkeypatch.setattr(configuracion, "cargar_env", lambda: None)
    configuracion.guardar_configuracion(nombre_institucion="IE Prueba")
    configuracion.marcar_proceso_completado("ana", "docentes_sges")
    (carpeta / "firma_digital.png").write_bytes(b"png")
    (carpeta / "docentes.csv").write_text("Id,Nombre\n", encoding="utf-8")
    (carpeta / "sedes.csv").write_text("base", encoding="utf-8")
    (carpeta / ".tmp").mkdir()
    (carpeta / ".tmp" / "x.png").write_bytes(b"x")
    gc.collect()  # cierra la base y elimina sus archivos temporales
    return carpeta


def test_reinicia_y_restaura(modelo: Path) -> None:
    assert _ejecutar(["--si"]) == 0

    # Como la primera vez: sin datos, pero con los catálogos del proyecto.
    assert reiniciar_app.datos_presentes(modelo) == []
    assert (modelo / "sedes.csv").read_text(encoding="utf-8") == "base"
    assert configuracion.obtener_configuracion().nombre == ""
    assert configuracion.obtener_estado_procesos("ana") == {}
    assert len(configuracion.obtener_pendientes_configuracion()) == 11

    assert _ejecutar(["--restaurar", "--si"]) == 0
    assert configuracion.obtener_configuracion().nombre == "IE Prueba"
    assert configuracion.obtener_estado_procesos("ana")["docentes_sges"]["completado"]
    assert (modelo / ".tmp" / "x.png").exists()
    # La copia original se conserva y lo que había antes también queda guardado.
    assert len(reiniciar_app.listar_respaldos(modelo)) == 2


def test_sin_confirmacion_no_cambia_nada(modelo: Path, monkeypatch) -> None:
    monkeypatch.setattr("builtins.input", lambda _: "")
    assert _ejecutar([]) == 1
    assert configuracion.obtener_configuracion().nombre == "IE Prueba"
    assert reiniciar_app.listar_respaldos(modelo) == []


def test_reiniciar_dos_veces_no_crea_copias_vacias(modelo: Path) -> None:
    assert _ejecutar(["--si"]) == 0
    assert _ejecutar(["--si"]) == 0
    assert len(reiniciar_app.listar_respaldos(modelo)) == 1


def test_con_varias_copias_se_elige_cual(modelo: Path, monkeypatch) -> None:
    _ejecutar(["--si"])
    configuracion.guardar_configuracion(nombre_institucion="Datos de ensayo")
    _ejecutar(["--si"])
    monkeypatch.setattr("builtins.input", lambda _: "1")

    assert _ejecutar(["--restaurar", "--si"]) == 0
    assert configuracion.obtener_configuracion().nombre == "IE Prueba"


@pytest.mark.skipif(os.name != "nt", reason="El bloqueo de archivos es de Windows")
@pytest.mark.parametrize("en_uso", ["edusync.db", "docentes.csv"])
def test_archivo_en_uso_deja_todo_como_estaba(modelo: Path, en_uso: str) -> None:
    antes = {p.name for p in reiniciar_app.datos_presentes(modelo)}
    with (modelo / en_uso).open("rb"):
        assert _ejecutar(["--si"]) == 1
    assert {p.name for p in reiniciar_app.datos_presentes(modelo)} == antes
    assert reiniciar_app.listar_respaldos(modelo) == []
    assert configuracion.obtener_configuracion().nombre == "IE Prueba"
