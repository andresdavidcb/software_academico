from __future__ import annotations

import base64
import ctypes
import os
import sqlite3
import sys
from ctypes import wintypes
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from simat.entorno import cargar_env


class _DATA_BLOB(ctypes.Structure):
    _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_byte))]


def _obtener_ruta_modelo() -> Path:
    """Carpeta ``modelo/`` junto al proyecto o al ejecutable."""
    cargar_env()
    override = (os.getenv("EDUSYNC_MODELO_DIR") or "").strip()
    if override:
        return Path(override)
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent / "modelo"
    return Path(__file__).resolve().parents[2] / "modelo"


def ruta_base_datos() -> Path:
    return _obtener_ruta_modelo() / "edusync.db"


def ruta_carpeta_modelo() -> Path:
    """Carpeta pública ``modelo/`` (junto al ejecutable o al proyecto)."""
    return _obtener_ruta_modelo()


def _proteger_dpapi(texto_plano: str) -> str:
    """Cifra un texto con DPAPI (usuario actual de Windows) y devuelve base64."""
    if not texto_plano:
        return ""
    raw = texto_plano.encode("utf-8")
    buffer_in = ctypes.create_string_buffer(raw, len(raw))
    blob_in = _DATA_BLOB(len(raw), ctypes.cast(buffer_in, ctypes.POINTER(ctypes.c_byte)))
    blob_out = _DATA_BLOB()
    crypt32 = ctypes.windll.crypt32
    kernel32 = ctypes.windll.kernel32
    crypt32.CryptProtectData.argtypes = [
        ctypes.POINTER(_DATA_BLOB),
        wintypes.LPCWSTR,
        ctypes.POINTER(_DATA_BLOB),
        ctypes.c_void_p,
        ctypes.c_void_p,
        wintypes.DWORD,
        ctypes.POINTER(_DATA_BLOB),
    ]
    crypt32.CryptProtectData.restype = wintypes.BOOL
    if not crypt32.CryptProtectData(
        ctypes.byref(blob_in), "EduSync", None, None, None, 0, ctypes.byref(blob_out)
    ):
        raise OSError("No se pudo proteger la contraseña con DPAPI.")
    try:
        cifrado = ctypes.string_at(blob_out.pbData, blob_out.cbData)
        return base64.b64encode(cifrado).decode("ascii")
    finally:
        kernel32.LocalFree(blob_out.pbData)


def _desproteger_dpapi(valor: str) -> str:
    """Descifra un valor base64 protegido con DPAPI."""
    if not valor:
        return ""
    raw = base64.b64decode(valor.encode("ascii"))
    buffer_in = ctypes.create_string_buffer(raw, len(raw))
    blob_in = _DATA_BLOB(len(raw), ctypes.cast(buffer_in, ctypes.POINTER(ctypes.c_byte)))
    blob_out = _DATA_BLOB()
    crypt32 = ctypes.windll.crypt32
    kernel32 = ctypes.windll.kernel32
    crypt32.CryptUnprotectData.argtypes = [
        ctypes.POINTER(_DATA_BLOB),
        ctypes.POINTER(wintypes.LPWSTR),
        ctypes.POINTER(_DATA_BLOB),
        ctypes.c_void_p,
        ctypes.c_void_p,
        wintypes.DWORD,
        ctypes.POINTER(_DATA_BLOB),
    ]
    crypt32.CryptUnprotectData.restype = wintypes.BOOL
    if not crypt32.CryptUnprotectData(
        ctypes.byref(blob_in), None, None, None, None, 0, ctypes.byref(blob_out)
    ):
        raise OSError("No se pudo leer la contraseña protegida (DPAPI).")
    try:
        datos = ctypes.string_at(blob_out.pbData, blob_out.cbData)
        return datos.decode("utf-8")
    finally:
        kernel32.LocalFree(blob_out.pbData)


def conectar() -> sqlite3.Connection:
    ruta = ruta_base_datos()
    ruta.parent.mkdir(parents=True, exist_ok=True)
    conexion = sqlite3.connect(ruta)
    conexion.row_factory = sqlite3.Row
    conexion.execute("PRAGMA journal_mode=WAL")
    conexion.execute("PRAGMA foreign_keys=ON")
    _inicializar(conexion)
    return conexion


