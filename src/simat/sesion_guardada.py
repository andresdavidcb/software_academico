"""Sesión recordada en este equipo para no pedir la contraseña en cada apertura.

Guarda los tokens de Supabase, nunca la contraseña, cifrados con DPAPI: solo los puede
leer el mismo usuario de Windows. El plazo cuenta desde que se escribió la contraseña y no
se extiende con el uso. Al abrir, el servidor vuelve a comprobar que la cuenta siga vigente.
"""

from __future__ import annotations

import json
from contextlib import closing
from datetime import datetime, timedelta, timezone

from simat.configuracion import _desproteger_dpapi, _proteger_dpapi, conectar

DURACION = timedelta(hours=24)

_TABLA = """
CREATE TABLE IF NOT EXISTS sesion_guardada (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    datos_protegidos TEXT NOT NULL
)
"""


def _ahora() -> datetime:
    return datetime.now(timezone.utc)


def guardar(token: str, token_renovacion: str) -> None:
    """Recuerda una sesión recién iniciada durante ``DURACION``."""
    _escribir(token, token_renovacion, _ahora() + DURACION)


def actualizar(token: str, token_renovacion: str) -> None:
    """Cambia los tokens renovados sin extender el plazo.

    Si ya no hay sesión guardada (se cerró), no la vuelve a crear.
    """
    actual = _leer()
    if actual is not None:
        _escribir(token, token_renovacion, actual[2], solo_si_existe=True)


def obtener() -> tuple[str, str] | None:
    """Tokens ``(acceso, renovación)`` si la sesión sigue en plazo; si no, la borra."""
    datos = _leer()
    if datos is None:
        return None
    token, renovacion, vence = datos
    # Un vencimiento a más de 24 horas indica que se atrasó el reloj del equipo.
    if not timedelta(0) < vence - _ahora() <= DURACION:
        borrar()
        return None
    return token, renovacion


def borrar() -> None:
    with closing(conectar()) as conexion, conexion:
        conexion.execute(_TABLA)
        conexion.execute("DELETE FROM sesion_guardada")


def _escribir(
    token: str, renovacion: str, vence: datetime, solo_si_existe: bool = False
) -> None:
    datos = _proteger_dpapi(
        json.dumps({"token": token, "renovacion": renovacion, "vence": vence.isoformat()})
    )
    with closing(conectar()) as conexion, conexion:
        conexion.execute(_TABLA)
        if not solo_si_existe:
            conexion.execute(
                "INSERT OR IGNORE INTO sesion_guardada (id, datos_protegidos) VALUES (1, '')"
            )
        conexion.execute("UPDATE sesion_guardada SET datos_protegidos = ? WHERE id = 1", (datos,))


def _leer() -> tuple[str, str, datetime] | None:
    with closing(conectar()) as conexion, conexion:
        conexion.execute(_TABLA)
        fila = conexion.execute("SELECT datos_protegidos FROM sesion_guardada").fetchone()
    if fila is None:
        return None
    try:
        datos = json.loads(_desproteger_dpapi(fila["datos_protegidos"]))
        return datos["token"], datos["renovacion"], datetime.fromisoformat(datos["vence"])
    except (OSError, ValueError, KeyError, TypeError):
        # Copiada desde otro equipo o usuario de Windows, o dañada: no sirve.
        borrar()
        return None
