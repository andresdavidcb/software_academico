"""Autenticación de usuarios de EduSync con Supabase Auth (HTTPS).

La aplicación solo conoce datos públicos (``supabase_publico``). La contraseña la
comprueba el servidor, y ``mi_contexto()`` indica el rol y si el acceso está vigente.
"""

from __future__ import annotations

import json
import threading
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from typing import Any, Callable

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


MSG_SESION_VENCIDA = "Tu sesión venció. Inicia sesión de nuevo."


class AuthError(RuntimeError):
    """Error de autenticación/conexión, con un mensaje apto para el usuario."""


class AccesoDenegadoError(AuthError):
    """La cuenta ya no puede usar EduSync (a diferencia de un fallo de conexión)."""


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


class SesionServidor:
    """Sesión abierta en Supabase.

    ``al_renovar`` recibe los tokens nuevos cada vez que cambian: el de renovación es de un
    solo uso, así que una copia guardada debe actualizarse.
    """

    def __init__(self, token: str, token_renovacion: str = "") -> None:
        self._token = token
        self._token_renovacion = token_renovacion
        self._candado = threading.Lock()
        self.al_renovar: Callable[[str, str], None] | None = None

    @property
    def tokens(self) -> tuple[str, str]:
        return self._token, self._token_renovacion

    def llamar(self, funcion: str, cuerpo: dict[str, Any] | None = None) -> tuple[int, Any]:
        """Ejecuta una función del servidor; renueva la sesión si venció (1 hora)."""
        ruta = f"/rest/v1/rpc/{funcion}"
        token = self._token
        estado, datos = _http_json("POST", ruta, cuerpo or {}, token)
        if estado != 401:
            return estado, datos
        self._renovar(token)
        estado, datos = _http_json("POST", ruta, cuerpo or {}, self._token)
        if estado == 401:
            raise AccesoDenegadoError(MSG_SESION_VENCIDA)
        return estado, datos

    def _renovar(self, token_vencido: str) -> None:
        with self._candado:
            if self._token != token_vencido:
                return  # Otro hilo ya la renovó; el token de renovación es de un solo uso.
            estado, datos = _http_json(
                "POST",
                "/auth/v1/token?grant_type=refresh_token",
                {"refresh_token": self._token_renovacion},
            )
            if estado == 200 and isinstance(datos, dict) and datos.get("access_token"):
                self._token = str(datos["access_token"])
                self._token_renovacion = str(datos.get("refresh_token") or "")
                if self.al_renovar is not None:
                    self.al_renovar(*self.tokens)
                return
            if estado in (400, 401, 403):
                raise AccesoDenegadoError(MSG_SESION_VENCIDA)
            raise AuthError(MSG_SIN_CONEXION)


@dataclass(frozen=True)
class UsuarioApp:
    username: str
    estado: str
    rol: str = "usuario"
    sesion: SesionServidor | None = field(default=None, repr=False, compare=False)


def _iniciar_sesion(usuario: str, contrasena: str) -> SesionServidor:
    """Comprueba la contraseña en el servidor y devuelve la sesión abierta."""
    estado, datos = _http_json(
        "POST",
        "/auth/v1/token?grant_type=password",
        {"email": correo_de_usuario(usuario), "password": contrasena},
    )
    datos = datos if isinstance(datos, dict) else {}
    if estado == 200 and datos.get("access_token"):
        return SesionServidor(
            str(datos["access_token"]), str(datos.get("refresh_token") or "")
        )
    if estado == 429:
        raise AuthError("Demasiados intentos. Espera unos minutos e intenta de nuevo.")
    if datos.get("error_code") == "email_not_confirmed":
        raise AuthError("Tu cuenta aún no está activada. Contacta al administrador.")
    if datos.get("error_code") == "user_banned":
        raise AuthError("Tu cuenta está inhabilitada. Contacta al administrador.")
    if datos.get("error_code") in {"invalid_credentials", "validation_failed"}:
        raise AuthError("Usuario o contraseña incorrectos.")
    raise AuthError(MSG_SIN_CONEXION)


def consultar_acceso(sesion: SesionServidor) -> dict[str, Any]:
    """Devuelve el contexto de la persona, o ``AccesoDenegadoError`` si no puede entrar."""
    estado, contexto = sesion.llamar("mi_contexto")
    if estado != 200:
        raise AuthError(MSG_SIN_CONEXION)
    if not isinstance(contexto, dict) or not contexto.get("username"):
        raise AccesoDenegadoError(
            "Tu usuario no tiene acceso a EduSync. Contacta al administrador."
        )
    if contexto.get("user_state") != "active":
        raise AccesoDenegadoError("Tu cuenta está inhabilitada. Contacta al administrador.")
    if contexto.get("institucion_estado") not in (None, "activa"):
        raise AccesoDenegadoError(
            "El acceso de tu institución está suspendido. Contacta al administrador."
        )
    if contexto.get("vencida"):
        raise AccesoDenegadoError(
            "La licencia de tu cuenta está vencida. Contacta al administrador."
        )
    return contexto


def autenticar_usuario(username: str, password: str) -> UsuarioApp:
    """Valida usuario, contraseña y vigencia del acceso."""
    usuario = (username or "").strip()
    if not usuario or not password:
        raise AuthError("Ingresa usuario y contraseña.")

    return usuario_de_sesion(_iniciar_sesion(usuario, password))


def usuario_de_sesion(sesion: SesionServidor) -> UsuarioApp:
    """Datos de la persona dueña de la sesión, si su acceso sigue vigente."""
    contexto = consultar_acceso(sesion)
    return UsuarioApp(
        username=str(contexto["username"]),
        estado="active",
        rol=str(contexto.get("rol") or "usuario"),
        sesion=sesion,
    )