def _inicializar(conexion: sqlite3.Connection) -> None:
    conexion.executescript(
        """
        CREATE TABLE IF NOT EXISTS institucion (
            id INTEGER PRIMARY KEY CHECK (id = 1),
            nombre TEXT NOT NULL DEFAULT '',
            actualizado_en TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS credenciales_portal (
            portal TEXT PRIMARY KEY,
            url TEXT NOT NULL DEFAULT '',
            usuario TEXT NOT NULL DEFAULT '',
            contrasena_protegida TEXT NOT NULL DEFAULT '',
            actualizado_en TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS estado_procesos (
            usuario TEXT NOT NULL,
            proceso_id TEXT NOT NULL,
            completado INTEGER NOT NULL DEFAULT 0,
            ultima_ejecucion TEXT,
            nombre_usuario TEXT NOT NULL DEFAULT '',
            actualizado_en TEXT NOT NULL,
            PRIMARY KEY (usuario, proceso_id)
        );
        """
    )
    ahora = datetime.now().isoformat(timespec="seconds")

    # Migración: ampliar credenciales_portal si la tabla vieja tenía CHECK restrictivo.
    fila_sql = conexion.execute(
        "SELECT sql FROM sqlite_master WHERE type='table' AND name='credenciales_portal'"
    ).fetchone()
    sql_tabla = ((fila_sql["sql"] if fila_sql else "") or "").upper()
    if "CHECK" in sql_tabla and "HUMANO" not in sql_tabla:
        conexion.executescript(
            """
            ALTER TABLE credenciales_portal RENAME TO credenciales_portal_old;
            CREATE TABLE credenciales_portal (
                portal TEXT PRIMARY KEY,
                url TEXT NOT NULL DEFAULT '',
                usuario TEXT NOT NULL DEFAULT '',
                contrasena_protegida TEXT NOT NULL DEFAULT '',
                actualizado_en TEXT NOT NULL
            );
            INSERT OR IGNORE INTO credenciales_portal (portal, url, usuario, contrasena_protegida, actualizado_en)
                SELECT portal, url, usuario, contrasena_protegida, actualizado_en FROM credenciales_portal_old;
            DROP TABLE credenciales_portal_old;
            """
        )

    # Migración suave: columnas que pueden faltar en BD existentes.
    columnas_portal = {
        fila["name"]
        for fila in conexion.execute("PRAGMA table_info(credenciales_portal)").fetchall()
    }
    if "url" not in columnas_portal:
        conexion.execute(
            "ALTER TABLE credenciales_portal ADD COLUMN url TEXT NOT NULL DEFAULT ''"
        )

    columnas_inst = {
        fila["name"]
        for fila in conexion.execute("PRAGMA table_info(institucion)").fetchall()
    }
    for columna in ("documento_identificacion", "nombre_rector", "firma_digital"):
        if columna not in columnas_inst:
            conexion.execute(
                f"ALTER TABLE institucion ADD COLUMN {columna} TEXT NOT NULL DEFAULT ''"
            )

    conexion.execute(
        "INSERT OR IGNORE INTO institucion (id, nombre, documento_identificacion, nombre_rector, firma_digital, actualizado_en) "
        "VALUES (1, '', '', '', '', ?)",
        (ahora,),
    )
    for portal in ("SGES", "SIMAT", "HUMANO"):
        conexion.execute(
            "INSERT OR IGNORE INTO credenciales_portal (portal, url, usuario, contrasena_protegida, actualizado_en) "
            "VALUES (?, '', '', '', ?)",
            (portal, ahora),
        )
    conexion.commit()


@dataclass
class ConfiguracionInstitucion:
    nombre: str = ""
    documento_identificacion: str = ""
    nombre_rector: str = ""
    firma_digital: str = ""


@dataclass
class CredencialesPortal:
    portal: str
    url: str
    usuario: str
    contrasena: str


def obtener_configuracion() -> ConfiguracionInstitucion:
    with conectar() as conexion:
        fila = conexion.execute(
            "SELECT nombre, documento_identificacion, nombre_rector, firma_digital FROM institucion WHERE id = 1"
        ).fetchone()
    if not fila:
        return ConfiguracionInstitucion()
    return ConfiguracionInstitucion(
        nombre=fila["nombre"] or "",
        documento_identificacion=fila["documento_identificacion"] or "",
        nombre_rector=fila["nombre_rector"] or "",
        firma_digital=fila["firma_digital"] or "",
    )


