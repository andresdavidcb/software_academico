"""Pruebas del script que genera el ejecutable (sin compilar ni tocar dist)."""

from __future__ import annotations

import importlib.util
import os
from pathlib import Path

import pytest

RUTA = Path(__file__).resolve().parents[1] / "scripts" / "generar_exe.py"
spec = importlib.util.spec_from_file_location("generar_exe", RUTA)
generar_exe = importlib.util.module_from_spec(spec)
spec.loader.exec_module(generar_exe)


def _version(carpeta: Path, texto: str) -> Path:
    (carpeta / "_internal").mkdir(parents=True)
    (carpeta / "EduSync.exe").write_text(texto, encoding="utf-8")
    return carpeta


@pytest.fixture
def entorno(monkeypatch, tmp_path):
    """dist temporal con una versión en uso; registra qué pasos se ejecutan."""
    dist, construccion, pasos = tmp_path / "dist", tmp_path / "build", []
    modelo = _version(dist / "EduSync", "vieja") / "modelo"
    modelo.mkdir()
    (modelo / "edusync.db").write_text("datos", encoding="utf-8")
    (dist / "EduSync.zip").write_text("zip viejo", encoding="utf-8")
    monkeypatch.setattr(generar_exe, "PYTHON", RUTA)
    monkeypatch.setattr(generar_exe, "probar_codigo", lambda: pasos.append("codigo"))
    monkeypatch.setattr(generar_exe, "probar_exe", lambda _c: pasos.append("exe"))

    def compilar():
        pasos.append("compilar")
        return _version(construccion / "nuevo" / "EduSync", "nueva")

    monkeypatch.setattr(generar_exe, "compilar", compilar)
    return dist, pasos


def _leer(ruta: Path) -> str:
    return ruta.read_text(encoding="utf-8")


@pytest.mark.parametrize("backup", [True, False])
@pytest.mark.parametrize("tests", [True, False])
def test_respeta_las_dos_variables(entorno, backup, tests) -> None:
    dist, pasos = entorno
    generar_exe.generar(backup, tests, dist)

    assert pasos == (["codigo", "compilar", "exe"] if tests else ["compilar"])
    assert _leer(dist / "EduSync" / "EduSync.exe") == "nueva"
    assert _leer(dist / "EduSync" / "modelo" / "edusync.db") == "datos"
    # Los datos locales no viajan en el ZIP de los clientes.
    with generar_exe.zipfile.ZipFile(dist / "EduSync.zip") as z:
        assert not [n for n in z.namelist() if n.endswith(".db")]

    copias = list((dist / "anterior").glob("*"))
    assert len(copias) == (1 if backup else 0)
    if backup:
        assert _leer(copias[0] / "EduSync" / "EduSync.exe") == "vieja"
        assert _leer(copias[0] / "EduSync.zip") == "zip viejo"
    assert not list(dist.parent.glob("build/nuevo/reemplazado_*"))


def test_primera_vez_sin_version_anterior(entorno, tmp_path) -> None:
    generar_exe.generar(True, False, tmp_path / "otro")
    assert (tmp_path / "otro" / "EduSync" / "EduSync.exe").is_file()
    assert not list((tmp_path / "otro" / "anterior").glob("*"))


@pytest.mark.parametrize("paso", ["probar_codigo", "compilar", "probar_exe"])
def test_si_algo_falla_se_conserva_la_version_actual(entorno, monkeypatch, paso) -> None:
    dist, _ = entorno

    def fallar(*_a):
        raise generar_exe.GeneracionError("fallo")

    monkeypatch.setattr(generar_exe, paso, fallar)
    monkeypatch.setattr(generar_exe, "DIST", dist)
    with pytest.raises(generar_exe.GeneracionError):
        generar_exe.generar(False, True, dist)
    assert _leer(dist / "EduSync" / "EduSync.exe") == "vieja"


@pytest.mark.parametrize("backup", [True, False])
@pytest.mark.parametrize("fallo_en", [1, 2, 3, 4])
def test_reemplazo_interrumpido_se_deshace(entorno, monkeypatch, backup, fallo_en) -> None:
    dist, _ = entorno
    real, llamadas = os.rename, []

    def renombrar(origen, destino):
        llamadas.append(origen)
        if len(llamadas) == fallo_en:
            raise PermissionError("en uso")
        real(origen, destino)

    monkeypatch.setattr(generar_exe.os, "rename", renombrar)
    with pytest.raises(generar_exe.GeneracionError, match="No se cambió nada"):
        generar_exe.generar(backup, False, dist)
    assert _leer(dist / "EduSync" / "EduSync.exe") == "vieja"
    assert _leer(dist / "EduSync.zip") == "zip viejo"


def test_no_publica_archivos_privados(entorno, monkeypatch) -> None:
    dist, _ = entorno
    compilar = generar_exe.compilar

    def con_env():
        carpeta = compilar()
        (carpeta / "_internal" / ".env").write_text("x", encoding="utf-8")
        return carpeta

    monkeypatch.setattr(generar_exe, "compilar", con_env)
    with pytest.raises(generar_exe.GeneracionError, match="privados"):
        generar_exe.generar(True, False, dist)
    assert _leer(dist / "EduSync" / "EduSync.exe") == "vieja"


def test_opciones(monkeypatch) -> None:
    monkeypatch.setattr(generar_exe, "BACKUP", True)
    monkeypatch.setattr(generar_exe, "TESTS", False)
    assert generar_exe.leer_opciones([]) == (True, False)
    assert generar_exe.leer_opciones(["--backup", "FALSE", "--tests", "true"]) == (False, True)
    with pytest.raises(SystemExit):
        generar_exe.leer_opciones(["--backup", "quizas"])
    # El texto "False" se entiende como False; cualquier otro valor se rechaza.
    monkeypatch.setattr(generar_exe, "BACKUP", "False")
    assert generar_exe.leer_opciones([]) == (False, False)
    monkeypatch.setattr(generar_exe, "BACKUP", 0)
    with pytest.raises(SystemExit):
        generar_exe.leer_opciones(["--tests", "true"])


def test_prueba_fallida_detiene_la_generacion(tmp_path) -> None:
    python = generar_exe.sys.executable
    generar_exe.ejecutar_en_paralelo({"bien": [python, "-c", "pass"]}, tmp_path)
    with pytest.raises(generar_exe.GeneracionError, match="mal"):
        generar_exe.ejecutar_en_paralelo(
            {"bien": [python, "-c", "pass"], "mal": [python, "-c", "raise SystemExit(3)"]},
            tmp_path,
        )
