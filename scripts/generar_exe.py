"""Genera el ejecutable de EduSync en dist/EduSync y el ZIP para clientes.

Ajusta las dos variables de abajo y ejecuta el archivo (sirve el botón Run de PyCharm):
    python scripts/generar_exe.py

También se pueden cambiar solo para una ejecución, sin editar el archivo:
    python scripts/generar_exe.py --backup false --tests false

El .exe actual no se toca hasta que el nuevo está compilado y comprobado: si algo
falla, todo queda como estaba. Los datos de dist/EduSync/modelo se conservan siempre.
"""

from __future__ import annotations

import argparse
import ctypes
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import zipfile
from datetime import datetime
from pathlib import Path

# True: guarda la versión actual en dist/anterior/<fecha>. False: la reemplaza sin copia.
BACKUP = False

# True: pasa las pruebas antes de compilar y las autopruebas al .exe. False: ninguna.
TESTS = True

RAIZ = Path(__file__).resolve().parents[1]
PYTHON = RAIZ / ".venv313" / "Scripts" / "python.exe"  # onnxruntime exige Python 3.13
CONSTRUCCION = RAIZ / "build"
DIST = RAIZ / "dist"

NOMBRE = "EduSync"
PARTES_DEL_PROGRAMA = {f"{NOMBRE}.exe", "_internal"}
NOMBRES_PRIVADOS = {"firma_digital.png", "docentes.csv", "edusync_errores.log"}

# Mide tiempo: se ejecuta sola para que la carga del equipo no la haga fallar.
PRUEBA_DE_TIEMPO = "test_foto_grande_se_procesa_rapido"
AUTOPRUEBAS = {"--check-deps": "deps.json", "--check-ia": "ia.png", "--check-login": "login.json"}


class GeneracionError(RuntimeError):
    """El ejecutable no se generó; el mensaje explica por qué."""


def leer_booleano(texto: str) -> bool:
    valor = texto.strip().lower()
    if valor not in ("true", "false"):
        raise argparse.ArgumentTypeError("usa true o false")
    return valor == "true"


def leer_opciones(argumentos: list[str] | None) -> tuple[bool, bool]:
    """Valores de BACKUP y TESTS para esta ejecución, ya verificados."""
    parser = argparse.ArgumentParser(description="Genera el ejecutable de EduSync.")
    parser.add_argument("--backup", type=leer_booleano, default=BACKUP, metavar="true|false")
    parser.add_argument("--tests", type=leer_booleano, default=TESTS, metavar="true|false")
    opciones = parser.parse_args(argumentos)
    for nombre, valor in (("BACKUP", opciones.backup), ("TESTS", opciones.tests)):
        if not isinstance(valor, bool):
            parser.error(f"{nombre} debe ser True o False, no {valor!r}")
    return opciones.backup, opciones.tests


def evitar_suspension() -> bool:
    """Impide que Windows se suspenda por inactividad hasta que termine el script."""
    continuo, sistema = 0x80000000, 0x00000001
    return bool(ctypes.windll.kernel32.SetThreadExecutionState(continuo | sistema))


def ejecutar_en_paralelo(comandos: dict[str, list[str]], carpeta: Path) -> None:
    """Lanza los comandos a la vez y falla si alguno no termina bien."""
    with tempfile.TemporaryDirectory(prefix="edusync_") as temporal:
        procesos = {}
        for i, (nombre, comando) in enumerate(comandos.items()):
            registro = Path(temporal, f"{i}.log")
            with registro.open("wb") as salida:
                procesos[nombre] = (
                    subprocess.Popen(
                        comando, cwd=carpeta, stdout=salida, stderr=subprocess.STDOUT
                    ),
                    registro,
                )
        fallos = []
        try:
            for nombre, (proceso, registro) in procesos.items():
                codigo = proceso.wait(timeout=600)
                print(f"  {'OK   ' if codigo == 0 else 'FALLO'} {nombre}", flush=True)
                if codigo:
                    print(registro.read_text(encoding="utf-8", errors="replace")[-3000:])
                    fallos.append(nombre)
        except subprocess.TimeoutExpired as error:
            raise GeneracionError("Una prueba no terminó en 10 minutos.") from error
        finally:
            for proceso, _ in procesos.values():
                if proceso.poll() is None:
                    proceso.kill()
                    proceso.wait()
    if fallos:
        raise GeneracionError("No pasaron: " + ", ".join(fallos))


