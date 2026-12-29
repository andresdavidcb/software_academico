"""Descarga el modelo u2net para integrarlo en el ejecutable (solo desarrollo).

Uso:
    python scripts/preparar_modelo_ia.py

El archivo queda en build_assets/models/u2net/u2net.onnx (ignorado por git).
Los usuarios finales NO necesitan ejecutar este script ni tener git: el modelo
ya viaja dentro de la carpeta compilada dist/EduSync.
"""

from __future__ import annotations

import hashlib
import shutil
import subprocess
import sys
import urllib.request
from pathlib import Path

URL_MODELO = (
    "https://github.com/danielgatis/rembg/releases/download/v0.0.0/u2net.onnx"
)
MD5_ESPERADO = "60024c5c889badc19c04ad937298a77b"

RAIZ = Path(__file__).resolve().parents[1]
DESTINO = RAIZ / "build_assets" / "models" / "u2net" / "u2net.onnx"


def _md5(ruta: Path) -> str:
    h = hashlib.md5()
    with ruta.open("rb") as f:
        for bloque in iter(lambda: f.read(1024 * 1024), b""):
            h.update(bloque)
    return h.hexdigest()


def main() -> int:
    DESTINO.parent.mkdir(parents=True, exist_ok=True)
    if DESTINO.is_file() and _md5(DESTINO) == MD5_ESPERADO:
        print(f"Modelo ya listo y verificado en: {DESTINO}")
        return 0

    temporal = DESTINO.with_suffix(".onnx.part")
    if temporal.exists():
        temporal.unlink()

    print(f"Descargando modelo u2net (~176 MB) desde:\n{URL_MODELO}")
    curl = shutil.which("curl") or shutil.which("curl.exe")
    if curl:
        proc = subprocess.run(
            [
                curl, "-L", "--fail", "--retry", "3",
                "--connect-timeout", "20",
                "-o", str(temporal), URL_MODELO,
            ],
            check=False,
        )
        if proc.returncode != 0 and temporal.exists():
            temporal.unlink()
            print("curl falló; intentando descarga directa con Python...")
    if not temporal.exists():
        # Forzar IPv4 evita esperas largas en redes con IPv6 defectuoso.
        import socket

        original = socket.getaddrinfo

        def solo_ipv4(*args, **kwargs):
            return [
                info for info in original(*args, **kwargs)
                if info[0] == socket.AF_INET
            ]

        socket.getaddrinfo = solo_ipv4
        try:
            with urllib.request.urlopen(URL_MODELO, timeout=60) as resp, \
                    temporal.open("wb") as out:
                shutil.copyfileobj(resp, out, length=1024 * 1024)
        finally:
            socket.getaddrinfo = original

    digest = _md5(temporal)
    if digest != MD5_ESPERADO:
        temporal.unlink(missing_ok=True)
        print(
            f"Error: MD5 inválido ({digest}); se esperaba {MD5_ESPERADO}.",
            file=sys.stderr,
        )
        return 1

    temporal.replace(DESTINO)
    print(f"Modelo descargado y verificado (MD5 OK) en:\n{DESTINO}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