def guardar_configuracion(
    *,
    nombre_institucion: str,
    documento_identificacion: str = "",
    nombre_rector: str = "",
    firma_digital: str = "",
) -> None:
    ahora = datetime.now().isoformat(timespec="seconds")
    with conectar() as conexion:
        conexion.execute(
            """
            UPDATE institucion
            SET nombre = ?, documento_identificacion = ?, nombre_rector = ?, firma_digital = ?, actualizado_en = ?
            WHERE id = 1
            """,
            (
                nombre_institucion.strip(),
                documento_identificacion.strip(),
                nombre_rector.strip(),
                firma_digital.strip(),
                ahora,
            ),
        )
        conexion.commit()


def obtener_credenciales_portal(portal: str) -> CredencialesPortal:
    portal = portal.upper().strip()
    with conectar() as conexion:
        fila = conexion.execute(
            "SELECT portal, url, usuario, contrasena_protegida FROM credenciales_portal WHERE portal = ?",
            (portal,),
        ).fetchone()
    if fila is None:
        return CredencialesPortal(portal=portal, url="", usuario="", contrasena="")
    contrasena = ""
    protegido = fila["contrasena_protegida"] or ""
    if protegido:
        contrasena = _desproteger_dpapi(protegido)
    return CredencialesPortal(
        portal=fila["portal"],
        url=fila["url"] or "",
        usuario=fila["usuario"] or "",
        contrasena=contrasena,
    )


def guardar_credenciales_portal(
    portal: str, *, usuario: str, contrasena: str, url: str | None = None
) -> None:
    portal = portal.upper().strip()
    if portal not in {"SGES", "SIMAT", "HUMANO"}:
        raise ValueError(f"Portal no soportado: {portal}")
    ahora = datetime.now().isoformat(timespec="seconds")
    protegido = _proteger_dpapi(contrasena)
    with conectar() as conexion:
        if url is None:
            conexion.execute(
                "UPDATE credenciales_portal SET usuario = ?, contrasena_protegida = ?, actualizado_en = ? "
                "WHERE portal = ?",
                (usuario.strip(), protegido, ahora, portal),
            )
        else:
            conexion.execute(
                "UPDATE credenciales_portal SET url = ?, usuario = ?, contrasena_protegida = ?, actualizado_en = ? "
                "WHERE portal = ?",
                (url.strip(), usuario.strip(), protegido, ahora, portal),
            )
        conexion.commit()


# ------------------- Completitud de configuración obligatoria ------------------- #

PESTA_DATOS_INST = "Datos institucionales"
PESTA_SIMAT = "SIMAT"
PESTA_SGES = "SGES"
PESTA_HUMANO = "Humano en línea"


def _archivo_firma_existe(ruta: str) -> bool:
    texto = (ruta or "").strip()
    if not texto:
        return False
    p = Path(texto)
    if p.is_absolute():
        candidatos = [p]
    else:
        # Rutas relativas se interpretan respecto a la carpeta modelo de EduSync
        # (no respecto al directorio de trabajo desde el que se abrió la app).
        carpeta_modelo = _obtener_ruta_modelo()
        candidatos = [
            carpeta_modelo / p.name,
            carpeta_modelo / p,
            carpeta_modelo.parent / p,
        ]
    for candidato in candidatos:
        try:
            if candidato.is_file():
                return True
        except OSError:
            continue
    return False


