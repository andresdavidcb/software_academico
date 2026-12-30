"""Autenticación de usuarios de EduSync con Supabase Auth (HTTPS).

La aplicación solo conoce datos públicos (``supabase_publico``). La contraseña la
comprueba el servidor, y ``mi_contexto()`` indica el rol y si el acceso está vigente.
"""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Any

from simat.supabase_publico import (
    DOMINIO_CORREO_INTERNO,
    SUPABASE_LLAVE_PUBLICA,
    SUPABASE_URL,
)

TIEMPO_MAXIMO_S = 15

MSG_SIN_CONEXION = (
    "No se pudo conectar con el servidor de EduSync. "
    "Revisa tu conexión a internet e intenta de nuevo."
)


@dataclass(frozen=True)
class UsuarioApp:
    username: str
    estado: str
    rol: str = "usuario"


class AuthError(RuntimeError):
    """Error de autenticación/conexión, con un mensaje apto para el usuario."""


def _http_json(
    metodo: str, ruta: str, cuerpo: dict[str, Any] | None = None, token: str | None = None
) -> tuple[int, Any]:
    """Llama a Supabase y devuelve ``(código HTTP, respuesta JSON)``."""
    peticion = urllib.request.Request(
        SUPABASE_URL + ruta,
        data=None if cuerpo is None else json.dumps(cuerpo).encode("utf-8"),
        method=metodo,
        headers={"apikey": SUPABASE_LLAVE_PUBLICA, "Content-Type": "application/json"},
    )
    if token:
        peticion.add_header("Authorization", f"Bearer {token}")
    try:
        try:
            with urllib.request.urlopen(peticion, timeout=TIEMPO_MAXIMO_S) as respuesta:
                estado, crudo = respuesta.status, respuesta.read()
        except urllib.error.HTTPError as error:
            estado, crudo = error.code, error.read()
    except OSError as error:
        raise AuthError(MSG_SIN_CONEXION) from error
    try:
        return estado, json.loads(crudo) if crudo else None
    except ValueError:
        return estado, None


def correo_de_usuario(usuario: str) -> str:
    """Correo con el que Supabase identifica a la persona (interno si no es un correo)."""
    usuario = usuario.strip().lower()
    return usuario if "@" in usuario else f"{usuario}@{DOMINIO_CORREO_INTERNO}"


def _iniciar_sesion(usuario: str, contrasena: str) -> str:
    """Comprueba la contraseña en el servidor y devuelve el token de la sesión."""
    estado, datos = _http_json(
        "POST",
        "/auth/v1/token?grant_type=password",
        {"email": correo_de_usuario(usuario), "password": contrasena},
    )
    datos = datos if isinstance(datos, dict) else {}
    if estado == 200 and datos.get("access_token"):
        return str(datos["access_token"])
    if estado == 429:
        raise AuthError("Demasiados intentos. Espera unos minutos e intenta de nuevo.")
    if datos.get("error_code") == "email_not_confirmed":
        raise AuthError("Tu cuenta aún no está activada. Contacta al administrador.")
    if datos.get("error_code") == "user_banned":
        raise AuthError("Tu cuenta está inhabilitada. Contacta al administrador.")
    if datos.get("error_code") in {"invalid_credentials", "validation_failed"}:
        raise AuthError("Usuario o contraseña incorrectos.")
    raise AuthError(MSG_SIN_CONEXION)


def autenticar_usuario(username: str, password: str) -> UsuarioApp:
    """Valida usuario, contraseña y vigencia del acceso."""
    usuario = (username or "").strip()
    if not usuario or not password:
        raise AuthError("Ingresa usuario y contraseña.")

    token = _iniciar_sesion(usuario, password)
    estado, contexto = _http_json("POST", "/rest/v1/rpc/mi_contexto", {}, token)
    if estado != 200:
        raise AuthError(MSG_SIN_CONEXION)
    if not isinstance(contexto, dict) or not contexto.get("username"):
        raise AuthError("Tu usuario no tiene acceso a EduSync. Contacta al administrador.")
    if contexto.get("user_state") != "active":
        raise AuthError("Tu cuenta está inhabilitada. Contacta al administrador.")
    if contexto.get("institucion_estado") not in (None, "activa"):
        raise AuthError("El acceso de tu institución está suspendido. Contacta al administrador.")
    if contexto.get("vencida"):
        raise AuthError("La licencia de tu cuenta está vencida. Contacta al administrador.")

    return UsuarioApp(
        username=str(contexto["username"]),
        estado="active",
        rol=str(contexto.get("rol") or "usuario"),
    )
