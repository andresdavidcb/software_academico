"""Deja EduSync como recién instalado para hacer pruebas (solo desarrollo).

Uso (con la aplicación cerrada):
    python scripts/reiniciar_app.py               Reinicia los datos del proyecto
    python scripts/reiniciar_app.py --restaurar   Recupera una copia anterior
    python scripts/reiniciar_app.py --listar      Muestra las copias guardadas

Añade --exe para actuar sobre dist/EduSync en lugar del proyecto, y --si para no
pedir confirmación.

Nada se borra: la configuración, credenciales, firma, nómina de docentes y estado
de los procesos se mueven a modelo/.respaldos/<fecha>. No se tocan los reportes,
los consolidados, sedes.csv, asignacion_grupo.csv, .env ni los usuarios de Supabase.
"""

from __future__ import annotations

import argparse
import shutil
import sys
from datetime import datetime
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "src"))

from simat.configuracion import ruta_carpeta_modelo  # noqa: E402

CARPETA_RESPALDOS = ".respaldos"

# Todo lo que la aplicación crea mientras se usa. La base va primero: si la
# aplicación está abierta, Windows impide moverla y no se llega a tocar nada.
DATOS_DE_USO = (
    "edusync.db",
    "edusync.db-wal",
    "edusync.db-shm",
    "firma_digital.png",
    "docentes.csv",
    ".tmp",
)


class AplicacionAbiertaError(RuntimeError):
    """Algún archivo está en uso y no se puede mover."""


def datos_presentes(modelo: Path) -> list[Path]:
    return [modelo / nombre for nombre in DATOS_DE_USO if (modelo / nombre).exists()]


def listar_respaldos(modelo: Path) -> list[Path]:
    """Copias guardadas, de la más antigua a la más reciente."""
    carpeta = modelo / CARPETA_RESPALDOS
    if not carpeta.is_dir():
        return []
    return sorted(c for c in carpeta.iterdir() if c.is_dir())


def reiniciar(modelo: Path) -> Path | None:
    """Mueve los datos de uso a una copia nueva; ``None`` si no había nada."""
    datos = datos_presentes(modelo)
    if not datos:
        return None
    destino = modelo / CARPETA_RESPALDOS / f"{datetime.now():%Y-%m-%d_%H-%M-%S_%f}"
    destino.mkdir(parents=True)
    movidos: list[Path] = []
    try:
        for origen in datos:
            origen.rename(destino / origen.name)
            movidos.append(origen)
    except OSError as error:
        # Todo o nada: se devuelve a su sitio lo que ya se había movido.
        for origen in movidos:
            (destino / origen.name).rename(origen)
        destino.rmdir()
        raise AplicacionAbiertaError(str(error)) from error
    return destino


def restaurar(modelo: Path, respaldo: Path) -> Path | None:
    """Recupera ``respaldo`` (que se conserva) y guarda aparte los datos actuales."""
    anterior = reiniciar(modelo)
    for origen in respaldo.iterdir():
        if origen.is_dir():
            shutil.copytree(origen, modelo / origen.name)
        else:
            shutil.copy2(origen, modelo / origen.name)
    return anterior


def _describir(respaldo: Path) -> str:
    return f"{respaldo.name}  ({', '.join(sorted(p.name for p in respaldo.iterdir()))})"


def _elegir_respaldo(respaldos: list[Path]) -> Path | None:
    if len(respaldos) == 1:
        return respaldos[0]
    for numero, respaldo in enumerate(respaldos, start=1):
        print(f"  {numero}. {_describir(respaldo)}")
    respuesta = input("Número de la copia que quieres recuperar: ").strip()
    if respuesta.isdigit() and 1 <= int(respuesta) <= len(respaldos):
        return respaldos[int(respuesta) - 1]
    return None


def _confirmar(pregunta: str, omitir: bool) -> bool:
    return omitir or input(f"{pregunta} (s/N): ").strip().lower() in {"s", "si", "sí"}


def main(argumentos: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Deja EduSync como si se ejecutara por primera vez."
    )
    accion = parser.add_mutually_exclusive_group()
    accion.add_argument("--restaurar", action="store_true", help="recupera una copia anterior")
    accion.add_argument("--listar", action="store_true", help="muestra las copias guardadas")
    parser.add_argument("--exe", action="store_true", help="usa los datos de dist/EduSync")
    parser.add_argument("--si", action="store_true", help="no pide confirmación")
    opciones = parser.parse_args(argumentos)

    modelo = RAIZ / "dist" / "EduSync" / "modelo" if opciones.exe else ruta_carpeta_modelo()
    print(f"Carpeta de datos: {modelo}")
    respaldos = listar_respaldos(modelo)

    if opciones.listar or (opciones.restaurar and not respaldos):
        print("\n".join(_describir(r) for r in respaldos) or "No hay copias guardadas.")
        return 0 if opciones.listar else 1

    try:
        if opciones.restaurar:
            elegido = _elegir_respaldo(respaldos)
            if elegido is None or not _confirmar(f"¿Recuperar la copia {elegido.name}?", opciones.si):
                print("Cancelado. No se cambió nada.")
                return 1
            anterior = restaurar(modelo, elegido)
            print(f"Datos recuperados de la copia {elegido.name}.")
            if anterior is not None:
                print(f"Los datos que había quedaron en: {anterior}")
            return 0

        datos = datos_presentes(modelo)
        if not datos:
            print("No hay datos guardados: la aplicación ya está como la primera vez.")
            return 0
        print("Se moverán a una copia de seguridad: " + ", ".join(d.name for d in datos))
        if not _confirmar("¿Reiniciar la aplicación?", opciones.si):
            print("Cancelado. No se cambió nada.")
            return 1
        copia = reiniciar(modelo)
        print(f"Listo. La próxima vez se abrirá como la primera vez.\nCopia guardada en: {copia}")
        return 0
    except AplicacionAbiertaError as error:
        print(f"No se cambió nada. Cierra EduSync e inténtalo de nuevo.\nDetalle: {error}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
