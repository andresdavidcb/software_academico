from __future__ import annotations

import json
import os
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

from simat.entorno import cargar_env
from simat.configuracion import (
    conectar,
    marcar_proceso_completado as _marcar_db,
    obtener_estado_procesos as _obtener_db,
    ruta_base_datos,
)


def _base_datos_dir_legacy() -> Path:
    # Ubicación anterior (APPDATA/Exe/CWD). Se usa solo para migración.
    appdata = os.getenv("APPDATA")
    if appdata:
        return Path(appdata) / "EduSync"
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path.cwd()


def ruta_estado_procesos() -> Path:
    """Ruta histórica del JSON (compatibilidad). La fuente real es la BD en modelo/."""
    cargar_env()
    override = (os.getenv("EDUSYNC_STATE_DIR") or "").strip()
    base = Path(override) if override else _base_datos_dir_legacy()
    return base / "estado_procesos.json"


def _clave_usuario(usuario: str) -> str:
    return (usuario or "").strip().lower() or "__anon__"


def _migrar_json_si_corresponde() -> None:
    """Migra el estado antiguo en JSON a la BD (una sola vez)."""
    ruta = ruta_estado_procesos()
    if not ruta.is_file():
        return
    try:
        data = json.loads(ruta.read_text(encoding="utf-8"))
    except Exception:
        return
    usuarios = data.get("usuarios")
    if not isinstance(usuarios, dict):
        return
    try:
        with conectar() as conexion:
            existentes = conexion.execute(
                "SELECT COUNT(*) AS n FROM estado_procesos"
            ).fetchone()
            if existentes and int(existentes["n"]) > 0:
                return
            for clave, info in usuarios.items():
                if not isinstance(info, dict):
                    continue
                procesos = info.get("procesos")
                if not isinstance(procesos, dict):
                    continue
                for proceso_id, registro in procesos.items():
                    if not isinstance(proceso_id, str) or not isinstance(registro, dict):
                        continue
                    ultima = str(registro.get("ultima_ejecucion") or "")
                    nombre = str(registro.get("usuario") or clave)
                    completado = 1 if registro.get("completado") else 0
                    conexion.execute(
                        """
                        INSERT OR IGNORE INTO estado_procesos
                        (usuario, proceso_id, completado, ultima_ejecucion, nombre_usuario, actualizado_en)
                        VALUES (?, ?, ?, ?, ?, ?)
                        """,
                        (
                            str(clave),
                            proceso_id,
                            completado,
                            ultima or None,
                            nombre,
                            datetime.now().isoformat(timespec="seconds"),
                        ),
                    )
            conexion.commit()
        # Renombrar para no migrar de nuevo.
        try:
            ruta.rename(ruta.with_suffix(".json.migrado"))
        except Exception:
            pass
    except Exception:
        # Si falla la migración, la BD sigue siendo la fuente de verdad.
        return


def obtener_estado_procesos(usuario: str) -> dict[str, dict[str, Any]]:
    _migrar_json_si_corresponde()
    return _obtener_db(usuario)


def marcar_proceso_completado(usuario: str, proceso_id: str) -> dict[str, Any]:
    _migrar_json_si_corresponde()
    return _marcar_db(usuario, proceso_id)


def proceso_completado(usuario: str, proceso_id: str) -> dict[str, Any] | None:
    procesos = obtener_estado_procesos(usuario)
    registro = procesos.get(proceso_id)
    if isinstance(registro, dict) and registro.get("completado"):
        return registro
    return None


def formatear_fecha_estado(valor: str | None) -> str:
    if not valor:
        return ""
    try:
        dt = datetime.fromisoformat(str(valor))
        return dt.strftime("%d/%m/%Y %H:%M")
    except Exception:
        return str(valor)
