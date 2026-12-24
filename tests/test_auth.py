from unittest.mock import MagicMock

import pytest

from simat import auth
from simat.auth import AuthError, autenticar_usuario, hash_password, verificar_password


def test_hash_y_verificacion_password() -> None:
    hashed = hash_password("clave-segura", iterations=1000)
    assert hashed.startswith("pbkdf2_sha256$1000$")
    assert verificar_password("clave-segura", hashed)
    assert not verificar_password("otra-clave", hashed)
    assert verificar_password("texto-plano", "texto-plano")
    assert not verificar_password("otra", "")


def test_autenticar_usuario_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AUTH_SOURCE", "env")
    monkeypatch.setenv("app_user", "andrew")
    monkeypatch.setenv("app_password", "123456")

    usuario = autenticar_usuario(" andrew ", "123456")
    assert usuario.username == "andrew"
    assert usuario.estado == "active"

    with pytest.raises(AuthError, match="incorrectos"):
        autenticar_usuario("andrew", "mal")


def _db_mock(fila, error=None):
    cursor = MagicMock()
    if error is not None:
        cursor.execute.side_effect = error
    else:
        cursor.fetchone.return_value = fila
    cursor.__enter__.return_value = cursor
    conn = MagicMock()
    conn.cursor.return_value = cursor
    conn.__enter__.return_value = conn
    return conn, cursor


@pytest.mark.parametrize(
    ("fila", "esperado"),
    [
        (("andrew", hash_password("secreta", iterations=1000), "active"), "andrew"),
    ],
)
def test_autenticar_db_activo(
    monkeypatch: pytest.MonkeyPatch, fila, esperado: str
) -> None:
    monkeypatch.setenv("AUTH_SOURCE", "db")
    monkeypatch.setenv("SUPABASE_USERS_TABLE", "users")
    conn, cursor = _db_mock(fila)
    monkeypatch.setattr(auth, "_conexion", lambda: conn)

    usuario = autenticar_usuario("andrew", "secreta")
    assert usuario.username == esperado
    assert usuario.estado == "active"
    assert "from public.users" in cursor.execute.call_args.args[0]


def test_autenticar_db_inhabilitado(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AUTH_SOURCE", "db")
    conn, _ = _db_mock(("andrew", hash_password("secreta", iterations=1000), "inactive"))
    monkeypatch.setattr(auth, "_conexion", lambda: conn)

    with pytest.raises(AuthError, match="inhabilitada"):
        autenticar_usuario("andrew", "secreta")


def test_autenticar_db_password_incorrecta(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AUTH_SOURCE", "db")
    conn, _ = _db_mock(("andrew", hash_password("secreta", iterations=1000), "active"))
    monkeypatch.setattr(auth, "_conexion", lambda: conn)

    with pytest.raises(AuthError, match="incorrectos"):
        autenticar_usuario("andrew", "mal")


def test_auto_hace_fallback_a_env_si_db_falla(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("AUTH_SOURCE", "auto")
    monkeypatch.setenv("app_user", "local")
    monkeypatch.setenv("app_password", "clave")

    def fallar_db(usuario, clave):
        raise AuthError("sin conexión")

    monkeypatch.setattr(auth, "_autenticar_usuario_db", fallar_db)

    usuario = autenticar_usuario("local", "clave")
    assert usuario.username == "local"
    assert usuario.estado == "active"