def probar_codigo() -> None:
    pytest = [str(PYTHON), "-m", "pytest", "-q"]
    imagenes = "tests/test_imagenes.py"
    ejecutar_en_paralelo(
        {
            "pruebas generales": [*pytest, f"--ignore={imagenes}"],
            "pruebas de imágenes": [*pytest, imagenes, "-k", f"not {PRUEBA_DE_TIEMPO}"],
        },
        RAIZ,
    )
    ejecutar_en_paralelo(
        {"prueba de velocidad": [*pytest, imagenes, "-k", PRUEBA_DE_TIEMPO]}, RAIZ
    )


def probar_exe(carpeta: Path) -> None:
    """Autopruebas del .exe, desde una carpeta vacía como en el equipo de un cliente."""
    with tempfile.TemporaryDirectory(prefix="edusync_") as temporal:
        exe = str(carpeta / f"{NOMBRE}.exe")
        ejecutar_en_paralelo(
            {
                f"{NOMBRE}.exe {opcion}": [exe, opcion, str(Path(temporal, salida))]
                for opcion, salida in AUTOPRUEBAS.items()
            },
            Path(temporal),
        )
        for salida in AUTOPRUEBAS.values():
            resultado = Path(temporal, salida).with_suffix(".json")
            if not json.loads(resultado.read_text(encoding="utf-8")).get("ok"):
                raise GeneracionError(f"La autoprueba {resultado.stem} no dio el visto bueno.")


def compilar() -> Path:
    """Compila aparte y devuelve la carpeta nueva. Reutiliza lo ya analizado."""
    registro = CONSTRUCCION / "compilar.log"
    CONSTRUCCION.mkdir(exist_ok=True)
    with registro.open("wb") as salida:
        codigo = subprocess.run(
            [
                str(PYTHON), "-m", "PyInstaller", "--noconfirm",
                "--distpath", str(CONSTRUCCION / "nuevo"),
                "--workpath", str(CONSTRUCCION / "trabajo"),
                str(RAIZ / "EduSync.spec"),
            ],
            cwd=RAIZ, stdout=salida, stderr=subprocess.STDOUT,
        ).returncode
    carpeta = CONSTRUCCION / "nuevo" / NOMBRE
    if codigo or not (carpeta / f"{NOMBRE}.exe").is_file():
        raise GeneracionError(f"Falló la compilación. Revisa {registro}")
    return carpeta


def archivos_privados(carpeta: Path) -> list[Path]:
    """Archivos que nunca deben llegar a un cliente."""
    return [
        a
        for a in carpeta.rglob("*")
        if a.is_file()
        and (
            a.name.lower().startswith(".env")
            or a.suffix.lower() == ".db"
            or a.name.lower() in NOMBRES_PRIVADOS
        )
    ]


def crear_zip(carpeta: Path) -> Path:
    destino = carpeta.with_suffix(".zip")
    destino.unlink(missing_ok=True)
    creado = Path(shutil.make_archive(str(carpeta), "zip", carpeta.parent, carpeta.name))
    with zipfile.ZipFile(creado) as comprimido:
        if comprimido.testzip() is not None:
            raise GeneracionError("El ZIP quedó dañado.")
    return creado


def comprobar_cerrado(dist: Path) -> None:
    """Windows no deja abrir para escritura un .exe en ejecución."""
    exe = dist / NOMBRE / f"{NOMBRE}.exe"
    if exe.exists():
        try:
            exe.open("r+b").close()
        except PermissionError as error:
            raise GeneracionError("Cierra EduSync (dist/EduSync) e intenta de nuevo.") from error


