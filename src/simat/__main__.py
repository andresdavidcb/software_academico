"""Punto de entrada ejecutable con `python -m simat`."""

from simat import __version__


def main() -> None:
    print(f"Hola desde simat v{__version__}")


if __name__ == "__main__":
    main()
