"""Pruebas del inicio de sesión con Supabase Auth (sin red)."""

from __future__ import annotations

import io
import urllib.error
from pathlib import Path

import pytest

from simat import auth
from simat.auth import AccesoDenegadoError, AuthError, autenticar_usuario, consultar_acceso

CONTEXTO = {
    "username": "andrew",
    "rol": "usuario",
    "user_state": "active",
    "institucion_estado": None,
    "vencida": False,
}


@pytest.fixture
def servidor(monkeypatch: pytest.MonkeyPatch):
    """Simula Supabase; guarda las llamadas y permite cambiar las respuestas."""
    respuestas = {
        "token": (200, {"access_token": "tok"}),
        "mi_contexto": (200, dict(CONTEXTO)),
    }
    llamadas = []

    def falso(metodo, ruta, cuerpo=None, token=None):
        llamadas.append((ruta, cuerpo, token))
        return respuestas["mi_contexto" if "mi_contexto" in ruta else "token"]

    monkeypatch.setattr(auth, "_http_json", falso)
    return respuestas, llamadas


def test_login_correcto(servidor) -> None:
    _, llamadas = servidor
    usuario = autenticar_usuario(" Andrew ", "secreta")
    assert (usuario.username, usuario.estado, usuario.rol) == ("andrew", "active", "usuario")
    assert llamadas[0][1] == {"email": "andrew@edusync.local", "password": "secreta"}
    # El contexto se pide con la sesión de la persona, no solo con la llave pública.
    assert llamadas[1][2] == "tok"


def test_admite_correo_real(servidor) -> None:
    autenticar_usuario("Admin@Correo.com", "x")
    assert servidor[1][0][1]["email"] == "admin@correo.com"


@pytest.mark.parametrize("usuario,clave", [("", "x"), ("  ", "x"), ("andrew", "")])
def test_campos_vacios_no_llaman_al_servidor(servidor, usuario, clave) -> None:
    with pytest.raises(AuthError, match="Ingresa"):
        autenticar_usuario(usuario, clave)
    assert servidor[1] == []


@pytest.mark.parametrize(
    "respuesta,mensaje",
    [
        ((400, {"error_code": "invalid_credentials"}), "incorrectos"),
        ((400, {"error_code": "email_not_confirmed"}), "activada"),
        ((400, {"error_code": "user_banned"}), "inhabilitada"),
        ((429, {}), "Demasiados intentos"),
        ((500, None), "conectar"),
        ((200, {}), "conectar"),
    ],
)
def test_login_rechazado(servidor, respuesta, mensaje) -> None:
    respuestas, llamadas = servidor
    respuestas["token"] = respuesta
    with pytest.raises(AuthError, match=mensaje):
        autenticar_usuario("andrew", "x")
    assert len(llamadas) == 1


@pytest.mark.parametrize(
    "cambio,mensaje",
    [
        ({"user_state": "suspended"}, "inhabilitada"),
        ({"user_state": None}, "inhabilitada"),
        ({"institucion_estado": "suspendida"}, "institución está suspendido"),
        ({"vencida": True}, "vencida"),
    ],
)
def test_acceso_no_vigente(servidor, cambio, mensaje) -> None:
    servidor[0]["mi_contexto"] = (200, CONTEXTO | cambio)
    with pytest.raises(AuthError, match=mensaje):
        autenticar_usuario("andrew", "x")


@pytest.mark.parametrize("respuesta,mensaje", [((200, None), "no tiene acceso"), ((404, {}), "conectar")])
def test_sin_perfil_o_sin_servicio_no_entra(servidor, respuesta, mensaje) -> None:
    servidor[0]["mi_contexto"] = respuesta
    with pytest.raises(AuthError, match=mensaje):
        autenticar_usuario("andrew", "x")


def test_suspension_se_detecta_con_la_sesion_abierta(servidor) -> None:
    sesion = autenticar_usuario("andrew", "x").sesion
    assert consultar_acceso(sesion)["username"] == "andrew"
    servidor[0]["mi_contexto"] = (200, CONTEXTO | {"user_state": "suspended"})
    with pytest.raises(AccesoDenegadoError, match="inhabilitada"):
        consultar_acceso(sesion)
    # Un fallo del servidor no significa que la cuenta esté suspendida.
    servidor[0]["mi_contexto"] = (503, None)
    with pytest.raises(AuthError) as fallo:
        consultar_acceso(sesion)
    assert not isinstance(fallo.value, AccesoDenegadoError)


def test_sesion_vencida_se_renueva_una_vez(monkeypatch) -> None:
    llamadas = []

    def falso(metodo, ruta, cuerpo=None, token=None):
        llamadas.append((ruta, cuerpo, token))
        if "refresh_token" in ruta:
            return 200, {"access_token": "nuevo", "refresh_token": "r2"}
        return (200, "ok") if token == "nuevo" else (401, {})

    monkeypatch.setattr(auth, "_http_json", falso)
    sesion = auth.SesionServidor("viejo", "r1")
    assert sesion.llamar("mi_contexto") == (200, "ok")
    assert llamadas[1][1] == {"refresh_token": "r1"}
    sesion.llamar("mi_contexto")
    assert len(llamadas) == 4


@pytest.mark.parametrize("estado,denegado", [(400, True), (500, False)])
def test_sesion_que_no_se_puede_renovar(monkeypatch, estado, denegado) -> None:
    monkeypatch.setattr(
        auth, "_http_json", lambda m, ruta, *a: (estado if "refresh" in ruta else 401, {})
    )
    with pytest.raises(AuthError) as fallo:
        auth.SesionServidor("viejo", "r1").llamar("mi_contexto")
    assert isinstance(fallo.value, AccesoDenegadoError) is denegado


def test_env_no_permite_saltarse_el_login(servidor, monkeypatch) -> None:
    servidor[0]["token"] = (400, {"error_code": "invalid_credentials"})
    for clave, valor in {
        "AUTH_SOURCE": "env",
        "app_user": "intruso",
        "app_password": "123",
        "SUPABASE_URL": "https://falso.test",
    }.items():
        monkeypatch.setenv(clave, valor)
    with pytest.raises(AuthError, match="incorrectos"):
        autenticar_usuario("intruso", "123")
    assert "falso" not in auth.SUPABASE_URL


def test_http_json_errores(monkeypatch) -> None:
    def responder(error):
        def abrir(peticion, timeout):
            raise error
        monkeypatch.setattr(auth.urllib.request, "urlopen", abrir)

    responder(urllib.error.HTTPError("u", 400, "x", {}, io.BytesIO(b'{"error_code": "z"}')))
    assert auth._http_json("GET", "/x") == (400, {"error_code": "z"})
    responder(urllib.error.HTTPError("u", 502, "x", {}, io.BytesIO(b"<html>")))
    assert auth._http_json("GET", "/x") == (502, None)
    for error in (urllib.error.URLError("sin red"), TimeoutError()):
        responder(error)
        with pytest.raises(AuthError, match="conexión"):
            auth._http_json("GET", "/x")


def test_el_cliente_no_contiene_accesos_privados() -> None:
    raiz = Path(auth.__file__).parent
    texto = (raiz / "auth.py").read_text(encoding="utf-8")
    assert "psycopg" not in texto and "getenv" not in texto
    assert auth.SUPABASE_LLAVE_PUBLICA.startswith("sb_publishable_")