def reemplazar(nuevo: Path, zip_nuevo: Path, dist: Path, backup: bool) -> Path | None:
    """Publica la versión nueva en ``dist``; devuelve la copia de la anterior, si se pidió.

    Si un paso falla se deshacen los anteriores.
    """
    dist.mkdir(exist_ok=True)
    actual = dist / NOMBRE
    # Configuración, firma y demás datos de uso pasan a la versión nueva.
    if actual.is_dir():
        for elemento in actual.iterdir():
            if elemento.name in PARTES_DEL_PROGRAMA:
                continue
            if elemento.is_dir():
                shutil.copytree(elemento, nuevo / elemento.name, dirs_exist_ok=True)
            else:
                shutil.copy2(elemento, nuevo / elemento.name)

    fecha = datetime.now().strftime("%Y-%m-%d_%H%M%S")
    apartado = dist / "anterior" / fecha if backup else nuevo.parent / f"reemplazado_{fecha}"
    apartado.mkdir(parents=True)
    movimientos = [
        (origen, apartado / origen.name)
        for origen in (actual, dist / f"{NOMBRE}.zip")
        if origen.exists()
    ]
    hay_anterior = bool(movimientos)
    movimientos += [(nuevo, actual), (zip_nuevo, dist / f"{NOMBRE}.zip")]
    hechos: list[tuple[Path, Path]] = []
    try:
        for origen, destino in movimientos:
            os.rename(origen, destino)
            hechos.append((origen, destino))
    except OSError as error:
        for origen, destino in reversed(hechos):
            os.rename(destino, origen)
        apartado.rmdir()
        raise GeneracionError(
            f"No se pudo reemplazar la versión actual ({error}). Cierra EduSync y las "
            "ventanas abiertas en dist. No se cambió nada."
        ) from error

    if backup and hay_anterior:
        return apartado
    # Solo se llega aquí con la versión nueva ya en su sitio.
    shutil.rmtree(apartado, ignore_errors=True)
    return None


def generar(backup: bool, tests: bool, dist: Path = DIST) -> None:
    inicio = time.monotonic()

    def paso(texto: str) -> None:
        print(f"[{time.monotonic() - inicio:4.0f} s] {texto}", flush=True)

    print(f"BACKUP = {backup}  ->  " + (
        "se guardará una copia de la versión actual" if backup
        else "la versión actual se reemplazará SIN copia"
    ))
    print(f"TESTS  = {tests}  ->  " + ("con pruebas" if tests else "sin pruebas"), flush=True)
    if not PYTHON.is_file():
        raise GeneracionError(f"Falta {PYTHON}. Ver docs/compilar_ejecutable.md")
    comprobar_cerrado(dist)
    evitar_suspension()

    if tests:
        paso("Probando el código...")
        probar_codigo()
    paso("Compilando (puede tardar un par de minutos)...")
    nuevo = compilar()
    if tests:
        paso("Probando el .exe...")
        probar_exe(nuevo)
    # No es una prueba opcional: evita entregar contraseñas o datos.
    privados = archivos_privados(nuevo)
    if privados:
        raise GeneracionError(
            "La versión nueva contiene archivos privados: "
            + ", ".join(str(a.relative_to(nuevo)) for a in privados)
        )
    paso("Creando el ZIP para clientes...")
    zip_nuevo = crear_zip(nuevo)
    paso("Reemplazando la versión actual...")
    copia = reemplazar(nuevo, zip_nuevo, dist, backup)

    paso("Listo.")
    print(f"  Ejecutable:        {dist / NOMBRE / (NOMBRE + '.exe')}")
    print(f"  ZIP para clientes: {dist / (NOMBRE + '.zip')}")
    print(f"  Copia anterior:    {copia or 'ninguna'}")
    if not tests:
        # Con TESTS = True la revisión ya ocurrió al ejecutar las autopruebas.
        print("  Aviso: la primera vez que se abra puede tardar cerca de un minuto, "
              "mientras el antivirus lo revisa.")


def main(argumentos: list[str] | None = None) -> int:
    backup, tests = leer_opciones(argumentos)
    try:
        generar(backup, tests)
    except GeneracionError as error:
        print(f"\nNo se generó el ejecutable. {error}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
