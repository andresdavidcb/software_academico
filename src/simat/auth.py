"""Autenticación de usuarios de EduSync contra Supabase (PostgreSQL)."""

from __future__ import annotations

import base64
import hashlib
import hmac
import os
import secrets
from dataclasses import dataclass

from simat.entorno import cargar_env

try:
    import psycopg
except Exception:  # pragma: no cover - dependencia opcional en runtime
    psycopg = None  # type: ignore[assignment]


@dataclass(frozen=True)
class UsuarioApp:
    username: str
    estado: str
    rol: str = "usuario"


class AuthError(RuntimeError):
    """Error de autenticación/conexión."""


def _obtener_db_url() -> str:
    cargar_env()
    url = (os.getenv("SUPABASE_DB_URL") or "").strip()
    if url:
        if url.startswith("http://") or url.startswith("https://"):
            raise AuthError(
                "SUPABASE_DB_URL debe ser la URI de conexión PostgreSQL (postgresql://...), "
                "no la URL REST de Supabase."
            )
        return url

    # Compatibilidad con variables separadas.
    host = (os.getenv("SUPABASE_DB_HOST") or "").strip()
    name = (os.getenv("SUPABASE_DB_NAME") or "").strip()
    user = (os.getenv("SUPABASE_DB_USER") or "").strip()
    password = os.getenv("SUPABASE_DB_PASSWORD") or ""
    port = (os.getenv("SUPABASE_DB_PORT") or "5432").strip()
    sslmode = (os.getenv("SUPABASE_DB_SSLMODE") or "require").strip()
    if all([host, name, user, password]):
        return (
            f"host={host} port={port} dbname={name} user={user} "
            f"password={password} sslmode={sslmode}"
        )

    raise AuthError(
        "Falta configuración de base de datos. Define SUPABASE_DB_URL en .env."
    )


def _conexion():
    if psycopg is None:
        raise AuthError("No está instalado el conector de base de datos (psycopg).")
    return psycopg.connect(_obtener_db_url(), connect_timeout=10)


def hash_password(password: str, iterations: int = 200_000) -> str:
    """Genera hash PBKDF2-SHA256 compatible con este módulo."""
    salt = secrets.token_bytes(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)
    return "pbkdf2_sha256${}${}${}".format(
        iterations,
        base64.b64encode(salt).decode("ascii"),
        base64.b64encode(dk).decode("ascii"),
    )


def verificar_password(password: str, password_hash: str) -> bool:
    """Verifica contraseña contra hash PBKDF2 o texto plano legado."""
    if not password_hash:
        return False
    if not password_hash.startswith("pbkdf2_sha256$"):
        # Compatibilidad temporal con contraseña en texto plano.
        return hmac.compare_digest(password, password_hash)

    try:
        _, iter_str, salt_b64, hash_b64 = password_hash.split("$", 3)
        iterations = int(iter_str)
        salt = base64.b64decode(salt_b64.encode("ascii"))
        esperado = base64.b64decode(hash_b64.encode("ascii"))
    except Exception:
        return False

    calculado = hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), salt, iterations
    )
    return hmac.compare_digest(calculado, esperado)


def _obtener_tabla_usuarios() -> str:
    cargar_env()
    tabla = (os.getenv("SUPABASE_USERS_TABLE") or "users").strip()
    # Seguridad básica: solo permitir nombre simple de tabla.
    if not tabla.replace("_", "").isalnum():
        return "users"
    return tabla


def _obtener_fuente_auth() -> str:
    """Fuente de autenticación: db, env o auto."""
    cargar_env()
    fuente = (os.getenv("AUTH_SOURCE") or "auto").strip().lower()
    if fuente in {"db", "env", "auto"}:
        return fuente
    return "auto"


def _credenciales_env_configuradas() -> bool:
    user = (os.getenv("app_user") or os.getenv("APP_USER") or "").strip()
    password = os.getenv("app_password") or os.getenv("APP_PASSWORD") or ""
    return bool(user and password)


def autenticar_usuario_env(username: str, password: str) -> UsuarioApp:
    """Autenticación temporal/local usando credenciales del .env."""
    cargar_env()
    esperado_user = (os.getenv("app_user") or os.getenv("APP_USER") or "").strip()
    esperado_pass = os.getenv("app_password") or os.getenv("APP_PASSWORD") or ""
    if not esperado_user or not esperado_pass:
        raise AuthError("Faltan app_user/app_password en .env para login temporal.")
    if (username or "").strip() != esperado_user or (password or "") != esperado_pass:
        raise AuthError("Usuario o contraseña incorrectos.")
    return UsuarioApp(username=esperado_user, estado="active", rol="admin")


