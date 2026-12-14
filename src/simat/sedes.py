"""Lectura del catálogo de sedes desde un CSV.

Mientras no exista la base de datos, ``consolidados/sedes.csv`` hace las
veces de tabla de referencia. El archivo debe tener, como mínimo, una
columna de código y otra de nombre:

```csv
codigo,nombre
PRE,Preescolar
ALM,...
```

Se aceptan tildes y mayúsculas en los encabezados, separador ``,`` o ``;``
y codificación UTF-8 (con o sin BOM).
"""

from __future__ import annotations

import csv
from dataclasses import dataclass
from pathlib import Path

from simat.texto import normalizar

RUTA_SEDES = Path("consolidados") / "sedes.csv"

COLUMNA_CODIGO = "codigo"
COLUMNA_NOMBRE = "nombre"

_CANDIDATOS_CODIGO = ("codigo", "codigo sede", "id", "code")
_CANDIDATOS_NOMBRE = ("nombre", "nombre sede", "sede", "name")


@dataclass(frozen=True)
class Sede:
    """Registro mínimo de una sede."""

    codigo: str
    nombre: str


def _indice(
    encabezado: dict[str, int],
    candidatos: tuple[str, ...],
    etiqueta: str,
) -> int:
    for candidato in candidatos:
        if candidato in encabezado:
            return encabezado[candidato]
    raise ValueError(
        f"El archivo de sedes no tiene la columna de {etiqueta}. "
        "Columnas encontradas: " + ", ".join(sorted(encabezado))
    )


def _valor(fila: list[str], indice: int) -> str:
    if indice >= len(fila):
        return ""
    return fila[indice].strip()


def _leer_filas(ruta: Path) -> list[list[str]]:
    """Lee el CSV detectando el separador y descartando filas vacías."""
    with ruta.open("r", encoding="utf-8-sig", newline="") as archivo:
        muestra = archivo.read(2048)
        archivo.seek(0)
        try:
            dialecto = csv.Sniffer().sniff(muestra, delimiters=",;")
        except csv.Error:
            dialecto = csv.excel
        return [
            fila
            for fila in csv.reader(archivo, dialecto)
            if any(valor.strip() for valor in fila)
        ]


def leer_sedes(ruta: str | Path = RUTA_SEDES) -> list[Sede]:
    """Lee las sedes del CSV, sin duplicar códigos.

    Lanza ``FileNotFoundError`` si el archivo no existe y ``ValueError`` si
    faltan las columnas de código o nombre.
    """
    ruta = Path(ruta)
    if not ruta.is_file():
        raise FileNotFoundError(f"No existe el archivo de sedes: {ruta}")

    filas = _leer_filas(ruta)
    if not filas:
        return []

    encabezado = {
        normalizar(nombre): posicion
        for posicion, nombre in enumerate(filas[0])
    }
    indice_codigo = _indice(
        encabezado, _CANDIDATOS_CODIGO, "código"
    )
    indice_nombre = _indice(
        encabezado, _CANDIDATOS_NOMBRE, "nombre"
    )

    sedes: list[Sede] = []
    vistos: set[str] = set()
    for fila in filas[1:]:
        codigo = _valor(fila, indice_codigo)
        if not codigo or codigo in vistos:
            continue
        vistos.add(codigo)
        sedes.append(
            Sede(codigo=codigo, nombre=_valor(fila, indice_nombre))
        )
    return sedes


def buscar_sede(sedes: list[Sede], codigo: str) -> Sede | None:
    """Busca una sede por código, sin distinguir mayúsculas ni tildes."""
    buscado = normalizar(codigo)
    for sede in sedes:
        if normalizar(sede.codigo) == buscado:
            return sede
    return None
