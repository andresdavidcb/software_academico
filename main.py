"""Punto de entrada del proyecto: abre la interfaz gráfica."""

import sys
from pathlib import Path

from interfaz import InterfazReporte


def _autotest_ia(ruta_salida: Path) -> int:
    """Autoprueba interna del modelo IA empaquetado, sin abrir la interfaz.

    Genera una imagen sintética, quita el fondo con IA y guarda el PNG junto a
    un JSON con el resultado. Devuelve código 0 si el recorte IA funcionó.
    """
    import json
    import traceback

    from PIL import Image, ImageDraw

    try:
        from simat.imagenes import quitar_fondo_con_ia

        imagen = Image.new("RGB", (200, 120), (255, 255, 255))
        draw = ImageDraw.Draw(imagen)
        draw.ellipse((60, 25, 140, 95), fill=(20, 20, 20))
        resultado = quitar_fondo_con_ia(imagen).convert("RGBA")
        ruta_salida.parent.mkdir(parents=True, exist_ok=True)
        resultado.save(ruta_salida, format="PNG")
        info = {
            "ok": False,
            "size": list(resultado.size),
            "alpha_extrema": list(resultado.getchannel("A").getextrema()),
        }
        codigo = 0 if info["alpha_extrema"][0] == 0 else 2
        info["ok"] = codigo == 0
    except Exception:
        info = {"ok": False, "error": traceback.format_exc()}
        codigo = 1

    ruta_salida.with_suffix(".json").write_text(
        json.dumps(info, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return codigo


def main() -> int:
    if "--check-ia" in sys.argv:
        idx = sys.argv.index("--check-ia")
        salida = (
            Path(sys.argv[idx + 1])
            if idx + 1 < len(sys.argv)
            else Path("autotest_ia.png")
        )
        return _autotest_ia(salida)
    InterfazReporte().mainloop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