def evaluar_pendientes_configuracion(
    institucion: ConfiguracionInstitucion,
    credenciales: dict[str, CredencialesPortal],
    *,
    firma_existe: bool,
) -> list[tuple[str, str]]:
    """Devuelve lista de (pestaña, campo) obligatorios aún sin diligenciar."""
    pendientes: list[tuple[str, str]] = []

    def lleno(valor: str | None) -> bool:
        return bool((valor or "").strip())

    if not lleno(institucion.nombre):
        pendientes.append((PESTA_DATOS_INST, "Nombre de la institución"))
    if not lleno(institucion.documento_identificacion):
        pendientes.append((PESTA_DATOS_INST, "Documento de identificación"))
    if not lleno(institucion.nombre_rector):
        pendientes.append((PESTA_DATOS_INST, "Nombre del rector"))
    if not lleno(institucion.firma_digital) or not firma_existe:
        pendientes.append((PESTA_DATOS_INST, "Firma digital"))

    simat = credenciales.get("SIMAT") or CredencialesPortal("SIMAT", "", "", "")
    if not lleno(simat.usuario):
        pendientes.append((PESTA_SIMAT, "Usuario"))
    if not lleno(simat.contrasena):
        pendientes.append((PESTA_SIMAT, "Contraseña"))

    sges = credenciales.get("SGES") or CredencialesPortal("SGES", "", "", "")
    if not lleno(sges.url):
        pendientes.append((PESTA_SGES, "Página web"))
    if not lleno(sges.usuario):
        pendientes.append((PESTA_SGES, "Usuario"))
    if not lleno(sges.contrasena):
        pendientes.append((PESTA_SGES, "Contraseña"))

    humano = credenciales.get("HUMANO") or CredencialesPortal("HUMANO", "", "", "")
    if not lleno(humano.usuario):
        pendientes.append((PESTA_HUMANO, "Documento de identidad"))
    if not lleno(humano.contrasena):
        pendientes.append((PESTA_HUMANO, "Contraseña"))

    return pendientes


def obtener_pendientes_configuracion() -> list[tuple[str, str]]:
    """Lee la configuración guardada en BD local y lista lo que falta por llenar."""
    institucion = obtener_configuracion()
    credenciales: dict[str, CredencialesPortal] = {}
    for portal in ("SIMAT", "SGES", "HUMANO"):
        try:
            credenciales[portal] = obtener_credenciales_portal(portal)
        except Exception:
            # Si la contraseña guardada ya no se puede descifrar (otro usuario de
            # Windows o BD copiada), se considera pendiente para volver a digitarla.
            credenciales[portal] = CredencialesPortal(portal, "", "", "")
    return evaluar_pendientes_configuracion(
        institucion,
        credenciales,
        firma_existe=_archivo_firma_existe(institucion.firma_digital),
    )


def configuracion_esta_completa() -> bool:
    """True cuando todos los campos obligatorios están guardados y vigentes."""
    return not obtener_pendientes_configuracion()


# ------------------------- Estado de procesos (migrado a DB) ------------------------- #

def _clave_usuario(usuario: str) -> str:
    return (usuario or "").strip().lower() or "__anon__"


def obtener_estado_procesos(usuario: str) -> dict[str, dict[str, Any]]:
    clave = _clave_usuario(usuario)
    with conectar() as conexion:
        filas = conexion.execute(
            "SELECT proceso_id, completado, ultima_ejecucion, nombre_usuario "
            "FROM estado_procesos WHERE usuario = ?",
            (clave,),
        ).fetchall()
    resultado: dict[str, dict[str, Any]] = {}
    for fila in filas:
        resultado[fila["proceso_id"]] = {
            "completado": bool(fila["completado"]),
            "ultima_ejecucion": fila["ultima_ejecucion"] or "",
            "usuario": fila["nombre_usuario"] or "",
        }
    return resultado


def marcar_proceso_completado(usuario: str, proceso_id: str) -> dict[str, Any]:
    clave = _clave_usuario(usuario)
    ahora = datetime.now().isoformat(timespec="seconds")
    nombre = (usuario or "").strip()
    with conectar() as conexion:
        conexion.execute(
            """
            INSERT INTO estado_procesos (usuario, proceso_id, completado, ultima_ejecucion, nombre_usuario, actualizado_en)
            VALUES (?, ?, 1, ?, ?, ?)
            ON CONFLICT(usuario, proceso_id) DO UPDATE SET
                completado = 1,
                ultima_ejecucion = excluded.ultima_ejecucion,
                nombre_usuario = excluded.nombre_usuario,
                actualizado_en = excluded.actualizado_en
            """,
            (clave, proceso_id, ahora, nombre, ahora),
        )
        conexion.commit()
    return {
        "completado": True,
        "ultima_ejecucion": ahora,
        "usuario": nombre,
    }