def autenticar_usuario(username: str, password: str) -> UsuarioApp:
    """Valida usuario/contraseña y estado.

    Fuente flexible:
    - AUTH_SOURCE=db  -> solo base de datos (Supabase)
    - AUTH_SOURCE=env -> solo .env (temporal)
    - AUTH_SOURCE=auto (default) -> intenta DB y si falla usa .env si está configurado
    """
    usuario = (username or "").strip()
    clave = password or ""
    if not usuario or not clave:
        raise AuthError("Ingresa usuario y contraseña.")

    fuente = _obtener_fuente_auth()
    if fuente == "env":
        return autenticar_usuario_env(usuario, clave)

    if fuente == "db":
        return _autenticar_usuario_db(usuario, clave)

    # auto
    try:
        return _autenticar_usuario_db(usuario, clave)
    except AuthError as error_db:
        if _credenciales_env_configuradas():
            try:
                return autenticar_usuario_env(usuario, clave)
            except AuthError:
                pass
        raise error_db


def _autenticar_usuario_db(username: str, password: str) -> UsuarioApp:
    """Valida usuario/contraseña y estado en Supabase/Postgres."""
    usuario = (username or "").strip()
    clave = password or ""

    tabla = _obtener_tabla_usuarios()
    consultas = [
        (
            f"""
            select name, password, user_state
            from public.{tabla}
            where lower(name) = lower(%s)
            limit 1
            """,
            "name_password_user_state",
        ),
        # Compatibilidad con esquema anterior.
        (
            """
            select username, password_hash, estado, coalesce(rol, 'usuario') as rol
            from public.app_usuarios
            where lower(username) = lower(%s)
            limit 1
            """,
            "app_usuarios",
        ),
    ]

    fila = None
    esquema = None
    errores_consulta: dict[str, Exception] = {}
    try:
        with _conexion() as conn:
            with conn.cursor() as cur:
                for consulta, nombre_esquema in consultas:
                    try:
                        cur.execute(consulta, (usuario,))
                        fila = cur.fetchone()
                        esquema = nombre_esquema
                        if fila is not None:
                            break
                    except Exception as e:
                        # Si la tabla no existe, probar siguiente esquema.
                        tabla_ref = (
                            f"public.{tabla}"
                            if nombre_esquema == "name_password_user_state"
                            else "public.app_usuarios"
                        )
                        errores_consulta[tabla_ref] = e
                        conn.rollback()
                        continue
    except AuthError:
        raise
    except Exception as error:
        raise AuthError(f"No se pudo conectar con la base de datos: {error}") from error

    if fila is None and errores_consulta and esquema is None:
        primaria = f"public.{tabla}"
        if primaria in errores_consulta:
            detalle = errores_consulta[primaria]
        else:
            primera_tabla, detalle = next(iter(errores_consulta.items()))
        raise AuthError(
            f"No se pudo consultar la tabla '{primaria}' de la base de datos "
            f"(revisa SUPABASE_USERS_TABLE): {detalle}"
        ) from detalle

    if not fila:
        raise AuthError("Usuario o contraseña incorrectos.")

    if esquema == "app_usuarios":
        username_db, password_hash_db, estado, rol = fila
        if not verificar_password(clave, password_hash_db or ""):
            raise AuthError("Usuario o contraseña incorrectos.")
        estado_normalizado = str(estado or "").strip().lower()
        if estado_normalizado != "activo":
            raise AuthError("Tu cuenta está inhabilitada. Contacta al administrador.")
        return UsuarioApp(
            username=str(username_db),
            estado=estado_normalizado,
            rol=str(rol or "usuario"),
        )

    username_db, password_db, user_state = fila
    if not verificar_password(clave, password_db or ""):
        raise AuthError("Usuario o contraseña incorrectos.")

    estado_normalizado = str(user_state or "").strip().lower()
    if estado_normalizado != "active":
        raise AuthError("Tu cuenta está inhabilitada. Contacta al administrador.")

    return UsuarioApp(
        username=str(username_db),
        estado=estado_normalizado,
        rol="usuario",
    )
