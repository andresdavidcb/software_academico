"""Personas de la institución (docentes y directivos) en la base de datos local."""

from __future__ import annotations

import re
import sqlite3
from collections.abc import Iterable
from contextlib import closing
from dataclasses import dataclass

from simat.configuracion import conectar

ROL_DOCENTE = 1
CEDULA = 1

# Los id son fijos: 1 es el valor por defecto de cada catálogo.
_ESQUEMA = """
CREATE TABLE IF NOT EXISTS tipos_documento (
    id INTEGER PRIMARY KEY,
    nombre TEXT NOT NULL UNIQUE
);
CREATE TABLE IF NOT EXISTS roles_personas (
    id INTEGER PRIMARY KEY,
    rol TEXT NOT NULL UNIQUE
);
CREATE TABLE IF NOT EXISTS tipos_nombramiento (
    id INTEGER PRIMARY KEY,
    nombre TEXT NOT NULL UNIQUE
);
INSERT OR IGNORE INTO tipos_documento (id, nombre)
    VALUES (1, 'Cédula de ciudadanía'), (2, 'Pasaporte');
INSERT OR IGNORE INTO roles_personas (id, rol)
    VALUES (1, 'Docente'), (2, 'Directivo'), (3, 'Admin');
INSERT OR IGNORE INTO tipos_nombramiento (id, nombre)
    VALUES (1, 'Propiedad'), (2, 'Provisionalidad');

-- id es el código de la persona en SGES: permite recargar sin duplicar.
-- numero_documento queda en NULL hasta que se diligencia (SGES no lo entrega).
CREATE TABLE IF NOT EXISTS personas (
    id INTEGER PRIMARY KEY,
    nombre TEXT NOT NULL,
    tipo_documento INTEGER NOT NULL DEFAULT 1 REFERENCES tipos_documento(id),
    numero_documento TEXT UNIQUE,
    rol INTEGER NOT NULL REFERENCES roles_personas(id),
    tipo_nombramiento INTEGER NOT NULL DEFAULT 1 REFERENCES tipos_nombramiento(id)
);
"""

CAMPOS_EDITABLES = (
    "nombre",
    "tipo_documento",
    "numero_documento",
    "rol",
    "tipo_nombramiento",
)


class DatoInvalidoError(ValueError):
    """El valor no se puede guardar; el mensaje es apto para el usuario."""


@dataclass(frozen=True)
class Persona:
    id: int
    nombre: str
    tipo_documento: int
    numero_documento: str
    rol: int
    tipo_nombramiento: int


def _abrir() -> sqlite3.Connection:
    conexion = conectar()
    conexion.executescript(_ESQUEMA)
    return conexion


def obtener_catalogos() -> dict[str, dict[int, str]]:
    """Opciones de cada campo de ``personas`` que apunta a otra tabla."""
    consultas = {
        "tipo_documento": "SELECT id, nombre FROM tipos_documento ORDER BY id",
        "rol": "SELECT id, rol FROM roles_personas ORDER BY id",
        "tipo_nombramiento": "SELECT id, nombre FROM tipos_nombramiento ORDER BY id",
    }
    with closing(_abrir()) as conexion:
        return {
            campo: {fila[0]: fila[1] for fila in conexion.execute(sql)}
            for campo, sql in consultas.items()
        }


def listar_personas() -> list[Persona]:
    with closing(_abrir()) as conexion:
        filas = conexion.execute(
            "SELECT id, nombre, tipo_documento, numero_documento, rol, tipo_nombramiento "
            "FROM personas"
        ).fetchall()
    personas = [Persona(**{**dict(f), "numero_documento": f["numero_documento"] or ""}) for f in filas]
    return sorted(personas, key=lambda p: p.nombre.casefold())


def guardar_docentes(registros: Iterable[dict[str, str]]) -> int:
    """Agrega los docentes de SGES que falten y devuelve cuántos eran nuevos.

    Los que ya existen no se tocan, para no perder lo que se editó en la aplicación.
    """
    filas = [(int(r["Id"]), r["Nombre"], ROL_DOCENTE) for r in registros]
    with closing(_abrir()) as conexion, conexion:
        antes = conexion.total_changes
        conexion.executemany(
            "INSERT INTO personas (id, nombre, rol) VALUES (?, ?, ?) "
            "ON CONFLICT(id) DO NOTHING",
            filas,
        )
        return conexion.total_changes - antes


def _validar_documento(numero: str, tipo: int) -> str | None:
    """Quita puntos, guiones y espacios para que el mismo número no entre dos veces."""
    limpio = re.sub(r"[\s.\-]", "", numero).upper()
    if not limpio:
        return None
    if not limpio.isascii() or not limpio.isalnum():
        raise DatoInvalidoError("El número de documento solo admite letras y números.")
    if tipo == CEDULA and not limpio.isdigit():
        raise DatoInvalidoError("La cédula solo admite números.")
    return limpio


def actualizar_persona(persona_id: int, campo: str, valor: str | int) -> None:
    """Cambia un dato de la persona, o lanza ``DatoInvalidoError`` si no es válido."""
    if campo not in CAMPOS_EDITABLES:
        raise ValueError(f"Campo no editable: {campo}")
    with closing(_abrir()) as conexion, conexion:
        actual = conexion.execute(
            "SELECT * FROM personas WHERE id = ?", (persona_id,)
        ).fetchone()
        if actual is None:
            raise DatoInvalidoError("Ese docente ya no existe.")
        if campo == "nombre":
            valor = " ".join(str(valor).split())
            if not valor:
                raise DatoInvalidoError("El nombre no puede quedar vacío.")
        elif campo == "numero_documento":
            valor = _validar_documento(str(valor), actual["tipo_documento"])
            repetido = conexion.execute(
                "SELECT nombre FROM personas WHERE numero_documento = ? AND id <> ?",
                (valor, persona_id),
            ).fetchone()
            if repetido is not None:
                raise DatoInvalidoError(f"Ese número ya pertenece a {repetido['nombre']}.")
        elif campo == "tipo_documento":
            _validar_documento(actual["numero_documento"] or "", int(valor))
        # ``campo`` viene de CAMPOS_EDITABLES, no de lo que escribe la persona.
        conexion.execute(f"UPDATE personas SET {campo} = ? WHERE id = ?", (valor, persona_id))
